"""Single-flight, budgeted GPT jobs. The local dashboard never waits for a generation."""

import json
import logging
import threading
from datetime import timedelta

from . import gpt, review
from .calendar import now, trading_day
from .store import code_of, encode, get, put

KINDS = {"morning": "财经早报", "decision": "决策复核", "weekly": "每周复盘", "ask": "基金问答"}
USD = 1_000_000
DEFAULT_LIMIT = 20


def initialize(db):
    review.init(db)
    db.executescript("""
        CREATE TABLE IF NOT EXISTS ai_runs(
            id INTEGER PRIMARY KEY, stamp TEXT NOT NULL, slot TEXT NOT NULL,
            kind TEXT NOT NULL, code TEXT NOT NULL, question TEXT NOT NULL,
            model TEXT NOT NULL, status TEXT NOT NULL, body TEXT DEFAULT '',
            sources TEXT DEFAULT '[]', error TEXT DEFAULT '',
            tokens_in INTEGER DEFAULT 0, tokens_out INTEGER DEFAULT 0,
            charge INTEGER NOT NULL, uncertain INTEGER DEFAULT 0
        );
        CREATE INDEX IF NOT EXISTS ai_slot ON ai_runs(slot);
        CREATE INDEX IF NOT EXISTS ai_month ON ai_runs(stamp);
    """)


def slot_for(at, kind):
    day = at.date()
    hm = at.strftime("%H:%M")
    # Opening a preview early must not cancel a scheduled report with fresher data.
    preview = ((kind == "decision" and trading_day(day) and hm < "14:20")
               or (kind == "morning" and hm < "08:15"))
    if kind == "weekly":
        preview = day.weekday() < 5 or (day.weekday() == 5 and hm < "10:00")
        day -= timedelta(days=day.weekday())
    return f"{day}-{kind}" + ("-preview" if preview else "")


def scheduled(at):
    hm = at.strftime("%H:%M")
    if "08:15" <= hm < "14:00":
        yield "morning"
    if trading_day(at.date()) and "14:20" <= hm < "14:55":
        yield "decision"
    if at.weekday() >= 5 and hm >= "10:00":
        yield "weekly"


def ledger(db, at):
    month = at.strftime("%Y-%m")
    totals = db.execute("""
        SELECT count(*), coalesce(sum(charge),0), coalesce(sum(tokens_in),0),
               coalesce(sum(tokens_out),0),
               coalesce(sum(CASE WHEN uncertain OR status='running' THEN charge ELSE 0 END),0)
        FROM ai_runs WHERE stamp>=? AND stamp<=?
    """, (month, month + "-31 23:59:59")).fetchone()
    return dict(month=month, calls=totals[0], used=totals[1] / USD, tokens_in=totals[2],
                tokens_out=totals[3], reserved=totals[4] / USD, limit=get(db, "ai_limit", DEFAULT_LIMIT),
                auto=get(db, "ai_auto", True))


def _public(row):
    item = dict(row)
    item["day"] = item["stamp"][:10]
    item["cost"] = item.pop("charge") / USD
    if "sources" in item:
        item["sources"] = json.loads(item["sources"])
    return item


def read_run(store, run_id):
    with store.connect() as db:
        row = db.execute("SELECT * FROM ai_runs WHERE id=?", (run_id,)).fetchone()
    return _public(row) if row else None


def _memory(db, kind, code):
    rows = db.execute("""SELECT substr(stamp,1,10) AS day, kind, body, question, code
        FROM ai_runs WHERE status='done' AND
        (kind!='ask' OR (?='ask' AND code=?)) ORDER BY id DESC LIMIT 6""", (kind, code))
    return [dict(r) for r in rows]


class Assistant:
    def __init__(self, store, enabled, changed):
        self.store = store
        self.enabled = enabled
        self.changed = changed
        self.lock = threading.Lock()
        self.active = None
        with self.store.connect() as db:
            initialize(db)
            # One server per database. Never retry an interrupted job automatically.
            db.execute("""UPDATE ai_runs SET status='failed', uncertain=1,
                       error='上次生成被中断，费用按上限预留' WHERE status='running'""")

    def info(self, at):
        with self.store.connect() as db:
            budget = ledger(db, at)
            rows = db.execute("""SELECT id, stamp, slot, kind, code, question, model, status,
                error, tokens_in, tokens_out, charge, uncertain, substr(body,1,140) preview
                FROM ai_runs ORDER BY id DESC LIMIT 60""").fetchall()
        key_ok = self.enabled and bool(gpt.load_key())
        return dict(enabled=self.enabled, ready=key_ok, budget=budget, runs=[_public(r) for r in rows],
                    slots={k: slot_for(at, k) for k in KINDS},
                    review=review.summary(self.store), costs={k: gpt.ceiling(k) / USD for k in KINDS})

    def settings(self, data):
        limit = data.get("limit")
        if type(limit) is not int or not 0 <= limit <= DEFAULT_LIMIT or type(data.get("auto")) is not bool:
            raise ValueError("月预算应为 0 至 20 的整数美元")
        with self.store.connect() as db:
            put(db, "ai_limit", limit)
            put(db, "ai_auto", data["auto"])
        self.changed()

    def _reserve(self, at, kind, code, question, automatic):
        slot = slot_for(at, kind)
        with self.store.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            if automatic and not (get(db, "auto", True) and get(db, "ai_auto", True)):
                return None, False
            if code and not db.execute("SELECT 1 FROM funds WHERE code=?", (code,)).fetchone():
                raise ValueError("基金不在当前自选中")
            prev = db.execute("""SELECT id, status FROM ai_runs WHERE slot=? AND code=?
                AND question=? ORDER BY id DESC LIMIT 1""", (slot, code, question)).fetchone()
            if prev and (automatic or prev["status"] != "failed"):
                return prev["id"], False
            if db.execute("SELECT 1 FROM ai_runs WHERE status='running'").fetchone():
                raise ValueError("已有分析正在生成，请稍后再试")
            budget = ledger(db, at)
            ceiling = gpt.ceiling(kind)
            if round(budget["used"] * USD) + ceiling > budget["limit"] * USD:
                raise ValueError("本月剩余预算不足以覆盖本次上限，仍可使用本地分析")
            run = db.execute("""INSERT INTO ai_runs
                (stamp,slot,kind,code,question,model,status,charge)
                VALUES (?,?,?,?,?,?,'running',?)""",
                (at.strftime("%Y-%m-%d %H:%M:%S"), slot, kind, code, question, gpt.model_for(kind), ceiling))
            return run.lastrowid, True

    def start(self, data, at, automatic=False):
        if not self.enabled:
            raise ValueError("服务为本地模式，未启用 GPT")
        key = gpt.load_key()
        if not key:
            raise ValueError("服务器未配置可用的 API 密钥")
        kind = data.get("kind")
        if not isinstance(kind, str) or kind not in KINDS:
            raise ValueError("未知的分析类型")
        question, code = "", ""
        if kind == "ask":
            raw = data.get("question")
            if not isinstance(raw, str) or not 1 <= len(raw.strip()) <= 500:
                raise ValueError("请输入 1 至 500 字的问题")
            question = raw.strip()
            if key in question or gpt.SENSITIVE.search(question):
                raise ValueError("问题中疑似含凭据，请移除后再提问")
            if data.get("code", "") != "":
                code = code_of(data["code"])
        with self.lock:
            run_id, created = self._reserve(at, kind, code, question, automatic)
            if created:
                self.active = run_id
                threading.Thread(target=self._work, args=(run_id, at), daemon=True).start()
                self.changed()
            return dict(id=run_id, cached=not created)

    def tick(self, at):
        if not self.enabled or self.active:
            return
        for kind in scheduled(at):
            try:
                if not self.start({"kind": kind}, at, automatic=True)["cached"]:
                    break
            except ValueError:
                continue

    def _work(self, run_id, at):
        body, error, counts, sources = "", "", (0, 0), []
        uncertain = sent = False
        run = read_run(self.store, run_id)
        try:
            from . import brief
            from .service import dashboard
            state = dashboard(self.store, at)
            with self.store.connect() as db:
                memory = _memory(db, run["kind"], run["code"])
            reviews = review.summary(self.store)["items"]
            instructions, prompt, sources = brief.build(
                state, run["kind"], run["question"], run["code"], memory, reviews)
            sent = True
            body, counts, error = gpt.generate(run["kind"], instructions, prompt)
        except gpt.ProviderError as exc:
            error, uncertain = str(exc), exc.uncertain
        except Exception as exc:
            logging.error("Analysis job %s failed (%s)", run_id, type(exc).__name__)
            error, uncertain = "分析暂不可用，请查看本地研判", sent
        try:
            charge = gpt.ceiling(run["kind"]) if uncertain else gpt.cost(run["model"], *counts)
            with self.store.connect() as db:
                db.execute("""UPDATE ai_runs SET status=?,body=?,sources=?,tokens_in=?,tokens_out=?,
                          charge=?,uncertain=?,error=? WHERE id=?""",
                          ("failed" if error else "done", body, encode(sources), *counts,
                           charge, uncertain, error, run_id))
        finally:
            with self.lock:
                if self.active == run_id:
                    self.active = None
            self.changed()
