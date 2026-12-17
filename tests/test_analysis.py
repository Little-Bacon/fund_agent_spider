import unittest
from datetime import date, timedelta
from math import sqrt
from statistics import stdev

from funddesk.analysis import analyze


def rows(navs, step=1):
    start = date(2025, 1, 1)
    return [
        {"date": (start + timedelta(days=i * step)).isoformat(), "nav": nav, "change": None}
        for i, nav in enumerate(navs)
    ]


def review(history, position=None, weight=0, risk="balanced", stale=False, news=()):
    return analyze(history, position, weight, risk, stale, news)


UP = rows([1.001 ** i for i in range(100)])
DOWN = rows([0.999 ** i for i in range(100)])
HOLDING = {"shares": 100, "cost": 1.0, "bought": ""}


class DailyReviewTests(unittest.TestCase):
    def test_insufficient_data(self):
        empty = review([])
        self.assertTrue(all(v is None for v in empty["metrics"].values()))
        self.assertEqual(empty["tone"], "wait")
        self.assertIsNone(empty["validation"]["mean_return"])
        self.assertIsNone(empty["validation"]["win_rate"])
        first = review(UP[:20])
        self.assertEqual(first["tone"], "wait")
        self.assertIsNone(first["metrics"]["r20"])
        self.assertIsNone(first["metrics"]["volatility"])
        self.assertEqual(review(UP[:21])["tone"], "buy")

    def test_stale_blocks_both_trade_directions_but_keeps_history(self):
        for history, position in [(UP, None), (DOWN, HOLDING)]:
            result = review(history, position, stale=True)
            self.assertEqual(result["action"], "等待更新")
            self.assertEqual(result["tone"], "wait")
            self.assertEqual(result["metrics"], review(history)["metrics"])
            self.assertEqual(result["validation"], review(history)["validation"])

    def test_nav_gap_restarts_analysis_and_weekly_series_is_not_daily(self):
        interrupted = review(UP[:70] + UP[90:])
        self.assertEqual(interrupted["tone"], "wait")
        self.assertIsNone(interrupted["metrics"]["r20"])
        weekly = review(rows([row["nav"] for row in UP], step=7))
        self.assertEqual(weekly["tone"], "wait")
        self.assertIsNone(weekly["metrics"]["volatility"])
        self.assertEqual(weekly["validation"]["samples"], 0)

    def test_distribution_adjusted_returns_and_averages(self):
        series = rows([1.0] * 20 + [0.8])
        series[-1]["change"] = 0
        result = review(series, HOLDING)
        self.assertEqual(result["tone"], "neutral")
        for key in ("r5", "r20", "drawdown", "volatility"):
            self.assertEqual(result["metrics"][key], 0)
        for key in ("ma5", "ma20"):
            self.assertEqual(result["metrics"][key], 0.8)

    def test_recent_drawdown_and_annualized_volatility(self):
        series = rows([1.5] + [1.0] * 59 + [0.98])
        m = review(series)["metrics"]
        self.assertEqual(m["drawdown"], -2)
        self.assertEqual(m["r5"], -2)
        self.assertAlmostEqual(m["r60"], (0.98 / 1.5 - 1) * 100)
        self.assertEqual(m["volatility"], round(stdev([0] * 19 + [-2]) * sqrt(250), 2))

    def test_risk_based_gain_ceiling_and_concentration(self):
        strong = rows([1.008 ** i for i in range(60)])
        self.assertEqual(review(strong, risk="careful")["tone"], "neutral")
        self.assertEqual(review(strong)["tone"], "buy")
        capped = review(UP, HOLDING, weight=30)
        self.assertEqual(capped["tone"], "neutral")
        self.assertIn("较成本 +10.40%", "".join(capped["reasons"]))
        self.assertEqual(review(UP, HOLDING, weight=30, risk="active")["tone"], "buy")

    def test_weak_trend_only_suggests_reduction_for_held_funds(self):
        self.assertEqual(review(DOWN[-21:])["tone"], "neutral")
        self.assertEqual(review(DOWN[-21:], HOLDING)["tone"], "sell")
        self.assertEqual(review(DOWN, HOLDING, weight=80)["tone"], "sell")

    def test_drawdown_limit_can_override_recovery(self):
        history = rows([1.0] * 20 + [0.88 + 0.001 * i for i in range(30)])
        self.assertEqual(review(history, HOLDING)["tone"], "sell")
        self.assertEqual(review(history, HOLDING, risk="active")["tone"], "buy")

    def test_recent_or_unconfirmed_holding(self):
        recent = dict(HOLDING, bought=DOWN[-7]["date"])
        result = review(DOWN, recent)
        self.assertEqual(result["action"], "核对费率")
        self.assertIn("6 天", result["caution"])
        self.assertEqual(review(DOWN[:-7], recent)["tone"], "wait")

    def test_news_adds_context_without_overriding_numeric_signals(self):
        article = {"topic": "利率", "title": "利率调整", "explanation": "观察久期。"}
        result = review(DOWN, HOLDING, news=[article])
        self.assertIn("观察久期", "".join(result["reasons"]))
        self.assertEqual(result["tone"], "sell")


class ReplayTests(unittest.TestCase):
    def test_exit_review_tracks_continued_holding(self):
        stats = review(DOWN[:63])["exit_validation"]
        self.assertEqual(stats["samples"], 2)
        self.assertEqual(stats["win_rate"], 0)
        self.assertEqual(stats["mean_return"], round((0.999 ** 20 - 1) * 100, 2))

    def test_next_nav_execution_excludes_gap_and_only_completed_windows(self):
        # Day 20 is a signal. Day 21 jumps before execution, then loses 10% by day 41.
        history = rows([1 + i / 1000 for i in range(21)] + [1.5] * 20 + [1.35])
        self.assertEqual(review(history[:-1])["validation"]["samples"], 0)
        stats = review(history)["validation"]
        self.assertEqual(stats["samples"], 1)
        self.assertEqual(stats["mean_return"], -10)
        self.assertEqual(stats["win_rate"], 0)

    def test_non_overlapping_windows_independent_of_todays_holding(self):
        self.assertEqual(review(UP[:62])["validation"]["samples"], 1)
        stats = review(UP[:63], HOLDING, weight=100)["validation"]
        self.assertEqual(stats["samples"], 2)
        self.assertEqual(stats["mean_return"], round((1.001 ** 20 - 1) * 100, 2))
        self.assertEqual(stats["win_rate"], 100)


if __name__ == "__main__":
    unittest.main()
