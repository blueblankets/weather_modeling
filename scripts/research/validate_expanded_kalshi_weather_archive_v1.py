"""Independent compact validation of the expanded Kalshi weather archive."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any


SCHEMA_VERSION = 1
FAIL_CLOSED_TERMINAL_STATUSES = {
    "existing_source_api_conflict",
    "malformed_or_conflicting_result_state",
    "candles_exist_settlement_unresolved",
    "ticker_or_series_mapping_failure",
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


def run(collector_dir: Path, coverage_csv: Path, source_manifest: Path, output_path: Path) -> dict[str, Any]:
    collector_dir = collector_dir.resolve()
    coverage_csv = coverage_csv.resolve()
    source_manifest = source_manifest.resolve()
    collection_manifest_path = collector_dir / "COLLECTION_MANIFEST.json"
    collection_manifest = json.loads(collection_manifest_path.read_text(encoding="utf-8"))
    if collection_manifest.get("missing_or_unexamined"):
        raise ValueError("collection manifest is incomplete")
    expected_targets = int(collection_manifest["expected_target_count"])
    terminals = read_terminals(collector_dir)
    coverage = read_coverage(coverage_csv)
    if len(terminals) != expected_targets:
        raise ValueError(f"terminal count {len(terminals)} != expected {expected_targets}")

    errors: list[dict[str, Any]] = []
    terminal_counts = Counter(str(record.get("terminal_status")) for record in terminals.values())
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
        if existing and status in FAIL_CLOSED_TERMINAL_STATUSES and row is not None:
            if bool_csv(row.get("settlement_evaluable")):
                errors.append({"type": "conflicting_legacy_terminal_remained_evaluable", "key": key, "status": status})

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
            "coverage_csv_path": str(coverage_csv),
            "coverage_csv_sha256": sha256_file(coverage_csv),
            "expanded_source_manifest_path": str(source_manifest),
            "expanded_source_manifest_sha256": sha256_file(source_manifest),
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
