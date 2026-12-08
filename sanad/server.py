"""A local, read-only HTTP dashboard for a report."""

from __future__ import annotations

import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Callable

from .analyze import Report
from .render import json_report, page

VIEWS = {"/": "overview", "/identities": "identities", "/branches": "branches"}


def make_server(
    report_factory: Callable[[], Report],
    host: str = "127.0.0.1",
    port: int = 8765,
    refresh_seconds: int = 30,
) -> ThreadingHTTPServer:
    """Build a server that serves the dashboard, recomputing at most every N seconds."""
    cache: dict = {"report": None, "at": 0.0}
    lock = threading.Lock()

    def current() -> Report:
        with lock:
            now = time.monotonic()
            if cache["report"] is None or now - cache["at"] > refresh_seconds:
                cache["report"] = report_factory()
                cache["at"] = now
            return cache["report"]

    class Handler(BaseHTTPRequestHandler):
        server_version = "sanad"
        protocol_version = "HTTP/1.1"

        def do_GET(self) -> None:  # noqa: N802 - http.server naming
            path = self.path.split("?", 1)[0]
            if len(path) > 1:
                path = path.rstrip("/")
            try:
                report = current()
            except Exception as exc:  # surfaced in the browser rather than swallowed
                self._send(500, "text/plain; charset=utf-8", "sanad: %s" % exc)
                return
            if path == "/api/report.json":
                self._send(200, "application/json; charset=utf-8", json.dumps(json_report(report), indent=2))
            elif path in VIEWS:
                self._send(200, "text/html; charset=utf-8", page(report, VIEWS[path]))
            elif path == "/healthz":
                self._send(200, "text/plain; charset=utf-8", "ok")
            else:
                self._send(404, "text/plain; charset=utf-8", "not found")

        def _send(self, code: int, content_type: str, body: str) -> None:
            payload = body.encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(payload)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(payload)

        def log_message(self, fmt: str, *args) -> None:
            return

    return ThreadingHTTPServer((host, port), Handler)
