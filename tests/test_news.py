from datetime import datetime
from io import BytesIO
from unittest import TestCase
from unittest.mock import patch

from funddesk import news


_NOW = datetime(2026, 1, 6, 10, 59, tzinfo=news.CHINA)
_URL = "https://example.org/news/index.html"


class NewsTest(TestCase):
    def test_list_formats_on_the_same_page(self):
        parser = news._Headlines("测试", _URL, _NOW)
        parser.feed("""
            <td><font><a title="央行降准" href="/1"></a></font>
                <span class="hui12">2026-01-05</span></td>
            <li><span>2026-01-06 10:58</span><a href="2" title="qdii限购"></a></li>
            <li><a title='白酒销量' href='./3'></a><span>2025/12/24</span></li>
            <dd><span> 2026-01-04 </span><a title="消费电子" href="/4"></a></dd>
        """)
        self.assertEqual([i["topic"] for i in parser.items], ["货币政策", "海外市场", "消费", "科技"])
        self.assertEqual(parser.items[2]["url"], "https://example.org/news/3")
        self.assertEqual(parser.items[2]["date"], "2025-12-24")

    def test_rejects_stale_future_missing_or_untrusted_records(self):
        parser = news._Headlines("测试", _URL, _NOW)
        for when in ("", "2025-12-23", "2026-01-07", "2026-01-06 11:00", "2026-01-00"):
            parser.feed(f'<li><span>{when}</span><a title="过期" href="/1"></a></li>')
        for link in ("https://elsewhere.com", "//external.example", "javascript:void(0)"):
            parser.feed(f'<li><span>2026-01-06</span><a title="链接" href="{link}"></a></li>')
        parser.feed('<li><span>2026-01-06</span></li><li><a href="/1" title="遗漏"></a></li>')
        self.assertEqual(parser.items, [])

    @patch.object(news, "urlopen")
    def test_fetch_handles_failures_duplicates_and_chinese_encoding(self, open_url):
        page = """
            <li><a title="统计局公布 CPI" href="/1"></a><span>2026/01/03</span></li>
            <li><a title="黄金价格" href="/2"></a><span>2026/01/05</span></li>
            <li><a title="半导体产能" href="/2"></a><span>2026/01/04</span></li>
        """
        copy = '<li><a title="统计局公布CPI。" href="/3"></a><span>2026/01/04</span></li>'
        open_url.side_effect = [TimeoutError(), BytesIO(page.encode("gbk")), BytesIO(copy.encode())]
        with (patch.object(news, "_SOURCES", news._SOURCES[:3]),
              patch.object(news, "beijing_now", return_value=_NOW),
              self.assertLogs(level="WARNING")):
            result = news.fetch()
        self.assertEqual([i["topic"] for i in result], ["贵金属", "物价"])
        self.assertEqual(result[1]["date"], "2026-01-04")

    @patch.object(news, "_collect", return_value=[])
    def test_empty_is_a_failure_for_cache_retention(self, _):
        with self.assertRaises(RuntimeError):
            news.fetch()

    def test_common_substrings_are_not_financial_indicators(self):
        for title in ("黄金周出游带动消费", "白酒毛利率变化"):
            self.assertEqual(news.enrich({"title": title})["topic"], "消费")

    def test_matches_a_theme_before_more_recent_economic_news(self):
        items = [
            news.enrich(dict(title=title, date=f"2026-01-0{day}"))
            for day, title in enumerate(("海外市场", "白酒行业", "消费需求", "芯片", "央行降息",
                                         "基金分红", "国内生产总值", "国务院发布政策"), 1)
        ]
        matches = news.related("招商中证白酒指数(LOF)A", items)
        self.assertEqual([i["title"] for i in matches], ["消费需求", "国务院发布政策", "国内生产总值"])
        self.assertEqual(news.related("华夏成长混合", items[:4]), [])
        self.assertIn("净值", items[5]["explanation"])
