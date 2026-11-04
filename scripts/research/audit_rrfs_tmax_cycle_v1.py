from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import re
import sys
import time
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

import numpy as np

UTC = timezone.utc
USER_AGENT = "weather-markets-rrfs-tmax-audit/1.1"
CONTENT_RANGE_RE = re.compile(r"bytes (\d+)-(\d+)/(\d+)")
TRANSIENT_HTTP = {429, 500, 502, 503, 504}
MAX_INDEX_BYTES = 2 * 1024 * 1024
REPO_ROOT = Path(__file__).resolve().parents[2]
REPORT_DIR = REPO_ROOT / "reports" / "research" / "rrfs_operational_temperature_feasibility_v1"
RAW_ROOT = REPO_ROOT / "data" / "external" / "rrfs_operational_temperature_feasibility_v1" / "raw"
DEFAULT_LEAD_HOURS = tuple(range(1, 19))
LONG_CYCLE_HOURS = frozenset({0, 6, 12, 18})
LONG_CYCLE_MAX_LEAD = 84
SHORT_CYCLE_MAX_LEAD = 18
GRID_MAP_PATH = REPO_ROOT / "configs" / "hrrr_zarr_grid_map_v1.json"
REFERENCE_DECODE_PATH = REPORT_DIR / "TMAX_DECODE_AUDIT.json"
REFERENCE_TMP_AUDIT_PATH = REPORT_DIR / "DECODE_AUDIT.json"


class AuditError(RuntimeError):
    pass


@dataclass(frozen=True)
class IndexRecord:
    line: str
    start: int
    end: int
    lead_hour: int

    @property
    def byte_count(self) -> int:
        return self.end - self.start + 1


@dataclass(frozen=True)
class FetchReceipt:
    url: str
    final_url: str
    status: int
    started_utc: str
    completed_utc: str
    headers: dict[str, str]
    attempts: list[dict[str, Any]]
    body: bytes


def utc_now() -> str:
    return datetime.now(UTC).isoformat().replace("+00:00", "Z")


def audit_script_identity() -> dict[str, str]:
    script_path = Path(__file__).resolve()
    return {
        "path": script_path.relative_to(REPO_ROOT).as_posix(),
        "sha256": hashlib.sha256(script_path.read_bytes()).hexdigest(),
    }


def parse_cycle(value: str) -> datetime:
    try:
        result = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise AuditError(f"invalid UTC cycle: {value!r}") from exc
    if result.tzinfo is None or result.utcoffset() != timedelta(0):
        raise AuditError("cycle must include a UTC offset or Z")
    result = result.astimezone(UTC)
    if any((result.minute, result.second, result.microsecond)):
        raise AuditError("cycle must be aligned to the hour")
    return result


def source_urls(cycle: datetime, lead_hour: int, feed: str) -> dict[str, str]:
    if feed not in {"para", "prod"}:
        raise AuditError(f"unsupported RRFS feed: {feed!r}")
    max_lead = LONG_CYCLE_MAX_LEAD if cycle.hour in LONG_CYCLE_HOURS else SHORT_CYCLE_MAX_LEAD
    if not 1 <= lead_hour <= max_lead:
        raise AuditError(
            f"lead hour must be in [1, {max_lead}] for the {cycle:%H}Z cycle, got {lead_hour}"
        )
    folder = f"rrfs.{cycle:%Y%m%d}/{cycle:%H}/"
    filename = (
        f"rrfs.t{cycle:%H}z.2dfld.3km.f{lead_hour:03d}.conus.grib2"
    )
    if feed == "para":
        nomads = (
            "https://nomads.ncep.noaa.gov/pub/data/nccf/com/rrfs/"
            f"para/{folder}{filename}"
        )
        s3 = f"https://noaa-rrfs-ops-pds.s3.amazonaws.com/{folder}{filename}"
        return {"nomads": nomads, "s3": s3}

    # SCN 26-48 lists /rrfs/prod/ as the post-implementation NOMADS root. The
    # live NOMADS production listing exposes rrfs.YYYYMMDD/ directly below
    # that root; its "Under rrfs/v1.0" product-organization note is not an
    # extra path component in the current production listing. NOAA's current
    # Open Data registry separately lists noaa-rrfs-ops-pds as the operational
    # bucket. The exact production key was verified live before enabling this
    # S3 URL; do not infer it from the separate pre-implementation bucket.
    nomads = (
        "https://nomads.ncep.noaa.gov/pub/data/nccf/com/rrfs/"
        f"prod/{folder}{filename}"
    )
    s3 = f"https://noaa-rrfs-ops-pds.s3.amazonaws.com/{folder}{filename}"
    return {"nomads": nomads, "s3": s3}


def normalize_lead_hours(
    cycle: datetime,
    lead_hours: list[int] | None,
) -> list[int]:
    selected = list(DEFAULT_LEAD_HOURS if lead_hours is None else lead_hours)
    if not selected:
        raise AuditError("at least one lead hour is required")
    if any(type(lead) is not int for lead in selected):
        raise AuditError("lead hours must be integers")
    if len(set(selected)) != len(selected):
        raise AuditError("lead hours must not contain duplicates")
    selected.sort()
    max_lead = LONG_CYCLE_MAX_LEAD if cycle.hour in LONG_CYCLE_HOURS else SHORT_CYCLE_MAX_LEAD
    invalid = [lead for lead in selected if not 1 <= lead <= max_lead]
    if invalid:
        raise AuditError(
            f"lead hours must be in [1, {max_lead}] for the {cycle:%H}Z cycle; invalid={invalid}"
        )
    return selected


def lead_hours_tag(lead_hours: list[int]) -> str:
    return "-".join(f"f{lead:03d}" for lead in lead_hours)


def audit_output_path(
    cycle: datetime,
    feed: str,
    lead_hours: list[int] | None,
) -> Path:
    selected = normalize_lead_hours(cycle, lead_hours)
    suffix = (
        ""
        if tuple(selected) == DEFAULT_LEAD_HOURS
        else f"_{lead_hours_tag(selected)}"
    )
    cycle_tag = cycle.strftime("%Y%m%dT%HZ")
    return REPORT_DIR / f"TMAX_CYCLE_AUDIT_{cycle_tag}_{feed}{suffix}.json"


def _request_bytes(
    url: str,
    *,
    expected_status: int,
    byte_range: tuple[int, int] | None = None,
    max_bytes: int,
    throttle_seconds: float = 0.4,
    retries: int = 2,
) -> FetchReceipt:
    attempts: list[dict[str, Any]] = []
    for attempt in range(1, retries + 2):
        if throttle_seconds:
            time.sleep(throttle_seconds)
        headers = {"User-Agent": USER_AGENT}
        if byte_range is not None:
            headers["Range"] = f"bytes={byte_range[0]}-{byte_range[1]}"
        request = Request(url, headers=headers)
        started = utc_now()
        try:
            with urlopen(request, timeout=30) as response:  # noqa: S310
                status = int(response.status)
                selected_headers = {
                    key: str(response.headers.get(key) or "")
                    for key in (
                        "ETag",
                        "Last-Modified",
                        "Content-Length",
                        "Content-Range",
                        "Accept-Ranges",
                    )
                }
                if status != expected_status:
                    response.read(1024)
                    attempts.append({"attempt": attempt, "status": status})
                    if status in TRANSIENT_HTTP and attempt <= retries:
                        time.sleep(2 ** (attempt - 1))
                        continue
                    raise AuditError(
                        f"HTTP {status} for {url}; expected {expected_status}"
                    )
                body = response.read(max_bytes + 1)
                completed = utc_now()
                if len(body) > max_bytes:
                    raise AuditError(
                        f"response exceeded bounded read of {max_bytes} bytes: {url}"
                    )
                attempts.append({"attempt": attempt, "status": status})
                return FetchReceipt(
                    url=url,
                    final_url=response.geturl(),
                    status=status,
                    started_utc=started,
                    completed_utc=completed,
                    headers=selected_headers,
                    attempts=attempts,
                    body=body,
                )
        except HTTPError as exc:
            attempts.append({"attempt": attempt, "status": int(exc.code)})
            if exc.code in TRANSIENT_HTTP and attempt <= retries:
                time.sleep(2 ** (attempt - 1))
                continue
            raise AuditError(f"HTTP {exc.code} for {url}") from exc
        except URLError as exc:
            attempts.append({"attempt": attempt, "error": str(exc.reason)})
            if attempt <= retries:
                time.sleep(2 ** (attempt - 1))
                continue
            raise AuditError(f"request failed for {url}: {exc.reason}") from exc
    raise AuditError(f"request retries exhausted for {url}; attempts={attempts}")


def parse_tmax_index_record(index_text: str, cycle: datetime, lead_hour: int) -> IndexRecord:
    expected_date = f"d={cycle:%Y%m%d%H}"
    expected_period = f"{lead_hour - 1}-{lead_hour} hour max fcst"
    parsed: list[tuple[str, int, list[str]]] = []
    for line in index_text.splitlines():
        parts = line.split(":")
        if len(parts) < 6:
            continue
        try:
            offset = int(parts[1])
        except ValueError:
            continue
        parsed.append((line, offset, parts))
    matches = [
        row
        for row in parsed
        if row[2][2] == expected_date
        and row[2][3] == "TMAX"
        and row[2][4] == "2 m above ground"
        and row[2][5].strip() == expected_period
    ]
    if len(matches) != 1:
        raise AuditError(
            f"expected exactly one TMAX:2 m {expected_period!r} record for "
            f"{cycle:%Y%m%d%H}, found {len(matches)}"
        )
    line, start, _ = matches[0]
    following = [offset for _, offset, _ in parsed if offset > start]
    if not following:
        raise AuditError("TMAX index record has no following byte offset")
    end = min(following) - 1
    if end < start:
        raise AuditError("computed TMAX byte range is empty or reversed")
    return IndexRecord(line=line, start=start, end=end, lead_hour=lead_hour)


def validate_range_response(
    *,
    status: int,
    content_range: str,
    payload: bytes,
    record: IndexRecord,
) -> int:
    if status != 206:
        raise AuditError(f"range response returned HTTP {status}; expected 206")
    match = CONTENT_RANGE_RE.fullmatch(content_range.strip())
    if not match:
        raise AuditError(f"invalid Content-Range: {content_range!r}")
    start, end, total = map(int, match.groups())
    if (start, end) != (record.start, record.end):
        raise AuditError(
            f"Content-Range {start}-{end} does not match indexed range "
            f"{record.start}-{record.end}"
        )
    if total <= end:
        raise AuditError(f"Content-Range total {total} does not exceed range end {end}")
    if len(payload) != record.byte_count:
        raise AuditError(
            f"payload length {len(payload)} does not match expected {record.byte_count}"
        )
    return total


def validate_message_metadata(metadata: dict[str, Any], cycle: datetime, lead_hour: int) -> None:
    valid = cycle + timedelta(hours=lead_hour)
    expected = {
        "short_name": "tmax",
        "type_of_level": "heightAboveGround",
        "level": 2,
        "units": "K",
        "step_type": "max",
        "start_step": lead_hour - 1,
        "end_step": lead_hour,
        "step_range": f"{lead_hour - 1}-{lead_hour}",
        "data_date": int(cycle.strftime("%Y%m%d")),
        "data_time": int(cycle.strftime("%H")) * 100,
        "validity_date": int(valid.strftime("%Y%m%d")),
        "validity_time": int(valid.strftime("%H")) * 100,
        "grid_type": "lambert",
        "ni": 1799,
        "nj": 1059,
    }
    mismatches = {
        key: {"expected": value, "observed": metadata.get(key)}
        for key, value in expected.items()
        if metadata.get(key) != value
    }
    if mismatches:
        raise AuditError(f"decoded TMAX identity mismatch: {mismatches}")


def kelvin_to_fahrenheit(value: float) -> float:
    return round((float(value) - 273.15) * 9.0 / 5.0 + 32.0, 6)


def decode_tmax_field(
    payload: bytes,
    cycle: datetime,
    lead_hour: int,
    grid_map: dict[str, Any],
    station_ids: list[str],
) -> dict[str, Any]:
    try:
        import eccodes
    except ImportError as exc:
        raise AuditError("ecCodes is required to decode RRFS GRIB messages") from exc
    handle = eccodes.codes_new_from_message(payload)
    try:
        metadata = {
            "short_name": str(eccodes.codes_get(handle, "shortName")),
            "type_of_level": str(eccodes.codes_get(handle, "typeOfLevel")),
            "level": int(eccodes.codes_get(handle, "level")),
            "units": str(eccodes.codes_get(handle, "units")),
            "step_type": str(eccodes.codes_get(handle, "stepType")),
            "start_step": int(eccodes.codes_get(handle, "startStep")),
            "end_step": int(eccodes.codes_get(handle, "endStep")),
            "step_range": str(eccodes.codes_get(handle, "stepRange")),
            "data_date": int(eccodes.codes_get(handle, "dataDate")),
            "data_time": int(eccodes.codes_get(handle, "dataTime")),
            "validity_date": int(eccodes.codes_get(handle, "validityDate")),
            "validity_time": int(eccodes.codes_get(handle, "validityTime")),
            "grid_type": str(eccodes.codes_get(handle, "gridType")),
            "ni": int(eccodes.codes_get(handle, "Ni")),
            "nj": int(eccodes.codes_get(handle, "Nj")),
            "number_of_data_points": int(eccodes.codes_get(handle, "numberOfDataPoints")),
            "statistical_processing": int(
                eccodes.codes_get(handle, "typeOfStatisticalProcessing")
            ),
        }
        validate_message_metadata(metadata, cycle, lead_hour)
        if metadata["statistical_processing"] != 2:
            raise AuditError("TMAX message does not declare maximum statistical processing")
        if metadata["number_of_data_points"] != metadata["ni"] * metadata["nj"]:
            raise AuditError("decoded grid point count does not equal Ni × Nj")
        values = np.asarray(eccodes.codes_get_values(handle), dtype=float)
        finite_count = int(np.isfinite(values).sum())
        if values.size != metadata["number_of_data_points"] or finite_count != values.size:
            raise AuditError(
                f"non-finite or missing full-grid values: {finite_count}/{values.size}"
            )
        samples: dict[str, Any] = {}
        indexes: list[int] = []
        for station in station_ids:
            mapping = grid_map["stations"][station]
            nearest = eccodes.codes_grib_find_nearest(
                handle,
                float(mapping["grid_lat"]),
                float(mapping["grid_lon"]),
                is_lsm=False,
                npoints=1,
            )[0]
            longitude = float(nearest["lon"])
            if longitude > 180.0:
                longitude -= 360.0
            grid_index = int(nearest["index"])
            expected_index = (
                int(mapping["grid_y"]) * int(grid_map["grid_shape"][1])
                + int(mapping["grid_x"])
            )
            if (
                abs(float(nearest["lat"]) - float(mapping["grid_lat"])) > 1e-5
                or abs(longitude - float(mapping["grid_lon"])) > 1e-5
                or grid_index != expected_index
            ):
                raise AuditError(f"RRFS grid point disagrees with frozen map at {station}")
            indexes.append(grid_index)
            samples[station] = {
                "grid_index": grid_index,
                "grid_x": int(mapping["grid_x"]),
                "grid_y": int(mapping["grid_y"]),
                "grid_latitude": float(nearest["lat"]),
                "grid_longitude_normalized": longitude,
            }
        sampled_values = eccodes.codes_get_double_elements(handle, "values", indexes)
        for station, value in zip(station_ids, sampled_values):
            number = float(value)
            if not math.isfinite(number):
                raise AuditError(f"non-finite station TMAX value at {station}")
            samples[station]["temperature_k"] = round(number, 6)
            samples[station]["temperature_f"] = kelvin_to_fahrenheit(number)
        return {
            "metadata": metadata,
            "finite_grid_value_count": finite_count,
            "grid_value_count": int(values.size),
            "station_grid_points": samples,
        }
    finally:
        eccodes.codes_release(handle)


def atomic_write_bytes(path: Path, payload: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=path.parent, prefix=path.name + ".", suffix=".part", delete=False) as tmp:
        temporary = Path(tmp.name)
        tmp.write(payload)
        tmp.flush()
        os.fsync(tmp.fileno())
    os.replace(temporary, path)


def atomic_write_json(path: Path, record: dict[str, Any]) -> None:
    payload = (json.dumps(record, indent=2, sort_keys=True) + "\n").encode("utf-8")
    atomic_write_bytes(path, payload)


def _receipt_record(receipt: FetchReceipt) -> dict[str, Any]:
    return {
        "url": receipt.url,
        "final_url": receipt.final_url,
        "http_status": receipt.status,
        "request_started_utc": receipt.started_utc,
        "response_completed_utc": receipt.completed_utc,
        "attempts": receipt.attempts,
        "headers": receipt.headers,
        "response_bytes": len(receipt.body),
        "response_sha256": hashlib.sha256(receipt.body).hexdigest(),
    }


def _audit_endpoint(
    *,
    endpoint: str,
    grib_url: str,
    cycle: datetime,
    lead_hour: int,
    raw_dir: Path,
) -> tuple[dict[str, Any], bytes]:
    index_url = grib_url + ".idx"
    index_receipt = _request_bytes(
        index_url,
        expected_status=200,
        max_bytes=MAX_INDEX_BYTES,
    )
    if len(index_receipt.body) != int(index_receipt.headers.get("Content-Length") or -1):
        raise AuditError(f"index Content-Length mismatch for {index_url}")
    try:
        index_text = index_receipt.body.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise AuditError(f"index is not valid UTF-8: {index_url}") from exc
    record = parse_tmax_index_record(index_text, cycle, lead_hour)
    range_receipt = _request_bytes(
        grib_url,
        expected_status=206,
        byte_range=(record.start, record.end),
        max_bytes=record.byte_count,
    )
    total_bytes = validate_range_response(
        status=range_receipt.status,
        content_range=range_receipt.headers.get("Content-Range", ""),
        payload=range_receipt.body,
        record=record,
    )
    content_length = range_receipt.headers.get("Content-Length")
    if content_length and int(content_length) != record.byte_count:
        raise AuditError(
            f"range Content-Length {content_length} does not match {record.byte_count}"
        )
    raw_path = raw_dir / f"{endpoint}_f{lead_hour:03d}.grib2"
    atomic_write_bytes(raw_path, range_receipt.body)
    receipt = {
        "endpoint": endpoint,
        "field_line": record.line,
        "byte_range_inclusive": [record.start, record.end],
        "field_bytes": record.byte_count,
        "full_object_bytes_from_content_range": total_bytes,
        "index": _receipt_record(index_receipt),
        "range": _receipt_record(range_receipt),
        "payload_sha256": hashlib.sha256(range_receipt.body).hexdigest(),
        "raw_path_ignored": raw_path.relative_to(REPO_ROOT).as_posix(),
    }
    return receipt, range_receipt.body


def summarize_endpoint_payloads(
    endpoint_records: dict[str, dict[str, Any]],
) -> tuple[str, bool | None]:
    if not endpoint_records:
        raise AuditError("no source endpoint was audited")
    hashes = {record["payload_sha256"] for record in endpoint_records.values()}
    if len(hashes) != 1:
        details = {name: record["payload_sha256"] for name, record in endpoint_records.items()}
        raise AuditError(f"indexed payload parity failed: {details}")
    decode_endpoint = "s3" if "s3" in endpoint_records else sorted(endpoint_records)[0]
    parity_checked: bool | None = True if len(endpoint_records) > 1 else None
    return decode_endpoint, parity_checked


def audit_cycle(
    cycle: datetime,
    feed: str,
    lead_hours: list[int] | None = None,
) -> dict[str, Any]:
    selected_leads = normalize_lead_hours(cycle, lead_hours)
    script_identity = audit_script_identity()
    grid_map_bytes = GRID_MAP_PATH.read_bytes()
    grid_map_sha256 = hashlib.sha256(grid_map_bytes).hexdigest()
    grid_map = json.loads(grid_map_bytes)
    reference = json.loads(REFERENCE_DECODE_PATH.read_text(encoding="utf-8"))
    tmp_reference = json.loads(REFERENCE_TMP_AUDIT_PATH.read_text(encoding="utf-8"))
    if grid_map_sha256 != tmp_reference["existing_grid_map_sha256"]:
        raise AuditError("frozen HRRR grid-map hash differs from the original RRFS decode audit")
    station_ids = sorted(reference["station_grid_points"])
    if len(station_ids) != 8:
        raise AuditError(f"expected eight frozen C1+B stations, found {len(station_ids)}")
    if any(station not in grid_map["stations"] for station in station_ids):
        raise AuditError("TMAX reference station is absent from the frozen HRRR grid map")
    cycle_tag = cycle.strftime("%Y%m%dT%HZ")
    raw_dir = RAW_ROOT / f"tmax_cycle_{cycle_tag}_{feed}"
    records: list[dict[str, Any]] = []
    endpoint_payload_bytes: dict[str, int] = {}
    for lead_hour in selected_leads:
        urls = source_urls(cycle, lead_hour, feed)
        endpoint_records: dict[str, Any] = {}
        endpoint_payloads: dict[str, bytes] = {}
        for endpoint in ("s3", "nomads"):
            if endpoint not in urls:
                continue
            receipt, payload = _audit_endpoint(
                endpoint=endpoint,
                grib_url=urls[endpoint],
                cycle=cycle,
                lead_hour=lead_hour,
                raw_dir=raw_dir,
            )
            endpoint_records[endpoint] = receipt
            endpoint_payloads[endpoint] = payload
            endpoint_payload_bytes[endpoint] = (
                endpoint_payload_bytes.get(endpoint, 0) + len(payload)
            )
        decode_endpoint, parity_checked = summarize_endpoint_payloads(endpoint_records)
        payload_sha = endpoint_records[decode_endpoint]["payload_sha256"]
        decoded = decode_tmax_field(
            endpoint_payloads[decode_endpoint], cycle, lead_hour, grid_map, station_ids
        )
        records.append(
            {
                "lead_hour": lead_hour,
                "valid_time_utc": (cycle + timedelta(hours=lead_hour)).isoformat().replace(
                    "+00:00", "Z"
                ),
                "expected_window_utc": [
                    (cycle + timedelta(hours=lead_hour - 1)).isoformat().replace(
                        "+00:00", "Z"
                    ),
                    (cycle + timedelta(hours=lead_hour)).isoformat().replace(
                        "+00:00", "Z"
                    ),
                ],
                "payloads_byte_identical": parity_checked,
                "payload_sha256": payload_sha,
                "decoded_from_endpoint": (
                    f"{decode_endpoint} (parity checked)"
                    if parity_checked
                    else f"{decode_endpoint} (only endpoint audited)"
                ),
                "decode": decoded,
                "endpoints": endpoint_records,
            }
        )
    lead_suffix = (
        ""
        if tuple(selected_leads) == DEFAULT_LEAD_HOURS
        else f"_{lead_hours_tag(selected_leads)}"
    )
    return {
        "experiment_id": "rrfs_operational_temperature_feasibility_v1",
        "audit_id": f"rrfs_tmax_cycle_audit_{cycle_tag.lower()}_{feed}{lead_suffix}",
        "audit_script_path": script_identity["path"],
        "audit_script_sha256": script_identity["sha256"],
        "cycle_utc": cycle.isoformat().replace("+00:00", "Z"),
        "feed_status": (
            "pre-implementation parallel; not operational"
            if feed == "para"
            else "post-implementation NOMADS and NOAA operational S3 paths requested"
        ),
        "nomads_feed": feed,
        "endpoints_audited": sorted(endpoint_payload_bytes),
        "product": "RRFS deterministic 2dfld.3km CONUS",
        "field": "TMAX:2 m above ground, one-hour maximum",
        "lead_hours": selected_leads,
        "lead_record_count": len(records),
        "all_expected_periods_decoded": len(records) == len(selected_leads),
        "all_cross_endpoint_payloads_byte_identical": (
            all(row["payloads_byte_identical"] is True for row in records)
            if len(endpoint_payload_bytes) > 1
            else None
        ),
        "all_grid_values_finite": all(
            row["decode"]["finite_grid_value_count"] == row["decode"]["grid_value_count"]
            for row in records
        ),
        "all_eight_frozen_station_points_match": all(
            len(row["decode"]["station_grid_points"]) == 8 for row in records
        ),
        "endpoint_payload_bytes": endpoint_payload_bytes,
        "total_payload_bytes": sum(endpoint_payload_bytes.values()),
        "retrieved_utc": utc_now(),
        "ecCodes_api_version": __import__("eccodes").codes_get_api_version(),
        "numpy_version": np.__version__,
        "grid_map_path": GRID_MAP_PATH.relative_to(REPO_ROOT).as_posix(),
        "grid_map_sha256": grid_map_sha256,
        "c1b_schema_sha256": reference["c1b_schema_sha256"],
        "source_availability_limit": (
            "Local request receipts do not establish first-public availability or historical "
            "causal availability. A successful /prod/ request also does not by itself verify "
            "that NWS has declared the operational transition complete."
        ),
        "interpretation_limit": (
            "Source-field, mirror-parity, step-window, full-grid finite-value, and grid-map "
            "checks only; no labels, outcomes, market prices, predictions, scores, or skill analysis."
        ),
        "records": records,
    }


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Audit one bounded RRFS cycle of native 2-m hourly-maximum TMAX fields."
    )
    parser.add_argument("--cycle-utc", required=True, help="hour-aligned ISO UTC cycle, e.g. 2026-10-29T00:00:00Z")
    parser.add_argument(
        "--feed",
        choices=("para", "prod"),
        default="para",
        help="para audits the pre-implementation mirror pair; prod audits the NOMADS production path and NOAA operational S3 bucket",
    )
    parser.add_argument(
        "--lead-hours",
        type=int,
        nargs="+",
        default=None,
        help=(
            "optional explicit forecast leads; defaults to f01-f18. "
            "00/06/12/18Z cycles allow through f084; other cycles through f018"
        ),
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    try:
        cycle = parse_cycle(args.cycle_utc)
        result = audit_cycle(cycle, args.feed, args.lead_hours)
        output = audit_output_path(cycle, args.feed, result["lead_hours"])
        atomic_write_json(output, result)
        print(
            f"PASS: {result['lead_record_count']} hourly TMAX fields, "
            f"{result['total_payload_bytes']} payload bytes across "
            f"{len(result['endpoints_audited'])} endpoint(s); "
            f"manifest={output.relative_to(REPO_ROOT).as_posix()}"
        )
        return 0
    except (AuditError, OSError, ValueError, KeyError) as exc:
        print(f"FAIL: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
