import unittest
from datetime import date, datetime
from unittest.mock import patch

from funddesk import market
from funddesk.calendar import CHINA

SCRIPT = """
var ishb=false;var fS_name = "示例(LOF)A";var fS_code="000001";
var Data_netWorthTrend = [
    {"x":1797264000000,"y":1.100,"equityReturn":null},
    {"x":1797350400000,"y":1.042,"equityReturn":0.5,"unitMoney":"分红"}
];
"""
PAGE = """
<a href="http://fundf10.eastmoney.com/jjjz_000001.html">单位净值</a></span> (</span>2026-12-17)</p>
<table><tr><th>日增长率</th></tr>
<tr><td>12-17</td><td>1.0330</td><td>3.6060</td><td><span>-0.86%</span></td></tr>
<tr><td>12-16</td><td>1.0420</td><td>3.6150</td><td><span>0.50%</span></td></tr>
</table>
"""
ESTIMATE = """jsonpgz({"fundcode":"000001","gsz":"1.056","gszzl":"1.34",
                        "gztime":"2026-12-17 14:29"});"""
TODAY = date(2026, 12, 17)


class MarketTests(unittest.TestCase):
    def test_local_dates_and_published_returns(self):
        name, history = market._history(SCRIPT, "000001", TODAY)
        self.assertEqual(name, "示例(LOF)A")
        self.assertEqual(history, [
            {"date": "2026-12-15", "nav": 1.1, "change": None},
            {"date": "2026-12-16", "nav": 1.042, "change": 0.5},
        ])

    def test_rejects_unusable_source(self):
        for old, new in (("000001", "000002"), ("ishb=false", "ishb=true"),
                         ("1797350400000", "1797264000000"),  # duplicate
                         ("1797350400000", "1797523200000"),  # future
                         ("1.100", "NaN"), ("1.100", "-1"), ("0.5", "Infinity"),
                         ("1.100", "alert(1)")):
            with self.subTest(old=old, new=new), self.assertRaises(ValueError):
                market._history(SCRIPT.replace(old, new), "000001", TODAY)

    @patch("funddesk.market._read")
    def test_bad_codes_never_requested(self, read):
        for code in ("../000001", "１２３４５６", "12345", 123456):
            with self.assertRaises(ValueError):
                market.fetch(code)
        read.assert_not_called()

    @patch("funddesk.market.beijing_now", return_value=datetime(2026, 12, 17, 14, 30, tzinfo=CHINA))
    @patch("funddesk.market._read")
    def test_estimate_never_changes_confirmed_nav(self, read, clock):
        for payload in (ESTIMATE, TimeoutError(), "<html>页面未找到</html>",
                        ESTIMATE.replace("14:29", "13:29"), ESTIMATE.replace("14:29", "14:31"),
                        ESTIMATE.replace("000001", "000002")):
            read.side_effect = [SCRIPT, payload]
            quote = market.fetch("000001")
            self.assertEqual(quote["history"][-1]["nav"], 1.042)
            self.assertEqual(quote["estimate"], {
                "time": "2026-12-17 14:29", "nav": 1.056, "change": 1.34
            } if payload == ESTIMATE else None)

    @patch("funddesk.market.beijing_now", return_value=datetime(2026, 12, 17, 21, 0, tzinfo=CHINA))
    @patch("funddesk.market._read")
    def test_evening_supplement_requires_matching_previous_row(self, read, clock):
        read.side_effect = [SCRIPT, PAGE]
        self.assertEqual(market.fetch("000001")["history"][-1],
                         {"date": "2026-12-17", "nav": 1.033, "change": -0.86})
        for page in (PAGE.replace("1.0420", "1.0520"), PAGE.replace("12-16", "12-15"),
                     PAGE.replace("000001", "000002"), PAGE.replace("12-17", "12-18")):
            read.side_effect = [SCRIPT, page]
            self.assertEqual(len(market.fetch("000001")["history"]), 2)

    @patch("funddesk.market.beijing_now", return_value=datetime(2026, 12, 18, 8, 0, tzinfo=CHINA))
    @patch("funddesk.market._read", side_effect=[SCRIPT, PAGE])
    def test_morning_refresh_catches_up_lagging_chart(self, read, clock):
        quote = market.fetch("000001")
        self.assertEqual(quote["history"][-1]["date"], "2026-12-17")
        self.assertIsNone(quote["estimate"])


if __name__ == "__main__":
    unittest.main()
