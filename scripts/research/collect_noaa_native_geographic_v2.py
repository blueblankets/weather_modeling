"""Collect complete source-certified NOAA trajectories for geographic v2.

Only extended 00/06/12/18 UTC HRRR cycles and the corresponding GFS cycles
are eligible. Every cycle within the 48-hour horizon that can cover the full
target local day is retained, with at least four required. Each candidate
contains exactly every UTC valid hour in that day (23, 24, or 25 hours across
DST). Selection of the latest run is deferred to the evaluator and uses the
maximum independently recorded GRIB and index Last-Modified timestamp across
the complete trajectory.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import date, datetime, time as wall_time, timedelta, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import requests


ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))
import collect_geographic_holdout_quotes as common  # noqa: E402
import collect_geographic_holdout_quotes_v2 as quote_v2  # noqa: E402
import collect_noaa_native_kord_intraday as native  # noqa: E402


DEFAULT_POLICY = ROOT / "configs/geographic_rich_native_transfer_v2.json"
DEFAULT_OUTPUT_DIR = (
    ROOT / "data/intraday_weather_model_backfill/geographic_holdout_v2"
)
SCHEMA_VERSION = 3
MODELS = ("hrrr_conus", "gfs_025")

OUTPUT_COLUMNS = [
    "source_schema_version",
    "source_record_sha256",
    "policy_canonical_sha256",
    "collector_normalized_sha256",
    "station",
    "city_name",
    "latitude",
    "longitude",
    "timezone",
    "event_date",
    "model_key",
    "run_time_utc",
    "forecast_horizon_hour",
    "forecast_valid_time_utc",
    "temperature_2m_f",
    "grid_latitude",
    "grid_longitude",
    "noaa_grib_url",
    "noaa_idx_url",
    "noaa_byte_range",
    "noaa_grib_last_modified_utc",
    "noaa_idx_last_modified_utc",
    "source_availability_time_utc",
    "noaa_initial_access_time_utc",
    "noaa_recheck_access_time_utc",
    "noaa_grib_etag",
    "noaa_idx_etag",
    "noaa_grib_range_etag",
    "noaa_idx_get_etag",
    "noaa_grib_recheck_etag",
    "noaa_idx_recheck_etag",
    "noaa_grib_range_last_modified_utc",
    "noaa_idx_get_last_modified_utc",
    "noaa_grib_recheck_last_modified_utc",
    "noaa_idx_recheck_last_modified_utc",
    "noaa_grib_object_length",
    "noaa_idx_object_length",
    "noaa_grib_range_content_length",
    "noaa_grib_content_range",
    "noaa_grib_range_payload_sha256",
    "noaa_idx_full_payload_sha256",
    "noaa_grib_sha256",
    "noaa_idx_sha256",
    "http_status_grib_head_initial",
    "http_status_idx_head_initial",
    "http_status_grib_range_get",
    "http_status_idx_get",
    "http_status_grib_head_recheck",
    "http_status_idx_head_recheck",
    "http_status_grib",
    "http_status_idx",
    "status",
    "error",
]

SUMMARY_COLUMNS = [
    "policy_canonical_sha256",
    "collector_normalized_sha256",
    "station",
    "event_date",
    "model_key",
    "run_time_utc",
    "expected_valid_hours",
    "collected_valid_hours",
    "expected_valid_time_sha256",
    "collected_valid_time_sha256",
    "trajectory_availability_time_utc",
    "complete_trajectory",
    "status",
    "error",
]

COVERAGE_COLUMNS = [
    "station",
    "event_date",
    "model_key",
    "candidate_cycles_required",
    "candidate_cycles_complete",
    "all_candidate_cycles_complete",
]


@dataclass(frozen=True)
class Job:
    station: str
    event_date: str
    model_key: str
    run_time: datetime
    valid_times: tuple[datetime, ...]


@dataclass(frozen=True)
class ObjectIdentity:
    etag: str
    last_modified_raw: str
    last_modified: datetime
    content_length: int


def append_csv(
    path: Path,
    fieldnames: list[str],
    rows: list[dict[str, Any]],
) -> None:
    if not rows:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    exists = path.exists() and path.stat().st_size > 0
    if exists:
        with path.open("r", encoding="utf-8", newline="") as handle:
            observed = next(csv.reader(handle), [])
        if observed != fieldnames:
            raise RuntimeError(f"resume CSV schema mismatch: {path}")
    with path.open("a", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(
            handle,
            fieldnames=fieldnames,
            extrasaction="raise",
            lineterminator="\n",
        )
        if not exists:
            writer.writeheader()
        writer.writerows(rows)
        handle.flush()
        os.fsync(handle.fileno())


def iso(value: datetime) -> str:
    return value.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_utc(value: str) -> datetime:
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        raise ValueError("UTC timestamp lacks offset")
    return parsed.astimezone(timezone.utc)


def expected_valid_times(
    event_day: str, timezone_name: str
) -> tuple[datetime, ...]:
    """Return each real UTC hour belonging to one target local calendar day."""

    target = date.fromisoformat(event_day)
    zone = ZoneInfo(timezone_name)
    local_start = datetime.combine(target, wall_time.min, tzinfo=zone)
    local_end = datetime.combine(
        target + timedelta(days=1), wall_time.min, tzinfo=zone
    )
    current = local_start.astimezone(timezone.utc)
    end = local_end.astimezone(timezone.utc)
    result: list[datetime] = []
    while current < end:
        result.append(current)
        current += timedelta(hours=1)
    if len(result) not in {23, 24, 25}:
        raise ValueError(
            f"unexpected local-day duration {len(result)} for {event_day}"
        )
    return tuple(result)


def contractual_signal(
    event_day: str, station: dict[str, Any], policy: dict[str, Any]
) -> datetime:
    values = quote_v2.contractual_times(
        event_day,
        str(station["timezone"]),
        str(policy["contractual_last_trading_time_local"]),
        int(policy["signal_offset_seconds"]),
        int(policy["execution_offset_seconds"]),
    )
    return parse_utc(str(values["decision_time_utc"]))


def candidate_cycles(
    event_day: str,
    station: dict[str, Any],
    model_key: str,
    policy: dict[str, Any],
) -> list[Job]:
    """Enumerate the latest extended cycles capable of covering the local day."""

    if model_key not in MODELS:
        raise ValueError(f"unsupported model {model_key}")
    allowed = {
        int(value)
        for value in policy["allowed_cycle_hours_utc"][model_key]
    }
    if allowed != {0, 6, 12, 18}:
        raise ValueError(f"{model_key} must be restricted to extended cycles")
    valid_times = expected_valid_times(event_day, str(station["timezone"]))
    signal = contractual_signal(event_day, station, policy)
    forecast_hours = int(policy["noaa_forecast_hours"])
    minimum_count = int(policy["minimum_noaa_candidate_cycles_per_event"])

    cursor = signal.replace(minute=0, second=0, microsecond=0)
    cursor -= timedelta(hours=cursor.hour % 6)
    candidates: list[datetime] = []
    for step in range(20):
        run = cursor - timedelta(hours=6 * step)
        leads = [
            int((valid - run).total_seconds() // 3600)
            for valid in valid_times
        ]
        exact = all(
            run + timedelta(hours=lead) == valid
            for lead, valid in zip(leads, valid_times, strict=True)
        )
        if (
            run.hour in allowed
            and run <= signal
            and exact
            and min(leads) >= 0
            and max(leads) < forecast_hours
        ):
            candidates.append(run)
    if len(candidates) < minimum_count:
        raise ValueError(
            f"{station['station']} {event_day} {model_key}: only "
            f"{len(candidates)} complete candidate cycles"
        )
    return [
        Job(
            station=str(station["station"]),
            event_date=event_day,
            model_key=model_key,
            run_time=run,
            valid_times=valid_times,
        )
        for run in candidates
    ]


def response_time(headers: requests.structures.CaseInsensitiveDict) -> datetime:
    value = headers.get("Last-Modified")
    if not value:
        raise ValueError("NOAA response lacks Last-Modified")
    return parsedate_to_datetime(value).astimezone(timezone.utc)


def response_identity(
    response: requests.Response,
    label: str,
    expected_status: int,
) -> ObjectIdentity:
    if response.status_code != expected_status:
        raise ValueError(
            f"{label} was not HTTP {expected_status}: {response.status_code}"
        )
    etag = str(response.headers.get("ETag") or "")
    last_modified_raw = str(response.headers.get("Last-Modified") or "")
    content_length_raw = str(response.headers.get("Content-Length") or "")
    if not etag:
        raise ValueError(f"{label} lacks ETag")
    if etag.startswith("W/"):
        raise ValueError(f"{label} has weak ETag")
    if not last_modified_raw:
        raise ValueError(f"{label} lacks Last-Modified")
    try:
        content_length = int(content_length_raw)
    except ValueError as exc:
        raise ValueError(f"{label} has invalid Content-Length") from exc
    if content_length <= 0:
        raise ValueError(f"{label} has non-positive Content-Length")
    return ObjectIdentity(
        etag=etag,
        last_modified_raw=last_modified_raw,
        last_modified=response_time(response.headers),
        content_length=content_length,
    )


def require_same_identity(
    observed: ObjectIdentity,
    expected: ObjectIdentity,
    label: str,
) -> None:
    if observed != expected:
        raise ValueError(
            f"{label} identity changed: expected={expected!r}, "
            f"observed={observed!r}"
        )


def require_same_object_headers(
    response: requests.Response,
    expected: ObjectIdentity,
    label: str,
) -> tuple[str, datetime]:
    etag = str(response.headers.get("ETag") or "")
    last_modified_raw = str(response.headers.get("Last-Modified") or "")
    if etag != expected.etag or last_modified_raw != expected.last_modified_raw:
        raise ValueError(f"{label} identity differs from initial HEAD")
    return etag, response_time(response.headers)


def exact_tmp2m_range(index_text: str, grib_length: int) -> tuple[int, int]:
    lines = [line.strip() for line in index_text.splitlines() if line.strip()]
    offsets: list[int] = []
    for line in lines:
        try:
            offsets.append(int(line.split(":")[1]))
        except (IndexError, ValueError) as exc:
            raise ValueError(f"malformed NOAA index line: {line!r}") from exc
    if any(
        current <= previous
        for previous, current in zip(offsets, offsets[1:], strict=False)
    ):
        raise ValueError("NOAA index offsets are not strictly increasing")
    matches: list[tuple[int, int]] = []
    for position, line in enumerate(lines):
        fields = line.split(":")
        if (
            len(fields) >= 5
            and fields[3] == "TMP"
            and fields[4] == "2 m above ground"
            and "ens std dev" not in line.lower()
        ):
            start = offsets[position]
            end = (
                offsets[position + 1] - 1
                if position + 1 < len(lines)
                else grib_length - 1
            )
            matches.append((start, end))
    if len(matches) != 1:
        raise ValueError(
            f"expected exactly one TMP at 2 m index entry, found {len(matches)}"
        )
    start, end = matches[0]
    if start < 0 or end < start or end >= grib_length:
        raise ValueError(
            f"TMP at 2 m byte range {start}-{end} is outside "
            f"GRIB length {grib_length}"
        )
    return start, end


def download_slice(
    model_key: str,
    run_time: datetime,
    lead: int,
    session: requests.Session | None = None,
) -> dict[str, Any]:
    """Download one TMP:2m slice with stable NOAA object identity."""

    client = session or requests.Session()
    spec = native.MODEL_SPECS[model_key]
    key = spec["key"](run_time, lead)
    grib_url = f"{spec['base']}/{key}"
    idx_url = f"{grib_url}.idx"

    initial_access_time = datetime.now(timezone.utc)
    idx_head = client.head(idx_url, timeout=60, allow_redirects=True)
    idx_identity = response_identity(idx_head, "initial index HEAD", 200)
    grib_head = client.head(grib_url, timeout=60, allow_redirects=True)
    grib_identity = response_identity(grib_head, "initial GRIB HEAD", 200)

    idx_response = client.get(
        idx_url,
        headers={"If-Match": idx_identity.etag, "Accept-Encoding": "identity"},
        timeout=60,
    )
    idx_get_identity = response_identity(idx_response, "index GET", 200)
    require_same_identity(idx_get_identity, idx_identity, "index GET")
    idx_payload = idx_response.content
    if len(idx_payload) != idx_identity.content_length:
        raise ValueError(
            "index GET payload length does not match certified Content-Length"
        )
    start, end = exact_tmp2m_range(
        idx_payload.decode("utf-8"), grib_identity.content_length
    )
    range_header = f"bytes={start}-{end}"
    expected_range_length = end - start + 1
    expected_content_range = (
        f"bytes {start}-{end}/{grib_identity.content_length}"
    )
    grib_response = client.get(
        grib_url,
        headers={
            "Range": range_header,
            "If-Match": grib_identity.etag,
            "Accept-Encoding": "identity",
        },
        timeout=90,
    )
    if grib_response.status_code != 206:
        raise ValueError(
            f"GRIB byte-range request was not HTTP 206: "
            f"{grib_response.status_code}"
        )
    range_etag, range_modified = require_same_object_headers(
        grib_response, grib_identity, "GRIB range GET"
    )
    try:
        range_content_length = int(
            str(grib_response.headers.get("Content-Length") or "")
        )
    except ValueError as exc:
        raise ValueError("GRIB range GET has invalid Content-Length") from exc
    if range_content_length != expected_range_length:
        raise ValueError(
            "GRIB range GET Content-Length does not match requested range"
        )
    content_range = str(grib_response.headers.get("Content-Range") or "")
    if content_range != expected_content_range:
        raise ValueError(
            f"GRIB range GET has wrong Content-Range: {content_range!r}"
        )
    if len(grib_response.content) != expected_range_length:
        raise ValueError(
            "GRIB range payload length does not match requested range"
        )

    recheck_access_time = datetime.now(timezone.utc)
    idx_recheck_head = client.head(idx_url, timeout=60, allow_redirects=True)
    idx_recheck_identity = response_identity(
        idx_recheck_head, "recheck index HEAD", 200
    )
    require_same_identity(
        idx_recheck_identity, idx_identity, "recheck index HEAD"
    )
    grib_recheck_head = client.head(
        grib_url, timeout=60, allow_redirects=True
    )
    grib_recheck_identity = response_identity(
        grib_recheck_head, "recheck GRIB HEAD", 200
    )
    require_same_identity(
        grib_recheck_identity, grib_identity, "recheck GRIB HEAD"
    )

    range_sha256 = hashlib.sha256(grib_response.content).hexdigest()
    idx_sha256 = hashlib.sha256(idx_payload).hexdigest()
    return {
        "lead": lead,
        "grib_url": grib_url,
        "idx_url": idx_url,
        "byte_range": f"{start}-{end}",
        "grib_last_modified": grib_identity.last_modified,
        "idx_last_modified": idx_identity.last_modified,
        "source_availability": max(
            grib_identity.last_modified, idx_identity.last_modified
        ),
        "initial_access_time": initial_access_time,
        "recheck_access_time": recheck_access_time,
        "grib_etag": grib_identity.etag,
        "idx_etag": idx_identity.etag,
        "grib_range_etag": range_etag,
        "idx_get_etag": idx_get_identity.etag,
        "grib_recheck_etag": grib_recheck_identity.etag,
        "idx_recheck_etag": idx_recheck_identity.etag,
        "grib_range_last_modified": range_modified,
        "idx_get_last_modified": idx_get_identity.last_modified,
        "grib_recheck_last_modified": grib_recheck_identity.last_modified,
        "idx_recheck_last_modified": idx_recheck_identity.last_modified,
        "grib_object_length": grib_identity.content_length,
        "idx_object_length": idx_identity.content_length,
        "grib_range_content_length": range_content_length,
        "grib_content_range": content_range,
        "grib_range_payload_sha256": range_sha256,
        "idx_full_payload_sha256": idx_sha256,
        "grib_sha256": range_sha256,
        "idx_sha256": idx_sha256,
        "http_status_grib_head_initial": grib_head.status_code,
        "http_status_idx_head_initial": idx_head.status_code,
        "http_status_grib_range_get": grib_response.status_code,
        "http_status_idx_get": idx_response.status_code,
        "http_status_grib_head_recheck": grib_recheck_head.status_code,
        "http_status_idx_head_recheck": idx_recheck_head.status_code,
        "http_status_grib": grib_response.status_code,
        "http_status_idx": idx_response.status_code,
        "payload": grib_response.content,
    }


def collect_job(
    job: Job,
    station: dict[str, Any],
    workers: int,
    policy_hash: str,
    collector_hash: str,
) -> tuple[list[dict[str, Any]], str]:
    native.KORD = {
        "name": station["name"],
        "lat": float(station["lat"]),
        "lon": float(station["lon"]),
    }
    native.KORD_TIMEZONE = ZoneInfo(str(station["timezone"]))
    leads = [
        int((valid - job.run_time).total_seconds() // 3600)
        for valid in job.valid_times
    ]

    def fetch(item: tuple[int, datetime]) -> tuple[dict[str, Any] | None, str]:
        lead, valid = item
        try:
            downloaded = download_slice(job.model_key, job.run_time, lead)
            temp_f, grid_lat, grid_lon = native.decode_kord_temp_f(
                downloaded.pop("payload")
            )
            row: dict[str, Any] = {
                "source_schema_version": SCHEMA_VERSION,
                "policy_canonical_sha256": policy_hash,
                "collector_normalized_sha256": collector_hash,
                "station": job.station,
                "city_name": station["name"],
                "latitude": float(station["lat"]),
                "longitude": float(station["lon"]),
                "timezone": station["timezone"],
                "event_date": job.event_date,
                "model_key": job.model_key,
                "run_time_utc": iso(job.run_time),
                "forecast_horizon_hour": lead,
                "forecast_valid_time_utc": iso(valid),
                "temperature_2m_f": round(temp_f, 4),
                "grid_latitude": round(grid_lat, 6),
                "grid_longitude": round(grid_lon, 6),
                "noaa_grib_url": downloaded["grib_url"],
                "noaa_idx_url": downloaded["idx_url"],
                "noaa_byte_range": downloaded["byte_range"],
                "noaa_grib_last_modified_utc": iso(
                    downloaded["grib_last_modified"]
                ),
                "noaa_idx_last_modified_utc": iso(
                    downloaded["idx_last_modified"]
                ),
                "source_availability_time_utc": iso(
                    downloaded["source_availability"]
                ),
                "noaa_initial_access_time_utc": iso(
                    downloaded["initial_access_time"]
                ),
                "noaa_recheck_access_time_utc": iso(
                    downloaded["recheck_access_time"]
                ),
                "noaa_grib_etag": downloaded["grib_etag"],
                "noaa_idx_etag": downloaded["idx_etag"],
                "noaa_grib_range_etag": downloaded["grib_range_etag"],
                "noaa_idx_get_etag": downloaded["idx_get_etag"],
                "noaa_grib_recheck_etag": downloaded["grib_recheck_etag"],
                "noaa_idx_recheck_etag": downloaded["idx_recheck_etag"],
                "noaa_grib_range_last_modified_utc": iso(
                    downloaded["grib_range_last_modified"]
                ),
                "noaa_idx_get_last_modified_utc": iso(
                    downloaded["idx_get_last_modified"]
                ),
                "noaa_grib_recheck_last_modified_utc": iso(
                    downloaded["grib_recheck_last_modified"]
                ),
                "noaa_idx_recheck_last_modified_utc": iso(
                    downloaded["idx_recheck_last_modified"]
                ),
                "noaa_grib_object_length": downloaded["grib_object_length"],
                "noaa_idx_object_length": downloaded["idx_object_length"],
                "noaa_grib_range_content_length": downloaded[
                    "grib_range_content_length"
                ],
                "noaa_grib_content_range": downloaded["grib_content_range"],
                "noaa_grib_range_payload_sha256": downloaded[
                    "grib_range_payload_sha256"
                ],
                "noaa_idx_full_payload_sha256": downloaded[
                    "idx_full_payload_sha256"
                ],
                "noaa_grib_sha256": downloaded["grib_sha256"],
                "noaa_idx_sha256": downloaded["idx_sha256"],
                "http_status_grib_head_initial": downloaded[
                    "http_status_grib_head_initial"
                ],
                "http_status_idx_head_initial": downloaded[
                    "http_status_idx_head_initial"
                ],
                "http_status_grib_range_get": downloaded[
                    "http_status_grib_range_get"
                ],
                "http_status_idx_get": downloaded["http_status_idx_get"],
                "http_status_grib_head_recheck": downloaded[
                    "http_status_grib_head_recheck"
                ],
                "http_status_idx_head_recheck": downloaded[
                    "http_status_idx_head_recheck"
                ],
                "http_status_grib": downloaded["http_status_grib"],
                "http_status_idx": downloaded["http_status_idx"],
                "status": "ok",
                "error": "",
            }
            row["source_record_sha256"] = common.object_sha256(
                {
                    column: "" if row.get(column) is None else str(row.get(column))
                    for column in OUTPUT_COLUMNS
                    if column != "source_record_sha256"
                }
            )
            return row, ""
        except Exception as exc:
            return None, f"f{lead:03d}:{exc!r}"

    with ThreadPoolExecutor(max_workers=max(1, workers)) as executor:
        results = list(executor.map(fetch, zip(leads, job.valid_times, strict=True)))
    rows = [row for row, _ in results if row is not None]
    errors = [error for _, error in results if error]
    rows.sort(key=lambda row: row["forecast_valid_time_utc"])
    return rows, "; ".join(errors)


def paths_for(station: str, output_dir: Path) -> tuple[Path, Path]:
    token = station.lower()
    return (
        output_dir / f"snapshots_{token}.csv",
        output_dir / f"summary_{token}.csv",
    )


def valid_time_hash(values: list[str] | tuple[datetime, ...]) -> str:
    normalized = [
        iso(item) if isinstance(item, datetime) else str(item) for item in values
    ]
    return common.object_sha256(normalized)


def completed_jobs(
    output_dir: Path,
    policy_hash: str,
    collector_hash: str,
) -> set[tuple[str, str, str, str]]:
    snapshot_times: dict[tuple[str, str, str, str], set[str]] = {}
    for path in output_dir.glob("snapshots_*.csv"):
        with path.open(newline="", encoding="utf-8") as handle:
            for row in csv.DictReader(handle):
                if (
                    row.get("policy_canonical_sha256") != policy_hash
                    or row.get("collector_normalized_sha256")
                    != collector_hash
                    or row.get("status") != "ok"
                ):
                    continue
                key = (
                    str(row.get("station") or ""),
                    str(row.get("event_date") or ""),
                    str(row.get("model_key") or ""),
                    str(row.get("run_time_utc") or ""),
                )
                snapshot_times.setdefault(key, set()).add(
                    str(row.get("forecast_valid_time_utc") or "")
                )
    completed: set[tuple[str, str, str, str]] = set()
    for path in output_dir.glob("summary_*.csv"):
        with path.open(newline="", encoding="utf-8") as handle:
            for row in csv.DictReader(handle):
                key = (
                    str(row.get("station") or ""),
                    str(row.get("event_date") or ""),
                    str(row.get("model_key") or ""),
                    str(row.get("run_time_utc") or ""),
                )
                observed_times = snapshot_times.get(key, set())
                if (
                    row.get("policy_canonical_sha256") == policy_hash
                    and row.get("collector_normalized_sha256")
                    == collector_hash
                    and row.get("status") == "complete"
                    and row.get("complete_trajectory") == "True"
                    and row.get("expected_valid_time_sha256")
                    == row.get("collected_valid_time_sha256")
                    and len(observed_times)
                    == int(row.get("expected_valid_hours") or -1)
                    and valid_time_hash(sorted(observed_times))
                    == row.get("expected_valid_time_sha256")
                ):
                    completed.add(key)
    return completed


def canonicalize_snapshot_files(output_dir: Path) -> None:
    """Drop byte-identical resume duplicates and reject conflicting rows."""

    key_columns = [
        "station",
        "event_date",
        "model_key",
        "run_time_utc",
        "forecast_valid_time_utc",
    ]
    for path in output_dir.glob("snapshots_*.csv"):
        with path.open(newline="", encoding="utf-8") as handle:
            rows = list(csv.DictReader(handle))
        grouped: dict[tuple[str, ...], list[dict[str, str]]] = {}
        for row in rows:
            grouped.setdefault(
                tuple(str(row.get(column) or "") for column in key_columns), []
            ).append(row)
        canonical: list[dict[str, str]] = []
        for key, candidates in sorted(grouped.items()):
            fingerprints = {
                common.object_sha256(candidate) for candidate in candidates
            }
            if len(fingerprints) != 1:
                raise RuntimeError(f"conflicting NOAA resume rows for {key}")
            canonical.append(candidates[0])
        common.atomic_write_csv(
            path,
            __import__("pandas").DataFrame(
                canonical, columns=OUTPUT_COLUMNS
            ),
        )


def atomic_json(path: Path, value: Any) -> None:
    common.atomic_write_json(path, value)


def build_jobs(
    policy: dict[str, Any], stations: list[dict[str, Any]]
) -> list[Job]:
    selected = set(policy["core_market_training_stations"]) | set(
        policy["holdout_stations"]
    )
    jobs: list[Job] = []
    for station in stations:
        if station["station"] not in selected:
            continue
        for day in pd_date_range(
            str(policy["data_start"]), str(policy["holdout_end"])
        ):
            for model in MODELS:
                jobs.extend(candidate_cycles(day, station, model, policy))
    jobs.sort(
        key=lambda item: (
            item.station,
            item.event_date,
            item.model_key,
            item.run_time,
        )
    )
    return jobs


def pd_date_range(start: str, end: str) -> list[str]:
    current = date.fromisoformat(start)
    final = date.fromisoformat(end)
    values: list[str] = []
    while current <= final:
        values.append(current.isoformat())
        current += timedelta(days=1)
    return values


def coverage_frame(
    jobs: list[Job], complete: set[tuple[str, str, str, str]]
) -> list[dict[str, Any]]:
    grouped: dict[tuple[str, str, str], list[Job]] = {}
    for job in jobs:
        grouped.setdefault(
            (job.station, job.event_date, job.model_key), []
        ).append(job)
    return [
        {
            "station": key[0],
            "event_date": key[1],
            "model_key": key[2],
            "candidate_cycles_required": len(group),
            "candidate_cycles_complete": sum(
                (
                    item.station,
                    item.event_date,
                    item.model_key,
                    iso(item.run_time),
                )
                in complete
                for item in group
            ),
            "all_candidate_cycles_complete": all(
                (
                    item.station,
                    item.event_date,
                    item.model_key,
                    iso(item.run_time),
                )
                in complete
                for item in group
            ),
        }
        for key, group in sorted(grouped.items())
    ]


def file_manifest(output_dir: Path) -> dict[str, str]:
    names = sorted(
        [
            *output_dir.glob("snapshots_*.csv"),
            *output_dir.glob("summary_*.csv"),
            output_dir / "coverage.csv",
            output_dir / "progress.json",
        ]
    )
    return {
        path.name: common.file_sha256(path)
        for path in names
        if path.is_file()
    }


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--policy", type=Path, default=DEFAULT_POLICY)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    parser.add_argument("--stations", default="")
    parser.add_argument("--workers", type=int, default=24)
    parser.add_argument("--delay", type=float, default=0.02)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    if args.workers < 1 or args.delay < 0:
        raise ValueError("invalid worker or delay setting")
    policy, stations = quote_v2.load_policy(args.policy.resolve())
    policy_hash = common.object_sha256(policy)
    collector_hash = common.normalized_file_sha256(Path(__file__).resolve())
    expected_collector_hash = policy[
        "implementation_hashes_normalized_sha256"
    ]["scripts/research/collect_noaa_native_geographic_v2.py"]
    if (
        expected_collector_hash == "PENDING_LOCK"
        or collector_hash != expected_collector_hash
    ):
        raise RuntimeError("collector does not match the locked v2 policy")
    if args.stations:
        requested = {
            value.strip().upper()
            for value in args.stations.split(",")
            if value.strip()
        }
        stations = [
            station for station in stations if station["station"] in requested
        ]
        if {station["station"] for station in stations} != requested:
            raise ValueError("unknown station requested")
    catalog_source = json.loads(
        (ROOT / policy["station_catalog_source"]).read_text(encoding="utf-8")
    )["stations"]
    for station in stations:
        station.update(catalog_source[station["station"]])

    output_dir = args.output_dir.resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    jobs = build_jobs(policy, stations)
    complete = completed_jobs(output_dir, policy_hash, collector_hash)
    pending = [
        job
        for job in jobs
        if (
            job.station,
            job.event_date,
            job.model_key,
            iso(job.run_time),
        )
        not in complete
    ]
    progress_path = output_dir / "progress.json"
    progress = {
        "status": "running",
        "started_at_utc": iso(datetime.now(timezone.utc)),
        "updated_at_utc": iso(datetime.now(timezone.utc)),
        "jobs_total": len(jobs),
        "jobs_already_complete": len(jobs) - len(pending),
        "jobs_remaining_at_start": len(pending),
        "jobs_completed_this_run": 0,
        "jobs_failed_this_run": 0,
        "estimated_remaining_seconds": None,
    }
    atomic_json(progress_path, progress)
    station_by_name = {station["station"]: station for station in stations}
    started = time.monotonic()
    for position, job in enumerate(pending, start=1):
        snapshot_path, summary_path = paths_for(job.station, output_dir)
        rows, errors = collect_job(
            job,
            station_by_name[job.station],
            args.workers,
            policy_hash,
            collector_hash,
        )
        expected_hash = valid_time_hash(job.valid_times)
        observed_times = [row["forecast_valid_time_utc"] for row in rows]
        observed_hash = valid_time_hash(observed_times)
        complete_trajectory = bool(
            len(rows) == len(job.valid_times)
            and len(set(observed_times)) == len(job.valid_times)
            and observed_hash == expected_hash
            and all(row["status"] == "ok" for row in rows)
        )
        if complete_trajectory:
            append_csv(snapshot_path, OUTPUT_COLUMNS, rows)
        availability = max(
            (row["source_availability_time_utc"] for row in rows),
            default="",
        )
        append_csv(
            summary_path,
            SUMMARY_COLUMNS,
            [
                {
                    "policy_canonical_sha256": policy_hash,
                    "collector_normalized_sha256": collector_hash,
                    "station": job.station,
                    "event_date": job.event_date,
                    "model_key": job.model_key,
                    "run_time_utc": iso(job.run_time),
                    "expected_valid_hours": len(job.valid_times),
                    "collected_valid_hours": len(rows),
                    "expected_valid_time_sha256": expected_hash,
                    "collected_valid_time_sha256": observed_hash,
                    "trajectory_availability_time_utc": availability,
                    "complete_trajectory": complete_trajectory,
                    "status": "complete" if complete_trajectory else "error",
                    "error": errors,
                }
            ],
        )
        elapsed = max(time.monotonic() - started, 0.001)
        progress.update(
            {
                "updated_at_utc": iso(datetime.now(timezone.utc)),
                "jobs_completed_this_run": position,
                "jobs_failed_this_run": int(
                    progress["jobs_failed_this_run"]
                )
                + int(not complete_trajectory),
                "last_station": job.station,
                "last_event_date": job.event_date,
                "last_model_key": job.model_key,
                "last_run_time_utc": iso(job.run_time),
                "estimated_remaining_seconds": round(
                    elapsed / position * (len(pending) - position)
                ),
            }
        )
        atomic_json(progress_path, progress)
        if args.delay:
            time.sleep(args.delay)

    canonicalize_snapshot_files(output_dir)
    complete = completed_jobs(output_dir, policy_hash, collector_hash)
    coverage_rows = coverage_frame(jobs, complete)
    common.atomic_write_csv(
        output_dir / "coverage.csv",
        __import__("pandas").DataFrame(coverage_rows, columns=COVERAGE_COLUMNS),
    )
    dataset_complete = bool(
        coverage_rows
        and all(row["all_candidate_cycles_complete"] for row in coverage_rows)
    )
    progress.update(
        {
            "status": "complete" if dataset_complete else "incomplete",
            "updated_at_utc": iso(datetime.now(timezone.utc)),
            "finished_at_utc": iso(datetime.now(timezone.utc)),
            "estimated_remaining_seconds": 0,
        }
    )
    atomic_json(progress_path, progress)
    manifest = {
        "manifest_schema_version": SCHEMA_VERSION,
        "generated_at_utc": iso(datetime.now(timezone.utc)),
        "dataset_complete": dataset_complete,
        "policy_normalized_sha256": common.normalized_file_sha256(
            args.policy.resolve()
        ),
        "policy_canonical_sha256": policy_hash,
        "collector_normalized_sha256": collector_hash,
        "jobs_total": len(jobs),
        "jobs_complete": sum(
            (
                job.station,
                job.event_date,
                job.model_key,
                iso(job.run_time),
            )
            in complete
            for job in jobs
        ),
        "minimum_candidate_cycles_per_event": int(
            policy["minimum_noaa_candidate_cycles_per_event"]
        ),
        "allowed_cycle_hours_utc": [0, 6, 12, 18],
        "complete_local_day_required": True,
        "file_hashes_sha256": file_manifest(output_dir),
    }
    atomic_json(output_dir / "manifest.json", manifest)
    print(json.dumps(manifest, indent=2, sort_keys=True))
    return 0 if dataset_complete else 2


if __name__ == "__main__":
    raise SystemExit(main())
