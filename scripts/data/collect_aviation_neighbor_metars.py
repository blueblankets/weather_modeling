from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, BinaryIO

API_URL = "https://aviationweather.gov/api/data/metar"
USER_AGENT = "CodexResearch/1.0 weather-markets"
GRAPH_PATH = Path("reports/research/aviation_neighbor_metar_v1/station_graph.json")
DEFAULT_OUTPUT = Path("data/external/aviation_neighbor_metar_v1")
HOURS_BACK = 3
GROUP_SIZE = 20
MAX_API_ROWS = 400
RETRYABLE_STATUS = {429, 500, 502, 503, 504}


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def iso_utc(value: datetime | None = None) -> str:
    value = value or utc_now()
    return value.astimezone(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def canonical_json(value: Any) -> bytes:
    return (json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False) + "\n").encode("utf-8")


def sha256_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def fsync_dir(path: Path) -> None:
    if os.name == "nt":
        return
    fd = os.open(path, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def write_gzip_immutable(path: Path, envelope: dict[str, Any]) -> bool:
    payload = canonical_json(envelope)
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        with gzip.open(path, "rb") as f:
            existing = f.read()
        if existing != payload:
            raise RuntimeError(f"immutable snapshot name collision at {path}")
        return False
    temp = path.with_name(path.name + f".tmp.{os.getpid()}.{time.time_ns()}")
    try:
        with temp.open("xb") as raw:
            with gzip.GzipFile(fileobj=raw, mode="wb", filename="", mtime=0) as zipped:
                zipped.write(payload)
            raw.flush()
            os.fsync(raw.fileno())
        try:
            os.replace(temp, path)
        except FileExistsError:
            with gzip.open(path, "rb") as f:
                existing = f.read()
            if existing != payload:
                raise RuntimeError(f"immutable snapshot name collision at {path}")
            return False
        fsync_dir(path.parent)
        return True
    finally:
        if temp.exists():
            temp.unlink()


def repair_jsonl_tail(path: Path) -> None:
    if not path.exists():
        return
    raw = path.read_bytes()
    if not raw or raw.endswith(b"\n"):
        return
    last_newline = raw.rfind(b"\n")
    good = raw[: last_newline + 1] if last_newline >= 0 else b""
    with path.open("r+b") as f:
        f.truncate(len(good))
        f.flush()
        os.fsync(f.fileno())


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    repair_jsonl_tail(path)
    rows: list[dict[str, Any]] = []
    if not path.exists():
        return rows
    with path.open("rb") as f:
        for line_number, line in enumerate(f, 1):
            try:
                value = json.loads(line)
            except json.JSONDecodeError as exc:
                raise RuntimeError(f"invalid JSONL at {path}:{line_number}") from exc
            if not isinstance(value, dict):
                raise RuntimeError(f"non-object JSONL row at {path}:{line_number}")
            rows.append(value)
    return rows


def append_jsonl_once(path: Path, row: dict[str, Any], known_ids: set[str], id_field: str) -> bool:
    event_id = str(row[id_field])
    if event_id in known_ids:
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    line = canonical_json(row)
    fd = os.open(path, os.O_CREAT | os.O_APPEND | os.O_WRONLY, 0o600)
    try:
        view = memoryview(line)
        while view:
            written = os.write(fd, view)
            view = view[written:]
        os.fsync(fd)
    finally:
        os.close(fd)
    known_ids.add(event_id)
    return True


class ProcessLock:
    def __init__(self, path: Path) -> None:
        self.path = path
        self.file: BinaryIO | None = None

    def __enter__(self) -> "ProcessLock":
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.file = self.path.open("a+b")
        self.file.seek(0, os.SEEK_END)
        if self.file.tell() == 0:
            self.file.write(b"\0")
            self.file.flush()
        self.file.seek(0)
        try:
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(self.file.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(self.file.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            self.file.close()
            self.file = None
            raise RuntimeError("another collector process holds the output lock") from exc
        self.file.seek(0)
        self.file.truncate()
        self.file.write(f"pid={os.getpid()} started={iso_utc()}\n".encode("ascii"))
        self.file.flush()
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        if self.file is None:
            return
        try:
            if os.name == "nt":
                import msvcrt
                self.file.seek(0)
                msvcrt.locking(self.file.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                import fcntl
                fcntl.flock(self.file.fileno(), fcntl.LOCK_UN)
        finally:
            self.file.close()
            self.file = None


def report_key(row: dict[str, Any]) -> str:
    identity = [row.get("icaoId"), row.get("obsTime"), row.get("reportTime"), row.get("receiptTime"), row.get("rawOb")]
    return sha256_bytes(canonical_json(identity))


def load_existing_state(output_root: Path) -> tuple[set[str], set[str]]:
    seen_response_hashes: set[str] = set()
    first_seen_rows: dict[str, dict[str, Any]] = {}
    for path in sorted((output_root / "snapshots").glob("group-*/response_*.json.gz")):
        try:
            with gzip.open(path, "rt", encoding="utf-8") as f:
                snapshot = json.load(f)
        except (OSError, json.JSONDecodeError) as exc:
            raise RuntimeError(f"cannot read saved source snapshot {path}") from exc
        response_hash = snapshot.get("response_sha256")
        if response_hash:
            seen_response_hashes.add(response_hash)
        retrieved = snapshot.get("retrieved_at_end_utc")
        for row in snapshot.get("records", []):
            key = report_key(row)
            current = first_seen_rows.get(key)
            if current is None or retrieved < current["first_local_capture_at_utc"]:
                first_seen_rows[key] = {
                    "event_id": key,
                    "report_key_sha256": key,
                    "station_id": row.get("icaoId"),
                    "observation_time_unix": row.get("obsTime"),
                    "report_time_utc": row.get("reportTime"),
                    "source_receipt_time_utc": row.get("receiptTime"),
                    "first_local_capture_at_utc": retrieved,
                    "source_response_sha256": response_hash,
                    "record": row,
                }
    first_seen_path = output_root / "first_seen_observations.jsonl"
    first_seen_events = read_jsonl(first_seen_path)
    seen_report_keys = {str(row.get("report_key_sha256")) for row in first_seen_events}
    for key, row in sorted(first_seen_rows.items(), key=lambda item: (item[1]["first_local_capture_at_utc"], item[0])):
        append_jsonl_once(first_seen_path, row, seen_report_keys, "event_id")
    poll_path = output_root / "poll_events.jsonl"
    poll_events = read_jsonl(poll_path)
    seen_poll_ids = {str(row.get("event_id")) for row in poll_events}
    return seen_response_hashes, seen_poll_ids


def log_poll_event(path: Path, known_ids: set[str], payload: dict[str, Any]) -> None:
    append_jsonl_once(path, payload, known_ids, "event_id")


def fetch_one(group_ids: list[str], group_index: int, cycle_id: str, attempt: int, timeout: float) -> tuple[list[dict[str, Any]], dict[str, Any], bytes]:
    params = {"ids": ",".join(group_ids), "format": "json", "hours": str(HOURS_BACK)}
    url = API_URL + "?" + urllib.parse.urlencode(params)
    started_dt = utc_now()
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as response:
            body = response.read()
            status = response.status
            content_type = response.headers.get("Content-Type", "")
            retry_after = response.headers.get("Retry-After")
    except urllib.error.HTTPError as exc:
        body = exc.read()
        status = exc.code
        content_type = exc.headers.get("Content-Type", "")
        retry_after = exc.headers.get("Retry-After")
        return [], {
            "status": status,
            "content_type": content_type,
            "retry_after": retry_after,
            "error": f"HTTP {status}",
            "error_body_utf8": body.decode("utf-8", errors="replace")[:2000],
            "url": url,
            "params": params,
            "group_index": group_index,
            "query_station_ids": group_ids,
            "attempt": attempt,
            "request_started_at_utc": iso_utc(started_dt),
            "request_finished_at_utc": iso_utc(),
            "response_bytes": len(body),
            "response_sha256": sha256_bytes(body),
        }, body
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        return [], {
            "status": None,
            "content_type": None,
            "retry_after": None,
            "error": f"{type(exc).__name__}: {exc}",
            "url": url,
            "params": params,
            "group_index": group_index,
            "query_station_ids": group_ids,
            "attempt": attempt,
            "request_started_at_utc": iso_utc(started_dt),
            "request_finished_at_utc": iso_utc(),
            "response_bytes": 0,
            "response_sha256": sha256_bytes(b""),
        }, b""
    finished = utc_now()
    if status == 204 and not body:
        rows: list[dict[str, Any]] = []
    elif status != 200:
        return [], {
            "status": status,
            "content_type": content_type,
            "retry_after": retry_after,
            "error": f"unexpected HTTP status {status}",
            "error_body_utf8": body.decode("utf-8", errors="replace")[:2000],
            "url": url,
            "params": {"ids": ",".join(group_ids), "format": "json", "hours": str(HOURS_BACK)},
            "group_index": group_index,
            "query_station_ids": group_ids,
            "attempt": attempt,
            "request_started_at_utc": iso_utc(started_dt),
            "request_finished_at_utc": iso_utc(finished),
            "response_bytes": len(body),
            "response_sha256": sha256_bytes(body),
        }, body
    else:
        try:
            rows = json.loads(body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            return [], {
                "status": status,
                "content_type": content_type,
                "retry_after": retry_after,
                "error": f"invalid JSON response: {exc}",
                "url": url,
                "params": params,
                "group_index": group_index,
                "query_station_ids": group_ids,
                "attempt": attempt,
                "request_started_at_utc": iso_utc(started_dt),
                "request_finished_at_utc": iso_utc(finished),
                "response_bytes": len(body),
                "response_sha256": sha256_bytes(body),
            }, body
        if not isinstance(rows, list) or any(not isinstance(row, dict) for row in rows):
            rows = []
            error = "response JSON is not an array of objects"
        else:
            error = None
        if error is None and len(rows) > MAX_API_ROWS:
            error = f"response exceeded API result cap: {len(rows)} > {MAX_API_ROWS}"
        returned_ids = {str(row.get("icaoId")) for row in rows}
        unexpected_ids = sorted(returned_ids - set(group_ids))
        if error is None and unexpected_ids:
            error = f"response included unrequested stations: {unexpected_ids}"
        if error:
            return [], {
                "status": status,
                "content_type": content_type,
                "retry_after": retry_after,
                "error": error,
                "url": url,
                "params": params,
                "group_index": group_index,
                "query_station_ids": group_ids,
                "attempt": attempt,
                "request_started_at_utc": iso_utc(started_dt),
                "request_finished_at_utc": iso_utc(finished),
                "response_bytes": len(body),
                "response_sha256": sha256_bytes(body),
            }, body
    event = {
        "status": status,
        "content_type": content_type,
        "retry_after": retry_after,
        "error": None,
        "url": url,
        "params": params,
        "group_index": group_index,
        "query_station_ids": group_ids,
        "attempt": attempt,
        "request_started_at_utc": iso_utc(started_dt),
        "request_finished_at_utc": iso_utc(finished),
        "response_bytes": len(body),
        "response_sha256": sha256_bytes(body),
        "record_count": len(rows),
    }
    return rows, event, body


def retry_delay(event: dict[str, Any], attempt: int) -> float:
    if event.get("status") == 429:
        header = event.get("retry_after")
        try:
            return max(60.0, float(header)) if header else 60.0
        except (TypeError, ValueError):
            return 60.0
    return min(30.0, 5.0 * (2 ** max(0, attempt - 1)))


def save_snapshot(output_root: Path, group_index: int, graph_sha: str, graph_path: str, group_ids: list[str], rows: list[dict[str, Any]], body: bytes, event: dict[str, Any]) -> bool:
    response_hash = sha256_bytes(body)
    envelope = {
        "schema_version": 1,
        "source": "AviationWeather.gov Data API METAR",
        "source_endpoint": API_URL,
        "graph_path": graph_path,
        "graph_sha256": graph_sha,
        "query_station_ids": group_ids,
        "query_params": event["params"],
        "hours_back": HOURS_BACK,
        "request_started_at_utc": event["request_started_at_utc"],
        "retrieved_at_end_utc": event["request_finished_at_utc"],
        "http_status": event["status"],
        "content_type": event["content_type"],
        "response_bytes": len(body),
        "response_sha256": response_hash,
        "response_body_utf8": body.decode("utf-8", errors="replace"),
        "records": rows,
    }
    path = output_root / "snapshots" / f"group-{group_index:02d}" / f"response_{response_hash}.json.gz"
    if path.exists():
        with gzip.open(path, "rt", encoding="utf-8") as f:
            existing = json.load(f)
        if existing.get("response_sha256") != response_hash or existing.get("graph_sha256") != graph_sha or existing.get("query_station_ids") != group_ids:
            raise RuntimeError(f"immutable response identity mismatch at {path}")
        return False
    return write_gzip_immutable(path, envelope)


def log_first_seen(output_root: Path, known_report_keys: set[str], rows: list[dict[str, Any]], event: dict[str, Any]) -> int:
    path = output_root / "first_seen_observations.jsonl"
    added = 0
    for row in rows:
        key = report_key(row)
        payload = {
            "event_id": key,
            "report_key_sha256": key,
            "station_id": row.get("icaoId"),
            "observation_time_unix": row.get("obsTime"),
            "report_time_utc": row.get("reportTime"),
            "source_receipt_time_utc": row.get("receiptTime"),
            "first_local_capture_at_utc": event["request_finished_at_utc"],
            "source_response_sha256": event["response_sha256"],
            "record": row,
        }
        if append_jsonl_once(path, payload, known_report_keys, "event_id"):
            added += 1
    return added


def event_id(cycle_id: str, group_index: int, attempt: int, status: Any, response_hash: str) -> str:
    return sha256_bytes(canonical_json([cycle_id, group_index, attempt, status, response_hash]))


def collect_cycle(args: argparse.Namespace, root: Path, output_root: Path, graph: dict[str, Any], graph_sha: str, seen_response_hashes: set[str], seen_poll_ids: set[str], seen_report_keys: set[str]) -> dict[str, Any]:
    ids = graph["station_ids_for_collection"]
    groups = [ids[i:i + GROUP_SIZE] for i in range(0, len(ids), GROUP_SIZE)]
    cycle_started = iso_utc()
    cycle_epoch = int(utc_now().timestamp())
    cycle_id = str(cycle_epoch // args.interval_seconds)
    saved_snapshots = 0
    new_reports = 0
    total_rows = 0
    errors = 0
    request_count = 0
    for group_index, group_ids in enumerate(groups):
        if group_index:
            time.sleep(args.request_gap_seconds)
        success = False
        for attempt in range(1, args.max_attempts + 1):
            request_count += 1
            rows, event, body = fetch_one(group_ids, group_index, cycle_id, attempt, args.timeout_seconds)
            resp_hash = event["response_sha256"]
            eid = event_id(cycle_id, group_index, attempt, event["status"], resp_hash)
            log_poll_event(output_root / "poll_events.jsonl", seen_poll_ids, {"event_id": eid, "cycle_id": cycle_id, **event})
            if event["error"] is None:
                total_rows += len(rows)
                saved = save_snapshot(output_root, group_index, graph_sha, GRAPH_PATH.as_posix(), group_ids, rows, body, event)
                if saved:
                    saved_snapshots += 1
                    seen_response_hashes.add(resp_hash)
                # Save first receipt events even when the source payload was already snapshotted.
                new_reports += log_first_seen(output_root, seen_report_keys, rows, event)
                success = True
                break
            errors += 1
            status = event.get("status")
            retryable = status in RETRYABLE_STATUS or status is None
            if not retryable or attempt >= args.max_attempts:
                break
            delay = retry_delay(event, attempt)
            if delay >= args.interval_seconds:
                break
            time.sleep(delay)
        if not success:
            raise RuntimeError(f"METAR request failed for group {group_index}; see poll_events.jsonl")
    summary = {
        "cycle_id": cycle_id,
        "cycle_started_at_utc": cycle_started,
        "cycle_finished_at_utc": iso_utc(),
        "group_count": len(groups),
        "request_count": request_count,
        "successful_record_rows_including_overlap": total_rows,
        "new_immutable_response_snapshots": saved_snapshots,
        "new_first_seen_report_events": new_reports,
        "retryable_errors": errors,
        "graph_sha256": graph_sha,
    }
    return summary


def load_graph(root: Path, graph_path: Path) -> tuple[dict[str, Any], str]:
    resolved = (root / graph_path).resolve()
    expected = (root / GRAPH_PATH).resolve()
    if resolved != expected:
        raise RuntimeError(f"graph path must be the frozen experiment graph: {expected}")
    graph = json.loads(resolved.read_text(encoding="utf-8"))
    if graph.get("experiment_id") != "aviation_neighbor_metar_v1" or graph.get("schema_version") != 1:
        raise RuntimeError("unsupported station graph artifact")
    actual_sha = sha256_file(resolved)
    return graph, actual_sha


def main() -> int:
    parser = argparse.ArgumentParser(description="Collect bounded, resumable public METAR snapshots.")
    parser.add_argument("--graph", type=Path, default=GRAPH_PATH)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--interval-seconds", type=int, default=300)
    parser.add_argument("--duration-hours", type=float, default=None, help="Omit for a single collection cycle.")
    parser.add_argument("--request-gap-seconds", type=float, default=1.0)
    parser.add_argument("--timeout-seconds", type=float, default=30.0)
    parser.add_argument("--max-attempts", type=int, default=3)
    args = parser.parse_args()
    if args.interval_seconds < 60:
        raise SystemExit("--interval-seconds must be at least 60 to keep a low request rate")
    if args.duration_hours is not None and args.duration_hours <= 0:
        raise SystemExit("--duration-hours must be positive")
    if args.request_gap_seconds < 0 or args.timeout_seconds <= 0 or args.max_attempts < 1:
        raise SystemExit("invalid request gap, timeout, or retry count")

    root = Path(__file__).resolve().parents[2]
    graph, graph_sha = load_graph(root, args.graph)
    output_root = (root / args.output).resolve()
    output_root.mkdir(parents=True, exist_ok=True)
    script_sha = sha256_file(Path(__file__))
    with ProcessLock(output_root / ".collector.lock"):
        seen_response_hashes, seen_poll_ids = load_existing_state(output_root)
        first_seen_rows = read_jsonl(output_root / "first_seen_observations.jsonl")
        seen_report_keys = {str(row.get("report_key_sha256")) for row in first_seen_rows}
        deadline = None if args.duration_hours is None else time.monotonic() + args.duration_hours * 3600.0
        while True:
            summary = collect_cycle(args, root, output_root, graph, graph_sha, seen_response_hashes, seen_poll_ids, seen_report_keys)
            summary["collector_script_sha256"] = script_sha
            print(json.dumps(summary, sort_keys=True), flush=True)
            if deadline is None or time.monotonic() >= deadline:
                break
            pause = max(0.0, min(args.interval_seconds, deadline - time.monotonic()))
            time.sleep(pause)
            if time.monotonic() >= deadline:
                break
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, RuntimeError, ValueError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        raise SystemExit(2)
