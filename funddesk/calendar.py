"""Beijing clock and indicative mainland fund dealing dates."""

from datetime import date, datetime, timedelta, timezone

# Modern China observes UTC+8 year-round. Never inherit the host's local clock.
CHINA = timezone(timedelta(hours=8), "北京时间")
DAY = timedelta(days=1)
REFRESH_AT = "14:10"
GENERATE_AT = "14:20"
READ_AT = "14:30"
NAV_AT = "21:30"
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
    at = at.astimezone(CHINA)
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


def is_preview(day: date, hm: str, kind: str):
    if kind == "weekly":
        return day.weekday() < 5 or (day.weekday() == 5 and hm < GENERATE_AT)
    return kind == "decision" and hm < GENERATE_AT


def due_slot(at):
    """Return one idempotent refresh slot, including a catch-up on restart."""
    at = at.astimezone(CHINA)
    today = at.date()
    hm = at.strftime("%H:%M")
    if hm < REFRESH_AT:
        today -= DAY
        hm = "23:59"
    slot = NAV_AT if hm >= NAV_AT and trading_day(today) else REFRESH_AT
    return f"{today} {slot}"


def valid_day(value, today):
    try:
        d = date.fromisoformat(value)
    except (ValueError, TypeError):
        raise ValueError("日期应为 YYYY-MM-DD") from None
    if d > today or d < date(1990, 1, 1) or str(d) != value:
        raise ValueError("日期应在 1990 年至今天之间")
    return value
