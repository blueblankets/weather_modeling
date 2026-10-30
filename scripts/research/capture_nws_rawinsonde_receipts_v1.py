#!/usr/bin/env python3
"""Bounded, resumable receipt capture for the public NWS rawinsonde feed.

Only feed/snapshot metadata, hashes, WMO station IDs, report types, and WMO
time groups are persisted. Snapshot contents and sounding measurements are
discarded after parsing in memory.
"""

from __future__ import annotations

import argparse
import datetime as dt
import email.utils
import hashlib
import json
import os
import re
import sys
import time
import uuid
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator
from urllib.error import HTTPError

from audit_nws_rawinsonde_source_v1 import (
    FEED,
    INDEX_RE,
    INDEX_URL,
    NETWORK_SITES,
    NONNETWORK_NEARBY,
    REPORT_RE,
    request_bytes,
    utc_now,
)


PARSER_VERSION = "nws-raob-receipt-v2"


class MissingSnapshot(Exception):
    """A listed snapshot returned a definitive HTTP 404."""


class TerminalSnapshotFailure(Exception):
    """A fetched snapshot failed deterministic integrity validation."""


def parse_listing(body: bytes, reference_time: dt.datetime) -> list[dict[str, Any]]:
    text = body.decode("ascii", errors="replace")
    rows: list[dict[str, Any]] = []
    for line in text.splitlines():
        match = INDEX_RE.search(line)
        if not match:
            continue
        _, month_name, day_number, clock, name = match.groups()
        month = dt.datetime.strptime(month_name, "%b").month
        day = int(day_number)
        hour, minute = map(int, clock.split(":"))
        candidates = []
        for year in (reference_time.year - 1, reference_time.year, reference_time.year + 1):
            try:
                candidates.append(dt.datetime(year, month, day, hour, minute, tzinfo=dt.timezone.utc))
            except ValueError:
                pass
        if candidates:
            parsed = min(candidates, key=lambda value: abs(value - reference_time))
            rows.append({"name": name, "index_time_utc": parsed})
    return rows


@contextmanager
def exclusive_run_lock(path: Path) -> Iterator[None]:
    """Hold an OS-released, nonblocking lock for this output directory."""
    path.parent.mkdir(parents=True, exist_ok=True)
    stream = path.open("a+b")
    try:
        stream.seek(0, os.SEEK_END)
        if stream.tell() == 0:
            stream.write(b"\0")
            stream.flush()
            os.fsync(stream.fileno())
        stream.seek(0)
        try:
            if os.name == "nt":
                import msvcrt

                msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(stream.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            raise RuntimeError(f"another collector holds {path}") from exc
        stream.seek(1)
        stream.truncate()
        owner = {"pid": os.getpid(), "locked_utc": utc_now()}
        stream.write(json.dumps(owner, sort_keys=True).encode("utf-8"))
        stream.flush()
        os.fsync(stream.fileno())
        try:
            yield
        finally:
            if os.name == "nt":
                import msvcrt

                stream.seek(0)
                msvcrt.locking(stream.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                import fcntl

                fcntl.flock(stream.fileno(), fcntl.LOCK_UN)
    finally:
        stream.close()


def append_jsonl(path: Path, value: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a+b") as stream:
        stream.seek(0, os.SEEK_END)
        size = stream.tell()
        if size:
            stream.seek(-1, os.SEEK_END)
            if stream.read(1) != b"\n":
                # Preserve a partial/corrupt tail as its own line; never splice
                # a valid receipt into bytes from an interrupted prior append.
                stream.seek(0, os.SEEK_END)
                stream.write(b"\n")
        stream.seek(0, os.SEEK_END)
        payload = json.dumps(value, sort_keys=True, separators=(",", ":")).encode("utf-8") + b"\n"
        stream.write(payload)
        stream.flush()
        os.fsync(stream.fileno())


def atomic_json(path: Path, value: dict[str, Any]) -> None:
    temporary = path.with_suffix(path.suffix + f".{os.getpid()}.tmp")
    with temporary.open("w", encoding="utf-8", newline="\n") as stream:
        stream.write(json.dumps(value, indent=2, sort_keys=True) + "\n")
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temporary, path)


def read_jsonl(path: Path) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Read valid records and report malformed lines without hiding good ones."""
    if not path.exists():
        return [], []
    records: list[dict[str, Any]] = []
    issues: list[dict[str, Any]] = []
    offset = 0
    with path.open("rb") as stream:
        for line_number, raw in enumerate(stream, start=1):
            try:
                value = json.loads(raw.decode("utf-8"))
                if not isinstance(value, dict):
                    raise ValueError("JSONL value is not an object")
                records.append(value)
            except (UnicodeDecodeError, json.JSONDecodeError, ValueError):
                issues.append(
                    {
                        "file": path.name,
                        "line_number": line_number,
                        "byte_offset": offset,
                        "byte_length": len(raw),
                        "line_sha256": hashlib.sha256(raw).hexdigest(),
                        "terminated": raw.endswith(b"\n"),
                        "action": "preserved; valid records retained; new appends start on a fresh line",
                    }
                )
            offset += len(raw)
    return records, issues


def request_with_retry(url: str, *, attempts: int = 4, initial_backoff: float = 0.5) -> tuple[bytes, dict[str, Any]]:
    """Retry transient upstream failures with bounded exponential backoff."""
    for attempt in range(1, attempts + 1):
        try:
            body, metadata = request_bytes(url)
            return body, {**metadata, "request_attempts": attempt}
        except HTTPError as exc:
            if exc.code == 404:
                raise MissingSnapshot(f"HTTP 404 for {url}") from exc
            error: Exception = exc
        except Exception as exc:  # network, timeout, and decoding-side failures are retryable
            error = exc
        if attempt == attempts:
            raise RuntimeError(f"request failed after {attempts} attempts for {url}: {error}") from error
        time.sleep(initial_backoff * (2 ** (attempt - 1)))
    raise AssertionError("unreachable retry loop")


def validate_snapshot_body(body: bytes, metadata: dict[str, Any]) -> None:
    if metadata.get("body_bytes") != len(body):
        raise TerminalSnapshotFailure("response byte count does not match the recorded metadata")
    digest = hashlib.sha256(body).hexdigest()
    if metadata.get("sha256") != digest:
        raise TerminalSnapshotFailure("response hash does not match the recorded metadata")


def load_progress(output_dir: Path) -> tuple[set[str], set[str], list[dict[str, Any]]]:
    seen: set[str] = set()
    terminal: set[str] = set()
    issues: list[dict[str, Any]] = []
    state_path = output_dir / "state.json"
    if state_path.exists():
        try:
            state = json.loads(state_path.read_text(encoding="utf-8"))
            seen.update(name for name in state.get("seen_snapshot_names", []) if isinstance(name, str))
            terminal.update(name for name in state.get("terminal_snapshot_names", []) if isinstance(name, str))
        except (OSError, json.JSONDecodeError, AttributeError):
            issues.append({"file": state_path.name, "action": "invalid state ignored; snapshot ledger replayed"})

    receipts, ledger_issues = read_jsonl(output_dir / "snapshot_receipts.jsonl")
    issues.extend(ledger_issues)
    for row in receipts:
        name = row.get("snapshot_name")
        status = row.get("status", "accepted")  # compatibility with the original v1 ledger
        if isinstance(name, str) and status in {"accepted", "missing", "terminal_failure"}:
            if status == "accepted":
                seen.add(name)
            else:
                terminal.add(name)
    return seen, terminal, issues


def persist_progress(output_dir: Path, seen: set[str], terminal: set[str]) -> None:
    atomic_json(
        output_dir / "state.json",
        {
            "schema_version": 2,
            "seen_snapshot_names": sorted(seen),
            "terminal_snapshot_names": sorted(terminal),
            "updated_utc": utc_now(),
        },
    )


def get_capture_manifest(output_dir: Path, duration_hours: float, resume: bool) -> dict[str, Any]:
    path = output_dir / "run.json"
    now = dt.datetime.now(dt.timezone.utc)
    if path.exists():
        if not resume:
            raise RuntimeError("output directory already has run.json; pass --resume to continue it")
        manifest = json.loads(path.read_text(encoding="utf-8"))
        planned = dt.datetime.fromisoformat(manifest["planned_end_utc"].replace("Z", "+00:00"))
        if planned <= now:
            raise RuntimeError("capture deadline has passed; use a new output directory for another capture")
        return manifest
    if resume:
        raise RuntimeError("--resume requires an existing run.json")
    started_text = now.isoformat(timespec="seconds").replace("+00:00", "Z")
    planned_text = (now + dt.timedelta(hours=duration_hours)).isoformat(timespec="seconds").replace("+00:00", "Z")
    capture_id = now.strftime("%Y%m%dT%H%M%SZ")
    manifest = {
        "schema_version": 2,
        "capture_id": capture_id,
        "run_id": capture_id,
        "run_started_utc": started_text,
        "planned_end_utc": planned_text,
        "duration_hours": duration_hours,
        "interval_seconds": None,
        "feed_index_url": INDEX_URL,
        "parser_version": PARSER_VERSION,
        "profile_values_persisted": False,
        "resume_policy": "--resume keeps the original planned_end_utc and reconstructs progress from state.json plus snapshot_receipts.jsonl",
        "terminal_states": ["missing", "terminal_failure"],
        "retry_state": "retryable_failure; retried on the next poll",
    }
    atomic_json(path, manifest)
    return manifest


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--duration-hours", type=float, default=24.0)
    parser.add_argument("--interval-seconds", type=int, default=300)
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--resume", action="store_true", help="resume an existing capture directory")
    args = parser.parse_args()
    if args.duration_hours <= 0 or args.interval_seconds < 30:
        parser.error("duration must be positive and polling interval at least 30 seconds")

    output_dir = Path(args.output_dir).resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    polls_path = output_dir / "poll_receipts.jsonl"
    snapshots_path = output_dir / "snapshot_receipts.jsonl"
    sessions_path = output_dir / "session_receipts.jsonl"

    try:
        lock = exclusive_run_lock(output_dir / ".collector.lock")
        lock.__enter__()
    except RuntimeError as exc:
        print(str(exc), file=sys.stderr)
        return 3

    try:
        manifest = get_capture_manifest(output_dir, args.duration_hours, args.resume)
        capture_id = str(manifest.get("capture_id", manifest.get("run_id", "unknown")))
        original_start = dt.datetime.fromisoformat(manifest["run_started_utc"].replace("Z", "+00:00"))
        planned_end = dt.datetime.fromisoformat(manifest["planned_end_utc"].replace("Z", "+00:00"))
        now = dt.datetime.now(dt.timezone.utc)
        deadline_seconds = max(0.0, (planned_end - now).total_seconds())
        monotonic_deadline = time.monotonic() + deadline_seconds
        session_started = now.isoformat(timespec="milliseconds").replace("+00:00", "Z")
        session_id = now.strftime("%Y%m%dT%H%M%S") + "Z-" + uuid.uuid4().hex[:8]
        seen, terminal, integrity_issues = load_progress(output_dir)
        for issue in integrity_issues:
            append_jsonl(output_dir / "integrity_events.jsonl", {"recorded_utc": utc_now(), **issue})
        append_jsonl(
            sessions_path,
            {
                "capture_id": capture_id,
                "session_id": session_id,
                "status": "started",
                "started_utc": session_started,
                "resumed": bool(args.resume),
                "seen_snapshot_count_at_start": len(seen),
                "terminal_snapshot_count_at_start": len(terminal),
            },
        )
        # Record the interval selected on the first invocation without
        # rewriting a legacy run manifest when resuming it.
        if manifest.get("interval_seconds") is None:
            manifest["interval_seconds"] = args.interval_seconds
            if manifest.get("schema_version") == 2:
                atomic_json(output_dir / "run.json", manifest)

        site_by_wmo = {
            wmo: {"icao": site["icao"], "site_name": site["name"]}
            for wmo, site in NETWORK_SITES.items()
        }
        wanted_wmo = set(NETWORK_SITES) | set(NONNETWORK_NEARBY)
        lead_seconds = max(args.interval_seconds, 360)
        recent_cutoff = original_start - dt.timedelta(seconds=lead_seconds)
        poll_number = 0
        snapshot_count = 0
        retryable_error_count = 0
        terminal_failure_count = 0
        interrupted = False

        try:
            while time.monotonic() < monotonic_deadline:
                poll_number += 1
                poll_started = utc_now()
                new_names: list[str] = []
                failures: list[dict[str, Any]] = []
                try:
                    index_body, index_meta = request_with_retry(INDEX_URL)
                    reference = email.utils.parsedate_to_datetime(index_meta["http_date"]).astimezone(dt.timezone.utc)
                    entries = parse_listing(index_body, reference)
                    pending = [
                        row for row in entries
                        if row["index_time_utc"] >= recent_cutoff
                        and row["name"] not in seen
                        and row["name"] not in terminal
                    ]
                    for item in sorted(pending, key=lambda row: row["index_time_utc"]):
                        url = FEED + item["name"]
                        try:
                            body, metadata = request_with_retry(url)
                        except MissingSnapshot as exc:
                            terminal.add(item["name"])
                            append_jsonl(
                                snapshots_path,
                                {
                                    "capture_id": capture_id,
                                    "session_id": session_id,
                                    "snapshot_name": item["name"],
                                    "url": url,
                                    "index_time_utc": item["index_time_utc"].isoformat().replace("+00:00", "Z"),
                                    "status": "missing",
                                    "error": str(exc),
                                    "recorded_utc": utc_now(),
                                },
                            )
                            persist_progress(output_dir, seen, terminal)
                            failures.append({"snapshot_name": item["name"], "status": "missing", "error": str(exc)})
                            continue
                        except Exception as exc:
                            failures.append(
                                {
                                    "snapshot_name": item["name"],
                                    "status": "retryable_failure",
                                    "error": f"{type(exc).__name__}: {exc}",
                                }
                            )
                            continue

                        try:
                            validate_snapshot_body(body, metadata)
                        except TerminalSnapshotFailure as exc:
                            terminal.add(item["name"])
                            terminal_failure_count += 1
                            append_jsonl(
                                snapshots_path,
                                {
                                    "capture_id": capture_id,
                                    "session_id": session_id,
                                    "snapshot_name": item["name"],
                                    "url": url,
                                    "index_time_utc": item["index_time_utc"].isoformat().replace("+00:00", "Z"),
                                    "status": "terminal_failure",
                                    "error": str(exc),
                                    "recorded_utc": utc_now(),
                                },
                            )
                            persist_progress(output_dir, seen, terminal)
                            failures.append(
                                {"snapshot_name": item["name"], "status": "terminal_failure", "error": str(exc)}
                            )
                            continue

                        text = body.decode("ascii", errors="replace")
                        headers: list[dict[str, Any]] = []
                        for match in REPORT_RE.finditer(text):
                            report_type, time_group, wmo = match.groups()
                            if wmo not in wanted_wmo:
                                continue
                            site = site_by_wmo.get(wmo)
                            headers.append(
                                {
                                    "report_type": report_type,
                                    "time_group_yyggi": time_group,
                                    "wmo": wmo,
                                    "icao": site["icao"] if site else None,
                                    "site_name": site["site_name"] if site else NONNETWORK_NEARBY.get(wmo),
                                }
                            )
                        append_jsonl(
                            snapshots_path,
                            {
                                "capture_id": capture_id,
                                "session_id": session_id,
                                "snapshot_name": item["name"],
                                "index_time_utc": item["index_time_utc"].isoformat().replace("+00:00", "Z"),
                                "status": "accepted",
                                **metadata,
                                "matching_report_headers": headers,
                            },
                        )
                        seen.add(item["name"])
                        new_names.append(item["name"])
                        snapshot_count += 1
                        persist_progress(output_dir, seen, terminal)

                    retryable_error_count += sum(row["status"] == "retryable_failure" for row in failures)
                    append_jsonl(
                        polls_path,
                        {
                            "capture_id": capture_id,
                            "session_id": session_id,
                            "poll_number": poll_number,
                            "poll_started_utc": poll_started,
                            "status": "accepted" if not failures else "completed_with_snapshot_failures",
                            "index_receipt": index_meta,
                            "indexed_snapshot_count": len(entries),
                            "new_snapshot_names": new_names,
                            "snapshot_failures": failures,
                            "error": None,
                        },
                    )
                except Exception as exc:
                    retryable_error_count += 1
                    append_jsonl(
                        polls_path,
                        {
                            "capture_id": capture_id,
                            "session_id": session_id,
                            "poll_number": poll_number,
                            "poll_started_utc": poll_started,
                            "status": "retryable_failure",
                            "error": f"{type(exc).__name__}: {exc}",
                        },
                    )
                remaining = monotonic_deadline - time.monotonic()
                if remaining <= 0:
                    break
                time.sleep(min(args.interval_seconds, remaining))
        except KeyboardInterrupt:
            interrupted = True

        stopped = utc_now()
        status = "interrupted" if interrupted else (
            "completed" if retryable_error_count == 0 else "completed_with_retryable_failures"
        )
        summary = {
            "schema_version": 2,
            "capture_id": capture_id,
            "session_id": session_id,
            "status": status,
            "started_utc": session_started,
            "stopped_utc": stopped,
            "planned_end_utc": manifest["planned_end_utc"],
            "poll_count": poll_number,
            "snapshot_count": snapshot_count,
            "retryable_error_count": retryable_error_count,
            "terminal_failure_count": terminal_failure_count,
            "seen_snapshot_count": len(seen),
            "terminal_snapshot_count": len(terminal),
            "profile_values_persisted": False,
        }
        append_jsonl(sessions_path, {**summary, "event": "stopped"})
        atomic_json(output_dir / "complete.json", summary)
        print(json.dumps(summary, sort_keys=True), flush=True)
        return 130 if interrupted else (0 if retryable_error_count == 0 else 2)
    finally:
        lock.__exit__(None, None, None)


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"capture failed: {exc}", file=sys.stderr)
        raise
