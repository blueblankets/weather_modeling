#!/usr/bin/env python3
"""Capture one prospective receipt trace for a single NOAA HRRR HPBL field.

This is a bounded source-feasibility monitor, not a model input producer. It
records local request/receipt times and never treats them as NOAA first-public
times. Raw bytes are stored outside Git; a small append-only ledger and terminal
summary bind their identities.
"""

from __future__ import annotations

import argparse
import contextlib
import datetime as dt
import hashlib
import json
import os
import re
import shutil
import sys
import tempfile
import time
from pathlib import Path
from typing import Any, Iterator
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


ROOT = Path(__file__).resolve().parents[2]
REPORT_DIR = ROOT / "reports/research/hrrr_pblh_mixing_feasibility_v1"
RAW_ROOT = ROOT / "data/external/hrrr_pblh_mixing_feasibility_v1"
FIELD_MARKER = b"HPBL:surface:1 hour fcst"
USER_AGENT = "Researcher3-HRRR-PBLH-receipt-monitor/1.0"
MAX_INDEX_BYTES = 5_000_000
MAX_FIELD_BYTES = 10_000_000
PARSER_VERSION = "hrrr_hpbl_idx_v1"


def iso_utc(value: dt.datetime | None = None) -> str:
    value = value or dt.datetime.now(dt.timezone.utc)
    if value.tzinfo is None:
        raise ValueError("timestamp must be timezone-aware")
    return value.astimezone(dt.timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def parse_cycle(raw: str) -> dt.datetime:
    if not re.fullmatch(r"\d{10}", raw):
        raise ValueError("cycle must be UTC YYYYMMDDHH")
    cycle = dt.datetime.strptime(raw, "%Y%m%d%H").replace(tzinfo=dt.timezone.utc)
    return cycle


def source_urls(cycle: dt.datetime) -> tuple[str, str]:
    cycle = cycle.astimezone(dt.timezone.utc)
    basename = f"hrrr.t{cycle:%H}z.wrfsfcf01.grib2"
    root = f"https://noaa-hrrr-bdp-pds.s3.amazonaws.com/hrrr.{cycle:%Y%m%d}/conus/{basename}"
    return root + ".idx", root


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def parse_hpbl_index(body: bytes, cycle: dt.datetime) -> dict[str, Any]:
    lines = body.splitlines()
    positions = [index for index, line in enumerate(lines) if FIELD_MARKER in line]
    if len(positions) != 1:
        raise ValueError(f"expected one HPBL index line, found {len(positions)}")
    position = positions[0]
    fields = lines[position].split(b":")
    expected_date = cycle.astimezone(dt.timezone.utc).strftime("%Y%m%d%H").encode("ascii")
    if len(fields) < 6 or fields[2] != b"d=" + expected_date:
        raise ValueError("HPBL index cycle identity mismatch")
    if fields[3] != b"HPBL" or fields[4] != b"surface" or fields[5] != b"1 hour fcst":
        raise ValueError("HPBL index field identity mismatch")
    if position + 1 >= len(lines):
        raise ValueError("HPBL index line has no following byte offset")
    next_fields = lines[position + 1].split(b":")
    if len(next_fields) < 2:
        raise ValueError("following index line has no byte offset")
    start = int(fields[1])
    next_start = int(next_fields[1])
    if start < 0 or next_start <= start:
        raise ValueError("HPBL index offsets are not increasing")
    size = next_start - start
    if size > MAX_FIELD_BYTES:
        raise ValueError(f"indexed HPBL field exceeds safety limit: {size} bytes")
    return {
        "line_number": int(fields[0]),
        "index_line": lines[position].decode("utf-8", "replace"),
        "range_start": start,
        "range_end_inclusive": next_start - 1,
        "range_bytes": size,
    }


def validate_range_response(status: int, content_range: str | None, body: bytes, start: int, end: int) -> None:
    if status != 206:
        raise ValueError(f"range request returned HTTP {status}, expected 206")
    match = re.fullmatch(r"bytes (\d+)-(\d+)/(\d+)", (content_range or "").strip())
    if not match:
        raise ValueError("missing or malformed Content-Range")
    got_start, got_end, total = map(int, match.groups())
    if (got_start, got_end) != (start, end) or total <= end:
        raise ValueError("Content-Range does not match the indexed HPBL range")
    if len(body) != end - start + 1:
        raise ValueError("range body length does not match indexed byte range")
    if not body.startswith(b"GRIB") or not body.endswith(b"7777"):
        raise ValueError("range does not have GRIB message framing")


def atomic_json(path: Path, value: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    encoded = (json.dumps(value, sort_keys=True, indent=2) + "\n").encode("utf-8")
    with tempfile.NamedTemporaryFile(mode="wb", dir=path.parent, prefix=path.name + ".", suffix=".tmp", delete=False) as stream:
        temporary = Path(stream.name)
        stream.write(encoded)
        stream.flush()
        os.fsync(stream.fileno())
    temporary.replace(path)


def atomic_verified_payload(path: Path, body: bytes, expected_sha256: str) -> str:
    if sha256_bytes(body) != expected_sha256:
        raise ValueError("payload bytes do not match expected SHA-256")
    if path.exists():
        if path.stat().st_size != len(body) or sha256_file(path) != expected_sha256:
            raise ValueError("existing payload conflicts with the verified source identity")
        return "already_verified"
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="wb", dir=path.parent, prefix=path.name + ".", suffix=".tmp", delete=False) as stream:
        temporary = Path(stream.name)
        stream.write(body)
        stream.flush()
        os.fsync(stream.fileno())
    if temporary.stat().st_size != len(body) or sha256_file(temporary) != expected_sha256:
        raise ValueError("temporary payload failed size/hash verification")
    temporary.replace(path)
    return "saved"


@contextlib.contextmanager
def exclusive_lock(path: Path) -> Iterator[None]:
    """Hold an OS lock that is released automatically if the process exits."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a+b") as stream:
        stream.seek(0, os.SEEK_END)
        if stream.tell() == 0:
            stream.write(b"0")
            stream.flush()
        stream.seek(0)
        if os.name == "nt":
            import msvcrt

            try:
                msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
            except OSError as error:
                raise RuntimeError("another monitor holds the capture lock") from error
            def unlock() -> None:
                stream.seek(0)
                msvcrt.locking(stream.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            import fcntl

            try:
                fcntl.flock(stream.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError as error:
                raise RuntimeError("another monitor holds the capture lock") from error
            unlock = lambda: fcntl.flock(stream.fileno(), fcntl.LOCK_UN)
        try:
            stream.seek(0)
            stream.truncate()
            stream.write(f"pid={os.getpid()}\n".encode("ascii"))
            stream.flush()
            os.fsync(stream.fileno())
            yield
        finally:
            unlock()


def append_event(ledger_path: Path, event: dict[str, Any]) -> None:
    ledger_path.parent.mkdir(parents=True, exist_ok=True)
    with ledger_path.open("a", encoding="utf-8", newline="\n") as stream:
        stream.write(json.dumps(event, sort_keys=True, separators=(",", ":")) + "\n")
        stream.flush()
        os.fsync(stream.fileno())


def fetch(url: str, byte_range: tuple[int, int] | None = None) -> dict[str, Any]:
    headers = {"User-Agent": USER_AGENT, "Accept-Encoding": "identity"}
    if byte_range is not None:
        headers["Range"] = f"bytes={byte_range[0]}-{byte_range[1]}"
    request = Request(url, headers=headers)
    started = iso_utc()
    try:
        with urlopen(request, timeout=30) as response:
            status = response.status
            response_headers = response.headers
            expected = byte_range[1] - byte_range[0] + 1 if byte_range else MAX_INDEX_BYTES
            read_limit = min(expected, MAX_FIELD_BYTES) if byte_range else MAX_INDEX_BYTES
            body = response.read(read_limit + 1)
            completed = iso_utc()
            if len(body) > read_limit:
                return {"started_utc": started, "completed_utc": completed, "status": status, "headers": dict(response_headers.items()), "body": b"", "body_bytes_received": len(body), "error": "response exceeded bounded read size"}
            return {"started_utc": started, "completed_utc": completed, "status": status, "headers": dict(response_headers.items()), "body": body, "body_bytes_received": len(body), "error": None}
    except HTTPError as error:
        completed = iso_utc()
        try:
            response_headers = dict(error.headers.items()) if error.headers else {}
        finally:
            error.close()
        return {"started_utc": started, "completed_utc": completed, "status": error.code, "headers": response_headers, "body": b"", "body_bytes_received": 0, "error": f"HTTP {error.code}"}
    except (URLError, TimeoutError, OSError) as error:
        return {"started_utc": started, "completed_utc": iso_utc(), "status": None, "headers": {}, "body": b"", "body_bytes_received": 0, "error": f"{type(error).__name__}: {error}"}


def source_metadata(headers: dict[str, str]) -> dict[str, str]:
    keep = {"date", "etag", "last-modified", "content-length", "content-range", "accept-ranges", "x-amz-request-id", "x-amz-id-2"}
    return {key.lower(): value for key, value in headers.items() if key.lower() in keep}


def sha256_path(path: Path | None) -> str | None:
    return sha256_file(path) if path is not None and path.exists() else None


def read_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def read_ledger_events(ledger_path: Path) -> list[dict[str, Any]]:
    if not ledger_path.exists():
        return []
    events: list[dict[str, Any]] = []
    lines = ledger_path.read_text(encoding="utf-8").splitlines()
    for line_number, line in enumerate(lines, start=1):
        if not line.strip():
            continue
        try:
            event = json.loads(line)
        except json.JSONDecodeError as error:
            raise ValueError(f"receipt ledger has invalid JSON on line {line_number}") from error
        if not isinstance(event, dict):
            raise ValueError(f"receipt ledger line {line_number} is not an object")
        events.append(event)
    return events


def next_request_after_from_ledger(
    ledger_path: Path, cycle_start: float, poll_seconds: int
) -> float:
    """Rebuild the next poll deadline from the last durable request event."""
    if poll_seconds < 1:
        raise ValueError("poll interval must be positive")
    request_events = []
    for event in read_ledger_events(ledger_path):
        if event.get("event") in {"index_check", "payload_get"}:
            request_events.append(event)
    if not request_events:
        return cycle_start

    transient_failures = 0
    for event in request_events:
        status = event.get("http_status")
        transient = status is None or status in {408, 429, 500, 502, 503, 504}
        invalid_range = (
            event.get("event") == "payload_get"
            and status == 206
            and event.get("status") == "retryable_failure"
        )
        if invalid_range:
            transient = True
        transient_failures = transient_failures + 1 if transient else 0

    last = request_events[-1]
    try:
        started = dt.datetime.fromisoformat(str(last["request_started_utc"]).replace("Z", "+00:00"))
        completed = dt.datetime.fromisoformat(
            str(last["request_completed_utc"]).replace("Z", "+00:00")
        )
    except (KeyError, TypeError, ValueError) as error:
        raise ValueError("last receipt-ledger request has invalid timestamps") from error
    if started.tzinfo is None or completed.tzinfo is None:
        raise ValueError("last receipt-ledger timestamps must include a timezone")
    started_ts = started.astimezone(dt.timezone.utc).timestamp()
    completed_ts = completed.astimezone(dt.timezone.utc).timestamp()
    backoff = (
        min(poll_seconds * (2 ** max(0, transient_failures - 1)), 300)
        if transient_failures
        else poll_seconds
    )
    return max(cycle_start, started_ts + backoff, completed_ts)


def validate_paths(capture_dir: Path, ledger_path: Path, summary_path: Path) -> None:
    capture_dir = capture_dir.resolve()
    ledger_path = ledger_path.resolve()
    summary_path = summary_path.resolve()
    if not capture_dir.is_relative_to(RAW_ROOT.resolve()):
        raise ValueError("capture directory must remain under data/external/hrrr_pblh_mixing_feasibility_v1")
    if not ledger_path.is_relative_to(REPORT_DIR.resolve()) or not summary_path.is_relative_to(REPORT_DIR.resolve()):
        raise ValueError("ledger and summary must remain under the task report directory")


def terminal_summary(run: dict[str, Any], state: dict[str, Any], ledger_path: Path, capture_dir: Path) -> dict[str, Any]:
    events = []
    if ledger_path.exists():
        for line in ledger_path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                events.append(json.loads(line))
    index_events = [event for event in events if event.get("event") == "index_check" and event.get("status") == "accepted_index"]
    payload = capture_dir / "hpbl.grib2"
    return {
        "schema_version": 1,
        "status": state["status"],
        "cycle_utc": run["cycle_utc"],
        "valid_time_utc": run["valid_time_utc"],
        "index_url": run["index_url"],
        "field_url": run["field_url"],
        "field": "HPBL:surface:1 hour fcst",
        "parser_version": PARSER_VERSION,
        "collector_sha256": run["collector_sha256"],
        "poll_count": state.get("poll_count", 0),
        "first_observed_index_200_utc": index_events[0]["request_completed_utc"] if index_events else None,
        "index_http_200_poll_count": len(index_events),
        "index_sha256": state.get("index_sha256"),
        "hpbl_index_line": state.get("hpbl_index_line"),
        "range_start": state.get("range_start"),
        "range_end_inclusive": state.get("range_end_inclusive"),
        "range_bytes": state.get("range_bytes"),
        "payload_received_utc": state.get("payload_received_utc"),
        "payload_sha256": state.get("payload_sha256") if payload.exists() else None,
        "payload_path_outside_git": str(payload),
        "payload_grib_framing_valid": state.get("payload_grib_framing_valid"),
        "ledger_sha256": sha256_path(ledger_path),
        "run_manifest_sha256": sha256_path(capture_dir / "run.json"),
        "interpretation": "Local request completion bounds this monitor's receipt only; it is not proof of NOAA first-public availability or C1+B acceptance.",
        "events": len(events),
    }


def finish(status: str, run: dict[str, Any], state: dict[str, Any], capture_dir: Path, ledger_path: Path, summary_path: Path, detail: str | None = None) -> dict[str, Any]:
    state["status"] = status
    state["terminal_detail"] = detail
    state["finished_utc"] = iso_utc()
    atomic_json(capture_dir / "state.json", state)
    complete = {"status": status, "finished_utc": state["finished_utc"], "detail": detail}
    atomic_json(capture_dir / "complete.json", complete)
    summary = terminal_summary(run, state, ledger_path, capture_dir)
    atomic_json(summary_path, summary)
    return summary


def run_monitor(cycle_raw: str, capture_dir: Path, ledger_path: Path, summary_path: Path, poll_seconds: int, max_minutes: int, resume: bool) -> dict[str, Any]:
    cycle = parse_cycle(cycle_raw)
    index_url, field_url = source_urls(cycle)
    capture_dir = capture_dir.resolve()
    ledger_path = ledger_path.resolve()
    summary_path = summary_path.resolve()
    validate_paths(capture_dir, ledger_path, summary_path)
    capture_dir.mkdir(parents=True, exist_ok=True)
    lock_path = capture_dir / ".collector.lock"
    run_path = capture_dir / "run.json"
    state_path = capture_dir / "state.json"
    payload_path = capture_dir / "hpbl.grib2"

    with exclusive_lock(lock_path):
        if run_path.exists():
            if not resume:
                raise ValueError("capture exists; use --resume to continue its fixed cycle/deadline")
            run = read_json(run_path)
            if run.get("cycle_utc") != iso_utc(cycle) or run.get("index_url") != index_url or run.get("field_url") != field_url:
                raise ValueError("resume parameters do not match the captured cycle/source identity")
            if ledger_path != Path(run["ledger_path"]).resolve() or summary_path != Path(run["summary_path"]).resolve():
                raise ValueError("resume ledger/summary paths do not match the original capture")
            if run.get("poll_interval_seconds") != poll_seconds or run.get("max_minutes") != max_minutes:
                raise ValueError("resume polling window differs from the original fixed capture plan")
            if run.get("collector_sha256") != sha256_file(Path(__file__)):
                raise ValueError("collector code hash differs from the original capture plan")
        else:
            if resume:
                raise ValueError("--resume requested but run.json is missing")
            if ledger_path.exists() or summary_path.exists():
                raise ValueError("ledger or summary already exists without a capture manifest")
            unexpected = [item.name for item in capture_dir.iterdir() if item.name != ".collector.lock"]
            if unexpected:
                raise ValueError(f"capture directory has pre-existing artifacts without run.json: {unexpected}")
            free_bytes = shutil.disk_usage(capture_dir).free
            now = dt.datetime.now(dt.timezone.utc)
            if cycle > now + dt.timedelta(hours=24):
                raise ValueError("cycle is more than 24 hours in the future")
            run = {
                "schema_version": 1,
                "cycle_utc": iso_utc(cycle),
                "valid_time_utc": iso_utc(cycle + dt.timedelta(hours=1)),
                "index_url": index_url,
                "field_url": field_url,
                "field": "HPBL:surface:1 hour fcst",
                "lead": "f01",
                "poll_interval_seconds": poll_seconds,
                "max_minutes": max_minutes,
                "deadline_utc": iso_utc(cycle + dt.timedelta(minutes=max_minutes)),
                "capture_started_utc": iso_utc(now),
                "available_disk_bytes_at_start": free_bytes,
                "estimated_payload_limit_bytes": MAX_FIELD_BYTES,
                "collector_sha256": sha256_file(Path(__file__)),
                "ledger_path": str(ledger_path),
                "summary_path": str(summary_path),
                "first_public_time_claimed": False,
            }
            atomic_json(run_path, run)
            state = {"status": "monitoring_index", "poll_count": 0, "index_sha256": None}
            atomic_json(state_path, state)
        if state_path.exists():
            state = read_json(state_path)
        else:
            state = {"status": "monitoring_index", "poll_count": 0, "index_sha256": None}
        if state.get("status") in {"accepted", "not_observed_by_deadline", "terminal_failure"}:
            if not ledger_path.exists():
                raise ValueError("terminal capture ledger is missing; preserving state for manual audit")
            if state.get("status") == "accepted":
                if not payload_path.exists() or sha256_file(payload_path) != state.get("payload_sha256"):
                    raise ValueError("accepted capture payload is absent or corrupt; preserving existing capture")
            complete_path = capture_dir / "complete.json"
            if complete_path.exists() and read_json(complete_path).get("status") != state.get("status"):
                raise ValueError("complete marker conflicts with terminal state; preserve for manual audit")
            if not complete_path.exists():
                atomic_json(complete_path, {"status": state["status"], "finished_utc": state.get("finished_utc"), "detail": state.get("terminal_detail")})
            current_summary = terminal_summary(run, state, ledger_path, capture_dir)
            if summary_path.exists():
                existing_summary = read_json(summary_path)
                if existing_summary.get("ledger_sha256") != current_summary.get("ledger_sha256"):
                    raise ValueError("terminal summary no longer matches the append-only ledger")
                return existing_summary
            atomic_json(summary_path, current_summary)
            return current_summary
        if (capture_dir / "complete.json").exists():
            raise ValueError("terminal marker conflicts with nonterminal state; preserve for manual audit")

        cycle_start = cycle.timestamp()
        deadline = dt.datetime.fromisoformat(run["deadline_utc"].replace("Z", "+00:00")).timestamp()
        next_request_after = (
            next_request_after_from_ledger(ledger_path, cycle_start, poll_seconds)
            if resume
            else cycle_start
        )
        if state.get("index_record"):
            state["status"] = "payload_pending"

        while time.time() < deadline:
            now = time.time()
            wait_seconds = max(next_request_after - now, cycle_start - now, 0)
            if wait_seconds > 0:
                time.sleep(min(wait_seconds, 5))
                continue
            poll_started = time.time()
            state["poll_count"] = int(state.get("poll_count", 0)) + 1

            if not state.get("index_record"):
                response = fetch(index_url)
                if response["status"] == 200 and not response["error"]:
                    index_status = "accepted_index"
                elif response["status"] in {None, 404, 408, 429, 500, 502, 503, 504}:
                    index_status = "retryable_failure"
                else:
                    index_status = "terminal_failure"
                event = {
                    "event": "index_check",
                    "poll_number": state["poll_count"],
                    "url": index_url,
                    "request_started_utc": response["started_utc"],
                    "request_completed_utc": response["completed_utc"],
                    "http_status": response["status"],
                    "body_bytes": response["body_bytes_received"],
                    "index_sha256": sha256_bytes(response["body"]) if response["body"] else None,
                    "response_metadata": source_metadata(response["headers"]),
                    "status": index_status,
                    "error": response["error"],
                }
                append_event(ledger_path, event)
                if response["status"] == 200 and response["error"]:
                    return finish("terminal_failure", run, state, capture_dir, ledger_path, summary_path, response["error"])
                if response["status"] is not None and 400 <= response["status"] < 500 and response["status"] not in {404, 408, 429}:
                    return finish("terminal_failure", run, state, capture_dir, ledger_path, summary_path, response["error"])
                if response["status"] == 200 and not response["error"]:
                    try:
                        record = parse_hpbl_index(response["body"], cycle)
                    except (ValueError, IndexError) as error:
                        atomic_verified_payload(capture_dir / "index.idx", response["body"], sha256_bytes(response["body"]))
                        return finish("terminal_failure", run, state, capture_dir, ledger_path, summary_path, f"index_parse: {error}")
                    index_path = capture_dir / "index.idx"
                    atomic_verified_payload(index_path, response["body"], sha256_bytes(response["body"]))
                    state.update({"index_record": record, "index_sha256": sha256_bytes(response["body"]), "hpbl_index_line": record["index_line"], "range_start": record["range_start"], "range_end_inclusive": record["range_end_inclusive"], "range_bytes": record["range_bytes"], "status": "payload_pending"})
                    state["consecutive_transient_failures"] = 0
                    atomic_json(state_path, state)
                elif response["status"] is None or response["status"] in {408, 429, 500, 502, 503, 504}:
                    state["consecutive_transient_failures"] = int(state.get("consecutive_transient_failures", 0)) + 1
                else:
                    state["consecutive_transient_failures"] = 0
            else:
                record = state["index_record"]
                byte_range = (int(record["range_start"]), int(record["range_end_inclusive"]))
                response = fetch(field_url, byte_range)
                range_status = "accepted_payload"
                error_detail = response["error"]
                if response["status"] == 206 and not response["error"]:
                    try:
                        content_range = next((value for key, value in response["headers"].items() if key.lower() == "content-range"), None)
                        validate_range_response(206, content_range, response["body"], *byte_range)
                        payload_sha = sha256_bytes(response["body"])
                        atomic_verified_payload(payload_path, response["body"], payload_sha)
                        state.update({"status": "accepted", "payload_sha256": payload_sha, "payload_received_utc": response["completed_utc"], "payload_grib_framing_valid": True})
                        append_event(ledger_path, {"event": "payload_get", "request_started_utc": response["started_utc"], "request_completed_utc": response["completed_utc"], "url": field_url, "range_start": byte_range[0], "range_end_inclusive": byte_range[1], "http_status": 206, "content_range": content_range, "response_metadata": source_metadata(response["headers"]), "body_bytes": len(response["body"]), "payload_sha256": payload_sha, "status": "accepted_payload"})
                        atomic_json(state_path, state)
                        return finish("accepted", run, state, capture_dir, ledger_path, summary_path)
                    except ValueError as error:
                        range_status = "retryable_failure"
                        error_detail = str(error)
                elif response["status"] in {400, 401, 403, 404}:
                    range_status = "retryable_failure" if response["status"] == 404 else "terminal_failure"
                else:
                    range_status = "retryable_failure"
                append_event(ledger_path, {"event": "payload_get", "request_started_utc": response["started_utc"], "request_completed_utc": response["completed_utc"], "url": field_url, "range_start": byte_range[0], "range_end_inclusive": byte_range[1], "http_status": response["status"], "response_metadata": source_metadata(response["headers"]), "body_bytes": response["body_bytes_received"], "status": range_status, "error": error_detail})
                if response["status"] is None or response["status"] in {408, 429, 500, 502, 503, 504} or (response["status"] == 206 and range_status == "retryable_failure"):
                    state["consecutive_transient_failures"] = int(state.get("consecutive_transient_failures", 0)) + 1
                else:
                    state["consecutive_transient_failures"] = 0
                if range_status == "terminal_failure":
                    return finish("terminal_failure", run, state, capture_dir, ledger_path, summary_path, error_detail)

            atomic_json(state_path, state)
            failures = int(state.get("consecutive_transient_failures", 0))
            backoff = min(poll_seconds * (2 ** max(0, failures - 1)), 300) if failures else poll_seconds
            next_request_after = max(poll_started + backoff, time.time())

        detail = "HPBL index was present, but its byte range was not accepted before the fixed deadline." if state.get("index_record") else "No matching HPBL index was observed before the fixed deadline."
        return finish("not_observed_by_deadline", run, state, capture_dir, ledger_path, summary_path, detail)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cycle-utc", required=True, help="UTC cycle in YYYYMMDDHH form")
    parser.add_argument("--capture-dir", type=Path, required=True, help="raw run state and payload under data/external")
    parser.add_argument("--ledger-path", type=Path, required=True, help="append-only request ledger under the task report directory")
    parser.add_argument("--summary-path", type=Path, required=True, help="terminal summary under the task report directory")
    parser.add_argument("--poll-seconds", type=int, default=60)
    parser.add_argument("--max-minutes", type=int, default=120)
    parser.add_argument("--resume", action="store_true")
    args = parser.parse_args()
    if args.poll_seconds < 60:
        parser.error("poll interval must be at least 60 seconds")
    if not 1 <= args.max_minutes <= 240:
        parser.error("max monitor window must be 1-240 minutes")
    try:
        summary = run_monitor(args.cycle_utc, args.capture_dir, args.ledger_path, args.summary_path, args.poll_seconds, args.max_minutes, args.resume)
    except (OSError, ValueError, RuntimeError, json.JSONDecodeError) as error:
        print(json.dumps({"status": "error", "error": str(error)}, sort_keys=True), file=sys.stderr)
        return 2
    print(json.dumps(summary, sort_keys=True))
    return 0 if summary["status"] in {"accepted", "not_observed_by_deadline"} else 2


if __name__ == "__main__":
    raise SystemExit(main())
