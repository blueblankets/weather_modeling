#!/usr/bin/env python3
"""Audit HRRR HPBL index presence for a bounded, key-only V5 panel schedule.

The script fetches only small NOAA .idx metadata files. It does not download
GRIB payloads, read labels, or inspect market data. Its floor-hour/f01 mapping
is for source coverage and storage estimation, not a frozen feature rule.
"""

from __future__ import annotations

import argparse
import concurrent.futures
import datetime as dt
import hashlib
import json
import statistics
import time
from collections import Counter, defaultdict
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

import pandas as pd


ROOT = Path(__file__).resolve().parents[2]
AUDIT_PATH = ROOT / "reports/research/hrrr_pblh_mixing_feasibility_v1/PANEL_KEYS_AUDIT.json"
HPBL_MARKER = b"HPBL:surface:1 hour fcst"
USER_AGENT = "Researcher3-HRRR-PBLH-source-feasibility/1.0"


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def make_schedule(source_root: Path, panel_audit: dict) -> list[dict]:
    key_columns = panel_audit["key_projection"]
    groups: dict[dt.datetime, dict[str, object]] = {}
    stations = panel_audit["source_manifests"]["stations"]

    for station, metadata in stations.items():
        panel_path = source_root / metadata["panel_path"]
        actual_hash = sha256(panel_path)
        if actual_hash != metadata["panel_sha256"]:
            raise ValueError(f"{station} panel hash mismatch: {actual_hash}")

        # Column projection is intentional: panel label/feature columns are
        # excluded from the data frame and are not used by this audit.
        keys = pd.read_csv(
            panel_path,
            usecols=key_columns,
            dtype=str,
            keep_default_na=False,
        ).drop_duplicates(key_columns)
        if set(keys["station"]) != {station}:
            raise ValueError(f"{station} panel contains an unexpected station")

        decision_utc = pd.to_datetime(
            keys["decision_time_utc"], utc=True, errors="raise"
        )
        valid_hours = decision_utc.dt.floor("h")
        keys = keys.assign(_valid_hour=valid_hours)
        for valid_hour, block in keys.groupby("_valid_hour", sort=True):
            hour = valid_hour.to_pydatetime()
            slot = groups.setdefault(
                hour,
                {
                    "valid_time_utc": hour.isoformat().replace("+00:00", "Z"),
                    "decision_key_count": 0,
                    "station_dates": set(),
                },
            )
            slot["decision_key_count"] += len(block)
            slot["station_dates"].update(
                (str(row.station), str(row.event_local_date))
                for row in block[["station", "event_local_date"]]
                .drop_duplicates()
                .itertuples(index=False)
            )

    if sum(int(item["decision_key_count"]) for item in groups.values()) != int(
        panel_audit["panel_schedule"]["unique_decision_keys"]
    ):
        raise ValueError("Key projection count does not match PANEL_KEYS_AUDIT.json")

    records = []
    for valid_hour in sorted(groups):
        cycle = valid_hour - dt.timedelta(hours=1)
        day = cycle.strftime("%Y%m%d")
        hour = cycle.strftime("%H")
        basename = f"hrrr.t{hour}z.wrfsfcf01.grib2"
        index_url = (
            "https://noaa-hrrr-bdp-pds.s3.amazonaws.com/"
            f"hrrr.{day}/conus/{basename}.idx"
        )
        slot = groups[valid_hour]
        records.append(
            {
                "cycle_utc": cycle.strftime("%Y-%m-%dT%H:00:00Z"),
                "valid_time_utc": slot["valid_time_utc"],
                "index_url": index_url,
                "decision_key_count": int(slot["decision_key_count"]),
                "affected_station_date_groups": sorted(
                    f"{station}|{event_date}"
                    for station, event_date in slot["station_dates"]
                ),
            }
        )
    if len(records) != int(
        panel_audit["storage_scenario_only"]["unique_utc_hour_records"]
    ):
        raise ValueError("Unique UTC-hour count does not match PANEL_KEYS_AUDIT.json")
    return records


def fetch_index(record: dict) -> dict:
    request = Request(record["index_url"], headers={"User-Agent": USER_AGENT})
    last_error = None
    for attempt in range(4):
        retrieved_at = dt.datetime.now(dt.timezone.utc).isoformat()
        try:
            with urlopen(request, timeout=25) as response:
                body = response.read()
                status = response.status
            result = {
                **record,
                "http_status": status,
                "retrieved_at_utc": retrieved_at,
                "index_sha256": hashlib.sha256(body).hexdigest(),
            }
            lines = body.splitlines()
            matches = [i for i, line in enumerate(lines) if HPBL_MARKER in line]
            if len(matches) != 1:
                result["status"] = "hpbl_missing" if not matches else "duplicate_hpbl_index_lines"
                result["hpbl_index_line"] = None
                result["range_start"] = None
                result["range_end_inclusive"] = None
                result["range_bytes"] = None
                return result
            position = matches[0]
            fields = lines[position].split(b":")
            expected_cycle = dt.datetime.strptime(
                record["cycle_utc"], "%Y-%m-%dT%H:00:00Z"
            ).strftime("%Y%m%d%H")
            if fields[2] != b"d=" + expected_cycle.encode("ascii") or fields[5] != b"1 hour fcst":
                result["status"] = "cycle_semantics_mismatch"
                result["hpbl_index_line"] = lines[position].decode("utf-8", "replace")
                result["range_start"] = None
                result["range_end_inclusive"] = None
                result["range_bytes"] = None
                return result
            if position + 1 >= len(lines):
                result["status"] = "missing_next_index_offset"
                result["hpbl_index_line"] = lines[position].decode("utf-8", "replace")
                result["range_start"] = None
                result["range_end_inclusive"] = None
                result["range_bytes"] = None
                return result
            start = int(fields[1])
            next_start = int(lines[position + 1].split(b":")[1])
            if next_start <= start:
                raise ValueError("Non-increasing index offsets")
            result["status"] = "hpbl_present"
            result["hpbl_index_line"] = lines[position].decode("utf-8", "replace")
            result["range_start"] = start
            result["range_end_inclusive"] = next_start - 1
            result["range_bytes"] = next_start - start
            return result
        except HTTPError as error:
            last_error = f"HTTP {error.code}"
            if error.code not in (408, 429, 500, 502, 503, 504):
                error.close()
                return {
                    **record,
                    "http_status": error.code,
                    "retrieved_at_utc": retrieved_at,
                    "status": "index_missing" if error.code == 404 else "http_error",
                    "error": last_error,
                    "index_sha256": None,
                    "hpbl_index_line": None,
                    "range_start": None,
                    "range_end_inclusive": None,
                    "range_bytes": None,
                }
        except (URLError, TimeoutError, ValueError) as error:
            last_error = f"{type(error).__name__}: {error}"
        if attempt < 3:
            time.sleep(0.5 * (2**attempt))
    return {
        **record,
        "http_status": None,
        "retrieved_at_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
        "status": "request_error",
        "error": last_error,
        "index_sha256": None,
        "hpbl_index_line": None,
        "range_start": None,
        "range_end_inclusive": None,
        "range_bytes": None,
    }


def summarize(records: list[dict]) -> dict:
    statuses = Counter(item["status"] for item in records)
    good_sizes = [int(item["range_bytes"]) for item in records if item["status"] == "hpbl_present"]
    missing_station_dates = set()
    missing_decision_keys = 0
    by_month: dict[str, Counter] = defaultdict(Counter)
    for item in records:
        month = item["cycle_utc"][:7]
        by_month[month][item["status"]] += 1
        if item["status"] != "hpbl_present":
            missing_station_dates.update(item["affected_station_date_groups"])
            missing_decision_keys += int(item["decision_key_count"])
    return {
        "record_count": len(records),
        "status_counts": dict(sorted(statuses.items())),
        "records_with_hpbl": statuses["hpbl_present"],
        "affected_decision_key_count_if_missing_record_is_unusable": missing_decision_keys,
        "affected_station_date_group_count_if_missing_record_is_unusable": len(missing_station_dates),
        "exact_hpbl_range_bytes": {
            "sum": sum(good_sizes),
            "min": min(good_sizes) if good_sizes else None,
            "median": statistics.median(good_sizes) if good_sizes else None,
            "max": max(good_sizes) if good_sizes else None,
        },
        "by_cycle_month": {
            month: dict(sorted(counts.items())) for month, counts in sorted(by_month.items())
        },
        "retrieval_timestamps_are_not_first_availability": True,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--source-root",
        type=Path,
        required=True,
        help="Checkout containing the hash-bound data/processed panel files.",
    )
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--workers", type=int, default=12)
    args = parser.parse_args()
    if not 1 <= args.workers <= 24:
        parser.error("--workers must be between 1 and 24")

    panel_audit = json.loads(AUDIT_PATH.read_text(encoding="utf-8"))
    schedule = make_schedule(args.source_root.resolve(), panel_audit)
    scan_started = dt.datetime.now(dt.timezone.utc).isoformat()
    print(f"Prepared {len(schedule)} unique index requests from key-only inputs.", flush=True)

    results = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=args.workers) as executor:
        futures = [executor.submit(fetch_index, record) for record in schedule]
        for completed, future in enumerate(concurrent.futures.as_completed(futures), start=1):
            results.append(future.result())
            if completed % 250 == 0 or completed == len(futures):
                print(f"Fetched index metadata {completed}/{len(futures)}", flush=True)

    results.sort(key=lambda item: item["valid_time_utc"])
    output = {
        "audit_id": "hrrr_pblh_mixing_feasibility_v1_index_coverage_v1",
        "source": "NOAA public HRRR S3 .idx metadata only",
        "panel_keys_audit_sha256": sha256(AUDIT_PATH),
        "method": "For each unique V5-panel UTC hour, inspect the f01 forecast from the cycle one hour earlier for the HPBL surface field index entry and byte offsets. No GRIB payload or labels are fetched.",
        "mapping_is_storage_screen_not_frozen_feature_rule": True,
        "retrieval_started_at_utc": scan_started,
        "summary": summarize(results),
        "records": results,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    temp_path = args.output.with_suffix(args.output.suffix + ".tmp")
    temp_path.write_text(json.dumps(output, indent=2) + "\n", encoding="utf-8")
    temp_path.replace(args.output)
    print(json.dumps(output["summary"], indent=2), flush=True)
    print(f"Wrote {args.output}", flush=True)


if __name__ == "__main__":
    main()
