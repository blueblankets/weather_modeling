"""Collect source-certified auxiliary observations for intraday research.

The collector preserves four independent NOAA source families:

* annual LCDv2 files for the exact settlement stations and a frozen graph of
  nearby long-lived stations; LCD retains METAR/SPECI text in ``REM``;
* complete HOMR station-history responses for every selected LCD station;
* annual NDBC standard-meteorological files near Los Angeles; and
* monthly CO-OPS observations from the Los Angeles/Long Beach PORTS network.

Raw responses are stored as deterministic gzip objects. Every requested source
object receives an append-only terminal record. Permanent source gaps close
coverage explicitly; transient and validation failures remain pending so a
restart retries them.
"""

from __future__ import annotations

import argparse
import csv
import gzip
import io
import json
import math
import os
import sys
import tempfile
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Callable, Iterable
from urllib.parse import urlencode

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry


ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))

import intraday_data_quality as quality  # noqa: E402


DEFAULT_CONFIG = ROOT / "configs/intraday_auxiliary_bronze_v1.json"
DEFAULT_OUTPUT = ROOT / "data/raw/intraday_data_foundation_v1/auxiliary_bronze"
SCHEMA_VERSION = 1
THREAD_STATE = threading.local()


@dataclass(frozen=True)
class SourceTask:
    product: str
    source_key: str
    source_url: str
    station_id: str
    target_period: str
    suffix: str


class CollectionFailure(RuntimeError):
    def __init__(self, status: str, reason: str) -> None:
        super().__init__(reason)
        self.status = status
        self.reason = reason


def deterministic_gzip(payload: bytes) -> bytes:
    return gzip.compress(payload, compresslevel=9, mtime=0)


def year_values(start: int, end: int) -> list[int]:
    if end < start:
        raise ValueError("history_end_year precedes history_start_year")
    return list(range(start, end + 1))


def month_values(start: str, end: str) -> list[str]:
    first = datetime.strptime(start, "%Y-%m")
    last = datetime.strptime(end, "%Y-%m")
    if last < first:
        raise ValueError("history_end_month precedes history_start_month")
    values: list[str] = []
    current = first
    while current <= last:
        values.append(current.strftime("%Y-%m"))
        if current.month == 12:
            current = current.replace(year=current.year + 1, month=1)
        else:
            current = current.replace(month=current.month + 1)
    return values


def build_session(config: dict[str, Any]) -> requests.Session:
    attempts = int(config["network"]["request_attempts"])
    retry = Retry(
        total=attempts - 1,
        connect=attempts - 1,
        read=attempts - 1,
        status=attempts - 1,
        allowed_methods=frozenset({"GET", "HEAD"}),
        status_forcelist=(408, 425, 429, 500, 502, 503, 504),
        backoff_factor=float(config["network"]["retry_backoff_seconds"]),
        respect_retry_after_header=True,
        raise_on_status=False,
    )
    session = requests.Session()
    session.mount("https://", HTTPAdapter(max_retries=retry))
    session.headers.update(
        {
            "User-Agent": "kalshi-weather-research/auxiliary-bronze-v1",
            "Accept-Encoding": "identity",
        }
    )
    return session


def thread_session(config: dict[str, Any]) -> requests.Session:
    session = getattr(THREAD_STATE, "session", None)
    if session is None:
        session = build_session(config)
        THREAD_STATE.session = session
    return session


def normal_headers(headers: Any) -> dict[str, str]:
    return {
        str(key).lower(): str(value)
        for key, value in sorted(dict(headers).items())
    }


def fetch_payload(
    config: dict[str, Any],
    task: SourceTask,
    session: requests.Session | None = None,
) -> tuple[bytes, dict[str, Any]]:
    client = session or thread_session(config)
    timeout = int(config["network"]["request_timeout_seconds"])
    try:
        response = client.get(task.source_url, timeout=timeout)
    except requests.RequestException as exc:
        raise CollectionFailure(
            "source_request_failed",
            f"source_get_failed:{type(exc).__name__}",
        ) from exc
    retrieved = quality.iso_utc(quality.utc_now())
    if response.status_code == 404:
        raise CollectionFailure(
            "source_not_listed", "source_returned_http_404"
        )
    if response.status_code != 200:
        raise CollectionFailure(
            "source_request_failed",
            f"source_returned_http_{response.status_code}",
        )
    payload = bytes(response.content)
    if len(payload) < int(config["network"]["minimum_payload_bytes"]):
        raise CollectionFailure(
            "source_payload_invalid", "source_payload_below_minimum_size"
        )
    content_length = response.headers.get("Content-Length")
    if content_length not in (None, ""):
        try:
            expected = int(content_length)
        except ValueError as exc:
            raise CollectionFailure(
                "source_identity_invalid", "invalid_content_length_header"
            ) from exc
        if expected != len(payload):
            raise CollectionFailure(
                "source_payload_invalid", "content_length_mismatch"
            )
    return payload, {
        "retrieved_at_utc": retrieved,
        "http_status": int(response.status_code),
        "response_headers": normal_headers(response.headers),
        "source_payload_bytes": len(payload),
        "source_payload_sha256": quality.bytes_sha256(payload),
    }


def parse_lcd_station_list(payload: bytes) -> dict[str, dict[str, Any]]:
    try:
        text = payload.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise CollectionFailure(
            "source_payload_invalid", "lcd_station_list_not_utf8"
        ) from exc
    stations: dict[str, dict[str, Any]] = {}
    for line_number, raw in enumerate(text.splitlines(), start=1):
        if not raw.strip():
            continue
        parts = raw.strip().split(maxsplit=4)
        if len(parts) != 5:
            raise CollectionFailure(
                "source_payload_invalid",
                f"malformed_station_list_line_{line_number}",
            )
        station_id, latitude, longitude, elevation, name = parts
        try:
            row = {
                "station_id": station_id,
                "latitude": float(latitude),
                "longitude": float(longitude),
                "elevation_m": float(elevation),
                "name": name,
            }
        except ValueError as exc:
            raise CollectionFailure(
                "source_payload_invalid",
                f"invalid_station_list_coordinate_line_{line_number}",
            ) from exc
        if station_id in stations:
            raise CollectionFailure(
                "source_payload_invalid",
                f"duplicate_station_id_{station_id}",
            )
        stations[station_id] = row
    if not stations:
        raise CollectionFailure(
            "source_payload_invalid", "empty_lcd_station_list"
        )
    return stations


def haversine_km(
    latitude_a: float,
    longitude_a: float,
    latitude_b: float,
    longitude_b: float,
) -> float:
    radius_km = 6371.0088
    lat_a = math.radians(latitude_a)
    lat_b = math.radians(latitude_b)
    delta_lat = lat_b - lat_a
    delta_lon = math.radians(longitude_b - longitude_a)
    value = (
        math.sin(delta_lat / 2.0) ** 2
        + math.cos(lat_a) * math.cos(lat_b) * math.sin(delta_lon / 2.0) ** 2
    )
    return 2.0 * radius_km * math.asin(math.sqrt(value))


def source_exists(
    session: requests.Session, url: str, timeout: int
) -> bool:
    try:
        response = session.head(url, timeout=timeout, allow_redirects=True)
    except requests.RequestException:
        return False
    return response.status_code == 200


def derive_neighbor_graph(
    config: dict[str, Any],
    metadata: dict[str, dict[str, Any]],
    settlement_catalog: dict[str, Any],
    *,
    exists_fn: Callable[[str], bool],
) -> dict[str, Any]:
    selection = config["neighbor_selection"]
    count = int(selection["count_per_settlement_station"])
    maximum = float(selection["maximum_distance_km"])
    prefix = str(selection["station_id_prefix"])
    required_years = [int(value) for value in selection["require_lcd_in_years"]]
    exact = {
        str(key): str(value)
        for key, value in config["settlement_stations"].items()
    }
    graph: dict[str, Any] = {}
    availability_cache: dict[str, bool] = {}
    for settlement in sorted(exact):
        station_id = exact[settlement]
        source = metadata.get(station_id)
        if source is None:
            raise CollectionFailure(
                "source_identity_invalid",
                f"station_list_lacks_exact_settlement_{settlement}_{station_id}",
            )
        configured = settlement_catalog.get(settlement)
        if not isinstance(configured, dict):
            raise CollectionFailure(
                "source_identity_invalid",
                f"settlement_catalog_lacks_{settlement}",
            )
        distance_from_config = haversine_km(
            float(source["latitude"]),
            float(source["longitude"]),
            float(configured["lat"]),
            float(configured["lon"]),
        )
        if distance_from_config > 8.0:
            raise CollectionFailure(
                "source_identity_invalid",
                f"exact_station_not_colocated_{settlement}",
            )
        candidates: list[tuple[float, str, dict[str, Any]]] = []
        for candidate_id, candidate in metadata.items():
            if candidate_id == station_id or not candidate_id.startswith(prefix):
                continue
            distance = haversine_km(
                float(source["latitude"]),
                float(source["longitude"]),
                float(candidate["latitude"]),
                float(candidate["longitude"]),
            )
            if distance <= maximum:
                candidates.append((distance, candidate_id, candidate))
        candidates.sort(key=lambda item: (item[0], item[1]))
        selected: list[dict[str, Any]] = []
        for distance, candidate_id, candidate in candidates:
            if candidate_id not in availability_cache:
                urls = [
                    config["lcd_source_template"].format(
                        year=year, station_id=candidate_id
                    )
                    for year in required_years
                ]
                availability_cache[candidate_id] = all(
                    exists_fn(url) for url in urls
                )
            if not availability_cache[candidate_id]:
                continue
            selected.append(
                {
                    "station_id": candidate_id,
                    "name": candidate["name"],
                    "latitude": candidate["latitude"],
                    "longitude": candidate["longitude"],
                    "distance_km": round(distance, 6),
                    "availability_probe_years": required_years,
                }
            )
            if len(selected) == count:
                break
        if len(selected) != count:
            raise CollectionFailure(
                "source_identity_invalid",
                f"insufficient_long_lived_neighbors_{settlement}",
            )
        graph[settlement] = {
            "settlement_station_id": station_id,
            "settlement_name": source["name"],
            "settlement_latitude": source["latitude"],
            "settlement_longitude": source["longitude"],
            "neighbors": selected,
        }
    return graph


def parse_lcd(payload: bytes, task: SourceTask) -> dict[str, Any]:
    try:
        text = payload.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise CollectionFailure(
            "source_payload_invalid", "lcd_payload_not_utf8"
        ) from exc
    try:
        reader = csv.DictReader(io.StringIO(text), strict=False)
        if reader.fieldnames is None:
            raise CollectionFailure(
                "source_payload_invalid", "lcd_payload_lacks_header"
            )
        required = {
            "STATION",
            "DATE",
            "REPORT_TYPE",
            "DailyMaximumDryBulbTemperature",
            "REM",
        }
        missing = required - set(reader.fieldnames)
        if missing:
            raise CollectionFailure(
                "source_payload_invalid",
                "lcd_missing_columns_" + "_".join(sorted(missing)),
            )
        counts: dict[str, int] = {}
        rows = 0
        remarks = 0
        daily_maximum_rows = 0
        minimum_date = ""
        maximum_date = ""
        requested_year = int(task.target_period)
        for row in reader:
            rows += 1
            if None in row or any(value is None for value in row.values()):
                raise CollectionFailure(
                    "source_payload_invalid",
                    "lcd_csv_row_width_mismatch",
                )
            if str(row["STATION"]).strip() != task.station_id:
                raise CollectionFailure(
                    "source_identity_invalid",
                    "lcd_embedded_station_mismatch",
                )
            raw_date = str(row["DATE"]).strip()
            try:
                observed_date = date.fromisoformat(raw_date[:10])
            except ValueError as exc:
                raise CollectionFailure(
                    "source_payload_invalid", "lcd_invalid_observation_date"
                ) from exc
            if observed_date.year != requested_year:
                raise CollectionFailure(
                    "source_identity_invalid", "lcd_embedded_year_mismatch"
                )
            date_text = observed_date.isoformat()
            minimum_date = min(minimum_date, date_text) if minimum_date else date_text
            maximum_date = max(maximum_date, date_text)
            report_type = str(row["REPORT_TYPE"]).strip()
            counts[report_type] = counts.get(report_type, 0) + 1
            if str(row["REM"]).strip():
                remarks += 1
            if (
                report_type == "SOD"
                and str(row["DailyMaximumDryBulbTemperature"]).strip()
            ):
                daily_maximum_rows += 1
    except csv.Error as exc:
        raise CollectionFailure(
            "source_payload_invalid", "lcd_csv_parse_failure"
        ) from exc
    if rows == 0:
        raise CollectionFailure(
            "source_payload_invalid", "lcd_payload_has_no_data_rows"
        )
    return {
        "row_count": rows,
        "report_type_counts": dict(sorted(counts.items())),
        "metar_row_count": counts.get("FM-15", 0),
        "speci_row_count": counts.get("FM-16", 0),
        "nonempty_remark_count": remarks,
        "sod_daily_maximum_row_count": daily_maximum_rows,
        "minimum_observation_date": minimum_date,
        "maximum_observation_date": maximum_date,
        "payload_identity_check": "all_rows_match_station_and_year",
    }


def parse_homr(payload: bytes, task: SourceTask) -> dict[str, Any]:
    try:
        document = json.loads(payload)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise CollectionFailure(
            "source_payload_invalid", "homr_payload_not_valid_json"
        ) from exc
    collection = document.get("stationCollection")
    stations = collection.get("stations") if isinstance(collection, dict) else None
    if not isinstance(stations, list):
        raise CollectionFailure(
            "source_payload_invalid", "homr_response_lacks_station_list"
        )
    if not stations:
        raise CollectionFailure(
            "source_no_data", "homr_source_has_no_station_history"
        )
    exact_identifiers = {
        str(identifier.get("id") or "")
        for station in stations
        if isinstance(station, dict)
        for identifier in station.get("identifiers", [])
        if isinstance(identifier, dict)
        and str(identifier.get("idType") or "") in {"GHCND", "GHCNH"}
    }
    if task.station_id not in exact_identifiers:
        raise CollectionFailure(
            "source_identity_invalid", "homr_response_lacks_requested_ghcn_id"
        )
    return {
        "station_record_count": len(stations),
        "payload_identity_check": "requested_ghcn_id_present",
    }


def parse_ndbc(payload: bytes, task: SourceTask) -> dict[str, Any]:
    try:
        text = payload.decode("ascii")
    except UnicodeDecodeError as exc:
        raise CollectionFailure(
            "source_payload_invalid", "ndbc_payload_not_ascii"
        ) from exc
    lines = [line for line in text.splitlines() if line.strip()]
    if len(lines) < 3 or not lines[0].startswith("#YY"):
        if any("<html" in line.lower() for line in lines[:3]):
            raise CollectionFailure(
                "source_not_listed", "ndbc_returned_html_instead_of_data"
            )
        raise CollectionFailure(
            "source_payload_invalid", "ndbc_header_not_recognized"
        )
    requested_year = int(task.target_period)
    data_rows = 0
    minimum_time = ""
    maximum_time = ""
    for line in lines[2:]:
        if line.startswith("#"):
            continue
        parts = line.split()
        if len(parts) < 5:
            raise CollectionFailure(
                "source_payload_invalid", "ndbc_short_data_row"
            )
        try:
            timestamp = datetime(
                int(parts[0]),
                int(parts[1]),
                int(parts[2]),
                int(parts[3]),
                int(parts[4]),
                tzinfo=timezone.utc,
            )
        except ValueError as exc:
            raise CollectionFailure(
                "source_payload_invalid", "ndbc_invalid_data_timestamp"
            ) from exc
        if timestamp.year != requested_year:
            raise CollectionFailure(
                "source_identity_invalid", "ndbc_embedded_year_mismatch"
            )
        value = quality.iso_utc(timestamp)
        minimum_time = min(minimum_time, value) if minimum_time else value
        maximum_time = max(maximum_time, value)
        data_rows += 1
    if data_rows == 0:
        raise CollectionFailure(
            "source_payload_invalid", "ndbc_payload_has_no_data_rows"
        )
    return {
        "row_count": data_rows,
        "minimum_observation_time_utc": minimum_time,
        "maximum_observation_time_utc": maximum_time,
        "payload_identity_check": "source_object_station_and_all_rows_year_match",
    }


def parse_coops_catalog(payload: bytes, task: SourceTask) -> dict[str, Any]:
    try:
        document = json.loads(payload)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise CollectionFailure(
            "source_payload_invalid", "coops_catalog_not_valid_json"
        ) from exc
    stations = document.get("portsStationList")
    if not isinstance(stations, list) or not stations:
        raise CollectionFailure(
            "source_payload_invalid", "coops_catalog_has_no_station_list"
        )
    identifiers = {str(row.get("stationID") or "") for row in stations}
    if "9410660" not in identifiers:
        raise CollectionFailure(
            "source_identity_invalid", "coops_catalog_lacks_los_angeles_station"
        )
    return {
        "station_count": len(stations),
        "payload_identity_check": "los_angeles_station_present",
    }


def parse_coops_data(payload: bytes, task: SourceTask) -> dict[str, Any]:
    try:
        document = json.loads(payload)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise CollectionFailure(
            "source_payload_invalid", "coops_payload_not_valid_json"
        ) from exc
    if "error" in document:
        message = str(document["error"].get("message") or "").lower()
        if "no data" in message:
            raise CollectionFailure(
                "source_no_data", "coops_source_reports_no_data"
            )
        raise CollectionFailure(
            "source_request_failed", "coops_api_returned_error"
        )
    metadata = document.get("metadata")
    if not isinstance(metadata, dict) or str(metadata.get("id")) != task.station_id:
        raise CollectionFailure(
            "source_identity_invalid", "coops_metadata_station_mismatch"
        )
    rows = document.get("data")
    if not isinstance(rows, list) or not rows:
        raise CollectionFailure(
            "source_no_data", "coops_source_returned_empty_data"
        )
    requested_month = datetime.strptime(task.target_period, "%Y-%m")
    minimum_time = ""
    maximum_time = ""
    for row in rows:
        try:
            observed = datetime.strptime(
                str(row["t"]), "%Y-%m-%d %H:%M"
            ).replace(tzinfo=timezone.utc)
        except (KeyError, ValueError) as exc:
            raise CollectionFailure(
                "source_payload_invalid", "coops_invalid_data_timestamp"
            ) from exc
        if (
            observed.year != requested_month.year
            or observed.month != requested_month.month
        ):
            raise CollectionFailure(
                "source_identity_invalid", "coops_embedded_month_mismatch"
            )
        value = quality.iso_utc(observed)
        minimum_time = min(minimum_time, value) if minimum_time else value
        maximum_time = max(maximum_time, value)
    return {
        "row_count": len(rows),
        "minimum_observation_time_utc": minimum_time,
        "maximum_observation_time_utc": maximum_time,
        "payload_identity_check": "metadata_station_and_all_rows_month_match",
    }


PARSERS: dict[str, Callable[[bytes, SourceTask], dict[str, Any]]] = {
    "lcd": parse_lcd,
    "homr": parse_homr,
    "ndbc_stdmet": parse_ndbc,
    "coops_ports_catalog": parse_coops_catalog,
    "coops_data": parse_coops_data,
}


def task_key(task: SourceTask) -> tuple[str, str]:
    return task.product, task.source_key


def terminal_base(
    config: dict[str, Any],
    task: SourceTask,
    status: str,
    reason: str,
) -> dict[str, Any]:
    return {
        "schema_version": SCHEMA_VERSION,
        "collection_id": config["collection_id"],
        "config_canonical_sha256": quality.object_sha256(config),
        "collector_sha256": quality.file_sha256(Path(__file__).resolve()),
        "recorded_at_utc": quality.iso_utc(quality.utc_now()),
        "product": task.product,
        "source_key": task.source_key,
        "station_id": task.station_id,
        "target_period": task.target_period,
        "source_url": task.source_url,
        "status": status,
        "missing_reason": reason,
    }


def validate_terminal(
    config: dict[str, Any], record: dict[str, Any]
) -> None:
    quality.reject_forbidden_tokens(
        record, config["quality_contract"]["forbidden_missing_tokens"]
    )
    allowed = set(config["quality_contract"]["allowed_terminal_statuses"])
    if record["status"] not in allowed:
        raise ValueError(f"unsupported terminal status {record['status']!r}")
    if record["status"] == "ok":
        if record["missing_reason"]:
            raise ValueError("successful terminal record has missing_reason")
        quality.require_keys(
            record,
            (
                "source_payload_sha256",
                "source_payload_bytes",
                "stored_object_path",
                "stored_object_sha256",
                "stored_object_bytes",
                "source_summary",
            ),
            "successful auxiliary terminal record",
        )
    elif not record["missing_reason"]:
        raise ValueError("unsuccessful terminal record lacks missing_reason")


def accepted_resume_lineages(
    config: dict[str, Any],
) -> set[tuple[str, str]]:
    return {
        (
            quality.object_sha256(config),
            quality.file_sha256(Path(__file__).resolve()),
        ),
        *{
            (
                str(row["config_canonical_sha256"]),
                str(row["collector_sha256"]),
            )
            for row in config["quality_contract"].get(
                "resume_compatibility", []
            )
        },
    }


def load_terminal(
    path: Path,
    permanent_statuses: set[str],
    config: dict[str, Any],
    tasks: Iterable[SourceTask],
) -> dict[tuple[str, str], str]:
    terminal: dict[tuple[str, str], str] = {}
    if not path.exists():
        return terminal
    expected_tasks = {task_key(task): task for task in tasks}
    accepted_lineages = accepted_resume_lineages(config)
    with path.open("r", encoding="utf-8") as handle:
        for line in handle:
            if not line.strip():
                continue
            row = json.loads(line)
            key = (str(row["product"]), str(row["source_key"]))
            task = expected_tasks.get(key)
            if task is None:
                continue
            observed_lineage = (
                str(row.get("config_canonical_sha256") or ""),
                str(row.get("collector_sha256") or ""),
            )
            identity_matches = (
                str(row.get("collection_id") or "")
                == str(config["collection_id"])
                and str(row.get("station_id") or "") == task.station_id
                and str(row.get("target_period") or "")
                == task.target_period
                and str(row.get("source_url") or "") == task.source_url
            )
            if observed_lineage not in accepted_lineages or not identity_matches:
                terminal.pop(key, None)
                continue
            status = str(row.get("status") or "")
            if status in permanent_statuses:
                terminal[key] = status
            else:
                terminal.pop(key, None)
    return terminal


def collect_task(
    config: dict[str, Any], output_dir: Path, task: SourceTask
) -> dict[str, Any]:
    identity: dict[str, Any] = {}
    stored: dict[str, Any] = {}
    try:
        payload, identity = fetch_payload(config, task)
        compressed = deterministic_gzip(payload)
        payload_sha = str(identity["source_payload_sha256"])
        relative = (
            Path("raw")
            / task.product
            / task.station_id.lower()
            / f"{task.target_period}.{payload_sha}{task.suffix}.gz"
        )
        destination = output_dir / relative
        quality.atomic_write_bytes(destination, compressed)
        stored = {
            "stored_encoding": "gzip",
            "stored_object_path": relative.as_posix(),
            "stored_object_bytes": len(compressed),
            "stored_object_sha256": quality.bytes_sha256(compressed),
        }
        summary = PARSERS[task.product](payload, task)
        row = terminal_base(config, task, "ok", "")
        row.update(identity)
        row.update(stored)
        row["source_summary"] = summary
    except CollectionFailure as exc:
        row = terminal_base(config, task, exc.status, exc.reason)
        if identity:
            row.update(identity)
            row.update(stored)
            row["source_response_preserved"] = bool(stored)
    validate_terminal(config, row)
    return row


def coops_month_url(
    config: dict[str, Any],
    station_id: str,
    product: str,
    target_month: str,
) -> str:
    first = datetime.strptime(target_month, "%Y-%m")
    if first.month == 12:
        following = first.replace(year=first.year + 1, month=1)
    else:
        following = first.replace(month=first.month + 1)
    last = date.fromordinal(following.date().toordinal() - 1)
    query = {
        "product": product,
        "application": config["coops"]["application"],
        "begin_date": first.strftime("%Y%m%d"),
        "end_date": last.strftime("%Y%m%d"),
        "station": station_id,
        "time_zone": config["coops"]["time_zone"],
        "units": config["coops"]["units"],
        "interval": config["coops"]["interval"],
        "format": "json",
    }
    return f"{config['coops']['data_url']}?{urlencode(query)}"


def build_tasks(
    config: dict[str, Any],
    graph: dict[str, Any],
    start_year: int,
    end_year: int,
    start_month: str,
    end_month: str,
) -> list[SourceTask]:
    selected_ids = set(config["settlement_stations"].values())
    for row in graph.values():
        selected_ids.update(
            neighbor["station_id"] for neighbor in row["neighbors"]
        )
    tasks: list[SourceTask] = []
    for station_id in sorted(selected_ids):
        for year in year_values(start_year, end_year):
            tasks.append(
                SourceTask(
                    "lcd",
                    f"{station_id}:{year}",
                    config["lcd_source_template"].format(
                        year=year, station_id=station_id
                    ),
                    station_id,
                    str(year),
                    ".csv",
                )
            )
        tasks.append(
            SourceTask(
                "homr",
                station_id,
                config["homr_source_template"].format(
                    station_id=station_id
                ),
                station_id,
                "all",
                ".json",
            )
        )
    for station_id in sorted(config["ndbc"]["stations"]):
        for year in year_values(start_year, end_year):
            tasks.append(
                SourceTask(
                    "ndbc_stdmet",
                    f"{station_id}:{year}",
                    config["ndbc"]["source_template"].format(
                        station_id=station_id, year=year
                    ),
                    station_id,
                    str(year),
                    ".txt",
                )
            )
    tasks.append(
        SourceTask(
            "coops_ports_catalog",
            "los_angeles_long_beach",
            config["coops"]["ports_catalog_url"],
            "los_angeles_long_beach",
            "all",
            ".json",
        )
    )
    for source in config["coops"]["products"]:
        station_id = str(source["station_id"])
        product = str(source["product"])
        for month in month_values(start_month, end_month):
            tasks.append(
                SourceTask(
                    "coops_data",
                    f"{station_id}:{product}:{month}",
                    coops_month_url(
                        config, station_id, product, month
                    ),
                    station_id,
                    month,
                    f".{product}.json",
                )
            )
    return sorted(tasks, key=task_key)


def preserve_catalog_and_graph(
    config: dict[str, Any], output_dir: Path
) -> dict[str, Any]:
    catalog_task = SourceTask(
        "lcd_station_catalog",
        "lcdv2",
        config["lcd_station_list_url"],
        "lcdv2",
        "all",
        ".txt",
    )
    payload, identity = fetch_payload(config, catalog_task)
    metadata = parse_lcd_station_list(payload)
    catalog_sha = identity["source_payload_sha256"]
    catalog_stored = deterministic_gzip(payload)
    catalog_relative = Path(
        f"raw/catalog/lcdv2-station-list.{catalog_sha}.txt.gz"
    )
    quality.atomic_write_bytes(output_dir / catalog_relative, catalog_stored)
    graph_path = output_dir / "neighbor_graph.json"
    if graph_path.exists():
        graph_document = quality.load_json(graph_path)
        accepted_config_hashes = {
            config_hash
            for config_hash, _collector_hash
            in accepted_resume_lineages(config)
        }
        if (
            graph_document.get("station_catalog_payload_sha256") != catalog_sha
            or graph_document.get("config_canonical_sha256")
            not in accepted_config_hashes
            or set(graph_document.get("graph", {}))
            != set(config["settlement_stations"])
        ):
            raise CollectionFailure(
                "source_identity_invalid",
                "existing_neighbor_graph_lineage_mismatch",
            )
        return dict(graph_document["graph"])

    settlement_catalog = quality.load_json(
        ROOT / config["settlement_catalog_source"]
    )["stations"]
    session = build_session(config)
    timeout = int(config["network"]["request_timeout_seconds"])
    graph = derive_neighbor_graph(
        config,
        metadata,
        settlement_catalog,
        exists_fn=lambda url: source_exists(session, url, timeout),
    )
    document = {
        "schema_version": SCHEMA_VERSION,
        "collection_id": config["collection_id"],
        "generated_at_utc": quality.iso_utc(quality.utc_now()),
        "config_canonical_sha256": quality.object_sha256(config),
        "station_catalog_source_url": config["lcd_station_list_url"],
        "station_catalog_payload_sha256": catalog_sha,
        "station_catalog_stored_object_path": catalog_relative.as_posix(),
        "station_catalog_stored_object_sha256": quality.bytes_sha256(
            catalog_stored
        ),
        "selection_rule": config["neighbor_selection"],
        "graph": graph,
    }
    quality.reject_forbidden_tokens(
        document, config["quality_contract"]["forbidden_missing_tokens"]
    )
    quality.atomic_write_json(graph_path, document)
    return graph


def manifest(
    config: dict[str, Any],
    graph: dict[str, Any],
    tasks: Iterable[SourceTask],
    terminal: dict[tuple[str, str], str],
) -> dict[str, Any]:
    task_list = list(tasks)
    task_keys = {task_key(task) for task in task_list}
    applicable_terminal = {
        key: status for key, status in terminal.items() if key in task_keys
    }
    counts: dict[str, int] = {}
    for status in applicable_terminal.values():
        counts[status] = counts.get(status, 0) + 1
    pending = [task for task in task_list if task_key(task) not in terminal]
    return {
        "schema_version": SCHEMA_VERSION,
        "collection_id": config["collection_id"],
        "generated_at_utc": quality.iso_utc(quality.utc_now()),
        "config_canonical_sha256": quality.object_sha256(config),
        "collector_sha256": quality.file_sha256(Path(__file__).resolve()),
        "resume_compatibility": config["quality_contract"].get(
            "resume_compatibility", []
        ),
        "neighbor_graph_sha256": quality.object_sha256(graph),
        "expected_source_object_count": len(task_list),
        "terminal_source_object_count": len(task_list) - len(pending),
        "pending_source_object_count": len(pending),
        "terminal_status_counts": dict(sorted(counts.items())),
        "coverage_complete": not pending,
        "status": (
            "complete_with_source_gaps"
            if not pending
            else "incomplete_retry_required"
        ),
        "pending_source_keys": [
            {"product": task.product, "source_key": task.source_key}
            for task in pending[:1000]
        ],
    }


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--start-year", type=int, default=0)
    parser.add_argument("--end-year", type=int, default=0)
    parser.add_argument("--workers", type=int, default=0)
    parser.add_argument("--max-records", type=int, default=0)
    parser.add_argument("--products", default="")
    parser.add_argument("--discovery-only", action="store_true")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    config = quality.load_json(args.config.resolve())
    quality.validate_config_missing_tokens(config)
    output_dir = args.output_dir.resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    graph = preserve_catalog_and_graph(config, output_dir)
    start_year = args.start_year or int(config["history_start_year"])
    end_year = args.end_year or int(config["history_end_year"])
    start_month = (
        f"{start_year:04d}-01"
        if args.start_year
        else str(config["history_start_month"])
    )
    end_month = (
        f"{end_year:04d}-12"
        if args.end_year
        else str(config["history_end_month"])
    )
    tasks = build_tasks(
        config, graph, start_year, end_year, start_month, end_month
    )
    if args.products:
        products = {
            value.strip() for value in args.products.split(",") if value.strip()
        }
        known_products = {task.product for task in tasks}
        unknown = products - known_products
        if unknown:
            raise ValueError(f"unknown products: {sorted(unknown)}")
        tasks = [task for task in tasks if task.product in products]
    terminal_path = output_dir / "terminal_records.jsonl"
    permanent = set(
        config["quality_contract"]["permanent_terminal_statuses"]
    )
    terminal = load_terminal(terminal_path, permanent, config, tasks)
    discovery = {
        "schema_version": SCHEMA_VERSION,
        "collection_id": config["collection_id"],
        "generated_at_utc": quality.iso_utc(quality.utc_now()),
        "config_canonical_sha256": quality.object_sha256(config),
        "neighbor_graph_sha256": quality.object_sha256(graph),
        "start_year": start_year,
        "end_year": end_year,
        "start_month": start_month,
        "end_month": end_month,
        "expected_source_object_count": len(tasks),
        "products": sorted({task.product for task in tasks}),
        "selected_lcd_station_count": len(
            {
                task.station_id
                for task in tasks
                if task.product == "lcd"
            }
        ),
        "source_objects": [
            {
                "product": task.product,
                "source_key": task.source_key,
                "station_id": task.station_id,
                "target_period": task.target_period,
                "source_url": task.source_url,
            }
            for task in tasks
        ],
    }
    quality.atomic_write_json(
        output_dir / "discovery_manifest.json", discovery
    )
    if args.discovery_only:
        print(json.dumps(discovery, indent=2, sort_keys=True))
        return 0
    pending = [task for task in tasks if task_key(task) not in terminal]
    if args.max_records:
        pending = pending[: args.max_records]
    workers = args.workers or int(config["network"]["worker_count"])
    completed = 0
    with ThreadPoolExecutor(max_workers=workers) as executor:
        futures = {
            executor.submit(collect_task, config, output_dir, task): task
            for task in pending
        }
        for future in as_completed(futures):
            row = future.result()
            quality.append_jsonl(terminal_path, [row])
            completed += 1
            if completed == 1 or completed % 25 == 0:
                print(
                    json.dumps(
                        {
                            "completed_this_run": completed,
                            "pending_at_start": len(pending),
                            "latest_product": row["product"],
                            "latest_source_key": row["source_key"],
                            "latest_status": row["status"],
                        },
                        sort_keys=True,
                    ),
                    flush=True,
                )
    terminal = load_terminal(terminal_path, permanent, config, tasks)
    final_manifest = manifest(config, graph, tasks, terminal)
    quality.atomic_write_json(output_dir / "progress.json", final_manifest)
    print(json.dumps(final_manifest, indent=2, sort_keys=True))
    return 0 if final_manifest["coverage_complete"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
