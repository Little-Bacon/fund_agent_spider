"""Local, forward-only observations of the daily plan. These are not trades."""

from .analysis import _series
from .calendar import CHINA, DAY, GENERATE_AT, trading_day


def init(db):
    db.execute("""
        CREATE TABLE IF NOT EXISTS reviews(
            day TEXT PRIMARY KEY, code TEXT, name TEXT, action TEXT NOT NULL,
            tone TEXT NOT NULL, summary TEXT NOT NULL, nav REAL, r5 REAL, r20 REAL,
            status TEXT NOT NULL, aligned INTEGER)
    """)


def record(store, state, at):
    """Freeze the first 14:20–14:59 Beijing plan, including a decision to wait."""
    at = at.astimezone(CHINA)
    if not GENERATE_AT <= at.strftime("%H:%M") < "15:00" or not trading_day(at.date()):
        return False
    day = str(at.date())
    if state["clock"]["today"] != day:
        return False
    plan = state["plan"]
    focus = next((f for f in state["funds"] if f["code"] == plan["code"]), None)
    action, tone, reason, status = "观察", "neutral", plan["reason"], "仅观察"
    # A same-day close could also affect weights or the choice among candidates.
    if any(f["latest"] and f["latest"]["date"] >= day for f in state["funds"]):
        focus = None
        reason = "收盘前出现当日或更晚的净值，跳过方向判断。"
    elif focus:
        analysis = focus["analysis"]
        reason = analysis["summary"]
        if analysis["tone"] in ("buy", "sell"):
            action, tone = analysis["action"], analysis["tone"]
            status = "等待决策日净值"
    with store.connect() as db:
        result = db.execute("""
            INSERT INTO reviews(day, code, name, action, tone, summary, status)
            VALUES (?, ?, ?, ?, ?, ?, ?) ON CONFLICT(day) DO NOTHING
        """, (day, focus and focus["code"], focus and focus["name"], action, tone, reason, status))
        return result.rowcount == 1


def _outcome(row, history, through):
    """Start at the actual decision-day NAV. Never shift a missing base forward."""
    day = row["day"]
    nav, r5 = row["nav"], row["r5"]
    if history is None:
        return nav, r5, None, "已移出自选，暂停跟踪", None
    cutoff = str(through)
    window = [r for r in history if day <= r["date"] <= cutoff][:21]
    if not window or window[0]["date"] != day:
        if nav is not None:
            status = "历史净值不全"
        elif window or cutoff > day:
            status = "缺少决策日净值"
        else:
            status = "等待决策日净值"
        return nav, r5, None, status, None

    nav = window[0]["nav"]
    # Evaluate the horizons separately so a later outage cannot erase day five.
    note = ""
    for n in (5, 20):
        segment = window[:n + 1]
        days, prices, _ = _series(segment)
        if len(days) != len(segment) or (len(days) <= n and (through - days[-1]).days > 12):
            return nav, r5, None, "净值数据中断" + note, None
        if len(days) <= n:
            return nav, r5, None, f"等待第 {n} 个净值日" + note, None
        if any(r.get("change") is None for r in segment[1:]):
            note = "（部分按单位净值估算）"
        change = round((prices[-1] / prices[0] - 1) * 100, 8)
        if n == 5:
            r5 = change

    aligned = change > 0 if row["tone"] == "buy" else change < 0
    status = "20 日持平" if change == 0 else ("方向一致" if aligned else "方向相反")
    return nav, r5, change, status + note, int(aligned)


def evaluate(store, state, at):
    """Resolve pending observations from published NAVs only, through this refresh."""
    at = at.astimezone(CHINA)
    through = at.date() if at.hour >= 15 else at.date() - DAY
    histories = {f["code"]: f["history"] for f in state["funds"]}
    with store.connect() as db:
        rows = db.execute("""
            SELECT * FROM reviews WHERE tone IN ('buy', 'sell') AND r20 IS NULL AND day <= ?
        """, (str(through),)).fetchall()
        for row in rows:
            values = _outcome(row, histories.get(row["code"]), through)
            if values == (row["nav"], row["r5"], row["r20"], row["status"], row["aligned"]):
                continue
            db.execute("""
                UPDATE reviews SET nav=?, r5=?, r20=?, status=?, aligned=?
                WHERE day=? AND r20 IS NULL
            """, (*values, row["day"]))


def summary(store, limit=30):
    """Count all completed windows. Buys align on rises, reductions on falls, ties on neither."""
    with store.connect() as db:
        db.execute("BEGIN")
        completed, aligned = db.execute(
            "SELECT count(aligned), coalesce(sum(aligned), 0) FROM reviews"
        ).fetchone()
        items = [dict(row) for row in db.execute("""
            SELECT day, code, name, action, summary,
                   CASE WHEN nav IS NOT NULL THEN day END AS nav_date, nav, r5, r20, status
            FROM reviews ORDER BY day DESC LIMIT ?
        """, (limit,))]
    return dict(items=items, completed=completed, aligned=aligned)
