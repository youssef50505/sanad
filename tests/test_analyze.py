"""Unit tests for the pure analysis rules."""

from __future__ import annotations

import unittest
from datetime import date, datetime, timedelta, timezone

from sanad.analyze import (
    VERDICT_COUNTS,
    VERDICT_UNCOUNTED,
    build_report,
    counts_on_graph,
    noreply_login,
    streaks,
)
from sanad.gitio import BranchState, Commit

TZ = timezone(timedelta(hours=2))


def commit(email: str, when: str, name: str = "Youssef Hassan") -> Commit:
    return Commit(
        sha="0" * 40,
        author_name=name,
        author_email=email,
        authored_at=datetime.fromisoformat(when).replace(tzinfo=TZ),
        subject="a commit",
    )


class NoreplyLoginTests(unittest.TestCase):
    def test_plain_noreply_address(self):
        self.assertEqual(noreply_login("youssef50505@users.noreply.github.com"), "youssef50505")

    def test_id_prefixed_noreply_address(self):
        self.assertEqual(
            noreply_login("127223595+kerolosmichelle@users.noreply.github.com"), "kerolosmichelle"
        )

    def test_other_addresses(self):
        self.assertIsNone(noreply_login("yhsn50505@gmail.com"))
        self.assertIsNone(noreply_login("agent@instinct.com"))


class VerdictTests(unittest.TestCase):
    def test_listed_address_counts(self):
        self.assertTrue(counts_on_graph("yhsn50505@gmail.com", {"yhsn50505@gmail.com"}, "youssef50505"))

    def test_owner_noreply_counts_without_configuration(self):
        self.assertTrue(counts_on_graph("youssef50505@users.noreply.github.com", set(), "youssef50505"))

    def test_someone_elses_noreply_does_not_count(self):
        self.assertFalse(counts_on_graph("kerolosmichelle@users.noreply.github.com", set(), "youssef50505"))

    def test_agent_identity_does_not_count(self):
        self.assertFalse(counts_on_graph("agent@instinct.com", {"yhsn50505@gmail.com"}, "youssef50505"))

    def test_matching_is_case_insensitive(self):
        self.assertTrue(counts_on_graph("Yhsn50505@Gmail.com", {"yhsn50505@gmail.com"}, None))


class StreakTests(unittest.TestCase):
    def test_empty(self):
        self.assertEqual(streaks({}, date(2026, 12, 8)), (0, 0))

    def test_current_streak_counts_from_yesterday_when_today_is_quiet(self):
        days = {date(2026, 12, 6): 3, date(2026, 12, 7): 1}
        self.assertEqual(streaks(days, date(2026, 12, 8)), (2, 2))

    def test_gap_resets_the_current_streak(self):
        days = {date(2026, 12, 4): 5, date(2026, 12, 7): 2}
        self.assertEqual(streaks(days, date(2026, 12, 7)), (1, 1))

    def test_longest_streak_survives_an_older_run(self):
        days = {date(2026, 11, 30) + timedelta(days=offset): 1 for offset in range(6)}
        days[date(2026, 12, 7)] = 1
        self.assertEqual(streaks(days, date(2026, 12, 7)), (1, 6))


class ReportTests(unittest.TestCase):
    def setUp(self):
        self.commits = [
            commit("yhsn50505@gmail.com", "2026-12-01T10:00:00"),
            commit("yhsn50505@gmail.com", "2026-12-02T11:00:00"),
            commit("yhsn50505@gmail.com", "2026-12-02T12:00:00"),
            commit("youssef50505@users.noreply.github.com", "2026-12-02T13:00:00"),
            commit("agent@instinct.com", "2026-12-03T09:00:00", name="Instinct Agent"),
            commit("agent@instinct.com", "2026-12-03T10:00:00", name="Instinct Agent"),
        ]
        self.branches = [
            BranchState("feature/a", 4, datetime(2026, 12, 2, 9, 0, tzinfo=TZ)),
            BranchState("feature/b", 2, datetime(2026, 12, 1, 9, 0, tzinfo=TZ)),
        ]

    def report(self):
        return build_report(
            commits=self.commits,
            branches=self.branches,
            repo="youssef50505/PharmaCore",
            default_branch="main",
            owner_login="youssef50505",
            allowed_emails={"yhsn50505@gmail.com"},
            generated_at=datetime(2026, 12, 8, 6, 0, tzinfo=TZ),
        )

    def test_totals_split_counted_and_uncounted(self):
        report = self.report()
        self.assertEqual(report.total_commits, 6)
        self.assertEqual(report.counted_commits, 4)
        self.assertEqual(report.uncounted_commits, 2)
        self.assertAlmostEqual(report.counted_share, 4 / 6)

    def test_identities_are_sorted_by_commits(self):
        report = self.report()
        self.assertEqual(next(identity.email for identity in report.identities), "yhsn50505@gmail.com")
        verdicts = {identity.email: identity.verdict for identity in report.identities}
        self.assertEqual(verdicts["agent@instinct.com"], VERDICT_UNCOUNTED)
        self.assertEqual(verdicts["yhsn50505@gmail.com"], VERDICT_COUNTS)

    def test_days_only_hold_counted_commits(self):
        report = self.report()
        self.assertEqual(report.days[date(2026, 12, 1)], 1)
        self.assertEqual(report.days[date(2026, 12, 2)], 3)
        self.assertNotIn(date(2026, 12, 3), report.days)

    def test_branch_backlog_totals(self):
        report = self.report()
        self.assertEqual(report.branch_count, 2)
        self.assertEqual(report.stranded_commits, 6)

    def test_busiest_day_breaks_ties_by_date(self):
        report = self.report()
        self.assertEqual(report.busiest_day, (date(2026, 12, 2), 3))

    def test_suggestions_name_the_uncounted_identities(self):
        report = self.report()
        self.assertEqual([identity.email for identity in report.suggestions()], ["agent@instinct.com"])

    def test_another_persons_noreply_address_is_not_a_suggestion(self):
        commits = [
            *self.commits,
            commit("kerolosmichelle@users.noreply.github.com", "2026-12-04T09:00:00", name="kerolosmichelle"),
        ]
        report = build_report(
            commits=commits,
            branches=[],
            repo="youssef50505/PharmaCore",
            default_branch="main",
            owner_login="youssef50505",
            allowed_emails={"yhsn50505@gmail.com"},
            generated_at=datetime(2026, 12, 8, 6, 0, tzinfo=TZ),
        )
        self.assertEqual([identity.email for identity in report.suggestions()], ["agent@instinct.com"])
        self.assertEqual(
            [identity.email for identity in report.other_accounts()],
            ["kerolosmichelle@users.noreply.github.com"],
        )


if __name__ == "__main__":
    unittest.main()
