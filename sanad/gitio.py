"""Read-only access to a git repository.

Every function here shells out to the git binary. Nothing in this module writes
to the repository, so it is safe to point at a checkout you are working in.
"""

from __future__ import annotations

import re
import subprocess
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import List, Optional, Sequence, Tuple, Union

PathLike = Union[str, Path]

FIELD = "\x1f"
RECORD = "\x1e"

_LOG_FORMAT = (
    "%H" + FIELD + "%an" + FIELD + "%ae" + FIELD + "%aI" + FIELD + "%s" + RECORD
)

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


def run_git(repo: PathLike, *args: str) -> str:
    """Run a git command inside *repo* and return its stdout."""
    proc = subprocess.run(
        ["git", "-C", str(repo), *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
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
    """The branch a checkout resolves to, preferring origin's default."""
    try:
        ref = run_git(repo, "symbolic-ref", "--short", "refs/remotes/origin/HEAD").strip()
        if ref:
            return ref.split("/", 1)[-1]
    except GitError:
        pass
    try:
        ref = run_git(repo, "rev-parse", "--abbrev-ref", "HEAD").strip()
        if ref and ref != "HEAD":
            return ref
    except GitError:
        pass
    return "main"


def repo_name(repo: PathLike) -> str:
    """owner/name when the origin remote points at GitHub, else the folder name."""
    try:
        url = run_git(repo, "remote", "get-url", "origin").strip()
    except GitError:
        url = ""
    match = _ORIGIN_RE.search(url)
    if match:
        owner = match.group(1)
        name = re.sub(r"\.git$", "", url.rsplit("/", 1)[-1].rsplit(":", 1)[-1])
        return "%s/%s" % (owner, name)
    return Path(str(repo)).resolve().name


def owner_login(repo: PathLike) -> Optional[str]:
    """The GitHub login in the origin remote, when there is one."""
    try:
        url = run_git(repo, "remote", "get-url", "origin").strip()
    except GitError:
        return None
    match = _ORIGIN_RE.search(url)
    return match.group(1) if match else None


def read_commits(repo: PathLike, ref: str = "HEAD", limit: Optional[int] = None) -> List[Commit]:
    """Every commit reachable from *ref*, newest first."""
    args = ["log", "--no-color", "--format=" + _LOG_FORMAT]
    if limit is not None:
        args.append("-n%d" % limit)
    args.append(ref)
    commits: List[Commit] = []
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


def _branch_state(repo: PathLike, base: str, name: str, ref: str) -> Optional[BranchState]:
    ahead_text = run_git(repo, "rev-list", "--count", "%s..%s" % (base, ref)).strip()
    ahead = int(ahead_text or 0)
    if ahead == 0:
        return None
    iso = run_git(repo, "log", "-1", "--format=%aI", ref).strip()
    return BranchState(name=name, ahead=ahead, last_committed_at=datetime.fromisoformat(iso))


def _candidate_branches(repo: PathLike, base: str) -> List[Tuple[str, str]]:
    """(display name, ref) for every branch except the base, local and origin's."""
    out = run_git(repo, "for-each-ref", "--format=%(refname)", "refs/heads", "refs/remotes")
    candidates = {}
    for line in out.splitlines():
        ref = line.strip()
        if not ref:
            continue
        if ref.startswith("refs/heads/"):
            name = ref[len("refs/heads/"):]
        elif ref.startswith("refs/remotes/"):
            remote_path = ref[len("refs/remotes/"):]
            if "/" not in remote_path:
                continue
            remote, name = remote_path.split("/", 1)
            if remote != "origin" or name == "HEAD":
                continue
        else:
            continue
        if name == base:
            continue
        candidates.setdefault(name, ref)
    return sorted(candidates.items())


def branches_not_merged(
    repo: PathLike, base: str, workers: int = 8
) -> List[BranchState]:
    """Branches, local or on origin, that carry commits the base branch does not have."""
    candidates = _candidate_branches(repo, base)
    if not candidates:
        return []
    with ThreadPoolExecutor(max_workers=workers) as pool:
        states = list(pool.map(lambda pair: _branch_state(repo, base, pair[0], pair[1]), candidates))
    kept = [state for state in states if state is not None]
    kept.sort(key=lambda state: (-state.ahead, state.name))
    return kept


def first_commit_at(commits: Sequence[Commit]) -> Optional[datetime]:
    return min((commit.authored_at for commit in commits), default=None)
