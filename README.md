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
python -m pip install -e .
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
        96     2.4%  will not count   127223595+kerolosmichelle@users.noreply.github.com  (kerolosmichelle, Kerolos Michelle Hemayallah Gabra Gowed)
        66     1.7%  will not count   worker@marssentinel.local  (Teamwork Worker)
                                      24 more identities, use --top

Add the addresses GitHub attributes to you, so their commits count:
  sanad check --allowed-email agent@instinct.com
  sanad check --allowed-email worker@marssentinel.local
  sanad check --allowed-email agent@pharmacore.local
  sanad check --allowed-email agent@instinct.local
  sanad check --allowed-email agent-g@pharmacore.local

16 identities belong to other GitHub accounts; their commits stay theirs.
```

`--json` prints the same report as JSON. `--top 40` widens the identity table.

### serve

```
sanad serve --allowed-email you@example.com --port 8765
```

Serves the dashboard at `http://127.0.0.1:8765/`, with `/identities`, `/branches` and `/api/report.json` beside it. The server recomputes the report at most every 30 seconds (`--refresh`), listens on localhost only unless you pass `--host`, and never writes to the repository.

### check

```
sanad check --allowed-email you@example.com --max-uncounted 0 --max-stranded 20
```

Exit codes: `0` inside the limits, `1` over them, `2` for a usage or git error. The failing identities are printed to stderr, so the log says which address to fix.

A pre-push hook that refuses to push commits that will not count:

```sh
# .git/hooks/pre-push
sanad check --allowed-email you@example.com || exit 1
```

## How the verdict is decided

An address counts when either rule holds:

1. It is listed in the configuration, through `--allowed-email` or `.sanad.json`.
2. It is the repository owner's own GitHub noreply address, `login@users.noreply.github.com` or `id+login@users.noreply.github.com`, which GitHub always attributes to the account it names.

Everything else is reported as `will not count`. A noreply address that carries somebody else's login is listed separately as another account, because those commits belong to their graph and there is nothing for you to configure.

Configuration file at the repository root, merged with the flags:

```json
{
  "allowed_emails": ["you@example.com", "you@users.noreply.github.com"]
}
```

## What sanad does not do

- It never calls the GitHub API, so it cannot prove that an address is verified. It applies the two rules above, which is how GitHub attributes a commit.
- It counts commits only. Issues, pull requests and reviews also reach a contribution graph, so GitHub's own numbers are higher on a day with a lot of issue traffic.
- It never writes: no history rewrite, no branch deletion, no configuration change.

## Development

```
python -m unittest discover -v
```

The suite builds temporary repositories and needs no network.

```
sanad/
  gitio.py     reads commits, branches and the origin remote
  analyze.py   the verdict rules, streaks and the report
  render.py    terminal, JSON and the dashboard pages
  server.py    the local HTTP server
  cli.py       audit, check, serve
tests/
```

## License

MIT, see [LICENSE](LICENSE).
