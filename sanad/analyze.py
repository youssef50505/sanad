"""Pure analysis: commits and branches in, one audit report out.

Nothing in this module touches the disk or the network, which keeps the rules
behind every verdict unit-testable.
"""

from __future__ import annotations

import re
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Dict, Iterable, List, Optional, Sequence, Set, Tuple

from .gitio import BranchState, Commit

VERDICT_COUNTS = "counts"
VERDICT_UNCOUNTED = "will not count"

_NOREPLY = re.compile(r"^(?:(\d+)\+)?([A-Za-z0-9._-]+)@users\.noreply\.github\.com$", re.IGNORECASE)


def noreply_login(email: str) -> Optional[str]:
    """The GitHub login carried by a users.noreply.github.com address."""
    match = _NOREPLY.match(email.strip())
    return match.group(2) if match else None


def counts_on_graph(email: str, allowed_emails: Set[str], owner_login: Optional[str]) -> bool:
    """Would a commit with this author email land on the owner's contribution graph?

    Two ways to qualify:

    1. the address is listed in the audit configuration (that is how a personal
       address gets on the graph), or
    2. the address is the owner's own GitHub noreply address, which GitHub always
       attributes to the account it names.
    """
    candidate = email.strip().lower()
    if candidate in {address.strip().lower() for address in allowed_emails}:
        return True
    login = noreply_login(candidate)
    if login and owner_login and login.lower() == owner_login.lower():
        return True
    return False


@dataclass(frozen=True)
class Identity:
    email: str
    names: Tuple[str, ...]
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
    owner_login: Optional[str]
    total_commits: int
    counted_commits: int
    uncounted_commits: int
    identities: List[Identity]
    days: Dict[date, int]
    current_streak: int
    longest_streak: int
    busiest_day: Optional[Tuple[date, int]]
    branches: List[BranchState]
    stranded_commits: int
    allowed_emails: Set[str]
    generated_at: datetime
    first_commit_at: Optional[datetime] = None
    last_commit_at: Optional[datetime] = None

    @property
    def branch_count(self) -> int:
        return len(self.branches)

    @property
    def counted_share(self) -> float:
        return (self.counted_commits / self.total_commits) if self.total_commits else 0.0

    def days_sorted(self) -> List[Tuple[date, int]]:
        return sorted(self.days.items())

    def streak_of_counted_days(self) -> int:
        return self.current_streak

    def suggestions(self) -> List[Identity]:
        """Uncounted identities worth adding to the configuration, biggest first.

        Another person's GitHub noreply address is left out: that commit belongs
        to their account, not this one, so there is nothing to configure.
        """
        candidates = []
        for identity in self.identities:
            if identity.counts:
                continue
            login = noreply_login(identity.email)
            if login and self.owner_login and login.lower() != self.owner_login.lower():
                continue
            candidates.append(identity)
        return candidates

    def other_accounts(self) -> List[Identity]:
        """Uncounted identities that belong to somebody else's GitHub account."""
        return [identity for identity in self.identities if not identity.counts and identity not in self.suggestions()]


def streaks(days: Dict[date, int], today: date) -> Tuple[int, int]:
    """(current, longest) streak of days with at least one commit.

    The current streak still counts when today has no commits yet, which is how
    GitHub reports a streak early in the day.
    """
    active = sorted(day for day, count in days.items() if count > 0)
    if not active:
        return 0, 0

    longest = 1
    run = 1
    for previous, current in zip(active, active[1:]):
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
    owner_login: Optional[str],
    allowed_emails: Iterable[str],
    generated_at: Optional[datetime] = None,
) -> Report:
    """Assemble the audit report from a commit list and a branch backlog."""
    allowed: Set[str] = {address.strip().lower() for address in allowed_emails if address.strip()}
    generated_at = generated_at or datetime.now().astimezone()

    per_email: Dict[str, List[Commit]] = defaultdict(list)
    for commit in commits:
        per_email[commit.author_email].append(commit)

    identities: List[Identity] = []
    for email, group in per_email.items():
        names = Counter(commit.author_name for commit in group)
        identities.append(
            Identity(
                email=email,
                names=tuple(name for name, _ in names.most_common()),
                commits=len(group),
                first_seen=min(commit.authored_at for commit in group),
                last_seen=max(commit.authored_at for commit in group),
                counts=counts_on_graph(email, allowed, owner_login),
            )
        )
    identities.sort(key=lambda identity: (-identity.commits, identity.email))

    days: Dict[date, int] = defaultdict(int)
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
    )
