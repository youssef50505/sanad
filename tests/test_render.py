"""Tests for the three surfaces: escaping, empty repositories and the JSON shape."""

from __future__ import annotations

import json
import unittest
from datetime import date, datetime, timedelta
from itertools import pairwise

from sanad import __version__
from sanad.analyze import build_report
from sanad.render import (
    HEAT_LEVELS,
    fmt_pct,
    heat_level,
    heatmap_weeks,
    json_report,
    month_labels,
    page,
    terminal_report,
)
from tests.test_analyze import commit


def report(commits=None, branches=None, repo="youssef50505/sanad"):
    return build_report(
        commits=commits or [],
        branches=branches or [],
        repo=repo,
        default_branch="main",
        owner_login="youssef50505",
        allowed_emails={"yhsn50505@gmail.com"},
        generated_at=datetime(2026, 12, 8, 6, 0),
    )


class EmptyRepositoryTests(unittest.TestCase):
    def test_terminal_report_does_not_call_every_commit_uncounted(self):
        text = terminal_report(report())
        self.assertIn("counted                 0  (0.0%)", text)
        self.assertIn("will not count          0  (0.0%)", text)

    def test_json_shares_are_zero(self):
        payload = json_report(report())
        self.assertEqual(payload["commits"]["counted_share"], 0.0)
        self.assertEqual(payload["commits"]["total"], 0)
        self.assertIsNone(payload["streaks"]["busiest_day"])

    def test_pages_still_render(self):
        for view in ("overview", "identities", "branches"):
            self.assertIn("<!doctype html>", page(report(), view))


class EscapingTests(unittest.TestCase):
    def test_repository_and_author_names_are_escaped(self):
        evil = '<script>alert("x")</script>'
        built = build_report(
            commits=[commit("yhsn50505@gmail.com", "2026-12-07T10:00:00", name=evil)],
            branches=[],
            repo=evil,
            default_branch="main<&>",
            owner_login="youssef50505",
            allowed_emails={"yhsn50505@gmail.com"},
            generated_at=datetime(2026, 12, 8, 6, 0),
        )
        markup = page(built)
        self.assertNotIn("<script>alert", markup)
        self.assertIn("&lt;script&gt;", markup)
        self.assertIn("main&lt;&amp;&gt;", markup)

    def test_branch_names_are_escaped(self):
        from sanad.gitio import BranchState

        built = report(branches=[BranchState("feature/<b>", 3, datetime(2026, 12, 6, 9, 0))])
        markup = page(built, "branches")
        self.assertNotIn("feature/<b>", markup)
        self.assertIn("feature/&lt;b&gt;", markup)


class JsonShapeTests(unittest.TestCase):
    def test_it_names_the_schema_and_the_version(self):
        payload = json_report(report([commit("yhsn50505@gmail.com", "2026-12-07T10:00:00")]))
        self.assertEqual(payload["schema_version"], 2)
        self.assertEqual(payload["tool"], "sanad")
        self.assertEqual(payload["version"], __version__)

    def test_it_lists_the_configured_and_the_suggested_addresses(self):
        payload = json_report(
            report(
                [
                    commit("yhsn50505@gmail.com", "2026-12-07T10:00:00"),
                    commit("agent@instinct.com", "2026-12-07T11:00:00"),
                    commit("other@users.noreply.github.com", "2026-12-07T12:00:00"),
                ]
            )
        )
        self.assertEqual(payload["allowed_emails"], ["yhsn50505@gmail.com"])
        self.assertEqual(payload["suggested_emails"], ["agent@instinct.com"])
        self.assertEqual(payload["other_account_emails"], ["other@users.noreply.github.com"])

    def test_it_serialises_without_a_custom_encoder(self):
        json.dumps(json_report(report([commit("yhsn50505@gmail.com", "2026-12-07T10:00:00")])))


class FormatTests(unittest.TestCase):
    def test_heat_levels_cover_the_legend(self):
        self.assertEqual([heat_level(count) for count in (0, 1, 4, 8, 50)], [0, 1, 2, 3, 4])
        self.assertEqual(len(range(HEAT_LEVELS)), 5)

    def test_heatmap_ends_with_the_week_of_today(self):
        today = date(2026, 12, 8)
        columns = heatmap_weeks({today: 3}, today, weeks=4)
        self.assertEqual(len(columns), 4)
        self.assertEqual(columns[-1][0][0], date(2026, 12, 6))
        self.assertIn((today, 3), columns[-1])

    def test_month_labels_change_once_per_month(self):
        today = date(2026, 12, 8)
        labels = month_labels(heatmap_weeks({}, today, weeks=53))
        self.assertTrue(labels)
        indexes = [index for index, _ in labels]
        self.assertEqual(indexes, sorted(indexes))
        # A 53 week calendar starts and ends in the same month, so December can
        # appear twice; no two neighbours share a name.
        for (_, first), (_, second) in pairwise(labels):
            self.assertNotEqual(first, second)

    def test_percentages(self):
        self.assertEqual(fmt_pct(0.0), "0.0%")
        self.assertEqual(fmt_pct(1 / 3), "33.3%")


class StreakRenderTests(unittest.TestCase):
    def test_a_run_of_days_shows_in_the_calendar(self):
        today = date(2026, 12, 7)
        commits = [
            commit("yhsn50505@gmail.com", (today - timedelta(days=offset)).isoformat() + "T10:00:00")
            for offset in range(3)
        ]
        markup = page(report(commits))
        self.assertIn("1 commit on 2026-12-07", markup)
        self.assertIn("3 days", markup)
        self.assertIn("Current streak", markup)


if __name__ == "__main__":
    unittest.main()
