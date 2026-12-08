"""Pure analysis: commits and branches in, one audit report out.

Nothing in this module touches the disk or the network, which keeps the rules
behind every verdict unit-testable.
"""

from __future__ import annotations

import itertools
import re
from collections import Counter, defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

from .gitio import BranchState, Commit

VERDICT_COUNTS = "counts"
VERDICT_UNCOUNTED = "will not count"

_NOREPLY = re.compile(r"^(?:(\d+)\+)?([A-Za-z0-9._-]+)@users\.noreply\.github\.com$", re.IGNORECASE)


def normalize_email(email: str) -> str:
    """Lower case and strip, which is how two spellings of one address compare."""
    return email.strip().lower()


def noreply_login(email: str) -> str | None:
    """The GitHub login carried by a users.noreply.github.com address."""
    match = _NOREPLY.match(email.strip())
    return match.group(2) if match else None


def counts_on_graph(email: str, allowed_emails: Iterable[str], owner_login: str | None) -> bool:
    """Would a commit with this author email land on the owner's contribution graph?

    Two ways to qualify:

    1. the address is listed in the audit configuration (that is how a personal
       address gets on the graph), or
    2. the address is the owner's own GitHub noreply address, which GitHub always
       attributes to the account it names.
    """
    return _counts(normalize_email(email), frozenset(normalize_email(a) for a in allowed_emails), owner_login)


def _counts(email: str, allowed: frozenset[str], owner_login: str | None) -> bool:
    """The same rule as :func:`counts_on_graph`, with the addresses already normalised.

    ``build_report`` calls the verdict once per identity, so it normalises the
    configuration once instead of rebuilding the set on every call.
    """
    if email in allowed:
        return True
    login = noreply_login(email)
    return bool(login and owner_login and login.lower() == owner_login.lower())


@dataclass(frozen=True)
class Identity:
    email: str
    names: tuple[str, ...]
    commits: int
    first_seen: datetime
    last_seen: datetime
    counts: bool

    @property
    def verdict(self) -> str:
        return VERDICT_COUNTS if self.counts else VERDICT_UNCOUNTED

    @property
    def label(self) -> str:
        return ", ".join(self.names) if self.names else self.email


@dataclass
class Report:
    repo: str
    default_branch: str
    owner_login: str | None
    total_commits: int
    counted_commits: int
    uncounted_commits: int
    identities: list[Identity]
    days: dict[date, int]
    current_streak: int
    longest_streak: int
    busiest_day: tuple[date, int] | None
    branches: list[BranchState]
    stranded_commits: int
    allowed_emails: set[str]
    generated_at: datetime
    first_commit_at: datetime | None = None
    last_commit_at: datetime | None = None
    suggestion_emails: tuple[str, ...] = field(default=())
    other_account_emails: tuple[str, ...] = field(default=())

    @property
    def branch_count(self) -> int:
        return len(self.branches)

    @property
    def counted_share(self) -> float:
        return (self.counted_commits / self.total_commits) if self.total_commits else 0.0

    @property
    def uncounted_share(self) -> float:
        """Share of commits that will not count.

        Computed from the counts, not as ``1 - counted_share``: an empty branch
        would otherwise report every commit as uncounted.
        """
        return (self.uncounted_commits / self.total_commits) if self.total_commits else 0.0

    def days_sorted(self) -> list[tuple[date, int]]:
        return sorted(self.days.items())

    def streak_of_counted_days(self) -> int:
        return self.current_streak

    def suggestions(self) -> list[Identity]:
        """Uncounted identities worth adding to the configuration, biggest first.

        Another person's GitHub noreply address is left out: that commit belongs
        to their account, not this one, so there is nothing to configure.
        """
        wanted = set(self.suggestion_emails)
        return [identity for identity in self.identities if identity.email in wanted]

    def other_accounts(self) -> list[Identity]:
        """Uncounted identities that belong to somebody else's GitHub account."""
        wanted = set(self.other_account_emails)
        return [identity for identity in self.identities if identity.email in wanted]


def streaks(days: dict[date, int], today: date) -> tuple[int, int]:
    """(current, longest) streak of days with at least one commit.

    The current streak still counts when today has no commits yet, which is how
    GitHub reports a streak early in the day.
    """
    active = sorted(day for day, count in days.items() if count > 0)
    if not active:
        return 0, 0

    longest = 1
    run = 1
    for previous, current in itertools.pairwise(active):
        if current - previous == timedelta(days=1):
            run += 1
            longest = max(longest, run)
        else:
            run = 1

    anchor = today if days.get(today, 0) > 0 else today - timedelta(days=1)
    current_streak = 0
    cursor = anchor
    active_set = set(active)
    while cursor in active_set:
        current_streak += 1
        cursor -= timedelta(days=1)
    return current_streak, longest


def build_report(
    commits: Sequence[Commit],
    branches: Sequence[BranchState],
    repo: str,
    default_branch: str,
    owner_login: str | None,
    allowed_emails: Iterable[str],
    generated_at: datetime | None = None,
) -> Report:
    """Assemble the audit report from a commit list and a branch backlog."""
    allowed: set[str] = {normalize_email(address) for address in allowed_emails if address.strip()}
    frozen = frozenset(allowed)
    generated_at = generated_at or datetime.now().astimezone()

    per_email: dict[str, list[Commit]] = defaultdict(list)
    for commit in commits:
        per_email[commit.author_email].append(commit)

    identities: list[Identity] = []
    for email, group in per_email.items():
        names = Counter(commit.author_name for commit in group)
        identities.append(
            Identity(
                email=email,
                names=tuple(name for name, _ in names.most_common()),
                commits=len(group),
                first_seen=min(commit.authored_at for commit in group),
                last_seen=max(commit.authored_at for commit in group),
                counts=_counts(email, frozen, owner_login),
            )
        )
    identities.sort(key=lambda identity: (-identity.commits, identity.email))

    suggestions: list[str] = []
    others: list[str] = []
    for identity in identities:
        if identity.counts:
            continue
        login = noreply_login(identity.email)
        if login and owner_login and login.lower() != owner_login.lower():
            others.append(identity.email)
        else:
            suggestions.append(identity.email)

    days: dict[date, int] = defaultdict(int)
    for identity in identities:
        if not identity.counts:
            continue
        for commit in per_email[identity.email]:
            days[commit.authored_at.date()] += 1

    today = generated_at.date()
    current_streak, longest_streak = streaks(dict(days), today)
    busiest = max(days.items(), key=lambda item: (item[1], item[0])) if days else None

    counted = sum(identity.commits for identity in identities if identity.counts)
    total = len(commits)

    return Report(
        repo=repo,
        default_branch=default_branch,
        owner_login=owner_login,
        total_commits=total,
        counted_commits=counted,
        uncounted_commits=total - counted,
        identities=identities,
        days=dict(days),
        current_streak=current_streak,
        longest_streak=longest_streak,
        busiest_day=busiest,
        branches=list(branches),
        stranded_commits=sum(branch.ahead for branch in branches),
        allowed_emails=allowed,
        generated_at=generated_at,
        first_commit_at=min((commit.authored_at for commit in commits), default=None),
        last_commit_at=max((commit.authored_at for commit in commits), default=None),
        suggestion_emails=tuple(suggestions),
        other_account_emails=tuple(others),
    )
