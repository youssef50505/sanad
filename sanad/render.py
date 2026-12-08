"""Rendering: one report, three surfaces (terminal, HTML dashboard, JSON)."""

from __future__ import annotations

import html
from datetime import date, timedelta
from typing import Dict, List, Optional, Sequence, Tuple

from .analyze import Report, VERDICT_COUNTS
from .gitio import BranchState

SPARK = " ▁▂▃▄▅▆▇█"
HEAT_LEVELS = 5


# ---------------------------------------------------------------- formatting


def fmt_int(value: int) -> str:
    return "{:,}".format(value)


def fmt_pct(value: float) -> str:
    return "{:.1f}%".format(value * 100)


def fmt_day(value: Optional[date]) -> str:
    return value.isoformat() if value else "-"


def fmt_stamp(moment) -> str:
    return moment.strftime("%Y-%m-%d %H:%M %Z").strip()


def heat_level(count: int) -> int:
    if count <= 0:
        return 0
    if count < 3:
        return 1
    if count < 6:
        return 2
    if count < 10:
        return 3
    return 4


def sparkline(days: Dict[date, int], today: date, length: int = 30) -> str:
    """A 30 day bar of commit volume, empty days left blank."""
    counts = [days.get(today - timedelta(days=offset), 0) for offset in range(length - 1, -1, -1)]
    peak = max(counts) if counts else 0
    if peak <= 0:
        return " " * length
    bars = []
    for count in counts:
        if count <= 0:
            bars.append(" ")
            continue
        level = 1 + int(round((count / peak) * (len(SPARK) - 2)))
        bars.append(SPARK[min(len(SPARK) - 1, level)])
    return "".join(bars)


def heatmap_weeks(days: Dict[date, int], today: date, weeks: int = 53) -> List[List[Tuple[date, int]]]:
    """Columns of seven days, Sunday first, ending with the week of *today*."""
    start = today - timedelta(days=(weeks - 1) * 7)
    start -= timedelta(days=(start.weekday() + 1) % 7)
    columns: List[List[Tuple[date, int]]] = []
    for week in range(weeks):
        column = []
        for offset in range(7):
            day = start + timedelta(days=week * 7 + offset)
            column.append((day, days.get(day, 0)))
        columns.append(column)
    return columns


def month_labels(columns: Sequence[Sequence[Tuple[date, int]]]) -> List[Tuple[int, str]]:
    labels: List[Tuple[int, str]] = []
    seen = None
    for index, column in enumerate(columns):
        month = column[0][0].strftime("%b")
        if month != seen:
            labels.append((index, month))
            seen = month
    return labels


# ----------------------------------------------------------------- terminal


def terminal_report(report: Report, top: int = 10) -> str:
    lines: List[str] = []
    head = "%s  ·  %s  ·  branch %s" % (report.repo, fmt_stamp(report.generated_at), report.default_branch)
    lines.append(head)
    lines.append("")
    lines.append("Commits            %8s" % fmt_int(report.total_commits))
    lines.append("  counted          %8s  (%s)" % (fmt_int(report.counted_commits), fmt_pct(report.counted_share)))
    lines.append("  will not count   %8s  (%s)" % (fmt_int(report.uncounted_commits), fmt_pct(1 - report.counted_share)))
    lines.append("")
    busiest = "%s (%s)" % (fmt_day(report.busiest_day[0]), fmt_int(report.busiest_day[1])) if report.busiest_day else "-"
    lines.append("Current streak     %8s days" % fmt_int(report.current_streak))
    lines.append("Longest streak     %8s days" % fmt_int(report.longest_streak))
    lines.append("Busiest day        %8s" % busiest)
    lines.append("Last 30 days       %s" % sparkline(report.days, report.generated_at.date()))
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
                "  (%s)" % names if names else "",
            )
        )
    if len(report.identities) > top:
        lines.append("  %8s  %7s  %-15s  %s" % ("", "", "", "%d more identities, use --top" % (len(report.identities) - top)))
    suggestions = report.suggestions()
    others = report.other_accounts()
    if suggestions:
        lines.append("")
        lines.append("Add the addresses GitHub attributes to you, so their commits count:")
        for identity in suggestions[:5]:
            lines.append("  sanad check --allowed-email %s" % identity.email)
    if others:
        lines.append("")
        lines.append(
            "%d identities belong to other GitHub accounts; their commits stay theirs."
            % len(others)
        )
    return "\n".join(lines)


# --------------------------------------------------------------------- json


def json_report(report: Report) -> dict:
    return {
        "repo": report.repo,
        "default_branch": report.default_branch,
        "owner_login": report.owner_login,
        "generated_at": report.generated_at.isoformat(),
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


# --------------------------------------------------------------------- html

CSS = """
:root{
  --ink:#0b1220;--muted:#5b6472;--line:#e4e7ee;--bg:#f5f6f8;--card:#ffffff;
  --accent:#0f766e;--accent-soft:#e6f4f2;--ok:#067647;--ok-soft:#ecfdf3;
  --warn:#b42318;--warn-soft:#fef3f2;
}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--ink);
  font:15px/1.5 -apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,"Helvetica Neue",Arial,"Noto Sans Arabic",sans-serif}
a{color:inherit;text-decoration:none}
.wrap{max-width:1180px;margin:0 auto;padding:28px 24px 56px}
header{display:flex;align-items:center;justify-content:space-between;gap:16px;padding-bottom:18px}
.brand{display:flex;align-items:baseline;gap:12px}
.brand h1{font-size:21px;margin:0;letter-spacing:-.01em}
.brand span{color:var(--muted);font-size:13px}
.chip{display:inline-flex;align-items:center;gap:8px;background:var(--card);border:1px solid var(--line);
  border-radius:999px;padding:7px 14px;font-size:13px;color:var(--muted)}
.chip b{color:var(--ink);font-weight:600}
nav{display:flex;gap:4px;border-bottom:1px solid var(--line);margin-bottom:22px}
nav a{padding:10px 14px;font-size:14px;color:var(--muted);border-bottom:2px solid transparent;margin-bottom:-1px}
nav a.on{color:var(--accent);border-bottom-color:var(--accent);font-weight:600}
.cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(186px,1fr));gap:14px;margin-bottom:22px}
.card{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:16px 18px}
.card .k{font-size:12px;letter-spacing:.05em;text-transform:uppercase;color:var(--muted);margin-bottom:8px}
.card .v{font-size:26px;font-weight:650;letter-spacing:-.02em}
.card .s{font-size:12.5px;color:var(--muted);margin-top:6px}
.panel{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:20px 22px;margin-bottom:22px}
.panel h2{font-size:15px;margin:0 0 4px}
.panel p.note{margin:0 0 18px;color:var(--muted);font-size:13px}
table{width:100%;border-collapse:collapse}
th{text-align:left;font-size:11.5px;letter-spacing:.05em;text-transform:uppercase;color:var(--muted);
  font-weight:600;padding:0 10px 10px}
td{padding:11px 10px;border-top:1px solid var(--line);font-size:13.5px;vertical-align:middle}
td.num,th.num{text-align:right;font-variant-numeric:tabular-nums}
td.mail{font-family:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;font-size:12.5px}
.pill{display:inline-block;border-radius:999px;padding:3px 10px;font-size:12px;font-weight:600;white-space:nowrap}
.pill.ok{background:var(--ok-soft);color:var(--ok)}
.pill.no{background:var(--warn-soft);color:var(--warn)}
.bar{height:6px;border-radius:999px;background:#eef1f5;overflow:hidden;min-width:70px}
.bar>i{display:block;height:100%;background:var(--accent)}
.share{display:flex;align-items:center;gap:10px;min-width:150px}
.share span{font-variant-numeric:tabular-nums;color:var(--muted);font-size:12.5px;min-width:44px}
.heat{display:grid;grid-auto-flow:column;grid-template-rows:repeat(7,14px);gap:4px;overflow-x:auto;padding-bottom:6px}
.col{display:flex;flex-direction:column;gap:3px}
.cell{width:14px;height:14px;border-radius:3px;background:#eef1f5}
.l1{background:#cfe9e4}.l2{background:#9ad3c9}.l3{background:#4aa89b}.l4{background:#0f766e}
.months{display:grid;gap:4px;color:var(--muted);font-size:11px;margin-bottom:6px}
.months span{white-space:nowrap;overflow:visible}
.nowrap{white-space:nowrap}
.legend{display:flex;align-items:center;gap:6px;color:var(--muted);font-size:12px;margin-top:12px}
.legend .cell{width:11px;height:11px}
.empty{color:var(--muted);font-size:13.5px;padding:14px 10px}
footer{color:var(--muted);font-size:12px;display:flex;justify-content:space-between;gap:12px;flex-wrap:wrap}
"""


def _e(value) -> str:
    return html.escape(str(value))


def _stat(label: str, value: str, sub: str = "") -> str:
    sub_html = '<div class="s">%s</div>' % _e(sub) if sub else ""
    return '<div class="card"><div class="k">%s</div><div class="v">%s</div>%s</div>' % (_e(label), _e(value), sub_html)


def _heatmap_html(report: Report) -> str:
    columns = heatmap_weeks(report.days, report.generated_at.date())
    weeks = len(columns)
    labels = month_labels(columns)
    label_html = []
    for position, (index, name) in enumerate(labels):
        end = labels[position + 1][0] if position + 1 < len(labels) else weeks
        span = max(1, min(end - index, 4))
        label_html.append('<span style="grid-column:%d / span %d">%s</span>' % (index + 1, span, _e(name)))
    cells = []
    for column in columns:
        for day, count in column:
            title = "%d commit%s on %s" % (count, "" if count == 1 else "s", day.isoformat())
            cells.append('<div class="cell l%d" title="%s"></div>' % (heat_level(count), _e(title)))
    legend = "".join('<div class="cell l%d"></div>' % level for level in range(HEAT_LEVELS))
    return (
        '<div class="months" style="grid-template-columns:repeat(%d,14px)">%s</div>'
        '<div class="heat" style="grid-template-columns:repeat(%d,14px)">%s</div>'
        '<div class="legend"><span>fewer</span>%s<span>more</span></div>'
        % (weeks, "".join(label_html), weeks, "".join(cells), legend)
    )


def _identity_rows(report: Report, limit: Optional[int] = None) -> str:
    total = report.total_commits or 1
    rows = []
    identities = report.identities if limit is None else report.identities[:limit]
    for identity in identities:
        share = identity.commits / total
        pill = "ok" if identity.counts else "no"
        rows.append(
            "<tr>"
            '<td class="mail">%s</td>'
            "<td>%s</td>"
            '<td class="num">%s</td>'
            '<td><div class="share"><div class="bar"><i style="width:%.1f%%"></i></div><span>%s</span></div></td>'
            '<td class="nowrap">%s</td>'
            '<td><span class="pill %s">%s</span></td>'
            "</tr>"
            % (
                _e(identity.email),
                _e(", ".join(identity.names[:3])),
                _e(fmt_int(identity.commits)),
                share * 100,
                _e(fmt_pct(share)),
                _e(identity.last_seen.strftime("%Y-%m-%d")),
                pill,
                _e(identity.verdict),
            )
        )
    if not rows:
        return '<tr><td class="empty" colspan="6">No commits found on this branch.</td></tr>'
    return "".join(rows)


def _branch_rows(report: Report, limit: Optional[int] = None) -> str:
    branches: Sequence[BranchState] = report.branches if limit is None else report.branches[:limit]
    today = report.generated_at.date()
    rows = []
    for branch in branches:
        age = (today - branch.last_committed_at.date()).days
        rows.append(
            "<tr>"
            '<td class="mail">%s</td>'
            '<td class="num">%s</td>'
            '<td class="num">%s</td>'
            '<td class="nowrap">%s</td>'
            "</tr>"
            % (
                _e(branch.name),
                _e(fmt_int(branch.ahead)),
                _e(fmt_int(age)),
                _e(branch.last_committed_at.strftime("%Y-%m-%d %H:%M")),
            )
        )
    if not rows:
        return '<tr><td class="empty" colspan="4">No unmerged branches. Every commit is on the default branch.</td></tr>'
    return "".join(rows)


def page(report: Report, view: str = "overview") -> str:
    nav = [("overview", "/", "Overview"), ("identities", "/identities", "Identities"), ("branches", "/branches", "Branches")]
    nav_html = "".join(
        '<a href="%s" class="%s">%s</a>' % (href, "on" if key == view else "", label) for key, href, label in nav
    )

    cards = [
        _stat("Counted commits", fmt_int(report.counted_commits), fmt_pct(report.counted_share) + " of " + fmt_int(report.total_commits)),
        _stat("Will not count", fmt_int(report.uncounted_commits), "%d identities to configure" % len(report.suggestions())),
        _stat("Current streak", "%d days" % report.current_streak, "longest %d days" % report.longest_streak),
        _stat("Branches not merged", fmt_int(report.branch_count), "%s stranded commits" % fmt_int(report.stranded_commits)),
    ]

    sections = []
    sections.append('<div class="cards">%s</div>' % "".join(cards))

    if view == "overview":
        sections.append(
            '<div class="panel"><h2>Contribution calendar</h2>'
            '<p class="note">Commits that count, by author date, for the last 53 weeks.</p>%s</div>'
            % _heatmap_html(report)
        )
        sections.append(
            '<div class="panel"><h2>Author identities</h2>'
            '<p class="note">Only the addresses GitHub attributes to the account reach the graph.</p>'
            "<table><thead><tr><th>Email</th><th>Name</th><th class=\"num\">Commits</th><th>Share</th>"
            "<th>Last commit</th><th>Verdict</th></tr></thead><tbody>%s</tbody></table>"
            '<p class="note" style="margin:14px 0 0"><a href="/identities" style="color:var(--accent)">All %d identities</a></p>'
            "</div>" % (_identity_rows(report, limit=6), len(report.identities))
        )
        sections.append(
            '<div class="panel"><h2>Branch backlog</h2>'
            '<p class="note">Work that is not on the default branch does not count yet.</p>'
            '<table><thead><tr><th>Branch</th><th class="num">Commits ahead</th><th class="num">Days since</th>'
            "<th>Last commit</th></tr></thead><tbody>%s</tbody></table>"
            '<p class="note" style="margin:14px 0 0"><a href="/branches" style="color:var(--accent)">All %d branches</a></p>'
            "</div>" % (_branch_rows(report, limit=6), report.branch_count)
        )
    elif view == "identities":
        sections.append(
            '<div class="panel"><h2>Author identities</h2>'
            '<p class="note">%s commits across %d identities. An address counts when it is the account\'s own '
            "GitHub noreply address or one you list in the audit configuration.</p>"
            "<table><thead><tr><th>Email</th><th>Name</th><th class=\"num\">Commits</th><th>Share</th>"
            "<th>Last commit</th><th>Verdict</th></tr></thead><tbody>%s</tbody></table></div>"
            % (fmt_int(report.total_commits), len(report.identities), _identity_rows(report))
        )
    else:
        sections.append(
            '<div class="panel"><h2>Branch backlog</h2>'
            '<p class="note">%d branches carry %s commits that are not on %s.</p>'
            '<table><thead><tr><th>Branch</th><th class="num">Commits ahead</th><th class="num">Days since</th>'
            "<th>Last commit</th></tr></thead><tbody>%s</tbody></table></div>"
            % (report.branch_count, fmt_int(report.stranded_commits), _e(report.default_branch), _branch_rows(report))
        )

    footer = "<span>sanad %s</span><span>generated %s</span>" % (
        _e(__import__("sanad").__version__),
        _e(fmt_stamp(report.generated_at)),
    )

    return (
        "<!doctype html><html lang=\"en\"><head><meta charset=\"utf-8\">"
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        "<title>sanad · %s</title><style>%s</style></head><body><div class=\"wrap\">"
        '<header><div class="brand"><h1>sanad</h1><span>repository audit</span></div>'
        '<div class="chip"><b>%s</b><span>branch %s</span></div></header>'
        "<nav>%s</nav>%s<footer>%s</footer></div></body></html>"
        % (
            _e(report.repo),
            CSS,
            _e(report.repo),
            _e(report.default_branch),
            nav_html,
            "".join(sections),
            footer,
        )
    )
