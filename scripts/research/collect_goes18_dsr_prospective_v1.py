#!/usr/bin/env python3
"""Receipt-timed, resumable GOES-18 DSR station-window capture.

The collector stores only fixed station windows, source metadata and range
receipts. It never downloads a full object and never reads labels, forecasts,
market data or model scores.
"""

from __future__ import annotations

import argparse
import contextlib
import errno
import hashlib
import json
import math
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
import xml.etree.ElementTree as ET
from datetime import date, datetime, timedelta, timezone
from pathlib import Path, PurePosixPath
from typing import Any, Callable

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import h5py
import numpy as np

from scripts.research.audit_goes18_dsr_window_ranges_v1 import (
    HTTPRangeFile,
    RangeReadError,
    sha256_bytes,
    station_rows_and_columns,
)

EXPERIMENT_ID = "goes18_dsr_prospective_capture_v1"
BUCKET = "noaa-goes18"
BUCKET_URL = f"https://{BUCKET}.s3.amazonaws.com/"
USER_AGENT = "Cumulattice/GOES18-DSR-prospective-capture-v1"
POLL_SECONDS = 60
TRANSFER_CAP_BYTES = 8_000_000_000
STOP_UTC = "2026-11-13T08:00:00Z"
MAX_ATTEMPTS = 5
MAX_LIST_XML_BYTES = 2_000_000
LIST_BODY_CHUNK_BYTES = 65_536
DAYLIGHT_PREFLIGHT_ID = "goes18_dsr_daylight_qualification_v1"
DAYLIGHT_PREFLIGHT_CAP_BYTES = 64 * 1024 * 1024
DAYLIGHT_PREFLIGHT_TARGET_SCAN_COUNT = 12
DAYLIGHT_PREFLIGHT_EDGE_SCAN_COUNT = 3
DAYLIGHT_PREFLIGHT_GOOD_STATION_LZA_DEG = {
    "KATL": 67.633,
    "KAUS": 55.147,
    "KDEN": 56.809,
    "KLAX": 44.188,
    "KMSY": 61.184,
    "KPHX": 47.204,
    "KSEA": 56.353,
}
DAYLIGHT_PREFLIGHT_ALL_STATION_LZA_DEG = {
    **DAYLIGHT_PREFLIGHT_GOOD_STATION_LZA_DEG,
    "KBOS": 81.084,
}
LOCAL_BUDGET_REPLACE_RECOVERY_KEYS = frozenset(
    {
        "ABI-L2-DSRF/2026/304/05/OR_ABI-L2-DSRF-M6_G18_s20263040500210_e20263040509518_c20263040515155.nc",
        "ABI-L2-DSRF/2026/304/05/OR_ABI-L2-DSRF-M6_G18_s20263040510210_e20263040519518_c20263040525155.nc",
    }
)
REFERENCE_PATH = (
    ROOT
    / "reports"
    / "research"
    / "goes18_dsr_window_read_feasibility_v1"
    / "source_receipts"
    / "task32_full_object_reference.json"
)
SCRIPT_PATH = Path(__file__).resolve()
RANGE_READER_PATH = (
    ROOT / "scripts" / "research" / "audit_goes18_dsr_window_ranges_v1.py"
)
OBJECT_NAME_RE = re.compile(
    r"^OR_ABI-L2-DSRF-M6_G18_s(?P<start>\d{13,14})_"
    r"e(?P<end>\d{13,14})_c(?P<creation>\d{13,14})\.nc$"
)


class CollectorError(RuntimeError):
    """Base error for a collector invariant failure."""


class BudgetExceeded(CollectorError):
    """Raised before a response body is read if the transfer cap would be hit."""


class MissingObject(CollectorError):
    """An object appeared in a listing but was not retrievable."""


class RetryableSourceError(CollectorError):
    """A transient source or transport failure that may succeed later."""


class TransientPersistenceError(CollectorError):
    """A transient local persistence failure that must prevent source reads."""


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="microseconds").replace(
        "+00:00", "Z"
    )


def parse_utc(value: str) -> datetime:
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        raise ValueError("UTC timestamps must include a timezone")
    return parsed.astimezone(timezone.utc)


def canonical_bytes(value: Any) -> bytes:
    return json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False
    ).encode("utf-8")


def json_safe(value: Any) -> Any:
    if isinstance(value, bytes):
        return value.decode("utf-8", errors="replace")
    if isinstance(value, np.ndarray):
        return [json_safe(item) for item in value.tolist()]
    if isinstance(value, np.generic):
        return json_safe(value.item())
    if isinstance(value, dict):
        return {str(key): json_safe(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [json_safe(item) for item in value]
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    return str(value)


def scalar_attribute(value: Any, *, name: str) -> Any:
    array = np.asarray(value)
    if array.size != 1:
        raise CollectorError(f"expected scalar NetCDF attribute {name}, got shape {array.shape}")
    result = array.reshape(-1)[0]
    if isinstance(result, np.generic):
        result = result.item()
    if isinstance(result, bytes):
        result = result.decode("utf-8", errors="replace")
    return result


def is_transient_replace_error(exc: OSError) -> bool:
    return exc.errno in {errno.EACCES, errno.EPERM, errno.EBUSY} or getattr(
        exc, "winerror", None
    ) in {5, 32, 33}


def replace_with_bounded_retry(source: Path, destination: Path) -> None:
    delays = (0.05, 0.1, 0.2, 0.4)
    for attempt in range(len(delays) + 1):
        try:
            os.replace(source, destination)
            return
        except OSError as exc:
            if not is_transient_replace_error(exc):
                raise
            if attempt == len(delays):
                raise TransientPersistenceError(
                    f"transient replace lock persisted after {attempt + 1} attempts: "
                    f"{source} -> {destination}: {exc}"
                ) from exc
            time.sleep(delays[attempt])


def atomic_write_bytes(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f"{path.name}.tmp.{os.getpid()}.{uuid.uuid4().hex}")
    try:
        with temporary.open("xb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        replace_with_bounded_retry(temporary, path)
        if os.name != "nt":
            directory_fd = os.open(path.parent, os.O_RDONLY)
            try:
                os.fsync(directory_fd)
            finally:
                os.close(directory_fd)
    finally:
        with contextlib.suppress(FileNotFoundError):
            temporary.unlink()


def atomic_write_json(path: Path, value: Any) -> None:
    atomic_write_bytes(path, canonical_bytes(value) + b"\n")


class Ledger:
    """Append-only segmented JSONL journal with torn-tail recovery."""

    def __init__(self, run_dir: Path) -> None:
        self.directory = run_dir / "ledger"
        self.directory.mkdir(parents=True, exist_ok=True)
        self.events: list[dict[str, Any]] = []
        paths = sorted(self.directory.glob("events_*.jsonl"))
        torn_latest = False
        for path_index, path in enumerate(paths):
            raw = path.read_bytes()
            lines = raw.splitlines(keepends=True)
            for line_index, line in enumerate(lines):
                if not line.strip():
                    continue
                try:
                    event = json.loads(line)
                except json.JSONDecodeError:
                    is_final_partial = (
                        path_index == len(paths) - 1
                        and line_index == len(lines) - 1
                        and not line.endswith(b"\n")
                    )
                    if not is_final_partial:
                        raise CollectorError(f"corrupt non-final ledger line: {path}")
                    torn_latest = True
                    continue
                if not isinstance(event, dict):
                    raise CollectorError(f"ledger event is not an object: {path}")
                self.events.append(event)

        if paths and not torn_latest:
            self.path = paths[-1]
        else:
            next_number = (int(paths[-1].stem.split("_")[-1]) + 1) if paths else 1
            self.path = self.directory / f"events_{next_number:06d}.jsonl"
        if torn_latest:
            self.append(
                {
                    "event": "ledger_recovery",
                    "time_utc": utc_now(),
                    "action": "left_torn_final_segment_immutable_and_opened_new_segment",
                    "source_segment": str(paths[-1].name),
                }
            )

    def append(self, event: dict[str, Any]) -> None:
        payload = canonical_bytes(event) + b"\n"
        self.path.parent.mkdir(parents=True, exist_ok=True)
        descriptor = os.open(
            self.path, os.O_CREAT | os.O_WRONLY | os.O_APPEND, 0o600
        )
        try:
            remaining = memoryview(payload)
            while remaining:
                written = os.write(descriptor, remaining)
                if written <= 0:
                    raise OSError("ledger write made no progress")
                remaining = remaining[written:]
            os.fsync(descriptor)
        finally:
            os.close(descriptor)
        self.events.append(event)


def daylight_preflight_events(
    events: list[dict[str, Any]],
) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
    start = next(
        (
            event
            for event in events
            if event.get("event") == "daylight_preflight_started"
            and event.get("preflight_id") == DAYLIGHT_PREFLIGHT_ID
        ),
        None,
    )
    if start is None:
        return None, None
    start_index = events.index(start)
    close = next(
        (
            event
            for event in events[start_index + 1 :]
            if event.get("event") == "daylight_preflight_closed"
            and event.get("preflight_id") == DAYLIGHT_PREFLIGHT_ID
        ),
        None,
    )
    return start, close


def solar_zenith_deg(at_utc: datetime, latitude_deg: float, longitude_deg: float) -> float:
    at_utc = at_utc.astimezone(timezone.utc)
    fractional_hour = (
        at_utc.hour + at_utc.minute / 60 + at_utc.second / 3600 + at_utc.microsecond / 3.6e9
    )
    gamma = (2 * math.pi / 365) * (
        at_utc.timetuple().tm_yday - 1 + (fractional_hour - 12) / 24
    )
    equation_of_time = 229.18 * (
        0.000075
        + 0.001868 * math.cos(gamma)
        - 0.032077 * math.sin(gamma)
        - 0.014615 * math.cos(2 * gamma)
        - 0.040849 * math.sin(2 * gamma)
    )
    declination = (
        0.006918
        - 0.399912 * math.cos(gamma)
        + 0.070257 * math.sin(gamma)
        - 0.006758 * math.cos(2 * gamma)
        + 0.000907 * math.sin(2 * gamma)
        - 0.002697 * math.cos(3 * gamma)
        + 0.00148 * math.sin(3 * gamma)
    )
    true_solar_minutes = fractional_hour * 60 + equation_of_time + 4 * longitude_deg
    hour_angle = math.radians(true_solar_minutes / 4 - 180)
    latitude = math.radians(latitude_deg)
    cosine_zenith = (
        math.sin(latitude) * math.sin(declination)
        + math.cos(latitude) * math.cos(declination) * math.cos(hour_angle)
    )
    return math.degrees(math.acos(max(-1.0, min(1.0, cosine_zenith))))


def daylight_scan_tier(key: str, reference: dict[str, Any]) -> str | None:
    scan = parse_object_key(key)
    scan_start = parse_utc(scan["scan_start_utc"])
    scan_end = parse_utc(scan["scan_end_utc"])
    midpoint = scan_start + (scan_end - scan_start) / 2
    sza_by_station: dict[str, float] = {}
    for station in DAYLIGHT_PREFLIGHT_ALL_STATION_LZA_DEG:
        config = reference["station_configs"][station]
        sza_by_station[station] = solar_zenith_deg(
            midpoint,
            float(config["latitude"]),
            float(config["longitude"]),
        )
    strict_good = all(
        DAYLIGHT_PREFLIGHT_GOOD_STATION_LZA_DEG[station] <= 70
        and 90 - sza_by_station[station] > 25
        and sza_by_station[station] <= 70
        for station in DAYLIGHT_PREFLIGHT_GOOD_STATION_LZA_DEG
    )
    if strict_good:
        return "strict_good"
    sza_edge = any(
        DAYLIGHT_PREFLIGHT_GOOD_STATION_LZA_DEG[station] <= 70
        and 65 <= sza_by_station[station] <= 90
        for station in DAYLIGHT_PREFLIGHT_GOOD_STATION_LZA_DEG
    )
    return "sza_edge" if sza_edge else None


def daylight_scan_keys_by_tier(
    ledger: Ledger, reference: dict[str, Any], *, after_utc: str
) -> dict[str, list[str]]:
    accepted = {
        str(event["object_key"])
        for event in ledger.events
        if event.get("event") == "object_accepted"
        and event.get("object_key")
        and parse_utc(str(event.get("time_utc"))) >= parse_utc(after_utc)
    }
    grouped = {"strict_good": [], "sza_edge": []}
    for key in accepted:
        tier = daylight_scan_tier(key, reference)
        if tier is not None:
            grouped[tier].append(key)
    for tier in grouped:
        grouped[tier].sort(
            key=lambda key: (parse_utc(parse_object_key(key)["scan_end_utc"]), key)
        )
    return grouped


def constrain_daylight_preflight_queue(
    ledger: Ledger,
    records: dict[str, dict[str, Any]],
    reference: dict[str, Any],
    *,
    preflight_start_utc: str,
) -> dict[str, dict[str, Any]]:
    accepted_by_tier = daylight_scan_keys_by_tier(
        ledger, reference, after_utc=preflight_start_utc
    )
    needed = {
        "strict_good": max(
            0,
            DAYLIGHT_PREFLIGHT_TARGET_SCAN_COUNT - len(accepted_by_tier["strict_good"]),
        ),
        "sza_edge": max(
            0,
            DAYLIGHT_PREFLIGHT_EDGE_SCAN_COUNT - len(accepted_by_tier["sza_edge"]),
        ),
    }
    candidates = {"strict_good": [], "sza_edge": []}
    reopened_keys = {
        str(event.get("object_key"))
        for event in ledger.events
        if event.get("event") == "budget_state_recovery_reopened"
    }
    for key, record in records.items():
        if record.get("state") not in ("queued", "retryable") or key in reopened_keys:
            continue
        try:
            if parse_utc(parse_object_key(key)["scan_end_utc"]) < parse_utc(
                preflight_start_utc
            ):
                continue
            tier = daylight_scan_tier(key, reference)
        except (CollectorError, KeyError, ValueError):
            continue
        if tier is not None:
            candidates[tier].append(key)

    keep: set[str] = set(reopened_keys)
    for tier, keys in candidates.items():
        keys.sort(key=lambda key: (parse_utc(parse_object_key(key)["scan_end_utc"]), key))
        keep.update(keys[: needed[tier]])

    for key, record in records.items():
        if record.get("state") not in ("queued", "retryable") or key in keep:
            continue
        ledger.append(
            {
                "event": "object_state",
                "object_key": key,
                "state": "stale",
                "time_utc": utc_now(),
                "failure_kind": "not_selected_for_capped_daylight_preflight",
                "error": "not downloaded because this scan is outside the frozen recovery-preflight sample",
            }
        )
    updated, _ = object_states(ledger)
    return updated


def start_daylight_preflight(ledger: Ledger, budget: "TransferBudget") -> dict[str, Any]:
    existing, close = daylight_preflight_events(ledger.events)
    if existing is not None:
        if close is not None:
            raise CollectorError("daylight preflight is already closed")
        if int(existing.get("base_reserved_bytes", -1)) > budget.reserved_bytes:
            raise CollectorError("daylight preflight baseline exceeds current reservation state")
        return existing
    event = {
        "event": "daylight_preflight_started",
        "preflight_id": DAYLIGHT_PREFLIGHT_ID,
        "time_utc": utc_now(),
        "base_reserved_bytes": budget.reserved_bytes,
        "base_dsr_range_reserved_bytes": sum(
            int(item.get("expected_bytes", 0))
            for item in ledger.events
            if item.get("event") == "transfer_reserved"
            and item.get("category") == "dsr_range_payload"
        ),
        "additional_dsr_range_reserved_byte_cap": DAYLIGHT_PREFLIGHT_CAP_BYTES,
        "target_scan_count": DAYLIGHT_PREFLIGHT_TARGET_SCAN_COUNT,
        "target_edge_scan_count": DAYLIGHT_PREFLIGHT_EDGE_SCAN_COUNT,
        "strict_geometry_station_lza_deg": DAYLIGHT_PREFLIGHT_GOOD_STATION_LZA_DEG,
        "strict_geometry_rule": "all listed centers have LZA<=70, solar elevation>25, and SZA<=70 at scan midpoint",
        "reason": "coordinator daylight DQF/nonfill/SZA and receipt-time qualification gate",
    }
    ledger.append(event)
    return event


def close_daylight_preflight(
    ledger: Ledger,
    *,
    outcome: str,
    audit_artifact: Path,
) -> dict[str, Any]:
    start, close = daylight_preflight_events(ledger.events)
    if start is None:
        raise CollectorError("daylight preflight has not been started")
    if close is not None:
        raise CollectorError("daylight preflight is already closed")
    if outcome not in {"passed", "failed"}:
        raise CollectorError("daylight preflight outcome must be passed or failed")
    if outcome == "passed" and not any(
        event.get("event") == "daylight_preflight_sample_complete"
        and event.get("preflight_id") == DAYLIGHT_PREFLIGHT_ID
        for event in ledger.events
    ):
        raise CollectorError("daylight preflight cannot pass before its 12-scan sample completes")
    artifact = audit_artifact.resolve()
    if not artifact.is_file():
        raise CollectorError(f"daylight audit artifact is missing: {artifact}")
    used = sum(
        int(item.get("expected_bytes", 0))
        for item in ledger.events
        if item.get("event") == "transfer_reserved"
        and item.get("category") == "dsr_range_payload"
        and parse_utc(str(item.get("time_utc"))) >= parse_utc(str(start["time_utc"]))
    )
    if used < 0 or used > int(start["additional_dsr_range_reserved_byte_cap"]):
        raise CollectorError("daylight preflight reservation total is outside its registered cap")
    event = {
        "event": "daylight_preflight_closed",
        "preflight_id": DAYLIGHT_PREFLIGHT_ID,
        "time_utc": utc_now(),
        "outcome": outcome,
        "additional_dsr_range_reserved_bytes": used,
        "audit_artifact": str(artifact),
        "audit_artifact_sha256": sha256_bytes(artifact.read_bytes()),
    }
    ledger.append(event)
    return event


class TransferBudget:
    """Durable monotone reservation counter; reserve before every response body."""

    def __init__(self, run_dir: Path, cap_bytes: int, ledger: Ledger) -> None:
        self.path = run_dir / "budget_state.json"
        self.cap_bytes = cap_bytes
        self.ledger = ledger
        snapshot_exists = self.path.exists()
        if snapshot_exists:
            self.state = json.loads(self.path.read_text(encoding="utf-8"))
            if int(self.state.get("cap_bytes", -1)) != cap_bytes:
                raise CollectorError("transfer-cap configuration changed on resume")
        else:
            self.state = {"schema_version": 1, "cap_bytes": cap_bytes, "reserved_bytes": 0, "reservations": 0}

        reservation_events = [
            event for event in ledger.events if event.get("event") == "transfer_reserved"
        ]
        ledger_reserved = sum(int(event.get("expected_bytes", 0)) for event in reservation_events)
        ledger_sequence = max(
            (int(event.get("reservation_id", 0)) for event in reservation_events),
            default=0,
        )
        if ledger_reserved > cap_bytes or int(self.state["reserved_bytes"]) > cap_bytes:
            raise CollectorError("persisted transfer reservations exceed the hard cap")
        reconciled = dict(self.state)
        reconciled["reserved_bytes"] = max(int(self.state["reserved_bytes"]), ledger_reserved)
        reconciled["reservations"] = max(int(self.state.get("reservations", 0)), ledger_sequence)
        if not snapshot_exists or reconciled != self.state:
            if reservation_events:
                reconciled["last_reservation_utc"] = reservation_events[-1].get("time_utc")
            atomic_write_json(self.path, reconciled)
            self.state = reconciled
        self.preflight_start, self.preflight_close = daylight_preflight_events(ledger.events)

    @property
    def reserved_bytes(self) -> int:
        return int(self.state["reserved_bytes"])

    @property
    def remaining_bytes(self) -> int:
        return self.cap_bytes - self.reserved_bytes

    def reserve(self, expected_bytes: int, metadata: dict[str, Any]) -> int:
        if expected_bytes < 0:
            raise ValueError("reservation must be nonnegative")
        if self.preflight_close is not None and self.preflight_close.get("outcome") == "failed":
            raise CollectorError("daylight qualification failed; source requests are disabled")
        if self.reserved_bytes + expected_bytes > self.cap_bytes:
            raise BudgetExceeded(
                f"request needs {expected_bytes} bytes with {self.remaining_bytes} remaining"
            )
        if (
            self.preflight_start is not None
            and metadata.get("category") == "dsr_range_payload"
            and (self.preflight_close is None or self.preflight_close.get("outcome") != "passed")
        ):
            preflight_used = sum(
                int(event.get("expected_bytes", 0))
                for event in self.ledger.events
                if event.get("event") == "transfer_reserved"
                and event.get("category") == "dsr_range_payload"
                and parse_utc(str(event.get("time_utc")))
                >= parse_utc(str(self.preflight_start["time_utc"]))
            )
            preflight_cap = int(
                self.preflight_start["additional_dsr_range_reserved_byte_cap"]
            )
            if preflight_used + expected_bytes > preflight_cap:
                raise BudgetExceeded(
                    "daylight preflight additional DSR-range reservation cap would be exceeded"
                )
        sequence = int(self.state["reservations"]) + 1
        next_state = {
            "schema_version": 1,
            "cap_bytes": self.cap_bytes,
            "reserved_bytes": self.reserved_bytes + expected_bytes,
            "reservations": sequence,
            "last_reservation_utc": utc_now(),
        }
        # The journal is the reservation authority. A crash after this append
        # but before the snapshot is repaired by replay in __init__.
        self.ledger.append(
            {
                "event": "transfer_reserved",
                "reservation_id": sequence,
                "time_utc": utc_now(),
                "expected_bytes": expected_bytes,
                "reserved_total_bytes": next_state["reserved_bytes"],
                **metadata,
            }
        )
        self.state = next_state
        # No response body is requested unless the reservation journal and
        # snapshot both complete. If the snapshot fails, the reservation stays
        # charged in memory and is reconstructed from the journal on resume.
        atomic_write_json(self.path, self.state)
        return sequence


@contextlib.contextmanager
def single_instance_lock(run_dir: Path):
    lock_path = run_dir / "collector.lock"
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    handle = lock_path.open("a+b")
    handle.seek(0, os.SEEK_END)
    if handle.tell() == 0:
        handle.write(b"0")
        handle.flush()
    handle.seek(0)
    try:
        if os.name == "nt":
            import msvcrt

            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl

            fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError as exc:
        handle.close()
        raise CollectorError("another collector already holds the run lock") from exc
    try:
        handle.seek(0)
        handle.truncate()
        handle.write(f"pid={os.getpid()}\n".encode("ascii"))
        handle.flush()
        yield
    finally:
        try:
            if os.name == "nt":
                import msvcrt

                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                import fcntl

                fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
        finally:
            handle.close()


def parse_abi_timestamp(digits: str) -> datetime:
    if len(digits) not in (13, 14):
        raise ValueError(f"unexpected ABI timestamp width {len(digits)}")
    base = datetime.strptime(digits[:13], "%Y%j%H%M%S").replace(tzinfo=timezone.utc)
    if len(digits) == 14:
        base += timedelta(milliseconds=100 * int(digits[13]))
    return base


def parse_object_key(key: str) -> dict[str, Any]:
    path = PurePosixPath(key)
    parts = path.parts
    if len(parts) != 5 or parts[0] != "ABI-L2-DSRF":
        raise CollectorError(f"unexpected DSR object path: {key}")
    match = OBJECT_NAME_RE.fullmatch(path.name)
    if not match:
        raise CollectorError(f"unexpected GOES-18 M6 DSR object name: {path.name}")
    year = int(parts[1])
    doy = int(parts[2])
    hour = int(parts[3])
    scan_start = parse_abi_timestamp(match.group("start"))
    scan_end = parse_abi_timestamp(match.group("end"))
    creation = parse_abi_timestamp(match.group("creation"))
    if scan_end < scan_start or scan_start.year != year or scan_start.timetuple().tm_yday != doy:
        raise CollectorError(f"scan time disagrees with key path: {key}")
    if scan_start.hour != hour:
        raise CollectorError(f"scan hour disagrees with key path: {key}")
    return {
        "scan_start_utc": scan_start.isoformat().replace("+00:00", "Z"),
        "scan_end_utc": scan_end.isoformat().replace("+00:00", "Z"),
        "creation_time_utc": creation.isoformat().replace("+00:00", "Z"),
        "year": year,
        "day_of_year": doy,
        "hour_directory": hour,
    }


def date_prefix(day: date) -> str:
    return f"ABI-L2-DSRF/{day.year}/{day.timetuple().tm_yday:03d}/"


def local_tag(element: ET.Element) -> str:
    return element.tag.rsplit("}", 1)[-1]


def list_page_url(prefix: str, continuation: str | None = None) -> str:
    query: dict[str, str] = {"list-type": "2", "max-keys": "1000", "prefix": prefix}
    if continuation:
        query["continuation-token"] = continuation
    return BUCKET_URL + "?" + urllib.parse.urlencode(query)


def list_objects_for_prefix(
    prefix: str,
    *,
    poll_id: str,
    budget: TransferBudget,
    ledger: Ledger,
    timeout: float = 60,
    urlopen_fn: Callable[..., Any] | None = None,
) -> list[dict[str, Any]]:
    results: list[dict[str, Any]] = []
    continuation: str | None = None
    page = 0
    while True:
        page += 1
        url = list_page_url(prefix, continuation)
        request_start = utc_now()
        request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        try:
            response = (urlopen_fn or urllib.request.urlopen)(request, timeout=timeout)
        except urllib.error.HTTPError as exc:
            ledger.append(
                {
                    "event": "list_error",
                    "poll_id": poll_id,
                    "prefix": prefix,
                    "page": page,
                    "time_utc": utc_now(),
                    "status": exc.code,
                    "error": str(exc),
                }
            )
            if exc.code == 404:
                raise MissingObject(f"listing prefix returned HTTP 404: {prefix}") from exc
            if exc.code == 429 or exc.code >= 500:
                raise RetryableSourceError(f"listing returned HTTP {exc.code}") from exc
            raise CollectorError(f"listing returned HTTP {exc.code}") from exc
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            ledger.append(
                {
                    "event": "list_error",
                    "poll_id": poll_id,
                    "prefix": prefix,
                    "page": page,
                    "time_utc": utc_now(),
                    "error": f"{type(exc).__name__}: {exc}",
                }
            )
            raise RetryableSourceError(f"listing transport error: {exc}") from exc

        with response:
            status = int(response.status)
            headers = response.headers
            content_length = headers.get("Content-Length")
            if status != 200:
                raise RetryableSourceError(f"listing returned HTTP {status}")
            reservation_ids: list[int] = []
            if content_length is not None:
                declared_size = int(content_length)
                if declared_size > MAX_LIST_XML_BYTES:
                    raise CollectorError(f"listing response too large: {declared_size}")
                reservation_ids.append(
                    budget.reserve(
                        declared_size,
                        {
                            "category": "s3_list_payload",
                            "poll_id": poll_id,
                            "prefix": prefix,
                            "page": page,
                            "chunk": 1,
                        },
                    )
                )
                body = response.read(declared_size)
            else:
                # S3 may use chunked transfer without Content-Length. Reserve
                # each read's maximum before consuming that response body.
                chunks: list[bytes] = []
                total = 0
                while True:
                    read_limit = min(
                        LIST_BODY_CHUNK_BYTES, MAX_LIST_XML_BYTES - total
                    )
                    if read_limit <= 0:
                        raise CollectorError(
                            f"chunked listing response exceeds {MAX_LIST_XML_BYTES} bytes"
                        )
                    reservation_ids.append(
                        budget.reserve(
                            read_limit,
                            {
                                "category": "s3_list_payload",
                                "poll_id": poll_id,
                                "prefix": prefix,
                                "page": page,
                                "chunk": len(reservation_ids) + 1,
                            },
                        )
                    )
                    block = response.read(read_limit)
                    chunks.append(block)
                    total += len(block)
                    if len(block) < read_limit:
                        break
                body = b"".join(chunks)
            response_end = utc_now()
            declared_size = int(content_length) if content_length is not None else None
            if declared_size is not None and len(body) != declared_size:
                ledger.append(
                    {
                        "event": "list_response_error",
                        "poll_id": poll_id,
                        "prefix": prefix,
                        "page": page,
                        "reservation_ids": reservation_ids,
                        "request_start_utc": request_start,
                        "response_end_utc": response_end,
                        "expected_bytes": declared_size,
                        "bytes_received": len(body),
                        "sha256": sha256_bytes(body),
                        "error": "short listing response body",
                    }
                )
                raise RetryableSourceError("short listing response body")
            body_sha = sha256_bytes(body)
            root = ET.fromstring(body)
            page_items: list[dict[str, Any]] = []
            for item in root.iter():
                if local_tag(item) != "Contents":
                    continue
                fields = {local_tag(child): child.text or "" for child in item}
                key = fields.get("Key", "")
                if not key:
                    continue
                page_items.append(
                    {
                        "key": key,
                        "size_bytes": int(fields.get("Size", "0")),
                        "etag": fields.get("ETag", "").strip('"'),
                        "last_modified_utc": fields.get("LastModified"),
                    }
                )
            ledger.append(
                {
                    "event": "list_response",
                    "poll_id": poll_id,
                    "prefix": prefix,
                    "page": page,
                    "reservation_ids": reservation_ids,
                    "request_start_utc": request_start,
                    "response_end_utc": response_end,
                    "status": status,
                    "content_length": declared_size,
                    "transfer_encoding": headers.get("Transfer-Encoding"),
                    "bytes_received": len(body),
                    "sha256": body_sha,
                    "etag": headers.get("ETag"),
                    "key_count": len(page_items),
                    "keys_sha256": sha256_bytes(
                        "\n".join(sorted(item["key"] for item in page_items)).encode("utf-8")
                    ),
                }
            )
            for item in page_items:
                item["local_listed_at_utc"] = response_end
            results.extend(page_items)
            truncated = next(
                (item.text == "true" for item in root.iter() if local_tag(item) == "IsTruncated"),
                False,
            )
            continuation = next(
                (item.text for item in root.iter() if local_tag(item) == "NextContinuationToken"),
                None,
            )
            if not truncated:
                break
            if not continuation:
                raise CollectorError("truncated listing omitted continuation token")
    return results


class TrackedRangeResponse:
    """A validated HTTP 206 response capped to the exact requested byte range."""

    def __init__(
        self,
        response: Any,
        *,
        expected_bytes: int,
        ledger: Ledger,
        event_base: dict[str, Any],
        request_start_utc: str,
    ) -> None:
        self.response = response
        self.expected_bytes = expected_bytes
        self.ledger = ledger
        self.event_base = event_base
        self.request_start_utc = request_start_utc
        self.status = int(response.status)
        self.headers = response.headers
        self.bytes_received = 0
        self.digest = hashlib.sha256()

    def __enter__(self) -> "TrackedRangeResponse":
        return self

    def read(self, size: int = -1) -> bytes:
        remaining = self.expected_bytes - self.bytes_received
        if remaining <= 0:
            return b""
        requested = remaining if size is None or size < 0 else min(size, remaining)
        block = self.response.read(requested)
        self.bytes_received += len(block)
        self.digest.update(block)
        return block

    def __exit__(self, exc_type, exc, traceback) -> None:
        try:
            self.response.close()
        finally:
            self.ledger.append(
                {
                    "event": "range_response",
                    **self.event_base,
                    "request_start_utc": self.request_start_utc,
                    "response_end_utc": utc_now(),
                    "status": self.status,
                    "content_range": self.headers.get("Content-Range"),
                    "content_length": self.headers.get("Content-Length"),
                    "etag": self.headers.get("ETag"),
                    "expected_bytes": self.expected_bytes,
                    "bytes_received": self.bytes_received,
                    "sha256": self.digest.hexdigest(),
                    "error": None if exc is None else f"{type(exc).__name__}: {exc}",
                }
            )


def make_range_opener(
    *,
    object_key: str,
    object_url: str,
    object_etag: str,
    attempt: int,
    budget: TransferBudget,
    ledger: Ledger,
    urlopen_fn: Callable[..., Any] | None = None,
    stop_after_reservation: bool = False,
) -> Callable[..., Any]:
    actual_open = urlopen_fn or urllib.request.urlopen
    request_counter = 0
    expected_etag: dict[str, str | None] = {"value": None}
    expected_size: dict[str, int | None] = {"value": None}

    def opener(request: urllib.request.Request, timeout: float = 60):
        nonlocal request_counter
        request.add_header("User-Agent", USER_AGENT)
        method = request.get_method().upper()
        request_start = utc_now()
        if method == "HEAD":
            try:
                response = actual_open(request, timeout=timeout)
            except urllib.error.HTTPError as exc:
                ledger.append(
                    {
                        "event": "head_error",
                        "object_key": object_key,
                        "attempt": attempt,
                        "time_utc": utc_now(),
                        "status": exc.code,
                        "error": str(exc),
                    }
                )
                raise
            ledger.append(
                {
                    "event": "head_response",
                    "object_key": object_key,
                    "attempt": attempt,
                    "request_start_utc": request_start,
                    "response_end_utc": utc_now(),
                    "status": int(response.status),
                    "content_length": response.headers.get("Content-Length"),
                    "etag": response.headers.get("ETag"),
                    "accept_ranges": response.headers.get("Accept-Ranges"),
                }
            )
            return response

        range_header = request.get_header("Range")
        if method != "GET" or not range_header or not range_header.startswith("bytes="):
            raise CollectorError("collector attempted a non-HEAD/non-range request")
        start_text, end_text = range_header.removeprefix("bytes=").split("-", maxsplit=1)
        start_byte, end_byte = int(start_text), int(end_text)
        expected_bytes = end_byte - start_byte + 1
        request_counter += 1
        request_id = f"{object_key}:{attempt}:{request_counter}"
        reservation_id = budget.reserve(
            expected_bytes,
            {
                "category": "dsr_range_payload",
                "request_id": request_id,
                "object_key": object_key,
                "attempt": attempt,
                "range": range_header,
            },
        )
        base_event = {
            "object_key": object_key,
            "attempt": attempt,
            "request_id": request_id,
            "reservation_id": reservation_id,
            "range": range_header,
        }
        if stop_after_reservation:
            # Deliberately abrupt, smoke-only stop used to verify restart safety.
            os._exit(73)

        if expected_etag["value"]:
            request.add_header("If-Match", expected_etag["value"])
        try:
            response = actual_open(request, timeout=timeout)
        except urllib.error.HTTPError as exc:
            ledger.append(
                {
                    "event": "range_response_error",
                    **base_event,
                    "request_start_utc": request_start,
                    "response_end_utc": utc_now(),
                    "status": exc.code,
                    "content_range": exc.headers.get("Content-Range") if exc.headers else None,
                    "content_length": exc.headers.get("Content-Length") if exc.headers else None,
                    "etag": exc.headers.get("ETag") if exc.headers else None,
                    "expected_bytes": expected_bytes,
                    "bytes_received": 0,
                    "error": str(exc),
                }
            )
            raise
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            ledger.append(
                {
                    "event": "range_transport_error",
                    **base_event,
                    "request_start_utc": request_start,
                    "response_end_utc": utc_now(),
                    "expected_bytes": expected_bytes,
                    "bytes_received": 0,
                    "error": f"{type(exc).__name__}: {exc}",
                }
            )
            raise

        content_range = response.headers.get("Content-Range")
        content_length = response.headers.get("Content-Length")
        response_etag = response.headers.get("ETag")
        expected_content_range = f"bytes {start_byte}-{end_byte}/{response.headers.get('X-Object-Size', '')}"
        # Content-Range supplies the actual object size; validate the requested
        # interval and response identity before reading any payload bytes.
        actual_total = None
        range_match = re.fullmatch(r"bytes (\d+)-(\d+)/(\d+)", content_range or "")
        if range_match:
            actual_total = int(range_match.group(3))
            expected_content_range = f"bytes {start_byte}-{end_byte}/{actual_total}"
        invariant_error = None
        if int(response.status) != 206:
            invariant_error = f"range request returned HTTP {response.status}"
        elif content_range != expected_content_range or actual_total is None:
            invariant_error = f"unexpected Content-Range {content_range!r}"
        elif int(range_match.group(1)) != start_byte or int(range_match.group(2)) != end_byte:
            invariant_error = f"range response boundaries do not match {range_header}"
        elif content_length is None or int(content_length) != expected_bytes:
            invariant_error = f"range Content-Length {content_length!r} != {expected_bytes}"
        elif expected_size["value"] is not None and actual_total != expected_size["value"]:
            invariant_error = (
                f"range object size {actual_total} != HEAD size {expected_size['value']}"
            )
        elif expected_etag["value"] and response_etag != expected_etag["value"]:
            invariant_error = "ETag changed between HEAD and range GET"
        if invariant_error:
            response.close()
            ledger.append(
                {
                    "event": "range_response_error",
                    **base_event,
                    "request_start_utc": request_start,
                    "response_end_utc": utc_now(),
                    "status": int(response.status),
                    "content_range": content_range,
                    "content_length": content_length,
                    "etag": response_etag,
                    "expected_bytes": expected_bytes,
                    "bytes_received": 0,
                    "error": invariant_error,
                }
            )
            raise RangeReadError(invariant_error)
        return TrackedRangeResponse(
            response,
            expected_bytes=expected_bytes,
            ledger=ledger,
            event_base=base_event,
            request_start_utc=request_start,
        )

    opener.expected_etag = expected_etag  # type: ignore[attr-defined]
    opener.expected_size = expected_size  # type: ignore[attr-defined]
    return opener


def load_reference() -> tuple[dict[str, Any], str]:
    raw = REFERENCE_PATH.read_bytes()
    return json.loads(raw), sha256_bytes(raw)


def object_receipt_path(run_dir: Path, key: str) -> Path:
    return run_dir / "objects" / f"{sha256_bytes(key.encode('utf-8'))}.json"


def with_receipt_hash(receipt: dict[str, Any]) -> dict[str, Any]:
    payload = dict(receipt)
    payload.pop("receipt_sha256", None)
    payload["receipt_sha256"] = sha256_bytes(canonical_bytes(payload))
    return payload


def verify_receipt(receipt: dict[str, Any]) -> bool:
    claimed = receipt.get("receipt_sha256")
    if not isinstance(claimed, str):
        return False
    return with_receipt_hash(receipt)["receipt_sha256"] == claimed


def extract_windows(
    object_key: str,
    listing: dict[str, Any],
    *,
    reference: dict[str, Any],
    reference_sha256: str,
    run_config: dict[str, Any],
    first_listed_utc: str,
    last_not_seen_utc: str | None,
    attempt: int,
    budget: TransferBudget,
    ledger: Ledger,
    stop_after_reservation: bool = False,
    urlopen_fn: Callable[..., Any] | None = None,
) -> dict[str, Any]:
    source = parse_object_key(object_key)
    object_url = f"https://{BUCKET}.s3.amazonaws.com/{object_key}"
    listed_etag = str(listing.get("etag", "")).strip('"')
    listed_size = int(listing.get("size_bytes", 0))
    if not listed_etag or listed_size <= 0:
        raise CollectorError("listing identity omitted ETag or object size")

    opener = make_range_opener(
        object_key=object_key,
        object_url=object_url,
        object_etag=listed_etag,
        attempt=attempt,
        budget=budget,
        ledger=ledger,
        urlopen_fn=urlopen_fn,
        stop_after_reservation=stop_after_reservation,
    )
    retrieval_start = utc_now()
    remote: HTTPRangeFile | None = None
    try:
        remote = HTTPRangeFile(
            object_url,
            byte_cap=budget.remaining_bytes,
            urlopen_fn=opener,
            timeout=60,
        )
        opener.expected_etag["value"] = remote.etag_header  # type: ignore[attr-defined]
        opener.expected_size["value"] = remote.size  # type: ignore[attr-defined]
        if remote.size != listed_size:
            raise RangeReadError(
                f"HEAD Content-Length {remote.size} disagrees with S3 listing {listed_size}"
            )
        if str(remote.etag_header).strip('"') != listed_etag:
            raise RangeReadError("HEAD ETag disagrees with S3 listing")
        if remote.accept_ranges != "bytes":
            raise RangeReadError("source did not advertise byte ranges")

        with h5py.File(remote, "r") as dataset:
            locations, coordinate_metadata = station_rows_and_columns(dataset, reference)
            dsr = dataset["DSR"]
            dqf = dataset["DQF"]
            if dsr.shape != (5424, 5424) or dqf.shape != dsr.shape:
                raise RangeReadError("unexpected DSR/DQF grid shape")
            # h5py returns stored raw values; scale/offset are applied explicitly below.
            dsr_attrs = {key: json_safe(value) for key, value in dsr.attrs.items()}
            dqf_attrs = {key: json_safe(value) for key, value in dqf.attrs.items()}
            scale = float(scalar_attribute(dsr.attrs.get("scale_factor", 1.0), name="DSR.scale_factor"))
            offset = float(scalar_attribute(dsr.attrs.get("add_offset", 0.0), name="DSR.add_offset"))
            fill_value = int(scalar_attribute(dsr.attrs.get("_FillValue", 65535), name="DSR._FillValue"))
            windows: dict[str, Any] = {}
            for station, location in locations.items():
                row, column = location["row"], location["column"]
                slices = (slice(row - 2, row + 3), slice(column - 2, column + 3))
                raw_dsr = np.asarray(dsr[slices], dtype=np.uint16)
                raw_dqf = np.asarray(dqf[slices], dtype=np.uint8)
                if raw_dsr.shape != (5, 5) or raw_dqf.shape != (5, 5):
                    raise RangeReadError(f"5x5 station window shape mismatch: {station}")
                decoded = raw_dsr.astype(np.float64) * scale + offset
                good = (raw_dqf == 0) & (raw_dsr != fill_value) & np.isfinite(decoded)
                good_values = decoded[good]
                counts = {
                    str(int(value)): int(np.count_nonzero(raw_dqf == value))
                    for value in np.unique(raw_dqf)
                }
                windows[station] = {
                    "latitude": location["latitude"],
                    "longitude": location["longitude"],
                    "row": row,
                    "column": column,
                    "station_config_path": location["config_path"],
                    "station_config_sha256": location["config_sha256"],
                    "raw_dsr_5x5": raw_dsr.astype(int).tolist(),
                    "raw_dqf_5x5": raw_dqf.astype(int).tolist(),
                    "decoded_dsr_5x5_w_m2": [
                        [None if raw_dsr[r, c] == fill_value else float(decoded[r, c]) for c in range(5)]
                        for r in range(5)
                    ],
                    "dqf_counts": counts,
                    "dqf_zero_pixels": int(np.count_nonzero(raw_dqf == 0)),
                    "fill_pixels": int(np.count_nonzero(raw_dsr == fill_value)),
                    "center_dsr_w_m2": (
                        float(decoded[2, 2])
                        if raw_dqf[2, 2] == 0 and raw_dsr[2, 2] != fill_value
                        else None
                    ),
                    "center_dqf": int(raw_dqf[2, 2]),
                    "good_pixel_dsr_summary_w_m2": (
                        {
                            "min": float(np.min(good_values)),
                            "median": float(np.median(good_values)),
                            "max": float(np.max(good_values)),
                        }
                        if good_values.size
                        else None
                    ),
                }
            global_attrs = {key: json_safe(value) for key, value in dataset.attrs.items()}
            hdf5_metadata = {
                "dsr_shape": list(dsr.shape),
                "dsr_dtype": str(dsr.dtype),
                "dsr_chunks": list(dsr.chunks) if dsr.chunks else None,
                "dsr_compression": dsr.compression,
                "dsr_attributes": dsr_attrs,
                "dqf_shape": list(dqf.shape),
                "dqf_dtype": str(dqf.dtype),
                "dqf_chunks": list(dqf.chunks) if dqf.chunks else None,
                "dqf_compression": dqf.compression,
                "dqf_attributes": dqf_attrs,
                "global_attributes": global_attrs,
                "coordinate_metadata": coordinate_metadata,
            }
        retrieval_end = utc_now()
        range_records = list(remote.range_receipts)
        range_actual_bytes = sum(
            int(item.get("bytes_received", 0)) for item in range_records
        )
        return with_receipt_hash(
            {
                "schema_version": 1,
                "experiment_id": EXPERIMENT_ID,
                "source_mode": run_config["mode"],
                "object_key": object_key,
                "url": object_url,
                "scan": source,
                "s3_listing": {
                    "first_observed_listing_utc": first_listed_utc,
                    "last_not_seen_poll_utc": last_not_seen_utc,
                    "last_modified_utc": listing.get("last_modified_utc"),
                    "listed_size_bytes": listed_size,
                    "listed_etag": listed_etag,
                },
                "retrieval": {
                    "start_utc": retrieval_start,
                    "end_utc": retrieval_end,
                    "lag_from_scan_end_seconds": round(
                        (parse_utc(retrieval_end) - parse_utc(source["scan_end_utc"])).total_seconds(),
                        3,
                    ),
                    "head_receipt": remote.head_receipt,
                    "range_request_count": len(range_records),
                    "range_payload_bytes_actual": range_actual_bytes,
                    "range_payload_bytes_reserved_for_attempt": sum(
                        int(event.get("expected_bytes", 0))
                        for event in ledger.events
                        if event.get("event") == "transfer_reserved"
                        and event.get("category") == "dsr_range_payload"
                        and event.get("object_key") == object_key
                        and int(event.get("attempt", 0)) == attempt
                    ),
                    "range_receipts": range_records,
                },
                "object_identity": {
                    "head_size_bytes": remote.size,
                    "head_etag": str(remote.etag_header).strip('"'),
                    "accept_ranges": remote.accept_ranges,
                    "full_object_hash": None,
                    "note": "No full-object GET or full-object hash was performed; each range response has its own SHA-256 receipt and is pinned to a stable ETag/If-Match identity.",
                },
                "source_metadata": hdf5_metadata,
                "station_windows": windows,
                "parser": {
                    "script_path": str(SCRIPT_PATH.relative_to(ROOT)),
                    "script_sha256": sha256_bytes(SCRIPT_PATH.read_bytes()),
                    "range_reader_path": str(RANGE_READER_PATH.relative_to(ROOT)),
                    "range_reader_sha256": sha256_bytes(RANGE_READER_PATH.read_bytes()),
                    "task32_reference_sha256": reference_sha256,
                    "python_version": sys.version,
                    "h5py_version": h5py.__version__,
                    "numpy_version": np.__version__,
                },
                "quality_policy": {
                    "raw_dqf_preserved": True,
                    "only_dqf_zero_good_pixels_are_summarized": True,
                    "degraded_or_invalid_pixels_must_not_be_used_as_good": True,
                },
            }
        )
    finally:
        if remote is not None:
            remote.close()


def receipt_path_for_key(run_dir: Path, key: str) -> Path:
    return object_receipt_path(run_dir, key)


def load_existing_receipt(path: Path) -> tuple[dict[str, Any] | None, str | None]:
    if not path.exists():
        return None, None
    try:
        receipt = json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:
        return None, f"receipt JSON is unreadable: {type(exc).__name__}: {exc}"
    if not verify_receipt(receipt):
        return None, "receipt integrity SHA-256 mismatch"
    return receipt, None


def object_states(ledger: Ledger) -> tuple[dict[str, dict[str, Any]], dict[str, int]]:
    records: dict[str, dict[str, Any]] = {}
    attempts: dict[str, int] = {}
    for event in ledger.events:
        key = event.get("object_key")
        if not key:
            continue
        if event.get("event") == "object_discovered":
            records.setdefault(
                key,
                {
                    "listing": event["listing"],
                    "first_listed_utc": event["first_listed_utc"],
                    "last_not_seen_utc": event.get("last_not_seen_utc"),
                    "state": "queued",
                    "next_retry_utc": None,
                },
            )
        elif event.get("event") == "object_attempt_started":
            attempts[key] = max(attempts.get(key, 0), int(event.get("attempt", 0)))
            if key in records:
                records[key]["state"] = "retryable"
        elif event.get("event") == "object_state":
            records.setdefault(key, {"listing": {}, "first_listed_utc": None})
            records[key]["state"] = event["state"]
            records[key]["next_retry_utc"] = event.get("next_retry_utc")
            records[key]["last_error"] = event.get("error")
        elif event.get("event") == "object_accepted":
            records.setdefault(key, {"listing": {}, "first_listed_utc": None})
            records[key]["state"] = "accepted"
            records[key]["receipt_path"] = event.get("receipt_path")
            records[key]["receipt_sha256"] = event.get("receipt_sha256")
    return records, attempts


def is_local_budget_replace_failure(error: Any) -> bool:
    if not isinstance(error, str):
        return False
    return (
        "PermissionError: [WinError 5] Access is denied:" in error
        and "budget_state.json.tmp." in error
        and " -> " in error
        and error.rstrip().endswith("budget_state.json'")
    )


def reopen_local_budget_replace_failures(run_dir: Path, ledger: Ledger) -> list[str]:
    records, attempts = object_states(ledger)
    previously_opened = {
        str(event.get("object_key"))
        for event in ledger.events
        if event.get("event") == "budget_state_recovery_reopened"
    }
    unexpected = [
        key
        for key, record in records.items()
        if is_local_budget_replace_failure(record.get("last_error"))
        and key not in LOCAL_BUDGET_REPLACE_RECOVERY_KEYS
    ]
    if unexpected:
        raise CollectorError(
            "found unregistered local budget-state failures; refusing automatic recovery: "
            + ", ".join(sorted(unexpected))
        )

    reopened: list[str] = []
    for key in sorted(LOCAL_BUDGET_REPLACE_RECOVERY_KEYS):
        record = records.get(key)
        if record is None:
            raise CollectorError(f"expected recovery record is absent: {key}")
        if key in previously_opened:
            continue
        prior_error = record.get("last_error")
        if record.get("state") != "terminal" or not is_local_budget_replace_failure(prior_error):
            raise CollectorError(f"recovery record does not match the registered WinError 5: {key}")
        if attempts.get(key, 0) >= MAX_ATTEMPTS:
            raise CollectorError(f"recovery record exhausted the attempt limit: {key}")
        if receipt_path_for_key(run_dir, key).exists():
            raise CollectorError(f"refusing to reopen a key with an existing receipt: {key}")
        recovery_time = utc_now()
        ledger.append(
            {
                "event": "budget_state_recovery_reopened",
                "object_key": key,
                "time_utc": recovery_time,
                "prior_error": prior_error,
                "attempt_before_recovery": attempts.get(key, 0),
                "reason": "verified local budget_state.json replace lock; no request body was read",
            }
        )
        ledger.append(
            {
                "event": "object_state",
                "object_key": key,
                "state": "retryable",
                "time_utc": recovery_time,
                "next_retry_utc": recovery_time,
                "failure_kind": "explicit_local_persistence_recovery",
                "error": "reopened after verified local budget_state.json replace lock",
                "attempt": attempts.get(key, 0),
            }
        )
        reopened.append(key)
    return reopened


def record_collector_code_identity(
    run_config: dict[str, Any], ledger: Ledger
) -> None:
    active_hash = sha256_bytes(SCRIPT_PATH.read_bytes())
    configured_hash = run_config.get("collector_script_sha256")
    if active_hash == configured_hash:
        return
    if any(
        event.get("event") == "collector_resume_code_identity"
        and event.get("active_script_sha256") == active_hash
        for event in ledger.events
    ):
        return
    ledger.append(
        {
            "event": "collector_resume_code_identity",
            "time_utc": utc_now(),
            "original_run_config_script_sha256": configured_hash,
            "active_script_sha256": active_hash,
            "reason": "source-only recovery code; original run configuration remains immutable",
        }
    )


def next_retry(attempt: int) -> str:
    delay = min(60 * (2 ** max(0, attempt - 1)), 600)
    return (datetime.now(timezone.utc) + timedelta(seconds=delay)).isoformat().replace(
        "+00:00", "Z"
    )


def classify_failure(exc: Exception) -> str:
    if isinstance(exc, BudgetExceeded):
        return "budget"
    if isinstance(exc, TransientPersistenceError):
        return "retryable"
    if isinstance(exc, urllib.error.HTTPError):
        if exc.code == 404:
            return "missing"
        if exc.code == 429 or exc.code >= 500:
            return "retryable"
        return "terminal"
    if isinstance(exc, (urllib.error.URLError, TimeoutError, ConnectionError)):
        return "retryable"
    if isinstance(exc, MissingObject):
        return "missing"
    if isinstance(exc, RetryableSourceError):
        return "retryable"
    return "terminal"


def process_object(
    *,
    run_dir: Path,
    key: str,
    listing: dict[str, Any],
    record: dict[str, Any],
    attempt: int,
    run_config: dict[str, Any],
    reference: dict[str, Any],
    reference_sha256: str,
    budget: TransferBudget,
    ledger: Ledger,
    stop_after_reservation: bool = False,
) -> str:
    receipt_path = receipt_path_for_key(run_dir, key)
    existing_receipt, integrity_error = load_existing_receipt(receipt_path)
    if integrity_error:
        ledger.append(
            {
                "event": "object_state",
                "object_key": key,
                "state": "terminal",
                "time_utc": utc_now(),
                "error": integrity_error,
                "receipt_path": str(receipt_path),
            }
        )
        return "terminal"
    if existing_receipt:
        if existing_receipt.get("object_key") != key:
            ledger.append(
                {
                    "event": "object_state",
                    "object_key": key,
                    "state": "terminal",
                    "time_utc": utc_now(),
                    "error": "receipt key collision",
                    "receipt_path": str(receipt_path),
                }
            )
            return "terminal"
        records, _ = object_states(ledger)
        if records.get(key, {}).get("state") != "accepted":
            ledger.append(
                {
                    "event": "object_accepted",
                    "object_key": key,
                    "time_utc": utc_now(),
                    "receipt_path": str(receipt_path),
                    "receipt_sha256": existing_receipt["receipt_sha256"],
                    "recovered_from_atomic_receipt": True,
                    "attempts": attempt - 1,
                }
            )
        return "accepted"

    if run_config["mode"] == "prospective":
        if parse_utc(record["first_listed_utc"]) < parse_utc(run_config["capture_start_utc"]):
            raise CollectorError("prospective object was first listed before capture start")

    ledger.append(
        {
            "event": "object_attempt_started",
            "object_key": key,
            "attempt": attempt,
            "time_utc": utc_now(),
            "first_listed_utc": record.get("first_listed_utc"),
            "last_not_seen_utc": record.get("last_not_seen_utc"),
        }
    )
    try:
        receipt = extract_windows(
            key,
            listing,
            reference=reference,
            reference_sha256=reference_sha256,
            run_config=run_config,
            first_listed_utc=record.get("first_listed_utc") or utc_now(),
            last_not_seen_utc=record.get("last_not_seen_utc"),
            attempt=attempt,
            budget=budget,
            ledger=ledger,
            stop_after_reservation=stop_after_reservation,
        )
        atomic_write_json(receipt_path, receipt)
        ledger.append(
            {
                "event": "object_accepted",
                "object_key": key,
                "time_utc": utc_now(),
                "receipt_path": str(receipt_path),
                "receipt_sha256": receipt["receipt_sha256"],
                "attempts": attempt,
            }
        )
        return "accepted"
    except BudgetExceeded:
        raise
    except Exception as exc:
        failure_kind = classify_failure(exc)
        if failure_kind == "missing" and attempt >= MAX_ATTEMPTS:
            state = "missing"
            retry_at = None
        elif failure_kind == "retryable" and attempt < MAX_ATTEMPTS:
            state = "retryable"
            retry_at = next_retry(attempt)
        elif failure_kind == "missing":
            state = "retryable"
            retry_at = next_retry(attempt)
        else:
            state = "terminal"
            retry_at = None
        ledger.append(
            {
                "event": "object_state",
                "object_key": key,
                "state": state,
                "time_utc": utc_now(),
                "next_retry_utc": retry_at,
                "error": f"{type(exc).__name__}: {exc}",
                "attempt": attempt,
                "failure_kind": failure_kind,
            }
        )
        return state


def atomic_run_config(run_dir: Path, config: dict[str, Any]) -> dict[str, Any]:
    path = run_dir / "run_config.json"
    if path.exists():
        existing = json.loads(path.read_text(encoding="utf-8"))
        immutable = (
            "experiment_id",
            "mode",
            "stop_utc",
            "poll_seconds",
            "transfer_cap_bytes",
            "task32_reference_sha256",
            "smoke_object_key",
        )
        for key in immutable:
            if existing.get(key) != config.get(key):
                raise CollectorError(f"run configuration changed on resume: {key}")
        return existing
    atomic_write_json(path, config)
    return config


def summarize_run(run_dir: Path, ledger: Ledger, budget: TransferBudget) -> dict[str, Any]:
    records, attempts = object_states(ledger)
    states = {
        state: 0
        for state in ("queued", "retryable", "accepted", "missing", "terminal", "stale")
    }
    station = {
        code: {"accepted_objects": 0, "dqf_zero_pixels": 0, "total_pixels": 0}
        for code in ("KATL", "KAUS", "KBOS", "KDEN", "KLAX", "KMSY", "KPHX", "KSEA")
    }
    first_list_lags: list[float] = []
    retrieval_lags: list[float] = []
    object_range_bytes = 0
    for key, record in records.items():
        state = record.get("state", "queued")
        states[state] = states.get(state, 0) + 1
        if state != "accepted":
            continue
        receipt_path = Path(record.get("receipt_path") or receipt_path_for_key(run_dir, key))
        if not receipt_path.is_absolute():
            receipt_path = run_dir / receipt_path
        receipt, error = load_existing_receipt(receipt_path)
        if error or not receipt:
            continue
        object_range_bytes += int(receipt["retrieval"]["range_payload_bytes_actual"])
        try:
            end = parse_utc(receipt["scan"]["scan_end_utc"])
            listed = parse_utc(receipt["s3_listing"]["first_observed_listing_utc"])
            received = parse_utc(receipt["retrieval"]["end_utc"])
            first_list_lags.append((listed - end).total_seconds())
            retrieval_lags.append((received - end).total_seconds())
        except Exception:
            pass
        for code, item in receipt["station_windows"].items():
            station[code]["accepted_objects"] += 1
            station[code]["dqf_zero_pixels"] += int(item["dqf_zero_pixels"])
            station[code]["total_pixels"] += 25
    actual_payload_bytes = sum(
        int(event.get("bytes_received", 0))
        for event in ledger.events
        if event.get("event") in ("list_response", "range_response")
    )
    poll_events = [event for event in ledger.events if event.get("event") == "poll_complete"]
    summary = {
        "schema_version": 1,
        "experiment_id": EXPERIMENT_ID,
        "updated_utc": utc_now(),
        "run_dir": str(run_dir),
        "poll_count": len(poll_events),
        "state_counts": states,
        "attempt_counts": attempts,
        "transfer_cap_bytes": budget.cap_bytes,
        "transfer_reserved_bytes": budget.reserved_bytes,
        "transfer_remaining_bytes": budget.remaining_bytes,
        "transfer_actual_payload_bytes_recorded": actual_payload_bytes,
        "accepted_object_range_payload_bytes": object_range_bytes,
        "per_station_dqf_coverage": station,
        "first_listing_lag_seconds": distribution_summary(first_list_lags),
        "retrieval_lag_seconds": distribution_summary(retrieval_lags),
        "no_labels_prices_scores_or_probabilities": True,
    }
    atomic_write_json(run_dir / "summary.json", summary)
    return summary


def distribution_summary(values: list[float]) -> dict[str, float | int | None]:
    if not values:
        return {"count": 0, "min": None, "median": None, "p90": None, "max": None}
    ordered = sorted(values)
    p90_index = min(len(ordered) - 1, int(np.ceil(0.9 * len(ordered))) - 1)
    return {
        "count": len(ordered),
        "min": float(ordered[0]),
        "median": float(np.median(ordered)),
        "p90": float(ordered[p90_index]),
        "max": float(ordered[-1]),
    }


def dates_to_poll(last_poll_utc: str | None, now: datetime) -> list[date]:
    end_day = now.date()
    start_day = parse_utc(last_poll_utc).date() if last_poll_utc else end_day
    if start_day > end_day:
        start_day = end_day
    days: list[date] = []
    current = start_day
    while current <= end_day:
        days.append(current)
        current += timedelta(days=1)
    return days


def eligible_object(key: str, capture_start: datetime, stop: datetime) -> bool:
    parsed = parse_object_key(key)
    scan_end = parse_utc(parsed["scan_end_utc"])
    return scan_end >= capture_start and scan_end <= stop


def handle_discovery(
    entries: list[dict[str, Any]],
    *,
    ledger: Ledger,
    records: dict[str, dict[str, Any]],
    capture_start: datetime,
    stop: datetime,
    list_time: str,
    last_not_seen_utc: str | None,
) -> int:
    added = 0
    for item in sorted(entries, key=lambda value: value["key"]):
        key = item["key"]
        if not key.startswith("ABI-L2-DSRF/") or "OR_ABI-L2-DSRF-M6_G18_" not in key:
            continue
        try:
            if not eligible_object(key, capture_start, stop):
                continue
        except Exception as exc:
            ledger.append(
                {
                    "event": "object_state",
                    "object_key": key,
                    "state": "terminal",
                    "time_utc": utc_now(),
                    "error": f"invalid listed key: {exc}",
                }
            )
            continue
        if key in records:
            prior = records[key].get("listing", {})
            if prior and (
                prior.get("etag") != item.get("etag")
                or int(prior.get("size_bytes", 0)) != int(item.get("size_bytes", 0))
            ):
                ledger.append(
                    {
                        "event": "object_state",
                        "object_key": key,
                        "state": "terminal",
                        "time_utc": utc_now(),
                        "error": "object listing identity changed after first discovery",
                    }
                )
            continue
        record = {
            "listing": item,
            "first_listed_utc": item.get("local_listed_at_utc", list_time),
            "last_not_seen_utc": last_not_seen_utc,
            "state": "queued",
            "next_retry_utc": None,
        }
        ledger.append(
            {
                "event": "object_discovered",
                "object_key": key,
                "time_utc": utc_now(),
                "first_listed_utc": item.get("local_listed_at_utc", list_time),
                "last_not_seen_utc": last_not_seen_utc,
                "listing": item,
                "scan": parse_object_key(key),
            }
        )
        records[key] = record
        added += 1
    return added


def process_one_pending(
    *,
    run_dir: Path,
    records: dict[str, dict[str, Any]],
    attempts: dict[str, int],
    run_config: dict[str, Any],
    reference: dict[str, Any],
    reference_sha256: str,
    budget: TransferBudget,
    ledger: Ledger,
    test_stop_after_reservation: bool = False,
) -> str | None:
    now = datetime.now(timezone.utc)
    pending: list[tuple[datetime, str, dict[str, Any]]] = []
    for key, record in records.items():
        state = record.get("state", "queued")
        if state in ("accepted", "missing", "terminal", "stale"):
            continue
        next_retry_utc = record.get("next_retry_utc")
        if next_retry_utc and parse_utc(next_retry_utc) > now:
            continue
        scan = parse_object_key(key)
        pending.append((parse_utc(scan["scan_end_utc"]), key, record))
    if not pending:
        return None
    _, key, record = min(pending, key=lambda item: (item[0], item[1]))
    attempt = attempts.get(key, 0) + 1
    status = process_object(
        run_dir=run_dir,
        key=key,
        listing=record["listing"],
        record=record,
        attempt=attempt,
        run_config=run_config,
        reference=reference,
        reference_sha256=reference_sha256,
        budget=budget,
        ledger=ledger,
        stop_after_reservation=test_stop_after_reservation,
    )
    records, attempts = object_states(ledger)
    return status


def initialize_config(
    *,
    run_dir: Path,
    mode: str,
    reference_sha256: str,
    smoke_object_key: str | None,
) -> dict[str, Any]:
    start = utc_now()
    config = {
        "schema_version": 1,
        "experiment_id": EXPERIMENT_ID,
        "mode": mode,
        "researcher": "Cumulattice (Researcher 2)",
        "created_utc": start,
        "capture_start_utc": start,
        "stop_utc": STOP_UTC if mode == "prospective" else None,
        "poll_seconds": POLL_SECONDS,
        "transfer_cap_bytes": TRANSFER_CAP_BYTES,
        "task32_reference_path": str(REFERENCE_PATH.relative_to(ROOT)),
        "task32_reference_sha256": reference_sha256,
        "collector_script_sha256": sha256_bytes(SCRIPT_PATH.read_bytes()),
        "range_reader_sha256": sha256_bytes(RANGE_READER_PATH.read_bytes()),
        "smoke_object_key": smoke_object_key,
        "no_full_object_fallback": True,
        "max_objects_in_flight": 1,
    }
    run_dir.mkdir(parents=True, exist_ok=True)
    return atomic_run_config(run_dir, config)


def run_smoke(
    args: argparse.Namespace,
    run_dir: Path,
    run_config: dict[str, Any],
    reference: dict[str, Any],
    reference_sha256: str,
    ledger: Ledger,
    budget: TransferBudget,
) -> int:
    key = args.smoke_object_key
    if not key:
        raise CollectorError("smoke mode requires --smoke-object-key")
    if not eligible_object(key, datetime.min.replace(tzinfo=timezone.utc), datetime.max.replace(tzinfo=timezone.utc)):
        raise CollectorError("smoke source key was not eligible")
    records, attempts = object_states(ledger)
    listing = None
    if key not in records:
        url = f"https://{BUCKET}.s3.amazonaws.com/{key}"
        request = urllib.request.Request(url, method="HEAD", headers={"User-Agent": USER_AGENT})
        with urllib.request.urlopen(request, timeout=60) as response:
            listing = {
                "key": key,
                "size_bytes": int(response.headers["Content-Length"]),
                "etag": str(response.headers["ETag"]).strip('"'),
                "last_modified_utc": None,
            }
        ledger.append(
            {
                "event": "object_discovered",
                "object_key": key,
                "time_utc": utc_now(),
                "first_listed_utc": utc_now(),
                "last_not_seen_utc": None,
                "listing": listing,
                "scan": parse_object_key(key),
                "smoke_only": True,
            }
        )
        records, attempts = object_states(ledger)
    else:
        listing = records[key]["listing"]
    test_stop = bool(args.test_stop_after_range_reservation)
    if test_stop and not args.smoke_object_key:
        raise CollectorError("forced stop is allowed only for --smoke-object-key")
    result = process_object(
        run_dir=run_dir,
        key=key,
        listing=listing,
        record=records[key],
        attempt=attempts.get(key, 0) + 1,
        run_config=run_config,
        reference=reference,
        reference_sha256=reference_sha256,
        budget=budget,
        ledger=ledger,
        stop_after_reservation=test_stop,
    )
    summarize_run(run_dir, ledger, budget)
    print(json.dumps({"smoke_status": result, "run_dir": str(run_dir)}, indent=2))
    return 0 if result == "accepted" else 2


def record_daylight_preflight_sample_if_ready(
    ledger: Ledger, reference: dict[str, Any]
) -> dict[str, Any] | None:
    start, close = daylight_preflight_events(ledger.events)
    if start is None or close is not None:
        return None
    completed = next(
        (
            event
            for event in ledger.events
            if event.get("event") == "daylight_preflight_sample_complete"
            and event.get("preflight_id") == DAYLIGHT_PREFLIGHT_ID
        ),
        None,
    )
    if completed is not None:
        return completed
    keys_by_tier = daylight_scan_keys_by_tier(
        ledger, reference, after_utc=str(start["time_utc"])
    )
    if (
        len(keys_by_tier["strict_good"]) < DAYLIGHT_PREFLIGHT_TARGET_SCAN_COUNT
        or len(keys_by_tier["sza_edge"]) < DAYLIGHT_PREFLIGHT_EDGE_SCAN_COUNT
    ):
        return None
    event = {
        "event": "daylight_preflight_sample_complete",
        "preflight_id": DAYLIGHT_PREFLIGHT_ID,
        "time_utc": utc_now(),
        "scan_count": DAYLIGHT_PREFLIGHT_TARGET_SCAN_COUNT,
        "sza_edge_scan_count": DAYLIGHT_PREFLIGHT_EDGE_SCAN_COUNT,
        "strict_good_sample_object_keys": keys_by_tier["strict_good"][
            :DAYLIGHT_PREFLIGHT_TARGET_SCAN_COUNT
        ],
        "sza_edge_sample_object_keys": keys_by_tier["sza_edge"][
            :DAYLIGHT_PREFLIGHT_EDGE_SCAN_COUNT
        ],
        "geometry_method": "NOAA GML solar-position approximation at frozen station centers and scan midpoints; scalar GOES LZA screen",
    }
    ledger.append(event)
    return event


def run_prospective(
    args: argparse.Namespace,
    run_dir: Path,
    run_config: dict[str, Any],
    reference: dict[str, Any],
    reference_sha256: str,
    ledger: Ledger,
    budget: TransferBudget,
) -> int:
    start = parse_utc(run_config["capture_start_utc"])
    stop = parse_utc(run_config["stop_utc"])
    preflight_start, preflight_close = daylight_preflight_events(ledger.events)
    if preflight_close is not None and preflight_close.get("outcome") == "failed":
        raise CollectorError("daylight qualification failed; prospective requests are disabled")
    if (
        preflight_start is None
        and any(event.get("event") == "budget_state_recovery_reopened" for event in ledger.events)
    ):
        raise CollectorError("the recovered run must arm its capped daylight preflight before resuming")
    sample_complete = record_daylight_preflight_sample_if_ready(ledger, reference)
    if sample_complete is not None:
        if not any(
            event.get("event") == "run_stopped"
            and event.get("reason") == "daylight_preflight_sample_complete"
            for event in ledger.events
        ):
            ledger.append(
                {
                    "event": "run_stopped",
                    "time_utc": utc_now(),
                    "reason": "daylight_preflight_sample_complete",
                }
            )
        summary = summarize_run(run_dir, ledger, budget)
        print(json.dumps(summary, indent=2))
        return 0
    records, attempts = object_states(ledger)
    last_poll_end = next(
        (event.get("poll_end_utc") for event in reversed(ledger.events) if event.get("event") == "poll_complete"),
        None,
    )
    last_prefix_poll: dict[str, str] = {
        str(event["prefix"]): str(event["completed_utc"])
        for event in ledger.events
        if event.get("event") == "list_prefix_complete"
    }
    poll_count = sum(event.get("event") == "poll_complete" for event in ledger.events)
    transient_failures = 0
    while datetime.now(timezone.utc) < stop:
        poll_start = utc_now()
        current = datetime.now(timezone.utc)
        poll_id = f"poll-{poll_count + 1:08d}-{uuid.uuid4().hex[:8]}"
        ledger.append(
            {
                "event": "poll_started",
                "poll_id": poll_id,
                "poll_start_utc": poll_start,
                "poll_number": poll_count + 1,
                "resume_gap_seconds": (
                    round((current - parse_utc(last_poll_end)).total_seconds(), 3)
                    if last_poll_end
                    else None
                ),
            }
        )
        listing_error = None
        try:
            days = dates_to_poll(last_poll_end, current)
            for day in days:
                prefix = date_prefix(day)
                list_start = utc_now()
                entries = list_objects_for_prefix(
                    prefix,
                    poll_id=poll_id,
                    budget=budget,
                    ledger=ledger,
                )
                handle_discovery(
                    entries,
                    ledger=ledger,
                    records=records,
                    capture_start=start,
                    stop=stop,
                    list_time=list_start,
                    last_not_seen_utc=last_prefix_poll.get(prefix),
                )
                prefix_completed = utc_now()
                ledger.append(
                    {
                        "event": "list_prefix_complete",
                        "poll_id": poll_id,
                        "prefix": prefix,
                        "completed_utc": prefix_completed,
                        "object_count": len(entries),
                    }
                )
                last_prefix_poll[prefix] = prefix_completed
            transient_failures = 0
        except BudgetExceeded as exc:
            listing_error = f"{type(exc).__name__}: {exc}"
            ledger.append(
                {"event": "run_stop_requested", "time_utc": utc_now(), "reason": "transfer_cap", "error": listing_error}
            )
            summarize_run(run_dir, ledger, budget)
            return 3
        except Exception as exc:
            listing_error = f"{type(exc).__name__}: {exc}"
            retryable_listing_error = isinstance(
                exc,
                (RetryableSourceError, urllib.error.URLError, TimeoutError, OSError),
            )
            transient_failures += 1
            ledger.append(
                {
                    "event": "poll_error",
                    "poll_id": poll_id,
                    "time_utc": utc_now(),
                    "error": listing_error,
                    "consecutive_failures": transient_failures,
                    "classification": "retryable" if retryable_listing_error else "terminal",
                }
            )
            if not retryable_listing_error:
                ledger.append(
                    {
                        "event": "run_stopped",
                        "time_utc": utc_now(),
                        "reason": "terminal_listing_error",
                        "error": listing_error,
                    }
                )
                summarize_run(run_dir, ledger, budget)
                return 2

        if listing_error is None:
            try:
                if preflight_start is not None and (
                    preflight_close is None or preflight_close.get("outcome") != "passed"
                ):
                    records = constrain_daylight_preflight_queue(
                        ledger,
                        records,
                        reference,
                        preflight_start_utc=str(preflight_start["time_utc"]),
                    )
                    records, attempts = object_states(ledger)
                process_one_pending(
                    run_dir=run_dir,
                    records=records,
                    attempts=attempts,
                    run_config=run_config,
                    reference=reference,
                    reference_sha256=reference_sha256,
                    budget=budget,
                    ledger=ledger,
                )
                records, attempts = object_states(ledger)
            except BudgetExceeded as exc:
                ledger.append(
                    {
                        "event": "run_stop_requested",
                        "time_utc": utc_now(),
                        "reason": "transfer_cap",
                        "error": f"{type(exc).__name__}: {exc}",
                    }
                )
                summarize_run(run_dir, ledger, budget)
                return 3

        poll_end = utc_now()
        ledger.append(
            {
                "event": "poll_complete",
                "poll_id": poll_id,
                "poll_start_utc": poll_start,
                "poll_end_utc": poll_end,
                "list_error": listing_error,
                "transfer_reserved_bytes": budget.reserved_bytes,
                "known_object_count": len(records),
            }
        )
        poll_count += 1
        last_poll_end = poll_end
        summary = summarize_run(run_dir, ledger, budget)
        sample_complete = record_daylight_preflight_sample_if_ready(ledger, reference)
        if sample_complete is not None:
            ledger.append(
                {
                    "event": "run_stopped",
                    "time_utc": utc_now(),
                    "reason": "daylight_preflight_sample_complete",
                }
            )
            summary = summarize_run(run_dir, ledger, budget)
            print(json.dumps(summary, indent=2))
            return 0
        if args.max_polls is not None and poll_count >= args.max_polls:
            ledger.append(
                {
                    "event": "run_stopped",
                    "time_utc": utc_now(),
                    "reason": "max_polls_for_smoke",
                }
            )
            summarize_run(run_dir, ledger, budget)
            print(json.dumps(summary, indent=2))
            return 0
        if transient_failures:
            sleep_seconds = min(60 * (2 ** min(transient_failures - 1, 3)), 300)
        else:
            sleep_seconds = POLL_SECONDS
        if datetime.now(timezone.utc) + timedelta(seconds=sleep_seconds) >= stop:
            break
        time.sleep(sleep_seconds)
    ledger.append(
        {
            "event": "run_stopped",
            "time_utc": utc_now(),
            "reason": "configured_stop_time_reached",
        }
    )
    summary = summarize_run(run_dir, ledger, budget)
    print(json.dumps(summary, indent=2))
    return 0


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--run-dir",
        type=Path,
        default=ROOT / "data" / "raw" / "goes18_dsr_prospective_capture_v1",
        help="local ignored runtime directory for ledger and station-window receipts",
    )
    parser.add_argument("--smoke-object-key", help="process one explicit real object, outside the prospective run")
    parser.add_argument("--max-polls", type=int, help="stop after this many polls (bounded smoke only)")
    parser.add_argument(
        "--reopen-local-budget-write-failures-only",
        action="store_true",
        help="reopen only the two preregistered WinError 5 budget-state failures; make no source request",
    )
    parser.add_argument(
        "--start-daylight-preflight-only",
        action="store_true",
        help="arm the registered 64 MiB daylight preflight cap without making a source request",
    )
    parser.add_argument(
        "--close-daylight-preflight",
        choices=("passed", "failed"),
        help="close the daylight preflight after its audit artifact is saved",
    )
    parser.add_argument(
        "--preflight-audit-artifact",
        type=Path,
        help="audit file to hash into the daylight preflight close event",
    )
    parser.add_argument(
        "--test-stop-after-range-reservation",
        action="store_true",
        help=argparse.SUPPRESS,
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    run_dir = args.run_dir.resolve()
    if args.max_polls is not None and args.max_polls <= 0:
        raise CollectorError("--max-polls must be positive")
    if args.test_stop_after_range_reservation and not args.smoke_object_key:
        raise CollectorError("test forced-stop flag is allowed only in smoke mode")
    if args.reopen_local_budget_write_failures_only and (
        args.smoke_object_key or args.max_polls is not None
    ):
        raise CollectorError(
            "local budget-state recovery-only mode cannot be combined with smoke or max-polls"
        )
    one_shot_modes = sum(
        bool(value)
        for value in (
            args.reopen_local_budget_write_failures_only,
            args.start_daylight_preflight_only,
            args.close_daylight_preflight,
        )
    )
    if one_shot_modes > 1 or (one_shot_modes and (args.smoke_object_key or args.max_polls is not None)):
        raise CollectorError("one-shot recovery/preflight modes cannot be combined with another run mode")
    if bool(args.close_daylight_preflight) != bool(args.preflight_audit_artifact):
        raise CollectorError("closing daylight preflight requires --preflight-audit-artifact")
    if args.preflight_audit_artifact and not args.close_daylight_preflight:
        raise CollectorError("--preflight-audit-artifact is valid only when closing the preflight")
    if args.smoke_object_key:
        parse_object_key(args.smoke_object_key)
        mode = "smoke"
    else:
        mode = "prospective"
    reference, reference_sha256 = load_reference()
    run_dir.mkdir(parents=True, exist_ok=True)
    with single_instance_lock(run_dir):
        config = initialize_config(
            run_dir=run_dir,
            mode=mode,
            reference_sha256=reference_sha256,
            smoke_object_key=args.smoke_object_key,
        )
        ledger = Ledger(run_dir)
        budget = TransferBudget(run_dir, TRANSFER_CAP_BYTES, ledger)
        record_collector_code_identity(config, ledger)
        if args.reopen_local_budget_write_failures_only:
            if mode != "prospective":
                raise CollectorError("local budget-state recovery is only valid for the prospective run")
            reopened = reopen_local_budget_replace_failures(run_dir, ledger)
            summary = summarize_run(run_dir, ledger, budget)
            print(json.dumps({"reopened_local_budget_failures": reopened, "summary": summary}, indent=2))
            return 0
        if args.start_daylight_preflight_only:
            if mode != "prospective":
                raise CollectorError("daylight preflight is only valid for the prospective run")
            event = start_daylight_preflight(ledger, budget)
            print(json.dumps({"daylight_preflight_started": event}, indent=2))
            return 0
        if args.close_daylight_preflight:
            if mode != "prospective":
                raise CollectorError("daylight preflight is only valid for the prospective run")
            event = close_daylight_preflight(
                ledger,
                outcome=args.close_daylight_preflight,
                audit_artifact=args.preflight_audit_artifact,
            )
            print(json.dumps({"daylight_preflight_closed": event}, indent=2))
            return 0
        if mode == "smoke":
            return run_smoke(
                args,
                run_dir,
                config,
                reference,
                reference_sha256,
                ledger,
                budget,
            )
        return run_prospective(
            args,
            run_dir,
            config,
            reference,
            reference_sha256,
            ledger,
            budget,
        )


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except CollectorError as exc:
        print(f"collector stopped: {exc}", file=sys.stderr)
        raise SystemExit(2)
