#!/usr/bin/env python3
"""Audit archived NDFD MaxT listing coverage without downloading GRIB files.

This records presence of the selected WMO object keys in paginated public S3
list responses. S3 LastModified is intentionally ignored and is not an
availability timestamp. The result is a source-inventory snapshot, not a
point-in-time forecast archive or a model evaluation.
"""

from __future__ import annotations

import argparse
import concurrent.futures
import hashlib
import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import date, datetime, timedelta, timezone
from pathlib import Path, PurePosixPath
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
DERIVED_ROOT = (ROOT / "data" / "derived" / "ndfd_edited_maxt_c1b_v1").resolve()
BUCKET = "noaa-ndfd-pds"
REGION = "us-east-1"
ELEMENT_PREFIX = "wmo/maxt/"
TARGET_PREFIX = "YGUZ98_KWBN_"
KEY_RE = re.compile(r"^YGUZ98_KWBN_(\d{12})(.*)$")
NS = {"s3": "http://s3.amazonaws.com/doc/2006-03-01/"}
LIST_URL = f"https://{BUCKET}.s3.{REGION}.amazonaws.com/"


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def month_starts(start: date, end: date) -> list[tuple[int, int]]:
    result: list[tuple[int, int]] = []
    year, month = start.year, start.month
    while (year, month) <= (end.year, end.month):
        result.append((year, month))
        if month == 12:
            year, month = year + 1, 1
        else:
            month += 1
    return result


def fetch_page(prefix: str, token: str | None) -> tuple[bytes, int]:
    query: list[tuple[str, str]] = [
        ("list-type", "2"),
        ("prefix", prefix),
        ("max-keys", "1000"),
    ]
    if token:
        query.append(("continuation-token", token))
    url = LIST_URL + "?" + urllib.parse.urlencode(query)
    request = urllib.request.Request(url, headers={"User-Agent": "weather-markets-ndfd-archive-audit/1.0"})
    for attempt in range(4):
        try:
            with urllib.request.urlopen(request, timeout=45) as response:
                body = response.read()
                if response.status != 200:
                    raise RuntimeError(f"S3 listing returned HTTP {response.status} for {prefix}")
                return body, response.status
        except urllib.error.HTTPError as exc:
            if exc.code not in {429, 500, 502, 503, 504} or attempt == 3:
                raise RuntimeError(f"S3 listing failed with HTTP {exc.code} for {prefix}") from exc
        except (TimeoutError, urllib.error.URLError) as exc:
            if attempt == 3:
                raise RuntimeError(f"S3 listing failed for {prefix}: {type(exc).__name__}") from exc
        time.sleep(2**attempt)
    raise AssertionError("unreachable retry loop")


def scan_month(year: int, month: int, start: date, end: date) -> dict[str, Any]:
    month_prefix = f"{ELEMENT_PREFIX}{year:04d}/{month:02d}/"
    token: str | None = None
    page_rows: list[dict[str, Any]] = []
    total_element_objects = 0
    total_element_bytes = 0
    total_prefix_objects = 0
    total_prefix_bytes = 0
    total_forecast_objects = 0
    total_forecast_bytes = 0
    total_auxiliary_objects = 0
    total_auxiliary_bytes = 0
    total_other_suffix_objects = 0
    other_suffix_counts: dict[str, int] = {}
    malformed_prefix_names: list[str] = []
    folder_issue_date_mismatches: list[dict[str, str]] = []
    daily: dict[str, dict[str, Any]] = {}
    seen_keys: set[str] = set()

    while True:
        body, status = fetch_page(month_prefix, token)
        root = ET.fromstring(body)
        if root.tag != f"{{{NS['s3']}}}ListBucketResult":
            error_code = root.findtext("s3:Code", default="unknown", namespaces=NS)
            raise RuntimeError(f"unexpected S3 response for {month_prefix}: {error_code}")

        contents = root.findall("s3:Contents", NS)
        page_keys: list[str] = []
        prefix_page_keys: list[str] = []
        forecast_page_keys: list[str] = []
        auxiliary_page_keys: list[str] = []
        other_page_suffixes: dict[str, int] = {}
        malformed_page_names = 0
        for item in contents:
            key = item.findtext("s3:Key", default="", namespaces=NS)
            size_text = item.findtext("s3:Size", default="", namespaces=NS)
            if not key or not size_text.isdigit():
                raise RuntimeError(f"malformed S3 listing item in {month_prefix}")
            if key in seen_keys:
                raise RuntimeError(f"duplicate key returned across S3 pages: {key}")
            seen_keys.add(key)
            size = int(size_text)
            page_keys.append(key)
            total_element_objects += 1
            total_element_bytes += size

            if not key.rsplit("/", 1)[-1].startswith(TARGET_PREFIX):
                continue
            filename = key.rsplit("/", 1)[-1]
            match = KEY_RE.fullmatch(filename)
            total_prefix_objects += 1
            total_prefix_bytes += size
            prefix_page_keys.append(key)
            parts = PurePosixPath(key).parts
            if not match or len(parts) != 6:
                malformed_page_names += 1
                if len(malformed_prefix_names) < 50:
                    malformed_prefix_names.append(key)
                continue
            folder_date = date(int(parts[2]), int(parts[3]), int(parts[4]))
            issue = datetime.strptime(match.group(1), "%Y%m%d%H%M").replace(tzinfo=timezone.utc)
            if start <= issue.date() <= end and issue.date() != folder_date and len(folder_issue_date_mismatches) < 100:
                folder_issue_date_mismatches.append({
                    "key": key,
                    "folder_date_utc": folder_date.isoformat(),
                    "embedded_issue_date_utc": issue.date().isoformat(),
                })
            suffix = match.group(2)
            is_forecast = suffix == ""
            is_auxiliary = suffix.lower() == ".aux.xml"
            if is_forecast:
                total_forecast_objects += 1
                total_forecast_bytes += size
                forecast_page_keys.append(key)
            elif is_auxiliary:
                total_auxiliary_objects += 1
                total_auxiliary_bytes += size
                auxiliary_page_keys.append(key)
            else:
                total_other_suffix_objects += 1
                other_suffix_counts[suffix] = other_suffix_counts.get(suffix, 0) + 1
                other_page_suffixes[suffix] = other_page_suffixes.get(suffix, 0) + 1
            if start <= folder_date <= end:
                day_key = folder_date.isoformat()
                row = daily.setdefault(day_key, {
                    "object_count": 0,
                    "bytes": 0,
                    "auxiliary_object_count": 0,
                    "auxiliary_bytes": 0,
                    "other_suffix_object_count": 0,
                    "archive_folder_date_mismatch_count": 0,
                    "issue_times_utc": [],
                })
                if issue.date() != folder_date:
                    row["archive_folder_date_mismatch_count"] += 1
                if is_forecast:
                    row["object_count"] += 1
                    row["bytes"] += size
                    row["issue_times_utc"].append(issue.strftime("%Y-%m-%dT%H:%MZ"))
                elif is_auxiliary:
                    row["auxiliary_object_count"] += 1
                    row["auxiliary_bytes"] += size
                else:
                    row["other_suffix_object_count"] += 1

        page_rows.append({
            "page": len(page_rows) + 1,
            "http_status": status,
            "response_sha256": hashlib.sha256(body).hexdigest(),
            "returned_key_count": len(page_keys),
            "first_key": page_keys[0] if page_keys else None,
            "last_key": page_keys[-1] if page_keys else None,
            "matching_prefix_key_count": len(prefix_page_keys),
            "exact_forecast_key_count": len(forecast_page_keys),
            "auxiliary_xml_key_count": len(auxiliary_page_keys),
            "other_suffix_counts": other_page_suffixes,
            "malformed_prefix_name_count": malformed_page_names,
        })

        truncated = root.findtext("s3:IsTruncated", default="false", namespaces=NS).lower() == "true"
        if not truncated:
            break
        next_token = root.findtext("s3:NextContinuationToken", default="", namespaces=NS)
        if not next_token or next_token == token:
            raise RuntimeError(f"missing or repeated continuation token for {month_prefix}")
        token = next_token
        time.sleep(0.1)

    return {
        "month": f"{year:04d}-{month:02d}",
        "listing_prefix": month_prefix,
        "page_count": len(page_rows),
        "element_object_count": total_element_objects,
        "element_bytes": total_element_bytes,
        "matching_prefix_object_count": total_prefix_objects,
        "matching_prefix_bytes": total_prefix_bytes,
        "exact_forecast_object_count": total_forecast_objects,
        "exact_forecast_bytes": total_forecast_bytes,
        "auxiliary_xml_object_count": total_auxiliary_objects,
        "auxiliary_xml_bytes": total_auxiliary_bytes,
        "other_suffix_object_count": total_other_suffix_objects,
        "other_suffix_counts": other_suffix_counts,
        "malformed_prefix_name_count": sum(row["malformed_prefix_name_count"] for row in page_rows),
        "archive_folder_issue_date_mismatch_count": sum(
            int(row["archive_folder_date_mismatch_count"]) for row in daily.values()
        ),
        "folder_issue_date_mismatch_examples": folder_issue_date_mismatches,
        "page_evidence": page_rows,
        "daily_target_keys_in_requested_range": daily,
    }


def parse_date(value: str) -> date:
    try:
        return date.fromisoformat(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"expected YYYY-MM-DD: {value}") from exc


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--start", type=parse_date, default=date(2020, 4, 16))
    parser.add_argument("--end", type=parse_date, default=date(2026, 6, 30))
    parser.add_argument("--output", type=Path, default=DERIVED_ROOT / "archive_key_coverage_asof_20261029.json")
    parser.add_argument("--workers", type=int, default=4)
    args = parser.parse_args()
    if args.start > args.end:
        parser.error("--start must be on or before --end")
    if args.workers < 1 or args.workers > 8:
        parser.error("--workers must be from 1 through 8")

    output = args.output.resolve()
    try:
        output.relative_to(DERIVED_ROOT)
    except ValueError:
        parser.error(f"output must remain under {DERIVED_ROOT}")

    # A late UTC issue can be filed under the next archive folder date.
    listing_end = args.end + timedelta(days=1)
    months = month_starts(args.start, listing_end)
    started = utc_now()
    results_by_month: dict[tuple[int, int], dict[str, Any]] = {}
    with concurrent.futures.ThreadPoolExecutor(max_workers=args.workers) as pool:
        futures = {
            pool.submit(scan_month, year, month, args.start, args.end): (year, month)
            for year, month in months
        }
        for future in concurrent.futures.as_completed(futures):
            results_by_month[futures[future]] = future.result()

    daily_counts = {
        (args.start + timedelta(days=offset)).isoformat(): {
            "object_count": 0,
            "bytes": 0,
            "auxiliary_object_count": 0,
            "auxiliary_bytes": 0,
            "other_suffix_object_count": 0,
            "archive_folder_date_mismatch_count": 0,
            "issue_times_utc": [],
        }
        for offset in range((args.end - args.start).days + 1)
    }
    for month_result in results_by_month.values():
        for day_key, row in month_result["daily_target_keys_in_requested_range"].items():
            if day_key not in daily_counts:
                raise RuntimeError(f"listing returned a date outside the requested range: {day_key}")
            daily_counts[day_key] = row
    days = []
    for day_key, row in sorted(daily_counts.items()):
        row["issue_times_utc"].sort()
        row["first_issue_utc"] = row["issue_times_utc"][0] if row["issue_times_utc"] else None
        row["last_issue_utc"] = row["issue_times_utc"][-1] if row["issue_times_utc"] else None
        row.pop("issue_times_utc")
        days.append({"embedded_issue_date_utc": day_key, **row})

    covered = [row for row in days if row["object_count"] > 0]
    months_out = []
    for key in months:
        row = results_by_month[key]
        row.pop("daily_target_keys_in_requested_range")
        months_out.append(row)
    finished = utc_now()
    report = {
        "schema_version": 1,
        "source": {
            "bucket": BUCKET,
            "region": REGION,
            "listing_prefix": ELEMENT_PREFIX,
            "selected_key_prefix": TARGET_PREFIX,
            "method": "Paginated S3 ListObjectsV2 metadata only; no forecast objects downloaded.",
            "availability_rule": "S3 LastModified is ignored and is not treated as source first-availability evidence.",
        },
        "requested_embedded_issue_date_range_utc": {"start_inclusive": args.start.isoformat(), "end_inclusive": args.end.isoformat()},
        "date_coverage_basis": "Embedded 12-digit key timestamp interpreted as issue time; the sample WMO header match was independently verified, while historical headers are not decoded by this listing-only audit. Archive folder date is retained only to measure folder/issue date offsets.",
        "listing_folder_months": [row["month"] for row in months_out],
        "snapshot_started_utc": started,
        "snapshot_finished_utc": finished,
        "snapshot_is_atomic": False,
        "summary": {
            "requested_issue_dates": len(days),
            "issue_dates_with_exact_key": len(covered),
            "issue_dates_without_exact_key": len(days) - len(covered),
            "selected_object_count": sum(row["object_count"] for row in days),
            "selected_object_bytes": sum(row["bytes"] for row in days),
            "auxiliary_xml_object_count": sum(row["auxiliary_object_count"] for row in days),
            "other_suffix_object_count": sum(row["other_suffix_object_count"] for row in days),
            "archive_folder_date_mismatch_object_count": sum(row["archive_folder_date_mismatch_count"] for row in days),
            "malformed_prefix_name_count": sum(row["malformed_prefix_name_count"] for row in months_out),
            "min_objects_on_covered_date": min((row["object_count"] for row in covered), default=0),
            "max_objects_on_covered_date": max((row["object_count"] for row in covered), default=0),
            "month_prefixes_scanned": len(months_out),
            "listing_page_count": sum(row["page_count"] for row in months_out),
        },
        "months": months_out,
        "days": days,
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    temporary = output.with_suffix(output.suffix + ".tmp")
    temporary.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    os.replace(temporary, output)
    print(json.dumps({"status": "PASS", "output": str(output), **report["summary"]}, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
