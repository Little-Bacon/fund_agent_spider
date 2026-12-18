from email.message import Message
from io import BytesIO
from unittest import TestCase
from unittest.mock import Mock, call, patch

from funddesk import excerpts, news


def _item(index=1, path="/article", date="2026-01-05", topic="基金市场"):
    source, _, _ = news._SOURCES[index]
    return dict(source=source, title="新闻标题", date=date, topic=topic,
                url=f"https://{excerpts._HOSTS[source]}{path}")


def _response(body, status=200, mime="text/html"):
    response = BytesIO(body)
    response.status = status
    response.headers = Message()
    response.headers["Content-Type"] = mime
    response.read = Mock(wraps=response.read)
    return response


_LEAD = "一季度行业累计成交量为三千万份，环比增长百分之五。"


class ExcerptsTest(TestCase):
    @patch.object(excerpts, "_fetch", return_value=_LEAD)
    def test_recency_priority_diversity_and_order(self, fetch):
        items = [_item(path="/old", date="2026-01-04", topic="货币政策"),
                 _item(path="/latest"), _item(path="/risk", topic="场内折溢价"),
                 _item(0, "/policy", date="2026-01-04"), _item(path="/risk")]
        result = excerpts.enrich(items, limit=3)
        self.assertEqual(fetch.call_args_list, [
            call("fund.eastmoney.com", "/risk"), call("www.ndrc.gov.cn", "/policy"),
            call("fund.eastmoney.com", "/latest")])
        self.assertEqual(result, [dict(item, excerpt=_LEAD) if i in (1, 2, 3) else item
                                  for i, item in enumerate(items)])
        self.assertFalse(any("excerpt" in item for item in items))

    @patch.object(excerpts, "HTTPSConnection")
    def test_rejects_manual_entries_and_mismatched_origins(self, connect):
        items = [dict(_item(), source="手动添加"), dict(_item(), source="国家统计局"),
                 {}, *[dict(_item(), url=url) for url in (
                     None, "http://fund.eastmoney.com/a", "file:///tmp/a",
                     "https://fund.eastmoney.com.evil.example/a",
                     "https://fund.eastmoney.com@localhost/a",
                     "https://fund.eastmoney.com:8080/a", "https://[invalid")]]
        self.assertEqual(excerpts.enrich(items), items)
        self.assertEqual(excerpts.enrich([_item()], -1), [_item()])
        connect.assert_not_called()

    @patch.object(excerpts, "HTTPSConnection")
    def test_skips_failed_downloads_and_never_follows_redirects(self, connect):
        redirect = _response(b"", status=302)
        redirect.headers["Location"] = "https://localhost/admin"
        binary = _response(b"data", mime="application/pdf")
        page = _response(f"<div class=TRS_Editor><p>{_LEAD}</p></div>".encode("gbk"))
        connect.return_value.getresponse.side_effect = [TimeoutError(), redirect, binary, page]
        items = [_item(i) for i in range(5)]
        result = excerpts.enrich(items)
        self.assertEqual([item.get("excerpt") for item in result], [None] * 3 + [_LEAD, None])
        self.assertEqual(connect.call_count, 4)
        self.assertEqual(connect.return_value.close.call_count, 4)
        self.assertEqual(connect.return_value.request.call_count, 4)
        redirect.read.assert_not_called()
        binary.read.assert_not_called()
        page.read.assert_called_once_with(512 * 1024)
        self.assertTrue(all(c.kwargs["timeout"] > 0 for c in connect.call_args_list))

    @patch.object(excerpts, "HTTPSConnection")
    def test_keeps_inline_text_and_ignores_non_article_content(self, connect):
        page = f"""
            <p>页面导航{_LEAD}</p>
            <div id="ContentBody">
              <div class="abstract">摘要{_LEAD}</div>
              <p>一季度<span>行业</span>累计<a href="https://localhost/">成交量</a>为三千万份，
                <script>alert('脚本')</script><span hidden>隐藏</span><style>样式</style>
                <b style="display: none">广告</b>环比增长百分之五。</p>
              <p>（原标题：{_LEAD}）</p>
            </div>
            <p>网站客服{_LEAD}</p>
        """
        connect.return_value.getresponse.return_value = _response(page.encode())
        result = excerpts.enrich([_item()])
        self.assertEqual(result[0]["excerpt"].replace(" ", ""), _LEAD)
        connect.return_value.request.assert_called_once()

    @patch.object(excerpts, "HTTPSConnection")
    def test_bounds_long_paragraph_and_omits_empty_articles(self, connect):
        body = f"<article><p>{_LEAD * 20}</p></article>".encode()
        connect.return_value.getresponse.side_effect = [
            _response(body), _response(b"<script>noop()</script>")]
        first, second = excerpts.enrich([_item(0), _item(1)])
        text = first["excerpt"]
        self.assertTrue(180 <= len(text) <= 300)
        self.assertTrue(text.endswith("。"))
        self.assertNotIn("excerpt", second)
