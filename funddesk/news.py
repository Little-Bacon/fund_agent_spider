"""Collect dated headlines, and match them to reading notes without a language model."""

import logging
import re
from datetime import datetime
from html.parser import HTMLParser
from http.client import HTTPException
from urllib.parse import urljoin, urlsplit
from urllib.request import Request, urlopen

from .calendar import CHINA, now as beijing_now


_SOURCES = (
    ("国家发改委", "https://www.ndrc.gov.cn/xwdt/xwfb/", 3),
    ("天天基金", "https://fund.eastmoney.com/a/cjjyw.html", 12),
    ("中国人民银行", "https://www.pbc.gov.cn/goutongjiaoliu/113456/113469/index.html", 3),
    ("国家统计局", "https://www.stats.gov.cn/sj/zxfb/", 6),
    ("上交所", "https://www.sse.com.cn/aboutus/mediacenter/hotandd/", 2),
)

# Specific themes take precedence over generic words such as ETF, 基金 and 投资.
# Each note poses questions about the theme, without inferring the article's position.
_TOPICS = {
    "货币政策": ("降准|降息|加息|(?<![毛净股])利率|逆回购|LPR|MLF|货币政策|美联储",
             "先区分政策利率和市场利率。其他条件相同时，市场利率上升会压低存量固定利率债券的价格。"),
    "信用环境": ("社融|社会融资|金融统计|信贷|贷款|M2",
             "拆开看居民、企业和政府的融资变化。企业中长期贷款能帮助判断企业是否有扩大投资的意愿。"),
    "普惠金融": ("普惠金融|小微企业",
             "结合报告期看小微企业的贷款覆盖面、利率和逾期率。融资更容易和还款能力增强需要分别验证。"),
    "物价": ("CPI|PPI|居民消费价格|工业生产者|通胀|通缩",
           "CPI 看居民消费价格，PPI 看工业品出厂价格。比较原料和成品价格变化，判断企业能否转嫁成本。"),
    "经济景气": ("经济运行|生产总值|GDP|PMI|采购经理|工业增加值|工业企业利润|固定资产投资",
             "先分清同比和环比。前者比较去年同期，后者比较上一期。再看订单、生产和利润是否同向变化。"),
    "地产": ("住宅|楼市|房价|房企|住房|地产",
           "对比销售、开工和竣工。销售回款关系到房企现金流，开工和竣工分别影响建材和家居需求。"),
    "场内折溢价": ("ETF.*[折溢]价|二级市场.*[折溢]价",
              "溢价指场内价格高于净值。溢价收窄时，即使净值持平，场内买入者也可能亏损。先核对公告中的基金代码和交易渠道。"),
    "海外市场": ("QDII|汇率|外汇|纳指|纳斯达克|美股|标普|跨境ETF|人民币[升贬]",
             "境外资产要同时看当地市场和汇率。再核对所持份额的限购公告、境外休市安排和净值日期。"),
    "港股": ("恒生|港股|港交所|恒指|南向资金",
           "比较港股行业权重和成分股盈利，再看汇率。核对基金是否对冲汇率风险，以及两地开市安排。"),
    "芯片": ("芯片|半导体|光刻|集成电路|存储器",
           "设备订单、芯片库存和终端销量处在产业链不同环节。核对基金重仓的是设备商、制造商还是设计公司。"),
    "科技": ("人工智能|算力|机器人|AI|软件|计算机|科技|通信|数据中心|数字经济|科创|消费电子|游戏",
           "把技术进展、客户订单和确认收入分开看。结合基金季报核对相关公司的权重和估值。"),
    "医药": ("医疗|医药|创新药|医保|生物制药|中药|健康",
           "药品获批、进入医保和销售放量是不同阶段。关注实际售价、销量和研发投入如何影响盈利。"),
    "新能源": ("新能源|锂电|电池|光伏|风电|储能|电动车|电动汽车",
            "销量扩张时，产品价格也可能下降。把出货量、毛利率和库存放在一起看，区分上游材料与下游整机。"),
    "能源电力": ("能源生产|电力|绿电|电价|发电|核电",
             "看产量时也要看售电价格和燃料成本。对照基金持仓，区分发电运营商和设备制造商。"),
    "农业": ("农业|粮食|农产品|养殖|畜牧|生猪",
           "丰收时也可能出现价格下跌。把产量、销售价格和投入成本放在一起看，再核对重仓企业的业务结构。"),
    "资源": ("有色|煤炭|原油|成品油|石油|矿业|稀土|钢铁|大宗商品|资源股|资源精选",
           "原料涨价对资源生产商和下游使用者的影响可能相反。先查基金重仓的产业环节及企业成本。"),
    "贵金属": ("黄金(?!周)|白银|金价|贵金属",
            "区分跟踪金价的产品和持有矿企股票的基金。后者还受开采成本、产量和经营风险影响。"),
    "消费": ("消费|白酒|食品|饮料|零售|家电|旅游|免税|餐饮|内需",
           "把销售额拆成销量和单价，再看渠道库存。行业整体回暖时，也要核对重仓企业的毛利率与市场份额。"),
    "债券": ("债券|国债|债市|债基|纯债|信用债|转债|短债|长债|固收",
           "先看债基的久期和信用评级。久期越长，净值通常越容易受市场利率变化影响。还要查是否持有股票或可转债。"),
    "金融": ("券商|银行业|保险|证券公司|金融业",
           "银行看息差和不良贷款，券商看成交和融资活动，保险看保费及投资回报。先核对基金重仓哪一类机构。"),
    "红利": ("红利资产|红利策略|红利基金|股息|红利指数|红利低波",
           "股价下跌也能抬高历史股息率。检查企业自由现金流和分红持续性，再看基金是否集中在少数行业。"),
    "基金分红": ("基金分红|分红公告|红包雨",
             "基金分红后单位净值会相应降低。比较分红前后收益时，记得把现金分红或再投资份额计入总资产。"),
    "政策": ("经济工作会议|财政政策|专项债|发展改革|中央财办|国务院|民营企业|稳增长|两会",
           "区分会议方向、正式文件和资金落地。先查政策覆盖对象、执行日期和预算，再看企业能否获得订单。"),
    "宽基指数": ("宽基|沪深300|上证50|中证[0-9]+|创业板|A股|大盘",
             "指数涨跌可能受少数权重股影响。对照行业分布和上涨家数，观察行情覆盖面。成交放大也可能伴随卖出。"),
    "基金市场": ("ETF|基金|公募|申购|赎回|净值|上交所|深交所|证监会|资本市场",
             "先确认涉及的产品和份额类别。场内 ETF 的交易价格可能偏离净值，场外申赎要看对应基金的公告和规则。"),
}


def enrich(item: dict) -> dict:
    """Attach a theme and an educational prompt to a headline, including manual entries."""
    title = item["title"].upper()
    for topic, (pattern, note) in _TOPICS.items():
        if re.search(pattern, title):
            return {**item, "topic": topic, "explanation": note}
    return {**item, "topic": "财经观察",
            "explanation": "阅读原文，核实时间、涉及的行业和数据口径。对照基金季报检查实际持仓，避免只凭标题推测净值。"}


_MACRO = {"货币政策", "信用环境", "物价", "经济景气", "政策", "宽基指数"}


_DEALING = re.compile("暂停.{0,8}(?:申购|赎回|申赎)|限购|限制.{0,5}申购|暂停交易|终止上市|清盘")
_RESUMED = re.compile("解除|恢复|取消|不再|未暂停|不限购|放开限购")


def dealing_notice(name, code, items):
    """Only flag specific titles. A sector headline is not a fund announcement."""
    for item in items:
        title = item["title"]
        if ((len(name) >= 6 and name != code and name in title)
                or re.search(r"(?<![0-9])" + re.escape(code) + r"(?![0-9])", title)):
            if _RESUMED.search(title):
                return None
            if _DEALING.search(title):
                return item
    return None


def related(name: str, items: list[dict]) -> list[dict]:
    """Prefer explicit themes in the fund name, then broad economic context."""
    themes = {topic for topic, (pattern, _) in _TOPICS.items()
              if topic != "基金市场" and re.search(pattern, name.upper())}
    if "红利" in name:
        themes.add("红利")
    if re.search("债|货币", name):
        themes.update(("货币政策", "债券"))
    if re.search("银行|证券(?!投资基金)|金融", name):
        themes.update(("金融", "信用环境"))
    relevant = themes | _MACRO
    matches = [item for item in items if item["topic"] in relevant]
    matches.sort(key=lambda item: (item["topic"] in themes, item["date"]), reverse=True)
    selected = {}
    for item in matches:
        selected.setdefault(item["topic"], item)
        if len(selected) == 3:
            break
    return list(selected.values())


class _Headlines(HTMLParser):
    """All five lists put a titled link and a publication date in the same row."""

    def __init__(self, source, url, now):
        super().__init__()
        self.source, self.url, self.now = source, url, now
        self.items = []
        self.row = None

    def handle_starttag(self, tag, attrs):
        if tag in ("li", "td", "dd"):
            self.row = tag
            self.title = self.href = self.day = None
        elif self.row and tag == "a":
            fields = dict(attrs)
            if fields.get("title") and fields.get("href"):
                self.title = " ".join(fields["title"].split())
                self.href = fields["href"]

    def handle_data(self, data):
        if not self.row:
            return
        value = data.strip().replace("/", "-")
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}( \d{2}:\d{2})?", value):
            try:
                published = datetime.fromisoformat(value).replace(tzinfo=CHINA)
            except ValueError:
                return
            if published <= self.now and (self.now.date() - published.date()).days < 14:
                self.day = published.date().isoformat()

    def handle_endtag(self, tag):
        if tag != self.row:
            return
        self.row = None
        if self.day and self.title and len(self.title) <= 240 and self.href:
            link = urljoin(self.url, self.href)
            parts = urlsplit(link)
            if parts.scheme == "https" and parts.netloc == urlsplit(self.url).netloc:
                self.items.append(enrich(dict(title=self.title, date=self.day,
                                              url=link, source=self.source)))


def _collect(source, url, now):
    try:
        req = Request(url, headers={"User-Agent": "Mozilla/5.0 (FundDesk)"})
        with urlopen(req, timeout=5) as response:
            content = response.read(512 * 1024)
        try:
            html = content.decode("utf-8")
        except UnicodeDecodeError:
            html = content.decode("gb18030")
        parser = _Headlines(source, url, now)
        parser.feed(html)
        parser.close()
        return parser.items
    except (OSError, HTTPException, ValueError) as exc:
        logging.warning("无法读取%s新闻列表：%s", source, exc)
        return []


def fetch() -> list[dict]:
    """Keep a mix of official releases and fund news, latest 14 Beijing dates only."""
    now = beijing_now()
    result, titles, links = [], set(), set()
    limits = {source: limit for source, _, limit in _SOURCES}
    topics = {source: set() for source in limits}
    rows = [item for source, url, _ in _SOURCES for item in _collect(source, url, now)]
    for item in sorted(rows, key=lambda row: row["date"], reverse=True):
        source = item["source"]
        if (not _DEALING.search(item["title"]) and not _RESUMED.search(item["title"])
                and (len(topics[source]) >= limits[source] or item["topic"] in topics[source])):
            continue
        title = re.sub(r"\W+", "", item["title"]).upper()
        if not title or title in titles or item["url"] in links:
            continue
        titles.add(title)
        links.add(item["url"])
        topics[source].add(item["topic"])
        result.append(item)
    if not result:
        raise RuntimeError("新闻源不可用或近 14 天内没有可核验的标题")
    return result[:60]
