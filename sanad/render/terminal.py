"""The report as plain text."""

from __future__ import annotations

from ..analyze import Report
from .format import fmt_day, fmt_int, fmt_pct, fmt_stamp, sparkline


def terminal_report(report: Report, top: int = 10) -> str:
    lines: list[str] = []
    head = f"{report.repo}  ·  {fmt_stamp(report.generated_at)}  ·  branch {report.default_branch}"
    lines.append(head)
    lines.append("")
    lines.append("Commits            %8s" % fmt_int(report.total_commits))
    lines.append(
        "  counted          %8s  (%s)" % (fmt_int(report.counted_commits), fmt_pct(report.counted_share))
    )
    lines.append(
        "  will not count   %8s  (%s)" % (fmt_int(report.uncounted_commits), fmt_pct(report.uncounted_share))
    )
    lines.append("")
    busiest = (
        f"{fmt_day(report.busiest_day[0])} ({fmt_int(report.busiest_day[1])})" if report.busiest_day else "-"
    )
    lines.append("Current streak     %8s days" % fmt_int(report.current_streak))
    lines.append("Longest streak     %8s days" % fmt_int(report.longest_streak))
    lines.append("Busiest day        %8s" % busiest)
    lines.append(f"Last 30 days       {sparkline(report.days, report.generated_at.date())}")
    lines.append("")
    lines.append(
        "Branches           %8s not merged  ·  %s stranded commits"
        % (fmt_int(report.branch_count), fmt_int(report.stranded_commits))
    )
    lines.append("")
    lines.append("Identities")
    lines.append("  %8s  %7s  %-15s  %s" % ("COMMITS", "SHARE", "VERDICT", "EMAIL"))
    total = report.total_commits or 1
    for identity in report.identities[:top]:
        names = ", ".join(identity.names[:2])
        lines.append(
            "  %8s  %7s  %-15s  %s%s"
            % (
                fmt_int(identity.commits),
                fmt_pct(identity.commits / total),
                identity.verdict,
                identity.email,
                f"  ({names})" if names else "",
            )
        )
    if len(report.identities) > top:
        lines.append(
            "  %8s  %7s  %-15s  %s"
            % ("", "", "", "%d more identities, use --top" % (len(report.identities) - top))
        )
    suggestions = report.suggestions()
    others = report.other_accounts()
    if suggestions:
        lines.append("")
        lines.append("Add the addresses GitHub attributes to you, so their commits count:")
        for identity in suggestions[:5]:
            lines.append(f"  sanad check --allowed-email {identity.email}")
    if others:
        lines.append("")
        lines.append(
            "%d identities belong to other GitHub accounts; their commits stay theirs." % len(others)
        )
    return "\n".join(lines)
