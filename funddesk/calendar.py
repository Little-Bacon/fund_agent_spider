"""Beijing clock and indicative mainland fund dealing dates."""

from datetime import date, datetime, timedelta, timezone

CHINA = timezone(timedelta(hours=8))
DAY = timedelta(days=1)
# https://www.sse.com.cn/disclosure/announcement/general/c/c_20251222_10802507.shtml
CLOSURES = {
    2026: [(101, 103), (215, 223), (404, 406), (501, 505), (619, 621),
           (925, 927), (1001, 1007)],
}


def now():
    return datetime.now(CHINA)


def trading_day(d):
    md = d.month * 100 + d.day
    return d.weekday() < 5 and not any(a <= md <= b for a, b in CLOSURES.get(d.year, []))


def calendar(at):
    today = at.date()
    minutes = at.hour * 60 + at.minute
    is_open = trading_day(today)
    if not is_open:
        status = "休市"
    elif minutes >= 900:
        status = "已收盘"
    elif minutes < 570:
        status = "待开盘"
    elif 690 <= minutes < 780:
        status = "午间休市"
    else:
        status = "交易中"
    target = today if minutes < 900 else today + DAY
    while not trading_day(target):
        target += DAY
    # A published same-day NAV is often unavailable until late evening.
    expected = today if is_open and at.hour >= 19 else today - DAY
    while not trading_day(expected):
        expected -= DAY
    return dict(today=str(today), time=at.strftime("%H:%M"), status=status,
                target=str(target), expected=str(expected),
                verified=all(d.year in CLOSURES for d in (today, target)))


def due_slot(at, enhanced=False):
    """Return one idempotent refresh slot, including a catch-up on restart."""
    today = at.date()
    hm = at.strftime("%H:%M")
    if enhanced and trading_day(today):
        if hm >= '21:30':
            return f"{today} 21:30"
        if hm >= '14:00':
            return f"{today} 14:00"
    if hm >= '14:30' and trading_day(today):
        return f"{today} 14:30"
    if hm >= '08:00':
        return f"{today} 08:00"
    previous = today - DAY
    if enhanced and trading_day(previous):
        return f"{previous} 21:30"
    return f"{previous} " + ("14:30" if trading_day(previous) else "08:00")


def valid_day(value, today):
    try:
        d = date.fromisoformat(value)
    except (ValueError, TypeError):
        raise ValueError("日期应为 YYYY-MM-DD") from None
    if d > today or d < date(1990, 1, 1) or str(d) != value:
        raise ValueError("日期应在 1990 年至今天之间")
    return value
