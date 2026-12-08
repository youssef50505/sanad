"""Command line entry point: audit, check, serve."""

from __future__ import annotations

import argparse
import json
import sys
import webbrowser
from pathlib import Path
from typing import List, Optional, Sequence

from . import __version__
from .analyze import Report, build_report
from .gitio import (
    GitError,
    branches_not_merged,
    default_branch,
    is_repository,
    owner_login,
    read_commits,
    repo_name,
)
from .render import json_report, terminal_report
from .server import make_server

CONFIG_NAME = ".sanad.json"


def load_allowed_emails(repo: Path, explicit: Sequence[str]) -> List[str]:
    """Addresses from --allowed-email plus an optional .sanad.json in the repo."""
    addresses = list(explicit)
    config_path = repo / CONFIG_NAME
    if config_path.is_file():
        try:
            data = json.loads(config_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            data = {}
        for address in data.get("allowed_emails", []) if isinstance(data, dict) else []:
            if isinstance(address, str):
                addresses.append(address)
    return addresses


def collect(repo: Path, allowed_emails: Sequence[str]) -> Report:
    """Read the repository and build its report."""
    if not is_repository(repo):
        raise GitError("%s is not a git repository" % repo)
    base = default_branch(repo)
    commits = read_commits(repo, base)
    branches = branches_not_merged(repo, base)
    return build_report(
        commits=commits,
        branches=branches,
        repo=repo_name(repo),
        default_branch=base,
        owner_login=owner_login(repo),
        allowed_emails=load_allowed_emails(repo, allowed_emails),
    )


def _add_common(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--repo", default=".", help="path to the git repository (default: current directory)")
    parser.add_argument(
        "--allowed-email",
        action="append",
        default=[],
        metavar="EMAIL",
        help="an address GitHub attributes to the account; repeat for each one",
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="sanad",
        description="Audit a git repository against a GitHub contribution graph.",
    )
    parser.add_argument("--version", action="version", version="sanad %s" % __version__)
    subparsers = parser.add_subparsers(dest="command")

    audit = subparsers.add_parser("audit", help="print the audit report")
    _add_common(audit)
    audit.add_argument("--json", action="store_true", help="machine readable output")
    audit.add_argument("--top", type=int, default=10, help="identities to list (default: 10)")

    check = subparsers.add_parser("check", help="exit non-zero when commits will not count")
    _add_common(check)
    check.add_argument("--max-uncounted", type=int, default=0, help="allowed uncounted commits (default: 0)")
    check.add_argument("--max-stranded", type=int, default=None, help="allowed commits on unmerged branches")

    serve = subparsers.add_parser("serve", help="serve the dashboard on localhost")
    _add_common(serve)
    serve.add_argument("--host", default="127.0.0.1")
    serve.add_argument("--port", type=int, default=8765)
    serve.add_argument("--refresh", type=int, default=30, help="seconds before the report is recomputed")
    serve.add_argument("--open", action="store_true", help="open the dashboard in a browser")
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if not getattr(args, "command", None):
        parser.print_help()
        return 2

    repo = Path(args.repo).expanduser()
    try:
        report = collect(repo, args.allowed_email)
    except GitError as exc:
        print("sanad: %s" % exc, file=sys.stderr)
        return 2

    if args.command == "audit":
        if args.json:
            print(json.dumps(json_report(report), indent=2))
        else:
            print(terminal_report(report, top=args.top))
        return 0

    if args.command == "check":
        failures = []
        if report.uncounted_commits > args.max_uncounted:
            failures.append(
                "%d commits will not count (limit %d)" % (report.uncounted_commits, args.max_uncounted)
            )
        if args.max_stranded is not None and report.stranded_commits > args.max_stranded:
            failures.append(
                "%d commits are stranded on unmerged branches (limit %d)"
                % (report.stranded_commits, args.max_stranded)
            )
        for identity in report.suggestions()[:5]:
            print(
                "uncounted identity: %s (%d commits)" % (identity.email, identity.commits),
                file=sys.stderr,
            )
        if failures:
            for failure in failures:
                print("sanad check: %s" % failure, file=sys.stderr)
            return 1
        print(
            "sanad check: ok, %d of %d commits count, %d stranded"
            % (report.counted_commits, report.total_commits, report.stranded_commits)
        )
        return 0

    server = make_server(lambda: collect(repo, args.allowed_email), host=args.host, port=args.port, refresh_seconds=args.refresh)
    url = "http://%s:%d/" % (args.host, server.server_address[1])
    print("sanad dashboard: %s" % url, flush=True)
    if args.open:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
