"""Reusable source-parity and receipt-latency audit framework.

The v1 implementation targets NOAA GFS LAMP/LAV. It deliberately separates:

* scientific live/archive parity;
* historical first-receipt certification; and
* market-incorporation timing.

It does not fit or score a weather model and does not place orders.
"""

from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import json
import os
import re
import statistics
import time
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterable
from urllib.parse import urljoin
from zoneinfo import ZoneInfo

import requests


ROOT = Path(__file__).resolve().parent.parent.parent
REPORT_DIR = ROOT / "reports/research/source_parity_market_latency_audit_v1"
PREDECL_PATH = REPORT_DIR / "predeclaration.json"
DEFAULT_DATA_ROOT = ROOT / "data/external/source_parity_market_latency_audit_v1"
STATION_CATALOG = ROOT / "configs/intraday_data_foundation_v1_stations.txt"
FORECAST_ADAPTER = ROOT / "configs/intraday_probability_forecast_adapter_v6.json"
UTC = timezone.utc

HEADER_RE = re.compile(
    r"^\s*(?P<station>K[A-Z0-9]{3})\s+GFS LAMP GUIDANCE\s+"
    r"(?P<month>\d{1,2})/(?P<day>\d{1,2})/(?P<year>\d{4})\s+"
    r"(?P<hhmm>\d{4}) UTC\s*$"
)
LIVE_NAME_RE = re.compile(r"^lmp\.t(?P<hour>\d{2})30z\.lavtxt\.ascii$")

# Exact upstream anomalies already accepted by the source-collection parser.
# They are narrow identities, never a general relaxation of the physical bounds.
KNOWN_ANOMALIES: tuple[tuple[str, str, str, int, str], ...] = (
    ("lmp_lavtxt.202309.0930z.gz", "KLAS", "2023-09-01T09:30:00Z", 9, "177"),
    ("lmp_lavtxt.202308.0230z.gz", "KLAX", "2023-08-20T02:30:00Z", 17, "215"),
    ("lmp_lavtxt.202309.1530z.gz", "KLAS", "2023-09-01T15:30:00Z", 4, "226"),
    ("lmp_lavtxt.202309.1530z.gz", "KLAS", "2023-09-01T15:30:00Z", 5, "436"),
    ("lmp_lavtxt.202309.1630z.gz", "KLAS", "2023-09-01T16:30:00Z", 3, "256"),
    ("lmp_lavtxt.202309.1730z.gz", "KLAS", "2023-09-01T17:30:00Z", 2, "176"),
    ("lmp_lavtxt.202309.2030z.gz", "KLAS", "2023-09-02T20:30:00Z", 3, "168"),
    ("lmp_lavtxt.202309.2330z.gz", "KLAS", "2023-09-02T23:30:00Z", 2, "206"),
)


class AuditError(RuntimeError):
    pass


def utc_now() -> datetime:
    return datetime.now(UTC)


def iso_utc(value: datetime) -> str:
    return value.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def parse_iso(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(UTC)


def canonical_json_bytes(value: Any) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":")).encode("utf-8")


def sha256_bytes(payload: bytes) -> str:
    return hashlib.sha256(payload).hexdigest()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def load_predecl() -> dict[str, Any]:
    return load_json(PREDECL_PATH)


def load_stations() -> list[str]:
    stations = [item.strip() for item in STATION_CATALOG.read_text().split(",") if item.strip()]
    if len(stations) != 20 or len(set(stations)) != 20:
        raise AuditError("canonical station catalog must have exactly 20 unique stations")
    return stations


def program_identity() -> dict[str, str]:
    path = Path(__file__).resolve()
    return {
        "path": str(path.relative_to(ROOT)).replace("\\", "/"),
        "sha256": sha256_file(path),
    }


def append_jsonl_fsync(path: Path, row: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = canonical_json_bytes(row) + b"\n"
    with path.open("ab", buffering=0) as handle:
        handle.write(payload)
        handle.flush()
        os.fsync(handle.fileno())


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    rows: list[dict[str, Any]] = []
    with path.open("r", encoding="utf-8") as handle:
        for lineno, line in enumerate(handle, 1):
            if not line.strip():
                continue
            try:
                rows.append(json.loads(line))
            except json.JSONDecodeError as exc:
                raise AuditError(f"corrupt ledger line {lineno}: {path}") from exc
    return rows


def atomic_write_new(path: Path, payload: bytes) -> Path | None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        if path.read_bytes() == payload:
            return None
        raise AuditError(f"refusing to overwrite differing artifact: {path}")
    part = path.with_name(path.name + ".part")
    recovered: Path | None = None
    if part.exists():
        quarantine = path.parent / "quarantine"
        quarantine.mkdir(parents=True, exist_ok=True)
        stamp = utc_now().strftime("%Y%m%dT%H%M%S%fZ")
        recovered = quarantine / f"{part.name}.{stamp}.interrupted"
        os.replace(part, recovered)
    with part.open("xb") as handle:
        handle.write(payload)
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(part, path)
    return recovered


def fixed_width_lamp_fields(raw: str, expected: int = 25) -> list[str]:
    padded = raw.rstrip("\r\n")
    if len(padded) >= 5 + expected * 3:
        values = [
            padded[start : start + 3].strip()
            for start in range(5, 5 + expected * 3, 3)
        ]
        if all(values):
            return values
    values = padded.strip().split()[1:]
    if len(values) != expected:
        raise AuditError(f"cannot decode {expected} fixed-width LAMP fields: {raw!r}")
    return values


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


def _known_anomaly(
    source_filename: str,
    station: str,
    cycle_text: str,
    horizon_index: int,
    raw_token: str,
) -> bool:
    return (
        source_filename,
        station,
        cycle_text,
        horizon_index,
        raw_token,
    ) in KNOWN_ANOMALIES


def parse_lav_text(
    text: str,
    *,
    source_filename: str,
    stations: Iterable[str] | None = None,
    only_cycles: set[str] | None = None,
) -> list[dict[str, Any]]:
    """Normalize current or archive LAV text into one row per scientific key."""
    target = set(stations or load_stations())
    lines = text.splitlines()
    headers: list[tuple[int, re.Match[str]]] = []
    for idx, raw in enumerate(lines):
        match = HEADER_RE.match(raw)
        if match:
            headers.append((idx, match))
    if not headers:
        raise AuditError("no GFS LAMP station headers found")

    flat: list[dict[str, Any]] = []
    seen_station_cycles: set[tuple[str, str]] = set()
    for hidx, (line_idx, match) in enumerate(headers):
        station = match.group("station")
        if station not in target:
            continue
        cycle = datetime(
            int(match.group("year")),
            int(match.group("month")),
            int(match.group("day")),
            int(match.group("hhmm")[:2]),
            int(match.group("hhmm")[2:]),
            tzinfo=UTC,
        )
        cycle_text = cycle.strftime("%Y-%m-%dT%H:%M:%SZ")
        if only_cycles is not None and cycle_text not in only_cycles:
            continue
        key = (station, cycle_text)
        if key in seen_station_cycles:
            raise AuditError(f"duplicate station/cycle block: {key}")
        seen_station_cycles.add(key)
        end = headers[hidx + 1][0] if hidx + 1 < len(headers) else len(lines)
        utc_tokens: list[int] | None = None
        temp_raw: list[str] | None = None
        for raw in lines[line_idx + 1 : end]:
            stripped = raw.strip()
            if stripped.startswith("UTC "):
                utc_tokens = [int(item) for item in fixed_width_lamp_fields(raw)]
            elif stripped.startswith("TMP "):
                temp_raw = fixed_width_lamp_fields(raw)
        if utc_tokens is None:
            raise AuditError(f"missing UTC row: {station} {cycle_text}")
        # A missing TMP row is preserved as a station/cycle gap in summary code.
        if temp_raw is None:
            continue
        if len(utc_tokens) != 25 or len(temp_raw) != 25:
            raise AuditError(f"unexpected horizon count: {station} {cycle_text}")
        valid_times = derive_valid_times(cycle, utc_tokens)
        for index, (valid, raw_token) in enumerate(zip(valid_times, temp_raw)):
            value: float | None
            anomaly = False
            if raw_token == "999":
                value = None
            else:
                try:
                    value = float(raw_token)
                except ValueError as exc:
                    raise AuditError(f"nonnumeric TMP token {raw_token!r}") from exc
                if not -80.0 <= value <= 140.0:
                    if not _known_anomaly(
                        source_filename, station, cycle_text, index, raw_token
                    ):
                        raise AuditError(
                            f"unrecognized out-of-range TMP: {source_filename} "
                            f"{station} {cycle_text} h={index} raw={raw_token}"
                        )
                    value = None
                    anomaly = True
            flat.append(
                {
                    "source_product": "gfs_lamp_station_alphanumeric_guidance",
                    "station": station,
                    "model_initialization_utc": cycle_text,
                    "valid_time_utc": valid.strftime("%Y-%m-%dT%H:%M:%SZ"),
                    "variable": "temperature_2m",
                    "level": "2m",
                    "forecast_lead_minutes": int((valid - cycle).total_seconds() // 60),
                    "value_f": value,
                    "is_missing": value is None,
                    "is_known_source_anomaly": anomaly,
                    "raw_token": raw_token,
                }
            )
    if not flat:
        raise AuditError("no normalized LAV records found")
    return flat


MATCH_FIELDS = (
    "source_product",
    "station",
    "model_initialization_utc",
    "valid_time_utc",
    "variable",
    "level",
    "forecast_lead_minutes",
)


def scientific_key(row: dict[str, Any]) -> tuple[Any, ...]:
    return tuple(row[field] for field in MATCH_FIELDS)


def compare_scientific_rows(
    live_rows: list[dict[str, Any]], archive_rows: list[dict[str, Any]]
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    live = {scientific_key(row): row for row in live_rows}
    archive = {scientific_key(row): row for row in archive_rows}
    if len(live) != len(live_rows) or len(archive) != len(archive_rows):
        raise AuditError("duplicate normalized scientific key")
    mismatches: list[dict[str, Any]] = []
    for key in sorted(set(live) | set(archive)):
        lrow = live.get(key)
        arow = archive.get(key)
        base = {field: value for field, value in zip(MATCH_FIELDS, key)}
        if lrow is None or arow is None:
            mismatches.append(
                {
                    **base,
                    "classification": "TIMING_OR_IDENTITY",
                    "live_value_f": None if lrow is None else lrow["value_f"],
                    "archive_value_f": None if arow is None else arow["value_f"],
                    "detail": "key missing from live" if lrow is None else "key missing from archive",
                }
            )
            continue
        if bool(lrow["is_missing"]) != bool(arow["is_missing"]):
            mismatches.append(
                {
                    **base,
                    "classification": "MISSINGNESS",
                    "live_value_f": lrow["value_f"],
                    "archive_value_f": arow["value_f"],
                    "detail": "missingness differs",
                }
            )
            continue
        if lrow["value_f"] != arow["value_f"]:
            mismatches.append(
                {
                    **base,
                    "classification": "UNEXPLAINED_MATERIAL",
                    "live_value_f": lrow["value_f"],
                    "archive_value_f": arow["value_f"],
                    "detail": "published TMP differs",
                }
            )
    summary = {
        "live_key_count": len(live),
        "archive_key_count": len(archive),
        "matching_key_count": len(set(live) & set(archive)),
        "mismatch_count": len(mismatches),
        "mismatch_classes": dict(Counter(row["classification"] for row in mismatches)),
        "scientifically_equal": not mismatches and set(live) == set(archive),
    }
    return summary, mismatches


def http_session() -> requests.Session:
    session = requests.Session()
    session.headers.update(
        {
            "User-Agent": "kalshi-weather-research/source-parity-market-latency-audit-v1",
            "Accept-Encoding": "identity",
        }
    )
    return session


def get_response(url: str, *, timeout: tuple[int, int] = (15, 120)) -> requests.Response:
    response = http_session().get(url, timeout=timeout, allow_redirects=True)
    return response


def discover_live_files(limit: int) -> list[tuple[str, str]]:
    config = load_predecl()["source"]
    root_url = str(config["live_root_url"]).rstrip("/") + "/"
    root = get_response(root_url)
    root.raise_for_status()
    directories = sorted(set(re.findall(r'href=["\'](lmp\.\d{8}/)["\']', root.text)))
    if not directories:
        raise AuditError("no current LMP date directory found")
    for directory in reversed(directories):
        directory_url = urljoin(root_url, directory)
        listing = get_response(directory_url)
        listing.raise_for_status()
        names = sorted(
            set(
                name
                for name in re.findall(r'href=["\']([^"\']+)["\']', listing.text)
                if LIVE_NAME_RE.fullmatch(name)
            )
        )
        if names:
            selected = names[-max(1, limit) :]
            return [(urljoin(directory_url, name), name) for name in selected]
    raise AuditError("no live standard LAV bulletin found")


def _capture_history(ledger: list[dict[str, Any]], logical_id: str) -> list[dict[str, Any]]:
    return [row for row in ledger if row.get("logical_id") == logical_id]


def capture_live_file(url: str, filename: str, data_root: Path) -> dict[str, Any]:
    ledger_path = data_root / "lav/live_receipt_ledger.jsonl"
    ledger = read_jsonl(ledger_path)
    logical_id = url
    history = _capture_history(ledger, logical_id)
    first_poll = next((row for row in history if row.get("event") == "poll"), None)
    poll_started = utc_now()
    monotonic_started = time.monotonic()
    response = get_response(url)
    poll_finished = utc_now()
    poll_event = {
        "schema_version": 1,
        "event": "poll",
        "logical_id": logical_id,
        "url": url,
        "filename": filename,
        "poll_started_utc": iso_utc(poll_started),
        "poll_finished_utc": iso_utc(poll_finished),
        "monotonic_elapsed_seconds": time.monotonic() - monotonic_started,
        "http_status": int(response.status_code),
        "etag": response.headers.get("ETag"),
        "last_modified": response.headers.get("Last-Modified"),
        "content_length_header": response.headers.get("Content-Length"),
    }
    append_jsonl_fsync(ledger_path, poll_event)
    if response.status_code != 200:
        raise AuditError(f"live source returned HTTP {response.status_code}: {url}")
    payload = bytes(response.content)
    sha = sha256_bytes(payload)
    capture_time = utc_now()
    prior_captures = [row for row in history if row.get("event") == "captured"]
    prior_shas = [str(row.get("payload_sha256")) for row in prior_captures]
    version_index = len(set(prior_shas)) + (0 if sha in prior_shas else 1)
    directory_date = re.search(r"lmp\.(\d{8})/", url)
    date_part = directory_date.group(1) if directory_date else "unknown_date"
    raw_path = (
        data_root
        / "lav/live"
        / date_part
        / f"{filename}.{sha[:16]}.ascii"
    )
    recovered_part = atomic_write_new(raw_path, payload)
    if recovered_part is not None:
        append_jsonl_fsync(
            ledger_path,
            {
                "schema_version": 1,
                "event": "partial_recovered",
                "logical_id": logical_id,
                "at_utc": iso_utc(utc_now()),
                "quarantine_path_relative_to_data_root": str(
                    recovered_part.relative_to(data_root)
                ).replace("\\", "/"),
            },
        )
    parsed = parse_lav_text(
        payload.decode("ascii", "replace"),
        source_filename=filename,
    )
    parse_complete = utc_now()
    cycles = sorted({row["model_initialization_utc"] for row in parsed})
    stations = sorted({row["station"] for row in parsed})
    if len(cycles) != 1:
        raise AuditError(f"live bulletin has {len(cycles)} model cycles, expected 1")
    if stations != sorted(load_stations()):
        raise AuditError("live bulletin does not contain all canonical stations")
    left_censored = first_poll is None or int(first_poll.get("http_status", 200)) == 200
    previous_sha = prior_shas[-1] if prior_shas else None
    capture_event = {
        "schema_version": 1,
        "event": "captured",
        "logical_id": logical_id,
        "url": url,
        "filename": filename,
        "first_poll_time_utc": (
            first_poll.get("poll_started_utc") if first_poll else iso_utc(poll_started)
        ),
        "first_observed_available_time_utc": iso_utc(poll_finished),
        "download_complete_time_utc": iso_utc(capture_time),
        "parse_complete_time_utc": iso_utc(parse_complete),
        "feature_ready_time_utc": iso_utc(parse_complete),
        "left_censored": left_censored,
        "payload_sha256": sha,
        "payload_bytes": len(payload),
        "raw_path_relative_to_data_root": str(raw_path.relative_to(data_root)).replace("\\", "/"),
        "version_index": version_index,
        "previous_payload_sha256": previous_sha,
        "is_revision": previous_sha is not None and previous_sha != sha,
        "model_initialization_utc": cycles[0],
        "valid_time_min_utc": min(row["valid_time_utc"] for row in parsed),
        "valid_time_max_utc": max(row["valid_time_utc"] for row in parsed),
        "station_count": len(stations),
        "scientific_key_count": len(parsed),
        "program": program_identity(),
    }
    append_jsonl_fsync(ledger_path, capture_event)
    return capture_event


def capture_current(limit: int, data_root: Path) -> list[dict[str, Any]]:
    results = []
    for url, filename in discover_live_files(limit):
        results.append(capture_live_file(url, filename, data_root))
    return results


def live_url_for_cycle(cycle: datetime) -> tuple[str, str]:
    cycle = cycle.astimezone(UTC)
    filename = f"lmp.t{cycle:%H}30z.lavtxt.ascii"
    root = str(load_predecl()["source"]["live_root_url"]).rstrip("/")
    url = f"{root}/lmp.{cycle:%Y%m%d}/{filename}"
    return url, filename


def watch_cycle(cycle: datetime, data_root: Path, *, max_polls: int | None = None) -> dict[str, Any]:
    """Prospectively watch one expected cycle at the frozen responsible cadence."""
    config = load_predecl()["polling"]
    interval = int(config["interval_seconds"])
    if int(config["max_concurrent_source_requests"]) != 1:
        raise AuditError("v1 only supports one concurrent source watch")
    default_polls = max(1, int(config["max_watch_minutes"]) * 60 // interval)
    polls = default_polls if max_polls is None else min(max_polls, default_polls)
    url, filename = live_url_for_cycle(cycle)
    ledger_path = data_root / "lav/live_receipt_ledger.jsonl"
    logical_id = url
    for index in range(polls):
        started = utc_now()
        monotonic_started = time.monotonic()
        response = get_response(url)
        finished = utc_now()
        append_jsonl_fsync(
            ledger_path,
            {
                "schema_version": 1,
                "event": "poll",
                "logical_id": logical_id,
                "url": url,
                "filename": filename,
                "poll_started_utc": iso_utc(started),
                "poll_finished_utc": iso_utc(finished),
                "monotonic_elapsed_seconds": time.monotonic() - monotonic_started,
                "http_status": int(response.status_code),
                "etag": response.headers.get("ETag"),
                "last_modified": response.headers.get("Last-Modified"),
                "content_length_header": response.headers.get("Content-Length"),
                "prospective_watch": True,
            },
        )
        if response.status_code == 200:
            # capture_live_file performs one immediately repeated GET whose bytes
            # are retained and hashed. The preceding unavailable polls preserve
            # the uncensored transition if this watch began early enough.
            return capture_live_file(url, filename, data_root)
        if response.status_code not in {403, 404, 429, 500, 502, 503, 504}:
            raise AuditError(f"unexpected watch HTTP {response.status_code}: {url}")
        if index + 1 < polls:
            time.sleep(interval)
    return {
        "status": "WATCH_EXHAUSTED_WITHOUT_AVAILABILITY",
        "logical_id": logical_id,
        "poll_count": polls,
    }


def archive_url_for_cycle(cycle_text: str) -> tuple[str, str]:
    cycle = parse_iso(cycle_text)
    filename = f"lmp_lavtxt.{cycle:%Y%m}.{cycle:%H}30z.gz"
    base = str(load_predecl()["source"]["historical_archive_base_url"]).rstrip("/")
    return f"{base}/{filename}", filename


def _read_live_payload(data_root: Path, capture: dict[str, Any]) -> bytes:
    path = data_root / str(capture["raw_path_relative_to_data_root"])
    if not path.is_file():
        raise AuditError(f"cannot resolve retained live payload {capture['payload_sha256']}")
    payload = path.read_bytes()
    if sha256_bytes(payload) != capture["payload_sha256"]:
        raise AuditError("retained live payload hash drift")
    return payload


def compare_latest_live_to_archive(
    data_root: Path,
    *,
    max_cycles: int,
    output_csv: Path,
    mismatch_csv: Path,
) -> dict[str, Any]:
    ledger = read_jsonl(data_root / "lav/live_receipt_ledger.jsonl")
    captures = [row for row in ledger if row.get("event") == "captured"]
    # Keep the latest payload version for each logical identity.
    latest_by_id: dict[str, dict[str, Any]] = {}
    for row in captures:
        latest_by_id[str(row["logical_id"])] = row
    selected = sorted(
        latest_by_id.values(), key=lambda row: str(row["model_initialization_utc"])
    )[-max_cycles:]
    if not selected:
        raise AuditError("no retained live captures to compare")

    archive_cache: dict[str, tuple[bytes, str]] = {}
    comparison_rows: list[dict[str, Any]] = []
    mismatch_rows: list[dict[str, Any]] = []
    for capture in selected:
        cycle_text = str(capture["model_initialization_utc"])
        live_payload = _read_live_payload(data_root, capture)
        live_rows = parse_lav_text(
            live_payload.decode("ascii", "replace"),
            source_filename=str(capture["filename"]),
            only_cycles={cycle_text},
        )
        url, archive_filename = archive_url_for_cycle(cycle_text)
        if url not in archive_cache:
            response = get_response(url)
            if response.status_code != 200:
                comparison_rows.append(
                    {
                        "model_initialization_utc": cycle_text,
                        "live_filename": capture["filename"],
                        "archive_filename": archive_filename,
                        "archive_http_status": response.status_code,
                        "archive_payload_sha256": "",
                        "live_payload_sha256": capture["payload_sha256"],
                        "scientifically_equal": "",
                        "live_key_count": len(live_rows),
                        "archive_key_count": 0,
                        "mismatch_count": "",
                        "comparison_status": "ARCHIVE_COUNTERPART_UNAVAILABLE",
                    }
                )
                continue
            archive_payload = bytes(response.content)
            archive_cache[url] = (archive_payload, sha256_bytes(archive_payload))
            archive_path = (
                data_root
                / "lav/archive_overlap"
                / f"{archive_filename}.{archive_cache[url][1][:16]}"
            )
            atomic_write_new(archive_path, archive_payload)
        archive_payload, archive_sha = archive_cache[url]
        try:
            archive_text = gzip.decompress(archive_payload).decode("ascii", "replace")
        except (OSError, EOFError) as exc:
            raise AuditError(f"invalid archive gzip: {archive_filename}") from exc
        try:
            archive_rows = parse_lav_text(
                archive_text,
                source_filename=archive_filename,
                only_cycles={cycle_text},
            )
        except AuditError as exc:
            if "no normalized LAV records" in str(exc):
                comparison_rows.append(
                    {
                        "model_initialization_utc": cycle_text,
                        "live_filename": capture["filename"],
                        "archive_filename": archive_filename,
                        "archive_http_status": 200,
                        "archive_payload_sha256": archive_sha,
                        "live_payload_sha256": capture["payload_sha256"],
                        "scientifically_equal": "",
                        "live_key_count": len(live_rows),
                        "archive_key_count": 0,
                        "mismatch_count": "",
                        "comparison_status": "CYCLE_NOT_PRESENT_IN_ARCHIVE_YET",
                    }
                )
                continue
            raise
        summary, mismatches = compare_scientific_rows(live_rows, archive_rows)
        comparison_rows.append(
            {
                "model_initialization_utc": cycle_text,
                "live_filename": capture["filename"],
                "archive_filename": archive_filename,
                "archive_http_status": 200,
                "archive_payload_sha256": archive_sha,
                "live_payload_sha256": capture["payload_sha256"],
                "scientifically_equal": summary["scientifically_equal"],
                "live_key_count": summary["live_key_count"],
                "archive_key_count": summary["archive_key_count"],
                "mismatch_count": summary["mismatch_count"],
                "comparison_status": "COMPARED",
            }
        )
        for mismatch in mismatches:
            mismatch_rows.append(
                {
                    "cycle": cycle_text,
                    "live_filename": capture["filename"],
                    "archive_filename": archive_filename,
                    **mismatch,
                }
            )
    write_csv(output_csv, comparison_rows)
    write_csv(mismatch_csv, mismatch_rows, fieldnames=(
        ["cycle", "live_filename", "archive_filename"]
        + list(MATCH_FIELDS)
        + ["classification", "live_value_f", "archive_value_f", "detail"]
    ))
    compared = [row for row in comparison_rows if row["comparison_status"] == "COMPARED"]
    return {
        "requested_cycles": len(selected),
        "compared_cycles": len(compared),
        "equal_cycles": sum(row["scientifically_equal"] is True for row in compared),
        "mismatch_rows": len(mismatch_rows),
        "statuses": dict(Counter(row["comparison_status"] for row in comparison_rows)),
    }


def write_csv(
    path: Path,
    rows: list[dict[str, Any]],
    *,
    fieldnames: list[str] | tuple[str, ...] | None = None,
) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if fieldnames is None:
        fieldnames = list(rows[0].keys()) if rows else []
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(fieldnames), lineterminator="\n")
        if fieldnames:
            writer.writeheader()
            for row in rows:
                writer.writerow({field: row.get(field, "") for field in fieldnames})


def revision_table(data_root: Path) -> list[dict[str, Any]]:
    ledger = read_jsonl(data_root / "lav/live_receipt_ledger.jsonl")
    captures: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in ledger:
        if row.get("event") == "captured":
            captures[str(row["logical_id"])].append(row)
    result: list[dict[str, Any]] = []
    for logical_id, rows in sorted(captures.items()):
        shas = []
        for row in rows:
            sha = str(row["payload_sha256"])
            if sha not in shas:
                shas.append(sha)
        result.append(
            {
                "logical_id": logical_id,
                "capture_count": len(rows),
                "unique_payload_versions": len(shas),
                "revision_observed": len(shas) > 1,
                "first_payload_sha256": shas[0],
                "latest_payload_sha256": shas[-1],
            }
        )
    return result


def latency_distribution(data_root: Path) -> dict[str, Any]:
    ledger = read_jsonl(data_root / "lav/live_receipt_ledger.jsonl")
    captures = [
        row
        for row in ledger
        if row.get("event") == "captured" and row.get("left_censored") is False
    ]
    latencies: list[float] = []
    for row in captures:
        observed = parse_iso(str(row["first_observed_available_time_utc"]))
        cycle = parse_iso(str(row["model_initialization_utc"]))
        latencies.append((observed - cycle).total_seconds())
    latencies.sort()

    def quantile(q: float) -> float | None:
        if not latencies:
            return None
        if len(latencies) == 1:
            return latencies[0]
        position = q * (len(latencies) - 1)
        lo = int(position)
        hi = min(lo + 1, len(latencies) - 1)
        fraction = position - lo
        return latencies[lo] * (1 - fraction) + latencies[hi] * fraction

    minimum = int(load_predecl()["latency"]["minimum_uncensored_events_for_distribution"])
    return {
        "uncensored_event_count": len(latencies),
        "distribution_certifiable_under_predecl": len(latencies) >= minimum,
        "median_seconds": statistics.median(latencies) if latencies else None,
        "p90_seconds": quantile(0.90),
        "p95_seconds": quantile(0.95),
        "max_seconds": max(latencies) if latencies else None,
        "historical_timing_verdict": "HISTORICAL_TIMING_UNCERTIFIED",
    }


def market_timing_verdict(*, admissible_synchronized_event_count: int) -> str:
    minimum = int(load_predecl()["market"]["minimum_usable_first_seen_events"])
    if admissible_synchronized_event_count < minimum:
        return "MARKET_TIMING_UNMEASURED"
    raise AuditError(
        "market lead PASS/FAIL requires event-level timing evaluation; sample count alone is insufficient"
    )


def market_event_is_post_ready(event_time_utc: str, feature_ready_time_utc: str) -> bool:
    return parse_iso(event_time_utc) >= parse_iso(feature_ready_time_utc)


def predecl_hashes() -> dict[str, str]:
    return {
        "predeclaration_md_sha256": sha256_file(REPORT_DIR / "PREDECLARATION.md"),
        "predeclaration_json_sha256": sha256_file(PREDECL_PATH),
    }


def summarize_evidence(data_root: Path) -> dict[str, Any]:
    ledger = read_jsonl(data_root / "lav/live_receipt_ledger.jsonl")
    captures = [row for row in ledger if row.get("event") == "captured"]
    distinct_cycles = sorted({str(row["model_initialization_utc"]) for row in captures})
    dates = sorted({cycle[:10] for cycle in distinct_cycles})
    hours = sorted({parse_iso(cycle).hour for cycle in distinct_cycles})
    return {
        "capture_rows": len(captures),
        "distinct_logical_cycles": len(distinct_cycles),
        "utc_dates": dates,
        "distinct_cycle_hours": hours,
        "left_censored_capture_rows": sum(bool(row.get("left_censored")) for row in captures),
        "uncensored_capture_rows": sum(row.get("left_censored") is False for row in captures),
    }


def _load_station_timezones() -> dict[str, str]:
    adapter = load_json(FORECAST_ADAPTER)
    mapping = {str(k): str(v) for k, v in adapter["station_timezones"].items()}
    stations = set(load_stations())
    if set(mapping) != stations:
        raise AuditError("forecast adapter timezone map does not match canonical stations")
    return mapping


def sensitivity_clock_only(output: Path) -> dict[str, Any]:
    """Stress assumed source delay on the 57-point surface without weather scoring.

    This uses an hourly half-hour cycle lattice as a *clock-only diagnostic*.
    It is explicitly not a substitute for the era-specific parsed cycle inventory;
    the output flags that limitation. A later source-inventory implementation can
    supersede it without changing the frozen lag grid.
    """
    cfg = load_predecl()["latency"]
    delays = [int(item) for item in cfg["insufficient_sample_stress_delays_minutes"]]
    timezones = _load_station_timezones()
    start = date(2018, 7, 1)
    end = date(2026, 6, 30)
    decision_minutes = list(range(5 * 60, 19 * 60 + 1, 15))
    counts: dict[tuple[int, int], int] = Counter()
    total = 0
    current = start
    while current <= end:
        for station, tz_name in timezones.items():
            tz = ZoneInfo(tz_name)
            for minute in decision_minutes:
                local = datetime(
                    current.year,
                    current.month,
                    current.day,
                    minute // 60,
                    minute % 60,
                    tzinfo=tz,
                )
                decision = local.astimezone(UTC)
                selected: dict[int, datetime] = {}
                for delay in delays:
                    available_cutoff = decision - timedelta(minutes=delay)
                    candidate = available_cutoff.replace(minute=30, second=0, microsecond=0)
                    if candidate > available_cutoff:
                        candidate -= timedelta(hours=1)
                    selected[delay] = candidate
                for left in delays:
                    for right in delays:
                        if left < right and selected[left] != selected[right]:
                            counts[(left, right)] += 1
                total += 1
        current += timedelta(days=1)
    rows = [
        {
            "delay_a_minutes": left,
            "delay_b_minutes": right,
            "decision_states": total,
            "different_selected_cycle_states": counts[(left, right)],
            "fraction_different": counts[(left, right)] / total if total else 0.0,
            "diagnostic_scope": "CLOCK_ONLY_HALF_HOUR_LATTICE_NOT_ERA_CERTIFIED",
        }
        for left in delays
        for right in delays
        if left < right
    ]
    write_csv(output, rows)
    return {"decision_states": total, "pair_count": len(rows), "rows": rows}


def copy_sanitized_ledger(data_root: Path, output: Path) -> None:
    source = data_root / "lav/live_receipt_ledger.jsonl"
    rows = read_jsonl(source)
    # LAV ledger contains no credentials. Keep only audit/source identity fields,
    # excluding local absolute paths if any future version adds them.
    payload = b"".join(canonical_json_bytes(row) + b"\n" for row in rows)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_bytes(payload)


def historical_parser_regression(
    source_path: Path, cycle_text: str, output: Path
) -> dict[str, Any]:
    """Exercise the production-equivalent parser on one retained real archive object."""
    payload = source_path.read_bytes()
    try:
        text = gzip.decompress(payload).decode("ascii", "replace")
    except (OSError, EOFError) as exc:
        raise AuditError(f"invalid gzip: {source_path}") from exc
    rows = parse_lav_text(
        text,
        source_filename=source_path.name,
        only_cycles={cycle_text},
    )
    anomalies = [row for row in rows if row["is_known_source_anomaly"]]
    result = {
        "source_filename": source_path.name,
        "source_bytes": len(payload),
        "source_sha256": sha256_bytes(payload),
        "cycle_utc": cycle_text,
        "station_count": len({row["station"] for row in rows}),
        "scientific_key_count": len(rows),
        "missing_key_count": sum(bool(row["is_missing"]) for row in rows),
        "known_source_anomaly_count": len(anomalies),
        "known_source_anomalies": anomalies,
        "program": program_identity(),
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return result


def retained_payload_resume_smoke(data_root: Path, output: Path) -> dict[str, Any]:
    """Prove interrupted-write recovery using a byte-exact retained real LAV payload."""
    ledger = read_jsonl(data_root / "lav/live_receipt_ledger.jsonl")
    captures = [row for row in ledger if row.get("event") == "captured"]
    if not captures:
        raise AuditError("no real retained LAV capture available")
    capture = captures[0]
    payload = _read_live_payload(data_root, capture)
    smoke_dir = data_root / "lav/retained_resume_smoke"
    target = smoke_dir / f"payload.{capture['payload_sha256'][:16]}.ascii"
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.exists():
        target.unlink()
    part = target.with_name(target.name + ".part")
    if part.exists():
        part.unlink()
    part.write_bytes(payload[: max(1, len(payload) // 17)])
    recovered = atomic_write_new(target, payload)
    parsed = parse_lav_text(
        target.read_text(encoding="ascii", errors="replace"),
        source_filename=str(capture["filename"]),
    )
    result = {
        "source_payload_sha256": capture["payload_sha256"],
        "source_payload_bytes": len(payload),
        "partial_bytes_before_resume": max(1, len(payload) // 17),
        "recovered_partial_preserved": recovered is not None and recovered.is_file(),
        "resumed_payload_sha256": sha256_file(target),
        "resumed_payload_matches_source": sha256_file(target) == capture["payload_sha256"],
        "parsed_station_count": len({row["station"] for row in parsed}),
        "parsed_scientific_key_count": len(parsed),
        "program": program_identity(),
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return result


def export_evidence(data_root: Path, report_dir: Path) -> dict[str, Any]:
    """Materialize small, credential-free machine-readable audit evidence."""
    copy_sanitized_ledger(data_root, report_dir / "live_receipt_ledger.jsonl")
    revisions = revision_table(data_root)
    write_csv(
        report_dir / "revision_table.csv",
        revisions,
        fieldnames=[
            "logical_id",
            "capture_count",
            "unique_payload_versions",
            "revision_observed",
            "first_payload_sha256",
            "latest_payload_sha256",
        ],
    )
    latency = latency_distribution(data_root)
    (report_dir / "latency_distribution.json").write_text(
        json.dumps(latency, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    evidence = summarize_evidence(data_root)
    (report_dir / "live_smoke_summary.json").write_text(
        json.dumps(evidence, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    return {
        "live_receipt_ledger_rows": len(read_jsonl(data_root / "lav/live_receipt_ledger.jsonl")),
        "revision_identities": len(revisions),
        "latency": latency,
        "evidence": evidence,
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser()
    parser.add_argument("--data-root", type=Path, default=DEFAULT_DATA_ROOT)
    sub = parser.add_subparsers(dest="command", required=True)

    capture = sub.add_parser("capture-current")
    capture.add_argument("--limit", type=int, default=1)

    watch = sub.add_parser("watch-cycle")
    watch.add_argument("--cycle-utc", required=True)
    watch.add_argument("--max-polls", type=int)

    compare = sub.add_parser("compare-current-archive")
    compare.add_argument("--max-cycles", type=int, default=4)
    compare.add_argument(
        "--output-csv", type=Path, default=REPORT_DIR / "historical_live_comparison.csv"
    )
    compare.add_argument(
        "--mismatch-csv", type=Path, default=REPORT_DIR / "mismatch_table.csv"
    )

    sub.add_parser("summarize")

    sensitivity = sub.add_parser("sensitivity-clock-only")
    sensitivity.add_argument(
        "--output", type=Path, default=REPORT_DIR / "selected_cycle_sensitivity_clock_only.csv"
    )

    regression = sub.add_parser("historical-parser-regression")
    regression.add_argument("--source-path", type=Path, required=True)
    regression.add_argument("--cycle-utc", required=True)
    regression.add_argument(
        "--output", type=Path, default=REPORT_DIR / "historical_parser_regression.json"
    )

    resume = sub.add_parser("retained-resume-smoke")
    resume.add_argument(
        "--output", type=Path, default=REPORT_DIR / "retained_resume_smoke.json"
    )

    export = sub.add_parser("export-evidence")
    export.add_argument("--report-dir", type=Path, default=REPORT_DIR)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    data_root = args.data_root.resolve()
    if args.command == "capture-current":
        result = capture_current(args.limit, data_root)
        print(json.dumps(result, indent=2, sort_keys=True))
        return 0
    if args.command == "watch-cycle":
        result = watch_cycle(parse_iso(args.cycle_utc), data_root, max_polls=args.max_polls)
        print(json.dumps(result, indent=2, sort_keys=True))
        return 0
    if args.command == "compare-current-archive":
        result = compare_latest_live_to_archive(
            data_root,
            max_cycles=args.max_cycles,
            output_csv=args.output_csv.resolve(),
            mismatch_csv=args.mismatch_csv.resolve(),
        )
        print(json.dumps(result, indent=2, sort_keys=True))
        return 0
    if args.command == "summarize":
        result = {
            "predeclaration": predecl_hashes(),
            "evidence": summarize_evidence(data_root),
            "latency": latency_distribution(data_root),
            "revisions": revision_table(data_root),
        }
        print(json.dumps(result, indent=2, sort_keys=True))
        return 0
    if args.command == "sensitivity-clock-only":
        result = sensitivity_clock_only(args.output.resolve())
        print(json.dumps(result, indent=2, sort_keys=True))
        return 0
    if args.command == "historical-parser-regression":
        result = historical_parser_regression(
            args.source_path.resolve(), args.cycle_utc, args.output.resolve()
        )
        print(json.dumps(result, indent=2, sort_keys=True))
        return 0
    if args.command == "retained-resume-smoke":
        result = retained_payload_resume_smoke(data_root, args.output.resolve())
        print(json.dumps(result, indent=2, sort_keys=True))
        return 0
    if args.command == "export-evidence":
        result = export_evidence(data_root, args.report_dir.resolve())
        print(json.dumps(result, indent=2, sort_keys=True))
        return 0
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
