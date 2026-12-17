"""天天基金公开净值。所有日期与时间均为北京时间，涨跌幅单位为百分点。"""

import json
import math
import re
from datetime import date, datetime, timedelta
from http.client import HTTPException
from urllib.request import Request, urlopen

from .calendar import CHINA, calendar, now as beijing_now

HISTORY_SIZE = 252
_MAX_BYTES = 4 * 1024 * 1024


def _read(url: str, referer: str, timeout: int = 6) -> str:
    req = Request(url, headers={"Referer": referer, "User-Agent": "Mozilla/5.0"})
    with urlopen(req, timeout=timeout) as response:
        data = response.read(_MAX_BYTES + 1)
    if len(data) > _MAX_BYTES:
        raise ValueError("基金数据过大")
    return data.decode("utf-8-sig")


def _value(script: str, key: str):
    # Only decode JSON literals. Never execute the provider's JavaScript.
    match = re.search(r"\bvar\s+" + key + r"\s*=\s*", script)
    if not match:
        raise ValueError("未找到基金净值数据，请检查代码或稍后重试")
    return json.JSONDecoder().raw_decode(script, match.end())[0]


def _number(raw, *, nav=False) -> float:
    if isinstance(raw, bool) or not isinstance(raw, (int, float, str)):
        raise ValueError("数值缺失")
    try:
        number = float(raw)
    except (ValueError, OverflowError):
        raise ValueError("基金数值异常") from None
    if not math.isfinite(number) or number <= (0 if nav else -100):
        raise ValueError("基金数值异常")
    return number


def _history(script: str, code: str, today: date) -> tuple[str, list[dict]]:
    if _value(script, "fS_code") != code:
        raise ValueError("返回的基金代码不匹配")
    if _value(script, "ishb") is True:
        raise ValueError("货币基金使用每万份收益，暂不支持")
    name = _value(script, "fS_name")
    rows = _value(script, "Data_netWorthTrend")
    if not isinstance(name, str) or not name.strip() or not isinstance(rows, list) or not rows:
        raise ValueError("基金暂无单位净值")
    history = []
    for item in rows[-HISTORY_SIZE:]:
        if not isinstance(item, dict) or not isinstance(item.get("x"), int):
            raise ValueError("净值记录格式异常")
        day = datetime.fromtimestamp(item["x"] / 1000, CHINA).date()
        if day > today or day.year < 1990 or (history and day.isoformat() <= history[-1]["date"]):
            raise ValueError("净值日期异常")
        # Keep published returns (including dividends) separate from raw NAV differences.
        change = item.get("equityReturn")
        history.append({
            "date": day.isoformat(),
            "nav": _number(item.get("y"), nav=True),
            "change": None if change in (None, "", "--") else _number(change),
        })
    return name.strip(), history


def _latest(html: str, code: str, previous: dict, today: date) -> dict | None:
    """晚间详情页可能比走势更新早。仅在首行日期及前一行净值均可核对时补一条。"""
    match = re.search(r"jjjz_" + code + r'\.html">单位净值</a>.{0,60}?(\d{4}-\d{2}-\d{2})\)', html)
    if not match:
        return None
    day = date.fromisoformat(match[1])
    prior = date.fromisoformat(previous["date"])
    if not prior < day <= today or (day - prior).days > 14:
        return None
    table = html.partition("日增长率</th></tr>")[2].partition("</table>")[0]
    rows = re.findall(r"<tr>(.*?)</tr>", table, re.S)
    if len(rows) < 2:
        return None
    current, last = (re.sub("<[^>]+>", " ", row).split() for row in rows[:2])
    if (len(current) == len(last) == 4 and current[0] == day.strftime("%m-%d")
            and last[0] == prior.strftime("%m-%d") and _number(last[1], nav=True) == previous["nav"]
            and current[3].endswith("%")):
        return {"date": day.isoformat(), "nav": _number(current[1], nav=True),
                "change": _number(current[3][:-1])}
    return None


def _estimate(script: str, code: str, now: datetime) -> dict | None:
    match = re.fullmatch(r"\s*jsonpgz\((.*)\);?\s*", script, re.S)
    if not match:
        return None
    data = json.loads(match[1])
    if not isinstance(data, dict) or data.get("fundcode") != code:
        return None
    at = datetime.strptime(data["gztime"], "%Y-%m-%d %H:%M").replace(tzinfo=CHINA)
    if not timedelta(0) <= now - at <= timedelta(minutes=30):
        return None
    return {"time": data["gztime"], "nav": _number(data["gsz"], nav=True),
            "change": _number(data["gszzl"])}


def fetch(code: str) -> dict:
    if not isinstance(code, str) or not re.fullmatch(r"[0-9]{6}", code):
        raise ValueError("请输入六位基金代码")
    page = f"https://fund.eastmoney.com/{code}.html"
    script = _read(f"https://fund.eastmoney.com/pingzhongdata/{code}.js", page)
    now = beijing_now()
    name, history = _history(script, code, now.date())
    clock = calendar(now)
    estimate = None
    # A lagging chart takes priority over a quote. Neither fallback replaces
    # the verified history if the extra request fails.
    try:
        if history[-1]["date"] < clock["expected"]:
            row = _latest(_read(page, page, timeout=3), code, history[-1], now.date())
            if row:
                history = (history + [row])[-HISTORY_SIZE:]
        elif clock["status"] == "交易中" and history[-1]["date"] < clock["today"]:
            url = f"https://fundgz.1234567.com.cn/js/{code}.js"
            estimate = _estimate(_read(url, page, timeout=2), code, now)
    except (OSError, HTTPException, ValueError, KeyError, TypeError, OverflowError):
        pass
    return {"code": code, "name": name, "history": history, "estimate": estimate, "source": page}
