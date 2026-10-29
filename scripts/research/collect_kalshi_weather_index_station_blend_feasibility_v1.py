#!/usr/bin/env python3
"""Capture Kalshi public Weather Index source evidence without scoring it."""

from __future__ import annotations

import argparse
import contextlib
import datetime as dt
import hashlib
import json
import os
import signal
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from collections import Counter
from pathlib import Path
from typing import Any, Callable


UTC = dt.timezone.utc
SCRIPT_VERSION = "1.0.0"
SAFE_RESPONSE_HEADERS = {
    "age",
    "cache-control",
    "content-length",
    "content-type",
    "date",
    "etag",
    "expires",
    "last-modified",
    "server",
    "via",
    "x-request-id",
}


class CollectorError(RuntimeError):
    """Raised when a capture cannot safely continue."""


class ObjectCorruptionError(CollectorError):
    """Raised when an object stored under a hash does not match that hash."""


def utc_now() -> dt.datetime:
    return dt.datetime.now(UTC)


def iso_utc(value: dt.datetime | None = None) -> str:
    current = value or utc_now()
    return current.astimezone(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def parse_utc(value: str) -> dt.datetime:
    parsed = dt.datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        raise ValueError(f"Timestamp must include a timezone: {value}")
    return parsed.astimezone(UTC)


def canonical_json_bytes(value: Any) -> bytes:
    return (json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False) + "\n").encode(
        "utf-8"
    )


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def atomic_write(path: Path, content: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    temporary = Path(temporary_name)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
        with path.open("rb+") as handle:
            handle.flush()
            os.fsync(handle.fileno())
    finally:
        with contextlib.suppress(FileNotFoundError):
            temporary.unlink()


def append_jsonl(path: Path, record: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    line = canonical_json_bytes(record)
    with path.open("ab", buffering=0) as handle:
        written = handle.write(line)
        if written != len(line):
            raise OSError(f"Short append to event ledger: wrote {written} of {len(line)} bytes")
        os.fsync(handle.fileno())


def load_config(path: Path) -> tuple[dict[str, Any], bytes, str]:
    raw = path.read_bytes()
    config = json.loads(raw)
    required = {
        "experiment_id",
        "source_base_url",
        "cities",
        "capture_start_utc",
        "capture_stop_utc",
        "poll_interval_seconds",
        "overlap_seconds",
        "calibration_interval_seconds",
        "max_stored_bytes",
        "max_response_bytes",
        "request_timeout_seconds",
        "retry_attempts",
        "retry_backoff_seconds",
    }
    missing = required.difference(config)
    if missing:
        raise ValueError(f"Config is missing fields: {sorted(missing)}")
    if not isinstance(config["cities"], list) or not config["cities"]:
        raise ValueError("Config must contain at least one city")
    if len(set(config["cities"])) != len(config["cities"]):
        raise ValueError("City identifiers must be unique")
    if int(config["poll_interval_seconds"]) < 1 or int(config["overlap_seconds"]) < 1:
        raise ValueError("Polling interval and overlap must be positive")
    if int(config["retry_attempts"]) < 1:
        raise ValueError("retry_attempts must be positive")
    start = parse_utc(config["capture_start_utc"])
    stop = parse_utc(config["capture_stop_utc"])
    if stop <= start:
        raise ValueError("capture_stop_utc must be after capture_start_utc")
    return config, raw, sha256_bytes(raw)


def validate_payload(payload: Any, city: str, kind: str) -> dict[str, Any]:
    if not isinstance(payload, dict):
        raise ValueError("Top-level JSON must be an object")
    if payload.get("city") != city:
        raise ValueError(f"Response city does not match request: {payload.get('city')!r}")
    if kind == "index":
        points = payload.get("timeseries")
        if not isinstance(points, list):
            raise ValueError("Index response is missing a timeseries array")
        status_counts: Counter[str] = Counter()
        station_ids: set[str] = set()
        station_code_values: set[str] = set()
        station_rows = 0
        point_field_counts: Counter[str] = Counter()
        station_field_counts: Counter[str] = Counter()
        for point in points:
            if not isinstance(point, dict) or "t" not in point or "status" not in point:
                raise ValueError("Every index point must contain t and status")
            status = point.get("status")
            status_counts[str(status) if status is not None else "<null>"] += 1
            for field in ("v", "contributors", "receipt_basis", "stations"):
                if field in point and point[field] is not None:
                    point_field_counts[field] += 1
            members = point.get("stations")
            if members is None:
                continue
            if not isinstance(members, list):
                raise ValueError("Point stations must be an array or null")
            for station in members:
                if not isinstance(station, dict):
                    raise ValueError("Station member must be an object")
                station_rows += 1
                station_id = station.get("station_id")
                if station_id is not None:
                    station_ids.add(str(station_id))
                code_value = station.get("code")
                if code_value is not None:
                    station_code_values.add(str(code_value))
                for field in (
                    "station_id",
                    "code",
                    "source",
                    "temp_f",
                    "obs_time_ms",
                    "received_at_ms",
                    "primary_code",
                ):
                    if field in station and station[field] is not None:
                        station_field_counts[field] += 1
        return {
            "config_version": payload.get("config_version"),
            "point_count": len(points),
            "status_counts": dict(sorted(status_counts.items())),
            "point_non_null_counts": dict(sorted(point_field_counts.items())),
            "station_row_count": station_rows,
            "station_ids": sorted(station_ids),
            "station_code_values": sorted(station_code_values),
            "station_non_null_counts": dict(sorted(station_field_counts.items())),
        }
    if kind == "calibration":
        calibrations = payload.get("calibrations")
        if not isinstance(calibrations, list):
            raise ValueError("Calibration response is missing a calibrations array")
        versions: list[str] = []
        station_ids: set[str] = set()
        for item in calibrations:
            if not isinstance(item, dict):
                raise ValueError("Calibration record must be an object")
            version = item.get("config_version")
            if version is not None:
                versions.append(str(version))
            stations = item.get("stations")
            if stations is not None and not isinstance(stations, list):
                raise ValueError("Calibration stations must be an array or null")
            for station in stations or []:
                if not isinstance(station, dict):
                    raise ValueError("Calibration station must be an object")
                if station.get("station_id") is not None:
                    station_ids.add(str(station["station_id"]))
        return {
            "calibration_count": len(calibrations),
            "config_versions": versions,
            "station_ids": sorted(station_ids),
        }
    raise ValueError(f"Unsupported response kind: {kind}")


def safe_headers(headers: Any) -> dict[str, str]:
    result: dict[str, str] = {}
    for name, value in headers.items():
        lowered = str(name).lower()
        if lowered in SAFE_RESPONSE_HEADERS:
            result[lowered] = str(value)
    return dict(sorted(result.items()))


def status_from_exception(exc: BaseException) -> tuple[str, int | None, str]:
    if isinstance(exc, urllib.error.HTTPError):
        code = int(exc.code)
        if code == 408 or code == 429 or code >= 500:
            return "retryable", code, f"http_{code}"
        return "terminal_failure", code, f"http_{code}"
    if isinstance(exc, (TimeoutError, urllib.error.URLError, ConnectionError, OSError)):
        return "retryable", None, type(exc).__name__
    return "terminal_failure", None, type(exc).__name__


class CollectorLock:
    """Cross-platform exclusive lock held for the complete collector session."""

    def __init__(self, path: Path):
        self.path = path
        self.handle: Any = None

    def __enter__(self) -> "CollectorLock":
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.handle = self.path.open("a+b")
        self.handle.seek(0, os.SEEK_END)
        if self.handle.tell() == 0:
            self.handle.write(b"\0")
            self.handle.flush()
        self.handle.seek(0)
        try:
            if os.name == "nt":
                import msvcrt

                msvcrt.locking(self.handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(self.handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            self.handle.close()
            self.handle = None
            raise CollectorError(f"Another collector holds {self.path}") from exc
        self.handle.seek(0)
        self.handle.truncate()
        self.handle.write(f"pid={os.getpid()} started_at_utc={iso_utc()}\n".encode("ascii"))
        self.handle.flush()
        os.fsync(self.handle.fileno())
        return self

    def __exit__(self, *_: Any) -> None:
        if self.handle is None:
            return
        try:
            if os.name == "nt":
                import msvcrt

                self.handle.seek(0)
                msvcrt.locking(self.handle.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                import fcntl

                fcntl.flock(self.handle.fileno(), fcntl.LOCK_UN)
        finally:
            self.handle.close()
            self.handle = None


class WeatherIndexCollector:
    def __init__(
        self,
        config: dict[str, Any],
        config_sha256: str,
        output_dir: Path,
        opener: Callable[..., Any] | None = None,
        sleeper: Callable[[float], None] = time.sleep,
    ):
        self.config = config
        self.config_sha256 = config_sha256
        self.output_dir = output_dir
        self.ledger_path = output_dir / "events.jsonl"
        self.manifest_path = output_dir / "manifest.json"
        self.opener = opener or urllib.request.urlopen
        self.sleeper = sleeper
        self.producer_sha256 = sha256_bytes(Path(__file__).read_bytes())
        self.stopping = False
        self.manifest: dict[str, Any] = {}
        self.known_object_sizes: dict[str, int] = {}
        self.last_calibration: dict[str, dt.datetime] = {}
        self.cycle_count = 0
        self.terminal_reason: str | None = None

    def _object_path(self, kind: str, city: str, digest: str) -> Path:
        return self.output_dir / "objects" / kind / city / digest[:2] / f"{digest}.json"

    def _stored_bytes(self) -> int:
        return sum(self.known_object_sizes.values())

    def _store_raw(self, kind: str, city: str, raw: bytes) -> tuple[str, str, bool]:
        digest = sha256_bytes(raw)
        path = self._object_path(kind, city, digest)
        relative = path.relative_to(self.output_dir).as_posix()
        if path.exists():
            existing = path.read_bytes()
            if sha256_bytes(existing) != digest or existing != raw:
                raise ObjectCorruptionError(f"Stored object does not match SHA-256 path: {relative}")
            self.known_object_sizes.setdefault(relative, len(existing))
            return digest, relative, False
        limit = int(self.config["max_stored_bytes"])
        if self._stored_bytes() + len(raw) > limit:
            raise CollectorError(f"Storage cap would be exceeded by object {relative}")
        atomic_write(path, raw)
        stored = path.read_bytes()
        if stored != raw or sha256_bytes(stored) != digest:
            raise ObjectCorruptionError(f"Newly stored object failed verification: {relative}")
        self.known_object_sizes[relative] = len(stored)
        return digest, relative, True

    def _read_existing_ledger(self) -> None:
        if not self.ledger_path.exists():
            return
        data = self.ledger_path.read_bytes()
        last_newline = data.rfind(b"\n")
        complete = data[: last_newline + 1] if last_newline >= 0 else b""
        tail = data[last_newline + 1 :] if last_newline >= 0 else data
        if tail:
            try:
                tail_record = json.loads(tail)
                if not isinstance(tail_record, dict):
                    raise ValueError("Ledger tail is not an object")
                with self.ledger_path.open("ab", buffering=0) as handle:
                    handle.write(b"\n")
                    os.fsync(handle.fileno())
                complete += tail + b"\n"
            except (json.JSONDecodeError, UnicodeDecodeError, ValueError):
                quarantine = self.output_dir / "quarantine" / f"events-tail-{int(time.time())}.bin"
                atomic_write(quarantine, tail)
                with self.ledger_path.open("r+b") as handle:
                    handle.truncate(len(complete))
                    handle.flush()
                    os.fsync(handle.fileno())
                append_jsonl(
                    self.ledger_path,
                    {
                        "event_type": "ledger_recovery",
                        "at_utc": iso_utc(),
                        "status": "recovered",
                        "quarantined_tail": quarantine.relative_to(self.output_dir).as_posix(),
                        "quarantined_bytes": len(tail),
                    },
                )
        parsed_records: list[dict[str, Any]] = []
        for line_number, line in enumerate(complete.splitlines(), start=1):
            if not line.strip():
                continue
            try:
                record = json.loads(line)
            except (json.JSONDecodeError, UnicodeDecodeError) as exc:
                raise CollectorError(f"Invalid ledger event at line {line_number}") from exc
            parsed_records.append(record)
            if record.get("status") == "accepted" and record.get("raw_object_path"):
                relative = str(record["raw_object_path"])
                path = self.output_dir / Path(relative)
                if not path.is_file():
                    raise ObjectCorruptionError(f"Ledger object is missing: {relative}")
                raw = path.read_bytes()
                expected = record.get("sha256")
                if sha256_bytes(raw) != expected or len(raw) != record.get("bytes"):
                    raise ObjectCorruptionError(f"Ledger object failed integrity check: {relative}")
                self.known_object_sizes[relative] = len(raw)
            if record.get("event_type") == "request_attempt" and record.get("kind") == "calibration":
                if record.get("status") == "accepted":
                    city = str(record["city"])
                    self.last_calibration[city] = parse_utc(record["response_received_at_utc"])
            if record.get("cycle") is not None:
                self.cycle_count = max(self.cycle_count, int(record.get("cycle", 0)))

        accepted_transactions = {
            str(record["transaction_id"])
            for record in parsed_records
            if record.get("event_type") == "request_attempt"
            and record.get("status") == "accepted"
            and record.get("transaction_id")
        }
        for prepared in parsed_records:
            if prepared.get("event_type") != "object_prepare":
                continue
            transaction_id = str(prepared.get("transaction_id", ""))
            if not transaction_id or transaction_id in accepted_transactions:
                continue
            relative = str(prepared.get("raw_object_path", ""))
            path = self.output_dir / Path(relative)
            recovered = {
                key: value
                for key, value in prepared.items()
                if key not in {"event_type", "status"}
            }
            recovered["event_type"] = "request_attempt"
            recovered["transaction_id"] = transaction_id
            recovered["recovered_after_restart"] = True
            if not path.is_file():
                recovered.update(
                    {
                        "status": "missing",
                        "error_class": "prepared_object_missing",
                        "error": "Response object was not finalized before interruption",
                    }
                )
                append_jsonl(self.ledger_path, recovered)
                continue
            raw = path.read_bytes()
            if (
                sha256_bytes(raw) != prepared.get("sha256")
                or len(raw) != prepared.get("bytes")
            ):
                raise ObjectCorruptionError(
                    f"Prepared response failed integrity check: {relative}"
                )
            try:
                payload = json.loads(raw)
                summary = validate_payload(payload, str(prepared["city"]), str(prepared["kind"]))
            except (json.JSONDecodeError, UnicodeDecodeError, ValueError) as exc:
                raise ObjectCorruptionError(
                    f"Prepared response failed parser verification: {relative}"
                ) from exc
            if summary != prepared.get("summary"):
                raise ObjectCorruptionError(
                    f"Prepared response summary mismatch: {relative}"
                )
            recovered.update(
                {
                    "status": "accepted",
                    "new_object": False,
                    "summary": summary,
                }
            )
            append_jsonl(self.ledger_path, recovered)
            self.known_object_sizes[relative] = len(raw)
            if prepared.get("kind") == "calibration":
                city = str(prepared["city"])
                self.last_calibration[city] = parse_utc(
                    prepared["response_received_at_utc"]
                )
            accepted_transactions.add(transaction_id)

    def _write_manifest(self, status: str, **updates: Any) -> None:
        known_producers = set(self.manifest.get("producer_sha256s", []))
        previous_producer = self.manifest.get("producer_sha256")
        if previous_producer:
            known_producers.add(str(previous_producer))
        known_producers.add(self.producer_sha256)
        self.manifest.update(
            {
                "schema_version": 1,
                "experiment_id": self.config["experiment_id"],
                "collector_version": SCRIPT_VERSION,
                "producer_sha256": self.producer_sha256,
                "producer_sha256s": sorted(known_producers),
                "config_sha256": self.config_sha256,
                "status": status,
                "updated_at_utc": iso_utc(),
                "stored_object_count": len(self.known_object_sizes),
                "stored_bytes": self._stored_bytes(),
                "next_cycle": self.cycle_count + 1,
            }
        )
        self.manifest.update(updates)
        atomic_write(self.manifest_path, canonical_json_bytes(self.manifest))

    def _request_url(self, city: str, kind: str, request_end: dt.datetime) -> str:
        base = self.config["source_base_url"].rstrip("/")
        if kind == "calibration":
            return f"{base}/{urllib.parse.quote(city)}/calibrations"
        end_ms = int(request_end.timestamp() * 1000)
        start_ms = end_ms - int(self.config["overlap_seconds"]) * 1000
        query = urllib.parse.urlencode(
            {"from": start_ms, "to": end_ms, "detailed": "true"}
        )
        return f"{base}/{urllib.parse.quote(city)}?{query}"

    def _attempt(self, city: str, kind: str, cycle: int | None = None) -> dict[str, Any]:
        attempts = int(self.config["retry_attempts"])
        backoffs = list(self.config["retry_backoff_seconds"])
        request_end = utc_now()
        url = self._request_url(city, kind, request_end)
        last_event: dict[str, Any] = {}
        for attempt_number in range(1, attempts + 1):
            started_at = utc_now()
            start_monotonic = time.monotonic()
            http_status: int | None = None
            response_headers: dict[str, str] = {}
            raw = b""
            response_bytes = 0
            error_class: str | None = None
            error_text: str | None = None
            transaction_id: str | None = None
            try:
                request = urllib.request.Request(
                    url,
                    headers={
                        "Accept": "application/json",
                        "User-Agent": f"weather-markets-research/{SCRIPT_VERSION}",
                    },
                    method="GET",
                )
                with self.opener(request, timeout=float(self.config["request_timeout_seconds"])) as response:
                    http_status = int(response.status)
                    response_headers = safe_headers(response.headers)
                    raw = response.read(int(self.config["max_response_bytes"]) + 1)
                response_bytes = len(raw)
                if len(raw) > int(self.config["max_response_bytes"]):
                    raise CollectorError("Response exceeded configured max_response_bytes")
                received_at = utc_now()
                if http_status != 200:
                    disposition = (
                        "retryable"
                        if http_status in (408, 429) or http_status >= 500
                        else "terminal_failure"
                    )
                    error_class = f"http_{http_status}"
                    error_text = f"HTTP status {http_status}"
                    raw = b""
                else:
                    try:
                        payload = json.loads(raw)
                        summary = validate_payload(payload, city, kind)
                    except (json.JSONDecodeError, UnicodeDecodeError, ValueError) as exc:
                        disposition = "terminal_failure"
                        error_class = "invalid_payload"
                        error_text = str(exc)[:300]
                    else:
                        transaction_id = uuid.uuid4().hex
                        digest = sha256_bytes(raw)
                        relative_path = self._object_path(kind, city, digest).relative_to(
                            self.output_dir
                        ).as_posix()
                        append_jsonl(
                            self.ledger_path,
                            {
                                "event_type": "object_prepare",
                                "transaction_id": transaction_id,
                                "experiment_id": self.config["experiment_id"],
                                "producer_sha256": self.producer_sha256,
                                "config_sha256": self.config_sha256,
                                "kind": kind,
                                "city": city,
                                "cycle": cycle,
                                "attempt": attempt_number,
                                "status": "prepared",
                                "request_url": url,
                                "request_started_at_utc": iso_utc(started_at),
                                "response_received_at_utc": iso_utc(received_at),
                                "response_elapsed_seconds": round(
                                    time.monotonic() - start_monotonic, 6
                                ),
                                "http_status": http_status,
                                "response_headers": response_headers,
                                "response_bytes": len(raw),
                                "sha256": digest,
                                "raw_object_path": relative_path,
                                "bytes": len(raw),
                                "summary": summary,
                            },
                        )
                        digest, relative_path, newly_stored = self._store_raw(kind, city, raw)
                        disposition = "accepted"
                        error_class = None
                        error_text = None
            except (
                urllib.error.HTTPError,
                urllib.error.URLError,
                TimeoutError,
                OSError,
                CollectorError,
            ) as exc:
                received_at = utc_now()
                disposition, http_status_from_error, error_class = status_from_exception(exc)
                if http_status_from_error is not None:
                    http_status = http_status_from_error
                if isinstance(exc, urllib.error.HTTPError):
                    response_headers = safe_headers(exc.headers or {})
                error_text = str(exc)[:300]
                response_bytes = len(raw)
                if isinstance(exc, ObjectCorruptionError):
                    self.terminal_reason = "stored_object_integrity_failure"
                    self.stopping = True
                if isinstance(exc, CollectorError) and "Storage cap would be exceeded" in str(exc):
                    self.terminal_reason = "storage_cap_would_be_exceeded"
                    self.stopping = True
                raw = b""
                summary = {}
            except Exception as exc:
                received_at = utc_now()
                disposition = "terminal_failure"
                error_class = type(exc).__name__
                error_text = str(exc)[:300]
                response_bytes = len(raw)
                raw = b""
                summary = {}
            event = {
                "event_type": "request_attempt",
                "experiment_id": self.config["experiment_id"],
                "producer_sha256": self.producer_sha256,
                "config_sha256": self.config_sha256,
                "kind": kind,
                "city": city,
                "cycle": cycle,
                "attempt": attempt_number,
                "transaction_id": transaction_id,
                "status": disposition,
                "request_url": url,
                "request_started_at_utc": iso_utc(started_at),
                "response_received_at_utc": iso_utc(received_at),
                "response_elapsed_seconds": round(time.monotonic() - start_monotonic, 6),
                "http_status": http_status,
                "response_headers": response_headers,
                "response_bytes": response_bytes,
                "error_class": error_class,
                "error": error_text,
            }
            if disposition == "accepted":
                event.update(
                    {
                        "sha256": digest,
                        "raw_object_path": relative_path,
                        "bytes": len(raw),
                        "new_object": newly_stored,
                        "summary": summary,
                    }
                )
            append_jsonl(self.ledger_path, event)
            last_event = event
            if disposition == "accepted" or disposition == "terminal_failure":
                if kind == "calibration" and disposition == "accepted":
                    self.last_calibration[city] = received_at
                return event
            if attempt_number < attempts:
                wait_seconds = (
                    backoffs[min(attempt_number - 1, len(backoffs) - 1)]
                    if backoffs
                    else 1
                )
                self.sleeper(float(wait_seconds))
        return last_event

    def _calibrations_due(self, now: dt.datetime) -> list[str]:
        interval = dt.timedelta(seconds=int(self.config["calibration_interval_seconds"]))
        due = []
        for city in self.config["cities"]:
            last = self.last_calibration.get(city)
            if last is None or now - last >= interval:
                due.append(city)
        return due

    def run_cycle(self, cycle: int) -> dict[str, Any]:
        started_at = utc_now()
        outcomes: list[dict[str, Any]] = []
        for city in self.config["cities"]:
            if self.stopping:
                break
            outcomes.append(self._attempt(city, "index", cycle))
        for city in self._calibrations_due(utc_now()):
            if self.stopping:
                break
            outcomes.append(self._attempt(city, "calibration", cycle))
        finished_at = utc_now()
        self.cycle_count = cycle
        status_counts = Counter(item.get("status", "unknown") for item in outcomes)
        summary = {
            "event_type": "cycle_summary",
            "experiment_id": self.config["experiment_id"],
            "producer_sha256": self.producer_sha256,
            "config_sha256": self.config_sha256,
            "cycle": cycle,
            "started_at_utc": iso_utc(started_at),
            "finished_at_utc": iso_utc(finished_at),
            "elapsed_seconds": round((finished_at - started_at).total_seconds(), 6),
            "request_count": len(outcomes),
            "status_counts": dict(sorted(status_counts.items())),
            "stored_bytes": self._stored_bytes(),
            "stored_object_count": len(self.known_object_sizes),
        }
        append_jsonl(self.ledger_path, summary)
        return summary

    def start(self, once: bool = False, max_cycles: int | None = None) -> dict[str, Any]:
        self.output_dir.mkdir(parents=True, exist_ok=True)
        with CollectorLock(self.output_dir / ".collector.lock"):
            self._read_existing_ledger()
            if self.manifest_path.exists():
                previous = json.loads(self.manifest_path.read_bytes())
                previous_hash = previous.get("config_sha256")
                if previous_hash and previous_hash != self.config_sha256:
                    raise CollectorError(
                        f"Existing output uses another config hash: {previous_hash}"
                    )
                self.manifest = previous
            else:
                self.manifest = {
                    "created_at_utc": iso_utc(),
                    "capture_start_utc": self.config["capture_start_utc"],
                    "capture_stop_utc": self.config["capture_stop_utc"],
                    "cities": list(self.config["cities"]),
                    "poll_interval_seconds": int(self.config["poll_interval_seconds"]),
                    "overlap_seconds": int(self.config["overlap_seconds"]),
                    "calibration_interval_seconds": int(
                        self.config["calibration_interval_seconds"]
                    ),
                    "max_stored_bytes": int(self.config["max_stored_bytes"]),
                    "source_base_url": self.config["source_base_url"],
                }
            self._write_manifest("running", resumed=self.cycle_count > 0)
            if once:
                summary = self.run_cycle(self.cycle_count + 1)
                self._write_manifest("smoke_complete", last_cycle=summary)
                return summary

            capture_start = parse_utc(self.config["capture_start_utc"])
            capture_stop = parse_utc(self.config["capture_stop_utc"])
            interval_seconds = int(self.config["poll_interval_seconds"])
            next_cycle_at = max(utc_now(), capture_start)
            completed_this_run = 0
            self._write_manifest("running", resumed=self.cycle_count > 0)
            while not self.stopping:
                now = utc_now()
                if now >= capture_stop:
                    self._write_manifest("complete", completed_at_utc=iso_utc(now))
                    return self.manifest
                if now < next_cycle_at:
                    self.sleeper(min(10.0, (next_cycle_at - now).total_seconds()))
                    continue
                if self._stored_bytes() >= int(self.config["max_stored_bytes"]):
                    self._write_manifest(
                        "terminal_failure",
                        terminal_reason="storage_cap_reached",
                        stopped_at_utc=iso_utc(now),
                    )
                    return self.manifest
                cycle_started = time.monotonic()
                cycle_summary = self.run_cycle(self.cycle_count + 1)
                completed_this_run += 1
                if self.terminal_reason:
                    self._write_manifest(
                        "terminal_failure",
                        terminal_reason=self.terminal_reason,
                        stopped_at_utc=iso_utc(),
                        last_cycle=cycle_summary,
                    )
                    return self.manifest
                self._write_manifest("running", last_cycle=cycle_summary)
                if max_cycles is not None and completed_this_run >= max_cycles:
                    self._write_manifest("paused", paused_at_utc=iso_utc())
                    return self.manifest
                elapsed = time.monotonic() - cycle_started
                next_cycle_at = max(
                    next_cycle_at + dt.timedelta(seconds=interval_seconds),
                    utc_now() if elapsed >= interval_seconds else next_cycle_at,
                )
                if elapsed < interval_seconds:
                    self.sleeper(max(0.0, interval_seconds - elapsed))
            self._write_manifest("paused", paused_at_utc=iso_utc(), stop_requested=True)
            return self.manifest


def install_signal_handlers(collector: WeatherIndexCollector) -> None:
    def request_stop(_signum: int, _frame: Any) -> None:
        collector.stopping = True

    for signal_name in ("SIGINT", "SIGTERM"):
        signum = getattr(signal, signal_name, None)
        if signum is not None:
            signal.signal(signum, request_stop)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--config",
        type=Path,
        default=Path("configs/kalshi_weather_index_station_blend_feasibility_v1.json"),
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=Path("data/raw/kalshi_weather_index_station_blend_feasibility_v1/capture"),
    )
    parser.add_argument("--once", action="store_true", help="Run one production-shaped smoke cycle")
    parser.add_argument("--max-cycles", type=int, help="Pause cleanly after this many cycles")
    args = parser.parse_args(argv)
    try:
        config, _raw, config_sha = load_config(args.config)
        output = args.output_dir.resolve()
        collector = WeatherIndexCollector(config, config_sha, output)
        install_signal_handlers(collector)
        result = collector.start(once=args.once, max_cycles=args.max_cycles)
        print(json.dumps(result, sort_keys=True))
        return 0 if result.get("status") != "terminal_failure" else 2
    except (CollectorError, OSError, ValueError, json.JSONDecodeError) as exc:
        print(f"collector failed: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
