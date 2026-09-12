"""Independent compact validation of the expanded Kalshi weather archive."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.research.kalshi_collection_integrity_v1 import verify_collection_terminal_ledger


SCHEMA_VERSION = 1
FAIL_CLOSED_TERMINAL_STATUSES = {
    "existing_source_api_conflict",
    "malformed_or_conflicting_result_state",
    "candles_exist_settlement_unresolved",
    "ticker_or_series_mapping_failure",
}
API_CANDLE_MATERIALIZABLE_STATUSES = {
    "accepted",
    "candles_exist_settlement_unresolved",
    "malformed_or_conflicting_result_state",
}


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def bool_csv(value: Any) -> bool:
    return str(value).strip().lower() in {"1", "true", "yes"}


def stable_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    temporary.replace(path)


def read_coverage(path: Path) -> dict[tuple[str, str], dict[str, str]]:
    rows: dict[tuple[str, str], dict[str, str]] = {}
    with path.open("r", encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            key = (str(row["series_ticker"]), str(row["event_date"]))
            if key in rows:
                raise ValueError(f"duplicate coverage station-date {key}")
            rows[key] = row
    return rows


def read_terminals(collector_dir: Path) -> dict[tuple[str, str], dict[str, Any]]:
    rows: dict[tuple[str, str], dict[str, Any]] = {}
    for path in sorted((collector_dir / "terminal").glob("KXHIGH*/*.json")):
        record = json.loads(path.read_text(encoding="utf-8"))
        key = (str(record["series_ticker"]), str(record["event_date"]))
        if key in rows:
            raise ValueError(f"duplicate terminal station-date {key}")
        rows[key] = record
    return rows


def validate_source_chain(source_manifest: Path, report_dir: Path) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    errors: list[dict[str, Any]] = []
    expanded = json.loads(source_manifest.read_text(encoding="utf-8"))
    expanded_sha = sha256_file(source_manifest)
    items = expanded.get("series")
    if not isinstance(items, list):
        return ([{"type": "expanded_source_manifest_missing_series_list"}], {})
    by_series: dict[str, dict[str, Any]] = {}
    output_dir_raw = expanded.get("output_dir")
    output_dir = Path(str(output_dir_raw)).resolve() if output_dir_raw else None
    for item in items:
        if not isinstance(item, dict) or not item.get("series_ticker"):
            errors.append({"type": "malformed_expanded_source_series_entry"})
            continue
        series = str(item["series_ticker"])
        if series in by_series:
            errors.append({"type": "duplicate_expanded_source_series", "series_ticker": series})
            continue
        by_series[series] = item
        expected_name = f"{series}_1min_2026.csv"
        source_path = Path(str(item.get("output_path") or "")).resolve()
        if source_path.name != expected_name:
            errors.append(
                {
                    "type": "expanded_source_filename_mismatch",
                    "series_ticker": series,
                    "path": str(source_path),
                    "expected_name": expected_name,
                }
            )
        if output_dir is not None and source_path.parent != output_dir:
            errors.append(
                {
                    "type": "expanded_source_output_dir_mismatch",
                    "series_ticker": series,
                    "path": str(source_path),
                    "output_dir": str(output_dir),
                }
            )
        if not source_path.exists():
            errors.append({"type": "expanded_source_file_missing", "series_ticker": series, "path": str(source_path)})
            continue
        actual_sha = sha256_file(source_path)
        if actual_sha != str(item.get("output_sha256") or ""):
            errors.append(
                {
                    "type": "expanded_source_sha256_mismatch",
                    "series_ticker": series,
                    "expected": item.get("output_sha256"),
                    "actual": actual_sha,
                }
            )
        if int(item.get("output_bytes", -1)) != source_path.stat().st_size:
            errors.append({"type": "expanded_source_byte_count_mismatch", "series_ticker": series})
    if len(by_series) != 19:
        errors.append({"type": "expanded_source_series_count_mismatch", "expected": 19, "actual": len(by_series)})

    normalized_manifest_path = report_dir / "NORMALIZED_DATASET_MANIFEST.json"
    source_inventory_path = report_dir / "SOURCE_INVENTORY.json"
    normalized_manifest: dict[str, Any] = {}
    source_inventory: dict[str, Any] = {}
    if not normalized_manifest_path.exists():
        errors.append({"type": "normalized_dataset_manifest_missing", "path": str(normalized_manifest_path)})
    else:
        normalized_manifest = json.loads(normalized_manifest_path.read_text(encoding="utf-8"))
        if str(normalized_manifest.get("source_manifest_sha256") or "") != expanded_sha:
            errors.append(
                {
                    "type": "normalized_manifest_source_manifest_hash_mismatch",
                    "expected": expanded_sha,
                    "actual": normalized_manifest.get("source_manifest_sha256"),
                }
            )
        partitions = normalized_manifest.get("normalized_partitions")
        if not isinstance(partitions, list):
            errors.append({"type": "normalized_manifest_missing_partitions"})
        else:
            partition_by_series: dict[str, dict[str, Any]] = {}
            for partition in partitions:
                if not isinstance(partition, dict) or not partition.get("series_ticker"):
                    errors.append({"type": "malformed_normalized_partition_entry"})
                    continue
                series = str(partition["series_ticker"])
                if series in partition_by_series:
                    errors.append({"type": "duplicate_normalized_partition_series", "series_ticker": series})
                    continue
                partition_by_series[series] = partition
            if set(partition_by_series) != set(by_series):
                errors.append(
                    {
                        "type": "normalized_partition_series_set_mismatch",
                        "expanded": sorted(by_series),
                        "normalized": sorted(partition_by_series),
                    }
                )
            for series in sorted(set(partition_by_series) & set(by_series)):
                partition = partition_by_series[series]
                source_item = by_series[series]
                if str(partition.get("source_sha256") or "") != str(source_item.get("output_sha256") or ""):
                    errors.append({"type": "normalized_partition_source_hash_mismatch", "series_ticker": series})
                if Path(str(partition.get("source_file") or "")).resolve() != Path(
                    str(source_item.get("output_path") or "")
                ).resolve():
                    errors.append({"type": "normalized_partition_source_path_mismatch", "series_ticker": series})
                if int(partition.get("row_count", -1)) != int(source_item.get("output_rows", -2)):
                    errors.append({"type": "normalized_partition_source_row_count_mismatch", "series_ticker": series})
    if not source_inventory_path.exists():
        errors.append({"type": "source_inventory_missing", "path": str(source_inventory_path)})
    else:
        source_inventory = json.loads(source_inventory_path.read_text(encoding="utf-8"))
        active_manifest = source_inventory.get("sources", {}).get("active_source_manifest")
        if not isinstance(active_manifest, dict) or str(active_manifest.get("sha256") or "") != expanded_sha:
            errors.append({"type": "source_inventory_manifest_hash_mismatch", "expected": expanded_sha})
        elif active_manifest.get("binding", {}).get("verified") is not True:
            errors.append({"type": "source_inventory_manifest_binding_not_verified"})

    evidence = {
        "expanded_source_manifest_sha256": expanded_sha,
        "expanded_source_series_count": len(by_series),
        "normalized_dataset_manifest_path": str(normalized_manifest_path),
        "normalized_dataset_manifest_sha256": (
            sha256_file(normalized_manifest_path) if normalized_manifest_path.exists() else None
        ),
        "source_inventory_path": str(source_inventory_path),
        "source_inventory_sha256": sha256_file(source_inventory_path) if source_inventory_path.exists() else None,
        "series_tickers": sorted(by_series),
    }
    return errors, evidence


def run(collector_dir: Path, coverage_csv: Path, source_manifest: Path, output_path: Path) -> dict[str, Any]:
    collector_dir = collector_dir.resolve()
    coverage_csv = coverage_csv.resolve()
    source_manifest = source_manifest.resolve()
    collection_manifest_path = collector_dir / "COLLECTION_MANIFEST.json"
    collection_integrity = verify_collection_terminal_ledger(collector_dir)
    collection_manifest = collection_integrity["manifest"]
    expected_targets = int(collection_manifest["expected_target_count"])
    terminals = {
        (str(record["series_ticker"]), str(record["event_date"])): record
        for record in collection_integrity["records"]
    }
    coverage = read_coverage(coverage_csv)
    if len(terminals) != expected_targets:
        raise ValueError(f"terminal count {len(terminals)} != expected {expected_targets}")

    source_chain_errors, source_chain = validate_source_chain(source_manifest, coverage_csv.parent)
    errors: list[dict[str, Any]] = list(source_chain_errors)
    terminal_counts = Counter(str(record.get("terminal_status")) for record in terminals.values())
    expected_coverage_keys = {
        key
        for key, terminal in terminals.items()
        if bool(terminal.get("existing_archive_candles"))
        or str(terminal.get("terminal_status")) in API_CANDLE_MATERIALIZABLE_STATUSES
    }
    actual_coverage_keys = set(coverage)
    for key in sorted(expected_coverage_keys - actual_coverage_keys):
        errors.append({"type": "expected_station_date_missing_from_expanded_coverage", "key": key})
    for key in sorted(actual_coverage_keys - expected_coverage_keys):
        errors.append({"type": "unexpected_station_date_in_expanded_coverage", "key": key})
    for key, row in coverage.items():
        if not bool_csv(row.get("six_contract_complete")):
            errors.append({"type": "coverage_ladder_not_six_contract_complete", "key": key})
        result_values = str(row.get("captured_result_values") or "")
        evaluable = bool_csv(row.get("settlement_evaluable"))
        if evaluable != (result_values == "no|yes"):
            errors.append(
                {
                    "type": "settlement_evaluable_result_mismatch",
                    "key": key,
                    "result_values": result_values,
                    "settlement_evaluable": evaluable,
                }
            )

    for key, terminal in terminals.items():
        status = str(terminal.get("terminal_status"))
        existing = bool(terminal.get("existing_archive_candles"))
        row = coverage.get(key)
        if status == "accepted" and row is None:
            errors.append({"type": "accepted_terminal_missing_from_expanded_coverage", "key": key})
            continue
        if status == "genuine_no_market" and row is not None:
            errors.append({"type": "genuine_no_market_present_in_expanded_coverage", "key": key})
        if status == "accepted" and row is not None and not bool_csv(row.get("settlement_evaluable")):
            errors.append(
                {
                    "type": "accepted_terminal_not_settlement_evaluable",
                    "key": key,
                    "captured_result_values": row.get("captured_result_values"),
                }
            )
        if status not in {"accepted", "genuine_no_market"} and row is not None:
            if bool_csv(row.get("settlement_evaluable")):
                errors.append({"type": "nonaccepted_terminal_remained_evaluable", "key": key, "status": status})

    by_station: dict[str, dict[str, Any]] = {}
    grouped: dict[str, list[dict[str, str]]] = defaultdict(list)
    for row in coverage.values():
        grouped[str(row["station"])].append(row)
    for station, rows in sorted(grouped.items()):
        evaluable_rows = [row for row in rows if bool_csv(row.get("settlement_evaluable"))]
        by_station[station] = {
            "raw_station_dates": len(rows),
            "raw_first": min(str(row["event_date"]) for row in rows),
            "raw_last": max(str(row["event_date"]) for row in rows),
            "evaluable_station_dates": len(evaluable_rows),
            "evaluable_first": min((str(row["event_date"]) for row in evaluable_rows), default=None),
            "evaluable_last": max((str(row["event_date"]) for row in evaluable_rows), default=None),
        }

    evaluable_rows = [row for row in coverage.values() if bool_csv(row.get("settlement_evaluable"))]
    manifest_series = set(source_chain.get("series_tickers", []))
    coverage_series = {str(row["series_ticker"]) for row in coverage.values()}
    if manifest_series and coverage_series != manifest_series:
        errors.append(
            {
                "type": "coverage_series_set_mismatch",
                "expanded": sorted(manifest_series),
                "coverage": sorted(coverage_series),
            }
        )
    payload = {
        "schema_version": SCHEMA_VERSION,
        "verdict": "PASS" if not errors else "FAIL",
        "errors": errors,
        "collection": {
            "expected_targets": expected_targets,
            "terminal_targets": len(terminals),
            "terminal_status_counts": dict(sorted(terminal_counts.items())),
            "missing_or_unexamined": collection_manifest.get("missing_or_unexamined", []),
        },
        "expanded_coverage": {
            "raw_station_dates": len(coverage),
            "raw_calendar_dates": len({str(row["event_date"]) for row in coverage.values()}),
            "evaluable_station_dates": len(evaluable_rows),
            "evaluable_calendar_dates": len({str(row["event_date"]) for row in evaluable_rows}),
            "all_raw_station_dates_six_contract_complete": all(
                bool_csv(row.get("six_contract_complete")) for row in coverage.values()
            ),
            "station_count": len(grouped),
            "by_station": by_station,
        },
        "inputs": {
            "collection_manifest_path": str(collection_manifest_path),
            "collection_manifest_sha256": sha256_file(collection_manifest_path),
            "collection_terminal_ledger_integrity": {
                key: value
                for key, value in collection_integrity.items()
                if key not in {"records", "manifest"}
            },
            "coverage_csv_path": str(coverage_csv),
            "coverage_csv_sha256": sha256_file(coverage_csv),
            "expanded_source_manifest_path": str(source_manifest),
            "expanded_source_manifest_sha256": sha256_file(source_manifest),
            "source_chain": source_chain,
        },
    }
    stable_json(output_path.resolve(), payload)
    return payload


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--collector-dir", type=Path, required=True)
    parser.add_argument("--coverage-csv", type=Path, required=True)
    parser.add_argument("--source-manifest", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    return parser.parse_args()


if __name__ == "__main__":
    args = parse_args()
    print(json.dumps(run(args.collector_dir, args.coverage_csv, args.source_manifest, args.output), indent=2, sort_keys=True))
