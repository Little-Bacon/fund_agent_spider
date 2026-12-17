"""Single-user local data. One short SQLite transaction per edit, never over HTTP I/O."""

import json
import math
import re
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import urlsplit

from . import news
from .calendar import valid_day

ROOT = Path(__file__).resolve().parent.parent
RISK = {"careful": "谨慎", "balanced": "均衡", "active": "积极"}
LIMIT = 80


def encode(data):
    return json.dumps(data, ensure_ascii=False, allow_nan=False, separators=(",", ":"))


def read(path, default):
    if not path.exists():
        return default
    return json.loads(path.read_text(encoding="utf-8"))


def code_of(value):
    if not isinstance(value, str) or not re.fullmatch(r"[0-9]{6}", value):
        raise ValueError("请输入六位数字基金代码")
    return value


def positive(value, label, maximum):
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        raise ValueError(f"请填写{label}") from None
    if isinstance(value, bool) or not math.isfinite(number) or not 0.000001 <= number <= maximum:
        raise ValueError(f"{label}超出有效范围")
    return number


def position_of(data, today):
    if not isinstance(data, dict):
        raise ValueError("请填写持仓数据")
    bought = data.get("bought", "")
    return dict(shares=positive(data.get("shares"), "持有份额", 1e10),
                cost=positive(data.get("cost"), "每份成本", 1e5),
                bought=valid_day(bought, today) if bought != "" else "")


def put(db, key, value):
    db.execute("INSERT OR REPLACE INTO meta VALUES (?, ?)", (key, encode(value)))


def get(db, key, default=None):
    row = db.execute("SELECT content FROM meta WHERE key=?", (key,)).fetchone()
    return json.loads(row[0]) if row else default


class Store:
    def __init__(self, path, root=ROOT):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        with self.connect() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS funds(
                    code TEXT PRIMARY KEY, position TEXT, quote TEXT, error TEXT);
                CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY, content TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS reports(day TEXT PRIMARY KEY, body TEXT NOT NULL);
            """)
            if not get(db, "initialized"):
                codes = read(root / "data/fund.json", read(root / "config.json", {})).get("funds", [])
                seed = read(root / "data/nav_seed.json", {})
                for code in list(dict.fromkeys(codes))[:LIMIT]:
                    db.execute("INSERT INTO funds(code,quote) VALUES (?,?)",
                               (code_of(code), encode(seed.get(code))))
                put(db, "news", read(root / "data/news_seed.json", []))
                put(db, "initialized", True)

    @contextmanager
    def connect(self):
        db = sqlite3.connect(self.path, timeout=5)
        db.row_factory = sqlite3.Row
        try:
            with db:
                yield db
        finally:
            db.close()

    def read_all(self):
        with self.connect() as db:
            db.execute("BEGIN")
            rows = db.execute("SELECT * FROM funds ORDER BY position IS NULL, rowid").fetchall()
            funds = [dict(code=row["code"], position=json.loads(row["position"] or "null"),
                          quote=json.loads(row["quote"] or "null"), error=row["error"])
                     for row in rows]
            meta = {k: json.loads(v) for k, v in db.execute("SELECT * FROM meta")}
            reports = [r[0] for r in db.execute("SELECT day FROM reports ORDER BY day DESC LIMIT 90")]
            return funds, meta, reports

    def edit(self, kind, data, today):
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            if kind == "preferences":
                risk = data.get("risk")
                auto = data.get("auto")
                if not isinstance(risk, str) or risk not in RISK or not isinstance(auto, bool):
                    raise ValueError("设置无效")
                put(db, "risk", risk)
                put(db, "auto", auto)
                return
            if kind == "news":
                title = data.get("title")
                url = data.get("url", "")
                if not isinstance(title, str) or not 4 <= len(title.strip()) <= 160:
                    raise ValueError("请输入 4 至 160 字的新闻标题")
                if url and (not isinstance(url, str) or len(url) > 600 or
                            urlsplit(url).scheme != "https" or not urlsplit(url).hostname):
                    raise ValueError("来源链接需要以 https:// 开头")
                item = news.enrich(dict(title=title.strip(), url=url or "",
                                        date=valid_day(data.get("date"), today), source="手动添加"))
                manual = [i for i in get(db, "manual", []) if i["title"] != item["title"]]
                put(db, "manual", [item, *manual][:30])
                return
            if kind == "delete-news":
                put(db, "manual", [i for i in get(db, "manual", []) if i["title"] != data.get("title")])
                return
            code = code_of(data.get("code"))
            row = db.execute("SELECT * FROM funds WHERE code=?", (code,)).fetchone()
            if kind == "remove":
                if row and row["position"]:
                    raise ValueError("请先清除这只基金的持仓")
                db.execute("DELETE FROM funds WHERE code=?", (code,))
                return
            if kind == "clear":
                db.execute("UPDATE funds SET position=NULL WHERE code=?", (code,))
                return
            if kind not in ("watch", "position"):
                raise ValueError("不支持的操作")
            if row is None:
                if db.execute("SELECT count(*) FROM funds").fetchone()[0] >= LIMIT:
                    raise ValueError(f"最多同时跟踪 {LIMIT} 只基金")
                db.execute("INSERT INTO funds(code) VALUES (?)", (code,))
            elif kind == "watch":
                raise ValueError("这只基金已在自选列表")
            if kind == "position":
                pos = position_of(data, today)
                db.execute("UPDATE funds SET position=? WHERE code=?", (encode(pos), code))
            if not row or not json.loads(row["quote"] or "null"):
                return code

    def save_quote(self, code, quote):
        with self.connect() as db:
            row = db.execute("SELECT quote FROM funds WHERE code=?", (code,)).fetchone()
            if not row:
                return
            previous = json.loads(row[0] or "null")
            if previous and previous["history"][-1]["date"] > quote["history"][-1]["date"]:
                raise ValueError("数据源返回旧净值，已保留缓存")
            db.execute("UPDATE funds SET quote=?, error=NULL WHERE code=?", (encode(quote), code))

    def save_report(self, day, body):
        with self.connect() as db:
            db.execute("INSERT OR IGNORE INTO reports VALUES (?,?)", (day, body))
            db.execute("DELETE FROM reports WHERE day NOT IN (SELECT day FROM reports ORDER BY day DESC LIMIT 90)")
