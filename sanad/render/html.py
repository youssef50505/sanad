"""The dashboard pages: one report rendered as self-contained HTML."""

from __future__ import annotations

import html
from collections.abc import Sequence

from .. import __version__
from ..analyze import Report
from ..gitio import BranchState
from .format import HEAT_LEVELS, fmt_int, fmt_pct, fmt_stamp, heat_level, heatmap_weeks, month_labels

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

NAV = (
    ("overview", "/", "Overview"),
    ("identities", "/identities", "Identities"),
    ("branches", "/branches", "Branches"),
)

IDENTITY_HEAD = (
    '<thead><tr><th scope="col">Email</th><th scope="col">Name</th><th scope="col" class="num">Commits</th>'
    '<th scope="col">Share</th><th scope="col">Last commit</th><th scope="col">Verdict</th></tr></thead>'
)

BRANCH_HEAD = (
    '<thead><tr><th scope="col">Branch</th><th scope="col" class="num">Commits ahead</th>'
    '<th scope="col" class="num">Days since</th><th scope="col">Last commit</th></tr></thead>'
)


def _e(value: object) -> str:
    """Escape for HTML text and attribute values.

    Every string on these pages can come from the audited repository (author
    names, email addresses, branch names), so nothing is written raw.
    """
    return html.escape(str(value), quote=True)


def _stat(label: str, value: str, sub: str = "") -> str:
    sub_html = f'<div class="s">{_e(sub)}</div>' if sub else ""
    return (
        f'<div class="card"><div class="k">{_e(label)}</div><div class="v">{_e(value)}</div>{sub_html}</div>'
    )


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


def _identity_rows(report: Report, limit: int | None = None) -> str:
    total = report.total_commits or 1
    rows = []
    identities = report.identities if limit is None else report.identities[:limit]
    for identity in identities:
        share = identity.commits / total
        pill = "ok" if identity.counts else "no"
        rows.append(
            "<tr>"
            '<td class="mail">{}</td>'
            "<td>{}</td>"
            '<td class="num">{}</td>'
            '<td><div class="share"><div class="bar"><i style="width:{:.1f}%"></i></div><span>{}</span></div></td>'
            '<td class="nowrap">{}</td>'
            '<td><span class="pill {}">{}</span></td>'
            "</tr>".format(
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


def _branch_rows(report: Report, limit: int | None = None) -> str:
    branches: Sequence[BranchState] = report.branches if limit is None else report.branches[:limit]
    today = report.generated_at.date()
    rows = []
    for branch in branches:
        age = (today - branch.last_committed_at.date()).days
        rows.append(
            "<tr>"
            '<td class="mail">{}</td>'
            '<td class="num">{}</td>'
            '<td class="num">{}</td>'
            '<td class="nowrap">{}</td>'
            "</tr>".format(
                _e(branch.name),
                _e(fmt_int(branch.ahead)),
                _e(fmt_int(age)),
                _e(branch.last_committed_at.strftime("%Y-%m-%d %H:%M")),
            )
        )
    if not rows:
        return '<tr><td class="empty" colspan="4">No unmerged branches. Every commit is on the default branch.</td></tr>'
    return "".join(rows)


def _section(title: str, note: str, body: str, more: str = "") -> str:
    return f'<div class="panel"><h2>{_e(title)}</h2><p class="note">{note}</p>{body}{more}</div>'


def page(report: Report, view: str = "overview") -> str:
    nav_html = "".join(
        '<a href="{}" class="{}"{}>{}</a>'.format(
            href, "on" if key == view else "", ' aria-current="page"' if key == view else "", _e(label)
        )
        for key, href, label in NAV
    )

    cards = [
        _stat(
            "Counted commits",
            fmt_int(report.counted_commits),
            fmt_pct(report.counted_share) + " of " + fmt_int(report.total_commits),
        ),
        _stat(
            "Will not count",
            fmt_int(report.uncounted_commits),
            "%d identities to configure" % len(report.suggestions()),
        ),
        _stat("Current streak", "%d days" % report.current_streak, "longest %d days" % report.longest_streak),
        _stat(
            "Branches not merged",
            fmt_int(report.branch_count),
            f"{fmt_int(report.stranded_commits)} stranded commits",
        ),
    ]

    sections = ['<div class="cards">{}</div>'.format("".join(cards))]

    if view == "overview":
        sections.append(
            _section(
                "Contribution calendar",
                "Commits that count, by author date, for the last 53 weeks.",
                _heatmap_html(report),
            )
        )
        sections.append(
            _section(
                "Author identities",
                "Only the addresses GitHub attributes to the account reach the graph.",
                f"<table>{IDENTITY_HEAD}<tbody>{_identity_rows(report, limit=6)}</tbody></table>",
                '<p class="note" style="margin:14px 0 0"><a href="/identities" style="color:var(--accent)">'
                "All %d identities</a></p>" % len(report.identities),
            )
        )
        sections.append(
            _section(
                "Branch backlog",
                "Work that is not on the default branch does not count yet.",
                f"<table>{BRANCH_HEAD}<tbody>{_branch_rows(report, limit=6)}</tbody></table>",
                '<p class="note" style="margin:14px 0 0"><a href="/branches" style="color:var(--accent)">'
                "All %d branches</a></p>" % report.branch_count,
            )
        )
    elif view == "identities":
        sections.append(
            _section(
                "Author identities",
                "%s commits across %d identities. An address counts when it is the account's own "
                "GitHub noreply address or one you list in the audit configuration."
                % (fmt_int(report.total_commits), len(report.identities)),
                f"<table>{IDENTITY_HEAD}<tbody>{_identity_rows(report)}</tbody></table>",
            )
        )
    else:
        sections.append(
            _section(
                "Branch backlog",
                "%d branches carry %s commits that are not on %s."
                % (report.branch_count, fmt_int(report.stranded_commits), _e(report.default_branch)),
                f"<table>{BRANCH_HEAD}<tbody>{_branch_rows(report)}</tbody></table>",
            )
        )

    footer = (
        f"<span>sanad {_e(__version__)}</span><span>generated {_e(fmt_stamp(report.generated_at))}</span>"
    )

    return (
        '<!doctype html><html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        '<title>sanad · {}</title><style>{}</style></head><body><div class="wrap">'
        '<header><div class="brand"><h1>sanad</h1><span>repository audit</span></div>'
        '<div class="chip"><b>{}</b><span>branch {}</span></div></header>'
        "<nav>{}</nav>{}<footer>{}</footer></div></body></html>".format(
            _e(report.repo),
            CSS,
            _e(report.repo),
            _e(report.default_branch),
            nav_html,
            "".join(sections),
            footer,
        )
    )
