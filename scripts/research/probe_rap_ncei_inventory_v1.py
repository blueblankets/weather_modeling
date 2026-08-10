"""Inventory online and tape-backed NCEI RAP forecast holdings.

This script does not submit archive orders. It reconciles the official
THREDDS file catalogs with the non-ordering AIRS/HAS file-selection inventory
and writes an exact acquisition route for every hourly RAP cycle.
"""

from __future__ import annotations

import argparse
import calendar
import gzip
import json
import re
import sys
import threading
import time
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterable
from urllib.parse import urljoin

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry


ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))

import intraday_data_quality as quality  # noqa: E402


DEFAULT_CONFIG = ROOT / "configs/rap_ncei_inventory_v1.json"
DEFAULT_OUTPUT = ROOT / "data/raw/intraday_data_foundation_v1/rap_inventory"
SCHEMA_VERSION = 2
THREAD_STATE = threading.local()
THREDDS_NS = {
    "t": "http://www.unidata.ucar.edu/namespaces/thredds/InvCatalog/v1.0",
    "x": "http://www.w3.org/1999/xlink",
}
RAP_FILE_RE = re.compile(
    r"^rap_130_(\d{8})_(\d{4})_(\d{3})\.grb2$"
)
AWS_RAP_INDEX_RE = re.compile(
    r"^rap\.(\d{8})/rap\.t(\d{2})z\.awp130pgrbf(\d{2})\.grib2\.idx$"
)
HAS_OPTION_RE = re.compile(
    r'<OPTION\s+SELECTED\s+VALUE="([^"]+)">\s*'
    r"([^\s<]+)\s*-\s*(\d+)",
    re.IGNORECASE,
)
HAS_FORECAST_NAME_RE = re.compile(r"^rap_130_(\d{10})\.g2\.tar$")
HAS_TOTAL_RE = re.compile(
    r"There are\s+(\d+)\s+files available for ordering\s*"
    r"\(\s*([\d,]+)\s+bytes of data\)",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class Fetched:
    url: str
    accessed_at_utc: str
    status_code: int
    content_type: str
    payload_sha256: str
    payload: bytes


class InventoryFailure(RuntimeError):
    pass


def parse_utc(value: str) -> datetime:
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        raise ValueError("timestamp lacks UTC offset")
    parsed = parsed.astimezone(timezone.utc)
    if any((parsed.minute, parsed.second, parsed.microsecond)):
        raise ValueError("RAP history bound must be an exact UTC hour")
    return parsed


def month_values(start: datetime, end: datetime) -> list[str]:
    if end < start:
        raise ValueError("history end precedes history start")
    cursor = datetime(start.year, start.month, 1, tzinfo=timezone.utc)
    final = datetime(end.year, end.month, 1, tzinfo=timezone.utc)
    values: list[str] = []
    while cursor <= final:
        values.append(cursor.strftime("%Y%m"))
        if cursor.month == 12:
            cursor = cursor.replace(
                year=cursor.year + 1, month=1
            )
        else:
            cursor = cursor.replace(month=cursor.month + 1)
    return values


def cycle_values(start: datetime, end: datetime) -> list[datetime]:
    if end < start:
        raise ValueError("history end precedes history start")
    values: list[datetime] = []
    cursor = start
    while cursor <= end:
        values.append(cursor)
        cursor += timedelta(hours=1)
    return values


def expected_forecast_hours(
    config: dict[str, Any], cycle: datetime
) -> list[int]:
    policy = config["forecast_lead_policy"]
    maximum = int(policy["standard_max_forecast_hour"])
    if cycle.hour in {
        int(value) for value in policy["extended_cycle_hours_utc"]
    }:
        for transition in policy[
            "extended_max_forecast_hour_transitions"
        ]:
            if cycle >= parse_utc(transition["effective_cycle_utc"]):
                maximum = int(transition["max_forecast_hour"])
    return list(range(maximum + 1))


def build_session(config: dict[str, Any]) -> requests.Session:
    attempts = int(config["network"]["request_attempts"])
    retry = Retry(
        total=attempts - 1,
        connect=attempts - 1,
        read=attempts - 1,
        status=attempts - 1,
        allowed_methods=frozenset({"GET", "POST"}),
        status_forcelist=(408, 425, 429, 500, 502, 503, 504),
        backoff_factor=float(config["network"]["retry_backoff_seconds"]),
        respect_retry_after_header=True,
        raise_on_status=False,
    )
    session = requests.Session()
    session.mount("https://", HTTPAdapter(max_retries=retry))
    session.headers.update(
        {"User-Agent": "kalshi-weather-research/rap-ncei-inventory-v1"}
    )
    return session


def thread_session(config: dict[str, Any]) -> requests.Session:
    session = getattr(THREAD_STATE, "session", None)
    if session is None:
        session = build_session(config)
        THREAD_STATE.session = session
    return session


def fetched_from_response(
    url: str, accessed_at_utc: str, response: requests.Response
) -> Fetched:
    if response.status_code != 200:
        raise InventoryFailure(
            f"source_returned_http_{response.status_code}:{url}"
        )
    return Fetched(
        url=url,
        accessed_at_utc=accessed_at_utc,
        status_code=response.status_code,
        content_type=str(response.headers.get("Content-Type") or ""),
        payload_sha256=quality.bytes_sha256(response.content),
        payload=response.content,
    )


def fetch_get(config: dict[str, Any], url: str) -> Fetched:
    accessed = quality.iso_utc(quality.utc_now())
    try:
        response = thread_session(config).get(
            url, timeout=int(config["network"]["request_timeout_seconds"])
        )
    except requests.RequestException as exc:
        raise InventoryFailure(
            f"source_get_failed:{type(exc).__name__}:{url}"
        ) from exc
    return fetched_from_response(url, accessed, response)


def fetch_get_params(
    config: dict[str, Any], url: str, params: dict[str, str]
) -> Fetched:
    accessed = quality.iso_utc(quality.utc_now())
    try:
        response = thread_session(config).get(
            url,
            params=params,
            timeout=int(config["network"]["request_timeout_seconds"]),
        )
    except requests.RequestException as exc:
        raise InventoryFailure(
            f"source_get_failed:{type(exc).__name__}:{url}"
        ) from exc
    return fetched_from_response(str(response.url), accessed, response)


def has_inventory_form(month: str, config: dict[str, Any]) -> list[
    tuple[str, str]
]:
    year = month[:4]
    month_number = month[4:]
    final_day = calendar.monthrange(int(year), int(month_number))[1]
    fields = [
        ("satdisptype", "N/A"),
        *((("stations", f"{hour:02d}") for hour in range(24))),
        ("station_lst", ""),
        ("typeofdata", "MODEL"),
        ("dtypelist", ""),
        ("begdatestring", ""),
        ("enddatestring", ""),
        ("begyear", year),
        ("begmonth", month_number),
        ("begday", "01"),
        ("beghour", ""),
        ("begmin", ""),
        ("endyear", year),
        ("endmonth", month_number),
        ("endday", f"{final_day:02d}"),
        ("endhour", ""),
        ("endmin", ""),
        ("outmed", "FTP"),
        ("outpath", ""),
        ("pri", "500"),
        ("datasetname", str(config["source"]["has_dataset_name"])),
        ("directsub", "N"),
        ("emailadd", str(config["source"]["has_inventory_email"])),
        ("outdest", "FILE"),
        ("applname", ""),
        ("subqueryby", "STATION"),
        ("tmeth", "Awaiting-Data-Transfer"),
    ]
    return list(fields)


def fetch_has_inventory(
    month: str, config: dict[str, Any]
) -> Fetched:
    if config["source"].get("has_inventory_only") is not True:
        raise ValueError("HAS inventory-only lock is not enabled")
    form = has_inventory_form(month, config)
    url = str(config["source"]["has_file_select_url"])
    accessed = quality.iso_utc(quality.utc_now())
    try:
        response = thread_session(config).post(
            url,
            data=form,
            timeout=int(config["network"]["request_timeout_seconds"]),
        )
    except requests.RequestException as exc:
        raise InventoryFailure(
            f"source_post_failed:{type(exc).__name__}:{url}"
        ) from exc
    return fetched_from_response(url, accessed, response)


def parse_has_inventory(payload: bytes, month: str) -> dict[str, Any]:
    text = payload.decode("utf-8", errors="strict")
    total_match = HAS_TOTAL_RE.search(text)
    if total_match is None:
        raise InventoryFailure(f"HAS inventory count missing for {month}")
    rows: list[dict[str, Any]] = []
    excluded: list[dict[str, Any]] = []
    options = list(HAS_OPTION_RE.finditer(text))
    for match in options:
        name = match.group(2)
        name_match = HAS_FORECAST_NAME_RE.fullmatch(name)
        if name_match is None:
            excluded.append(
                {
                    "has_file_id": match.group(1),
                    "bundle_name": name,
                    "bundle_bytes": int(match.group(3)),
                    "exclusion_reason": "nonforecast_bundle_name",
                }
            )
            continue
        cycle = datetime.strptime(
            name_match.group(1), "%Y%m%d%H"
        ).replace(tzinfo=timezone.utc)
        if cycle.strftime("%Y%m") != month:
            raise InventoryFailure(
                f"HAS returned out-of-month cycle {cycle.isoformat()}"
            )
        rows.append(
            {
                "has_file_id": match.group(1),
                "bundle_name": name,
                "cycle_utc": quality.iso_utc(cycle),
                "bundle_bytes": int(match.group(3)),
            }
        )
    reported_count = int(total_match.group(1))
    reported_bytes = int(total_match.group(2).replace(",", ""))
    if reported_count != len(options):
        raise InventoryFailure(
            f"HAS reported {reported_count} files but parsed "
            f"{len(options)} options"
        )
    parsed_bytes = sum(
        int(match.group(3)) for match in options
    )
    if reported_bytes != parsed_bytes:
        raise InventoryFailure("HAS reported byte total does not reconcile")
    cycle_keys = [row["cycle_utc"] for row in rows]
    if len(cycle_keys) != len(set(cycle_keys)):
        raise InventoryFailure("HAS returned duplicate RAP cycles")
    return {
        "reported_file_count": reported_count,
        "reported_bytes": reported_bytes,
        "forecast_file_count": len(rows),
        "forecast_bytes": sum(row["bundle_bytes"] for row in rows),
        "excluded_nonforecast_file_count": len(excluded),
        "excluded_nonforecast_bytes": sum(
            row["bundle_bytes"] for row in excluded
        ),
        "excluded_nonforecast_options": excluded,
        "cycles": rows,
    }


def parse_root_catalog(payload: bytes) -> set[str]:
    root = ET.fromstring(payload)
    months: set[str] = set()
    for reference in root.findall(".//t:catalogRef", THREDDS_NS):
        title = reference.attrib.get(
            f"{{{THREDDS_NS['x']}}}title", ""
        )
        if re.fullmatch(r"\d{6}", title):
            months.add(title)
    return months


def parse_month_catalog(
    payload: bytes, catalog_url: str
) -> list[tuple[str, str]]:
    root = ET.fromstring(payload)
    values: list[tuple[str, str]] = []
    for reference in root.findall(".//t:catalogRef", THREDDS_NS):
        title = reference.attrib.get(
            f"{{{THREDDS_NS['x']}}}title", ""
        )
        href = reference.attrib.get(f"{{{THREDDS_NS['x']}}}href", "")
        if not re.fullmatch(r"\d{8}", title):
            continue
        values.append((title, urljoin(catalog_url, href)))
    if len(values) != len({day for day, _ in values}):
        raise InventoryFailure(
            f"duplicate day references in {catalog_url}"
        )
    return sorted(values)


def data_size_fields(node: ET.Element) -> dict[str, Any]:
    size = node.find("t:dataSize", THREDDS_NS)
    if size is None or size.text is None:
        return {"catalog_data_size_status": "not_listed"}
    units = str(size.attrib.get("units") or "")
    if not units:
        raise InventoryFailure("THREDDS dataSize lacks units")
    return {
        "catalog_data_size_status": "listed",
        "catalog_data_size_value": float(size.text),
        "catalog_data_size_units": units,
    }


def modified_fields(node: ET.Element) -> dict[str, str]:
    for date in node.findall("t:date", THREDDS_NS):
        if date.attrib.get("type") == "modified" and date.text:
            return {
                "source_last_modified_status": "listed",
                "source_last_modified_utc": date.text,
            }
    return {"source_last_modified_status": "not_listed"}


def parse_day_catalog(
    payload: bytes,
    day: str,
    root_name: str,
    file_server_base_url: str,
    catalog_url: str,
    catalog_sha256: str,
) -> list[dict[str, Any]]:
    root = ET.fromstring(payload)
    rows: list[dict[str, Any]] = []
    for node in root.findall(".//t:dataset[@urlPath]", THREDDS_NS):
        name = str(node.attrib.get("name") or "")
        match = RAP_FILE_RE.fullmatch(name)
        if match is None:
            continue
        if match.group(1) != day:
            raise InventoryFailure(
                f"day catalog contains mismatched file {name}"
            )
        hour_minute = match.group(2)
        if not hour_minute.endswith("00"):
            raise InventoryFailure(f"non-hourly RAP file {name}")
        cycle = datetime.strptime(
            f"{day}{hour_minute[:2]}", "%Y%m%d%H"
        ).replace(tzinfo=timezone.utc)
        url_path = str(node.attrib["urlPath"])
        rows.append(
            {
                "cycle_utc": quality.iso_utc(cycle),
                "forecast_hour": int(match.group(3)),
                "file_name": name,
                "url_path": url_path,
                "source_url": (
                    f"{file_server_base_url.rstrip('/')}/{url_path}"
                ),
                "catalog_root": root_name,
                "catalog_url": catalog_url,
                "catalog_sha256": catalog_sha256,
                **data_size_fields(node),
                **modified_fields(node),
            }
        )
    identities = [
        (row["cycle_utc"], row["forecast_hour"]) for row in rows
    ]
    if len(identities) != len(set(identities)):
        raise InventoryFailure(
            f"duplicate cycle/lead identities in {catalog_url}"
        )
    return rows


def parse_aws_listing(payload: bytes) -> dict[str, Any]:
    root = ET.fromstring(payload)
    namespace_match = re.match(r"^\{([^}]+)\}", root.tag)
    namespace = (
        {"s3": namespace_match.group(1)} if namespace_match else {}
    )
    prefix = "s3:" if namespace else ""

    rows: list[dict[str, Any]] = []
    for node in root.findall(f"{prefix}Contents", namespace):
        values = {
            child.tag.rsplit("}", 1)[-1]: child.text
            for child in node
        }
        key = str(values.get("Key") or "")
        match = AWS_RAP_INDEX_RE.fullmatch(key)
        if match is None:
            continue
        day, cycle_hour, forecast_hour = match.groups()
        cycle = datetime.strptime(
            f"{day}{cycle_hour}", "%Y%m%d%H"
        ).replace(tzinfo=timezone.utc)
        rows.append(
            {
                "cycle_utc": quality.iso_utc(cycle),
                "forecast_hour": int(forecast_hour),
                "index_object_key": key,
                "grib_object_key": key.removesuffix(".idx"),
                "source_last_modified_status": (
                    "listed" if values.get("LastModified") else "not_listed"
                ),
                **(
                    {"source_last_modified_utc": values["LastModified"]}
                    if values.get("LastModified")
                    else {}
                ),
                "source_etag_status": (
                    "listed" if values.get("ETag") else "not_listed"
                ),
                **(
                    {"source_etag": str(values["ETag"]).strip('"')}
                    if values.get("ETag")
                    else {}
                ),
                "index_object_bytes": int(values["Size"]),
            }
        )

    truncated_node = root.find(f"{prefix}IsTruncated", namespace)
    truncated = (
        truncated_node is not None
        and str(truncated_node.text).lower() == "true"
    )
    token_node = root.find(
        f"{prefix}NextContinuationToken", namespace
    )
    token = token_node.text if token_node is not None else None
    if truncated and not token:
        raise InventoryFailure(
            "AWS listing is truncated without a continuation token"
        )
    return {
        "rows": rows,
        "is_truncated": truncated,
        "next_continuation_token": token,
    }


def fetch_aws_cycle(
    cycle: datetime, config: dict[str, Any]
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    source = config["source"]["aws"]
    base_url = str(source["bucket_base_url"]).rstrip("/")
    day = cycle.strftime("%Y%m%d")
    hour = cycle.strftime("%H")
    product = str(source["product"])
    token: str | None = None
    rows: list[dict[str, Any]] = []
    pages: list[dict[str, Any]] = []
    while True:
        params = {
            "list-type": "2",
            "prefix": f"rap.{day}/rap.t{hour}z.{product}f",
            "max-keys": "1000",
        }
        if token is not None:
            params["continuation-token"] = token
        response = fetch_get_params(config, base_url, params)
        parsed = parse_aws_listing(response.payload)
        rows.extend(parsed["rows"])
        pages.append(
            {
                "url": response.url,
                "accessed_at_utc": response.accessed_at_utc,
                "payload_sha256": response.payload_sha256,
                "matching_index_count": len(parsed["rows"]),
            }
        )
        if not parsed["is_truncated"]:
            break
        token = str(parsed["next_continuation_token"])

    identities = [
        (row["cycle_utc"], row["forecast_hour"]) for row in rows
    ]
    if len(identities) != len(set(identities)):
        raise InventoryFailure(
            f"duplicate AWS RAP indices for {quality.iso_utc(cycle)}"
        )
    return rows, pages


def deterministic_gzip(payload: bytes) -> bytes:
    return gzip.compress(payload, compresslevel=9, mtime=0)


def read_gzip_json(path: Path) -> Any:
    return json.loads(gzip.decompress(path.read_bytes()).decode("ascii"))


def write_gzip_json(path: Path, value: Any) -> None:
    quality.atomic_write_bytes(
        path, deterministic_gzip(quality.canonical_json_bytes(value))
    )


def lineage(config: dict[str, Any]) -> dict[str, str]:
    return {
        "config_canonical_sha256": quality.object_sha256(config),
        "collector_sha256": quality.file_sha256(Path(__file__)),
    }


def cached_month(
    output_dir: Path, month: str, current_lineage: dict[str, str]
) -> dict[str, Any] | None:
    path = output_dir / "months" / f"{month}.json.gz"
    if not path.exists():
        return None
    value = read_gzip_json(path)
    if value.get("lineage") != current_lineage:
        return None
    return value


def inventory_month(
    month: str,
    config: dict[str, Any],
    root_months: dict[str, set[str]],
    output_dir: Path,
    current_lineage: dict[str, str],
) -> dict[str, Any]:
    cached = cached_month(output_dir, month, current_lineage)
    if cached is not None:
        return cached

    has_response = fetch_has_inventory(month, config)
    has = parse_has_inventory(has_response.payload, month)
    online_files: list[dict[str, Any]] = []
    aws_indices: list[dict[str, Any]] = []
    aws_listing_records: list[dict[str, Any]] = []
    catalog_records: list[dict[str, Any]] = []

    for source_root in config["source"]["thredds_roots"]:
        name = str(source_root["name"])
        if month not in root_months[name]:
            continue
        month_url = (
            f"{str(source_root['catalog_base_url']).rstrip('/')}/"
            f"{month}/catalog.xml"
        )
        month_response = fetch_get(config, month_url)
        days = parse_month_catalog(month_response.payload, month_url)
        catalog_records.append(
            {
                "kind": "month",
                "root": name,
                "url": month_url,
                "accessed_at_utc": month_response.accessed_at_utc,
                "payload_sha256": month_response.payload_sha256,
                "day_count": len(days),
            }
        )

        def load_day(day_url: tuple[str, str]) -> tuple[
            Fetched, str, list[dict[str, Any]]
        ]:
            day, url = day_url
            response = fetch_get(config, url)
            rows = parse_day_catalog(
                response.payload,
                day,
                name,
                str(source_root["file_server_base_url"]),
                url,
                response.payload_sha256,
            )
            return response, day, rows

        workers = int(config["network"]["day_catalog_workers"])
        with ThreadPoolExecutor(max_workers=workers) as executor:
            futures = {
                executor.submit(load_day, item): item for item in days
            }
            for future in as_completed(futures):
                response, day, rows = future.result()
                online_files.extend(rows)
                catalog_records.append(
                    {
                        "kind": "day",
                        "root": name,
                        "day": day,
                        "url": response.url,
                        "accessed_at_utc": response.accessed_at_utc,
                        "payload_sha256": response.payload_sha256,
                        "file_count": len(rows),
                    }
                )

    month_start = datetime.strptime(f"{month}01", "%Y%m%d").replace(
        tzinfo=timezone.utc
    )
    final_day = calendar.monthrange(
        month_start.year, month_start.month
    )[1]
    aws_first_day = datetime.strptime(
        str(config["source"]["aws"]["first_day"]), "%Y%m%d"
    ).replace(tzinfo=timezone.utc)
    aws_cycles = [
        day.replace(hour=hour)
        for day in (
            month_start + timedelta(days=offset)
            for offset in range(final_day)
        )
        if day >= aws_first_day
        for hour in range(24)
    ]
    workers = int(config["network"]["aws_day_workers"])
    with ThreadPoolExecutor(max_workers=workers) as executor:
        futures = {
            executor.submit(fetch_aws_cycle, cycle, config): cycle
            for cycle in aws_cycles
        }
        for future in as_completed(futures):
            cycle = futures[future]
            rows, pages = future.result()
            aws_indices.extend(rows)
            aws_listing_records.append(
                {
                    "cycle_utc": quality.iso_utc(cycle),
                    "page_count": len(pages),
                    "matching_index_count": len(rows),
                    "pages": pages,
                }
            )

    by_file_identity: dict[tuple[str, int], dict[str, Any]] = {}
    for row in online_files:
        key = (row["cycle_utc"], row["forecast_hour"])
        existing = by_file_identity.get(key)
        if existing is not None and (
            existing["file_name"] != row["file_name"]
            or existing.get("catalog_data_size_value")
            != row.get("catalog_data_size_value")
            or existing.get("catalog_data_size_units")
            != row.get("catalog_data_size_units")
        ):
            raise InventoryFailure(
                f"conflicting THREDDS entries for {key}"
            )
        by_file_identity.setdefault(key, row)

    online_by_cycle: dict[str, list[dict[str, Any]]] = {}
    for row in by_file_identity.values():
        online_by_cycle.setdefault(row["cycle_utc"], []).append(row)
    aws_by_cycle: dict[str, list[dict[str, Any]]] = {}
    for row in aws_indices:
        aws_by_cycle.setdefault(row["cycle_utc"], []).append(row)

    start = month_start
    end = start.replace(day=final_day, hour=23)
    expected_cycles = {
        quality.iso_utc(value) for value in cycle_values(start, end)
    }
    has_by_cycle = {
        row["cycle_utc"]: row for row in has["cycles"]
    }

    cycle_plan: list[dict[str, Any]] = []
    for cycle in sorted(expected_cycles):
        bundle = has_by_cycle.get(cycle)
        cycle_dt = parse_utc(cycle)
        expected_leads = set(expected_forecast_hours(config, cycle_dt))
        files = sorted(
            online_by_cycle.get(cycle, []),
            key=lambda row: row["forecast_hour"],
        )
        leads = [row["forecast_hour"] for row in files]
        exact_online = set(leads) == expected_leads
        indices = sorted(
            aws_by_cycle.get(cycle, []),
            key=lambda row: row["forecast_hour"],
        )
        aws_leads = [row["forecast_hour"] for row in indices]
        exact_aws = set(aws_leads) == expected_leads
        if exact_aws:
            route = "aws_text_index_range"
            reason = "exact_expected_index_lead_set_on_aws"
        elif exact_online:
            route = "thredds_ncss"
            reason = "exact_expected_lead_set_online"
        elif bundle is not None:
            route = "has_tape_tar"
            reason = "online_lead_set_incomplete_or_absent"
        else:
            route = "source_gap"
            reason = "cycle_absent_from_aws_thredds_and_has"
        cycle_plan.append(
            {
                **(bundle or {}),
                "cycle_utc": cycle,
                "has_bundle_status": (
                    "listed" if bundle is not None else "not_listed"
                ),
                "expected_forecast_hours": sorted(expected_leads),
                "online_forecast_hours": leads,
                "online_file_count": len(files),
                "online_complete": exact_online,
                "aws_forecast_hours": aws_leads,
                "aws_index_count": len(indices),
                "aws_complete": exact_aws,
                "aws_indices": indices if exact_aws else [],
                "acquisition_route": route,
                "route_reason": reason,
            }
        )

    has_cycles = {row["cycle_utc"] for row in has["cycles"]}
    has_missing_cycles = sorted(expected_cycles - has_cycles)
    source_gap_cycles = [
        row["cycle_utc"]
        for row in cycle_plan
        if row["acquisition_route"] == "source_gap"
    ]

    value = {
        "schema_version": SCHEMA_VERSION,
        "collection_id": config["collection_id"],
        "month": month,
        "generated_at_utc": quality.iso_utc(quality.utc_now()),
        "lineage": current_lineage,
        "has_inventory": {
            "source_url": has_response.url,
            "accessed_at_utc": has_response.accessed_at_utc,
            "payload_sha256": has_response.payload_sha256,
            "reported_file_count": has["reported_file_count"],
            "reported_bytes": has["reported_bytes"],
            "forecast_file_count": has["forecast_file_count"],
            "forecast_bytes": has["forecast_bytes"],
            "excluded_nonforecast_file_count": has[
                "excluded_nonforecast_file_count"
            ],
            "excluded_nonforecast_bytes": has[
                "excluded_nonforecast_bytes"
            ],
            "excluded_nonforecast_options": has[
                "excluded_nonforecast_options"
            ],
            "inventory_only": True,
        },
        "catalog_records": sorted(
            catalog_records,
            key=lambda row: (
                row["root"],
                row["kind"],
                row.get("day", ""),
            ),
        ),
        "online_files": sorted(
            by_file_identity.values(),
            key=lambda row: (row["cycle_utc"], row["forecast_hour"]),
        ),
        "aws_listing_records": sorted(
            aws_listing_records, key=lambda row: row["cycle_utc"]
        ),
        "cycle_plan": sorted(
            cycle_plan, key=lambda row: row["cycle_utc"]
        ),
        "expected_cycle_count": len(expected_cycles),
        "has_cycle_count": len(has_cycles),
        "has_missing_cycle_count": len(has_missing_cycles),
        "has_missing_cycles_utc": has_missing_cycles,
        "source_gap_cycle_count": len(source_gap_cycles),
        "source_gap_cycles_utc": source_gap_cycles,
    }
    write_gzip_json(
        output_dir / "months" / f"{month}.json.gz", value
    )
    return value


def summary(
    config: dict[str, Any],
    values: Iterable[dict[str, Any]],
    current_lineage: dict[str, str],
) -> dict[str, Any]:
    months = list(values)
    cycle_plan = [
        row for month in months for row in month["cycle_plan"]
    ]
    has_missing = [
        cycle
        for month in months
        for cycle in month["has_missing_cycles_utc"]
    ]
    source_gaps = [
        cycle
        for month in months
        for cycle in month["source_gap_cycles_utc"]
    ]
    online = [
        row for row in cycle_plan if row["acquisition_route"] == "thredds_ncss"
    ]
    aws = [
        row
        for row in cycle_plan
        if row["acquisition_route"] == "aws_text_index_range"
    ]
    tape = [
        row for row in cycle_plan if row["acquisition_route"] == "has_tape_tar"
    ]
    status = "complete" if not source_gaps else "complete_with_source_gaps"
    return {
        "schema_version": SCHEMA_VERSION,
        "collection_id": config["collection_id"],
        "generated_at_utc": quality.iso_utc(quality.utc_now()),
        "lineage": current_lineage,
        "status": status,
        "history_start_utc": config["history_start_utc"],
        "history_end_utc": config["history_end_utc"],
        "month_count": len(months),
        "expected_cycle_count": sum(
            month["expected_cycle_count"] for month in months
        ),
        "routed_cycle_count": len(cycle_plan) - len(source_gaps),
        "has_cycle_count": sum(
            month["has_cycle_count"] for month in months
        ),
        "has_missing_cycle_count": len(has_missing),
        "has_missing_cycles_utc": sorted(has_missing),
        "source_gap_cycle_count": len(source_gaps),
        "source_gap_cycles_utc": sorted(source_gaps),
        "aws_range_cycle_count": len(aws),
        "thredds_complete_cycle_count": len(online),
        "online_complete_cycle_count": len(aws) + len(online),
        "tape_required_cycle_count": len(tape),
        "all_has_bundle_bytes": sum(
            row.get("bundle_bytes", 0) for row in cycle_plan
        ),
        "tape_required_bundle_bytes": sum(
            row["bundle_bytes"] for row in tape
        ),
        "excluded_nonforecast_file_count": sum(
            month["has_inventory"]["excluded_nonforecast_file_count"]
            for month in months
        ),
        "excluded_nonforecast_bytes": sum(
            month["has_inventory"]["excluded_nonforecast_bytes"]
            for month in months
        ),
        "forecast_lead_policy": config["forecast_lead_policy"],
        "analysis_substitution_used": False,
        "orders_submitted": False,
    }


def validate_config(config: dict[str, Any]) -> None:
    quality.validate_config_missing_tokens(config)
    start = parse_utc(config["history_start_utc"])
    end = parse_utc(config["history_end_utc"])
    if start.hour != 0 or end.hour != 23:
        raise ValueError("RAP inventory must use whole UTC days")
    policy = config["forecast_lead_policy"]
    if policy["standard_max_forecast_hour"] != 21:
        raise ValueError("RAP standard forecast maximum must be 21")
    if policy["extended_cycle_hours_utc"] != [3, 9, 15, 21]:
        raise ValueError("unexpected RAP extended cycle hours")
    transitions = policy["extended_max_forecast_hour_transitions"]
    expected_transitions = [
        ("2018-07-11T12:00:00Z", 39),
        ("2020-12-02T12:00:00Z", 51),
    ]
    if [
        (row["effective_cycle_utc"], row["max_forecast_hour"])
        for row in transitions
    ] != expected_transitions:
        raise ValueError("unexpected RAP forecast-hour transitions")
    if config["source"].get("has_inventory_only") is not True:
        raise ValueError("HAS inventory-only lock must be true")
    if config["source"].get("has_inventory_email") != "test@example.com":
        raise ValueError("HAS inventory must use the non-personal placeholder")
    names = [
        value["name"] for value in config["source"]["thredds_roots"]
    ]
    if names != ["model-rap130-old", "model-rap130"]:
        raise ValueError("unexpected RAP THREDDS roots")
    aws = config["source"]["aws"]
    if aws.get("first_day") != "20210222":
        raise ValueError("unexpected RAP AWS first day")
    if aws.get("product") != "awp130pgrb":
        raise ValueError("unexpected RAP AWS product")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--month", help="Inventory one YYYYMM month")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    config = quality.load_json(args.config)
    validate_config(config)
    current_lineage = lineage(config)
    output_dir = args.output_dir.resolve()
    output_dir.mkdir(parents=True, exist_ok=True)

    root_months: dict[str, set[str]] = {}
    root_records: list[dict[str, Any]] = []
    for source_root in config["source"]["thredds_roots"]:
        url = (
            f"{str(source_root['catalog_base_url']).rstrip('/')}/"
            "catalog.xml"
        )
        response = fetch_get(config, url)
        months = parse_root_catalog(response.payload)
        root_months[str(source_root["name"])] = months
        root_records.append(
            {
                "root": source_root["name"],
                "url": url,
                "accessed_at_utc": response.accessed_at_utc,
                "payload_sha256": response.payload_sha256,
                "listed_months": sorted(months),
            }
        )

    start = parse_utc(config["history_start_utc"])
    end = parse_utc(config["history_end_utc"])
    months = month_values(start, end)
    if args.month:
        if args.month not in months:
            raise ValueError("--month is outside configured history")
        months = [args.month]

    values: list[dict[str, Any]] = []
    for position, month in enumerate(months, start=1):
        value = inventory_month(
            month,
            config,
            root_months,
            output_dir,
            current_lineage,
        )
        values.append(value)
        online = sum(
            row["online_complete"] for row in value["cycle_plan"]
        )
        print(
            f"{position}/{len(months)} {month}: "
            f"HAS={value['has_cycle_count']}/"
            f"{value['expected_cycle_count']} online={online}",
            flush=True,
        )

    manifest = summary(config, values, current_lineage)
    manifest["root_catalogs"] = root_records
    quality.atomic_write_json(output_dir / "summary.json", manifest)
    print(json.dumps(manifest, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
