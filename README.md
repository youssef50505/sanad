# sanad

Audit a git repository against a GitHub contribution graph: which commits count, who authored the rest, and what is stranded on unmerged branches.

[![ci](https://github.com/youssef50505/sanad/actions/workflows/ci.yml/badge.svg)](https://github.com/youssef50505/sanad/actions/workflows/ci.yml)
[![license](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
[![python](https://img.shields.io/badge/python-3.10%20to%203.13-3776ab)](pyproject.toml)

A commit reaches a contribution graph only when GitHub can tie its author email to the account and the commit sits on the default branch of a repository that counts. Everything else still shows in `git log`, so a repository can carry thousands of commits while the graph stays quiet. sanad reads the history locally and shows the difference in one screen.

No dependencies. Python 3.10 or newer and the `git` binary.

## What it reports

- Every author identity with its commit count, share, first and last commit, and a verdict: `counts` or `will not count`.
- A 53 week calendar of the commits that count, plus the current streak, longest streak and busiest day.
- The branches that are ahead of the default branch, with the number of commits that have not landed yet.
- JSON output and a `check` command that fails CI when an identity would silently drop commits.

## Screenshots

Overview: the headline numbers, the calendar and the branch backlog.

![Overview of the sanad dashboard](docs/screenshots/overview.png)

Identities: every address in the history and whether its commits reach the graph.

![Identity table](docs/screenshots/identities.png)

Branches: work that is not on the default branch, so it does not count yet.

![Branch backlog](docs/screenshots/branches.png)

## Install

```
pipx install git+https://github.com/youssef50505/sanad.git
```

Or from a clone:

```
git clone https://github.com/youssef50505/sanad.git
cd sanad
python -m pip install .
```

`python -m sanad` works without installing anything.

## Usage

### audit

```
sanad audit --repo ../PharmaCore --allowed-email yhsn50505@gmail.com
```

```
youssef50505/PharmaCore  ·  2026-12-08 06:57 EET  ·  branch main

Commits               3,940
  counted             3,273  (83.1%)
  will not count        667  (16.9%)

Current streak            9 days
Longest streak            9 days
Busiest day        2026-11-27 (834)
Last 30 days                        ▁█▂ ▆▇▃▂▂▄▂▃▁

Branches                320 not merged  ·  821 stranded commits

Identities
   COMMITS    SHARE  VERDICT          EMAIL
     2,212    56.1%  counts           yhsn50505@gmail.com  (Youssef Hassan, youssef50505)
     1,061    26.9%  counts           youssef50505@users.noreply.github.com  (youssef50505, Youssef Hassan)
       269     6.8%  will not count   agent@instinct.com  (Instinct Agent, youssef50505)

Add the addresses GitHub attributes to you, so their commits count:
  sanad check --allowed-email agent@instinct.com

16 identities belong to other GitHub accounts; their commits stay theirs.
```

`--json` prints the same report as JSON, with a `schema_version` so a script can
tell the shapes apart. `--top 40` widens the identity table.

### serve

```
sanad serve --allowed-email you@example.com --port 8765
```

Serves the dashboard at `http://127.0.0.1:8765/`, with `/identities`, `/branches`,
`/api/report.json` and `/healthz` beside it. The server recomputes the report at
most every 30 seconds (`--refresh`), listens on localhost only unless you pass
`--host`, and never writes to the repository.

It warns on stderr when you bind a non-loopback address, because the dashboard
shows the repository path and every author address in it.

### check

```
sanad check --allowed-email you@example.com --max-uncounted 0 --max-stranded 20
```

Exit codes: `0` inside the limits, `1` over them, `2` for a usage, git or
configuration error. The failing identities are printed to stderr, so the log
says which address to fix.

A pre-push hook that refuses to push commits that will not count:

```sh
# .git/hooks/pre-push
sanad check --allowed-email you@example.com || exit 1
```

## Configuration

Three sources, merged in this order. A flag always wins over the environment,
and both are merged with the repository's `.sanad.json` rather than replacing it.

| Source | Keys |
| --- | --- |
| Flags | `--repo`, `--allowed-email` (repeatable), `--host`, `--port`, `--refresh` |
| Environment | `SANAD_REPO`, `SANAD_ALLOWED_EMAILS` (comma separated), `SANAD_HOST`, `SANAD_PORT`, `SANAD_REFRESH` |
| Repository file | `.sanad.json` at the root of the audited repository |

`.env.example` lists every variable with its default.

```json
{
  "allowed_emails": ["you@example.com", "you@users.noreply.github.com"]
}
```

A configuration file that cannot be read stops the run with exit code `2` and
the reason, instead of being skipped: silently ignoring it would leave every
commit uncounted with nothing in the output to explain why.

## Deployment

The dashboard is the only part that listens on a socket, so it is the only part
that needs a deployment. Two supported paths, both with the exact commands.

### Container

```sh
docker build -t sanad:1.1.1 .
docker run --rm -p 8765:8765 -v /path/to/repo:/repo:ro sanad:1.1.1
```

The image installs the package with `pip install .`, runs as uid 10001, reads
the repository read-only from `/repo`, and declares a health check against
`/healthz`. `SANAD_REPO`, `SANAD_ALLOWED_EMAILS`, `SANAD_HOST`, `SANAD_PORT` and
`SANAD_REFRESH` come from the environment, so nothing in the image is
hard-coded.

### Plain host

```sh
python3 -m venv /opt/sanad
/opt/sanad/bin/pip install .
SANAD_REPO=/srv/repo SANAD_PORT=8765 /opt/sanad/bin/sanad serve
```

Verified on this host with Python 3.10.12 and git 2.34.1:

```
$ SANAD_REPO=/srv/repo SANAD_PORT=8791 sanad serve
sanad dashboard: http://127.0.0.1:8791/
$ curl -s -i http://127.0.0.1:8791/healthz | head -1
HTTP/1.1 200 OK
$ curl -s http://127.0.0.1:8791/api/report.json | head -3
{
  "schema_version": 2,
  "tool": "sanad",
```

Every response carries `X-Content-Type-Options: nosniff`, `Referrer-Policy:
no-referrer`, `X-Frame-Options: DENY` and `Cache-Control: no-store`; the pages
also carry a `Content-Security-Policy` that allows no scripts at all.

## How the verdict is decided

An address counts when either rule holds:

1. It is listed in the configuration, through `--allowed-email`, `SANAD_ALLOWED_EMAILS` or `.sanad.json`.
2. It is the repository owner's own GitHub noreply address, `login@users.noreply.github.com` or `id+login@users.noreply.github.com`, which GitHub always attributes to the account it names.

Everything else is reported as `will not count`. A noreply address that carries somebody else's login is listed separately as another account, because those commits belong to their graph and there is nothing for you to configure.

## What sanad does not do

- It never calls the GitHub API, so it cannot prove that an address is verified. It applies the two rules above, which is how GitHub attributes a commit.
- It counts commits only. Issues, pull requests and reviews also reach a contribution graph, so GitHub's own numbers are higher on a day with a lot of issue traffic.
- It never writes: no history rewrite, no branch deletion, no configuration change.

## Development

```
make test       # the suite: 96 tests, no network, temporary repositories
make lint       # ruff over the package and the tests
make coverage   # the suite under coverage, failing under 90%
make verify     # lint, format check and coverage
```

The suite builds temporary repositories, so it needs nothing but git and Python.

```
sanad/
  gitio.py          reads commits, branches and the origin remote
  analyze.py        the verdict rules, streaks and the report
  config.py         flags, environment and .sanad.json
  server.py         the local HTTP server
  cli.py            audit, check, serve
  render/
    terminal.py     the text report
    jsonreport.py   the JSON report
    html.py         the dashboard pages
    format.py       numbers, dates, the calendar grid
tests/
  test_analyze.py   the verdict and streak rules
  test_config.py    every configuration source and its errors
  test_gitio.py     real temporary git repositories
  test_cli.py       the commands, the exit codes and the environment
  test_render.py    escaping, empty repositories, the JSON shape
  test_server.py    routes, headers, the report cache
```

## Changes in 1.1.1

- A repository with no commits yet is now an empty report with exit code `0`, instead of `fatal: ambiguous argument 'main'`. The default branch name comes from `symbolic-ref`, which names a branch that has nothing behind it yet, and the report shows zero commits, zero identities and an empty calendar.
- When the default branch is not in the checkout, the history is read from `origin/<branch>` or from `HEAD`, so a renamed branch or a detached HEAD is audited instead of refused, and the header names the branch that was actually read.

## Changes in 1.1.0

- The dashboard splits into one module per surface, so a stylesheet change cannot break the terminal table.
- Auditing a repository with many branches is about 40% faster: the branch tip dates come from the same `for-each-ref` call that lists the branches, instead of one `git log` per branch.
- An empty repository no longer reports every commit as uncounted, and the JSON report carries `schema_version`, `version`, `allowed_emails`, `suggested_emails` and `other_account_emails`.
- Configuration comes from the environment as well as the flags, and a broken `.sanad.json` is now an error with the reason rather than a silent skip.
- `--top`, `--port`, `--refresh` and the limits reject impossible values, a port already in use is reported instead of raised, and a non-loopback `--host` warns.
- Every page escapes the repository, author and branch names it prints; responses carry security headers and support `HEAD`; a hung git command times out instead of hanging the server.
- Ruff clean under a pinned ruleset, coverage 84% to 93%, `Dockerfile`, `Makefile`, `.env.example` and this deployment section added.
- CI now runs the suite on Python 3.10 to 3.13, lints with the pinned ruff, and audits its own history with `sanad check`. The repository is public, so the minutes are free.

## License

MIT, see [LICENSE](LICENSE).
