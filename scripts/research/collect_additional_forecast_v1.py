"""Local-only resumable collector for additional archived forecast sources.

V1 implements the NOAA/MDL GFS LAMP/LAV monthly all-station archive. The
historical archive object's Last-Modified timestamp is preserved only as source
identity; it is never promoted to a historical first-publication certificate.

The same CLI entry point is used for inventory, bounded smoke/endurance runs,
full collection, resume, corruption recovery, idempotence checks, and live
current-source discovery.
"""

from __future__ import annotations

import argparse
import calendar
import ctypes
import gzip
import hashlib
import json
import os
import random
import re
import shutil
import signal
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Any, Iterable
from urllib.parse import urljoin

import requests


ROOT = Path(__file__).resolve().parent.parent.parent
DEFAULT_CONFIG = (
    ROOT / "configs/additional_forecast_collection_v1_lamp_lav_full_source.json"
)
DEFAULT_PLAN = (
    ROOT
    / "reports/research/additional_forecast_collection_v1/frozen_collection_plan_full_source.json"
)
SCHEMA_VERSION = 1
EXTRACTED_RECORD_SCHEMA_VERSION = 2
CURRENT_EXTRACTED_DIRECTORY = f"extracted_v{EXTRACTED_RECORD_SCHEMA_VERSION}"
UTC = timezone.utc
STOP_REQUESTED = threading.Event()
LEDGER_LOCK = threading.RLock()

# Parser-semantic exceptions discovered after the source plan was frozen. These
# are exact source-field allowlist entries, not source-scope changes; acceptance
# records bind the semantics through parser_version_commit.
PARSER_KNOWN_SOURCE_ANOMALIES: tuple[dict[str, Any], ...] = (
    {
        "source_filename": "lmp_lavtxt.202308.0230z.gz",
        "station": "KLAX",
        "model_initialization_utc": "2023-08-20T02:30:00Z",
        "horizon_index": 17,
        "raw_token": "215",
        "action": "preserve_as_null",
        "classification": "upstream_invalid_numeric",
        "evidence": (
            "Archived fixed-width KLAX TMP field is literally 215; the adjacent "
            "01:30Z cycle forecasts 73F for the corresponding 20Z valid hour."
        ),
    },
    {
        "source_filename": "lmp_lavtxt.202309.1530z.gz",
        "station": "KLAS",
        "model_initialization_utc": "2023-09-01T15:30:00Z",
        "horizon_index": 4,
        "raw_token": "226",
        "action": "preserve_as_null",
        "classification": "upstream_invalid_numeric",
        "evidence": (
            "Archived fixed-width KLAS TMP field is literally 226 at the 20Z "
            "valid hour; it is one of exactly two configured-bound violations "
            "among the 15,000 canonical TMP fields in this monthly object."
        ),
    },
    {
        "source_filename": "lmp_lavtxt.202309.1530z.gz",
        "station": "KLAS",
        "model_initialization_utc": "2023-09-01T15:30:00Z",
        "horizon_index": 5,
        "raw_token": "436",
        "action": "preserve_as_null",
        "classification": "upstream_invalid_numeric",
        "evidence": (
            "Archived fixed-width KLAS TMP field is literally 436 at the 21Z "
            "valid hour; it is one of exactly two configured-bound violations "
            "among the 15,000 canonical TMP fields in this monthly object."
        ),
    },
    {
        "source_filename": "lmp_lavtxt.202309.1630z.gz",
        "station": "KLAS",
        "model_initialization_utc": "2023-09-01T16:30:00Z",
        "horizon_index": 3,
        "raw_token": "256",
        "action": "preserve_as_null",
        "classification": "upstream_invalid_numeric",
        "evidence": (
            "Archived fixed-width KLAS TMP field is literally 256 at the 20Z "
            "valid hour; it is the only configured-bound violation among the "
            "15,000 canonical TMP fields in this monthly object."
        ),
    },
    {
        "source_filename": "lmp_lavtxt.202309.1730z.gz",
        "station": "KLAS",
        "model_initialization_utc": "2023-09-01T17:30:00Z",
        "horizon_index": 2,
        "raw_token": "176",
        "action": "preserve_as_null",
        "classification": "upstream_invalid_numeric",
        "evidence": (
            "Archived fixed-width KLAS TMP field is literally 176 at the 20Z "
            "valid hour; it is the only configured-bound violation among the "
            "15,000 canonical TMP fields in this monthly object."
        ),
    },
    {
        "source_filename": "lmp_lavtxt.202309.2030z.gz",
        "station": "KLAS",
        "model_initialization_utc": "2023-09-02T20:30:00Z",
        "horizon_index": 3,
        "raw_token": "168",
        "action": "preserve_as_null",
        "classification": "upstream_invalid_numeric",
        "evidence": (
            "Archived fixed-width KLAS TMP field is literally 168; it is the "
            "only configured-bound violation among the 15,000 canonical TMP "
            "fields in this monthly object."
        ),
    },
    {
        "source_filename": "lmp_lavtxt.202309.2330z.gz",
        "station": "KLAS",
        "model_initialization_utc": "2023-09-02T23:30:00Z",
        "horizon_index": 2,
        "raw_token": "206",
        "action": "preserve_as_null",
        "classification": "upstream_invalid_numeric",
        "evidence": (
            "Archived fixed-width KLAS TMP field is literally 206; it is the "
            "only configured-bound violation among the 15,000 canonical TMP "
            "fields in this monthly object."
        ),
    },
)

HEADER_RE = re.compile(
    r"^\s*(?P<station>K[A-Z0-9]{3})\s+GFS LAMP GUIDANCE\s+"
    r"(?P<month>\d{1,2})/(?P<day>\d{1,2})/(?P<year>\d{4})\s+"
    r"(?P<hhmm>\d{4}) UTC\s*$"
)
ARCHIVE_NAME_RE = re.compile(
    r"^lmp_lavtxt\.(?P<yyyymm>\d{6})\.(?P<hour>\d{2})30z\.gz$"
)


class CollectionError(RuntimeError):
    def __init__(self, classification: str, message: str) -> None:
        super().__init__(message)
        self.classification = classification


class PlannedInterruption(RuntimeError):
    pass


@dataclass(frozen=True)
class HttpIdentity:
    status: int
    etag: str
    last_modified_utc: str
    content_length: int
    captured_at_utc: str


def utc_now() -> datetime:
    return datetime.now(UTC)


def iso_utc(value: datetime) -> str:
    return value.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def canonical_bytes(value: Any) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":")).encode("utf-8")


def sha256_bytes(payload: bytes) -> str:
    return hashlib.sha256(payload).hexdigest()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def git_commit() -> str:
    try:
        return subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=ROOT, text=True
        ).strip()
    except Exception:
        return "unavailable"


def peak_process_memory_bytes() -> int | None:
    """Return process peak working-set/RSS bytes when the platform exposes it."""
    if os.name == "nt":
        class PROCESS_MEMORY_COUNTERS(ctypes.Structure):
            _fields_ = [
                ("cb", ctypes.c_ulong),
                ("PageFaultCount", ctypes.c_ulong),
                ("PeakWorkingSetSize", ctypes.c_size_t),
                ("WorkingSetSize", ctypes.c_size_t),
                ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                ("PagefileUsage", ctypes.c_size_t),
                ("PeakPagefileUsage", ctypes.c_size_t),
            ]
        counters = PROCESS_MEMORY_COUNTERS()
        counters.cb = ctypes.sizeof(counters)
        get_current_process = ctypes.windll.kernel32.GetCurrentProcess
        get_current_process.restype = ctypes.c_void_p
        get_process_memory_info = ctypes.windll.psapi.GetProcessMemoryInfo
        get_process_memory_info.argtypes = [
            ctypes.c_void_p,
            ctypes.POINTER(PROCESS_MEMORY_COUNTERS),
            ctypes.c_ulong,
        ]
        get_process_memory_info.restype = ctypes.c_int
        ok = get_process_memory_info(
            get_current_process(),
            ctypes.byref(counters),
            counters.cb,
        )
        return int(counters.PeakWorkingSetSize) if ok else None
    try:
        import resource

        rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        # Linux reports KiB; macOS reports bytes.
        return int(rss * 1024 if sys.platform.startswith("linux") else rss)
    except Exception:
        return None


def load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def load_config(path: Path) -> dict[str, Any]:
    config = load_json(path)
    if config.get("local_only") is not True:
        raise ValueError("additional forecast V1 must remain local_only=true")
    return config


def load_stations(config: dict[str, Any]) -> list[str]:
    path = ROOT / str(config["station_catalog"])
    raw = path.read_text(encoding="utf-8").strip()
    stations = [item.strip() for item in raw.split(",") if item.strip()]
    if len(stations) != 20 or len(set(stations)) != 20:
        raise ValueError("canonical station catalog must contain 20 unique stations")
    if any(not re.fullmatch(r"K[A-Z0-9]{3}", item) for item in stations):
        raise ValueError("invalid canonical station identifier")
    return stations


def month_values(start: str, end: str) -> list[str]:
    start_dt = datetime.strptime(start, "%Y-%m").replace(tzinfo=UTC)
    end_dt = datetime.strptime(end, "%Y-%m").replace(tzinfo=UTC)
    if end_dt < start_dt:
        raise ValueError("end month precedes start month")
    result: list[str] = []
    cursor = start_dt
    while cursor <= end_dt:
        result.append(cursor.strftime("%Y%m"))
        cursor = (cursor.replace(day=28) + timedelta(days=4)).replace(day=1)
    return result


def object_id(year_month: str, hour: int) -> str:
    return f"lamp_lav/{year_month}/{hour:02d}30"


def archive_filename(config: dict[str, Any], year_month: str, hour: int) -> str:
    return str(config["source"]["archive_filename_template"]).format(
        year_month=year_month, hour=hour
    )


def source_url(config: dict[str, Any], year_month: str, hour: int) -> str:
    return (
        str(config["source"]["archive_base_url"]).rstrip("/")
        + "/"
        + archive_filename(config, year_month, hour)
    )


def build_session(config: dict[str, Any]) -> requests.Session:
    session = requests.Session()
    session.headers.update(
        {
            "User-Agent": str(config["network"]["user_agent"]),
            "Accept-Encoding": "identity",
        }
    )
    return session


def parse_http_identity(
    response: requests.Response, *, require_etag: bool = True
) -> HttpIdentity:
    etag = str(response.headers.get("ETag") or "").strip()
    last_modified = str(response.headers.get("Last-Modified") or "").strip()
    length_raw = str(response.headers.get("Content-Length") or "").strip()
    if require_etag and not etag:
        raise CollectionError("source_identity_invalid", "missing ETag")
    if not last_modified:
        raise CollectionError("source_identity_invalid", "missing Last-Modified")
    try:
        modified = parsedate_to_datetime(last_modified).astimezone(UTC)
    except Exception as exc:
        raise CollectionError(
            "source_identity_invalid", "invalid Last-Modified"
        ) from exc
    try:
        length = int(length_raw)
    except ValueError as exc:
        raise CollectionError(
            "source_identity_invalid", "missing/invalid Content-Length"
        ) from exc
    if length <= 0:
        raise CollectionError("source_identity_invalid", "non-positive Content-Length")
    return HttpIdentity(
        status=int(response.status_code),
        etag=etag,
        last_modified_utc=iso_utc(modified),
        content_length=length,
        captured_at_utc=iso_utc(utc_now()),
    )


def request_with_retries(
    config: dict[str, Any], method: str, url: str, *, stream: bool = False
) -> tuple[requests.Response, int]:
    attempts = int(config["network"]["request_attempts"])
    backoff = float(config["network"]["retry_backoff_seconds"])
    jitter = float(config["network"]["retry_jitter_seconds"])
    timeout = (
        int(config["network"]["connect_timeout_seconds"]),
        int(config["network"]["read_timeout_seconds"]),
    )
    last_error: Exception | None = None
    for attempt in range(1, attempts + 1):
        if STOP_REQUESTED.is_set():
            raise PlannedInterruption("stop requested before network request")
        try:
            response = build_session(config).request(
                method, url, timeout=timeout, stream=stream, allow_redirects=True
            )
        except requests.RequestException as exc:
            last_error = exc
            response = None
        if response is not None:
            if response.status_code == 404:
                raise CollectionError("source_not_listed", f"HTTP 404: {url}")
            if response.status_code < 400:
                return response, attempt
            if response.status_code not in {408, 425, 429, 500, 502, 503, 504}:
                raise CollectionError(
                    "source_request_failed",
                    f"non-retryable HTTP {response.status_code}: {url}",
                )
            last_error = CollectionError(
                "source_request_failed", f"retryable HTTP {response.status_code}: {url}"
            )
        if attempt < attempts:
            time.sleep(backoff * (2 ** (attempt - 1)) + random.random() * jitter)
    raise CollectionError(
        "source_request_failed", f"request attempts exhausted: {url}: {last_error}"
    )


def head_identity(config: dict[str, Any], url: str) -> tuple[HttpIdentity, int]:
    response, attempts = request_with_retries(config, "HEAD", url)
    if response.status_code != 200:
        raise CollectionError(
            "source_request_failed", f"HEAD returned {response.status_code}: {url}"
        )
    return parse_http_identity(response), attempts


def plan_digest(plan: dict[str, Any]) -> str:
    unsigned = dict(plan)
    unsigned.pop("plan_sha256", None)
    return sha256_bytes(canonical_bytes(unsigned))


def verify_plan(plan: dict[str, Any]) -> None:
    expected = str(plan.get("plan_sha256") or "")
    actual = plan_digest(plan)
    if not expected or expected != actual:
        raise ValueError(f"plan hash mismatch: expected={expected!r} actual={actual}")
    ids = [str(item["object_id"]) for item in plan["objects"]]
    if len(ids) != len(set(ids)):
        raise ValueError("plan contains duplicate object IDs")


def parse_object_argument(value: str) -> tuple[str, int]:
    match = re.fullmatch(r"(\d{6})-(\d{2})30", value)
    if not match:
        raise argparse.ArgumentTypeError("object must look like YYYYMM-HH30")
    year_month = match.group(1)
    hour = int(match.group(2))
    if hour < 0 or hour > 23:
        raise argparse.ArgumentTypeError("invalid hour")
    return year_month, hour


def inventory_plan(
    config: dict[str, Any],
    config_path: Path,
    selected: list[tuple[str, int]] | None = None,
    extracted_ratio: float | None = None,
    throughput_bps: float | None = None,
) -> dict[str, Any]:
    stations = load_stations(config)
    station_path = ROOT / str(config["station_catalog"])
    if selected:
        specs = list(selected)
    else:
        months = month_values(
            str(config["history"]["start_month"]),
            str(config["history"]["end_month"]),
        )
        specs = [
            (month, int(hour))
            for month in months
            for hour in config["source"]["archive_hours_utc"]
        ]
    seen: set[tuple[str, int]] = set()
    for spec in specs:
        if spec in seen:
            raise ValueError(f"duplicate requested object {spec}")
        seen.add(spec)
    results: dict[tuple[str, int], tuple[HttpIdentity, int]] = {}
    errors: list[str] = []

    def one(spec: tuple[str, int]) -> tuple[tuple[str, int], HttpIdentity, int]:
        month, hour = spec
        identity, attempts = head_identity(config, source_url(config, month, hour))
        return spec, identity, attempts

    workers = int(config["network"]["inventory_worker_count"])
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = [pool.submit(one, spec) for spec in specs]
        for future in as_completed(futures):
            try:
                spec, identity, attempts = future.result()
                results[spec] = (identity, attempts)
            except Exception as exc:
                errors.append(f"{type(exc).__name__}:{exc}")
    if errors:
        raise CollectionError(
            "inventory_incomplete", f"{len(errors)} inventory failures; first={errors[0]}"
        )
    objects: list[dict[str, Any]] = []
    total_source_bytes = 0
    total_head_attempts = 0
    for month, hour in specs:
        identity, attempts = results[(month, hour)]
        filename = archive_filename(config, month, hour)
        total_source_bytes += identity.content_length
        total_head_attempts += attempts
        objects.append(
            {
                "object_id": object_id(month, hour),
                "year_month": month,
                "archive_hour_utc": hour,
                "archive_nominal_minute": 30,
                "source_filename": filename,
                "source_url": source_url(config, month, hour),
                "source_http_status": identity.status,
                "source_etag": identity.etag,
                "source_last_modified_utc": identity.last_modified_utc,
                "source_content_length": identity.content_length,
                "inventory_captured_at_utc": identity.captured_at_utc,
            }
        )
    expected_extracted = (
        int(round(total_source_bytes * extracted_ratio))
        if extracted_ratio is not None
        else None
    )
    expected_seconds = (
        float(total_source_bytes / throughput_bps)
        if throughput_bps is not None and throughput_bps > 0
        else None
    )
    history = config["history"]
    plan: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "plan_id": str(config["collection_id"]),
        "created_at_utc": iso_utc(utc_now()),
        "status": "FROZEN_BEFORE_COLLECTION" if not selected else "BOUNDED_TEST_PLAN",
        "local_only": True,
        "source_family": str(config["source"]["family"]),
        "source_product": str(config["source"]["product"]),
        "config_path": str(config_path.relative_to(ROOT)).replace("\\", "/"),
        "config_sha256": sha256_file(config_path),
        "station_catalog_path": str(station_path.relative_to(ROOT)).replace("\\", "/"),
        "station_catalog_sha256": sha256_file(station_path),
        "stations": stations,
        "event_date_start": str(history["event_date_start"]),
        "event_date_end": str(history["event_date_end"]),
        "collection_scope": str(history.get("collection_scope", "legacy_decision_slice")),
        "source_cycle_policy": str(history.get("source_cycle_policy", "")),
        "decision_selection_policy": str(history.get("decision_selection_policy", "")),
        "legacy_scope_correction": str(history.get("legacy_scope_correction", "")),
        "legacy_decision_focus_local": history.get("decision_focus_local"),
        "supersedes_plan_sha256": [
            str(config["supersedes_plan_sha256"])
        ]
        if config.get("supersedes_plan_sha256")
        else [],
        "variables": config["variables"],
        "source_archive_hours_utc": sorted({int(item[1]) for item in specs}),
        "object_count": len(objects),
        "expected_source_bytes": total_source_bytes,
        "estimated_extracted_bytes": expected_extracted,
        "measured_throughput_assumption_bytes_per_second": throughput_bps,
        "estimated_download_seconds_at_measured_rate": expected_seconds,
        "conservative_runtime_seconds": (
            expected_seconds * 1.75 if expected_seconds is not None else None
        ),
        "inventory_head_attempts": total_head_attempts,
        "availability_certified": bool(config["source"]["availability_certified"]),
        "availability_note": str(config["source"]["availability_note"]),
        "resume_rules": {
            "temporary_suffix": str(config["storage"]["temporary_suffix"]),
            "validate_size_and_sha256_before_skip": True,
            "source_identity_drift": "fail_closed",
            "plan_hash_mismatch": "fail_closed",
            "existing_invalid_or_partial_file": "move_to_append_only_quarantine_then_recover",
            "overwrite_existing_files": False,
        },
        "objects": objects,
    }
    plan["plan_sha256"] = plan_digest(plan)
    return plan


def save_plan(plan: dict[str, Any], path: Path) -> None:
    verify_plan(plan)
    if path.exists():
        existing = load_json(path)
        if existing != plan:
            raise FileExistsError(f"refusing to overwrite different plan: {path}")
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".part")
    if tmp.exists():
        raise FileExistsError(f"temporary plan already exists: {tmp}")
    tmp.write_text(json.dumps(plan, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def parse_archive_nominal(filename: str, header_date: datetime) -> datetime:
    match = ARCHIVE_NAME_RE.fullmatch(filename)
    if not match:
        raise CollectionError("source_identity_invalid", f"unexpected filename {filename}")
    return header_date.replace(
        hour=int(match.group("hour")), minute=30, second=0, microsecond=0
    )


def derive_valid_times(cycle: datetime, utc_hours: list[int]) -> list[datetime]:
    result: list[datetime] = []
    cursor = cycle
    for hour in utc_hours:
        candidate = cursor.replace(hour=hour, minute=0, second=0, microsecond=0)
        if candidate <= cursor:
            candidate += timedelta(days=1)
        result.append(candidate)
        cursor = candidate
    return result


def fixed_width_lamp_fields(raw: str, expected: int) -> list[str]:
    """Decode the 3-column LAMP alphanumeric fields after the 4-char label.

    Splitting on whitespace is incorrect for temperature values >=100 F: the
    operational fixed-width bulletin legitimately renders adjacent fields as
    ``98100102``. The canonical text format allocates three columns per value.
    """
    padded = raw.rstrip("\r\n")
    if len(padded) >= 5 + expected * 3:
        fields = [
            padded[start : start + 3].strip()
            for start in range(5, 5 + expected * 3, 3)
        ]
        if all(fields):
            return fields
    # A defensive fallback supports compact synthetic/current renderings that
    # preserve whitespace separators, but never guesses boundaries for a row
    # whose token count is ambiguous.
    fields = padded.strip().split()[1:]
    if len(fields) != expected:
        raise CollectionError(
            "parse_failed",
            f"cannot decode {expected} fixed-width LAMP values from {raw!r}",
        )
    return fields


def parse_lav_text(
    text: str,
    stations: Iterable[str],
    source_filename: str,
    source_identity: dict[str, Any],
    variable_config: dict[str, Any],
    *,
    require_month: str | None = None,
    require_complete_month: bool = False,
) -> list[dict[str, Any]]:
    target = set(stations)
    lines = text.splitlines()
    headers: list[tuple[int, re.Match[str]]] = []
    for idx, raw in enumerate(lines):
        match = HEADER_RE.match(raw)
        if match:
            headers.append((idx, match))
    if not headers:
        raise CollectionError("parse_failed", "no GFS LAMP station headers found")
    records: list[dict[str, Any]] = []
    missing_temperature_rows_by_date: dict[str, set[str]] = {}
    expected_horizons = int(variable_config["expected_standard_horizon_count"])
    min_value = float(variable_config["minimum"])
    max_value = float(variable_config["maximum"])
    for hidx, (line_idx, match) in enumerate(headers):
        station = match.group("station")
        if station not in target:
            continue
        end = headers[hidx + 1][0] if hidx + 1 < len(headers) else len(lines)
        year = int(match.group("year"))
        month = int(match.group("month"))
        day = int(match.group("day"))
        hhmm = match.group("hhmm")
        cycle = datetime(
            year,
            month,
            day,
            int(hhmm[:2]),
            int(hhmm[2:]),
            tzinfo=UTC,
        )
        if require_month is not None and cycle.strftime("%Y%m") != require_month:
            raise CollectionError(
                "parse_failed",
                f"header month {cycle:%Y%m} does not match object month {require_month}",
            )
        utc_tokens: list[int] | None = None
        temp_tokens: list[float | None] | None = None
        temp_missing_indices: list[int] = []
        temp_source_anomalies: list[dict[str, Any]] = []
        for raw in lines[line_idx + 1 : end]:
            stripped = raw.strip()
            if stripped.startswith("UTC "):
                try:
                    utc_tokens = [
                        int(item)
                        for item in fixed_width_lamp_fields(raw, expected_horizons)
                    ]
                except ValueError as exc:
                    raise CollectionError("parse_failed", "invalid UTC row") from exc
            elif stripped.startswith("TMP "):
                raw_values = fixed_width_lamp_fields(raw, expected_horizons)
                temp_tokens = []
                missing_sentinels = {
                    str(item)
                    for item in variable_config.get("documented_missing_sentinels", [])
                }
                known_anomalies = list(variable_config.get("known_source_anomalies", [])) + list(PARSER_KNOWN_SOURCE_ANOMALIES)
                cycle_text = iso_utc(cycle)
                for horizon_index, item in enumerate(raw_values):
                    if item in missing_sentinels:
                        temp_tokens.append(None)
                        temp_missing_indices.append(horizon_index)
                        continue
                    try:
                        value = float(item)
                    except ValueError as exc:
                        raise CollectionError(
                            "parse_failed", f"non-numeric TMP value for {station} {cycle}"
                        ) from exc
                    if value < min_value or value > max_value:
                        matches = [
                            anomaly
                            for anomaly in known_anomalies
                            if str(anomaly.get("source_filename")) == source_filename
                            and str(anomaly.get("station")) == station
                            and str(anomaly.get("model_initialization_utc")) == cycle_text
                            and int(anomaly.get("horizon_index", -1)) == horizon_index
                            and str(anomaly.get("raw_token")) == item
                            and str(anomaly.get("action")) == "preserve_as_null"
                        ]
                        if len(matches) != 1:
                            raise CollectionError(
                                "parse_failed",
                                f"implausible TMP value for {station} {cycle}",
                            )
                        anomaly = dict(matches[0])
                        anomaly["horizon_index"] = horizon_index
                        anomaly["raw_token"] = item
                        temp_source_anomalies.append(anomaly)
                        temp_tokens.append(None)
                        temp_missing_indices.append(horizon_index)
                        continue
                    temp_tokens.append(value)
        if utc_tokens is None:
            raise CollectionError(
                "parse_failed", f"missing UTC row for {station} {cycle}"
            )
        if temp_tokens is None:
            missing_temperature_rows_by_date.setdefault(
                cycle.strftime("%Y-%m-%d"), set()
            ).add(station)
            continue
        if len(utc_tokens) != expected_horizons or len(temp_tokens) != expected_horizons:
            raise CollectionError(
                "parse_failed",
                f"unexpected horizon count for {station} {cycle}: "
                f"UTC={len(utc_tokens)} TMP={len(temp_tokens)} expected={expected_horizons}",
            )
        valid_times = derive_valid_times(cycle, utc_tokens)
        archive_nominal = parse_archive_nominal(source_filename, cycle)
        records.append(
            {
                "schema_version": EXTRACTED_RECORD_SCHEMA_VERSION,
                "source_family": "noaa_lamp_lav",
                "source_product": "gfs_lamp_station_alphanumeric_guidance",
                "station": station,
                "model_initialization_utc": iso_utc(cycle),
                "archive_nominal_time_utc": iso_utc(archive_nominal),
                "valid_times_utc": [iso_utc(item) for item in valid_times],
                "forecast_lead_minutes": [
                    int((item - cycle).total_seconds() // 60) for item in valid_times
                ],
                "temperature_2m_f": temp_tokens,
                "temperature_missing_horizon_indices": temp_missing_indices,
                "temperature_source_anomalies": temp_source_anomalies,
                "temperature_unit": "degF",
                "availability_certified": False,
                "source_url": source_identity["source_url"],
                "source_filename": source_filename,
                "source_etag": source_identity["source_etag"],
                "source_last_modified_utc": source_identity[
                    "source_last_modified_utc"
                ],
                "source_content_length": int(source_identity["source_content_length"]),
                "source_payload_sha256": source_identity["source_payload_sha256"],
                "source_capture_utc": source_identity["source_capture_utc"],
            }
        )
    if not records:
        raise CollectionError("parse_failed", "no canonical station records found")
    keys = [(row["station"], row["model_initialization_utc"]) for row in records]
    if len(keys) != len(set(keys)):
        raise CollectionError("parse_failed", "duplicate station/model-cycle records")
    present_by_date: dict[str, set[str]] = {}
    for row in records:
        date = row["model_initialization_utc"][:10]
        present_by_date.setdefault(date, set()).add(str(row["station"]))
    for date, missing_temperature_stations in missing_temperature_rows_by_date.items():
        present = present_by_date.get(date, set())
        # A source date with no TMP row for every requested station is a genuine
        # whole-date temperature gap and is represented downstream through
        # missing_model_dates. Any partial station loss still fails closed.
        if missing_temperature_stations != target or present:
            raise CollectionError(
                "coverage_incomplete",
                f"{date} missing TMP rows for stations "
                f"{sorted(missing_temperature_stations)}",
            )
    if require_complete_month:
        if require_month is None:
            raise ValueError("require_complete_month requires require_month")
        year = int(require_month[:4])
        month = int(require_month[4:])
        expected_days = calendar.monthrange(year, month)[1]
        by_date = present_by_date
        expected_dates = {
            f"{year:04d}-{month:02d}-{day:02d}"
            for day in range(1, expected_days + 1)
        }
        unexpected_dates = sorted(set(by_date) - expected_dates)
        if unexpected_dates:
            raise CollectionError(
                "coverage_incomplete", f"unexpected model dates: {unexpected_dates[:5]}"
            )
        for date, present in by_date.items():
            if present != target:
                missing = sorted(target - present)
                raise CollectionError(
                    "coverage_incomplete", f"{date} missing stations {missing}"
                )
    return records


def deterministic_jsonl_gzip(rows: list[dict[str, Any]]) -> bytes:
    payload = b"".join(canonical_bytes(row) + b"\n" for row in rows)
    return gzip.compress(payload, compresslevel=9, mtime=0)


def append_ledger(path: Path, event: dict[str, Any]) -> None:
    with LEDGER_LOCK:
        path.parent.mkdir(parents=True, exist_ok=True)
        line = canonical_bytes(event) + b"\n"
        with path.open("ab", buffering=0) as handle:
            handle.write(line)
            handle.flush()
            os.fsync(handle.fileno())


def read_ledger(path: Path) -> list[dict[str, Any]]:
    with LEDGER_LOCK:
        if not path.exists():
            return []
        rows: list[dict[str, Any]] = []
        with path.open("r", encoding="utf-8") as handle:
            for lineno, line in enumerate(handle, start=1):
                if not line.strip():
                    continue
                try:
                    rows.append(json.loads(line))
                except json.JSONDecodeError as exc:
                    raise CollectionError(
                        "ledger_corrupt", f"invalid JSON at ledger line {lineno}"
                    ) from exc
        return rows


def active_accepts(rows: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    active: dict[str, dict[str, Any]] = {}
    for row in rows:
        oid = str(row.get("object_id") or "")
        event = str(row.get("event") or "")
        if event == "accepted":
            if oid in active:
                raise CollectionError(
                    "ledger_corrupt", f"second active acceptance for {oid}"
                )
            active[oid] = row
        elif event == "reextracted_accepted":
            predecessor = active.get(oid)
            if predecessor is None:
                raise CollectionError(
                    "ledger_corrupt",
                    f"reextracted acceptance without active predecessor for {oid}",
                )
            if str(row.get("previous_plan_sha256") or "") != str(
                predecessor.get("plan_sha256") or ""
            ):
                raise CollectionError(
                    "ledger_corrupt",
                    f"reextracted predecessor plan mismatch for {oid}",
                )
            if str(row.get("previous_extracted_sha256") or "") != str(
                predecessor.get("extracted_sha256") or ""
            ):
                raise CollectionError(
                    "ledger_corrupt",
                    f"reextracted predecessor extracted SHA mismatch for {oid}",
                )
            if str(row.get("source_sha256") or "") != str(
                predecessor.get("source_sha256") or ""
            ):
                raise CollectionError(
                    "ledger_corrupt",
                    f"reextracted predecessor source SHA mismatch for {oid}",
                )
            active[oid] = row
        elif event == "invalidated":
            active.pop(oid, None)
    return active


def unique_quarantine_path(root: Path, original: Path, reason: str) -> Path:
    qdir = root / "quarantine"
    qdir.mkdir(parents=True, exist_ok=True)
    stamp = utc_now().strftime("%Y%m%dT%H%M%S%fZ")
    safe_reason = re.sub(r"[^a-zA-Z0-9_.-]+", "_", reason)[:40]
    return qdir / f"{original.name}.{stamp}.{safe_reason}"


def quarantine(root: Path, path: Path, reason: str) -> Path | None:
    if not path.exists():
        return None
    target = unique_quarantine_path(root, path, reason)
    os.replace(path, target)
    return target


def object_paths(root: Path, item: dict[str, Any]) -> tuple[Path, Path, Path]:
    month = str(item["year_month"])
    source = root / "source" / month / str(item["source_filename"])
    extracted = root / CURRENT_EXTRACTED_DIRECTORY / month / (
        str(item["source_filename"]) + ".jsonl.gz"
    )
    return source, extracted, root / "ledger.jsonl"


def source_identity_matches_plan(identity: HttpIdentity, item: dict[str, Any]) -> bool:
    return (
        identity.status == int(item["source_http_status"])
        and identity.etag == str(item["source_etag"])
        and identity.last_modified_utc == str(item["source_last_modified_utc"])
        and identity.content_length == int(item["source_content_length"])
    )


def existing_source_valid(
    config: dict[str, Any],
    item: dict[str, Any],
    accepted: dict[str, Any],
    root: Path,
) -> bool:
    source, _, _ = object_paths(root, item)
    if not source.is_file():
        return False
    if source.stat().st_size != int(accepted["downloaded_size"]):
        return False
    if sha256_file(source) != str(accepted["source_sha256"]):
        return False
    identity, _ = head_identity(config, str(item["source_url"]))
    if not source_identity_matches_plan(identity, item):
        raise CollectionError(
            "source_identity_drift",
            f"source identity drift for previously accepted {item['object_id']}",
        )
    return True


def existing_extracted_valid(
    item: dict[str, Any], accepted: dict[str, Any], root: Path
) -> bool:
    _, extracted, _ = object_paths(root, item)
    if int(accepted.get("extracted_record_schema_version", -1)) != (
        EXTRACTED_RECORD_SCHEMA_VERSION
    ):
        return False
    if not extracted.is_file():
        return False
    if extracted.stat().st_size != int(accepted["extracted_size"]):
        return False
    if sha256_file(extracted) != str(accepted["extracted_sha256"]):
        return False
    return True


def allowed_accept_plan_hashes(plan: dict[str, Any]) -> set[str]:
    hashes = {str(plan["plan_sha256"])}
    hashes.update(str(item) for item in plan.get("supersedes_plan_sha256", []))
    return hashes


def accepted_identity_matches_plan(accepted: dict[str, Any], item: dict[str, Any]) -> bool:
    return (
        str(accepted.get("source_url")) == str(item["source_url"])
        and str(accepted.get("etag")) == str(item["source_etag"])
        and str(accepted.get("last_modified_utc"))
        == str(item["source_last_modified_utc"])
        and int(accepted.get("advertised_size", -1))
        == int(item["source_content_length"])
    )


def source_identity_from_acceptance(
    item: dict[str, Any], accepted: dict[str, Any]
) -> dict[str, Any]:
    return {
        "source_url": item["source_url"],
        "source_etag": item["source_etag"],
        "source_last_modified_utc": item["source_last_modified_utc"],
        "source_content_length": item["source_content_length"],
        "source_payload_sha256": accepted["source_sha256"],
        "source_capture_utc": accepted["capture_timestamp_utc"],
    }


def stream_download(
    config: dict[str, Any],
    item: dict[str, Any],
    part: Path,
    *,
    interrupt_after_bytes: int | None = None,
) -> tuple[str, int, int, str]:
    response, attempts = request_with_retries(
        config, "GET", str(item["source_url"]), stream=True
    )
    identity = parse_http_identity(response)
    if not source_identity_matches_plan(identity, item):
        raise CollectionError(
            "source_identity_drift",
            f"GET identity differs from frozen plan for {item['object_id']}",
        )
    digest = hashlib.sha256()
    written = 0
    part.parent.mkdir(parents=True, exist_ok=True)
    with part.open("xb") as handle:
        try:
            for chunk in response.iter_content(chunk_size=1024 * 1024):
                if not chunk:
                    continue
                if STOP_REQUESTED.is_set():
                    raise PlannedInterruption("signal/stop requested while downloading")
                handle.write(chunk)
                digest.update(chunk)
                written += len(chunk)
                if interrupt_after_bytes is not None and written >= interrupt_after_bytes:
                    handle.flush()
                    os.fsync(handle.fileno())
                    raise PlannedInterruption(
                        f"test interruption after {written} partial bytes"
                    )
            handle.flush()
            os.fsync(handle.fileno())
        except BaseException:
            raise
    if written != identity.content_length:
        raise CollectionError(
            "source_payload_invalid",
            f"downloaded size {written} != advertised {identity.content_length}",
        )
    return digest.hexdigest(), written, attempts, identity.captured_at_utc


def validate_gzip_source(path: Path) -> str:
    try:
        with gzip.open(path, "rt", encoding="ascii", errors="replace") as handle:
            text = handle.read()
    except (OSError, EOFError) as exc:
        raise CollectionError("source_payload_invalid", "invalid gzip payload") from exc
    if "GFS LAMP GUIDANCE" not in text or " TMP " not in text:
        raise CollectionError(
            "source_payload_invalid", "payload lacks expected LAMP guidance markers"
        )
    return text


def write_new_file_atomic(path: Path, payload: bytes) -> None:
    if path.exists():
        raise FileExistsError(f"refusing to overwrite existing file: {path}")
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_name(path.name + ".part")
    if part.exists():
        raise FileExistsError(f"temporary output exists: {part}")
    with part.open("xb") as handle:
        handle.write(payload)
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(part, path)


def build_acceptance_record(
    plan: dict[str, Any],
    item: dict[str, Any],
    source: Path,
    extracted: Path,
    root: Path,
    rows: list[dict[str, Any]],
    *,
    source_sha: str,
    downloaded_size: int,
    captured_at: str,
    attempts: int,
    elapsed: float,
    event: str = "accepted",
    previous_plan_sha256: str | None = None,
    previous_extracted_sha256: str | None = None,
    source_reused_without_download: bool = False,
) -> dict[str, Any]:
    coverage_dates = sorted({row["model_initialization_utc"][:10] for row in rows})
    object_year = int(str(item["year_month"])[:4])
    object_month = int(str(item["year_month"])[4:])
    expected_dates = {
        f"{object_year:04d}-{object_month:02d}-{day:02d}"
        for day in range(1, calendar.monthrange(object_year, object_month)[1] + 1)
    }
    missing_model_dates = sorted(expected_dates - set(coverage_dates))
    record = {
        "schema_version": SCHEMA_VERSION,
        "event": event,
        "object_id": item["object_id"],
        "plan_sha256": plan["plan_sha256"],
        "source_family": plan["source_family"],
        "source_product": plan["source_product"],
        "source_initialization_range_utc": [
            min(row["model_initialization_utc"] for row in rows),
            max(row["model_initialization_utc"] for row in rows),
        ],
        "valid_time_range_utc": [
            min(row["valid_times_utc"][0] for row in rows),
            max(row["valid_times_utc"][-1] for row in rows),
        ],
        "source_url": item["source_url"],
        "source_filename": item["source_filename"],
        "http_status": item["source_http_status"],
        "etag": item["source_etag"],
        "last_modified_utc": item["source_last_modified_utc"],
        "advertised_size": item["source_content_length"],
        "downloaded_size": downloaded_size,
        "source_sha256": source_sha,
        "capture_timestamp_utc": captured_at,
        "parser_version_commit": git_commit(),
        "extracted_record_schema_version": EXTRACTED_RECORD_SCHEMA_VERSION,
        "extracted_sha256": sha256_file(extracted),
        "extracted_size": extracted.stat().st_size,
        "stored_source_path": str(source.relative_to(root)).replace("\\", "/"),
        "stored_extracted_path": str(extracted.relative_to(root)).replace("\\", "/"),
        "station_coverage": sorted({row["station"] for row in rows}),
        "variable_coverage": ["temperature_2m"],
        "model_date_count": len(coverage_dates),
        "missing_model_dates": missing_model_dates,
        "station_run_count": len(rows),
        "temperature_missing_value_count": sum(
            len(row.get("temperature_missing_horizon_indices", [])) for row in rows
        ),
        "temperature_source_anomaly_count": sum(
            len(row.get("temperature_source_anomalies", [])) for row in rows
        ),
        "download_attempts": attempts,
        "elapsed_seconds": elapsed,
        "accepted_at_utc": iso_utc(utc_now()),
        "availability_certified": False,
        "source_reused_without_download": source_reused_without_download,
        "final_outcome": "ok",
    }
    if previous_plan_sha256 is not None:
        record["previous_plan_sha256"] = previous_plan_sha256
    if previous_extracted_sha256 is not None:
        record["previous_extracted_sha256"] = previous_extracted_sha256
    return record


def reextract_accepted_source(
    config: dict[str, Any],
    plan: dict[str, Any],
    item: dict[str, Any],
    accepted: dict[str, Any],
    root: Path,
) -> dict[str, Any]:
    source, extracted, ledger = object_paths(root, item)
    started = time.monotonic()
    if extracted.exists():
        quarantined = quarantine(root, extracted, "superseded_extracted_schema")
        append_ledger(
            ledger,
            {
                "schema_version": SCHEMA_VERSION,
                "event": "extracted_quarantined_for_rebuild",
                "object_id": item["object_id"],
                "plan_sha256": plan["plan_sha256"],
                "previous_plan_sha256": accepted.get("plan_sha256"),
                "at_utc": iso_utc(utc_now()),
                "quarantine_path": (
                    str(quarantined.relative_to(root)).replace("\\", "/")
                    if quarantined
                    else None
                ),
            },
        )
    try:
        text = validate_gzip_source(source)
        rows = parse_lav_text(
            text,
            plan["stations"],
            str(item["source_filename"]),
            source_identity_from_acceptance(item, accepted),
            plan["variables"]["TMP"],
            require_month=str(item["year_month"]),
            require_complete_month=True,
        )
        write_new_file_atomic(extracted, deterministic_jsonl_gzip(rows))
        record = build_acceptance_record(
            plan,
            item,
            source,
            extracted,
            root,
            rows,
            source_sha=str(accepted["source_sha256"]),
            downloaded_size=int(accepted["downloaded_size"]),
            captured_at=str(accepted["capture_timestamp_utc"]),
            attempts=0,
            elapsed=time.monotonic() - started,
            event="reextracted_accepted",
            previous_plan_sha256=str(accepted.get("plan_sha256") or ""),
            previous_extracted_sha256=str(accepted.get("extracted_sha256") or ""),
            source_reused_without_download=True,
        )
        append_ledger(ledger, record)
        return {"outcome": "reextracted_local", **record}
    except BaseException as exc:
        append_ledger(
            ledger,
            {
                "schema_version": SCHEMA_VERSION,
                "event": "local_reextract_failed",
                "object_id": item["object_id"],
                "plan_sha256": plan["plan_sha256"],
                "previous_plan_sha256": accepted.get("plan_sha256"),
                "at_utc": iso_utc(utc_now()),
                "classification": getattr(exc, "classification", type(exc).__name__),
                "reason": str(exc),
            },
        )
        quarantine(root, extracted, "local_reextract_failed")
        raise


def collect_one(
    config: dict[str, Any],
    plan: dict[str, Any],
    item: dict[str, Any],
    root: Path,
    *,
    partial_interrupt_bytes: int | None = None,
) -> dict[str, Any]:
    source, extracted, ledger = object_paths(root, item)
    active = active_accepts(read_ledger(ledger))
    accepted = active.get(str(item["object_id"]))
    if accepted is not None:
        if str(accepted.get("plan_sha256")) not in allowed_accept_plan_hashes(plan):
            raise CollectionError(
                "incompatible_plan", "existing acceptance is bound to another plan"
            )
        if not accepted_identity_matches_plan(accepted, item):
            raise CollectionError(
                "source_identity_drift",
                "previously accepted object identity differs from superseding plan",
            )
        source_valid = existing_source_valid(config, item, accepted, root)
        if (
            source_valid
            and str(accepted.get("plan_sha256")) == str(plan["plan_sha256"])
            and existing_extracted_valid(item, accepted, root)
        ):
            return {
                "outcome": "skipped_valid",
                "object_id": item["object_id"],
                "accepted_plan_sha256": accepted.get("plan_sha256"),
            }
        if source_valid:
            return reextract_accepted_source(config, plan, item, accepted, root)
        append_ledger(
            ledger,
            {
                "schema_version": SCHEMA_VERSION,
                "event": "invalidated",
                "object_id": item["object_id"],
                "plan_sha256": plan["plan_sha256"],
                "at_utc": iso_utc(utc_now()),
                "reason": "accepted_local_artifact_failed_size_or_sha256_revalidation",
            },
        )
        quarantine(root, source, "invalid_source")
        quarantine(root, extracted, "invalid_extracted")

    source_part = source.with_name(source.name + str(config["storage"]["temporary_suffix"]))
    extracted_part = extracted.with_name(
        extracted.name + str(config["storage"]["temporary_suffix"])
    )
    if source_part.exists():
        quarantined = quarantine(root, source_part, "stale_partial_source")
        append_ledger(
            ledger,
            {
                "schema_version": SCHEMA_VERSION,
                "event": "partial_recovered",
                "object_id": item["object_id"],
                "plan_sha256": plan["plan_sha256"],
                "at_utc": iso_utc(utc_now()),
                "quarantine_path": str(quarantined.relative_to(root)).replace("\\", "/")
                if quarantined
                else None,
            },
        )
    if extracted_part.exists():
        quarantined = quarantine(root, extracted_part, "stale_partial_extracted")
        append_ledger(
            ledger,
            {
                "schema_version": SCHEMA_VERSION,
                "event": "partial_recovered",
                "object_id": item["object_id"],
                "plan_sha256": plan["plan_sha256"],
                "at_utc": iso_utc(utc_now()),
                "artifact_kind": "extracted",
                "quarantine_path": (
                    str(quarantined.relative_to(root)).replace("\\", "/")
                    if quarantined
                    else None
                ),
            },
        )
    if source.exists() or extracted.exists():
        # A hard process termination can occur after the downloaded source has
        # been atomically promoted but before the acceptance ledger fsync. Do
        # not trust such an untracked artifact and do not delete it. Preserve it
        # in quarantine, record the recovery, then redownload under the frozen
        # HTTP identity. This also safely handles manually injected/untracked
        # files without weakening acceptance checks.
        source_quarantine = quarantine(root, source, "untracked_source")
        extracted_quarantine = quarantine(root, extracted, "untracked_extracted")
        append_ledger(
            ledger,
            {
                "schema_version": SCHEMA_VERSION,
                "event": "untracked_artifacts_quarantined",
                "object_id": item["object_id"],
                "plan_sha256": plan["plan_sha256"],
                "at_utc": iso_utc(utc_now()),
                "reason": "no active acceptance; preserve untracked artifacts and redownload",
                "source_quarantine_path": (
                    str(source_quarantine.relative_to(root)).replace("\\", "/")
                    if source_quarantine
                    else None
                ),
                "extracted_quarantine_path": (
                    str(extracted_quarantine.relative_to(root)).replace("\\", "/")
                    if extracted_quarantine
                    else None
                ),
            },
        )

    started = time.monotonic()
    try:
        source_sha, downloaded_size, attempts, captured_at = stream_download(
            config,
            item,
            source_part,
            interrupt_after_bytes=partial_interrupt_bytes,
        )
    except PlannedInterruption as exc:
        append_ledger(
            ledger,
            {
                "schema_version": SCHEMA_VERSION,
                "event": "interrupted",
                "object_id": item["object_id"],
                "plan_sha256": plan["plan_sha256"],
                "at_utc": iso_utc(utc_now()),
                "partial_bytes": source_part.stat().st_size if source_part.exists() else 0,
                "reason": str(exc),
            },
        )
        raise
    os.replace(source_part, source)
    try:
        text = validate_gzip_source(source)
        source_identity = {
            "source_url": item["source_url"],
            "source_etag": item["source_etag"],
            "source_last_modified_utc": item["source_last_modified_utc"],
            "source_content_length": item["source_content_length"],
            "source_payload_sha256": source_sha,
            "source_capture_utc": captured_at,
        }
        rows = parse_lav_text(
            text,
            plan["stations"],
            str(item["source_filename"]),
            source_identity,
            plan["variables"]["TMP"],
            require_month=str(item["year_month"]),
            require_complete_month=True,
        )
        payload = deterministic_jsonl_gzip(rows)
        write_new_file_atomic(extracted, payload)
    except BaseException as exc:
        append_ledger(
            ledger,
            {
                "schema_version": SCHEMA_VERSION,
                "event": "post_download_validation_failed",
                "object_id": item["object_id"],
                "plan_sha256": plan["plan_sha256"],
                "at_utc": iso_utc(utc_now()),
                "classification": getattr(exc, "classification", type(exc).__name__),
                "reason": str(exc),
            },
        )
        quarantine(root, source, "post_download_validation_failed")
        quarantine(root, extracted, "post_download_validation_failed")
        quarantine(root, extracted_part, "post_download_validation_failed")
        raise
    record = build_acceptance_record(
        plan,
        item,
        source,
        extracted,
        root,
        rows,
        source_sha=source_sha,
        downloaded_size=downloaded_size,
        captured_at=captured_at,
        attempts=attempts,
        elapsed=time.monotonic() - started,
    )
    append_ledger(ledger, record)
    return {"outcome": "downloaded", **record}


def collect_plan(
    config: dict[str, Any],
    plan: dict[str, Any],
    root: Path,
    *,
    limit: int | None = None,
    interrupt_after_completed: int | None = None,
    interrupt_after_bytes: int | None = None,
) -> dict[str, Any]:
    verify_plan(plan)
    root.mkdir(parents=True, exist_ok=True)
    binding = root / "plan_binding.json"
    binding_payload = {
        "plan_sha256": plan["plan_sha256"],
        "plan_id": plan["plan_id"],
        "local_only": True,
    }
    if binding.exists():
        existing_binding = load_json(binding)
        if existing_binding != binding_payload:
            existing_hash = str(existing_binding.get("plan_sha256") or "")
            if existing_hash not in set(plan.get("supersedes_plan_sha256", [])):
                raise CollectionError(
                    "incompatible_plan", f"output root bound to another plan: {root}"
                )
            supersession_binding = root / "plan_supersession_binding.json"
            supersession_payload = {
                "schema_version": SCHEMA_VERSION,
                "superseded_plan_sha256": existing_hash,
                "active_plan_sha256": str(plan["plan_sha256"]),
                "active_plan_id": str(plan["plan_id"]),
                "local_only": True,
            }
            if supersession_binding.exists():
                if load_json(supersession_binding) != supersession_payload:
                    raise CollectionError(
                        "incompatible_plan",
                        f"output root has another supersession binding: {root}",
                    )
            else:
                write_new_file_atomic(
                    supersession_binding,
                    json.dumps(supersession_payload, indent=2, sort_keys=True).encode("utf-8")
                    + b"\n",
                )
    else:
        write_new_file_atomic(
            binding, json.dumps(binding_payload, indent=2, sort_keys=True).encode("utf-8") + b"\n"
        )
    objects = list(plan["objects"])
    if limit is not None:
        objects = objects[:limit]
    started = time.monotonic()
    downloaded = 0
    reextracted = 0
    skipped = 0
    total_bytes = 0
    total_retries = 0
    completed = 0
    completed_source_bytes = 0
    total_planned_source_bytes = sum(
        int(obj["source_content_length"]) for obj in objects
    )

    def record_progress(item: dict[str, Any], result: dict[str, Any]) -> None:
        nonlocal downloaded, reextracted, skipped
        nonlocal total_bytes, total_retries, completed, completed_source_bytes
        completed += 1
        completed_source_bytes += int(item["source_content_length"])
        if result["outcome"] == "downloaded":
            downloaded += 1
            total_bytes += int(result["downloaded_size"])
            total_retries += max(0, int(result["download_attempts"]) - 1)
        elif result["outcome"] == "reextracted_local":
            reextracted += 1
        else:
            skipped += 1
        elapsed = max(time.monotonic() - started, 1e-6)
        pct = 100.0 * completed / max(len(objects), 1)
        rate = total_bytes / elapsed
        remaining_source = max(total_planned_source_bytes - completed_source_bytes, 0)
        eta = remaining_source / rate if rate > 0 else None
        print(
            json.dumps(
                {
                    "progress_completed": completed,
                    "progress_total": len(objects),
                    "progress_percent": round(pct, 2),
                    "downloaded_bytes_this_run": total_bytes,
                    "throughput_bytes_per_second": round(rate, 2),
                    "eta_seconds": round(eta, 1) if eta is not None else None,
                },
                sort_keys=True,
            ),
            flush=True,
        )

    configured_workers = max(1, int(config["network"].get("download_worker_count", 1)))
    # Keep deliberate interruption tests serial so the requested completed-object
    # boundary and partial-byte injection remain deterministic. Normal collection
    # uses the already configured bounded worker count.
    worker_count = (
        1
        if interrupt_after_completed is not None or interrupt_after_bytes is not None
        else configured_workers
    )
    if worker_count == 1:
        for item in objects:
            partial_interrupt = None
            if (
                interrupt_after_completed is not None
                and completed >= interrupt_after_completed
                and interrupt_after_bytes is not None
            ):
                partial_interrupt = interrupt_after_bytes
            result = collect_one(
                config,
                plan,
                item,
                root,
                partial_interrupt_bytes=partial_interrupt,
            )
            record_progress(item, result)
    else:
        futures: dict[Any, dict[str, Any]] = {}
        pool = ThreadPoolExecutor(max_workers=worker_count)
        try:
            for item in objects:
                future = pool.submit(collect_one, config, plan, item, root)
                futures[future] = item
            for future in as_completed(futures):
                item = futures[future]
                try:
                    result = future.result()
                except BaseException:
                    # Stop running downloads before waiting for executor
                    # shutdown. Without this inner catch, a context-manager
                    # shutdown would wait for queued work before the outer
                    # failure handler could set STOP_REQUESTED.
                    STOP_REQUESTED.set()
                    for pending in futures:
                        pending.cancel()
                    raise
                record_progress(item, result)
        except BaseException:
            # Running object downloads observe STOP_REQUESTED between chunks.
            # Any resulting .part file is handled by the same tested
            # append-only resume/quarantine path next run.
            for future in futures:
                future.cancel()
            raise
        finally:
            pool.shutdown(wait=True, cancel_futures=True)
    summary = verify_collection(plan, root, subset_objects=objects)
    summary.update(
        {
            "downloaded_objects_this_run": downloaded,
            "reextracted_objects_this_run": reextracted,
            "skipped_objects_this_run": skipped,
            "downloaded_bytes_this_run": total_bytes,
            "retry_count_this_run": total_retries,
            "elapsed_seconds_this_run": time.monotonic() - started,
            "peak_process_memory_bytes": peak_process_memory_bytes(),
        }
    )
    return summary


def verify_plan_binding(plan: dict[str, Any], root: Path) -> tuple[bool, str | None]:
    binding = root / "plan_binding.json"
    if not binding.is_file():
        return False, "missing plan_binding.json"
    expected_current = {
        "plan_sha256": str(plan["plan_sha256"]),
        "plan_id": str(plan["plan_id"]),
        "local_only": True,
    }
    observed = load_json(binding)
    if observed == expected_current:
        return True, None
    observed_hash = str(observed.get("plan_sha256") or "")
    if observed_hash not in {str(item) for item in plan.get("supersedes_plan_sha256", [])}:
        return False, "plan_binding.json is neither current nor an explicitly superseded plan"
    supersession = root / "plan_supersession_binding.json"
    if not supersession.is_file():
        return False, "missing plan_supersession_binding.json"
    expected_supersession = {
        "schema_version": SCHEMA_VERSION,
        "superseded_plan_sha256": observed_hash,
        "active_plan_sha256": str(plan["plan_sha256"]),
        "active_plan_id": str(plan["plan_id"]),
        "local_only": True,
    }
    if load_json(supersession) != expected_supersession:
        return False, "plan_supersession_binding.json does not match corrected plan"
    return True, None


def extracted_rows_match_acceptance(
    extracted: Path,
    item: dict[str, Any],
    accepted: dict[str, Any],
    stations: set[str],
) -> bool:
    try:
        row_count = 0
        present: set[str] = set()
        missing_count = 0
        anomaly_count = 0
        with gzip.open(extracted, "rt", encoding="utf-8") as handle:
            for line in handle:
                if not line.strip():
                    continue
                row = json.loads(line)
                if int(row.get("schema_version", -1)) != EXTRACTED_RECORD_SCHEMA_VERSION:
                    return False
                if str(row.get("source_filename")) != str(item["source_filename"]):
                    return False
                if str(row.get("source_payload_sha256")) != str(accepted["source_sha256"]):
                    return False
                station = str(row.get("station") or "")
                if station not in stations:
                    return False
                present.add(station)
                row_count += 1
                missing_count += len(row.get("temperature_missing_horizon_indices", []))
                anomaly_count += len(row.get("temperature_source_anomalies", []))
        return (
            row_count == int(accepted.get("station_run_count", -1))
            and present == set(accepted.get("station_coverage", []))
            and present == stations
            and missing_count == int(accepted.get("temperature_missing_value_count", -1))
            and anomaly_count == int(accepted.get("temperature_source_anomaly_count", -1))
        )
    except (OSError, EOFError, json.JSONDecodeError, TypeError, ValueError):
        return False


def verify_collection(
    plan: dict[str, Any],
    root: Path,
    *,
    subset_objects: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    verify_plan(plan)
    objects = subset_objects if subset_objects is not None else list(plan["objects"])
    active = active_accepts(read_ledger(root / "ledger.jsonl"))
    expected_ids = {str(item["object_id"]) for item in objects}
    missing = sorted(expected_ids - set(active))
    invalid: list[str] = []
    total_source = 0
    total_extracted = 0
    for item in objects:
        oid = str(item["object_id"])
        accepted = active.get(oid)
        if accepted is None:
            continue
        if str(accepted.get("plan_sha256")) != str(plan["plan_sha256"]):
            invalid.append(oid)
            continue
        if not accepted_identity_matches_plan(accepted, item):
            invalid.append(oid)
            continue
        if int(accepted.get("extracted_record_schema_version", -1)) != (
            EXTRACTED_RECORD_SCHEMA_VERSION
        ):
            invalid.append(oid)
            continue
        source, extracted, _ = object_paths(root, item)
        if (
            not source.is_file()
            or source.stat().st_size != int(accepted["downloaded_size"])
            or sha256_file(source) != str(accepted["source_sha256"])
            or not extracted.is_file()
            or extracted.stat().st_size != int(accepted["extracted_size"])
            or sha256_file(extracted) != str(accepted["extracted_sha256"])
        ):
            invalid.append(oid)
            continue
        if not extracted_rows_match_acceptance(
            extracted, item, accepted, set(str(x) for x in plan["stations"])
        ):
            invalid.append(oid)
            continue
        total_source += source.stat().st_size
        total_extracted += extracted.stat().st_size
    parts = [str(path.relative_to(root)) for path in root.rglob("*.part")]
    binding_valid, binding_error = verify_plan_binding(plan, root)
    return {
        "expected_objects": len(objects),
        "active_accepted_objects": len(expected_ids - set(missing) - set(invalid)),
        "missing_objects": missing,
        "invalid_objects": invalid,
        "source_bytes": total_source,
        "extracted_bytes": total_extracted,
        "temporary_part_files": parts,
        "plan_binding_valid": binding_valid,
        "plan_binding_error": binding_error,
        "complete": not missing and not invalid and not parts and binding_valid,
    }


def discover_current(config: dict[str, Any]) -> tuple[str, str, bytes, HttpIdentity, int]:
    root = str(config["source"]["current_root_url"]).rstrip("/") + "/"
    response, attempts_root = request_with_retries(config, "GET", root)
    text = response.text
    dates = sorted(set(re.findall(r'href=["\'](lmp\.(\d{8})/)["\']', text)))
    if not dates:
        raise CollectionError("live_discovery_failed", "no lmp.YYYYMMDD directory found")
    filename_re = re.compile(str(config["source"]["current_filename_regex"]))
    for directory, _date in reversed(dates):
        directory_url = urljoin(root, directory)
        listing, attempts_dir = request_with_retries(config, "GET", directory_url)
        names = sorted(
            set(
                item
                for item in re.findall(r'href=["\']([^"\']+)["\']', listing.text)
                if filename_re.fullmatch(item)
            )
        )
        if not names:
            continue
        for filename in reversed(names):
            url = urljoin(directory_url, filename)
            payload_response, attempts_file = request_with_retries(config, "GET", url)
            if payload_response.status_code != 200:
                continue
            payload = bytes(payload_response.content)
            identity = parse_http_identity(payload_response, require_etag=False)
            if len(payload) != identity.content_length:
                raise CollectionError("source_payload_invalid", "live content-length mismatch")
            return (
                url,
                filename,
                payload,
                identity,
                attempts_root + attempts_dir + attempts_file,
            )
    raise CollectionError("live_discovery_failed", "no current LAV standard bulletin found")


def live_smoke(config: dict[str, Any]) -> dict[str, Any]:
    stations = load_stations(config)
    url, filename, payload, identity, attempts = discover_current(config)
    source_identity = {
        "source_url": url,
        "source_etag": identity.etag,
        "source_last_modified_utc": identity.last_modified_utc,
        "source_content_length": identity.content_length,
        "source_payload_sha256": sha256_bytes(payload),
        "source_capture_utc": identity.captured_at_utc,
    }
    # Current source is uncompressed and filename does not follow archive naming.
    # Supply a synthetic archive-compatible nominal filename only for parsing the
    # source nominal HH30 time; the real current filename remains in lineage.
    match = re.search(r"t(\d{2})30z", filename)
    if not match:
        raise CollectionError("live_discovery_failed", "cannot parse current cycle hour")
    first_header = next(
        (HEADER_RE.match(line) for line in payload.decode("ascii", "replace").splitlines() if HEADER_RE.match(line)),
        None,
    )
    if first_header is None:
        raise CollectionError("parse_failed", "live source has no LAMP header")
    synthetic = (
        f"lmp_lavtxt.{int(first_header.group('year')):04d}"
        f"{int(first_header.group('month')):02d}.{int(match.group(1)):02d}30z.gz"
    )
    rows = parse_lav_text(
        payload.decode("ascii", "replace"),
        stations,
        synthetic,
        source_identity,
        config["variables"]["TMP"],
        require_complete_month=False,
    )
    # Restore exact real source filename in report-facing parsed examples.
    for row in rows:
        row["source_filename"] = filename
    present = sorted({row["station"] for row in rows})
    if len(present) < 2:
        raise CollectionError("coverage_incomplete", "live smoke has <2 canonical stations")
    return {
        "schema_version": SCHEMA_VERSION,
        "test": "current_live_source_smoke",
        "passed": True,
        "discovered_url": url,
        "discovered_filename": filename,
        "http_status": identity.status,
        "etag": identity.etag,
        "last_modified_utc": identity.last_modified_utc,
        "content_length": identity.content_length,
        "payload_sha256": sha256_bytes(payload),
        "capture_timestamp_utc": identity.captured_at_utc,
        "request_attempts": attempts,
        "canonical_stations_present": present,
        "canonical_station_count": len(present),
        "sample_model_initializations": sorted(
            {row["model_initialization_utc"] for row in rows}
        )[:3],
        "sample_valid_time_range_utc": [
            min(row["valid_times_utc"][0] for row in rows),
            max(row["valid_times_utc"][-1] for row in rows),
        ],
        "variable": "temperature_2m",
        "unit": "degF",
        "availability_certified": False,
        "parser_version_commit": git_commit(),
    }


def install_signal_handlers() -> None:
    def handler(_signum: int, _frame: Any) -> None:
        STOP_REQUESTED.set()

    signal.signal(signal.SIGINT, handler)
    if hasattr(signal, "SIGTERM"):
        signal.signal(signal.SIGTERM, handler)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    sub = parser.add_subparsers(dest="command", required=True)

    inventory = sub.add_parser("inventory-plan")
    inventory.add_argument("--output", type=Path, default=DEFAULT_PLAN)
    inventory.add_argument(
        "--object", action="append", type=parse_object_argument, default=[]
    )
    inventory.add_argument("--extracted-ratio", type=float)
    inventory.add_argument("--throughput-bps", type=float)

    collect = sub.add_parser("collect")
    collect.add_argument("--plan", type=Path, default=DEFAULT_PLAN)
    collect.add_argument("--output-root", type=Path)
    collect.add_argument("--limit", type=int)
    collect.add_argument("--test-interrupt-after-completed", type=int)
    collect.add_argument("--test-interrupt-after-bytes", type=int)

    verify = sub.add_parser("verify")
    verify.add_argument("--plan", type=Path, default=DEFAULT_PLAN)
    verify.add_argument("--output-root", type=Path)

    live = sub.add_parser("live-smoke")
    live.add_argument("--report", type=Path)

    args = parser.parse_args(argv)
    config_path = args.config.resolve()
    config = load_config(config_path)
    install_signal_handlers()
    try:
        if args.command == "inventory-plan":
            plan = inventory_plan(
                config,
                config_path,
                selected=args.object or None,
                extracted_ratio=args.extracted_ratio,
                throughput_bps=args.throughput_bps,
            )
            output = args.output.resolve()
            save_plan(plan, output)
            print(json.dumps({k: plan[k] for k in ["plan_sha256", "object_count", "expected_source_bytes", "estimated_extracted_bytes", "conservative_runtime_seconds"]}, indent=2))
            return 0
        if args.command in {"collect", "verify"}:
            plan = load_json(args.plan.resolve())
            verify_plan(plan)
            output_root = (
                args.output_root.resolve()
                if args.output_root
                else (ROOT / str(config["storage"]["default_output_root"])).resolve()
            )
            if args.command == "collect":
                summary = collect_plan(
                    config,
                    plan,
                    output_root,
                    limit=args.limit,
                    interrupt_after_completed=args.test_interrupt_after_completed,
                    interrupt_after_bytes=args.test_interrupt_after_bytes,
                )
            else:
                summary = verify_collection(plan, output_root)
            print(json.dumps(summary, indent=2, sort_keys=True))
            return 0 if summary.get("complete") else 2
        if args.command == "live-smoke":
            report = live_smoke(config)
            if args.report:
                out = args.report.resolve()
                if out.exists():
                    raise FileExistsError(f"refusing to overwrite report: {out}")
                out.parent.mkdir(parents=True, exist_ok=True)
                out.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
            print(json.dumps(report, indent=2, sort_keys=True))
            return 0
    except PlannedInterruption as exc:
        print(f"INTERRUPTED: {exc}", file=sys.stderr)
        return 130
    except CollectionError as exc:
        print(f"{exc.classification}: {exc}", file=sys.stderr)
        return 3
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
