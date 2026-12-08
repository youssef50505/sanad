"""A local, read-only HTTP dashboard for a report."""

from __future__ import annotations

import json
import threading
import time
from collections.abc import Callable
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import cast

from .analyze import Report
from .render import json_report, page

VIEWS = {"/": "overview", "/identities": "identities", "/branches": "branches"}

#: Headers every response carries. The dashboard is local and read only, so it
#: asks the browser to treat it that way: no MIME sniffing, no referrer leaks, no
#: framing by another page.
SECURITY_HEADERS = (
    ("X-Content-Type-Options", "nosniff"),
    ("Referrer-Policy", "no-referrer"),
    ("X-Frame-Options", "DENY"),
    ("Cross-Origin-Opener-Policy", "same-origin"),
)

#: The pages inline their CSS and load nothing else, so the policy can stay shut.
CSP = (
    "default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; "
    "form-action 'none'; frame-ancestors 'none'"
)

#: Seconds a client may hold a connection before the handler gives up on it.
CLIENT_TIMEOUT = 15


def make_server(
    report_factory: Callable[[], Report],
    host: str = "127.0.0.1",
    port: int = 8765,
    refresh_seconds: int = 30,
) -> ThreadingHTTPServer:
    """Build a server that serves the dashboard, recomputing at most every N seconds."""
    cache: dict[str, object] = {"report": None, "at": 0.0}
    lock = threading.Lock()

    def current() -> Report:
        with lock:
            now = time.monotonic()
            report = cache["report"]
            if report is None or now - float(cache["at"]) > refresh_seconds:
                report = report_factory()
                cache["report"] = report
                cache["at"] = now
            return cast(Report, report)

    class Handler(BaseHTTPRequestHandler):
        server_version = "sanad"
        protocol_version = "HTTP/1.1"
        timeout = CLIENT_TIMEOUT

        def version_string(self) -> str:
            """One token, so the header has no trailing space."""
            return "sanad"

        def do_GET(self) -> None:
            self._respond(head_only=False)

        def do_HEAD(self) -> None:
            self._respond(head_only=True)

        def _respond(self, *, head_only: bool) -> None:
            path = self.path.split("?", 1)[0]
            if len(path) > 1:
                path = path.rstrip("/")
            try:
                report = current()
            except Exception as exc:  # surfaced in the browser rather than swallowed
                self._send(500, "text/plain; charset=utf-8", "sanad: %s\n" % exc, head_only=head_only)
                return
            if path == "/api/report.json":
                body = json.dumps(json_report(report), indent=2) + "\n"
                self._send(200, "application/json; charset=utf-8", body, head_only=head_only)
            elif path in VIEWS:
                self._send(
                    200,
                    "text/html; charset=utf-8",
                    page(report, VIEWS[path]),
                    head_only=head_only,
                    extra=(("Content-Security-Policy", CSP),),
                )
            elif path == "/healthz":
                self._send(200, "text/plain; charset=utf-8", "ok\n", head_only=head_only)
            else:
                self._send(404, "text/plain; charset=utf-8", "not found\n", head_only=head_only)

        def _send(
            self,
            code: int,
            content_type: str,
            body: str,
            *,
            head_only: bool = False,
            extra: tuple[tuple[str, str], ...] = (),
        ) -> None:
            payload = body.encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(payload)))
            self.send_header("Cache-Control", "no-store")
            for name, value in (*SECURITY_HEADERS, *extra):
                self.send_header(name, value)
            self.end_headers()
            if head_only:
                return
            try:
                self.wfile.write(payload)
            except (BrokenPipeError, ConnectionResetError):
                return

        def log_message(self, fmt: str, *args: object) -> None:
            return

    return ThreadingHTTPServer((host, port), Handler)
