"""Dashboard web server. Local-only unless a password is set."""
import base64
import hmac
import json
import logging
import os
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from .config import ConfigError

log = logging.getLogger("bot.dashboard")
PAGE = (Path(__file__).parent / "dashboard.html").read_bytes()
LOCAL = ("127.0.0.1", "localhost")
COMMANDS = ("pause", "resume", "close", "close_all", "clear_halt")


def serve(engine):
    host, port, password = os.environ.get("DASHBOARD_HOST") or "127.0.0.1", int(os.environ.get("PORT") or 8080), os.environ.get("DASHBOARD_PASSWORD", "")
    if host not in LOCAL and len(password) < 12:
        raise ConfigError("Set DASHBOARD_PASSWORD (12 characters or more) in .env before opening the dashboard to other devices")
    failures = threading.Lock()

    class Handler(BaseHTTPRequestHandler):
        timeout = 20

        def reply(self, code, body=b"", kind="application/json", **headers):
            self.send_response(code)
            for k, v in {"Content-Type": kind, "Content-Length": str(len(body)), "Cache-Control": "no-store", "X-Frame-Options": "DENY",
                         "X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer",
                         "Content-Security-Policy": "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; connect-src 'self'; frame-ancestors 'none'",
                         **{k.replace("_", "-"): v for k, v in headers.items()}}.items():
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(body)

        def allowed(self):
            if not password:  # local only: the Host check stops other websites from reaching in through DNS tricks
                if self.headers.get("Host", "").rsplit(":", 1)[0] in LOCAL:
                    return True
                self.reply(403)
                return False
            try:
                given = base64.b64decode(self.headers.get("Authorization", "").removeprefix("Basic ")).partition(b":")[2]
            except ValueError:
                given = b""
            if hmac.compare_digest(given, password.encode()):
                return True
            if given:
                with failures:  # one guess per second in total
                    time.sleep(1)
            self.reply(401, WWW_Authenticate='Basic realm="Trading bot"')
            return False

        def do_GET(self):
            if self.path == "/health":
                return self.reply(200, b'{"ok":true}')
            if not self.allowed():
                return
            if self.path == "/":
                self.reply(200, PAGE, "text/html; charset=utf-8")
            elif self.path == "/api/state":
                self.reply(200, engine.snapshot.encode())
            else:
                self.reply(404)

        def do_POST(self):
            if not self.allowed():
                return
            # Other sites cannot send this header, so they cannot press buttons on your behalf.
            if self.path != "/api/command" or self.headers.get("X-Trading-Bot") != "1":
                return self.reply(403)
            try:
                d = json.loads(self.rfile.read(min(int(self.headers.get("Content-Length", 0)), 1000)))
                name, symbol = d["name"], d.get("symbol")
            except (ValueError, KeyError, TypeError, AttributeError):
                return self.reply(400)
            if name not in COMMANDS or name == "close" and symbol not in engine.positions:
                return self.reply(400)
            engine.command(name, symbol)
            self.reply(202, b'{"ok":true}')

        def log_message(self, fmt, *args):
            log.debug(fmt, *args)

    server = ThreadingHTTPServer((host, port), Handler)
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server
