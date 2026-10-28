#!/usr/bin/env python3
"""Shared SQLite coordination board for agents working in Git worktrees.

Run ``python scripts/coordination/board.py --help`` for the command reference.
Every worktree of one repository resolves the same Git common directory.
The board only records task coordination; never enter secrets or sealed labels.
"""

from __future__ import annotations

import argparse
import json
import sqlite3
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

STATUSES = (
    "proposed",
    "claimed",
    "implementing",
    "development_scored",
    "promotion_candidate",
    "auditing",
    "rejected",
    "accepted",
    "blocked",
)


def timestamp() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def default_database() -> Path:
    """Store one board in the shared Git directory, outside the worktree."""
    result = subprocess.run(
        ["git", "rev-parse", "--git-common-dir"],
        check=True,
        capture_output=True,
        text=True,
    )
    common = Path(result.stdout.strip())
    return (
        (common if common.is_absolute() else Path.cwd() / common).resolve()
        / "coordination"
        / "board.sqlite3"
    )


def connect(path: Path) -> sqlite3.Connection:
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path, timeout=30)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA busy_timeout=30000")
    db.execute("PRAGMA journal_mode=WAL")
    db.execute("PRAGMA foreign_keys=ON")
    return db


def initialize(db: sqlite3.Connection) -> None:
    db.executescript("""
        CREATE TABLE IF NOT EXISTS tasks (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL CHECK(length(title) > 0),
            description TEXT NOT NULL DEFAULT '',
            status TEXT NOT NULL DEFAULT 'proposed' CHECK(status IN (
                'proposed', 'claimed', 'implementing', 'development_scored',
                'promotion_candidate', 'auditing', 'rejected', 'accepted', 'blocked')),
            owner TEXT,
            metadata_branch TEXT,
            base_commit TEXT,
            experiment_id TEXT,
            result_commit TEXT,
            artifact_paths TEXT NOT NULL DEFAULT '[]',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS messages (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            task_id INTEGER NOT NULL REFERENCES tasks(id),
            author TEXT NOT NULL,
            body TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_messages_task_id ON messages(task_id, id);
    """)
    db.commit()


def get_task(db: sqlite3.Connection, task_id: int) -> sqlite3.Row:
    result = db.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
    if result is None:
        raise ValueError(f"task {task_id} does not exist")
    return result


def show_task(row: sqlite3.Row) -> None:
    print(f"#{row['id']} [{row['status']}] {row['title']}")
    print(f"owner: {row['owner'] or '-'}")
    if row["description"]:
        print(row["description"])
    for field in ("metadata_branch", "base_commit", "experiment_id", "result_commit"):
        if row[field]:
            print(f"{field}: {row[field]}")
    for artifact in json.loads(row["artifact_paths"]):
        print(f"artifact: {artifact}")
    print(f"created_at: {row['created_at']}")
    print(f"updated_at: {row['updated_at']}")


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--db", type=Path, help="SQLite path override for testing")
    commands = p.add_subparsers(dest="command", required=True)
    commands.add_parser("init", help="Initialize and display the board location")

    create = commands.add_parser("create", help="Propose a task")
    create.add_argument("title")
    create.add_argument("--description", default="")
    add_metadata_args(create)

    listing = commands.add_parser("list", help="List tasks")
    listing.add_argument("--status", choices=STATUSES)
    show = commands.add_parser("show", help="Show task details")
    show.add_argument("task_id", type=int)

    claim = commands.add_parser("claim", help="Atomically assign an unowned proposed task")
    claim.add_argument("task_id", type=int)
    claim.add_argument("owner")

    release = commands.add_parser("release", help="Return a claimed task to proposed")
    release.add_argument("task_id", type=int)
    release.add_argument("owner", help="Current owner (release must match)")

    status = commands.add_parser("status", help="Change task status or metadata")
    status.add_argument("task_id", type=int)
    status.add_argument("status", choices=STATUSES)
    add_metadata_args(status)

    message = commands.add_parser("message", help="Add a message without overwriting other writers")
    message.add_argument("task_id", type=int)
    message.add_argument("author")
    message.add_argument("body")
    messages = commands.add_parser("messages", help="Read messages for one task or all tasks")
    messages.add_argument("task_id", type=int, nargs="?")

    attach = commands.add_parser("attach", help="Attach artifact path references")
    attach.add_argument("task_id", type=int)
    attach.add_argument("paths", nargs="+")

    export = commands.add_parser("export", help="Export a Markdown snapshot, without data files")
    export.add_argument("--output", type=Path, help="Write Markdown to this file instead of stdout")
    return p


def add_metadata_args(p: argparse.ArgumentParser) -> None:
    p.add_argument("--branch", dest="metadata_branch")
    p.add_argument("--base-commit")
    p.add_argument("--experiment-id")
    p.add_argument("--result-commit")
    if p.prog.endswith("create"):
        p.add_argument("--artifact", action="append", default=[])


def update_metadata(args: argparse.Namespace) -> tuple[str, list[str]]:
    columns = []
    values = []
    for field in ("metadata_branch", "base_commit", "experiment_id", "result_commit"):
        value = getattr(args, field, None)
        if value is not None:
            columns.append(f"{field} = ?")
            values.append(value)
    return ", ".join(columns), values


def plain(value: object) -> str:
    """Escape Markdown control characters in user-authored board text."""
    return (
        str(value)
        .replace("\\", "\\\\")
        .replace("\r", " ")
        .replace("\n", " ")
        .replace("`", "\\`")
        .replace("*", "\\*")
        .replace("[", "\\[")
        .replace("]", "\\]")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
    )


def export_markdown(db: sqlite3.Connection) -> str:
    """Coordination metadata only; board has no sealed-label/secret columns."""
    lines = ["# Coordination board", ""]
    for row in db.execute("SELECT * FROM tasks ORDER BY id"):
        lines += [
            f"## #{row['id']} {plain(row['title'])}",
            "",
            f"- Status: {plain(row['status'])}",
            f"- Owner: {plain(row['owner'] or 'unclaimed')}",
        ]
        for field in ("metadata_branch", "base_commit", "experiment_id", "result_commit"):
            if row[field]:
                lines.append(f"- {field}: {plain(row[field])}")
        for artifact in json.loads(row["artifact_paths"]):
            lines.append(f"- Artifact path: {plain(artifact)}")
        if row["description"]:
            lines += ["", plain(row["description"])]
        messages = db.execute("SELECT * FROM messages WHERE task_id = ? ORDER BY id", (row["id"],))
        for message in messages:
            lines.append(
                f"- Message {message['created_at']} by {plain(message['author'])}: {plain(message['body'])}"
            )
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def run(args: argparse.Namespace) -> int:
    db_path = args.db if args.db is not None else default_database()
    db = connect(db_path)
    try:
        initialize(db)
        cmd = args.command
        if cmd == "init":
            print(db_path.resolve())

        elif cmd == "create":
            if not args.title.strip():
                raise ValueError("title cannot be empty")
            created = timestamp()
            cursor = db.execute(
                """INSERT INTO tasks (
                    title, description, metadata_branch, base_commit,
                    experiment_id, result_commit, artifact_paths, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    args.title,
                    args.description,
                    args.metadata_branch,
                    args.base_commit,
                    args.experiment_id,
                    args.result_commit,
                    json.dumps(list(dict.fromkeys(args.artifact))),
                    created,
                    created,
                ),
            )
            db.commit()
            print(f"created #{cursor.lastrowid}")

        elif cmd == "list":
            if args.status:
                rows = db.execute(
                    "SELECT * FROM tasks WHERE status = ? ORDER BY id", (args.status,)
                )
            else:
                rows = db.execute("SELECT * FROM tasks ORDER BY id")
            for row in rows:
                print(
                    f"#{row['id']} [{row['status']}] {row['title']} (owner: {row['owner'] or '-'})"
                )

        elif cmd == "show":
            show_task(get_task(db, args.task_id))

        elif cmd == "claim":
            if not args.owner.strip():
                raise ValueError("owner cannot be empty")
            # BEGIN IMMEDIATE serializes contenders before they read task state.
            # Only one distinct agent can win an unclaimed task.
            db.execute("BEGIN IMMEDIATE")
            existing = get_task(db, args.task_id)
            if existing["owner"] == args.owner:
                db.commit()
                print(f"already owned #{args.task_id} by {args.owner}")
            elif existing["owner"] is not None or existing["status"] != "proposed":
                db.rollback()
                raise ValueError(
                    f"task {args.task_id} is unavailable for claim (status={existing['status']}, owner={existing['owner'] or '-'})"
                )
            else:
                db.execute(
                    "UPDATE tasks SET owner = ?, status = 'claimed', updated_at = ? WHERE id = ?",
                    (args.owner, timestamp(), args.task_id),
                )
                db.commit()
                print(f"claimed #{args.task_id} by {args.owner}")

        elif cmd == "release":
            db.execute("BEGIN IMMEDIATE")
            existing = get_task(db, args.task_id)
            if existing["owner"] != args.owner:
                db.rollback()
                raise ValueError(f"only the current owner can release task {args.task_id}")
            db.execute(
                "UPDATE tasks SET owner = NULL, status = 'proposed', updated_at = ? WHERE id = ?",
                (timestamp(), args.task_id),
            )
            db.commit()
            print(f"released #{args.task_id}")

        elif cmd == "status":
            db.execute("BEGIN IMMEDIATE")
            existing = get_task(db, args.task_id)
            if args.status == "claimed" and existing["owner"] is None:
                db.rollback()
                raise ValueError("use claim to assign a task first")
            if args.status == "proposed" and existing["owner"] is not None:
                db.rollback()
                raise ValueError("use release to return an owned task to proposed")
            metadata_sql, metadata_values = update_metadata(args)
            query = "UPDATE tasks SET status = ?, updated_at = ?"
            if metadata_sql:
                query += ", " + metadata_sql
            query += " WHERE id = ?"
            db.execute(query, (args.status, timestamp(), *metadata_values, args.task_id))
            db.commit()
            print(f"#{args.task_id} status: {args.status}")

        elif cmd == "message":
            if not args.author.strip() or not args.body.strip():
                raise ValueError("author and body must be nonempty")
            # An append-only INSERT avoids a read/modify/write lost-message race.
            db.execute(
                "INSERT INTO messages(task_id, author, body, created_at) VALUES (?, ?, ?, ?)",
                (args.task_id, args.author, args.body, timestamp()),
            )
            db.commit()
            print(f"message added to #{args.task_id}")

        elif cmd == "messages":
            if args.task_id is None:
                messages = db.execute("SELECT * FROM messages ORDER BY id")
            else:
                get_task(db, args.task_id)
                messages = db.execute(
                    "SELECT * FROM messages WHERE task_id = ? ORDER BY id",
                    (args.task_id,),
                )
            for msg in messages:
                print(
                    f"#{msg['id']} task #{msg['task_id']} {msg['created_at']} {msg['author']}: {msg['body']}"
                )

        elif cmd == "attach":
            db.execute("BEGIN IMMEDIATE")
            existing = get_task(db, args.task_id)
            current = json.loads(existing["artifact_paths"])
            # Keep prior artifacts and append new paths without duplicate entries.
            paths = list(dict.fromkeys(current + args.paths))
            db.execute(
                "UPDATE tasks SET artifact_paths = ?, updated_at = ? WHERE id = ?",
                (json.dumps(paths), timestamp(), args.task_id),
            )
            db.commit()
            print(f"#{args.task_id} has {len(paths)} artifact path(s)")

        elif cmd == "export":
            markdown = export_markdown(db)
            if args.output is None:
                sys.stdout.write(markdown)
            else:
                args.output.parent.mkdir(parents=True, exist_ok=True)
                args.output.write_text(markdown, encoding="utf-8")
                print(args.output.resolve())

    finally:
        db.close()
    return 0


def main(argv: list[str] | None = None) -> int:
    args = parser().parse_args(argv)
    try:
        return run(args)
    except (OSError, sqlite3.Error, ValueError, subprocess.CalledProcessError) as exc:
        print(f"board error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
