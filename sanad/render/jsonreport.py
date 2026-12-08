"""The report as JSON, for a script or a monitor."""

from __future__ import annotations

from .. import __version__
from ..analyze import Report
from .format import fmt_day

SCHEMA_VERSION = 2


def json_report(report: Report) -> dict:
    return {
        "schema_version": SCHEMA_VERSION,
        "tool": "sanad",
        "version": __version__,
        "repo": report.repo,
        "default_branch": report.default_branch,
        "owner_login": report.owner_login,
        "generated_at": report.generated_at.isoformat(),
        "allowed_emails": sorted(report.allowed_emails),
        "commits": {
            "total": report.total_commits,
            "counted": report.counted_commits,
            "uncounted": report.uncounted_commits,
            "counted_share": round(report.counted_share, 4),
        },
        "streaks": {
            "current": report.current_streak,
            "longest": report.longest_streak,
            "busiest_day": fmt_day(report.busiest_day[0]) if report.busiest_day else None,
            "busiest_day_commits": report.busiest_day[1] if report.busiest_day else None,
        },
        "identities": [
            {
                "email": identity.email,
                "names": list(identity.names),
                "commits": identity.commits,
                "first_seen": identity.first_seen.isoformat(),
                "last_seen": identity.last_seen.isoformat(),
                "counts": identity.counts,
                "verdict": identity.verdict,
            }
            for identity in report.identities
        ],
        "suggested_emails": list(report.suggestion_emails),
        "other_account_emails": list(report.other_account_emails),
        "branches": [
            {
                "name": branch.name,
                "commits_ahead": branch.ahead,
                "last_commit": branch.last_committed_at.isoformat(),
            }
            for branch in report.branches
        ],
        "stranded_commits": report.stranded_commits,
        "days": {day.isoformat(): count for day, count in report.days_sorted()},
    }
