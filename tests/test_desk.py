"""Offline tests for the daily review, SQLite state and local HTTP API."""

import base64
import json
import tempfile
import threading
import time
import unittest
from datetime import datetime, timedelta, timezone
from http.client import HTTPConnection
from pathlib import Path
from unittest.mock import patch

import app
from funddesk import news, review
from funddesk.calendar import CHINA, calendar, due_slot
from funddesk.service import Monitor, dashboard, report
from funddesk.store import Store, put


AT = datetime(2026, 12, 18, 14, 30, tzinfo=CHINA)  # Friday
TODAY = AT.date()
CODE = "000001"
SECOND = "000002"
POSITION = dict(code=CODE, shares=100, cost=1, bought="2026-11-01")
ARTICLE = dict(title="半导体产业观察", date=str(TODAY), url="https://example.org/news")


def quote(code=CODE, nav=1.2, lag=1):
    days = [TODAY - timedelta(days=n) for n in range(lag + 39, lag - 1, -1)]
    history = [dict(date=str(day), nav=nav - i / 1000, change=None)
               for i, day in enumerate(reversed(days)) if day.weekday() < 5]
    return dict(code=code, name="半导体指数", history=history[::-1], source="",
                estimate=dict(time="2026-12-18 14:10", nav=1.3, change=8.33))


class CalendarTests(unittest.TestCase):
    def test_cutoff_weekend_and_national_day(self):
        self.assertEqual(calendar(AT.replace(minute=59))["target"], str(TODAY))
        close = calendar(AT.replace(hour=15, minute=0))
        self.assertEqual(close["target"], "2026-12-21")
        self.assertEqual(close["status"], "已收盘")
        holiday = calendar(AT.replace(month=10, day=5))
        self.assertEqual(holiday["target"], "2026-10-08")
        self.assertEqual(holiday["expected"], "2026-09-30")
        self.assertEqual(holiday["status"], "休市")

    def test_refresh_windows(self):
        for hm, expected in (("08:00", "2026-12-17 21:30"), ("14:09", "2026-12-17 21:30"),
                             ("14:10", "2026-12-18 14:10"), ("14:30", "2026-12-18 14:10"),
                             ("21:29", "2026-12-18 14:10"), ("21:30", "2026-12-18 21:30")):
            at = AT.replace(hour=int(hm[:2]), minute=int(hm[3:]))
            self.assertEqual(due_slot(at), expected)
            self.assertEqual(due_slot(at.astimezone(timezone.utc)), expected)
        self.assertEqual(due_slot(AT + timedelta(days=1)), "2026-12-19 14:10")
        self.assertEqual(due_slot(AT + timedelta(days=1, hours=10)), "2026-12-19 14:10")

    def test_calendar_uses_china_day_at_utc_boundaries(self):
        self.assertEqual(calendar(AT), calendar(AT.astimezone(timezone.utc)))
        new_day = calendar(datetime(2026, 12, 18, 16, 1, tzinfo=timezone.utc))
        self.assertEqual((new_day["today"], new_day["time"], new_day["status"]),
                         ("2026-12-19", "00:01", "休市"))


class EmptyStore(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.store = Store(self.root / "test.db", root=self.root)

    def state(self):
        return dashboard(self.store, AT)


class PortfolioTests(EmptyStore):
    def test_position_lifecycle_profit_and_persistence(self):
        self.store.edit("watch", {"code": CODE}, TODAY)
        self.store.save_quote(CODE, quote())
        self.store.edit("position", POSITION, TODAY)
        self.store.edit("position", dict(POSITION, code=SECOND, cost=2), TODAY)
        self.store.save_quote(SECOND, quote(SECOND, nav=1.8))
        self.store = Store(self.store.path, root=self.root)
        state = self.state()
        self.assertEqual(state["portfolio"]["total"], 300)
        self.assertEqual(state["portfolio"]["profit"], 0)
        first = next(f for f in state["funds"] if f["code"] == CODE)
        self.assertEqual((first["profit"], first["weight"]), (20, 40))
        self.assertEqual(first["estimate"]["nav"], 1.3)  # never used to value the position
        self.store.edit("position", dict(POSITION, shares=200), TODAY)
        self.assertEqual(self.state()["portfolio"]["profit"], 20)
        with self.assertRaises(ValueError):
            self.store.edit("remove", {"code": CODE}, TODAY)
        self.store.edit("clear", {"code": CODE}, TODAY)
        self.assertEqual(self.state()["portfolio"]["count"], 1)
        self.assertEqual(len(self.state()["funds"]), 2)
        self.store.edit("remove", {"code": CODE}, TODAY)
        self.assertEqual([f["code"] for f in self.state()["funds"]], [SECOND])

    def test_invalid_positions_do_not_leave_watch_entries(self):
        for invalid in (dict(code="12345"), dict(code="１２３４５６"), dict(shares=True),
                        dict(shares="NaN"), dict(cost="inf"), dict(cost=0), dict(shares=-1),
                        dict(bought="2026-12-19"), dict(bought="2026-02-30")):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                self.store.edit("position", POSITION | invalid, TODAY)
        self.assertEqual(self.state()["funds"], [])

    def test_missing_and_delayed_positions_pause_signals(self):
        self.store.edit("watch", {"code": CODE}, TODAY)
        self.store.save_quote(CODE, quote())
        self.assertEqual(self.state()["funds"][0]["analysis"]["tone"], "buy")
        self.store.edit("position", dict(POSITION, code=SECOND), TODAY)
        self.assertEqual(self.state()["portfolio"]["missing"], 1)
        self.assertTrue(all(f["analysis"]["tone"] == "wait" for f in self.state()["funds"]))
        self.store.save_quote(SECOND, quote(SECOND, lag=2))
        self.assertEqual(self.state()["portfolio"]["delayed"], 1)
        self.assertTrue(all(f["analysis"]["tone"] == "wait" for f in self.state()["funds"]))
        self.store.save_quote(SECOND, quote(SECOND))
        with self.assertRaises(ValueError):
            self.store.save_quote(SECOND, quote(SECOND, lag=3))
        self.assertEqual(self.state()["portfolio"]["delayed"], 0)

    def test_nav_before_purchase_and_expired_estimates(self):
        self.store.edit("position", dict(POSITION, bought=str(TODAY)), TODAY)
        self.store.save_quote(CODE, quote())
        self.assertIsNone(self.state()["funds"][0]["profit"])
        self.assertEqual(self.state()["portfolio"]["missing"], 1)
        for when in (AT.replace(minute=41), AT.replace(hour=12), AT.replace(hour=15)):
            self.assertIsNone(dashboard(self.store, when)["funds"][0]["estimate"])

    def test_news_recency_deduplication_and_removal(self):
        self.store.edit("watch", {"code": CODE}, TODAY)
        self.store.save_quote(CODE, quote())
        self.store.edit("news", dict(ARTICLE, title="上周芯片新闻", date="2026-12-11"), TODAY)
        self.store.edit("news", ARTICLE, TODAY)
        self.store.edit("news", ARTICLE, TODAY)
        state = self.state()
        self.assertEqual((len(state["articles"]), state["recent"]), (2, 1))
        self.assertEqual([i["title"] for i in state["funds"][0]["related"]], [ARTICLE["title"]])
        self.assertNotIn("上周芯片新闻", report(state))
        self.store.edit("delete-news", ARTICLE, TODAY)
        self.assertEqual(self.state()["recent"], 0)
        with self.assertRaises(ValueError):
            self.store.edit("news", dict(ARTICLE, url="http://example.org"), TODAY)

    def test_scheduled_refresh_archives_once_and_preferences_disable_timer(self):
        self.store.edit("watch", {"code": CODE}, TODAY)
        monitor = Monitor(self.store)
        item = news.enrich(dict(ARTICLE, source="测试"))
        with (patch("funddesk.service.now", return_value=AT),
              patch("funddesk.service.market.fetch", return_value=quote()),
              patch("funddesk.service.news.fetch", return_value=[item]),
              patch("funddesk.service.time.sleep"),
              patch.object(monitor, "refresh") as refresh):
            monitor.tick()
            refresh.assert_called_once_with(slot=due_slot(AT))
            monitor._run(None, due_slot(AT))
            monitor.tick()
            self.assertEqual(refresh.call_count, 1)
        self.store.save_report(str(TODAY), "should not replace the scheduled note")
        self.assertEqual(self.state()["reports"], [str(TODAY)])
        with self.store.connect() as db:
            body = db.execute("SELECT body FROM reports").fetchone()[0]
        self.assertIn(CODE, body)
        self.assertIn(ARTICLE["title"], body)
        self.store.edit("preferences", {"auto": False, "risk": "careful"}, TODAY)
        with (patch("funddesk.service.now", return_value=AT + timedelta(days=3)),
              patch.object(monitor, "refresh") as refresh):
            monitor.tick()
            refresh.assert_not_called()
        self.assertEqual(self.state()["risk"], "careful")

    def test_failed_refresh_keeps_the_last_verified_nav_and_news(self):
        self.store.edit("watch", {"code": CODE}, TODAY)
        monitor = Monitor(self.store)
        item = news.enrich(dict(ARTICLE, source="测试"))
        with (patch("funddesk.service.now", return_value=AT),
              patch("funddesk.service.market.fetch", side_effect=[quote(), OSError()]),
              patch("funddesk.service.news.fetch", side_effect=[[item], OSError()]),
              patch("funddesk.service.time.sleep")):
            monitor._run(None, None)
            with self.assertLogs(level="WARNING"):
                monitor._run(None, None)
        state = self.state()
        self.assertTrue(state["news_error"])
        self.assertEqual(state["articles"], [item])
        self.assertTrue(state["funds"][0]["error"])
        self.assertEqual(state["funds"][0]["latest"]["date"], "2026-12-17")
        self.assertEqual(state["reports"], [])


class LocalAPITests(EmptyStore):
    def start_server(self, password="", offline=True, ai=False):
        server = app.make_server("127.0.0.1", 0, self.store.path, password=password, offline=offline, ai=ai)
        self.port = server.server_port
        worker = threading.Thread(target=server.serve_forever, args=(0.01,), daemon=True)
        logs = patch.object(app.Handler, "log_message")
        logs.start()
        self.addCleanup(logs.stop)
        worker.start()
        self.addCleanup(server.server_close)
        self.addCleanup(worker.join, 2)
        self.addCleanup(server.shutdown)

    def request(self, path, data=None, headers=None, status=200):
        conn = HTTPConnection("127.0.0.1", self.port, timeout=3)
        self.addCleanup(conn.close)
        defaults = {"Content-Type": "application/json", "X-FundDesk": "1"}
        body = None if data is None else json.dumps(data).encode()
        conn.request("GET" if data is None else "POST", path, body, defaults | (headers or {}))
        response = conn.getresponse()
        result = json.loads(response.read())
        self.assertEqual(response.status, status, result)
        return result

    def test_local_host_and_post_guards(self):
        self.start_server()
        self.request("/api/state", headers={"Host": "example.org"}, status=403)
        for headers in ({"Origin": "https://example.org"}, {"X-FundDesk": ""},
                        {"Content-Type": "text/plain"}):
            self.request("/api/position", POSITION, headers, status=403)
        self.request("/api/position", [], status=400)
        self.request("/api/position", {"code": CODE}, status=400)
        self.request("/api/news", {"title": "x" * 8192}, status=400)
        self.assertEqual(self.request("/api/state")["funds"], [])

    def test_password_and_nonlocal_binding(self):
        with self.assertRaises(ValueError):
            app.make_server("0.0.0.0", 0, self.store.path, offline=True)
        self.start_server(password="local-only")
        self.request("/api/state", status=401)
        self.request("/api/status", headers={"Authorization": "Basic wrong"}, status=401)
        auth = "Basic " + base64.b64encode(b"fund:local-only").decode()
        self.assertTrue(self.request("/api/status", headers={"Authorization": auth})["offline"])

    def test_offline_api_and_report_retrieval(self):
        self.start_server(ai=True)
        with patch("app.now", return_value=AT):
            self.assertFalse(self.request("/api/state")["ai"]["enabled"])
            self.request("/api/ai", {"kind": "morning"}, status=400)
            self.request("/api/position", POSITION)
            self.request("/api/refresh", {}, status=400)
            self.assertEqual(self.request("/api/state")["portfolio"]["missing"], 1)
            self.assertIn(CODE, self.request("/api/report")["body"])
            self.request(f"/api/report/{TODAY}", status=404)
            self.store.save_report(str(TODAY), "已归档")
            self.assertEqual(self.request(f"/api/report/{TODAY}")["body"], "已归档")

    def test_ai_http_budget_status_citations_and_no_extra_calls(self):
        self.start_server(offline=False, ai=True)
        self.store.edit("news", ARTICLE, TODAY)
        with (patch("app.now", return_value=AT),
              patch("funddesk.gpt.load_key", return_value="credential-placeholder-only"),
              patch("funddesk.gpt.generate", return_value=("今日复核 [1]", (345, 80), "")) as generate):
            self.request("/api/ai-settings", {"limit": 0, "auto": False})
            self.request("/api/ai", {"kind": "decision"}, status=400)
            self.request("/api/ai-settings", {"limit": 2, "auto": True})
            self.request("/api/ai/123", status=404)
            task = self.request("/api/ai", {"kind": "decision"})
            for _ in range(20):
                row = self.request(f"/api/ai/{task['id']}")
                if row["status"] != "running":
                    break
                time.sleep(.05)
            self.assertEqual(row["body"], "今日复核 [1]")
            self.assertTrue(self.request("/api/ai", {"kind": "decision"})["cached"])
            self.assertEqual(self.request("/api/state")["ai"]["budget"]["calls"], 1)
            self.assertIn(ARTICLE["url"], self.request("/api/report")["body"].split("## GPT")[1])
            generate.assert_called_once()


class EnhancedMonitorTests(EmptyStore):
    def test_one_afternoon_edition_and_quiet_evening_across_weekend(self):
        self.store.edit("watch", {"code": CODE}, TODAY)
        monitor = Monitor(self.store, ai=True)
        def tick(at):
            clock.return_value = at.astimezone(timezone.utc)
            monitor.tick()

        with (patch("funddesk.service.now") as clock,
              patch("funddesk.service.market.fetch", return_value=quote()) as market,
              patch("funddesk.service.news.fetch", return_value=[news.enrich(dict(ARTICLE, source="测试"))]) as feed,
              patch("funddesk.service.excerpts.enrich", side_effect=lambda items: items),
              patch("funddesk.service.time.sleep"),
              patch.object(monitor, "refresh", side_effect=lambda slot: monitor._run(None, slot)),
              patch("funddesk.gpt.load_key", return_value="credential-placeholder-only"),
              patch("funddesk.gpt.generate", return_value=("今日要点", (200, 50), "")) as generate):
            for i, kind in enumerate(("decision", "weekly", "decision")):
                day = AT + timedelta(days=i)
                tick(day.replace(minute=10))
                tick(day.replace(minute=19))
                self.assertEqual(generate.call_count, i)
                tick(day.replace(minute=20))
                # The worker writes to a temporary database, with all providers stubbed.
                for _ in range(200):
                    if not monitor.assistant.active:
                        break
                    threading.Event().wait(.01)
                self.assertIsNone(monitor.assistant.active)
                self.assertEqual(generate.call_args.args[0], kind)
                tick(day.replace(minute=29))
                self.assertEqual(len(self.state()["reports"]), i)
                tick(day)
                tick(day.replace(hour=21))
                tick(day.replace(hour=21, minute=31))
                self.assertEqual(generate.call_count, i + 1)
                self.assertEqual(feed.call_count, i + 1)
                self.assertEqual(market.call_count, i + 2)  # Friday NAV only, no weekend NAV jobs
                with self.store.connect() as db:
                    body = db.execute("SELECT body FROM reports WHERE day=?", (str(day.date()),)).fetchone()[0]
                self.assertIn("14:30（北京时间）", body)
                self.assertIn("今日要点", body)
                self.assertEqual(body.count("## GPT"), 1)
        self.assertEqual(len(review.summary(self.store)["items"]), 1)

    def test_partial_news_outage_keeps_recent_articles_from_missing_sources(self):
        monitor = Monitor(self.store, ai=True)
        item = news.enrich(dict(ARTICLE, source="国家发改委"))
        old = dict(item, title="上次报道", source="国家统计局", date="2026-12-15")
        with self.store.connect() as db:
            put(db, "news", [old, dict(old, title="过期报道", date="2026-12-04")])
        with (patch("funddesk.service.now", return_value=AT),
              patch("funddesk.service.news.fetch", return_value=[item]),
              patch("funddesk.service.time.sleep"),
              patch("funddesk.service.excerpts.enrich", return_value=[dict(item, excerpt="正文")])):
            self.assertTrue(monitor._one(None))
        self.assertIn("国家统计局", self.state()["news_missing"])
        self.assertEqual(self.state()["articles"], [dict(item, excerpt="正文"), dict(old, cached=True)])

    def test_archive_requires_an_afternoon_quote_refresh(self):
        self.store.edit("watch", {"code": CODE}, TODAY)
        monitor = Monitor(self.store, ai=True)
        with (patch("funddesk.service.now", return_value=AT) as clock,
              patch.object(monitor, "_one", side_effect=lambda code: not code),
              patch.object(monitor.assistant, "tick")):
            monitor._run(None, due_slot(AT))
            clock.return_value = AT + timedelta(minutes=5)
            monitor._run(None, due_slot(AT))
            monitor.tick()
            self.assertEqual(self.state()["reports"], [])
            self.store.save_quote(CODE, quote())
            with patch.object(monitor, "_one", return_value=True):
                monitor._run(None, None)
                monitor.tick()
                monitor.tick()
            self.assertEqual(self.state()["reports"], [str(TODAY)])
            self.assertEqual(len(review.summary(self.store)["items"]), 1)


class DecisionTests(EmptyStore):
    def test_evening_expected_nav_and_priority(self):
        self.store.edit("position", POSITION, TODAY)
        self.store.save_quote(CODE, quote())
        self.store.edit("watch", {"code": SECOND}, TODAY)
        self.store.save_quote(SECOND, quote(SECOND))
        self.assertEqual(self.state()["plan"]["code"], SECOND)
        evening = dashboard(self.store, AT.replace(hour=20))
        self.assertEqual(evening["portfolio"]["delayed"], 1)
        self.assertEqual(evening["plan"]["code"], CODE)
        self.assertEqual(evening["plan"]["entries"], 0)

    def test_only_matched_restrictions_require_review(self):
        self.store.edit("watch", {"code": CODE}, TODAY)
        self.store.save_quote(CODE, quote())
        self.store.edit("news", dict(ARTICLE, title="0000010 暂停大额申购"), TODAY)
        self.store.edit("news", dict(ARTICLE, title="000001 解除限购"), TODAY)
        self.assertEqual(self.state()["plan"]["entries"], 1)
        self.store.edit("delete-news", dict(title="000001 解除限购"), TODAY)
        self.store.edit("news", dict(ARTICLE, title="000001 暂停大额申购"), TODAY)
        state = self.state()
        self.assertEqual(state["plan"]["entries"], 0)
        self.assertEqual(state["funds"][0]["analysis"]["action"], "核对公告")
        self.assertIn("000001 暂停大额申购", report(state))

    def test_sell_signal_before_buy_and_exit_replay(self):
        self.store.edit("position", POSITION, TODAY)
        down = quote()
        for i, row in enumerate(down["history"]):
            row.update(nav=2.0 - i*.01)
        self.store.save_quote(CODE, down)
        self.store.edit("watch", {"code": SECOND}, TODAY)
        self.store.save_quote(SECOND, quote(SECOND))
        self.assertEqual(self.state()["plan"]["code"], CODE)
        self.assertEqual(self.state()["plan"]["reduce"], 1)
        self.assertEqual(self.state()["plan"]["entries"], 1)

    def test_outage_retries_once_and_does_not_archive_as_success(self):
        self.store.edit("watch", {"code": CODE}, TODAY)
        monitor = Monitor(self.store)
        with (patch("funddesk.service.now", return_value=AT) as clock,
              patch.object(monitor, "_one", return_value=False),
              patch.object(monitor, "refresh") as refresh):
            monitor._run(None, due_slot(AT))
            monitor.tick()
            refresh.assert_not_called()
            clock.return_value = AT + timedelta(minutes=5)
            monitor.tick()
            refresh.assert_called_once_with(slot=due_slot(AT))
            monitor._run(None, due_slot(AT))
            monitor.tick()
            self.assertEqual(refresh.call_count, 1)
        self.assertIsNone(self.state()["updated"])
        self.assertFalse(self.state()["reports"])
