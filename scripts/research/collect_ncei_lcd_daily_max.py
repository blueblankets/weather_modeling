"""Collect NOAA/NCEI LCDv2 daily maximum dry-bulb targets for the NBM panel.

The checked-in NBM feature configuration defines the complete target surface:
120 dates at KATL, KDEN, and KLAX. This collector does not enumerate other
dates or stations and never reads ACIS, Kalshi, forecast, or market files.

NOAA LCDv2 station-year files contain a dedicated ``SOD`` daily-summary row.
The target is ``DailyMaximumDryBulbTemperature`` from that row, not a maximum
constructed from hourly observations. NOAA publishes the bulk files in metric
units, so the preserved Celsius value is converted to Fahrenheit without
interpolation.

Collection evidence is append-only. Full NOAA responses are stored as immutable
content-addressed raw files, while the evidence JSONL retains response headers,
hashes, and each exact source CSV record. A canonical 360-row JSONL and a
machine-readable manifest are materialized from the latest target attempt.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import math
import os
import re
import tempfile
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any, Callable, Iterable, Mapping, Sequence

import requests


ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CONFIG = ROOT / "configs" / "nbm_native_feature_v1.json"
DEFAULT_OUTPUT_DIR = (
    ROOT / "data" / "intraday_weather_model_backfill" / "nbm_native_feature" / "ncei_lcd"
)

STATION_LIST_URL = (
    "https://www.ncei.noaa.gov/oa/local-climatological-data/v2/doc/"
    "lcdv2-station-list.txt"
)
LCD_FILE_TEMPLATE = (
    "https://www.ncei.noaa.gov/oa/local-climatological-data/v2/access/"
    "{year}/LCD_{lcd_station_id}_{year}.csv"
)
EXPECTED_PANEL_STATIONS = ("KATL", "KDEN", "KLAX")
EXPECTED_PANEL_ROWS = 360
TERMINAL_STATUSES = frozenset({"ok", "missing"})
RETRIABLE_STATUS = "error"

_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_HASH_RE = re.compile(r"^[0-9a-f]{64}$")
_NUMBER_RE = re.compile(r"^[+-]?(?:\d+(?:\.\d*)?|\.\d+)$")


class LCDCollectionError(RuntimeError):
    """The target collector cannot preserve the required source contract."""


class PanelValidationError(LCDCollectionError):
    """The checked-in panel is not the exact frozen 360-row surface."""


class StationIdentityError(LCDCollectionError):
    """Primary NOAA metadata does not verify the fixed airport station."""


class SourceFormatError(LCDCollectionError):
    """A NOAA response cannot be interpreted without guessing."""


@dataclass(frozen=True)
class StationIdentity:
    lcd_station_id: str
    expected_name_tokens: tuple[str, ...]
    metadata_lat: float
    metadata_lon: float


# These GHCNh identifiers are fixed from NOAA's primary LCDv2 station list.
# The downloaded metadata must independently verify them before unfinished work
# is collected; names and coordinates prevent substitution of a nearby station.
LCD_STATIONS: dict[str, StationIdentity] = {
    "KATL": StationIdentity(
        lcd_station_id="USW00013874",
        expected_name_tokens=("ATLANTA", "HARTSFIELD"),
        metadata_lat=33.6297,
        metadata_lon=-84.4422,
    ),
    "KDEN": StationIdentity(
        lcd_station_id="USW00003017",
        expected_name_tokens=("DENVER", "INTL", "AP"),
        metadata_lat=39.8467,
        metadata_lon=-104.6561,
    ),
    "KLAX": StationIdentity(
        lcd_station_id="USW00023174",
        expected_name_tokens=("LOS", "ANGELES", "INTL", "AP"),
        metadata_lat=33.9381,
        metadata_lon=-118.3867,
    ),
}


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def iso_utc(value: datetime) -> str:
    if value.tzinfo is None:
        raise ValueError("timestamp must be timezone-aware")
    return value.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def sha256_bytes(payload: bytes) -> str:
    return hashlib.sha256(payload).hexdigest()


def sha256_file(path: Path) -> str:
    return sha256_bytes(path.read_bytes())


def canonical_json(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True)


def _normal_headers(headers: Mapping[str, Any]) -> dict[str, str]:
    return {str(key).lower(): str(value) for key, value in sorted(headers.items())}


def _response_payload(response: Any) -> bytes:
    payload = response.content
    if not isinstance(payload, bytes):
        raise SourceFormatError("HTTP response content must be bytes")
    return payload


def _request(
    session: Any,
    url: str,
    *,
    timeout_seconds: float,
    now_fn: Callable[[], datetime],
) -> tuple[Any, datetime]:
    response = session.get(
        url,
        headers={
            "Accept": "text/csv,text/plain;q=0.9,*/*;q=0.1",
            "User-Agent": "kalshi-weather-research-ncei-lcd/1.0",
        },
        timeout=timeout_seconds,
    )
    retrieved_at = now_fn().astimezone(timezone.utc)
    return response, retrieved_at


def _require_http_200(response: Any, *, url: str) -> bytes:
    if int(response.status_code) != 200:
        raise LCDCollectionError(f"GET {url} returned HTTP {response.status_code}")
    payload = _response_payload(response)
    if not payload:
        raise SourceFormatError(f"GET {url} returned an empty response")
    raw_length = response.headers.get("Content-Length")
    if raw_length is not None:
        try:
            expected_length = int(raw_length)
        except (TypeError, ValueError) as exc:
            raise SourceFormatError(
                f"GET {url} returned invalid Content-Length {raw_length!r}"
            ) from exc
        if expected_length != len(payload):
            raise SourceFormatError(
                f"GET {url} payload length {len(payload)} differs from "
                f"Content-Length {expected_length}"
            )
    return payload


def _write_immutable_raw(raw_dir: Path, payload: bytes, suffix: str) -> tuple[Path, str]:
    digest = sha256_bytes(payload)
    if not _HASH_RE.fullmatch(digest):
        raise AssertionError("SHA-256 implementation returned an invalid digest")
    raw_dir.mkdir(parents=True, exist_ok=True)
    path = raw_dir / f"{digest}{suffix}"
    try:
        with path.open("xb") as handle:
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
    except FileExistsError:
        if sha256_file(path) != digest:
            raise LCDCollectionError(f"immutable raw artifact hash mismatch: {path}")
    return path, digest


def _append_boundary(handle: Any) -> None:
    if handle.tell() == 0:
        return
    handle.seek(-1, os.SEEK_END)
    if handle.read(1) != b"\n":
        handle.seek(0, os.SEEK_END)
        handle.write(b"\n")


def append_evidence(path: Path, records: Iterable[Mapping[str, Any]]) -> int:
    encoded = [
        (canonical_json(dict(record)) + "\n").encode("ascii") for record in records
    ]
    if not encoded:
        return 0
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a+b") as handle:
        _append_boundary(handle)
        handle.seek(0, os.SEEK_END)
        handle.writelines(encoded)
        handle.flush()
        os.fsync(handle.fileno())
    return len(encoded)


def _read_evidence(path: Path) -> tuple[list[dict[str, Any]], list[int]]:
    if not path.exists():
        return [], []
    records: list[dict[str, Any]] = []
    malformed: list[int] = []
    with path.open("rb") as handle:
        for line_number, raw_line in enumerate(handle, start=1):
            if not raw_line.strip():
                continue
            try:
                decoded = raw_line.decode("ascii")
                value = json.loads(decoded)
                if not isinstance(value, dict):
                    raise TypeError("evidence record is not an object")
            except (UnicodeDecodeError, json.JSONDecodeError, TypeError):
                malformed.append(line_number)
                continue
            records.append(value)
    return records, malformed


def _target_key(row: Mapping[str, Any]) -> tuple[str, str]:
    return str(row["station"]), str(row["target_date"])


def stamp_lineage(
    records: Iterable[dict[str, Any]],
    *,
    experiment_config_sha256: str,
    collector_sha256: str,
) -> None:
    for record in records:
        record["experiment_config_sha256"] = experiment_config_sha256
        record["target_collector_sha256"] = collector_sha256


def load_target_attempts(
    evidence_path: Path,
) -> tuple[dict[tuple[str, str], dict[str, Any]], list[int]]:
    records, malformed = _read_evidence(evidence_path)
    latest: dict[tuple[str, str], dict[str, Any]] = {}
    for record in records:
        if record.get("record_type") != "target":
            continue
        try:
            key = _target_key(record)
        except KeyError:
            continue
        latest[key] = record
    return latest, malformed


def load_frozen_panel(config_path: Path) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    try:
        config = json.loads(config_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise PanelValidationError(f"cannot read panel config {config_path}") from exc
    if not isinstance(config, dict):
        raise PanelValidationError("panel config must be a JSON object")
    raw_panel = config.get("panel")
    if not isinstance(raw_panel, list) or len(raw_panel) != EXPECTED_PANEL_ROWS:
        raise PanelValidationError(
            f"panel must contain exactly {EXPECTED_PANEL_ROWS} station-dates"
        )
    raw_stations = config.get("stations")
    if not isinstance(raw_stations, dict) or tuple(sorted(raw_stations)) != tuple(
        sorted(EXPECTED_PANEL_STATIONS)
    ):
        raise PanelValidationError(
            f"panel stations must be exactly {EXPECTED_PANEL_STATIONS!r}"
        )

    panel: list[dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()
    dates_by_station: dict[str, set[str]] = defaultdict(set)
    for position, raw in enumerate(raw_panel):
        if not isinstance(raw, dict):
            raise PanelValidationError(f"panel row {position} is not an object")
        station = str(raw.get("station", "")).upper()
        target_date = str(raw.get("target_date_local", ""))
        station_date_id = str(raw.get("station_date_id", ""))
        if station not in EXPECTED_PANEL_STATIONS:
            raise PanelValidationError(f"unexpected panel station {station!r}")
        if not _DATE_RE.fullmatch(target_date):
            raise PanelValidationError(f"invalid panel target date {target_date!r}")
        try:
            parsed_date = datetime.strptime(target_date, "%Y-%m-%d").date()
        except ValueError as exc:
            raise PanelValidationError(f"invalid panel target date {target_date!r}") from exc
        if station_date_id != f"{station}_{target_date}":
            raise PanelValidationError(f"invalid station_date_id {station_date_id!r}")
        key = station, target_date
        if key in seen:
            raise PanelValidationError(f"duplicate panel station-date {key!r}")
        seen.add(key)
        dates_by_station[station].add(target_date)
        panel.append(
            {
                "station": station,
                "target_date": target_date,
                "year": parsed_date.year,
                "station_date_id": station_date_id,
            }
        )

    date_sets = [dates_by_station[station] for station in EXPECTED_PANEL_STATIONS]
    if any(len(values) != 120 for values in date_sets) or not all(
        values == date_sets[0] for values in date_sets[1:]
    ):
        raise PanelValidationError(
            "each station must contain the same exact 120 target dates"
        )
    return config, panel


def parse_station_list(payload: bytes) -> dict[str, dict[str, Any]]:
    try:
        text = payload.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise SourceFormatError("NOAA LCDv2 station list is not UTF-8") from exc
    stations: dict[str, dict[str, Any]] = {}
    for line_number, raw_line in enumerate(text.splitlines(), start=1):
        line = raw_line.strip()
        if not line:
            continue
        parts = line.split(maxsplit=4)
        if len(parts) != 5:
            raise SourceFormatError(
                f"malformed NOAA station-list row at line {line_number}"
            )
        station_id, raw_lat, raw_lon, raw_elevation, name = parts
        try:
            row = {
                "lcd_station_id": station_id,
                "latitude": float(raw_lat),
                "longitude": float(raw_lon),
                "elevation_m": float(raw_elevation),
                "name": name.strip(),
                "raw_row": raw_line,
            }
        except ValueError as exc:
            raise SourceFormatError(
                f"invalid NOAA station-list coordinates at line {line_number}"
            ) from exc
        if station_id in stations:
            raise SourceFormatError(f"duplicate NOAA station-list ID {station_id}")
        stations[station_id] = row
    if not stations:
        raise SourceFormatError("NOAA LCDv2 station list contains no stations")
    return stations


def _name_contains_tokens(name: str, tokens: Sequence[str]) -> bool:
    words = name.upper().replace("-", " ").replace(",", " ").split()
    normalized = {
        "INTERNATIONAL": "INTL",
        "AIRPORT": "AP",
    }
    word_set = {normalized.get(word, word) for word in words}
    return all(token in word_set for token in tokens)


def validate_station_identities(
    metadata: Mapping[str, Mapping[str, Any]],
    config: Mapping[str, Any],
) -> dict[str, dict[str, Any]]:
    config_stations = config["stations"]
    verified: dict[str, dict[str, Any]] = {}
    for station in EXPECTED_PANEL_STATIONS:
        identity = LCD_STATIONS[station]
        row = metadata.get(identity.lcd_station_id)
        if row is None:
            raise StationIdentityError(
                f"NOAA metadata lacks {identity.lcd_station_id} for {station}"
            )
        if not _name_contains_tokens(str(row["name"]), identity.expected_name_tokens):
            raise StationIdentityError(
                f"NOAA metadata name mismatch for {station}: {row['name']!r}"
            )
        latitude = float(row["latitude"])
        longitude = float(row["longitude"])
        if (
            abs(latitude - identity.metadata_lat) > 0.001
            or abs(longitude - identity.metadata_lon) > 0.001
        ):
            raise StationIdentityError(
                f"NOAA metadata coordinates changed for {station}: "
                f"{latitude}, {longitude}"
            )
        configured = config_stations[station]
        if (
            abs(latitude - float(configured["lat"])) > 0.03
            or abs(longitude - float(configured["lon"])) > 0.03
        ):
            raise StationIdentityError(
                f"NOAA station {identity.lcd_station_id} is not colocated with "
                f"the frozen {station} coordinates"
            )
        verified[station] = dict(row)
    return verified


def iter_csv_records(text: str) -> Iterable[str]:
    """Yield exact CSV records, preserving embedded newlines and quoting."""
    start = 0
    in_quotes = False
    position = 0
    while position < len(text):
        character = text[position]
        if character == '"':
            if in_quotes and position + 1 < len(text) and text[position + 1] == '"':
                position += 2
                continue
            in_quotes = not in_quotes
        elif character in "\r\n" and not in_quotes:
            yield text[start:position]
            if character == "\r" and position + 1 < len(text) and text[position + 1] == "\n":
                position += 1
            start = position + 1
        position += 1
    if in_quotes:
        raise SourceFormatError("NOAA LCD CSV ends inside a quoted field")
    if start < len(text):
        yield text[start:]


def _parse_csv_record(record: str) -> list[str]:
    try:
        rows = list(csv.reader(io.StringIO(record), strict=True))
    except csv.Error as exc:
        raise SourceFormatError("invalid NOAA LCD CSV record") from exc
    if len(rows) != 1:
        raise SourceFormatError("one preserved NOAA CSV record parsed as multiple rows")
    return rows[0]


def parse_lcd_source(
    payload: bytes,
    *,
    station: str,
    target_dates: Sequence[str],
) -> dict[str, dict[str, Any]]:
    identity = LCD_STATIONS[station]
    try:
        text = payload.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise SourceFormatError("NOAA LCD station-year file is not UTF-8") from exc
    records = iter(iter_csv_records(text))
    try:
        raw_header = next(records)
    except StopIteration as exc:
        raise SourceFormatError("NOAA LCD station-year file is empty") from exc
    header = _parse_csv_record(raw_header)
    required = {
        "STATION",
        "DATE",
        "LATITUDE",
        "LONGITUDE",
        "NAME",
        "REPORT_TYPE",
        "DailyMaximumDryBulbTemperature",
    }
    if len(header) != len(set(header)):
        raise SourceFormatError("NOAA LCD CSV contains duplicate column names")
    missing_columns = sorted(required - set(header))
    if missing_columns:
        raise SourceFormatError(f"NOAA LCD CSV lacks columns {missing_columns}")

    target_set = set(target_dates)
    candidates: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for raw_record in records:
        if not raw_record:
            continue
        values = _parse_csv_record(raw_record)
        if len(values) != len(header):
            raise SourceFormatError(
                f"NOAA LCD CSV row has {len(values)} fields; expected {len(header)}"
            )
        row = dict(zip(header, values))
        if row["STATION"] != identity.lcd_station_id:
            raise StationIdentityError(
                f"NOAA LCD file for {station} contains station {row['STATION']!r}"
            )
        target_date = row["DATE"][:10]
        if target_date not in target_set or row["REPORT_TYPE"] != "SOD":
            continue
        candidates[target_date].append(
            {
                "parsed": row,
                "raw_record": raw_record,
            }
        )

    result: dict[str, dict[str, Any]] = {}
    for target_date in target_dates:
        rows = candidates.get(target_date, [])
        if not rows:
            result[target_date] = {
                "status": "missing",
                "reason": "missing_exact_sod_daily_summary_row",
            }
            continue
        if len(rows) != 1:
            result[target_date] = {
                "status": "error",
                "reason": "duplicate_exact_sod_daily_summary_rows",
                "candidate_count": len(rows),
            }
            continue
        source = rows[0]
        row = source["parsed"]
        if not _name_contains_tokens(row["NAME"], identity.expected_name_tokens):
            result[target_date] = {
                "status": "error",
                "reason": "lcd_source_row_name_mismatch",
                "raw_record": source["raw_record"],
                "raw_record_sha256": sha256_bytes(source["raw_record"].encode("utf-8")),
            }
            continue
        try:
            source_lat = float(row["LATITUDE"])
            source_lon = float(row["LONGITUDE"])
        except ValueError:
            result[target_date] = {
                "status": "error",
                "reason": "invalid_lcd_source_row_coordinates",
                "raw_record": source["raw_record"],
                "raw_record_sha256": sha256_bytes(source["raw_record"].encode("utf-8")),
            }
            continue
        if (
            abs(source_lat - identity.metadata_lat) > 0.03
            or abs(source_lon - identity.metadata_lon) > 0.03
        ):
            result[target_date] = {
                "status": "error",
                "reason": "lcd_source_row_coordinates_mismatch",
                "raw_record": source["raw_record"],
                "raw_record_sha256": sha256_bytes(source["raw_record"].encode("utf-8")),
            }
            continue
        raw_temperature = row["DailyMaximumDryBulbTemperature"].strip()
        if not raw_temperature:
            result[target_date] = {
                "status": "missing",
                "reason": "missing_daily_maximum_dry_bulb_temperature",
                "raw_record": source["raw_record"],
                "raw_record_sha256": sha256_bytes(source["raw_record"].encode("utf-8")),
            }
            continue
        if not _NUMBER_RE.fullmatch(raw_temperature):
            result[target_date] = {
                "status": "error",
                "reason": "nonnumeric_daily_maximum_dry_bulb_temperature",
                "raw_record": source["raw_record"],
                "raw_record_sha256": sha256_bytes(source["raw_record"].encode("utf-8")),
            }
            continue
        try:
            temperature_c = Decimal(raw_temperature)
            temperature_f = temperature_c * Decimal(9) / Decimal(5) + Decimal(32)
        except InvalidOperation:
            result[target_date] = {
                "status": "error",
                "reason": "invalid_daily_maximum_dry_bulb_temperature",
            }
            continue
        if not math.isfinite(float(temperature_f)):
            result[target_date] = {
                "status": "error",
                "reason": "nonfinite_daily_maximum_dry_bulb_temperature",
            }
            continue
        result[target_date] = {
            "status": "ok",
            "daily_max_dry_bulb_c": float(temperature_c),
            "daily_max_dry_bulb_f": float(temperature_f),
            "source_report_type": "SOD",
            "source_date": row["DATE"],
            "source_name": row["NAME"],
            "source_latitude": source_lat,
            "source_longitude": source_lon,
            "raw_daily_maximum_dry_bulb_temperature": raw_temperature,
            "raw_record": source["raw_record"],
            "raw_record_sha256": sha256_bytes(source["raw_record"].encode("utf-8")),
        }
    return result


def _base_target_record(
    panel_row: Mapping[str, Any],
    *,
    source_url: str,
    retrieved_at: datetime,
) -> dict[str, Any]:
    station = str(panel_row["station"])
    return {
        "schema_version": 1,
        "record_type": "target",
        "station": station,
        "source_station": LCD_STATIONS[station].lcd_station_id,
        "lcd_station_id": LCD_STATIONS[station].lcd_station_id,
        "target_date": str(panel_row["target_date"]),
        "station_date_id": str(panel_row["station_date_id"]),
        "source_kind": "noaa_ncei_lcdv2_station_year_bulk_csv",
        "source_url": source_url,
        "retrieval_timestamp_utc": iso_utc(retrieved_at),
        "derivation": (
            "exact SOD DailyMaximumDryBulbTemperature; metric Celsius converted "
            "to Fahrenheit as C*9/5+32; no hourly aggregation or interpolation"
        ),
    }


def _error_target_records(
    panel_rows: Sequence[Mapping[str, Any]],
    *,
    source_url: str,
    retrieved_at: datetime,
    reason: str,
    detail: str,
) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    for panel_row in panel_rows:
        record = _base_target_record(
            panel_row, source_url=source_url, retrieved_at=retrieved_at
        )
        record.update(
            {
                "status": RETRIABLE_STATUS,
                "reason": reason,
                "error_detail": detail,
            }
        )
        records.append(record)
    return records


def collect_station_year(
    *,
    station: str,
    year: int,
    panel_rows: Sequence[Mapping[str, Any]],
    verified_station: Mapping[str, Any],
    raw_dir: Path,
    session: Any,
    timeout_seconds: float,
    now_fn: Callable[[], datetime],
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    identity = LCD_STATIONS[station]
    source_url = LCD_FILE_TEMPLATE.format(
        year=year, lcd_station_id=identity.lcd_station_id
    )
    response, retrieved_at = _request(
        session, source_url, timeout_seconds=timeout_seconds, now_fn=now_fn
    )
    payload = _require_http_200(response, url=source_url)
    raw_path, raw_sha = _write_immutable_raw(raw_dir, payload, ".csv")
    headers = _normal_headers(response.headers)
    source_record = {
        "schema_version": 1,
        "record_type": "source_response",
        "station": station,
        "lcd_station_id": identity.lcd_station_id,
        "year": year,
        "source_url": source_url,
        "retrieval_timestamp_utc": iso_utc(retrieved_at),
        "http_status": int(response.status_code),
        "response_headers": headers,
        "raw_response_sha256": raw_sha,
        "raw_response_bytes": len(payload),
        "raw_response_path": str(raw_path),
        "verified_station_metadata": dict(verified_station),
    }
    try:
        parsed = parse_lcd_source(
            payload,
            station=station,
            target_dates=[str(row["target_date"]) for row in panel_rows],
        )
    except LCDCollectionError as exc:
        targets = _error_target_records(
            panel_rows,
            source_url=source_url,
            retrieved_at=retrieved_at,
            reason="source_format_or_identity_error",
            detail=f"{type(exc).__name__}: {exc}",
        )
        for record in targets:
            record.update(
                {
                    "source_http_status": int(response.status_code),
                    "source_response_sha256": raw_sha,
                    "source_response_headers": headers,
                }
            )
        return source_record, targets
    targets: list[dict[str, Any]] = []
    for panel_row in panel_rows:
        target_date = str(panel_row["target_date"])
        record = _base_target_record(
            panel_row, source_url=source_url, retrieved_at=retrieved_at
        )
        record.update(
            {
                "source_http_status": int(response.status_code),
                "source_response_sha256": raw_sha,
                "source_response_headers": headers,
            }
        )
        record.update(parsed[target_date])
        targets.append(record)
    return source_record, targets


def _atomic_write(path: Path, payload: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        mode="wb", dir=path.parent, prefix=f".{path.name}.", delete=False
    ) as handle:
        temp_path = Path(handle.name)
        handle.write(payload)
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(temp_path, path)


def materialize(
    *,
    config_path: Path,
    panel: Sequence[Mapping[str, Any]],
    evidence_path: Path,
    targets_path: Path,
    manifest_path: Path,
    metadata_certificate: Mapping[str, Any] | None,
    now_fn: Callable[[], datetime],
) -> dict[str, Any]:
    latest, malformed_lines = load_target_attempts(evidence_path)
    canonical_rows: list[dict[str, Any]] = []
    for panel_row in panel:
        key = str(panel_row["station"]), str(panel_row["target_date"])
        row = latest.get(key)
        if row is None:
            canonical_rows.append(
                {
                    "schema_version": 1,
                    "record_type": "target",
                    "station": key[0],
                    "source_station": LCD_STATIONS[key[0]].lcd_station_id,
                    "lcd_station_id": LCD_STATIONS[key[0]].lcd_station_id,
                    "target_date": key[1],
                    "station_date_id": str(panel_row["station_date_id"]),
                    "status": "pending",
                    "reason": "not_yet_attempted",
                }
            )
        else:
            canonical_rows.append(dict(row))
    target_payload = "".join(
        canonical_json(row) + "\n" for row in canonical_rows
    ).encode("ascii")
    _atomic_write(targets_path, target_payload)

    statuses = Counter(str(row.get("status", "unknown")) for row in canonical_rows)
    raw_hashes = sorted(
        {
            str(row["source_response_sha256"])
            for row in canonical_rows
            if _HASH_RE.fullmatch(str(row.get("source_response_sha256", "")))
        }
    )
    manifest: dict[str, Any] = {
        "schema_version": 1,
        "generated_at_utc": iso_utc(now_fn()),
        "source": "NOAA/NCEI Local Climatological Data Version 2 only",
        "derivation": {
            "row_selection": "exact local date REPORT_TYPE=SOD",
            "value_column": "DailyMaximumDryBulbTemperature",
            "bulk_source_units": "degrees Celsius to tenths",
            "output_formula": "daily_max_dry_bulb_f = C * 9 / 5 + 32",
            "hourly_maximum_used": False,
            "interpolation_used": False,
        },
        "panel": {
            "config_path": str(config_path),
            "config_sha256": sha256_file(config_path),
            "expected_station_dates": EXPECTED_PANEL_ROWS,
            "canonical_station_dates": len(canonical_rows),
            "stations": list(EXPECTED_PANEL_STATIONS),
        },
        "station_identities": {
            station: {
                "lcd_station_id": identity.lcd_station_id,
                "expected_name_tokens": list(identity.expected_name_tokens),
                "metadata_lat": identity.metadata_lat,
                "metadata_lon": identity.metadata_lon,
            }
            for station, identity in sorted(LCD_STATIONS.items())
        },
        "metadata_certificate": dict(metadata_certificate or {}),
        "evidence": {
            "path": str(evidence_path),
            "sha256": sha256_file(evidence_path) if evidence_path.exists() else None,
            "malformed_line_numbers": malformed_lines,
        },
        "targets": {
            "path": str(targets_path),
            "sha256": sha256_bytes(target_payload),
            "status_counts": dict(sorted(statuses.items())),
        },
        "raw_source_response_sha256": raw_hashes,
        "complete": (
            len(canonical_rows) == EXPECTED_PANEL_ROWS
            and statuses.get("ok", 0) + statuses.get("missing", 0)
            == EXPECTED_PANEL_ROWS
            and not malformed_lines
        ),
        "all_targets_ok": (
            statuses.get("ok", 0) == EXPECTED_PANEL_ROWS
            and len(canonical_rows) == EXPECTED_PANEL_ROWS
            and not malformed_lines
        ),
    }
    manifest_payload = (
        json.dumps(manifest, indent=2, sort_keys=True, ensure_ascii=True) + "\n"
    ).encode("ascii")
    _atomic_write(manifest_path, manifest_payload)
    manifest["manifest_path"] = str(manifest_path)
    manifest["manifest_sha256"] = sha256_bytes(manifest_payload)
    return manifest


def _latest_metadata_certificate(
    evidence_path: Path,
) -> dict[str, Any] | None:
    records, _malformed = _read_evidence(evidence_path)
    certificate = None
    for record in records:
        if record.get("record_type") == "station_metadata_response":
            certificate = record
    return certificate


def run_collection(
    *,
    config_path: Path,
    output_dir: Path,
    session: Any,
    timeout_seconds: float = 120.0,
    now_fn: Callable[[], datetime] = now_utc,
) -> dict[str, Any]:
    if timeout_seconds <= 0:
        raise ValueError("timeout_seconds must be positive")
    config, panel = load_frozen_panel(config_path)
    experiment_config_sha256 = sha256_file(config_path)
    collector_sha256 = sha256_file(Path(__file__).resolve())
    evidence_path = output_dir / "ncei_lcd_target_evidence.jsonl"
    targets_path = output_dir / "ncei_lcd_daily_max_targets.jsonl"
    manifest_path = output_dir / "ncei_lcd_daily_max_manifest.json"
    raw_dir = output_dir / "raw"

    latest, _malformed = load_target_attempts(evidence_path)
    pending = [
        row
        for row in panel
        if (
            latest.get(_target_key(row), {}).get("status")
            not in TERMINAL_STATUSES
            or latest.get(_target_key(row), {}).get(
                "experiment_config_sha256"
            )
            != experiment_config_sha256
            or latest.get(_target_key(row), {}).get(
                "target_collector_sha256"
            )
            != collector_sha256
        )
    ]
    metadata_certificate = _latest_metadata_certificate(evidence_path)
    if not pending:
        manifest = materialize(
            config_path=config_path,
            panel=panel,
            evidence_path=evidence_path,
            targets_path=targets_path,
            manifest_path=manifest_path,
            metadata_certificate=metadata_certificate,
            now_fn=now_fn,
        )
        return {
            "station_years_fetched": 0,
            "targets_attempted": 0,
            "targets_ok": manifest["targets"]["status_counts"].get("ok", 0),
            "targets_missing": manifest["targets"]["status_counts"].get("missing", 0),
            "targets_error": manifest["targets"]["status_counts"].get("error", 0),
            "targets_pending": manifest["targets"]["status_counts"].get("pending", 0),
            "manifest_path": str(manifest_path),
            "all_targets_ok": manifest["all_targets_ok"],
        }

    try:
        metadata_response, metadata_retrieved_at = _request(
            session,
            STATION_LIST_URL,
            timeout_seconds=timeout_seconds,
            now_fn=now_fn,
        )
        metadata_payload = _require_http_200(metadata_response, url=STATION_LIST_URL)
        metadata_raw_path, metadata_sha = _write_immutable_raw(
            raw_dir, metadata_payload, ".txt"
        )
        verified = validate_station_identities(
            parse_station_list(metadata_payload),
            config,
        )
        metadata_certificate = {
            "schema_version": 1,
            "record_type": "station_metadata_response",
            "source_url": STATION_LIST_URL,
            "retrieval_timestamp_utc": iso_utc(metadata_retrieved_at),
            "http_status": int(metadata_response.status_code),
            "response_headers": _normal_headers(metadata_response.headers),
            "raw_response_sha256": metadata_sha,
            "raw_response_bytes": len(metadata_payload),
            "raw_response_path": str(metadata_raw_path),
            "verified_stations": verified,
            "status": "ok",
        }
        stamp_lineage(
            [metadata_certificate],
            experiment_config_sha256=experiment_config_sha256,
            collector_sha256=collector_sha256,
        )
        append_evidence(evidence_path, [metadata_certificate])
    except (LCDCollectionError, requests.RequestException) as exc:
        failed_at = now_fn()
        error_records: list[dict[str, Any]] = []
        for panel_row in pending:
            station = str(panel_row["station"])
            source_url = LCD_FILE_TEMPLATE.format(
                year=int(panel_row["year"]),
                lcd_station_id=LCD_STATIONS[station].lcd_station_id,
            )
            record = _base_target_record(
                panel_row,
                source_url=source_url,
                retrieved_at=failed_at,
            )
            record.update(
                {
                    "status": RETRIABLE_STATUS,
                    "reason": "station_metadata_collection_or_validation_error",
                    "error_detail": f"{type(exc).__name__}: {exc}",
                    "station_metadata_source_url": STATION_LIST_URL,
                }
            )
            error_records.append(record)
        stamp_lineage(
            error_records,
            experiment_config_sha256=experiment_config_sha256,
            collector_sha256=collector_sha256,
        )
        append_evidence(evidence_path, error_records)
        manifest = materialize(
            config_path=config_path,
            panel=panel,
            evidence_path=evidence_path,
            targets_path=targets_path,
            manifest_path=manifest_path,
            metadata_certificate=metadata_certificate,
            now_fn=now_fn,
        )
        statuses = manifest["targets"]["status_counts"]
        return {
            "station_years_fetched": 0,
            "targets_attempted": len(error_records),
            "targets_ok": statuses.get("ok", 0),
            "targets_missing": statuses.get("missing", 0),
            "targets_error": statuses.get("error", 0),
            "targets_pending": statuses.get("pending", 0),
            "manifest_path": str(manifest_path),
            "all_targets_ok": manifest["all_targets_ok"],
        }

    grouped: dict[tuple[str, int], list[dict[str, Any]]] = defaultdict(list)
    for panel_row in pending:
        grouped[(str(panel_row["station"]), int(panel_row["year"]))].append(
            dict(panel_row)
        )

    station_years_fetched = 0
    targets_attempted = 0
    for station_year in sorted(grouped):
        station, year = station_year
        rows = sorted(grouped[station_year], key=lambda row: str(row["target_date"]))
        source_url = LCD_FILE_TEMPLATE.format(
            year=year,
            lcd_station_id=LCD_STATIONS[station].lcd_station_id,
        )
        try:
            source_record, target_records = collect_station_year(
                station=station,
                year=year,
                panel_rows=rows,
                verified_station=verified[station],
                raw_dir=raw_dir,
                session=session,
                timeout_seconds=timeout_seconds,
                now_fn=now_fn,
            )
            stamp_lineage(
                [source_record, *target_records],
                experiment_config_sha256=experiment_config_sha256,
                collector_sha256=collector_sha256,
            )
            append_evidence(evidence_path, [source_record, *target_records])
            station_years_fetched += 1
        except (LCDCollectionError, requests.RequestException) as exc:
            target_records = _error_target_records(
                rows,
                source_url=source_url,
                retrieved_at=now_fn(),
                reason="source_collection_or_validation_error",
                detail=f"{type(exc).__name__}: {exc}",
            )
            stamp_lineage(
                target_records,
                experiment_config_sha256=experiment_config_sha256,
                collector_sha256=collector_sha256,
            )
            append_evidence(evidence_path, target_records)
        targets_attempted += len(target_records)
        materialize(
            config_path=config_path,
            panel=panel,
            evidence_path=evidence_path,
            targets_path=targets_path,
            manifest_path=manifest_path,
            metadata_certificate=metadata_certificate,
            now_fn=now_fn,
        )

    manifest = materialize(
        config_path=config_path,
        panel=panel,
        evidence_path=evidence_path,
        targets_path=targets_path,
        manifest_path=manifest_path,
        metadata_certificate=metadata_certificate,
        now_fn=now_fn,
    )
    statuses = manifest["targets"]["status_counts"]
    return {
        "station_years_fetched": station_years_fetched,
        "targets_attempted": targets_attempted,
        "targets_ok": statuses.get("ok", 0),
        "targets_missing": statuses.get("missing", 0),
        "targets_error": statuses.get("error", 0),
        "targets_pending": statuses.get("pending", 0),
        "manifest_path": str(manifest_path),
        "all_targets_ok": manifest["all_targets_ok"],
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    parser.add_argument("--expected-config-sha256", required=True)
    parser.add_argument("--timeout-seconds", type=float, default=120.0)
    args = parser.parse_args()
    actual_config_sha256 = sha256_file(args.config)
    if actual_config_sha256 != args.expected_config_sha256:
        raise PanelValidationError(
            "config SHA-256 changed: "
            f"{actual_config_sha256}; expected {args.expected_config_sha256}"
        )

    with requests.Session() as session:
        summary = run_collection(
            config_path=args.config,
            output_dir=args.output_dir,
            session=session,
            timeout_seconds=args.timeout_seconds,
        )
    print(json.dumps(summary, indent=2, sort_keys=True))
    return 0 if summary["all_targets_ok"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
