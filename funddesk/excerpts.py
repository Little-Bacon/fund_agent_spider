"""Read short, untrusted text excerpts from the headline feeds' own article pages."""

import re
from codecs import getincrementaldecoder
from html.parser import HTMLParser
from http.client import HTTPException, HTTPSConnection
from urllib.parse import urlsplit

from . import news


_HOSTS = {source: urlsplit(url).netloc for source, url, _ in news._SOURCES}
_SKIP = {"script", "style", "noscript", "template", "iframe", "svg", "form",
         "nav", "aside", "header", "footer"}
_VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link",
         "meta", "param", "source", "track", "wbr"}


class _Paragraphs(HTMLParser):
    """Prefer the article body over paragraphs from elsewhere on the page."""

    def __init__(self):
        super().__init__()
        self.stack = [("", False, False)]
        self.paragraph = None
        self.body = None
        self.other = []

    def handle_starttag(self, tag, attrs):
        if tag in _VOID:
            return
        fields = dict(attrs)
        _, hidden, article = self.stack[-1]
        hidden = (hidden or tag in _SKIP or "hidden" in fields
                  or fields.get("aria-hidden") == "true"
                  or bool(re.search(r"display\s*:\s*none|visibility\s*:\s*hidden",
                                    fields.get("style") or "", re.I)))
        classes = (fields.get("class") or "").lower().split()
        article = (article or tag == "article" or fields.get("id") == "ContentBody"
                   or bool({"trs_editor", "trs_ueditor", "article_con"}.intersection(classes)))
        self.stack.append((tag, hidden, article))
        if not hidden and article and self.body is None:
            self.body = []
        if not hidden and tag == "p":
            self.paragraph = []

    def handle_data(self, data):
        if self.paragraph is not None and not self.stack[-1][1]:
            self.paragraph.append(data)

    def handle_endtag(self, tag):
        if self.stack[-1][0] != tag:
            return
        _, hidden, article = self.stack.pop()
        if tag == "p" and not hidden and self.paragraph is not None:
            text = " ".join("".join(self.paragraph).split())
            self.paragraph = None
            if (len(text) >= 20 and re.search(r"[\u4e00-\u9fff]", text)
                    and not re.match(r"^[（(]?(文章来源|原标题|责任编辑|免责声明)", text)):
                paragraphs = self.body if article else self.other
                paragraphs.append(text)

    def excerpt(self):
        paragraphs = self.body if self.body is not None else self.other
        text = " ".join(paragraphs)
        if len(text) <= 300:
            return text
        stop = max(text.rfind(mark, 179, 300) for mark in "。！？")
        return text[:stop + 1] if stop >= 0 else text[:299] + "…"


def _fetch(host, path):
    # Connect to the configured host directly. HTTPConnection never follows Location.
    connection = HTTPSConnection(host, timeout=3)
    try:
        connection.request("GET", path, headers={"User-Agent": "Mozilla/5.0 (FundDesk)"})
        with connection.getresponse() as response:
            if response.status != 200 or response.headers.get_content_type() != "text/html":
                return ""
            raw = response.read(512 * 1024)
    finally:
        connection.close()
    # A long page can end mid-character at the read limit.
    try:
        page = getincrementaldecoder("utf-8")().decode(raw)
    except UnicodeDecodeError:
        page = getincrementaldecoder("gb18030")().decode(raw)
    parser = _Paragraphs()
    parser.feed(page)
    parser.close()
    return parser.excerpt()


def _priority(item):
    topic = item.get("topic")
    dealing = topic == "场内折溢价" or bool(news._DEALING.search(item.get("title") or ""))
    return item.get("date") or "", dealing, topic in news._MACRO


def enrich(items: list[dict], limit=4) -> list[dict]:
    """Try at most limit articles, giving each source a turn before repeats."""
    result = [dict(item) for item in items]
    first, rest = [], []
    hosts, urls = set(), set()
    for item in sorted(result, key=_priority, reverse=True):
        host, url = _HOSTS.get(item.get("source")), item.get("url")
        if not host or not isinstance(url, str) or not url.startswith(f"https://{host}/"):
            continue
        if url in urls:
            continue
        urls.add(url)
        queue = rest if host in hosts else first
        queue.append((item, host, url.removeprefix(f"https://{host}")))
        hosts.add(host)

    for item, host, path in (first + rest)[:max(0, limit)]:
        if "excerpt" in item:
            continue
        try:
            excerpt = _fetch(host, path)
        except (OSError, HTTPException, ValueError):
            continue
        if excerpt:
            item["excerpt"] = excerpt
    return result
