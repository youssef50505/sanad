"""Tests that read a real, temporary git repository."""

from __future__ import annotations

import os
import subprocess
import tempfile
import unittest
from pathlib import Path

from sanad.gitio import (
    branches_not_merged,
    default_branch,
    is_repository,
    owner_login,
    read_commits,
    repo_name,
    resolve_ref,
)

TEST_NAME = "Test Author"
TEST_EMAIL = "test@example.com"


def git_env(**overrides: str) -> dict:
    """Isolate git from this machine's config and give it a fixed identity."""
    env = os.environ.copy()
    env.update(
        {
            "GIT_AUTHOR_NAME": TEST_NAME,
            "GIT_AUTHOR_EMAIL": TEST_EMAIL,
            "GIT_COMMITTER_NAME": TEST_NAME,
            "GIT_COMMITTER_EMAIL": TEST_EMAIL,
            "GIT_CONFIG_GLOBAL": os.devnull,
            "GIT_CONFIG_SYSTEM": os.devnull,
        }
    )
    env.update(overrides)
    return env


def git(repo: Path, *args: str) -> str:
    proc = subprocess.run(
        ["git", "-C", str(repo), *args], capture_output=True, text=True, check=True, env=git_env()
    )
    return proc.stdout


def commit(repo: Path, name: str, email: str, message: str, when: str) -> None:
    env = git_env(
        GIT_AUTHOR_NAME=name,
        GIT_AUTHOR_EMAIL=email,
        GIT_AUTHOR_DATE=when,
        GIT_COMMITTER_NAME=name,
        GIT_COMMITTER_EMAIL=email,
        GIT_COMMITTER_DATE=when,
    )
    subprocess.run(
        ["git", "-C", str(repo), "commit", "--allow-empty", "-m", message],
        env=env,
        check=True,
        capture_output=True,
    )


class RepositoryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.repo = Path(self.tmp.name)
        git(self.repo, "init", "-q", "-b", "main")
        git(self.repo, "remote", "add", "origin", "https://github.com/youssef50505/sanad.git")
        commit(self.repo, "Youssef Hassan", "yhsn50505@gmail.com", "first", "2026-12-01T10:00:00+02:00")
        commit(self.repo, "Youssef Hassan", "yhsn50505@gmail.com", "second", "2026-12-02T10:00:00+02:00")
        commit(self.repo, "Instinct Agent", "agent@instinct.com", "third", "2026-12-03T10:00:00+02:00")

    def tearDown(self):
        self.tmp.cleanup()

    def test_detects_a_repository(self):
        self.assertTrue(is_repository(self.repo))
        with tempfile.TemporaryDirectory() as empty:
            self.assertFalse(is_repository(Path(empty)))

    def test_reads_commits_newest_first(self):
        commits = read_commits(self.repo)
        self.assertEqual(len(commits), 3)
        self.assertEqual(commits[0].subject, "third")
        self.assertEqual(commits[0].author_email, "agent@instinct.com")
        self.assertEqual(commits[-1].authored_at.date().isoformat(), "2026-12-01")

    def test_limit(self):
        self.assertEqual(len(read_commits(self.repo, limit=2)), 2)

    def test_repo_name_and_owner_come_from_origin(self):
        self.assertEqual(repo_name(self.repo), "youssef50505/sanad")
        self.assertEqual(owner_login(self.repo), "youssef50505")

    def test_default_branch(self):
        self.assertEqual(default_branch(self.repo), "main")

    def test_unmerged_branch_backlog(self):
        git(self.repo, "checkout", "-q", "-b", "feature/work")
        commit(self.repo, "Youssef Hassan", "yhsn50505@gmail.com", "branch work", "2026-12-04T10:00:00+02:00")
        git(self.repo, "checkout", "-q", "main")
        git(self.repo, "checkout", "-q", "-b", "feature/merged")
        commit(self.repo, "Youssef Hassan", "yhsn50505@gmail.com", "merged work", "2026-12-04T11:00:00+02:00")
        git(self.repo, "checkout", "-q", "main")
        git(self.repo, "merge", "-q", "--no-ff", "-m", "merge", "feature/merged")

        backlog = branches_not_merged(self.repo, "main")
        self.assertEqual([branch.name for branch in backlog], ["feature/work"])
        self.assertEqual(backlog[0].ahead, 1)

    def test_remote_branches_are_part_of_the_backlog(self):
        git(self.repo, "checkout", "-q", "-b", "feature/remote-work")
        commit(self.repo, "Youssef Hassan", "yhsn50505@gmail.com", "remote work", "2026-12-05T10:00:00+02:00")
        sha = git(self.repo, "rev-parse", "HEAD").strip()
        git(self.repo, "checkout", "-q", "main")
        git(self.repo, "update-ref", "refs/remotes/origin/feature/remote-work", sha)
        git(self.repo, "branch", "-D", "feature/remote-work")

        backlog = branches_not_merged(self.repo, "main")
        self.assertIn("feature/remote-work", [branch.name for branch in backlog])


class RepositoryWithoutCommitsTests(unittest.TestCase):
    """A repository git has just created has a branch name but no commit to name."""

    def test_the_branch_name_survives_an_unborn_head(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            git(repo, "init", "-q", "-b", "trunk")
            self.assertTrue(is_repository(repo))
            self.assertEqual(default_branch(repo), "trunk")

    def test_no_candidate_names_a_commit(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            git(repo, "init", "-q", "-b", "trunk")
            self.assertIsNone(resolve_ref(repo, "trunk", "origin/trunk", "HEAD"))

    def test_a_commit_makes_the_branch_resolvable(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            git(repo, "init", "-q", "-b", "main")
            commit(repo, "Youssef Hassan", "yhsn50505@gmail.com", "first", "2026-12-01T10:00:00+02:00")
            self.assertEqual(resolve_ref(repo, "main", "HEAD"), "main")


if __name__ == "__main__":
    unittest.main()
