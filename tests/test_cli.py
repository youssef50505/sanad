"""End to end tests for the command line and the rendered pages."""

from __future__ import annotations

import io
import json
import os
import subprocess
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from sanad.analyze import build_report
from sanad.cli import main
from sanad.render import SPARK, json_report, page, sparkline, terminal_report
from tests.test_analyze import commit as make_commit


def git(repo: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, check=True).stdout


def commit(repo: Path, name: str, email: str, message: str, when: str) -> None:
    env = os.environ.copy()
    env.update(
        {
            "GIT_AUTHOR_NAME": name,
            "GIT_AUTHOR_EMAIL": email,
            "GIT_AUTHOR_DATE": when,
            "GIT_COMMITTER_NAME": name,
            "GIT_COMMITTER_EMAIL": email,
            "GIT_COMMITTER_DATE": when,
            "GIT_CONFIG_GLOBAL": os.devnull,
            "GIT_CONFIG_SYSTEM": os.devnull,
        }
    )
    subprocess.run(
        ["git", "-C", str(repo), "commit", "--allow-empty", "-m", message], env=env, check=True, capture_output=True
    )


class CommandLineTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.repo = Path(self.tmp.name)
        git(self.repo, "init", "-q", "-b", "main")
        git(self.repo, "remote", "add", "origin", "https://github.com/youssef50505/sanad.git")
        commit(self.repo, "Youssef Hassan", "yhsn50505@gmail.com", "first", "2026-12-01T10:00:00+02:00")
        commit(self.repo, "Instinct Agent", "agent@instinct.com", "second", "2026-12-02T10:00:00+02:00")

    def tearDown(self):
        self.tmp.cleanup()

    def run_cli(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = main(list(args))
        return code, out.getvalue(), err.getvalue()

    def test_audit_prints_a_report(self):
        code, out, _ = self.run_cli("audit", "--repo", str(self.repo), "--allowed-email", "yhsn50505@gmail.com")
        self.assertEqual(code, 0)
        self.assertIn("will not count", out)
        self.assertIn("agent@instinct.com", out)
        self.assertIn("youssef50505/sanad", out)

    def test_audit_json_is_valid(self):
        code, out, _ = self.run_cli(
            "audit", "--repo", str(self.repo), "--allowed-email", "yhsn50505@gmail.com", "--json"
        )
        self.assertEqual(code, 0)
        payload = json.loads(out)
        self.assertEqual(payload["commits"]["total"], 2)
        self.assertEqual(payload["commits"]["counted"], 1)

    def test_check_fails_on_uncounted_commits(self):
        code, _, err = self.run_cli("check", "--repo", str(self.repo), "--allowed-email", "yhsn50505@gmail.com")
        self.assertEqual(code, 1)
        self.assertIn("will not count", err)

    def test_check_passes_once_the_identity_is_configured(self):
        config = self.repo / ".sanad.json"
        config.write_text(json.dumps({"allowed_emails": ["agent@instinct.com"]}), encoding="utf-8")
        code, out, _ = self.run_cli("check", "--repo", str(self.repo), "--allowed-email", "yhsn50505@gmail.com")
        self.assertEqual(code, 0)
        self.assertIn("sanad check: ok", out)

    def test_check_enforces_the_stranded_limit(self):
        git(self.repo, "checkout", "-q", "-b", "feature/stranded")
        commit(self.repo, "Youssef Hassan", "yhsn50505@gmail.com", "stranded", "2026-12-03T10:00:00+02:00")
        git(self.repo, "checkout", "-q", "main")
        code, _, err = self.run_cli(
            "check",
            "--repo",
            str(self.repo),
            "--allowed-email",
            "yhsn50505@gmail.com",
            "--allowed-email",
            "agent@instinct.com",
            "--max-stranded",
            "0",
        )
        self.assertEqual(code, 1)
        self.assertIn("stranded", err)

    def test_missing_repository_is_a_usage_error(self):
        with tempfile.TemporaryDirectory() as empty:
            code, _, err = self.run_cli("audit", "--repo", empty)
        self.assertEqual(code, 2)
        self.assertIn("not a git repository", err)

    def test_unknown_flag_is_rejected(self):
        with self.assertRaises(SystemExit) as raised:
            self.run_cli("audit", "--nope")
        self.assertEqual(raised.exception.code, 2)


class RenderTests(unittest.TestCase):
    def report(self):
        return build_report(
            commits=[make_commit("yhsn50505@gmail.com", "2026-12-07T10:00:00")],
            branches=[],
            repo="youssef50505/sanad",
            default_branch="main",
            owner_login="youssef50505",
            allowed_emails={"yhsn50505@gmail.com"},
        )

    def test_terminal_report_mentions_the_headline_numbers(self):
        text = terminal_report(self.report())
        self.assertIn("counted", text)
        self.assertIn("Current streak", text)

    def test_pages_render_every_view(self):
        for view in ("overview", "identities", "branches"):
            markup = page(self.report(), view)
            self.assertIn("<!doctype html>", markup)
            self.assertIn("youssef50505/sanad", markup)
            self.assertIn("sanad", markup)

    def test_json_round_trips(self):
        payload = json_report(self.report())
        self.assertEqual(payload["repo"], "youssef50505/sanad")
        self.assertEqual(payload["streaks"]["current"], 1)

    def test_sparkline_is_blank_without_commits(self):
        from datetime import date

        self.assertEqual(sparkline({}, date(2026, 12, 8), length=10), " " * 10)

    def test_sparkline_marks_every_active_day(self):
        from datetime import date, timedelta

        today = date(2026, 12, 8)
        days = {today: 500, today - timedelta(days=1): 1, today - timedelta(days=5): 20}
        line = sparkline(days, today, length=7)
        self.assertEqual(len(line), 7)
        self.assertEqual(line[6], SPARK[-1])
        self.assertEqual(line[5], SPARK[1])
        self.assertEqual(line[1], SPARK[1])
        self.assertEqual(line[0], " ")


if __name__ == "__main__":
    unittest.main()
