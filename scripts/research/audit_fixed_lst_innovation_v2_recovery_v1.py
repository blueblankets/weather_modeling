"""Independent acceptance audit for the complete fixed-LST Innovation V2 rerun."""

from __future__ import annotations

import csv
import gzip
import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT.parent
sys.path.insert(0, str(ROOT))
from scripts.research import recover_fixed_lst_innovation_v2_sources_v1 as recovery  # noqa: E402


REPORT = ROOT / "reports/research/fixed_lst_innovation_v2_recovery_v1"
EVALUATION = REPORT / "evaluation"
PRIOR = (
    ROOT
    / "reports/research/intraday_settlement_window_alignment_v1/innovation_v2"
)
OLD_EXPERIMENT = SOURCE / "reports/research/intraday_probability_residual_innovation_v2"


def read_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_bytes())


def read_rows(path: Path) -> list[dict[str, str]]:
    with gzip.open(path, "rt", newline="") as handle:
        return list(csv.DictReader(handle))


def row_key(row: dict[str, Any]) -> tuple[str, str, str]:
    return tuple(
        str(row[field])
        for field in ("station", "event_local_date", "decision_time_utc")
    )


def unique_map(rows: list[dict[str, Any]], expected: int) -> dict[tuple[str, str, str], dict[str, Any]]:
    result = {row_key(row): row for row in rows}
    if len(rows) != len(result) or len(result) != expected:
        raise AssertionError(f"expected {expected} unique row keys, found {len(rows)}/{len(result)}")
    return result


def previous_cache_path(request: recovery.FrozenRequest) -> Path:
    digest = recovery.hashlib.sha256(request.request_key.encode("ascii")).hexdigest()
    return (
        SOURCE
        / "data/raw/intraday_probability_residual_innovation_v2/native_forecast_cache"
        / request.kind
        / digest[:2]
        / f"{digest}.json.gz"
    )


def audit_absence(requests: list[recovery.FrozenRequest]) -> dict[str, Any]:
    local_paths = [previous_cache_path(request) for request in requests]
    if any(path.exists() for path in local_paths):
        raise AssertionError("a frozen missing request unexpectedly exists in the historical cache")
    cloud_base = (
        SOURCE
        / "data/external/google_cloud/kalshi-weather-research-noaa-native-20260712"
        / "intraday-data-foundation-v1"
    )
    sources = {
        "gfs": cloud_base
        / "gfs-gdex-every-cycle-v1/attempts/20260729T195654Z-gfs-gdex-every-cycle-v1-1"
        / "data/gfs_gdex",
        "gefs": cloud_base
        / "gefs-operational-every-cycle-v1/attempts/20260729T191134Z-gefs-operational-every-cycle-v1-1"
        / "data/gefs_operational",
    }
    evidence = {}
    for kind, root in sources.items():
        progress_path = root / "progress.json"
        ledger_path = root / "terminal_records.jsonl"
        progress = read_json(progress_path)
        ledger = ledger_path.read_bytes()
        if progress["history_end_utc"] != "2026-06-30T18:00:00Z":
            raise AssertionError(f"unexpected {kind} project-cloud mirror horizon")
        if recovery.SOURCE_CYCLE.encode("ascii") in ledger or b"20260716T0600" in ledger:
            raise AssertionError(f"target cycle unexpectedly exists in {kind} project-cloud mirror")
        evidence[kind] = {
            "history_end_utc": progress["history_end_utc"],
            "progress_path": progress_path.relative_to(SOURCE).as_posix(),
            "progress_sha256": recovery.sha256_file(progress_path),
            "terminal_ledger_path": ledger_path.relative_to(SOURCE).as_posix(),
            "terminal_ledger_bytes": len(ledger),
            "terminal_ledger_sha256": recovery.sha256_bytes(ledger),
            "target_cycle_present": False,
        }
    return {
        "historical_cache_paths_checked": len(local_paths),
        "historical_cache_paths_present": 0,
        "project_cloud_mirror": evidence,
        "note": (
            "The identity-bound downloaded project-cloud ledgers end at 2026-06-30; "
            "the private bucket rejected unauthenticated live listing with HTTP 401."
        ),
    }


def audit_recovery(requests: list[recovery.FrozenRequest]) -> dict[str, Any]:
    manifest_path = REPORT / "SOURCE_RECOVERY_MANIFEST.json"
    manifest = read_json(manifest_path)
    if (
        manifest["verdict"] != "PASS_ALL_32_EXACT_RECORDS_RECOVERED"
        or manifest["record_count"] != 32
        or manifest["gfs_record_count"] != 1
        or manifest["gefs_record_count"] != 31
    ):
        raise AssertionError("recovery manifest does not prove exact 32-record completeness")
    records = []
    for request in requests:
        path = recovery.record_path(REPORT, request)
        records.append(recovery.validate_existing_record(path, request, ROOT))
    raw_files = [path for path in recovery.RAW_ROOT.rglob("*") if path.is_file()]
    parts = [path for path in REPORT.rglob("*.part")] + [
        path for path in recovery.RAW_ROOT.rglob("*.part")
    ]
    if parts or len(raw_files) != 64:
        raise AssertionError("raw recovery file count or partial-file invariant failed")
    return {
        "manifest_path": manifest_path.relative_to(ROOT).as_posix(),
        "manifest_sha256": recovery.sha256_file(manifest_path),
        "accepted_records": len(records),
        "raw_files": len(raw_files),
        "raw_bytes": sum(path.stat().st_size for path in raw_files),
        "raw_sha256_set_sha256": recovery.sha256_bytes(
            recovery.canonical_bytes(
                sorted((path.relative_to(ROOT).as_posix(), recovery.sha256_file(path)) for path in raw_files)
            )
        ),
        "part_files": 0,
        "extractor": manifest["extractor"],
    }


def audit_previously_accepted_sources() -> dict[str, Any]:
    old = read_json(PRIOR / "SOURCE_GAP_MANIFEST.json")["inputs"]
    new = read_json(EVALUATION / "manifest.json")["inputs"]
    marker = "data\\raw\\intraday_probability_residual_innovation_v2\\native_forecast_cache"
    old_cache = {path: value for path, value in old.items() if marker in path}
    new_cache = {path: value for path, value in new.items() if marker in path}
    if len(old_cache) != 29233 or old_cache != new_cache:
        raise AssertionError("previously accepted historical source identities changed")
    return {
        "unchanged_historical_source_records": len(old_cache),
        "identity_set_sha256": recovery.sha256_bytes(recovery.canonical_bytes(old_cache)),
    }


def audit_rows() -> dict[str, Any]:
    ledger = read_json(EVALUATION / "ROW_LEDGER.json")
    source_audit = read_json(EVALUATION / "SOURCE_WINDOW_AUDIT.json")
    manifest = read_json(EVALUATION / "manifest.json")
    audit = read_json(EVALUATION / "AUDIT.json")
    if source_audit["required_requests"] != 29265 or source_audit["missing_requests"]:
        raise AssertionError("full request surface is not complete")
    ledger_map = unique_map(ledger["rows"], 393)
    if ledger["universe_rows"] != 393 or ledger["computed_rows"] != 393:
        raise AssertionError("full row ledger is not complete")
    if any(not row["computed"] or row["missing_requests"] for row in ledger_map.values()):
        raise AssertionError("complete ledger contains an incomplete row")
    predictions = unique_map(read_rows(EVALUATION / "predictions.csv.gz"), 393)
    scores = unique_map(read_rows(EVALUATION / "audited_scores.csv.gz"), 393)
    if set(ledger_map) != set(predictions) or set(predictions) != set(scores):
        raise AssertionError("393-row artifact key sets differ")
    if manifest["rows"] != 393 or audit["rows"] != 393:
        raise AssertionError("evaluation manifest/audit row count differs from 393")
    return {
        "request_count": 29265,
        "missing_request_count": 0,
        "ledger_rows": 393,
        "unique_ledger_keys": 393,
        "prediction_rows": 393,
        "audited_score_rows": 393,
        "manifest_verdict": manifest["verdict"],
    }


def audit_invariants_and_matched_diagnostic() -> dict[str, Any]:
    surface_contract = read_json(OLD_EXPERIMENT / "FRESH_LABEL_BLIND_SURFACE.json")["output"]
    original_surface = unique_map(read_rows(SOURCE / surface_contract["path"]), 393)
    new_surface = unique_map(read_rows(EVALUATION / "predictions.csv.gz"), 393)
    scored_manifest = read_json(OLD_EXPERIMENT / "fresh_scored_outputs/manifest.json")
    original_scores = unique_map(
        read_rows(
            OLD_EXPERIMENT
            / "fresh_scored_outputs/fresh_scored_predictions.csv.gz"
        ),
        393,
    )
    new_scores = unique_map(read_rows(EVALUATION / "audited_scores.csv.gz"), 393)
    if set(original_surface) != set(new_surface) or set(original_scores) != set(new_scores):
        raise AssertionError("original and recovered 393-row key sets differ")
    invariant_fields = [
        "observation_time_utc",
        "current_temp_f",
        "temp_slope_30m",
        "temp_slope_60m",
        "hrrr_cycle_utc",
        "gfs_cycle_utc",
        "gefs_cycle_utc",
        "aligned_hrrr_model_temp_f",
        "aligned_hrrr_obs_error_f",
        "aligned_gfs_model_temp_f",
        "aligned_gfs_obs_error_f",
        "source_product",
        "source_artifact_sha256",
        "hrrr_innovation_f",
        "gfs_innovation_f",
    ]
    for key in original_surface:
        for field in invariant_fields:
            if original_surface[key][field] != new_surface[key][field]:
                raise AssertionError(f"invariant changed: {key} {field}")
        if float(original_scores[key]["label_max_temp_f"]) != float(
            new_scores[key]["label_max_temp_f"]
        ):
            raise AssertionError(f"label changed: {key}")
    prior_rows = unique_map(read_rows(PRIOR / "audited_scores.csv.gz"), 392)
    expected_prior_keys = set(new_scores) - {("KDEN", "2026-07-16", "2026-07-16T11:00:00Z")}
    if set(prior_rows) != expected_prior_keys:
        raise AssertionError("prior matched diagnostic is not the exact 392-row subset")
    fields = [f"{arm}_{metric}" for arm in ("c0", "h", "g", "hg") for metric in ("crps", "mae", "coverage50", "coverage90")]
    maximum_difference = 0.0
    for key, prior in prior_rows.items():
        for field in fields:
            maximum_difference = max(
                maximum_difference, abs(float(prior[field]) - float(new_scores[key][field]))
            )
    if maximum_difference > 1e-12:
        raise AssertionError("the 392 shared audited scores were not reproduced exactly")
    prior_audit = read_json(PRIOR / "AUDIT.json")
    current_audit = read_json(EVALUATION / "AUDIT.json")
    missing_key = ("KDEN", "2026-07-16", "2026-07-16T11:00:00Z")
    comparison = {
        "verdict": "PASS_EXACT_392_REPRODUCTION_AND_COMPLETE_393_EXTENSION",
        "prior_rows": 392,
        "complete_rows": 393,
        "shared_score_maximum_absolute_difference": maximum_difference,
        "added_row": new_scores[missing_key],
        "prior_392_comparisons": prior_audit["corrected_comparisons"],
        "complete_393_comparisons": current_audit["corrected_comparisons"],
    }
    recovery.atomic_write(
        REPORT / "MATCHED_392_COMPARISON.json", recovery.canonical_bytes(comparison)
    )
    return {
        "row_keys_unchanged": 393,
        "invariant_fields": invariant_fields,
        "invariant_values_checked": 393 * len(invariant_fields),
        "labels_unchanged": 393,
        "original_scored_predictions_sha256": scored_manifest["predictions_sha256"],
        "matched_392_score_maximum_absolute_difference": maximum_difference,
    }


def artifact_manifest() -> dict[str, Any]:
    paths = [
        REPORT / "REPORT.md",
        REPORT / "SOURCE_RECOVERY_MANIFEST.json",
        REPORT / "MATCHED_392_COMPARISON.json",
        EVALUATION / "ROW_LEDGER.json",
        EVALUATION / "SOURCE_WINDOW_AUDIT.json",
        EVALUATION / "predictions.csv.gz",
        EVALUATION / "audited_scores.csv.gz",
        EVALUATION / "AUDIT.json",
        EVALUATION / "manifest.json",
    ]
    return {
        path.relative_to(ROOT).as_posix(): {
            "bytes": path.stat().st_size,
            "sha256": recovery.sha256_file(path),
        }
        for path in paths
    }


def main() -> int:
    requests = recovery.load_frozen_requests()
    result = {
        "schema_version": 1,
        "audit_id": "fixed_lst_innovation_v2_recovery_v1",
        "verdict": "PASS_COMPLETE_RECOVERY_AND_EVALUATION_AUDIT",
        "decision": "INCONCLUSIVE_PRIMARY_H_DO_NOT_PROMOTE; REJECT_G_AND_HG",
        "scope": "frozen exposed exact-05 July-August 2026 evaluation",
        "source_absence": audit_absence(requests),
        "recovery": audit_recovery(requests),
        "previously_accepted_sources": audit_previously_accepted_sources(),
        "evaluation": audit_rows(),
        "invariants": audit_invariants_and_matched_diagnostic(),
        "complete_metrics": read_json(EVALUATION / "AUDIT.json")[
            "corrected_comparisons"
        ],
    }
    result["artifacts"] = artifact_manifest()
    output = REPORT / "FINAL_AUDIT.json"
    recovery.atomic_write(output, recovery.canonical_bytes(result))
    print(json.dumps({"verdict": result["verdict"], "output": str(output)}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
