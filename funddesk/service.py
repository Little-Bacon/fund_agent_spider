"""Local fund monitor, refresh worker and point-in-time daily notes."""

import json
import logging
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta

from . import agent, excerpts, market, news, review
from .analysis import analyze, daily_plan
from .calendar import CHINA, GENERATE_AT, NAV_AT, READ_AT, REFRESH_AT, calendar, due_slot, now, trading_day
from .store import RISK, get, put


def dashboard(store, at):
    at = at.astimezone(CHINA)
    clock = calendar(at)
    funds, meta, reports = store.read_all()
    risk = meta.get("risk", "balanced")
    articles = [*meta.get("manual", []), *meta.get("news", [])]
    by_title = {}
    for item in articles:
        if item["date"] <= clock["today"]:
            by_title.setdefault(item["title"], item)
    articles = sorted(by_title.values(), key=lambda i: i["date"], reverse=True)
    since = str(at.date() - timedelta(days=6))
    recent = [i for i in articles if i["date"] >= since]
    total = cost = count = missing = delayed = 0
    for f in funds:
        quote = f.pop("quote") or {}
        history = [i for i in quote.get("history", []) if i["date"] <= clock["today"]]
        latest = history[-1] if history else {}
        stale = not latest or latest["date"] < clock["expected"]
        estimate = quote.get("estimate")
        if estimate and (clock["status"] != "交易中" or
                         not (at - timedelta(minutes=30)).strftime("%Y-%m-%d %H:%M") <=
                         estimate["time"] <= at.strftime("%Y-%m-%d %H:%M")):
            estimate = None
        f.update(name=quote.get("name") or f["code"], history=history, latest=latest,
                 estimate=estimate, source=quote.get("source", ""), stale=stale,
                 value=None, profit=None, weight=None)
        pos = f["position"]
        if pos:
            count += 1
            if not latest or latest["date"] < pos["bought"]:
                missing += 1
                continue
            delayed += int(stale)
            f["value"] = latest["nav"] * pos["shares"]
            basis = pos["cost"] * pos["shares"]
            f["profit"] = f["value"] - basis
            total += f["value"]
            cost += basis
    for f in funds:
        if f["value"] is not None and not (missing or delayed) and total:
            f["weight"] = f["value"] / total * 100
        f["related"] = news.related(f["name"], recent)
        notice = news.dealing_notice(f["name"], f["code"], recent)
        if notice:
            f["related"] = [notice, *[i for i in f["related"] if i != notice][:2]]
        f["analysis"] = analyze(f["history"], f["position"], f["weight"],
                                risk, f["stale"], f["related"])
        if notice and not f["stale"]:
            f["analysis"].update(action="核对公告", tone="wait",
                                 summary="近期标题提到本基金与交易限制，请先查阅原文和最新公告。")
        # A missing valuation can make other holdings look artificially concentrated.
        if (missing or delayed) and not f["stale"] and (f["position"] or f["analysis"]["tone"] == "buy"):
            message = "部分持仓净值缺失或滞后，先核对组合。"
            if f["analysis"]["tone"] == "sell":
                message += f["analysis"]["summary"]
            f["analysis"].update(tone="wait", action="核对持仓", summary=message)
    return dict(clock=clock, risk=risk, auto=meta.get("auto", True),
                updated=meta.get("updated"), failed=meta.get("failed", 0), news_error=meta.get("news_error"),
                news_missing=meta.get("news_missing", []),
                funds=funds, plan=daily_plan(funds), articles=articles, recent=len(recent), reports=reports,
                portfolio=dict(count=count, missing=missing, delayed=delayed, total=total,
                               cost=cost, profit=total-cost))


def report(data, edition=""):
    clock = data["clock"]
    p = data["portfolio"]
    lines = [f"# 知基 · 每日研判  {clock['today']}  {clock['time']}（北京时间）", "",
             f"参考档位 {RISK[data['risk']]} · 下次决策日 {clock['target']} · 建议 {READ_AT} 复核",
             "普通场外基金通常在开放日 15:00 截止。以基金公告与销售平台为准。",
             "规则分析供学习，无法保证收益。过期净值不产生买卖提示。", ""]
    plan = data["plan"]
    focus = next((f for f in data["funds"] if f["code"] == plan["code"]), None)
    lines.extend(["## 每日计划", plan["reason"]])
    if focus:
        lines.append(f"优先复核 {focus['name']}（{focus['code']}）· {focus['analysis']['action']}")
    lines.append("")
    if p["count"]:
        lines += [f"已录入 {p['count']} 只，已知市值 ¥{p['total']:,.2f}，浮动盈亏 ¥{p['profit']:+,.2f}。",
                  f"缺净值 {p['missing']} 只，净值滞后 {p['delayed']} 只。", ""]
    if edition:
        lines.extend([edition, ""])
    for f in data["funds"]:
        a = f["analysis"]
        h = f["latest"]
        lines += [f"## {f['name']}（{f['code']}）· {a['action']}",
                  f"{h['date']} 单位净值 {h['nav']:.4f}" if h else "暂无净值",
                  "", a["summary"], *["- " + r for r in a["reasons"]],
                  "- 入场条件　" + a["entry"], "- 退出条件　" + a["exit"],
                  "- " + a["caution"]]
        if f["related"]:
            i = f["related"][0]
            lines.append(f"- {i['source']} {i['date']} {i['url']}")
        lines.append("")
    lines += ["## 近七天财经要闻", ""]
    for i in data["articles"][:min(data["recent"], 8)]:
        lines += [f"- {i['date']} {i['source']} · {i['title']}  {i['url']}", "  " + i["explanation"]]
    return "\n".join(lines)


class Monitor:
    """Two feed workers and at most one GPT job, all off the HTTP request path."""
    def __init__(self, store, offline=False, ai=False):
        self.store = store
        self.offline = offline
        self.lock = threading.Lock()
        self.pending = set()
        self.progress = dict(busy=False, total=0, done=0, offline=offline, version=0)

        self.assistant = agent.Assistant(store, ai and not offline, self.changed)

    def status(self):
        with self.lock:
            return dict(self.progress, generating=self.assistant.active)

    def changed(self):
        with self.lock:
            self.progress["version"] += 1

    def refresh(self, code=None, slot=None):
        if self.offline:
            return
        with self.lock:
            if self.progress["busy"]:
                if code:
                    self.pending.add(code)
                return
            self.progress.update(busy=True, done=0, total=0)
            threading.Thread(target=self._run, args=(code, slot), daemon=True).start()

    def _one(self, code):
        success = False
        try:
            if code:
                quote = market.fetch(code)
                self.store.save_quote(code, quote)
            else:
                articles = news.fetch()
                if not articles:
                    raise ValueError("暂无报道")
                if self.assistant.enabled:
                    try:
                        articles = excerpts.enrich(articles)
                    except Exception as exc:
                        logging.warning("News excerpts unavailable (%s)", type(exc).__name__)
                with self.store.connect() as db:
                    received = {item["source"] for item in articles}
                    missing = [name for name, _, _ in news._SOURCES if name not in received]
                    since = str(now().date() - timedelta(days=13))
                    older = [dict(item, cached=True) for item in get(db, "news", [])
                             if item["source"] in missing and item["date"] >= since]
                    put(db, "news_missing", missing)
                    put(db, "news", articles + older)
                    put(db, "news_error", False)
            success = True
        except Exception as exc:
            logging.warning("Refresh failed for %s (%s)", code or "news", type(exc).__name__)
            with self.store.connect() as db:
                if code:
                    msg = str(exc) if type(exc) is ValueError else "数据源暂时不可用"
                    db.execute("UPDATE funds SET error=? WHERE code=?", (msg, code))
                else:
                    put(db, "news_error", True)
        finally:
            with self.lock:
                self.progress["done"] += 1
        time.sleep(0.25)
        return success

    def _run(self, code, slot):
        try:
            nav_only = bool(slot and slot.endswith(" " + NAV_AT))
            if code:
                jobs = [code]
            else:
                with self.store.connect() as db:
                    jobs = [r[0] for r in db.execute("SELECT code FROM funds ORDER BY position IS NULL, rowid")]
                if not nav_only:
                    jobs.insert(0, None)  # None requests the news feed.
            with self.lock:
                self.progress["total"] = len(jobs)
            with ThreadPoolExecutor(max_workers=2) as pool:
                successes = list(pool.map(self._one, jobs))
            if not code:
                finished = now().astimezone(CHINA)
                quotes = successes if nav_only else successes[1:]
                with self.store.connect() as db:
                    put(db, "failed", successes.count(False))
                    if any(successes):
                        put(db, "updated", finished.strftime("%Y-%m-%d %H:%M"))
                if any(quotes):
                    state = dashboard(self.store, finished)
                    review.evaluate(self.store, state, finished)
                    with self.store.connect() as db:
                        put(db, "quote_refresh", finished.strftime("%Y-%m-%d %H:%M"))
                if slot:
                    with self.store.connect() as db:
                        # One automatic retry if the entire quote feed was unreachable.
                        if quotes and not any(quotes) and get(db, "retry_slot") != slot:
                            put(db, "retry_slot", slot)
                            put(db, "retry_after", finished.timestamp() + 300)
                        else:
                            put(db, "slot", slot)
        except Exception:
            logging.exception("Worker failed")
        finally:
            with self.lock:
                self.progress["busy"] = False
                self.progress["version"] += 1
                extra = self.pending.pop() if self.pending else None
            if extra:
                self.refresh(extra)

    def daily_report(self, at, state=None):
        at = at.astimezone(CHINA)
        slot = agent.slot_for(at, agent.daily_kind(at))
        edition = ""
        with self.store.connect() as db:
            row = db.execute("""SELECT kind,stamp,body,sources FROM ai_runs
                WHERE slot=? AND status='done' ORDER BY id DESC LIMIT 1""", (slot,)).fetchone()
        if row and not slot.endswith("-preview"):
            kind, stamp, body, sources = row
            # Indent untrusted model text to keep Markdown viewers from loading images.
            plain = "\n".join("    " + line for line in body.splitlines())
            edition = f"## GPT {agent.KINDS[kind]} · {stamp}（北京时间）\n\n{plain}\n"
            for number, source in enumerate(json.loads(sources), 1):
                edition += (f"\n- [{number}] {source['date']} {source['source']} · "
                            f"{source['title']}  {source['url']}")
        return report(state or dashboard(self.store, at), edition)

    def tick(self):
        if self.offline or self.status()["busy"]:
            return
        at = now().astimezone(CHINA)
        today = str(at.date())
        hm = at.strftime("%H:%M")
        slot = due_slot(at)
        with self.store.connect() as db:
            if not get(db, "auto", True):
                return
            if get(db, "retry_slot") == slot and at.timestamp() < get(db, "retry_after", 0):
                return
            if get(db, "slot", "") < slot:
                self.refresh(slot=slot)
                return
            recorded = db.execute("SELECT 1 FROM reviews WHERE day=?", (today,)).fetchone()
            archived = db.execute("SELECT 1 FROM reports WHERE day=?", (today,)).fetchone()
            refreshed = f"{today} {REFRESH_AT}" <= get(db, "quote_refresh", "") <= today + " " + hm
        if trading_day(at.date()) and not recorded and GENERATE_AT <= hm < "15:00":
            if review.record(self.store, dashboard(self.store, at), at):
                self.changed()
        self.assistant.tick(at)
        # Catch-up at 14:30 may have just launched today's job. Keep local analysis
        # available while waiting for its result, and never archive the evening NAV as a pre-close call.
        if not archived and refreshed and READ_AT <= hm < "15:00" and not self.assistant.active:
            self.store.save_report(today, self.daily_report(at))
            self.changed()

    def run_schedule(self):
        while True:
            try:
                self.tick()
            except Exception:
                logging.exception("Schedule check failed")
            time.sleep(30)
