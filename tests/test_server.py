"""Tests for the dashboard server: routes, headers and the report cache."""

from __future__ import annotations

import http.client
import json
import threading
import unittest
from datetime import datetime

from sanad.analyze import build_report
from sanad.server import CSP, make_server
from tests.test_analyze import commit


def sample_report():
    return build_report(
        commits=[
            commit("yhsn50505@gmail.com", "2026-12-01T10:00:00"),
            commit("agent@instinct.com", "2026-12-02T10:00:00"),
        ],
        branches=[],
        repo="youssef50505/sanad",
        default_branch="main",
        owner_login="youssef50505",
        allowed_emails={"yhsn50505@gmail.com"},
        generated_at=datetime(2026, 12, 8, 6, 0),
    )


class ServerTests(unittest.TestCase):
    def setUp(self):
        self.calls = 0
        self.server = self.start(refresh_seconds=30)
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(
            target=self.server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True
        )
        self.thread.start()

    def start(self, refresh_seconds: int):
        def factory():
            self.calls += 1
            return sample_report()

        return make_server(factory, host="127.0.0.1", port=0, refresh_seconds=refresh_seconds)

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=5)

    def get(self, path: str, method: str = "GET"):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        try:
            conn.request(method, path)
            response = conn.getresponse()
            return response, response.read().decode("utf-8")
        finally:
            conn.close()

    def test_overview_page(self):
        response, body = self.get("/")
        self.assertEqual(response.status, 200)
        self.assertIn("text/html", response.getheader("Content-Type"))
        self.assertIn("youssef50505/sanad", body)
        self.assertEqual(response.getheader("X-Content-Type-Options"), "nosniff")
        self.assertEqual(response.getheader("X-Frame-Options"), "DENY")
        self.assertEqual(response.getheader("Content-Security-Policy"), CSP)
        self.assertEqual(response.getheader("Cache-Control"), "no-store")

    def test_every_view_answers(self):
        for path in ("/", "/identities", "/branches", "/identities/", "/branches?x=1"):
            response, body = self.get(path)
            self.assertEqual(response.status, 200, path)
            self.assertIn("<!doctype html>", body)

    def test_report_json(self):
        response, body = self.get("/api/report.json")
        self.assertEqual(response.status, 200)
        payload = json.loads(body)
        self.assertEqual(payload["repo"], "youssef50505/sanad")
        self.assertEqual(payload["commits"]["total"], 2)
        self.assertEqual(payload["schema_version"], 2)

    def test_healthz(self):
        response, body = self.get("/healthz")
        self.assertEqual(response.status, 200)
        self.assertEqual(body.strip(), "ok")

    def test_unknown_path_is_a_404(self):
        response, body = self.get("/nope")
        self.assertEqual(response.status, 404)
        self.assertIn("not found", body)

    def test_head_sends_headers_without_a_body(self):
        response, body = self.get("/", method="HEAD")
        self.assertEqual(response.status, 200)
        self.assertEqual(body, "")
        self.assertGreater(int(response.getheader("Content-Length")), 0)

    def test_report_is_computed_once_inside_the_window(self):
        self.get("/")
        self.get("/identities")
        self.get("/api/report.json")
        self.assertEqual(self.calls, 1)

    def test_a_failing_report_is_a_500_with_the_reason(self):
        def boom():
            raise RuntimeError("git is not installed")

        server = make_server(boom, host="127.0.0.1", port=0)
        thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True)
        thread.start()
        try:
            conn = http.client.HTTPConnection("127.0.0.1", server.server_address[1], timeout=5)
            conn.request("GET", "/")
            response = conn.getresponse()
            body = response.read().decode("utf-8")
            conn.close()
            self.assertEqual(response.status, 500)
            self.assertIn("git is not installed", body)
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=5)


class FreshServerTests(unittest.TestCase):
    def test_zero_refresh_recomputes_every_request(self):
        calls = []

        def factory():
            calls.append(1)
            return sample_report()

        server = make_server(factory, host="127.0.0.1", port=0, refresh_seconds=0)
        thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True)
        thread.start()
        try:
            for _ in range(3):
                conn = http.client.HTTPConnection("127.0.0.1", server.server_address[1], timeout=5)
                conn.request("GET", "/healthz")
                conn.getresponse().read()
                conn.close()
            self.assertEqual(len(calls), 3)
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=5)


if __name__ == "__main__":
    unittest.main()
