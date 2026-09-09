"""Produce a terminal validation summary for the corrected local LAMP/LAV collection."""

from __future__ import annotations

import argparse
import collections
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent.parent
RESEARCH = ROOT / "scripts" / "research"
if str(RESEARCH) not in sys.path:
    sys.path.insert(0, str(RESEARCH))

import collect_additional_forecast_v1 as collector  # noqa: E402

DEFAULT_PLAN = (
    ROOT
    / "reports/research/additional_forecast_collection_v1/frozen_collection_plan_full_source.json"
)
DEFAULT_ROOT = ROOT / "data/external/additional_forecast_collection_v1/lamp_lav"
DEFAULT_OUTPUT = (
    ROOT
    / "reports/research/additional_forecast_collection_v1/production_validation.json"
)


def rel(path: Path) -> str:
    try:
        return str(path.resolve().relative_to(ROOT.resolve())).replace("\\", "/")
    except ValueError:
        return str(path.resolve()).replace("\\", "/")


def file_inventory(root: Path) -> dict[str, Any]:
    def count_bytes(path: Path, pattern: str) -> tuple[int, int]:
        files = [item for item in path.rglob(pattern)] if path.exists() else []
        return len(files), sum(item.stat().st_size for item in files)

    source_count, source_bytes = count_bytes(root / "source", "*.gz")
    legacy_count, legacy_bytes = count_bytes(root / "extracted", "*.jsonl.gz")
    v2_count, v2_bytes = count_bytes(root / collector.CURRENT_EXTRACTED_DIRECTORY, "*.jsonl.gz")
    quarantine_files = [item for item in (root / "quarantine").rglob("*") if item.is_file()] if (root / "quarantine").exists() else []
    part_files = [item for item in root.rglob("*.part")]
    return {
        "source": {"file_count": source_count, "bytes": source_bytes},
        "legacy_extracted": {"file_count": legacy_count, "bytes": legacy_bytes},
        "v2_extracted": {"file_count": v2_count, "bytes": v2_bytes},
        "quarantine": {
            "file_count": len(quarantine_files),
            "bytes": sum(item.stat().st_size for item in quarantine_files),
        },
        "temporary_parts": {
            "file_count": len(part_files),
            "paths": [rel(item) for item in sorted(part_files)],
        },
    }


def build_summary(plan: dict[str, Any], plan_path: Path, root: Path) -> dict[str, Any]:
    verify = collector.verify_collection(plan, root)
    ledger_path = root / "ledger.jsonl"
    ledger = collector.read_ledger(ledger_path)
    active = collector.active_accepts(ledger)
    expected_ids = {str(item["object_id"]) for item in plan["objects"]}
    current_plan_hash = str(plan["plan_sha256"])
    active_expected = [
        row
        for oid, row in active.items()
        if oid in expected_ids and str(row.get("plan_sha256")) == current_plan_hash
    ]

    missing_model_dates: list[dict[str, str]] = []
    objects_with_missing_tmp: list[dict[str, Any]] = []
    objects_with_anomalies: list[dict[str, Any]] = []
    parser_commits: collections.Counter[str] = collections.Counter()
    event_counts = collections.Counter(str(row.get("event") or "") for row in ledger)
    current_event_counts = collections.Counter(
        str(row.get("event") or "")
        for row in ledger
        if str(row.get("plan_sha256") or "") == current_plan_hash
    )

    source_bytes = 0
    extracted_bytes = 0
    station_runs = 0
    model_dates = 0
    missing_tmp = 0
    anomalies = 0
    reused = 0
    retry_count = 0
    objects_with_retries = 0
    for row in active_expected:
        source_bytes += int(row.get("downloaded_size", 0))
        extracted_bytes += int(row.get("extracted_size", 0))
        station_runs += int(row.get("station_run_count", 0))
        model_dates += int(row.get("model_date_count", 0))
        parser_commits[str(row.get("parser_version_commit") or "unavailable")] += 1
        if bool(row.get("source_reused_without_download")):
            reused += 1
        attempts = int(row.get("download_attempts", 0))
        if attempts > 1:
            objects_with_retries += 1
            retry_count += attempts - 1
        for value in row.get("missing_model_dates", []):
            missing_model_dates.append(
                {"object_id": str(row.get("object_id")), "model_date": str(value)}
            )
        row_missing = int(row.get("temperature_missing_value_count", 0))
        row_anomaly = int(row.get("temperature_source_anomaly_count", 0))
        missing_tmp += row_missing
        anomalies += row_anomaly
        if row_missing:
            objects_with_missing_tmp.append(
                {"object_id": str(row.get("object_id")), "count": row_missing}
            )
        if row_anomaly:
            objects_with_anomalies.append(
                {"object_id": str(row.get("object_id")), "count": row_anomaly}
            )

    binding = (
        collector.load_json(root / "plan_binding.json")
        if (root / "plan_binding.json").is_file()
        else None
    )
    supersession = (
        collector.load_json(root / "plan_supersession_binding.json")
        if (root / "plan_supersession_binding.json").is_file()
        else None
    )
    files = file_inventory(root)
    expected_source_bytes = int(plan["expected_source_bytes"])
    expected_object_count = int(plan["object_count"])
    standard_horizon_count = 25
    forecast_cell_count = station_runs * standard_horizon_count
    numeric_forecast_cell_count = forecast_cell_count - missing_tmp

    invariants = {
        "strict_verifier_complete": bool(verify.get("complete")),
        "active_current_plan_count_matches": len(active_expected) == expected_object_count,
        "active_acceptance_unambiguous": len(active) == expected_object_count,
        "active_source_bytes_match_plan": source_bytes == expected_source_bytes,
        "source_file_count_matches_plan": files["source"]["file_count"] == expected_object_count,
        "v2_file_count_matches_plan": files["v2_extracted"]["file_count"] == expected_object_count,
        "no_temporary_parts": files["temporary_parts"]["file_count"] == 0,
        "plan_binding_valid": bool(verify.get("plan_binding_valid")),
    }
    verdict = "PASS" if all(invariants.values()) else "INCOMPLETE_OR_FAIL"

    return {
        "schema_version": 1,
        "generated_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "verdict": verdict,
        "local_only": True,
        "plan": {
            "path": rel(plan_path),
            "plan_sha256": current_plan_hash,
            "serialized_file_sha256": collector.sha256_file(plan_path),
            "object_count": expected_object_count,
            "expected_source_bytes": expected_source_bytes,
            "event_date_start": plan["event_date_start"],
            "event_date_end": plan["event_date_end"],
            "collection_scope": plan.get("collection_scope"),
            "availability_certified": plan.get("availability_certified"),
        },
        "strict_verifier": verify,
        "invariants": invariants,
        "ledger": {
            "path": rel(ledger_path),
            "row_count": len(ledger),
            "event_counts": dict(sorted(event_counts.items())),
            "current_plan_event_counts": dict(sorted(current_event_counts.items())),
            "active_all_plan_count": len(active),
            "active_current_plan_expected_count": len(active_expected),
            "active_event_counts": dict(
                sorted(collections.Counter(str(row.get("event") or "") for row in active_expected).items())
            ),
            "active_parser_version_commit_counts": dict(sorted(parser_commits.items())),
            "active_source_reused_without_download_count": reused,
            "active_fresh_download_count": len(active_expected) - reused,
            "active_download_retry_count": retry_count,
            "active_objects_with_retries": objects_with_retries,
        },
        "coverage": {
            "source_bytes": source_bytes,
            "v2_extracted_bytes_from_active_ledger": extracted_bytes,
            "station_run_count": station_runs,
            "standard_horizon_count": standard_horizon_count,
            "forecast_cell_count": forecast_cell_count,
            "numeric_forecast_cell_count": numeric_forecast_cell_count,
            "model_date_count_sum": model_dates,
            "missing_model_date_count": len(missing_model_dates),
            "missing_model_dates": missing_model_dates,
            "temperature_missing_value_count": missing_tmp,
            "objects_with_temperature_missing_values": objects_with_missing_tmp,
            "temperature_source_anomaly_count": anomalies,
            "objects_with_temperature_source_anomalies": objects_with_anomalies,
        },
        "files": files,
        "bindings": {
            "plan_binding": binding,
            "plan_supersession_binding": supersession,
        },
        "program": {
            "path": rel(Path(__file__)),
            "sha256": collector.sha256_file(Path(__file__)),
            "collector_path": rel(Path(collector.__file__)),
            "collector_sha256": collector.sha256_file(Path(collector.__file__)),
            "git_head": collector.git_commit(),
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plan", type=Path, default=DEFAULT_PLAN)
    parser.add_argument("--root", type=Path, default=DEFAULT_ROOT)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--allow-incomplete", action="store_true")
    args = parser.parse_args()

    plan_path = args.plan.resolve()
    root = args.root.resolve()
    output = args.output.resolve()
    plan = collector.load_json(plan_path)
    collector.verify_plan(plan)
    summary = build_summary(plan, plan_path, root)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps(summary, indent=2, sort_keys=True))
    if summary["verdict"] == "PASS" or args.allow_incomplete:
        return 0
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
