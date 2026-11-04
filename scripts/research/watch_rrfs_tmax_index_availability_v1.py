from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import time
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

if __package__:
    from .audit_rrfs_tmax_cycle_v1 import (
        AuditError,
        MAX_INDEX_BYTES,
        normalize_lead_hours,
        parse_cycle,
        parse_tmax_index_record,
        source_urls,
    )
else:
    from audit_rrfs_tmax_cycle_v1 import (
        AuditError,
        MAX_INDEX_BYTES,
        normalize_lead_hours,
        parse_cycle,
        parse_tmax_index_record,
        source_urls,
    )

UTC = timezone.utc
USER_AGENT = "weather-markets-rrfs-index-availability/1.0"
CAPTURE_HEADERS = (
    "Date",
    "Age",
    "Cache-Control",
    "Content-Length",
    "Content-Range",
    "Content-Type",
    "ETag",
    "Last-Modified",
    "Retry-After",
    "Server",
    "Via",
    "X-Cache",
    "X-Amz-Cf-Age",
    "X-Amz-Cf-Pop",
)
MAX_ERROR_BODY_BYTES = 16 * 1024
MAX_BACKOFF_SECONDS = 15 * 60


def utc_now() -> datetime:
    return datetime.now(UTC)


def stamp(value: datetime) -> str:
    return value.astimezone(UTC).isoformat().replace("+00:00", "Z")


def parse_utc(value: str) -> datetime:
    parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    if parsed.tzinfo is None or parsed.utcoffset() != timedelta(0):
        raise ValueError("timestamp must be explicit UTC (Z or +00:00)")
    return parsed.astimezone(UTC)


def canonical_hash(value: Any) -> str:
    encoded = json.dumps(value, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def atomic_write(path: Path, body: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp_path = path.with_name(f".{path.name}.{os.getpid()}.{time.time_ns()}.tmp")
    fd = os.open(temp_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(body)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp_path, path)
    except BaseException:
        try:
            os.unlink(temp_path)
        except FileNotFoundError:
            pass
        raise


def append_jsonl(path: Path, record: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    body = (json.dumps(record, sort_keys=True, separators=(",", ":")) + "\n").encode("utf-8")
    with path.open("ab") as stream:
        stream.write(body)
        stream.flush()
        os.fsync(stream.fileno())


@contextmanager
def instance_lock(path: Path):
    path.parent.mkdir(parents=True, exist_ok=True)
    stream = path.open("a+b")
    try:
        if path.stat().st_size == 0:
            stream.write(b"\0")
            stream.flush()
        stream.seek(0)
        if os.name == "nt":
            import msvcrt

            try:
                msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
            except OSError as exc:
                raise RuntimeError(f"another watcher holds {path}") from exc
        else:
            import fcntl

            try:
                fcntl.flock(stream.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError as exc:
                raise RuntimeError(f"another watcher holds {path}") from exc
        yield
    finally:
        try:
            stream.seek(0)
            if os.name == "nt":
                import msvcrt

                msvcrt.locking(stream.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                import fcntl

                fcntl.flock(stream.fileno(), fcntl.LOCK_UN)
        except OSError:
            pass
        stream.close()


def selected_headers(headers: Any) -> dict[str, str]:
    result: dict[str, str] = {}
    for key in CAPTURE_HEADERS:
        value = headers.get(key)
        if value is not None:
            result[key.lower().replace("-", "_")] = str(value)
    return result


def request_index(url: str, timeout_seconds: float = 25.0) -> dict[str, Any]:
    started = utc_now()
    request = Request(url, headers={"User-Agent": USER_AGENT, "Accept-Encoding": "identity"})
    status: int | None = None
    headers: Any = {}
    body = b""
    error = None
    try:
        with urlopen(request, timeout=timeout_seconds) as response:
            status = int(response.status)
            headers = response.headers
            body = response.read(MAX_INDEX_BYTES + 1)
    except HTTPError as exc:
        status = int(exc.code)
        headers = exc.headers or {}
        body = exc.read(MAX_ERROR_BODY_BYTES + 1)
    except (URLError, TimeoutError, OSError) as exc:
        error = f"{type(exc).__name__}: {exc}"
    completed = utc_now()
    oversize = len(body) > MAX_INDEX_BYTES if status == 200 else len(body) > MAX_ERROR_BODY_BYTES
    if oversize:
        body = body[:MAX_INDEX_BYTES if status == 200 else MAX_ERROR_BODY_BYTES]
        error = "response exceeded bounded body size"
    return {
        "request_started_utc": stamp(started),
        "request_completed_utc": stamp(completed),
        "elapsed_ms": round((completed - started).total_seconds() * 1000, 3),
        "http_status": status,
        "headers": selected_headers(headers),
        "response_bytes": len(body),
        "response_sha256": hashlib.sha256(body).hexdigest() if body else None,
        "body": body,
        "error": error,
        "oversize": oversize,
    }


def observe_index(
    *,
    response: dict[str, Any],
    cycle: datetime,
    lead: int,
    endpoint: str,
    url: str,
    snapshot_dir: Path,
) -> dict[str, Any]:
    body: bytes = response.pop("body")
    row: dict[str, Any] = {
        **response,
        "endpoint": endpoint,
        "lead_hour": lead,
        "url": url + ".idx",
    }
    status = row["http_status"]
    if row["error"]:
        row["availability_state"] = "bounded_response_error"
        return row
    if status == 404:
        row["availability_state"] = "not_found_at_observation"
        return row
    if status in {401, 403}:
        row["availability_state"] = "access_denied_or_restricted"
        return row
    if status != 200:
        row["availability_state"] = "http_error"
        return row
    try:
        text = body.decode("utf-8")
    except UnicodeDecodeError as exc:
        row["availability_state"] = "index_decode_error"
        row["error"] = str(exc)
        return row
    try:
        target = parse_tmax_index_record(text, cycle, lead)
    except AuditError as exc:
        row["availability_state"] = "index_without_usable_target"
        row["error"] = str(exc)
        return row
    snapshot_name = f"{endpoint}_f{lead:03d}.idx"
    snapshot_path = snapshot_dir / snapshot_name
    expected_hash = row["response_sha256"]
    if snapshot_path.exists():
        existing_hash = hashlib.sha256(snapshot_path.read_bytes()).hexdigest()
        if existing_hash != expected_hash:
            raise RuntimeError(f"first-observed index snapshot already differs: {snapshot_path}")
    else:
        atomic_write(snapshot_path, body)
    row.update(
        {
            "availability_state": "target_index_first_observed",
            "target_tmax_index_line": target.line,
            "target_range_start": target.start,
            "target_range_end": target.end,
            "index_snapshot": snapshot_name,
        }
    )
    return row


def read_ledger(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    raw = path.read_bytes()
    if raw and not raw.endswith(b"\n"):
        raise RuntimeError(f"incomplete final ledger line; preserve and inspect {path} before resuming")
    rows = []
    for number, line in enumerate(raw.splitlines(), 1):
        try:
            rows.append(json.loads(line))
        except json.JSONDecodeError as exc:
            raise RuntimeError(f"invalid JSONL ledger line {number}: {path}") from exc
    return rows


def summarize(config: dict[str, Any], rows: list[dict[str, Any]], end_state: str) -> dict[str, Any]:
    targets: dict[str, dict[str, Any]] = {}
    for row in rows:
        if row.get("availability_state") == "target_index_first_observed":
            key = f"{row['endpoint']}:f{row['lead_hour']:03d}"
            targets.setdefault(key, {k: row[k] for k in (
                "request_started_utc", "request_completed_utc", "response_sha256",
                "target_range_start", "target_range_end", "index_snapshot", "url",
            )})
    last_negative: dict[str, dict[str, str]] = {}
    access_restrictions: dict[str, dict[str, Any]] = {}
    for row in rows:
        if row.get("availability_state") == "not_found_at_observation":
            key = f"{row['endpoint']}:f{row['lead_hour']:03d}"
            last_negative[key] = {
                "request_started_utc": row["request_started_utc"],
                "request_completed_utc": row["request_completed_utc"],
            }
        if row.get("availability_state") == "access_denied_or_restricted":
            key = f"{row['endpoint']}:f{row['lead_hour']:03d}"
            access_restrictions.setdefault(
                key,
                {
                    "http_status": row["http_status"],
                    "request_started_utc": row["request_started_utc"],
                    "request_completed_utc": row["request_completed_utc"],
                },
            )
    keys = [f"{endpoint}:f{lead:03d}" for lead in config["lead_hours"] for endpoint in config["endpoints"]]
    return {
        "schema": "rrfs_tmax_index_availability_v1",
        "config": config,
        "end_state": end_state,
        "target_indexes": targets,
        "last_observed_404_by_target": last_negative,
        "access_restricted_targets": access_restrictions,
        "missing_targets": [key for key in keys if key not in targets],
        "interpretation": (
            "Observer-side HTTP index availability only. A successful index response is not a first-public timestamp, "
            "a complete GRIB range, a producer-accepted input, or a model/market result. Compare recorded request "
            "windows and cache headers; never infer continuous absence between polls."
        ),
    }


def write_manifest(path: Path, manifest: dict[str, Any]) -> None:
    payload = (json.dumps(manifest, indent=2, sort_keys=True) + "\n").encode("utf-8")
    if path.exists():
        if path.read_bytes() != payload:
            raise RuntimeError(f"immutable manifest path already exists with different contents: {path}")
        return
    atomic_write(path, payload)


def finalize_manifest(
    output_dir: Path,
    ledger_path: Path,
    config: dict[str, Any],
    rows: list[dict[str, Any]],
    end_state: str,
) -> Path:
    ledger_hash = hashlib.sha256(ledger_path.read_bytes()).hexdigest()
    manifest = summarize(config, rows, end_state)
    manifest["availability_ledger_sha256"] = ledger_hash
    path = output_dir / f"manifest_{ledger_hash}.json"
    write_manifest(path, manifest)
    return path


def run(args: argparse.Namespace) -> int:
    cycle = parse_cycle(args.cycle_utc)
    leads = normalize_lead_hours(cycle, [int(part) for part in args.lead_hours.split(",") if part.strip()])
    start_at = parse_utc(args.start_at_utc)
    stop_at = parse_utc(args.stop_at_utc)
    if stop_at <= start_at:
        raise ValueError("stop-at-utc must be later than start-at-utc")
    if args.poll_interval_seconds < 30:
        raise ValueError("poll interval must be at least 30 seconds")
    if args.feed != "prod":
        raise ValueError("availability watcher is limited to the operational prod feed")

    output_dir = Path(args.output_dir).resolve()
    snapshot_dir = output_dir / "first_observed_indexes"
    ledger_path = output_dir / "availability.jsonl"
    lock_path = output_dir / ".watcher.lock"
    endpoints = source_urls(cycle, leads[0], args.feed)
    endpoint_names = list(endpoints)
    for lead in leads[1:]:
        next_urls = source_urls(cycle, lead, args.feed)
        if list(next_urls) != endpoint_names:
            raise RuntimeError("endpoint set changed across leads")
    config = {
        "schema": "rrfs_tmax_index_availability_config_v1",
        "cycle_utc": stamp(cycle),
        "feed": args.feed,
        "lead_hours": leads,
        "poll_interval_seconds": args.poll_interval_seconds,
        "start_at_utc": stamp(start_at),
        "stop_at_utc": stamp(stop_at),
        "endpoints": {name: endpoints[name] for name in endpoint_names},
        "user_agent": USER_AGENT,
        "max_index_bytes": MAX_INDEX_BYTES,
        "output_dir": str(output_dir),
    }
    fingerprint = canonical_hash(config)

    with instance_lock(lock_path):
        rows = read_ledger(ledger_path)
        if rows:
            first = rows[0]
            if first.get("record_type") != "config" or first.get("config_sha256") != fingerprint:
                raise RuntimeError("existing ledger config differs; resume only with the exact same arguments/output")
        else:
            output_dir.mkdir(parents=True, exist_ok=True)
            first = {
                "record_type": "config",
                "created_utc": stamp(utc_now()),
                "config": config,
                "config_sha256": fingerprint,
            }
            append_jsonl(ledger_path, first)
            rows.append(first)

        success = {
            f"{row['endpoint']}:f{row['lead_hour']:03d}"
            for row in rows
            if row.get("availability_state") == "target_index_first_observed"
        }
        access_restricted = {
            f"{row['endpoint']}:f{row['lead_hour']:03d}"
            for row in rows
            if row.get("availability_state") == "access_denied_or_restricted"
        }
        keys = [f"{endpoint}:f{lead:03d}" for lead in leads for endpoint in endpoint_names]
        # Confirm every persisted first-observed copy is still bound to its ledger hash.
        for row in rows:
            if row.get("availability_state") != "target_index_first_observed":
                continue
            snap = snapshot_dir / row["index_snapshot"]
            if not snap.exists() or hashlib.sha256(snap.read_bytes()).hexdigest() != row["response_sha256"]:
                raise RuntimeError(f"first-observed index artifact missing or hash-mismatched: {snap}")

        if set(keys).issubset(success):
            end_state = "all_target_indexes_observed"
            if not rows or rows[-1].get("record_type") != "end":
                append_jsonl(
                    ledger_path,
                    {"record_type": "end", "ended_utc": stamp(utc_now()), "end_state": end_state, "config_sha256": fingerprint},
                )
            rows = read_ledger(ledger_path)
            manifest_path = finalize_manifest(output_dir, ledger_path, config, rows, end_state)
            print(f"end_state={end_state}; manifest={manifest_path}")
            return 0

        if set(keys).issubset(success | access_restricted):
            end_state = "endpoint_access_restricted_before_all_indexes"
            if not rows or rows[-1].get("record_type") != "end":
                append_jsonl(
                    ledger_path,
                    {"record_type": "end", "ended_utc": stamp(utc_now()), "end_state": end_state, "config_sha256": fingerprint},
                )
            rows = read_ledger(ledger_path)
            manifest_path = finalize_manifest(output_dir, ledger_path, config, rows, end_state)
            print(f"end_state={end_state}; manifest={manifest_path}")
            return 0

        prior_end = next((row for row in reversed(rows) if row.get("record_type") == "end"), None)
        if prior_end and utc_now() >= stop_at:
            end_state = prior_end.get("end_state", "window_closed_missing_index")
            manifest_path = finalize_manifest(output_dir, ledger_path, config, rows, end_state)
            print(f"end_state={end_state}; manifest={manifest_path}")
            return 0

        next_attempt: dict[str, datetime] = {}
        backoff: dict[str, int] = {}
        end_state = "window_closed_missing_index"
        while True:
            now = utc_now()
            if now < start_at:
                time.sleep(min((start_at - now).total_seconds(), 30.0))
                continue
            if now >= stop_at:
                break
            for lead in leads:
                for endpoint in endpoint_names:
                    if utc_now() >= stop_at:
                        break
                    key = f"{endpoint}:f{lead:03d}"
                    if key in success or key in access_restricted or utc_now() < next_attempt.get(key, start_at):
                        continue
                    url = source_urls(cycle, lead, args.feed)[endpoint]
                    response = request_index(url + ".idx")
                    row = observe_index(
                        response=response,
                        cycle=cycle,
                        lead=lead,
                        endpoint=endpoint,
                        url=url,
                        snapshot_dir=snapshot_dir,
                    )
                    row["record_type"] = "poll"
                    row["cycle_utc"] = stamp(cycle)
                    row["config_sha256"] = fingerprint
                    if row["availability_state"] in {"http_error", "bounded_response_error", "index_decode_error", "index_without_usable_target"}:
                        delay = min(MAX_BACKOFF_SECONDS, max(args.poll_interval_seconds, backoff.get(key, 0) * 2 or args.poll_interval_seconds))
                        if row["http_status"] == 429:
                            retry_after = row.get("headers", {}).get("retry_after")
                            try:
                                delay = min(MAX_BACKOFF_SECONDS, max(delay, int(retry_after)))
                            except (TypeError, ValueError):
                                pass
                        backoff[key] = delay
                        next_attempt[key] = utc_now() + timedelta(seconds=delay)
                        row["retry_delay_seconds"] = delay
                    else:
                        next_attempt[key] = utc_now() + timedelta(seconds=args.poll_interval_seconds)
                    append_jsonl(ledger_path, row)
                    rows.append(row)
                    if row["availability_state"] == "target_index_first_observed":
                        success.add(key)
                    elif row["availability_state"] == "access_denied_or_restricted":
                        access_restricted.add(key)
                    print(
                        f"{row['request_completed_utc']} {key} "
                        f"{row['availability_state']} http={row['http_status']}",
                        flush=True,
                    )
            if len(success) == len(keys):
                end_state = "all_target_indexes_observed"
                break
            if set(keys).issubset(success | access_restricted):
                end_state = "endpoint_access_restricted_before_all_indexes"
                break
            now = utc_now()
            if now >= stop_at:
                break
            due_times = [value for key, value in next_attempt.items() if key not in success]
            next_due = min(due_times) if due_times else now + timedelta(seconds=args.poll_interval_seconds)
            sleep_to = min(stop_at, max(now, next_due))
            time.sleep(min(max(0.0, (sleep_to - utc_now()).total_seconds()), 30.0))

        append_jsonl(
            ledger_path,
            {"record_type": "end", "ended_utc": stamp(utc_now()), "end_state": end_state, "config_sha256": fingerprint},
        )
        rows = read_ledger(ledger_path)
        manifest_path = finalize_manifest(output_dir, ledger_path, config, rows, end_state)
        print(f"end_state={end_state}; manifest={manifest_path}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Bounded polling of operational RRFS TMAX index availability.")
    parser.add_argument("--cycle-utc", required=True)
    parser.add_argument("--lead-hours", required=True, help="comma-separated forecast leads, e.g. 6,7")
    parser.add_argument("--feed", default="prod", choices=("prod",))
    parser.add_argument("--start-at-utc", required=True)
    parser.add_argument("--stop-at-utc", required=True)
    parser.add_argument("--poll-interval-seconds", type=int, default=120)
    parser.add_argument("--output-dir", required=True)
    return parser


if __name__ == "__main__":
    try:
        sys.exit(run(build_parser().parse_args()))
    except (AuditError, OSError, RuntimeError, ValueError) as exc:
        print(f"watch error: {exc}", file=sys.stderr)
        sys.exit(2)
