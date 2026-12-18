"""Point-in-time review tests using only temporary SQLite files and synthetic NAVs."""

import tempfile
import unittest
from datetime import datetime
from pathlib import Path

from funddesk import review
from funddesk.calendar import CHINA, DAY, calendar, trading_day
from funddesk.store import Store


AT = datetime(2026, 11, 2, 14, 30, tzinfo=CHINA)


def plan(at=AT, tone="buy"):
    action = {"buy": "关注买点", "sell": "考虑减仓", "wait": "核对费率"}[tone]
    latest = dict(date=calendar(at)["expected"], nav=1)
    focus = dict(code="000002", name="优先复核", latest=latest, history=[latest],
                 analysis=dict(tone=tone, action=action, summary="当时的判断"))
    other = dict(focus, code="000001", analysis=dict(tone="buy", action="关注买点", summary="其他"))
    return dict(clock=calendar(at), plan=dict(code=focus["code"], reason="今日不交易"),
                funds=[other, focus])


def navs(at=AT):
    """The decision day jumps 50%. The next 20 published returns are +1% each."""
    rows = [dict(date=str(at.date()), nav=1.5, change=50)]
    day = at.date()
    while len(rows) < 21:
        day += DAY
        if trading_day(day):
            # Simulate a distribution. The raw NAV falls despite positive total returns.
            rows.append(dict(date=str(day), nav=0.9, change=1))
    return rows


class ReviewTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.store = Store(self.root / "test.db", root=self.root)
        with self.store.connect() as db:
            review.init(db)

    def item(self):
        return review.summary(self.store)["items"][0]

    def refresh(self, rows, at=AT + 35 * DAY):
        review.evaluate(self.store, dict(funds=[dict(code="000002", history=rows)]), at)

    def test_first_plan_only_in_the_trading_window(self):
        for at in (AT.replace(minute=19), AT.replace(hour=15, minute=0), AT - DAY,
                   AT.replace(month=10, day=2)):
            self.assertFalse(review.record(self.store, plan(at), at))
        self.assertEqual(review.summary(self.store), dict(items=[], completed=0, aligned=0))
        self.assertTrue(review.record(self.store, plan(), AT.replace(minute=20)))
        self.assertFalse(review.record(self.store, plan(tone="sell"), AT))
        item = self.item()
        self.assertEqual((item["code"], item["action"], item["summary"]),
                         ("000002", "关注买点", "当时的判断"))
        self.assertTrue(all(item[k] is None for k in ("nav_date", "nav", "r5", "r20")))
        late = (AT + DAY).replace(minute=59, second=59)
        self.assertTrue(review.record(self.store, plan(late), late))

    def test_observations_do_not_count_or_fall_through_to_another_buy(self):
        review.record(self.store, plan(tone="wait"), AT)
        self.assertFalse(review.record(self.store, plan(), AT))
        no_focus = plan(AT + DAY)
        no_focus["plan"]["code"] = None
        review.record(self.store, no_focus, AT + DAY)
        self.assertIsNone(self.item()["code"])
        self.assertEqual(self.item()["summary"], "今日不交易")
        early_nav = plan(AT + 2 * DAY)
        early_nav["funds"][0]["latest"] = navs(AT + 2 * DAY)[0]
        review.record(self.store, early_nav, AT + 2 * DAY)
        self.refresh(navs())
        result = review.summary(self.store)
        self.assertEqual((result["completed"], result["aligned"]), (0, 0))
        self.assertEqual([i["action"] for i in result["items"]], ["观察"] * 3)
        self.assertTrue(all(i["nav"] is None for i in result["items"]))

    def test_forward_returns_start_at_the_close_and_stop_exactly_at_each_horizon(self):
        review.record(self.store, plan(), AT)
        rows = navs()
        self.refresh(rows, AT)
        self.assertIsNone(self.item()["nav"])
        self.refresh(rows, AT.replace(hour=20))
        self.assertEqual((self.item()["nav_date"], self.item()["nav"]), (str(AT.date()), 1.5))
        self.refresh(rows, AT + 7 * DAY)  # Still before the fifth close.
        self.assertIsNone(self.item()["r5"])
        self.refresh(rows, AT.replace(hour=20) + 7 * DAY)
        self.assertAlmostEqual(self.item()["r5"], (1.01 ** 5 - 1) * 100)
        self.assertIsNone(self.item()["r20"])
        self.refresh(rows + [dict(date="2026-12-22", nav=2, change=99)], AT + 55 * DAY)
        self.assertAlmostEqual(self.item()["r20"], (1.01 ** 20 - 1) * 100)
        self.assertEqual(review.summary(self.store)["aligned"], 1)
        saved = self.item()
        self.store = Store(self.store.path, root=self.root)
        self.refresh([dict(r, change=-1) for r in rows])
        self.assertEqual(self.item(), saved)

    def test_missing_base_interruption_removal_and_recovery(self):
        review.record(self.store, plan(), AT)
        rows = navs()
        self.refresh(rows[1:])
        self.assertIn("缺少决策日净值", self.item()["status"])
        self.assertIsNone(self.item()["nav"])
        self.assertIsNone(self.item()["r5"])
        self.refresh(rows[:6] + rows[16:])
        self.assertIn("中断", self.item()["status"])
        self.assertAlmostEqual(self.item()["r5"], (1.01 ** 5 - 1) * 100)
        self.assertIsNone(self.item()["r20"])
        review.evaluate(self.store, dict(funds=[]), AT + 35 * DAY)
        self.assertIn("暂停", self.item()["status"])
        self.assertIsNotNone(self.item()["r5"])
        self.refresh(rows)
        self.assertEqual(review.summary(self.store)["completed"], 1)

    def test_sell_direction_flat_result_raw_nav_fallback_and_full_counts(self):
        for month, final_nav in ((3, 1.35), (6, 1.5), (11, 1.65)):
            at = AT.replace(month=month)
            review.record(self.store, plan(at, "sell"), at)
            rows = [dict(r, nav=1.5, change=None) for r in navs(at)]
            rows[-1]["nav"] = final_nav
            self.refresh(rows, at + 40 * DAY)
            self.assertIn("估算", self.item()["status"])
        result = review.summary(self.store, limit=1)
        self.assertEqual((result["completed"], result["aligned"]), (3, 1))
        self.assertEqual([i["day"] for i in result["items"]], [str(AT.date())])
        self.assertEqual([i["r20"] for i in review.summary(self.store)["items"]], [10, 0, -10])


if __name__ == "__main__":
    unittest.main()
