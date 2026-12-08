"""Read-only access to a git repository.

Every function here shells out to the git binary. Nothing in this module writes
to the repository, so it is safe to point at a checkout you are working in.
"""

from __future__ import annotations

import re
import subprocess
from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

PathLike = str | Path

#: Seconds before a single git command is treated as hung.
DEFAULT_TIMEOUT = 120.0

FIELD = "\x1f"
RECORD = "\x1e"
REF_FIELD = "\t"

_LOG_FORMAT = "%H" + FIELD + "%an" + FIELD + "%ae" + FIELD + "%aI" + FIELD + "%s" + RECORD
_REF_FORMAT = "%(refname)" + REF_FIELD + "%(committerdate:iso-strict)"

_ORIGIN_RE = re.compile(r"github\.com[:/]+([^/\s]+)/", re.IGNORECASE)


class GitError(RuntimeError):
    """Raised when a git command fails."""


@dataclass(frozen=True)
class Commit:
    sha: str
    author_name: str
    author_email: str
    authored_at: datetime
    subject: str


@dataclass(frozen=True)
class BranchState:
    name: str
    ahead: int
    last_committed_at: datetime


def run_git(repo: PathLike, *args: str, timeout: float = DEFAULT_TIMEOUT) -> str:
    """Run a git command inside *repo* and return its stdout.

    A hung command raises :class:`GitError` instead of blocking the caller for
    ever, which matters for the dashboard: one wedged git process should not take
    the server down with it.
    """
    try:
        proc = subprocess.run(
            ["git", "-C", str(repo), *args],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            check=False,
        )
    except FileNotFoundError as exc:
        raise GitError("the git binary is not installed or not on PATH") from exc
    except subprocess.TimeoutExpired as exc:
        raise GitError("git %s did not finish in %.0fs" % (" ".join(args), timeout)) from exc
    if proc.returncode != 0:
        message = (proc.stderr or proc.stdout).strip() or "git %s failed" % " ".join(args)
        raise GitError(message)
    return proc.stdout


def is_repository(repo: PathLike) -> bool:
    """True when *repo* is a git repository, bare or with a working tree."""
    try:
        out = run_git(repo, "rev-parse", "--git-dir")
    except GitError:
        return False
    return bool(out.strip())


def default_branch(repo: PathLike) -> str:
    """The branch a checkout resolves to, preferring origin's default.

    ``symbolic-ref`` rather than ``rev-parse --abbrev-ref`` on purpose: a branch
    that has no commits yet is still a branch, and only ``symbolic-ref`` names it.
    """
    try:
        ref = run_git(repo, "symbolic-ref", "--short", "refs/remotes/origin/HEAD").strip()
        if ref:
            return ref.split("/", 1)[-1]
    except GitError:
        pass
    try:
        ref = run_git(repo, "symbolic-ref", "--short", "HEAD").strip()
        if ref:
            return ref
    except GitError:
        pass
    return "main"


def resolve_ref(repo: PathLike, *candidates: str) -> str | None:
    """The first of *candidates* that names a commit, or ``None``.

    A repository with no commits has a branch name but nothing behind it, so
    every candidate fails and the caller has an empty history to report rather
    than a git error to show.
    """
    for ref in candidates:
        if not ref:
            continue
        try:
            run_git(repo, "rev-parse", "--verify", "--quiet", ref + "^{commit}")
        except GitError:
            continue
        return ref
    return None


def checked_out_branch(repo: PathLike) -> str:
    """The checked-out branch name, or ``HEAD`` when the checkout is detached."""
    try:
        return run_git(repo, "symbolic-ref", "--short", "HEAD").strip() or "HEAD"
    except GitError:
        return "HEAD"


def _origin_url(repo: PathLike) -> str:
    try:
        return run_git(repo, "remote", "get-url", "origin").strip()
    except GitError:
        return ""


def repo_name(repo: PathLike) -> str:
    """owner/name when the origin remote points at GitHub, else the folder name."""
    url = _origin_url(repo).rstrip("/")
    match = _ORIGIN_RE.search(url)
    if match:
        owner = match.group(1)
        name = re.sub(r"\.git$", "", url.rsplit("/", 1)[-1].rsplit(":", 1)[-1])
        if name:
            return "%s/%s" % (owner, name)
    return Path(str(repo)).resolve().name


def owner_login(repo: PathLike) -> str | None:
    """The GitHub login in the origin remote, when there is one."""
    match = _ORIGIN_RE.search(_origin_url(repo))
    return match.group(1) if match else None


def read_commits(repo: PathLike, ref: str = "HEAD", limit: int | None = None) -> list[Commit]:
    """Every commit reachable from *ref*, newest first."""
    args = ["log", "--no-color", "--format=" + _LOG_FORMAT]
    if limit is not None:
        args.append("-n%d" % limit)
    args.append(ref)
    commits: list[Commit] = []
    for record in run_git(repo, *args).split(RECORD):
        record = record.strip("\n")
        if not record:
            continue
        parts = record.split(FIELD)
        if len(parts) < 5:
            continue
        sha, name, email, iso, subject = parts[0], parts[1], parts[2], parts[3], FIELD.join(parts[4:])
        commits.append(
            Commit(
                sha=sha,
                author_name=name.strip(),
                author_email=email.strip().lower(),
                authored_at=datetime.fromisoformat(iso.strip()),
                subject=subject.strip(),
            )
        )
    return commits


def _candidate_branches(repo: PathLike, base: str) -> list[tuple[str, str, datetime]]:
    """(display name, ref, tip date) for every branch except the base.

    The tip date comes from the same ``for-each-ref`` call that lists the refs, so
    auditing a repository with hundreds of branches no longer starts one ``git
    log`` per branch.
    """
    out = run_git(repo, "for-each-ref", "--format=" + _REF_FORMAT, "refs/heads", "refs/remotes")
    candidates: dict[str, tuple[str, datetime]] = {}
    for line in out.splitlines():
        if not line.strip():
            continue
        ref, _, stamp = line.partition(REF_FIELD)
        ref = ref.strip()
        if not ref:
            continue
        if ref.startswith("refs/heads/"):
            name = ref[len("refs/heads/") :]
        elif ref.startswith("refs/remotes/"):
            remote_path = ref[len("refs/remotes/") :]
            if "/" not in remote_path:
                continue
            remote, name = remote_path.split("/", 1)
            if remote != "origin" or name == "HEAD":
                continue
        else:
            continue
        if name == base:
            continue
        try:
            tip = datetime.fromisoformat(stamp.strip())
        except ValueError:
            continue
        candidates.setdefault(name, (ref, tip))
    return sorted((name, ref, tip) for name, (ref, tip) in candidates.items())


def _branch_state(repo: PathLike, base: str, name: str, ref: str, tip: datetime) -> BranchState | None:
    ahead_text = run_git(repo, "rev-list", "--count", "%s..%s" % (base, ref)).strip()
    ahead = int(ahead_text or 0)
    if ahead == 0:
        return None
    return BranchState(name=name, ahead=ahead, last_committed_at=tip)


def branches_not_merged(repo: PathLike, base: str, workers: int = 8) -> list[BranchState]:
    """Branches, local or on origin, that carry commits the base branch does not have."""
    candidates = _candidate_branches(repo, base)
    if not candidates:
        return []
    with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        states = list(pool.map(lambda item: _branch_state(repo, base, *item), candidates))
    kept = [state for state in states if state is not None]
    kept.sort(key=lambda state: (-state.ahead, state.name))
    return kept


def first_commit_at(commits: Sequence[Commit]) -> datetime | None:
    return min((commit.authored_at for commit in commits), default=None)
