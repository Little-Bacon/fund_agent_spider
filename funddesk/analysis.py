"""Daily fund review using published NAV observations only. Rates are percentage points."""

from datetime import date
from math import isfinite, sqrt
from statistics import fmean, stdev
from typing import NamedTuple


class _Rule(NamedTuple):
    max_gain: int
    max_drawdown: int
    max_weight: int


# Illustrative review thresholds, not fitted parameters or position targets.
_RULES = {
    "careful": _Rule(3, 5, 20),
    "balanced": _Rule(5, 8, 30),
    "active": _Rule(8, 12, 40),
}


def _series(history):
    """Build a forward total-return index, resetting after a long data outage."""
    days, prices, changes = [], [], []
    previous_nav = None
    for row in history:
        day, nav = date.fromisoformat(row["date"]), row["nav"]
        if days and not 0 < (day - days[-1]).days <= 12:
            days, prices, changes = [], [], []
        if not prices:
            prices.append(nav)
        else:
            # Source returns usually account for distributions. Raw NAV ratios may not.
            change = row.get("change")
            if change is None or not isfinite(change) or change <= -100:
                change = (nav / previous_nav - 1) * 100
            changes.append(change)
            prices.append(prices[-1] * (1 + change / 100))
        days.append(day)
        previous_nav = nav
    return days, prices, changes


def _metrics(prices, i):
    """Only inspect data through i so the very same rule can be replayed."""
    def period_return(n):
        return round((prices[i] / prices[i - n] - 1) * 100, 8) if i >= n else None

    def average(n):
        return fmean(prices[i - n + 1:i + 1]) if i + 1 >= n else None

    peak = max(prices[max(0, i - 59):i + 1]) if i >= 1 else None
    return {
        "r5": period_return(5),
        "r20": period_return(20),
        "r60": period_return(60),
        "ma5": average(5),
        "ma20": average(20),
        "drawdown": round((prices[i] / peak - 1) * 100, 8) if peak else None,
        "volatility": None,
    }


def _entry(price, m, rule):
    return (
        price > m["ma20"] and m["ma5"] > m["ma20"]
        and m["r20"] > 0 and 0 < m["r5"] <= rule.max_gain
        and -m["drawdown"] < rule.max_drawdown
    )


def _exit_reason(price, m, rule):
    if -m["drawdown"] >= rule.max_drawdown:
        return f"已从近期高点回撤 {abs(m['drawdown']):.2f}%，触及 {rule.max_drawdown}% 提醒线。"
    if price < m["ma20"] and m["ma5"] < m["ma20"] and m["r5"] < 0:
        return "净值和 5 日均线都低于 20 日均线，近 5 日下跌。"
    return None


def _validation(days, prices, rule, *, exit_signal=False):
    # A signal observed after publication cannot buy at that day's closing NAV.
    # Skip overlapping evaluation windows and incomplete trades at the right edge.
    returns = []
    i = 20
    while i + 21 < len(prices):
        buy, end = i + 1, i + 21
        matches = _exit_reason if exit_signal else _entry
        if (days[i] - days[i - 20]).days <= 45 and matches(prices[i], _metrics(prices, i), rule):
            returns.append(round((prices[end] / prices[buy] - 1) * 100, 8))
            i = end
        else:
            i += 1
    n = len(returns)
    if exit_signal:
        note = "从退出信号的下一净值日起，观察继续持有 20 个净值日的结果，样本不重叠。"
    else:
        note = "仅回看趋势买点，按下一净值日买入，持有 20 个净值日，样本不重叠。"
    note += "正收益占比和平均收益未扣申赎费，未模拟交易限制、仓位及新闻筛选。"
    if n < 5:
        note += "样本不足 5 次，参考价值有限。"
    return {
        "samples": n,
        "win_rate": round(sum(r > 0 for r in returns) * 100 / n, 2) if n else None,
        "mean_return": round(fmean(returns), 2) if n else None,
        "description": note,
    }


def _news_context(news_items):
    if not news_items:
        return "近期没有匹配到相关报道，本次只看净值和已录入的持仓。"
    item = news_items[0]
    return f"关注「{item['topic']}」相关报道《{item['title']}》。{item['explanation']}"


def _signal(price, m, rule, held, capped, recent):
    """Evaluate only a current, sufficiently dense series. Risk checks come first."""
    alert = _exit_reason(price, m, rule)
    if alert:
        if not held:
            return "观察", "neutral", alert
        if recent:
            return "核对费率", "wait", alert
        return "考虑减仓", "sell", alert
    if capped:
        return "持有", "neutral", "单只占比较高，先核对组合是否过于集中。"
    if _entry(price, m, rule):
        return "关注买点", "buy", "短中期趋势向上，近 5 日涨幅还在观察范围内。"

    if m["r5"] > rule.max_gain:
        summary = f"近 5 日上涨 {m['r5']:.2f}%，超过 {rule.max_gain}% 的追高提醒线。"
    elif m["r5"] <= 0 and m["r20"] > 0:
        summary = "近 20 日仍有涨幅，等待近 5 日表现重新转正。"
    elif m["r20"] <= 0:
        summary = "近 20 日尚无正收益，等待中期趋势改善。"
    else:
        summary = "等待净值和 5 日均线都站上 20 日均线。"
    return ("持有" if held else "观察"), "neutral", summary


def analyze(history, position, weight, risk, stale, news_items):
    """Explain the latest signal. Caller supplies valid, ascending daily NAVs."""
    rule = _RULES.get(risk, _RULES["balanced"])
    days, prices, changes = _series(history)
    m = _metrics(prices, len(prices) - 1)
    low_frequency = len(days) >= 21 and (days[-1] - days[-21]).days > 45
    ready = len(prices) >= 21 and not low_frequency
    if ready:
        m["volatility"] = round(stdev(changes[-20:]) * sqrt(250), 2)

    entry = ("净值和 5 日均线均高于 20 日均线，近 20 日上涨，近 5 日也上涨"
             f"且涨幅不超过 {rule.max_gain}%，回撤不足 {rule.max_drawdown}%，"
             f"单只占比低于 {rule.max_weight}%。")
    exit_rule = (f"从近期高点回撤达到 {rule.max_drawdown}%，"
                 "或净值和 5 日均线均低于 20 日均线且近 5 日下跌。")
    reasons = []
    if not prices:
        reasons.append("没有可用的单位净值。")
    elif low_frequency:
        reasons.append("最近 21 条净值跨越 45 天以上，无法按日频规则解读。")
    elif not ready:
        reasons.append(f"目前只有 {len(prices)} 条连续净值，至少需要 21 条。")
    else:
        # Rescale for display only. Signals and simulations use the forward index.
        scale = history[-1]["nav"] / prices[-1]
        reasons.append(f"近 5 日 {m['r5']:+.2f}%，近 20 日 {m['r20']:+.2f}%。"
                       f"最新净值 {history[-1]['nav']:.4f}，5 日和 20 日复权均线分别为"
                       f" {m['ma5'] * scale:.4f} 和 {m['ma20'] * scale:.4f}。")
        reasons.append(f"较近 {min(60, len(days))} 个净值日的高点回撤 {abs(m['drawdown']):.2f}%，"
                       f"本档提醒线为 {rule.max_drawdown}%。")

    held = position is not None
    capped = held and weight is not None and weight >= rule.max_weight
    age = None
    if held and prices:
        if position.get("bought"):
            age = (days[-1] - date.fromisoformat(position["bought"])).days
        comparison = f"占已录入持仓 {weight:.1f}%" if weight is not None else "持仓占比暂不可用"
        if position.get("cost") and (age is None or age >= 0):
            difference = (history[-1]["nav"] / position["cost"] - 1) * 100
            comparison += f"，单位净值较成本 {difference:+.2f}%（未单独计入现金分红）"
        if capped:
            comparison += f"，已到 {rule.max_weight}% 的集中度提醒线"
        reasons.append(comparison + "。")

    reasons.append(_news_context(news_items))
    caution = "请核对开放日、限购和赎回费。新闻只提供背景，历史信号不能保证收益。"
    recent = age is not None and 0 <= age < 7
    if recent:
        caution = (f"截至净值日距录入的买入日仅 {age} 天，短期赎回费用可能较高。"
                   "请按平台各笔确认日期和实际费率核对。")

    if stale or not ready or (age is not None and age < 0):
        action, tone = "等待更新", "wait"
        if stale:
            summary = "缺少近期净值，仅展示历史数据和规则。"
        elif not ready:
            summary = "日频净值样本不足，暂不判断买卖时机。"
        else:
            summary = "买入日晚于最新净值日，等待新净值公布。"
    else:
        action, tone, summary = _signal(prices[-1], m, rule, held, capped, recent)

    for key in ("ma5", "ma20"):
        if m[key] is not None:
            m[key] = round(m[key] * history[-1]["nav"] / prices[-1], 6)
    return {
        "action": action, "tone": tone, "summary": summary, "reasons": reasons,
        "entry": entry, "exit": exit_rule, "caution": caution,
        "metrics": m, "validation": _validation(days, prices, rule),
        "exit_validation": _validation(days, prices, rule, exit_signal=True),
    }


def daily_plan(funds):
    """Pick one review priority. An open position's risk takes precedence over entries."""
    held = [f for f in funds if f["position"]]
    waiting = [f for f in held if f["analysis"]["tone"] == "wait"]
    reduce = [f for f in held if f["analysis"]["tone"] == "sell"]
    entries = [f for f in funds if f["analysis"]["tone"] == "buy"]
    focus = None
    if waiting:
        focus = next((f for f in waiting if f["stale"] or f["value"] is None), waiting[0])
        reason = "有持仓需要核实净值、公告或赎回费用。今天先核对信息，暂停新增计划。"
    elif reduce:
        focus = max(reduce, key=lambda f: f["weight"])
        reason = "先检查持仓风险。多只触及退出条件时，优先复核市值占比最高的一只。"
    elif entries:
        focus = min(entries, key=lambda f: f["analysis"]["metrics"]["volatility"])
        reason = "符合趋势条件的基金中，优先复核近 20 日波动较低的一只。波动较低不代表未来更安全。"
    else:
        reason = "暂无需要处理的信号，今天可以不交易。" if funds else "请先添加基金。"
    return dict(code=focus["code"] if focus else None, reason=reason,
                entries=len(entries), reduce=len(reduce), waiting=len(waiting))
