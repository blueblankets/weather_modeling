"""Integration checks for concurrent agents using the SQLite coordination board."""

from __future__ import annotations

import concurrent.futures
from contextlib import closing
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


BOARD = Path(__file__).resolve().parents[1] / "scripts" / "coordination" / "board.py"


def invoke(*args: str, cwd: Path | None = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(BOARD), *map(str, args)],
        cwd=cwd,
        text=True,
        capture_output=True,
        timeout=45,
    )


def git(cwd: Path, *args: str) -> str:
    result = subprocess.run(
        ["git", *args],
        cwd=cwd,
        capture_output=True,
        text=True,
        check=True,
    )
    return result.stdout.strip()


class CoordinationBoardTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.db = Path(self.temp.name) / "board.sqlite3"
        result = self.run_board("init")
        self.assertEqual(result.returncode, 0, result.stderr)

    def run_board(self, *args: str) -> subprocess.CompletedProcess[str]:
        return invoke("--db", str(self.db), *args)

    def test_two_agent_claim_race_and_release(self) -> None:
        created = self.run_board(
            "create",
            "evaluate causal candidate",
            "--branch",
            "codex/example",
            "--base-commit",
            "abc",
        )
        self.assertEqual(created.returncode, 0, created.stderr)
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            attempts = list(
                pool.map(
                    lambda owner: self.run_board("claim", "1", owner),
                    ["agent-alpha", "agent-beta"],
                )
            )
        self.assertEqual(sorted(x.returncode for x in attempts), [0, 2], attempts)

        with closing(sqlite3.connect(self.db)) as db:
            status, owner = db.execute("SELECT status, owner FROM tasks WHERE id=1").fetchone()
        self.assertEqual(status, "claimed")
        self.assertIn(owner, ("agent-alpha", "agent-beta"))
        self.assertNotEqual(self.run_board("release", "1", "other-agent").returncode, 0)
        released = self.run_board("release", "1", owner)
        self.assertEqual(released.returncode, 0, released.stderr)
        self.assertEqual(self.run_board("claim", "1", "new-agent").returncode, 0)

    def test_concurrent_messages_persist_and_metadata_roundtrip(self) -> None:
        result = self.run_board(
            "create",
            "test task",
            "--experiment-id",
            "exp-01",
            "--artifact",
            "reports/initial.md",
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        with concurrent.futures.ThreadPoolExecutor(max_workers=10) as pool:
            results = list(
                pool.map(
                    lambda i: self.run_board("message", "1", f"agent-{i}", f"concurrent-{i}"),
                    range(20),
                )
            )
        self.assertTrue(all(result.returncode == 0 for result in results), results)
        with closing(sqlite3.connect(self.db)) as db:
            messages = db.execute(
                "SELECT body FROM messages WHERE task_id=1 ORDER BY id"
            ).fetchall()
        self.assertEqual({row[0] for row in messages}, {f"concurrent-{i}" for i in range(20)})

        self.assertEqual(
            self.run_board("attach", "1", "reports/new.json", "reports/initial.md").returncode, 0
        )
        status = self.run_board(
            "status",
            "1",
            "development_scored",
            "--result-commit",
            "def456",
            "--branch",
            "codex/result",
        )
        self.assertEqual(status.returncode, 0, status.stderr)
        details = self.run_board("show", "1")
        self.assertIn("experiment_id: exp-01", details.stdout)
        self.assertIn("result_commit: def456", details.stdout)
        self.assertIn("metadata_branch: codex/result", details.stdout)
        self.assertEqual(details.stdout.count("artifact: reports/initial.md"), 1)

        exported = self.run_board("export")
        self.assertEqual(exported.returncode, 0, exported.stderr)
        self.assertIn("# Coordination board", exported.stdout)
        self.assertIn("concurrent-19", exported.stdout)
        self.assertIn("reports/new.json", exported.stdout)
        self.assertNotIn("CREATE TABLE", exported.stdout)

    def test_active_directive_ack_gates_claim_and_advance_even_via_sql(self) -> None:
        import hashlib

        self.assertEqual(self.run_board("create", "first task").returncode, 0)
        self.assertEqual(self.run_board("claim", "1", "owner-alpha").returncode, 0)
        directive = Path(self.temp.name) / "directive.md"
        directive.write_text("# Priorities\nRead this and coordinate.\n", encoding="utf-8")
        pub = self.run_board("publish-directive", "2026-test-r1", "--file", str(directive))
        self.assertEqual(pub.returncode, 0, pub.stderr)
        digest = hashlib.sha256(directive.read_bytes()).hexdigest()
        self.assertIn(digest, pub.stdout)
        self.assertIn("Read this", self.run_board("directive").stdout)
        self.assertIn("2026-test-r1", self.run_board("list").stdout)

        # Do not prevent safe communication, blocking, rejection or release.
        self.assertEqual(self.run_board("message", "1", "owner-alpha", "Blocked").returncode, 0)
        self.assertEqual(self.run_board("status", "1", "blocked").returncode, 0)
        self.assertNotEqual(self.run_board("status", "1", "implementing").returncode, 0)
        self.assertEqual(self.run_board("release", "1", "owner-alpha").returncode, 0)
        self.assertNotEqual(self.run_board("claim", "1", "owner-beta").returncode, 0)
        self.assertNotEqual(self.run_board("ack", "owner-beta", "--sha256", "wrong").returncode, 0)

        acknowledgment = self.run_board("ack", "owner-beta", "--sha256", digest)
        self.assertEqual(acknowledgment.returncode, 0, acknowledgment.stderr)
        self.assertIn("owner-beta", self.run_board("ack-list").stdout)
        self.assertEqual(self.run_board("claim", "1", "owner-beta").returncode, 0)
        self.assertEqual(self.run_board("status", "1", "implementing").returncode, 0)

        # Enforce in shared SQLite, even against direct writes by legacy clients.
        self.assertEqual(self.run_board("create", "second task").returncode, 0)
        with closing(sqlite3.connect(self.db)) as db:
            with self.assertRaises(sqlite3.IntegrityError):
                db.execute("UPDATE tasks SET owner='owner-gamma', status='claimed' WHERE id=2")
        self.assertEqual(self.run_board("ack", "owner-gamma", "--sha256", digest).returncode, 0)
        with closing(sqlite3.connect(self.db)) as db:
            db.execute("UPDATE tasks SET owner='owner-gamma', status='claimed' WHERE id=2")
            db.commit()

        # A future version invalidates previous acknowledgments for advancement.
        directive.write_text("# Priorities\nNew directive version.\n", encoding="utf-8")
        self.assertEqual(
            self.run_board("publish-directive", "2026-test-r2", "--file", str(directive)).returncode, 0
        )
        self.assertNotEqual(self.run_board("status", "1", "auditing").returncode, 0)
        self.assertEqual(self.run_board("status", "1", "rejected").returncode, 0)
        self.assertNotIn("owner-beta", self.run_board("ack-list").stdout)

    @unittest.skipUnless(shutil.which("git"), "Git executable required")
    def test_two_git_worktrees_use_same_untracked_common_database(self) -> None:
        root = Path(self.temp.name)
        repo = root / "repo"
        left = root / "left"
        right = root / "right"
        repo.mkdir()
        git(repo, "init")
        git(repo, "config", "user.email", "board@example.invalid")
        git(repo, "config", "user.name", "Board Test")
        (repo / "README.md").write_text("temporary git repository\n", encoding="utf-8")
        git(repo, "add", "README.md")
        git(repo, "commit", "-m", "initial")
        git(repo, "worktree", "add", "-b", "board-left", str(left))
        git(repo, "worktree", "add", "-b", "board-right", str(right))

        initialized = invoke("init", cwd=left)
        self.assertEqual(initialized.returncode, 0, initialized.stderr)
        self.assertEqual(invoke("create", "shared task", cwd=left).returncode, 0)
        self.assertIn("shared task", invoke("list", cwd=right).stdout)
        self.assertEqual(
            invoke("message", "1", "right-worker", "worktree message", cwd=right).returncode, 0
        )
        self.assertIn("worktree message", invoke("messages", "1", cwd=left).stdout)

        expected = repo / ".git" / "coordination" / "board.sqlite3"
        self.assertEqual(Path(initialized.stdout.strip()).resolve(), expected.resolve())
        self.assertTrue(expected.is_file())
        self.assertEqual(git(left, "status", "--porcelain"), "")
        self.assertEqual(git(right, "status", "--porcelain"), "")


if __name__ == "__main__":
    unittest.main()
