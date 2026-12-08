"""Command line entry point: audit, check, serve."""

from __future__ import annotations

import argparse
import json
import sys
import webbrowser
from collections.abc import Mapping, Sequence
from pathlib import Path

from . import __version__
from .analyze import Report, build_report
from .config import (
    ConfigError,
    Settings,
    load_allowed_emails,
)
from .gitio import (
    BranchState,
    Commit,
    GitError,
    branches_not_merged,
    checked_out_branch,
    default_branch,
    is_repository,
    owner_login,
    read_commits,
    repo_name,
    resolve_ref,
)
from .render import json_report, terminal_report
from .server import make_server

__all__ = ["CONFIG_NAME", "build_parser", "collect", "load_allowed_emails", "main"]

CONFIG_NAME = ".sanad.json"

LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})


def collect(repo: Path, allowed_emails: Sequence[str]) -> Report:
    """Read the repository and build its report."""
    if not is_repository(repo):
        raise GitError("%s is not a git repository" % repo)
    base = default_branch(repo)
    # A branch that exists on origin but not in this checkout, or a detached
    # HEAD, still has a history to read; a repository with no commits has none.
    ref = resolve_ref(repo, base, "origin/" + base, "HEAD")
    commits: list[Commit] = []
    branches: list[BranchState] = []
    if ref is not None:
        commits = read_commits(repo, ref)
        branches = branches_not_merged(repo, ref)
        if ref == "HEAD":
            base = checked_out_branch(repo)
    return build_report(
        commits=commits,
        branches=branches,
        repo=repo_name(repo),
        default_branch=base,
        owner_login=owner_login(repo),
        allowed_emails=load_allowed_emails(repo, allowed_emails),
    )


def _positive_int(text: str) -> int:
    try:
        value = int(text)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("expected a whole number, got %r" % text) from exc
    if value < 1:
        raise argparse.ArgumentTypeError("expected a number of 1 or more, got %d" % value)
    return value


def _non_negative_int(text: str) -> int:
    try:
        value = int(text)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("expected a whole number, got %r" % text) from exc
    if value < 0:
        raise argparse.ArgumentTypeError("expected 0 or more, got %d" % value)
    return value


def _port(text: str) -> int:
    value = _non_negative_int(text)
    if not 1 <= value <= 65_535:
        raise argparse.ArgumentTypeError("expected a port between 1 and 65535, got %d" % value)
    return value


def _add_common(parser: argparse.ArgumentParser, settings: Settings) -> None:
    parser.add_argument(
        "--repo",
        default=settings.repo,
        help="path to the git repository (default: $SANAD_REPO or the current directory)",
    )
    parser.add_argument(
        "--allowed-email",
        action="append",
        default=list(settings.allowed_emails),
        metavar="EMAIL",
        help="an address GitHub attributes to the account; repeat for each one "
        "(default: $SANAD_ALLOWED_EMAILS plus .sanad.json)",
    )


def build_parser(settings: Settings | None = None) -> argparse.ArgumentParser:
    settings = settings or Settings()
    parser = argparse.ArgumentParser(
        prog="sanad",
        description="Audit a git repository against a GitHub contribution graph.",
    )
    parser.add_argument("--version", action="version", version="sanad %s" % __version__)
    subparsers = parser.add_subparsers(dest="command")

    audit = subparsers.add_parser("audit", help="print the audit report")
    _add_common(audit, settings)
    audit.add_argument("--json", action="store_true", help="machine readable output")
    audit.add_argument("--top", type=_positive_int, default=10, help="identities to list (default: 10)")

    check = subparsers.add_parser("check", help="exit non-zero when commits will not count")
    _add_common(check, settings)
    check.add_argument(
        "--max-uncounted",
        type=_non_negative_int,
        default=0,
        help="allowed uncounted commits (default: 0)",
    )
    check.add_argument(
        "--max-stranded",
        type=_non_negative_int,
        default=None,
        help="allowed commits on unmerged branches (default: no limit)",
    )

    serve = subparsers.add_parser("serve", help="serve the dashboard on localhost")
    _add_common(serve, settings)
    serve.add_argument("--host", default=settings.host, help="address to listen on (default: $SANAD_HOST)")
    serve.add_argument(
        "--port", type=_port, default=settings.port, help="port to listen on (default: $SANAD_PORT)"
    )
    serve.add_argument(
        "--refresh",
        type=_non_negative_int,
        default=settings.refresh,
        help="seconds before the report is recomputed (default: $SANAD_REFRESH)",
    )
    serve.add_argument("--open", action="store_true", help="open the dashboard in a browser")
    return parser


def _fail(message: str) -> int:
    print("sanad: %s" % message, file=sys.stderr)
    return 2


def _run_check(report: Report, args: argparse.Namespace) -> int:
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
        print("uncounted identity: %s (%d commits)" % (identity.email, identity.commits), file=sys.stderr)
    if failures:
        for failure in failures:
            print("sanad check: %s" % failure, file=sys.stderr)
        return 1
    print(
        "sanad check: ok, %d of %d commits count, %d stranded"
        % (report.counted_commits, report.total_commits, report.stranded_commits)
    )
    return 0


def _run_serve(repo: Path, args: argparse.Namespace) -> int:
    if args.host not in LOOPBACK_HOSTS:
        print(
            "sanad: warning: %s is not a loopback address, so anyone who can reach this port "
            "can read the repository path and every author address in it" % args.host,
            file=sys.stderr,
        )
    try:
        server = make_server(
            lambda: collect(repo, args.allowed_email),
            host=args.host,
            port=args.port,
            refresh_seconds=args.refresh,
        )
    except OSError as exc:
        return _fail("cannot listen on %s:%d: %s" % (args.host, args.port, exc.strerror or exc))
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


def main(argv: Sequence[str] | None = None, env: Mapping[str, str] | None = None) -> int:
    try:
        settings = Settings.from_env(env)
    except ConfigError as exc:
        return _fail(str(exc))
    parser = build_parser(settings)
    args = parser.parse_args(argv)
    if not getattr(args, "command", None):
        parser.print_help()
        return 2

    repo = Path(args.repo).expanduser()
    try:
        report = collect(repo, args.allowed_email)
    except (GitError, ConfigError) as exc:
        return _fail(str(exc))

    if args.command == "audit":
        if args.json:
            print(json.dumps(json_report(report), indent=2))
        else:
            print(terminal_report(report, top=args.top))
        return 0

    if args.command == "check":
        return _run_check(report, args)

    return _run_serve(repo, args)


if __name__ == "__main__":
    raise SystemExit(main())
