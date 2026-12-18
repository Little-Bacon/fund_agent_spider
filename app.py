#!/usr/bin/env python3
"""Run the local, single-user 知基 dashboard. No PyPI packages needed."""

import argparse
import base64
import gzip
import hmac
import json
import logging
import os
import re
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit

from funddesk.calendar import calendar, now
from funddesk.agent import read_run
from funddesk.service import Monitor, dashboard
from funddesk.store import ROOT, Store, encode

ASSETS = {
    "/": ("index.html", "text/html"),
    "/styles.css": ("styles.css", "text/css"),
    "/desk.js": ("desk.js", "text/javascript"),
    "/assistant.js": ("assistant.js", "text/javascript"),
    "/assistant.css": ("assistant.css", "text/css"),
    "/logo.svg": ("logo.svg", "image/svg+xml"),
}


class Handler(BaseHTTPRequestHandler):
    server_version = "FundDesk"

    def setup(self):
        super().setup()
        self.connection.settimeout(12)

    def _reply(self, data, status=200, mime="application/json"):
        raw = (encode(data).encode() if mime == "application/json" else data)
        self.send_response(status)
        if status == 401:
            self.send_header("WWW-Authenticate", 'Basic realm="FundDesk", charset="UTF-8"')
        if len(raw) > 2048 and "gzip" in self.headers.get("Accept-Encoding", ""):
            raw = gzip.compress(raw, compresslevel=3)
            self.send_header("Content-Encoding", "gzip")
        self.send_header("Content-Type", mime + "; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy",
                         "default-src 'self'; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'; "
                         "object-src 'none'; base-uri 'none'; form-action 'self'")
        self.end_headers()
        self.wfile.write(raw)

    def _authorized(self):
        auth = self.server.auth
        if auth and not hmac.compare_digest(self.headers.get("Authorization", "").encode(), auth):
            self._reply({"error": "请登录"}, 401)
            return False
        host = self.headers.get("Host", "")
        if not auth and host.split(":")[0] not in ("127.0.0.1", "localhost"):
            self._reply({"error": "请用 localhost 或 127.0.0.1 访问"}, 403)
            return False
        if self.command == "POST":
            origin = self.headers.get("Origin")
            if ((origin and origin not in ("http://" + host, "https://" + host))
                    or self.headers.get_content_type() != "application/json"
                    or self.headers.get("X-FundDesk") != "1"):
                self._reply({"error": "无效的请求来源"}, 403)
                return False
        return True

    def do_GET(self):
        if not self._authorized():
            return
        path = urlsplit(self.path).path
        monitor = self.server.monitor
        if path in ASSETS:
            filename, mime = ASSETS[path]
            self._reply((ROOT / "web" / filename).read_bytes(), mime=mime)
        elif path == "/api/state":
            status = monitor.status()
            at = now()
            self._reply({**dashboard(monitor.store, at), "sync": status, "ai": monitor.assistant.info(at)})
        elif re.fullmatch(r"/api/ai/[0-9]{1,12}", path):
            row = read_run(monitor.store, int(path.rsplit("/", 1)[1]))
            if row:
                self._reply(row)
            else:
                self._reply({"error": "没有这条分析"}, 404)
        elif path == "/api/status":
            self._reply({**monitor.status(), "clock": calendar(now())})
        elif path == "/api/report":
            self._reply(dict(body=monitor.daily_report(now())))
        elif path.startswith("/api/report/"):
            with monitor.store.connect() as db:
                row = db.execute("SELECT body FROM reports WHERE day=?", (path.split("/")[-1],)).fetchone()
            if row:
                self._reply(dict(body=row[0]))
            else:
                self._reply(dict(error="暂无归档"), 404)
        else:
            self._reply({"error": "没有这个页面"}, 404)

    def do_POST(self):
        if not self._authorized():
            return
        monitor = self.server.monitor
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if not 0 < size <= 8192:
                raise ValueError("请求长度不正确")
            data = json.loads(self.rfile.read(size))
            if not isinstance(data, dict):
                raise ValueError("请求格式不正确")
            if self.path == "/api/ai":
                return self._reply(monitor.assistant.start(data, now()))
            if self.path == "/api/ai-settings":
                monitor.assistant.settings(data)
            elif self.path == "/api/refresh":
                if monitor.offline:
                    raise ValueError("当前为离线模式")
                monitor.refresh()
            elif self.path.startswith("/api/"):
                code = monitor.store.edit(self.path[5:], data, now().date())
                monitor.changed()
                if code:
                    monitor.refresh(code)
            else:
                return self._reply({"error": "没有这个操作"}, 404)
        except (ValueError, RecursionError) as exc:
            return self._reply({"error": str(exc)}, 400)
        self._reply(monitor.status())


def make_server(host, port, db, password="", offline=False, ai=False):
    if host not in ("127.0.0.1", "localhost") and not password:
        raise ValueError("监听非本机地址必须先设置 FUND_PASSWORD，请使用 HTTPS 反向代理")
    server = ThreadingHTTPServer((host, port), Handler)
    server.auth = b"Basic " + base64.b64encode(f"fund:{password}".encode()) if password else None
    server.monitor = Monitor(Store(db), offline, ai)
    return server


def main():
    parser = argparse.ArgumentParser(description="知基 · 每日基金研判")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", default=8765, type=int)
    parser.add_argument("--db", default=ROOT / ".local/funds.db")
    parser.add_argument("--offline", action="store_true", help="仅使用本地数据")
    parser.add_argument("--ai", action="store_true", help="启用 OpenAI 解读、复盘和问答")
    args = parser.parse_args()
    os.umask(0o077)
    logging.basicConfig(format="%(asctime)s %(levelname)s %(message)s")
    with make_server(args.host, args.port, args.db, os.getenv("FUND_PASSWORD"), args.offline, args.ai) as server:
        print(f"知基  http://{args.host}:{server.server_port}", flush=True)
        if not args.offline:
            threading.Thread(target=server.monitor.run_schedule, daemon=True).start()
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
