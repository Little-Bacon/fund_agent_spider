"""Exercise the GPT worker with an in-memory ledger and a fake HTTPS transport."""

import json
import os
import sqlite3
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import Mock, patch

from funddesk import agent, gpt
from funddesk.calendar import CHINA, DAY
from funddesk.store import put


AT = datetime(2026, 11, 27, 14, 30, tzinfo=CHINA)  # Friday
KEY = "test-only-placeholder-credential"
ASK = dict(kind="ask", question="如何看待波动？")


def response(**overrides):
    data = dict(status="completed", usage=dict(input_tokens=1234, output_tokens=50), output=[
        dict(type="reasoning", content=[dict(type="output_text", text="不应展示")]),
        dict(type="message", content=[dict(type="output_text", text="第一段"),
                                     dict(type="output_text", text="第二段")]),
    ])
    return json.dumps(data | overrides).encode()


class KeyFileTests(unittest.TestCase):
    def test_key_requires_a_private_file_or_environment(self):
        with tempfile.TemporaryDirectory() as folder, patch.dict(os.environ, {"OPENAI_API_KEY": ""}):
            path = Path(folder) / "openai.env"
            with patch.object(gpt, "KEY_PATH", path):
                self.assertEqual(gpt.load_key(), "")
                path.write_text("OPENAI_API_KEY=" + KEY + "\n")
                path.chmod(0o644)
                self.assertEqual(gpt.load_key(), "")
                path.chmod(0o600)
                self.assertEqual(gpt.load_key(), KEY)
                link = Path(folder) / "alias"
                link.symlink_to(path)
                with patch.object(gpt, "KEY_PATH", link):
                    self.assertEqual(gpt.load_key(), "")
                os.environ["OPENAI_API_KEY"] = KEY + "-server"
                self.assertEqual(gpt.load_key(), KEY + "-server")


class AssistantTests(unittest.TestCase):
    def mock(self, target, **kwargs):
        patcher = patch(target, **kwargs)
        self.addCleanup(patcher.stop)
        return patcher.start()

    def setUp(self):
        self.key = self.mock("funddesk.gpt.load_key", return_value=KEY)
        self.https = self.mock("funddesk.gpt.http.client.HTTPSConnection")
        self.client = self.https.return_value
        self.reply = self.client.getresponse.return_value
        self.reply.status = 200
        self.reply.read.return_value = response()
        # Defer dispatch until finish() so we can inspect the running transaction
        # and issue competing requests without sleeps or background I/O.
        self.thread = self.mock("funddesk.agent.threading.Thread")
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        self.db.row_factory = sqlite3.Row
        self.db.executescript("""
            CREATE TABLE meta(key TEXT PRIMARY KEY, content TEXT);
            CREATE TABLE funds(code TEXT PRIMARY KEY);
            INSERT INTO funds VALUES ('000001');
        """)
        self.store = Mock()
        self.store.connect.return_value = self.db
        self.store.read_all.return_value = ([], {}, [])
        self.bot = agent.Assistant(self.store, True, Mock())

    def finish(self):
        run_id = self.bot.active
        self.assertIsNotNone(run_id)
        worker = self.thread.call_args.kwargs
        worker["target"](*worker["args"])
        self.assertIsNone(self.bot.active)
        return agent.read_run(self.store, run_id)

    def budget(self, at=AT):
        return self.bot.info(at)["budget"]

    def test_one_job_at_a_time_cache_and_settlement(self):
        job = self.bot.start(ASK, AT)
        self.assertFalse(job["cached"])
        cap = gpt.ceiling("ask") / agent.USD
        budget = self.budget()
        self.assertEqual((budget["calls"], budget["used"], budget["reserved"]), (1, cap, cap))
        cached = dict(id=job["id"], cached=True)
        self.assertEqual(self.bot.start(dict(ASK, question="  如何看待波动？ "), AT), cached)
        with self.assertRaisesRegex(ValueError, "正在生成"):
            self.bot.start(dict(kind="weekly"), AT)
        self.bot.tick(AT)
        self.thread.return_value.start.assert_called_once()
        self.https.assert_not_called()
        run = self.finish()
        self.assertEqual((run["status"], run["body"]), ("done", "第一段\n第二段"))
        self.assertEqual(self.bot.start(ASK, AT), cached)
        self.client.request.assert_called_once()
        self.assertEqual(self.thread.call_count, 1)
        actual = gpt.cost(run["model"], 1234, 50) / agent.USD
        budget = self.budget()
        self.assertEqual((budget["tokens_in"], budget["tokens_out"]), (1234, 50))
        self.assertEqual((budget["used"], run["cost"], budget["reserved"]), (actual, actual, 0))

    def test_fixed_request_parameters_and_redacted_output(self):
        output = [dict(type="message", content=[dict(type="output_text", text="回答 " + KEY)])]
        self.reply.read.return_value = response(output=output)
        self.bot.start(dict(kind="weekly", model="other", store=True, max_output_tokens=99999), AT)
        run = self.finish()
        self.assertEqual(run["status"], "done")
        self.assertNotIn(KEY, str(run) + str(self.bot.info(AT)))
        self.assertEqual(self.https.call_args.args[0], "api.openai.com")
        method, endpoint, body, headers = self.client.request.call_args.args
        self.assertEqual((method, endpoint), ("POST", "/v1/responses"))
        self.assertEqual(headers["Authorization"], "Bearer " + KEY)
        payload = json.loads(body)
        self.assertNotIn(KEY, str(payload))
        self.assertIs(payload["store"], False)
        self.assertEqual(payload["service_tier"], "default")
        self.assertEqual(payload["model"], gpt.model_for("weekly"))
        self.assertEqual(payload["max_output_tokens"], gpt.MAX_OUTPUT["weekly"])
        self.client.close.assert_called_once()

    def test_automatic_slots_preview_and_weekend_deduplication(self):
        for hour, minute in ((8, 15), (10, 0), (14, 19)):
            self.bot.tick(AT.replace(hour=hour, minute=minute))
        self.thread.assert_not_called()
        self.bot.start(dict(kind="decision"), AT.replace(minute=19))
        preview = self.finish()
        self.bot.tick(AT.replace(minute=20))
        decision = self.finish()
        self.assertEqual(decision["kind"], "decision")
        self.assertNotEqual(preview["slot"], decision["slot"])
        for offset, kind in ((1, "weekly"), (2, "decision")):
            day = AT + offset * DAY
            self.bot.tick(day.replace(hour=10))
            self.bot.tick(day.replace(minute=19))
            self.assertIsNone(self.bot.active)
            self.bot.tick(day.replace(minute=20))
            self.assertEqual(self.finish()["kind"], kind)
            self.bot.tick(day)
            self.bot.tick(day.replace(hour=21))
        self.assertIsNone(self.bot.active)
        self.assertEqual(self.budget()["calls"], 4)

    def test_beijing_trigger_and_missed_window_across_timezones(self):
        # A UTC server and a client in California must use the same Beijing edition.
        utc = datetime(2026, 11, 27, 6, 20, tzinfo=timezone.utc)
        self.bot.tick(utc - timedelta(seconds=1))
        self.assertIsNone(self.bot.active)
        self.bot.tick(utc.astimezone(timezone(-timedelta(hours=8))))
        run = self.finish()
        self.assertEqual(run["stamp"], "2026-11-27 14:20:00")
        self.assertEqual(run["slot"], "2026-11-27-decision")
        self.bot.tick(utc + timedelta(minutes=10))
        self.bot.tick(utc + DAY + timedelta(minutes=35))
        self.bot.tick(utc.replace(hour=14))
        self.assertIsNone(self.bot.active)
        self.assertEqual(self.budget()["calls"], 1)
        self.assertEqual(self.budget(utc.replace(day=30, hour=16))["month"], "2026-12")

    def test_local_mode_missing_key_permissions_and_validation(self):
        disabled = agent.Assistant(self.store, False, Mock())
        disabled.tick(AT)
        with self.assertRaises(ValueError):
            disabled.start(ASK, AT)
        self.key.assert_not_called()
        self.key.return_value = ""
        with self.assertRaises(ValueError):
            self.bot.start(ASK, AT)
        self.assertFalse(self.bot.info(AT)["ready"])
        self.key.return_value = KEY
        for data in (dict(kind="unknown"), dict(ASK, question=" "), dict(ASK, question="字" * 501),
                     dict(ASK, question="password=placeholder"), dict(ASK, question="密钥：假值"),
                     dict(ASK, question='{"password": "placeholder"}'),
                     dict(ASK, question=KEY), dict(ASK, code="000002"),
                     dict(ASK, code="1")):
            with self.subTest(data=data), self.assertRaises(ValueError):
                self.bot.start(data, AT)
        for limit, auto in ((-1, True), (21, True), (True, True), (0.1, True), (5, 1)):
            with self.subTest(limit=limit, auto=auto), self.assertRaises(ValueError):
                self.bot.settings(dict(limit=limit, auto=auto))
        self.bot.settings(dict(limit=0, auto=True))
        with self.assertRaisesRegex(ValueError, "预算"):
            self.bot.start(ASK, AT)
        self.assertEqual(self.budget()["calls"], 0)
        self.thread.assert_not_called()
        self.https.assert_not_called()

    def test_preview_cannot_block_the_regular_daily_or_weekend_report(self):
        for kind, early, due in (("decision", AT.replace(hour=7), AT),
                                 ("weekly", (AT + DAY).replace(hour=10), AT + DAY)):
            self.bot.start(dict(kind=kind), early)
            preview = self.finish()
            self.assertTrue(preview["slot"].endswith("-preview"))
            self.bot.start(dict(kind=kind), due, automatic=True)
            report = self.finish()
            self.assertNotEqual(preview["slot"], report["slot"])
            self.assertEqual(report["slot"], self.bot.info(due)["slots"][kind])

    def test_both_automatic_switches_are_required_but_manual_job_is_available(self):
        self.bot.settings(dict(limit=1, auto=False))
        self.bot.tick(AT)
        self.bot.settings(dict(limit=1, auto=True))
        with self.db:
            put(self.db, "auto", False)
        self.bot.tick(AT)
        self.thread.assert_not_called()
        self.bot.start(dict(ASK, code="000001"), AT)
        self.assertEqual(self.finish()["code"], "000001")

    def test_known_rejection_releases_reservation_and_requires_manual_retry(self):
        self.reply.status = 403
        self.bot.tick(AT)
        rejected = self.finish()
        self.assertEqual((rejected["status"], rejected["cost"], rejected["uncertain"]),
                         ("failed", 0, 0))
        self.reply.read.assert_not_called()
        self.bot.tick(AT)
        self.assertIsNone(self.bot.active)
        self.assertEqual(self.budget()["reserved"], 0)
        self.reply.status = 200
        self.bot.start(dict(kind="decision"), AT)
        self.assertEqual(self.finish()["status"], "done")
        self.assertEqual(self.budget()["calls"], 2)

    def test_rejected_prompt_never_reaches_transport_or_spends_budget(self):
        for prompt in (KEY, "字" * (gpt.MAX_INPUT_BYTES // 3 + 1)):
            with patch("funddesk.brief.build", return_value=("说明", prompt, [])):
                self.bot.start(ASK, AT)
                run = self.finish()
                self.assertEqual((run["status"], run["cost"], run["uncertain"]), ("failed", 0, 0))
        self.https.assert_not_called()
        self.assertEqual(self.budget()["used"], 0)

    def test_timeout_blocks_overspending_until_the_new_month(self):
        self.bot.settings(dict(limit=1, auto=True))
        self.client.getresponse.side_effect = TimeoutError(KEY)
        with patch.object(gpt, "ceiling", return_value=agent.USD):
            self.bot.start(ASK, AT)
            failed = self.finish()
            self.assertEqual((failed["status"], failed["uncertain"]), ("failed", 1))
            self.assertNotIn(KEY, str(failed))
            self.assertEqual((self.budget()["used"], self.budget()["reserved"]), (1, 1))
            with self.assertRaisesRegex(ValueError, "预算"):
                self.bot.start(ASK, AT + DAY)
            december = AT.replace(month=12, day=1)
            self.assertEqual(self.budget(december)["used"], 0)
            self.client.getresponse.side_effect = None
            self.bot.start(ASK, december)
            self.assertEqual(self.finish()["status"], "done")
            self.assertEqual(self.budget(december)["reserved"], 0)
            self.assertEqual(self.budget()["reserved"], 1)

    def test_unverified_usage_reserves_the_ceiling(self):
        for usage in (None, {}, dict(input_tokens=True, output_tokens=1),
                      dict(input_tokens=1, output_tokens=-2), dict(input_tokens=10**20, output_tokens=2)):
            with self.subTest(usage=usage):
                self.reply.read.return_value = response(usage=usage)
                self.bot.start(ASK, AT)
                run = self.finish()
                self.assertEqual((run["status"], run["body"], run["uncertain"]), ("failed", "", 1))
                self.assertEqual(run["cost"], gpt.ceiling("ask") / agent.USD)
        self.assertEqual(self.budget()["reserved"], self.budget()["used"])

    def test_incomplete_and_empty_responses_are_billed_but_hidden(self):
        for answer in (response(status="incomplete"), response(output=[])):
            self.reply.read.return_value = answer
            self.bot.start(ASK, AT)
            run = self.finish()
            self.assertEqual((run["status"], run["body"], run["uncertain"]), ("failed", "", 0))
            self.assertEqual(run["cost"], gpt.cost(run["model"], 1234, 50) / agent.USD)
        self.assertEqual(self.budget()["reserved"], 0)

    def test_restart_retains_unsettled_cost_without_replaying_interrupted_job(self):
        self.bot.tick(AT)
        run_id = self.bot.active
        self.bot = agent.Assistant(self.store, True, Mock())
        run = agent.read_run(self.store, run_id)
        self.assertEqual((run["status"], run["uncertain"]), ("failed", 1))
        self.assertEqual(self.budget()["reserved"], gpt.ceiling("decision") / agent.USD)
        self.bot.tick(AT)
        self.assertIsNone(self.bot.active)
        self.assertEqual(self.budget()["calls"], 1)
        self.https.assert_not_called()


if __name__ == "__main__":
    unittest.main()
