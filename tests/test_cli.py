"""End to end tests for the command line and the rendered pages."""

from __future__ import annotations

import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from sanad.analyze import build_report
from sanad.cli import main
from sanad.render import SPARK, json_report, page, sparkline, terminal_report
from tests.test_analyze import commit as make_commit

# The repository fixtures live with the git tests so both suites share one identity helper.
from tests.test_gitio import commit, git


def run_cli(*args):
    """Run the command line in process and capture what it printed."""
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = main(list(args))
    return code, out.getvalue(), err.getvalue()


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
        return run_cli(*args)

    def test_audit_prints_a_report(self):
        code, out, _ = self.run_cli(
            "audit", "--repo", str(self.repo), "--allowed-email", "yhsn50505@gmail.com"
        )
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
        code, _, err = self.run_cli(
            "check", "--repo", str(self.repo), "--allowed-email", "yhsn50505@gmail.com"
        )
        self.assertEqual(code, 1)
        self.assertIn("will not count", err)

    def test_check_passes_once_the_identity_is_configured(self):
        config = self.repo / ".sanad.json"
        config.write_text(json.dumps({"allowed_emails": ["agent@instinct.com"]}), encoding="utf-8")
        code, out, _ = self.run_cli(
            "check", "--repo", str(self.repo), "--allowed-email", "yhsn50505@gmail.com"
        )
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


class SettingsFromEnvironmentTests(unittest.TestCase):
    """The environment supplies the defaults, a flag still wins."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.repo = Path(self.tmp.name)
        git(self.repo, "init", "-q", "-b", "main")
        git(self.repo, "remote", "add", "origin", "https://github.com/youssef50505/sanad.git")
        commit(self.repo, "Youssef Hassan", "yhsn50505@gmail.com", "first", "2026-12-01T10:00:00+02:00")
        commit(self.repo, "Instinct Agent", "agent@instinct.com", "second", "2026-12-02T10:00:00+02:00")

    def tearDown(self):
        self.tmp.cleanup()

    def run_cli(self, *args, env=None):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = main(list(args), env=env or {})
        return code, out.getvalue(), err.getvalue()

    def test_the_repository_can_come_from_the_environment(self):
        code, out, _ = self.run_cli("audit", env={"SANAD_REPO": str(self.repo)})
        self.assertEqual(code, 0)
        self.assertIn("youssef50505/sanad", out)

    def test_addresses_can_come_from_the_environment(self):
        code, out, _ = self.run_cli(
            "audit",
            "--json",
            "--repo",
            str(self.repo),
            env={"SANAD_ALLOWED_EMAILS": "yhsn50505@gmail.com,agent@instinct.com"},
        )
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)["commits"]["uncounted"], 0)

    def test_a_flag_and_the_environment_are_merged(self):
        code, out, _ = self.run_cli(
            "audit",
            "--json",
            "--repo",
            str(self.repo),
            "--allowed-email",
            "yhsn50505@gmail.com",
            env={"SANAD_ALLOWED_EMAILS": "agent@instinct.com"},
        )
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)["commits"]["counted"], 2)

    def test_a_broken_environment_value_is_a_usage_error(self):
        code, _, err = self.run_cli("audit", "--repo", str(self.repo), env={"SANAD_PORT": "eight"})
        self.assertEqual(code, 2)
        self.assertIn("SANAD_PORT", err)

    def test_an_unknown_environment_variable_is_ignored(self):
        code, _, _ = self.run_cli("audit", "--repo", str(self.repo), env={"SANAD_NONSENSE": "1"})
        self.assertEqual(code, 0)


class ValidationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.repo = Path(self.tmp.name)
        git(self.repo, "init", "-q", "-b", "main")
        commit(self.repo, "Youssef Hassan", "yhsn50505@gmail.com", "first", "2026-12-01T10:00:00+02:00")

    def tearDown(self):
        self.tmp.cleanup()

    def run_cli(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            try:
                code = main(list(args), env={})
            except SystemExit as exc:  # argparse ends the process on a bad flag
                code = exc.code
        return code, out.getvalue(), err.getvalue()

    def test_top_must_be_positive(self):
        self.assertEqual(self.run_cli("audit", "--repo", str(self.repo), "--top", "0")[0], 2)
        self.assertEqual(self.run_cli("audit", "--repo", str(self.repo), "--top", "two")[0], 2)

    def test_a_port_out_of_range_is_rejected(self):
        self.assertEqual(self.run_cli("serve", "--repo", str(self.repo), "--port", "70000")[0], 2)

    def test_a_negative_limit_is_rejected(self):
        self.assertEqual(self.run_cli("check", "--repo", str(self.repo), "--max-uncounted", "-1")[0], 2)

    def test_a_broken_config_file_stops_the_run(self):
        (self.repo / ".sanad.json").write_text("{broken", encoding="utf-8")
        code, _, err = self.run_cli("audit", "--repo", str(self.repo))
        self.assertEqual(code, 2)
        self.assertIn("not valid JSON", err)

    def test_a_port_already_in_use_is_reported_not_raised(self):
        import socket

        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            probe.listen(1)
            port = probe.getsockname()[1]
            code, _, err = self.run_cli("serve", "--repo", str(self.repo), "--port", str(port))
        self.assertEqual(code, 2)
        self.assertIn("cannot listen", err)

    def test_a_non_loopback_host_gets_a_warning(self):
        import socket

        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            probe.listen(1)
            port = probe.getsockname()[1]
            _, _, err = self.run_cli(
                "serve", "--repo", str(self.repo), "--host", "0.0.0.0", "--port", str(port)
            )
        self.assertIn("not a loopback address", err)


class RepositoryWithoutCommitsTests(unittest.TestCase):
    """A fresh `git init` has no commits, and that is a report rather than an error."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.repo = Path(self.tmp.name)
        git(self.repo, "init", "-q", "-b", "main")

    def tearDown(self):
        self.tmp.cleanup()

    def test_audit_reports_zero_commits(self):
        code, out, err = run_cli("audit", "--repo", str(self.repo))
        self.assertEqual(code, 0)
        self.assertEqual(err, "")
        self.assertIn("branch main", out)
        self.assertIn("counted                 0  (0.0%)", out)

    def test_audit_json_reports_zero_commits(self):
        code, out, _ = run_cli("audit", "--repo", str(self.repo), "--json")
        self.assertEqual(code, 0)
        payload = json.loads(out)
        self.assertEqual(payload["commits"]["total"], 0)
        self.assertEqual(payload["default_branch"], "main")
        self.assertEqual(payload["identities"], [])

    def test_check_passes_on_a_repository_with_no_commits(self):
        code, out, err = run_cli("check", "--repo", str(self.repo))
        self.assertEqual((code, err), (0, ""))
        self.assertIn("sanad check: ok", out)


if __name__ == "__main__":
    unittest.main()
