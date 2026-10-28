from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


YEAR = 2026
START_DATE = "2026-02-03"
END_DATE = "2026-06-29"
MAX_WORKERS = 4
BASE_URL = "https://www.ncei.noaa.gov/oa/global-historical-climatology-network/hourly/access/by-year"
IDENTITY_PATH = Path("reports/research/aviation_neighbor_metar_v1/GHCNH_STATION_IDENTITY_AUDIT.json")
PREFLIGHT_PATH = Path("reports/research/aviation_neighbor_metar_v1/GHCNH_2026_PARQUET_PREFLIGHT.json")
MANIFEST_PATH = Path("reports/research/aviation_neighbor_metar_v1/GHCNH_2026_PARQUET_MANIFEST.json")
COVERAGE_PATH = Path("reports/research/aviation_neighbor_metar_v1/GHCNH_DEV_WINDOW_COVERAGE.json")
CACHE_ROOT = Path("data/external/aviation_neighbor_metar_v1/ghcnh/2026")
ELEMENTS = ["temperature", "dew_point_temperature", "wind_direction", "wind_speed"]
USER_AGENT = "CodexResearch/1.0 weather-markets"


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + f".tmp.{os.getpid()}.{time.time_ns()}")
    try:
        temp.write_text(json.dumps(value, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        os.replace(temp, path)
    finally:
        if temp.exists():
            temp.unlink()


def read_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def station_candidates(identity: dict[str, Any]) -> list[dict[str, Any]]:
    by_station: dict[str, dict[str, Any]] = {}
    for match in identity["matches"]:
        if match["status"] == "unmatched_over_2km":
            continue
        exact = match["network_I_exact_id_candidates"]
        candidate = exact[0] if len(exact) == 1 else match["nearest_coordinate_candidates"][0]
        station_id = candidate["station_id"]
        row = by_station.setdefault(
            station_id,
            {
                "station_id": station_id,
                "candidate_name": candidate["name"],
                "graph_ids": [],
                "identity_statuses": [],
            },
        )
        row["graph_ids"].append(match["icao"])
        row["identity_statuses"].append(match["status"])
    return [
        {
            **row,
            "graph_ids": sorted(set(row["graph_ids"])),
            "identity_statuses": sorted(set(row["identity_statuses"])),
        }
        for _, row in sorted(by_station.items())
    ]


def source_url(station_id: str) -> str:
    encoded = urllib.parse.quote(station_id, safe="")
    return f"{BASE_URL}/{YEAR}/parquet/GHCNh_{encoded}_{YEAR}.parquet"


def request_once(url: str, method: str, timeout: float) -> tuple[int, dict[str, str], bytes]:
    request = urllib.request.Request(
        url,
        method=method,
        headers={"User-Agent": USER_AGENT, "Accept": "application/octet-stream"},
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            body = response.read()
            return response.status, {k.lower(): v for k, v in response.headers.items()}, body
    except urllib.error.HTTPError as exc:
        return exc.code, {k.lower(): v for k, v in exc.headers.items()}, exc.read()


def request_with_retries(url: str, method: str, timeout: float) -> tuple[int, dict[str, str], bytes]:
    last_error: Exception | None = None
    for attempt in range(3):
        try:
            status, headers, body = request_once(url, method, timeout)
            if status not in (429, 500, 502, 503, 504) or attempt == 2:
                return status, headers, body
        except (TimeoutError, urllib.error.URLError, OSError) as exc:
            last_error = exc
            if attempt == 2:
                raise
        time.sleep(1.0 * (2**attempt))
    if last_error:
        raise last_error
    raise RuntimeError(f"unreachable retry state for {url}")


def preflight_one(candidate: dict[str, Any], timeout: float) -> dict[str, Any]:
    url = source_url(candidate["station_id"])
    retrieved_at = utc_now()
    try:
        status, headers, _ = request_with_retries(url, "HEAD", timeout)
        length_text = headers.get("content-length")
        return {
            **candidate,
            "url": url,
            "head_status": status,
            "content_type": headers.get("content-type"),
            "content_length_bytes": int(length_text) if length_text and length_text.isdigit() else None,
            "etag": headers.get("etag"),
            "last_modified": headers.get("last-modified"),
            "head_retrieved_at_utc": retrieved_at,
        }
    except Exception as exc:
        return {
            **candidate,
            "url": url,
            "head_status": None,
            "error": f"{type(exc).__name__}: {exc}",
            "head_retrieved_at_utc": retrieved_at,
        }


def run_preflight(root: Path, timeout: float) -> dict[str, Any]:
    identity = read_json(root / IDENTITY_PATH)
    candidates = station_candidates(identity)
    rows: list[dict[str, Any]] = []
    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as pool:
        futures = [pool.submit(preflight_one, row, timeout) for row in candidates]
        for future in as_completed(futures):
            rows.append(future.result())
    rows.sort(key=lambda row: row["station_id"])
    sizes = [row["content_length_bytes"] for row in rows if row["head_status"] == 200 and row["content_length_bytes"] is not None]
    statuses: dict[str, int] = {}
    for row in rows:
        key = str(row["head_status"])
        statuses[key] = statuses.get(key, 0) + 1
    disk = shutil.disk_usage(root)
    return {
        "schema_version": 1,
        "generated_at_utc": utc_now(),
        "scope": {
            "year": YEAR,
            "development_start_date": START_DATE,
            "development_end_date": END_DATE,
            "identity_audit_sha256": sha256_bytes((root / IDENTITY_PATH).read_bytes()),
            "candidate_unique_station_files": len(candidates),
            "max_concurrent_requests": MAX_WORKERS,
            "request_method": "HEAD",
        },
        "storage": {
            "workspace_free_bytes_at_preflight": disk.free,
            "estimated_download_bytes_for_head_200": sum(sizes),
            "estimated_file_count_for_head_200": len(sizes),
        },
        "head_status_counts": statuses,
        "station_files": rows,
        "interpretation": "Availability and size preflight only. HEAD success does not establish observation coverage, source timing, or usable feature coverage.",
    }


def download_one(row: dict[str, Any], root: Path, timeout: float) -> dict[str, Any]:
    if row.get("head_status") != 200:
        return {**row, "download_status": "not_attempted_head_not_200"}
    cache_path = root / CACHE_ROOT / f"GHCNh_{row['station_id']}_{YEAR}.parquet"
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    try:
        status, headers, body = request_with_retries(row["url"], "GET", timeout)
        if status != 200:
            return {**row, "download_status": status, "download_error": body[:200].decode("utf-8", "replace")}
        expected = row.get("content_length_bytes")
        if expected is not None and len(body) != expected:
            return {**row, "download_status": "size_mismatch", "actual_bytes": len(body), "expected_bytes": expected}
        digest = sha256_bytes(body)
        if cache_path.exists():
            existing = cache_path.read_bytes()
            if existing != body:
                return {**row, "download_status": "immutable_cache_conflict", "actual_bytes": len(body)}
        else:
            temp_path = cache_path.with_name(cache_path.name + f".tmp.{os.getpid()}.{time.time_ns()}")
            try:
                with temp_path.open("xb") as stream:
                    stream.write(body)
                    stream.flush()
                    os.fsync(stream.fileno())
                os.replace(temp_path, cache_path)
            finally:
                if temp_path.exists():
                    temp_path.unlink()
        return {
            **row,
            "download_status": "verified",
            "local_path": str(cache_path.relative_to(root)),
            "downloaded_at_utc": utc_now(),
            "bytes": len(body),
            "sha256": digest,
            "get_etag": headers.get("etag"),
            "get_last_modified": headers.get("last-modified"),
        }
    except Exception as exc:
        return {**row, "download_status": "error", "download_error": f"{type(exc).__name__}: {exc}"}


def run_download(root: Path, timeout: float) -> dict[str, Any]:
    preflight = read_json(root / PREFLIGHT_PATH)
    rows: list[dict[str, Any]] = []
    eligible = [row for row in preflight["station_files"] if row.get("head_status") == 200]
    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as pool:
        futures = [pool.submit(download_one, row, root, timeout) for row in eligible]
        for future in as_completed(futures):
            rows.append(future.result())
    rows.sort(key=lambda row: row["station_id"])
    statuses: dict[str, int] = {}
    for row in rows:
        key = str(row["download_status"])
        statuses[key] = statuses.get(key, 0) + 1
    return {
        "schema_version": 1,
        "generated_at_utc": utc_now(),
        "preflight_sha256": sha256_bytes((root / PREFLIGHT_PATH).read_bytes()),
        "download_status_counts": statuses,
        "station_files": rows,
        "raw_storage_path": str((root / CACHE_ROOT).relative_to(root)),
        "raw_data_is_ignored_by_git": True,
    }


def run_coverage_audit(root: Path) -> dict[str, Any]:
    try:
        import pandas as pd
    except ImportError as exc:
        raise RuntimeError("pandas and a Parquet engine are required for the coverage audit") from exc

    manifest = read_json(root / MANIFEST_PATH)
    preflight = read_json(root / PREFLIGHT_PATH)
    identity = read_json(root / IDENTITY_PATH)
    rows = []
    for source in manifest["station_files"]:
        if source.get("download_status") != "verified":
            continue
        path = root / source["local_path"]
        digest = sha256_bytes(path.read_bytes())
        if digest != source["sha256"]:
            raise RuntimeError(f"cached Parquet hash mismatch: {path}")
        frame = pd.read_parquet(path)
        if "DATE" not in frame.columns:
            raise RuntimeError(f"missing DATE column in {path}")
        timestamps = pd.to_datetime(frame["DATE"], errors="coerce")
        mask = timestamps.dt.strftime("%Y-%m-%d").between(START_DATE, END_DATE)
        window = frame.loc[mask].copy()
        element_stats: dict[str, Any] = {}
        exact_icao_sources = {f"ICAO-{graph_id}" for graph_id in source["graph_ids"]}
        for element in ELEMENTS:
            if element not in window.columns:
                element_stats[element] = {"column_present": False, "non_null_rows": 0}
                continue
            present = window[element].notna()
            stat: dict[str, Any] = {
                "column_present": True,
                "non_null_rows": int(present.sum()),
            }
            for suffix, column_suffix in (
                ("quality_code", "Quality_Code"),
                ("measurement_code", "Measurement_Code"),
                ("report_type", "Report_Type"),
                ("source_code", "Source_Code"),
                ("source_station_id", "Source_Station_ID"),
            ):
                column = f"{element}_{column_suffix}"
                if column in window.columns:
                    counts = window.loc[present, column].fillna("<NULL>").astype(str).value_counts().sort_index()
                    stat[f"{suffix}_counts"] = {str(key): int(value) for key, value in counts.items()}
            source_column = f"{element}_Source_Station_ID"
            report_column = f"{element}_Report_Type"
            if source_column in window.columns and report_column in window.columns:
                aviation_mask = (
                    present
                    & window[source_column].isin(exact_icao_sources)
                    & window[report_column].isin(["FM15", "FM16"])
                )
                stat["exact_icao_fm15_fm16_rows"] = int(aviation_mask.sum())
                for suffix, column_suffix in (
                    ("quality_code", "Quality_Code"),
                    ("source_code", "Source_Code"),
                    ("report_type", "Report_Type"),
                ):
                    column = f"{element}_{column_suffix}"
                    counts = window.loc[aviation_mask, column].fillna("<NULL>").astype(str).value_counts().sort_index()
                    stat[f"exact_icao_fm15_fm16_{suffix}_counts"] = {
                        str(key): int(value) for key, value in counts.items()
                    }
                source_column = f"{element}_Source_Station_ID"
                source_code_column = f"{element}_Source_Code"
                quality_code_column = f"{element}_Quality_Code"
                joint_columns = [source_column, source_code_column, report_column, quality_code_column]
                if all(column in window.columns for column in joint_columns):
                    joint = (
                        window.loc[aviation_mask, joint_columns]
                        .fillna("<NULL>")
                        .astype(str)
                        .value_counts()
                        .sort_index()
                    )
                    stat["exact_icao_fm15_fm16_source_quality_report_counts"] = [
                        {
                            "source_station_id": str(source_station_id),
                            "source_code": str(source_code),
                            "report_type": str(report_type),
                            "quality_code": str(quality_code),
                            "rows": int(count),
                        }
                        for (source_station_id, source_code, report_type, quality_code), count in joint.items()
                    ]
            element_stats[element] = stat
        rows.append(
            {
                "station_id": source["station_id"],
                "graph_ids": source["graph_ids"],
                "raw_sha256": digest,
                "all_year_rows": len(frame),
                "all_year_date_min": str(timestamps.min()) if timestamps.notna().any() else None,
                "all_year_date_max": str(timestamps.max()) if timestamps.notna().any() else None,
                "development_window_rows": len(window),
                "development_window_date_min": str(pd.to_datetime(window["DATE"]).min()) if len(window) else None,
                "development_window_date_max": str(pd.to_datetime(window["DATE"]).max()) if len(window) else None,
                "elements": element_stats,
            }
        )
    by_file = {row["station_id"]: row for row in rows}
    preflight_by_file = {row["station_id"]: row for row in preflight["station_files"]}
    identity_crosscheck = []
    crosscheck_counts: dict[str, int] = {}
    for match in identity["matches"]:
        graph_id = match["icao"]
        if match["status"] == "unmatched_over_2km":
            status = "no_identity_candidate"
            candidate_id = None
            exact_counts: dict[str, int] = {}
        else:
            exact = match["network_I_exact_id_candidates"]
            candidate = exact[0] if len(exact) == 1 else match["nearest_coordinate_candidates"][0]
            candidate_id = candidate["station_id"]
            preflight_row = preflight_by_file.get(candidate_id)
            source_row = by_file.get(candidate_id)
            if not preflight_row or preflight_row.get("head_status") != 200:
                status = "candidate_file_unavailable"
                exact_counts = {}
            elif not source_row:
                status = "candidate_file_not_summarized"
                exact_counts = {}
            else:
                exact_counts = {}
                for element in ELEMENTS:
                    codes = source_row["elements"][element].get("source_station_id_counts", {})
                    exact_counts[element] = int(codes.get(f"ICAO-{graph_id}", 0))
                status = "exact_icao_source_id_confirmed" if sum(exact_counts.values()) else "no_target_element_rows"
        crosscheck_counts[status] = crosscheck_counts.get(status, 0) + 1
        identity_crosscheck.append(
            {
                "graph_icao": graph_id,
                "candidate_ghcnh_station_id": candidate_id,
                "identity_audit_status": match["status"],
                "status": status,
                "exact_source_station_id_row_counts_by_element": exact_counts,
            }
        )

    return {
        "schema_version": 1,
        "generated_at_utc": utc_now(),
        "window": {"start_date_utc": START_DATE, "end_date_utc": END_DATE},
        "identity_audit_sha256": sha256_bytes((root / IDENTITY_PATH).read_bytes()),
        "download_manifest_sha256": sha256_bytes((root / MANIFEST_PATH).read_bytes()),
        "station_file_count_summarized": len(rows),
        "source_identity_crosscheck_status_counts": crosscheck_counts,
        "source_identity_crosscheck": identity_crosscheck,
        "stations": rows,
        "interpretation": "Raw archive coverage diagnostics over UTC calendar dates only, not frozen event-local dates. Exact ICAO source-station IDs, FM15/FM16 report-type counts, and joint source-code/quality-code/report-type counts are reported as aviation-record coverage; no source QC filter, local first-capture, feature, model, label, or market filters were applied. This does not establish point-in-time availability or candidate score eligibility.",
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Preflight and audit public NCEI GHCNh 2026 neighbor files.")
    parser.add_argument("mode", choices=["preflight", "download", "coverage"])
    parser.add_argument("--timeout-seconds", type=float, default=60)
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[2]

    if args.mode == "preflight":
        result = run_preflight(root, args.timeout_seconds)
        write_json(root / PREFLIGHT_PATH, result)
        print(json.dumps({"output": str(root / PREFLIGHT_PATH), **result["storage"], "statuses": result["head_status_counts"]}, sort_keys=True))
    elif args.mode == "download":
        result = run_download(root, args.timeout_seconds)
        write_json(root / MANIFEST_PATH, result)
        print(json.dumps({"output": str(root / MANIFEST_PATH), "statuses": result["download_status_counts"]}, sort_keys=True))
    else:
        result = run_coverage_audit(root)
        write_json(root / COVERAGE_PATH, result)
        print(json.dumps({"output": str(root / COVERAGE_PATH), "station_files": result["station_file_count_summarized"]}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
