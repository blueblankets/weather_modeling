"""Collect immutable station-month NCEI ASOS raw evidence.

Each station/product/month is an independent source object. The collector
verifies source identity before and after download, validates the station and
month labels embedded in the payload, stores deterministic gzip bytes, and
writes an explicit terminal record. Only successful records are considered
complete, so transient and quality failures are retried on the next run.
"""

from __future__ import annotations

import argparse
import gzip
import json
import os
import sys
import tempfile
import threading
import time
from concurrent.futures import Future, ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Any

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry


ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))

import intraday_data_quality as quality  # noqa: E402


DEFAULT_CONFIG = ROOT / "configs/intraday_data_foundation_v1.json"
DEFAULT_OUTPUT = ROOT / "data/raw/intraday_data_foundation_v1/ncei_asos"
SCHEMA_VERSION = 1
THREAD_STATE = threading.local()


@dataclass(frozen=True)
class SourceTask:
    product: str
    target_month: str
    station: str
    source_url: str
    source_object_name: str


class CollectionFailure(RuntimeError):
    def __init__(self, status: str, reason: str) -> None:
        super().__init__(reason)
        self.status = status
        self.reason = reason


def month_values(start: str, end: str) -> list[str]:
    start_value = datetime.strptime(start, "%Y-%m")
    end_value = datetime.strptime(end, "%Y-%m")
    if end_value < start_value:
        raise ValueError("history_end_month precedes history_start_month")
    values: list[str] = []
    current = start_value
    while current <= end_value:
        values.append(current.strftime("%Y-%m"))
        year = current.year + int(current.month == 12)
        month = 1 if current.month == 12 else current.month + 1
        current = current.replace(year=year, month=month)
    return values


def build_session(config: dict[str, Any]) -> requests.Session:
    attempts = int(config["ncei_asos"]["request_attempts"])
    backoff = float(config["ncei_asos"]["retry_backoff_seconds"])
    retry = Retry(
        total=attempts - 1,
        connect=attempts - 1,
        read=attempts - 1,
        status=attempts - 1,
        allowed_methods=frozenset({"GET", "HEAD"}),
        status_forcelist=(408, 425, 429, 500, 502, 503, 504),
        backoff_factor=backoff,
        respect_retry_after_header=True,
        raise_on_status=False,
    )
    session = requests.Session()
    session.mount("https://", HTTPAdapter(max_retries=retry))
    session.headers.update(
        {
            "User-Agent": (
                "kalshi-weather-research/intraday-data-foundation-v1"
            ),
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


def parse_source_time(value: str) -> datetime:
    if not value:
        raise CollectionFailure(
            "source_identity_invalid", "source_lacks_last_modified"
        )
    try:
        return parsedate_to_datetime(value).astimezone(timezone.utc)
    except (TypeError, ValueError) as exc:
        raise CollectionFailure(
            "source_identity_invalid", "source_has_invalid_last_modified"
        ) from exc


def source_identity(response: requests.Response) -> dict[str, Any]:
    if response.status_code == 404:
        raise CollectionFailure(
            "source_not_listed", "station_month_source_returned_http_404"
        )
    if response.status_code != 200:
        raise CollectionFailure(
            "source_request_failed",
            f"source_head_returned_http_{response.status_code}",
        )
    etag = str(response.headers.get("ETag") or "")
    modified_raw = str(response.headers.get("Last-Modified") or "")
    length_text = str(response.headers.get("Content-Length") or "")
    if not etag or etag.startswith("W/"):
        raise CollectionFailure(
            "source_identity_invalid", "source_lacks_strong_etag"
        )
    try:
        length = int(length_text)
    except ValueError as exc:
        raise CollectionFailure(
            "source_identity_invalid", "source_has_invalid_content_length"
        ) from exc
    if length <= 0:
        raise CollectionFailure(
            "source_identity_invalid", "source_has_non_positive_content_length"
        )
    return {
        "etag": etag,
        "last_modified": parse_source_time(modified_raw),
        "last_modified_raw": modified_raw,
        "content_length": length,
    }


def product_catalog(config: dict[str, Any]) -> dict[str, dict[str, str]]:
    return {
        str(item["key"]): {
            "base_url": str(item["base_url"]).rstrip("/"),
            "filename_prefix": str(item["filename_prefix"]),
        }
        for item in config["ncei_asos"]["products"]
    }


def source_task(
    product: str,
    target_month: str,
    station: str,
    products: dict[str, dict[str, str]],
) -> SourceTask:
    compact_month = target_month.replace("-", "")
    year, month = target_month.split("-")
    product_config = products[product]
    name = (
        f"{product_config['filename_prefix']}-{station}-{compact_month}.dat"
    )
    url = f"{product_config['base_url']}/{year}/{month}/{name}"
    return SourceTask(product, target_month, station, url, name)


def terminal_base(
    config: dict[str, Any],
    task: SourceTask,
    status: str,
    missing_reason: str,
) -> dict[str, Any]:
    return {
        "schema_version": SCHEMA_VERSION,
        "collection_id": config["collection_id"],
        "config_canonical_sha256": quality.object_sha256(config),
        "collector_sha256": quality.file_sha256(Path(__file__).resolve()),
        "recorded_at_utc": quality.iso_utc(quality.utc_now()),
        "product": task.product,
        "target_month": task.target_month,
        "station": task.station,
        "status": status,
        "missing_reason": missing_reason,
        "source_url": task.source_url,
        "source_object_name": task.source_object_name,
    }


def load_terminal(
    path: Path, terminal_statuses: set[str]
) -> dict[tuple[str, str, str], str]:
    terminal: dict[tuple[str, str, str], str] = {}
    if not path.exists():
        return terminal
    with path.open("r", encoding="utf-8") as handle:
        for line in handle:
            if not line.strip():
                continue
            row = json.loads(line)
            status = str(row.get("status") or "")
            key = (
                str(row["product"]),
                str(row["target_month"]),
                str(row["station"]),
            )
            if status == "ok":
                terminal[key] = status
            elif status in terminal_statuses and terminal.get(key) != "ok":
                terminal[key] = status
            elif status not in terminal_statuses:
                terminal.pop(key, None)
    return terminal


def deterministic_gzip(payload: bytes) -> bytes:
    return gzip.compress(payload, compresslevel=9, mtime=0)


def validate_payload_labels(payload: bytes, task: SourceTask) -> None:
    if b"\x00" in payload[:4096]:
        raise CollectionFailure(
            "station_payload_invalid", "raw_payload_contains_nul_bytes"
        )
    sample = payload[:4096].upper()
    station = task.station.encode("ascii")
    compact_month = task.target_month.replace("-", "").encode("ascii")
    if station not in sample:
        raise CollectionFailure(
            "station_payload_invalid",
            "raw_payload_prefix_lacks_requested_station_identifier",
        )
    if compact_month not in sample:
        raise CollectionFailure(
            "station_payload_invalid",
            "raw_payload_prefix_lacks_requested_month_identifier",
        )


def download_verified(
    session: requests.Session,
    task: SourceTask,
    destination: Path,
    timeout: int,
    minimum_bytes: int,
) -> tuple[dict[str, Any], bytes]:
    try:
        head = session.head(
            task.source_url, timeout=timeout, allow_redirects=True
        )
    except requests.RequestException as exc:
        raise CollectionFailure(
            "source_request_failed",
            f"source_head_failed:{type(exc).__name__}",
        ) from exc
    identity = source_identity(head)
    if identity["content_length"] < minimum_bytes:
        raise CollectionFailure(
            "source_identity_invalid",
            f"source_content_length_below_{minimum_bytes}_bytes",
        )
    try:
        response_context = session.get(
            task.source_url,
            headers={"If-Match": identity["etag"]},
            timeout=timeout,
            stream=True,
        )
    except requests.RequestException as exc:
        raise CollectionFailure(
            "source_request_failed",
            f"source_get_failed:{type(exc).__name__}",
        ) from exc
    with response_context as response:
        if response.status_code != 200:
            raise CollectionFailure(
                "source_request_failed",
                f"source_get_returned_http_{response.status_code}",
            )
        if str(response.headers.get("ETag") or "") != identity["etag"]:
            raise CollectionFailure(
                "source_payload_invalid",
                "source_etag_changed_between_head_and_get",
            )
        if (
            str(response.headers.get("Last-Modified") or "")
            != identity["last_modified_raw"]
        ):
            raise CollectionFailure(
                "source_payload_invalid",
                "source_last_modified_changed_between_head_and_get",
            )
        digest = __import__("hashlib").sha256()
        observed_length = 0
        with destination.open("wb") as handle:
            for chunk in response.iter_content(1024 * 1024):
                if not chunk:
                    continue
                handle.write(chunk)
                digest.update(chunk)
                observed_length += len(chunk)
            handle.flush()
            os.fsync(handle.fileno())
    if observed_length != identity["content_length"]:
        raise CollectionFailure(
            "source_payload_invalid",
            (
                "source_length_mismatch:"
                f"expected_{identity['content_length']}_observed_{observed_length}"
            ),
        )
    identity["payload_sha256"] = digest.hexdigest()
    payload = destination.read_bytes()
    if quality.bytes_sha256(payload) != identity["payload_sha256"]:
        raise CollectionFailure(
            "source_payload_invalid", "post_write_payload_hash_mismatch"
        )
    validate_payload_labels(payload, task)
    return identity, payload


def collect_task(
    config: dict[str, Any], output_dir: Path, task: SourceTask
) -> dict[str, Any]:
    timeout = int(config["ncei_asos"]["request_timeout_seconds"])
    minimum_bytes = int(config["ncei_asos"]["minimum_raw_payload_bytes"])
    download_dir = output_dir / ".downloads"
    download_dir.mkdir(parents=True, exist_ok=True)
    descriptor, temporary_name = tempfile.mkstemp(
        prefix=f"{task.product}-{task.station}-{task.target_month}-",
        suffix=".dat",
        dir=download_dir,
    )
    os.close(descriptor)
    temporary = Path(temporary_name)
    try:
        identity, payload = download_verified(
            thread_session(config),
            task,
            temporary,
            timeout,
            minimum_bytes,
        )
        compressed = deterministic_gzip(payload)
        relative = (
            Path("raw")
            / task.product
            / task.station.lower()
            / f"{task.target_month}.dat.gz"
        )
        destination = output_dir / relative
        quality.atomic_write_bytes(destination, compressed)
        row = terminal_base(config, task, "ok", "")
        row.update(
            {
                "source_etag": identity["etag"],
                "source_last_modified_utc": quality.iso_utc(
                    identity["last_modified"]
                ),
                "source_content_length": identity["content_length"],
                "source_payload_sha256": identity["payload_sha256"],
                "raw_payload_bytes": len(payload),
                "raw_payload_sha256": quality.bytes_sha256(payload),
                "payload_label_check": "station_and_month_match",
                "stored_encoding": "gzip",
                "stored_object_path": relative.as_posix(),
                "stored_object_bytes": len(compressed),
                "stored_object_sha256": quality.bytes_sha256(compressed),
            }
        )
        quality.validate_terminal_record(row, config)
        return row
    except CollectionFailure as exc:
        row = terminal_base(config, task, exc.status, exc.reason)
        quality.validate_terminal_record(row, config)
        return row
    except requests.RequestException as exc:
        row = terminal_base(
            config,
            task,
            "source_request_failed",
            f"unhandled_request_failure:{type(exc).__name__}",
        )
        quality.validate_terminal_record(row, config)
        return row
    finally:
        temporary.unlink(missing_ok=True)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--start-month", default="")
    parser.add_argument("--end-month", default="")
    parser.add_argument("--stations", default="")
    parser.add_argument("--products", default="")
    parser.add_argument("--workers", type=int, default=0)
    parser.add_argument("--max-records", type=int, default=0)
    parser.add_argument("--discovery-only", action="store_true")
    return parser.parse_args()


def selected_values(
    raw: str, known: set[str], label: str, uppercase: bool = False
) -> set[str]:
    selected = (
        {
            value.strip().upper() if uppercase else value.strip()
            for value in raw.split(",")
            if value.strip()
        }
        if raw
        else set(known)
    )
    unknown = selected - known
    if unknown:
        raise ValueError(f"unknown {label}: {sorted(unknown)}")
    return selected


def discovery_manifest(
    config: dict[str, Any],
    tasks: list[SourceTask],
    products: set[str],
    months: list[str],
    stations: list[str],
) -> dict[str, Any]:
    return {
        "schema_version": SCHEMA_VERSION,
        "generated_at_utc": quality.iso_utc(quality.utc_now()),
        "collection_id": config["collection_id"],
        "config_canonical_sha256": quality.object_sha256(config),
        "requested_months": months,
        "requested_products": sorted(products),
        "requested_stations": stations,
        "expected_source_object_count": len(tasks),
        "source_objects": [
            {
                "product": task.product,
                "target_month": task.target_month,
                "station": task.station,
                "source_url": task.source_url,
                "source_object_name": task.source_object_name,
            }
            for task in tasks
        ],
    }


def main() -> int:
    args = parse_args()
    config = quality.load_json(args.config.resolve())
    quality.validate_config_missing_tokens(config)
    catalog = quality.load_json(
        (ROOT / config["station_catalog_source"]).resolve()
    )["stations"]
    stations = sorted(
        selected_values(
            args.stations,
            set(catalog),
            "station identifiers",
            uppercase=True,
        )
    )
    products_config = product_catalog(config)
    products = selected_values(
        args.products, set(products_config), "products"
    )
    start = args.start_month or config["history_start_month"]
    end = args.end_month or config["history_end_month"]
    months = month_values(start, end)
    tasks = [
        source_task(product, month, station, products_config)
        for month in months
        for product in sorted(products)
        for station in stations
    ]
    output_dir = args.output_dir.resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    terminal_path = output_dir / "terminal_records.jsonl"
    discovery = discovery_manifest(
        config, tasks, products, months, stations
    )
    quality.atomic_write_json(
        output_dir / "discovery_manifest.json", discovery
    )
    if args.discovery_only:
        print(json.dumps(discovery, indent=2, sort_keys=True))
        return 0

    terminal_statuses = set(
        config["ncei_asos"].get(
            "permanent_terminal_statuses",
            ("ok", "source_not_listed", "station_payload_invalid"),
        )
    )
    terminal_before = load_terminal(terminal_path, terminal_statuses)
    pending = [
        task
        for task in tasks
        if (
            task.product,
            task.target_month,
            task.station,
        )
        not in terminal_before
    ]
    if args.max_records:
        pending = pending[: args.max_records]
    workers = args.workers or int(config["ncei_asos"]["worker_count"])
    if workers < 1:
        raise ValueError("workers must be positive")
    started = time.monotonic()
    total_ok = 0
    total_failed = 0
    processed = 0
    future_tasks: dict[Future[dict[str, Any]], SourceTask] = {}
    with ThreadPoolExecutor(max_workers=workers) as executor:
        for task in pending:
            future = executor.submit(collect_task, config, output_dir, task)
            future_tasks[future] = task
        for future in as_completed(future_tasks):
            task = future_tasks[future]
            try:
                row = future.result()
            except Exception as exc:
                row = terminal_base(
                    config,
                    task,
                    "source_request_failed",
                    f"worker_crashed:{type(exc).__name__}:{str(exc)[:300]}",
                )
                quality.validate_terminal_record(row, config)
            quality.append_jsonl(terminal_path, [row])
            processed += 1
            total_ok += int(row["status"] == "ok")
            total_failed += int(row["status"] != "ok")
            elapsed = max(time.monotonic() - started, 0.001)
            quality.atomic_write_json(
                output_dir / "progress.json",
                {
                    "schema_version": SCHEMA_VERSION,
                    "status": "running",
                    "updated_at_utc": quality.iso_utc(quality.utc_now()),
                    "source_records_processed_this_run": processed,
                    "source_records_ok_this_run": total_ok,
                    "source_records_failed_this_run": total_failed,
                    "last_product": task.product,
                    "last_target_month": task.target_month,
                    "last_station": task.station,
                    "elapsed_seconds": round(elapsed, 3),
                    "records_per_second": round(processed / elapsed, 4),
                },
            )

    terminal_after = load_terminal(terminal_path, terminal_statuses)
    expected = {
        (task.product, task.target_month, task.station) for task in tasks
    }
    coverage_closed = expected <= set(terminal_after)
    available = {
        key for key, status in terminal_after.items() if status == "ok"
    }
    unavailable = {
        key
        for key, status in terminal_after.items()
        if status == "source_not_listed"
    }
    invalid_source = {
        key
        for key, status in terminal_after.items()
        if status == "station_payload_invalid"
    }
    manifest = {
        "schema_version": SCHEMA_VERSION,
        "collection_id": config["collection_id"],
        "generated_at_utc": quality.iso_utc(quality.utc_now()),
        "config_canonical_sha256": quality.object_sha256(config),
        "collector_sha256": quality.file_sha256(Path(__file__).resolve()),
        "coverage_audit_complete": coverage_closed,
        "all_source_objects_available": expected <= available,
        "expected_station_product_month_records": len(expected),
        "available_station_product_month_records": len(expected & available),
        "source_not_listed_station_product_month_records": len(
            expected & unavailable
        ),
        "source_invalid_station_product_month_records": len(
            expected & invalid_source
        ),
        "unresolved_station_product_month_records": len(
            expected - set(terminal_after)
        ),
        "terminal_records_sha256": (
            quality.file_sha256(terminal_path)
            if terminal_path.exists()
            else ""
        ),
        "discovery_manifest_sha256": quality.file_sha256(
            output_dir / "discovery_manifest.json"
        ),
        "raw_data_immutable": True,
        "station_substitution_allowed": False,
        "silent_imputation_allowed": False,
    }
    quality.atomic_write_json(output_dir / "manifest.json", manifest)
    progress = dict(manifest)
    progress["status"] = (
        "complete"
        if coverage_closed and expected <= available
        else (
            "complete_with_source_gaps"
            if coverage_closed
            else "incomplete"
        )
    )
    quality.atomic_write_json(output_dir / "progress.json", progress)
    print(json.dumps(manifest, indent=2, sort_keys=True))
    return 0 if coverage_closed or args.max_records else 2


if __name__ == "__main__":
    raise SystemExit(main())
