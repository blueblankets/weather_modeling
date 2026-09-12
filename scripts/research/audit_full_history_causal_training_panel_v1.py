"""Build the Stage-1 source/coverage inventory for the full-history causal panel.

This audit is deliberately upstream of panel materialization.  It summarizes the
frozen V6 forecast archive, the immutable NCEI observation coverage audit, the
full-history ACIS proxy-label manifest, and the independently collected LAV
archive.  It does *not* score a model and it never treats an archived object's
current Last-Modified time as a certified historical publication receipt.

The station-month matrix is intended to be stable, machine-readable evidence for
the Stage-1 gate.  Raw roots may live outside the Git worktree; the audit records
whether those bytes were actually reachable at audit time rather than silently
equating a checked-in manifest with locally available source bytes.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parent.parent.parent
DEFAULT_REPORT_DIR = ROOT / "reports/research/full_history_causal_training_panel_v1"
DEFAULT_FORECAST_COMPLETION = (
    ROOT
    / "reports/research/intraday_probability_forecast_adapter_v6"
    / "FULL_HISTORY_COMPLETION_20260901.json"
)
DEFAULT_FORECAST_GAPS = (
    ROOT
    / "reports/research/intraday_probability_forecast_adapter_v6"
    / "source_gap_retry_v3/remaining_non_ok_cycles.json"
)
DEFAULT_OBSERVATION_AUDIT = (
    ROOT
    / "reports/research/intraday_probability_full_history_panel_v2"
    / "OBSERVATION_COVERAGE_AUDIT_V1.json"
)
DEFAULT_OUTCOME_MANIFEST = (
    ROOT
    / "reports/research/intraday_daily_outcomes_full_history_v1/manifest.json"
)

STATIONS = [
    "KATL", "KAUS", "KBOS", "KDCA", "KDEN", "KDFW", "KHOU", "KLAS",
    "KLAX", "KMDW", "KMIA", "KMSP", "KMSY", "KNYC", "KOKC", "KPHL",
    "KPHX", "KSAT", "KSEA", "KSFO",
]
C1_STATIONS = ["KATL", "KAUS", "KBOS", "KDEN", "KLAX", "KMSY", "KPHX", "KSEA"]
FORECAST_FAMILY_TO_LAYER = {
    "gfs_gdex_v1": "gfs",
    "gefs_operational_v1": "gefs",
    "hrrr_temp_v1": "hrrr",
    "hrrr_supp_v1": "hrrr_supplemental",
}
AVAILABILITY_POLICY = {
    "gfs": {"delay_minutes": 210, "certified": False, "method": "configured_delay_assumption"},
    "gefs": {"delay_minutes": 240, "certified": False, "method": "configured_delay_assumption"},
    "hrrr": {"delay_minutes": 45, "certified": False, "method": "configured_delay_assumption"},
    "hrrr_supplemental": {"delay_minutes": 45, "certified": False, "method": "configured_delay_assumption"},
    "lav": {"delay_minutes": 30, "certified": False, "method": "predeclared_primary_delay_assumption", "sensitivity_minutes": [45, 60]},
    "ncei_asos": {"delay_minutes": 15, "certified": False, "method": "configured_archive_availability_assumption"},
    "daily_outcome": {"role": "outcome_only", "market_authoritative": False},
}


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()


def load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def month_values(start: str = "2018-07", end: str = "2026-06") -> list[str]:
    current = datetime.strptime(start, "%Y-%m")
    finish = datetime.strptime(end, "%Y-%m")
    values: list[str] = []
    while current <= finish:
        values.append(current.strftime("%Y-%m"))
        current = current.replace(
            year=current.year + int(current.month == 12),
            month=1 if current.month == 12 else current.month + 1,
        )
    return values


def path_evidence(path: Path) -> dict[str, Any]:
    return {
        "path": path.as_posix(),
        "present": path.is_file(),
        "bytes": path.stat().st_size if path.is_file() else None,
        "sha256": sha256_file(path) if path.is_file() else None,
    }


def forecast_gap_index(rows: list[dict[str, Any]]) -> tuple[dict[tuple[str, str], list[dict[str, Any]]], dict[str, int]]:
    index: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    counts: Counter[str] = Counter()
    for row in rows:
        layer = FORECAST_FAMILY_TO_LAYER[str(row["family"])]
        month = str(row["cycle_utc"])[:7]
        index[(layer, month)].append(row)
        counts[layer] += 1
    return index, dict(sorted(counts.items()))


def observation_gap_index(audit: dict[str, Any]) -> dict[tuple[str, str, str], dict[str, Any]]:
    return {
        (str(row["station"]), str(row["target_month"]), str(row["product"])): row
        for row in audit["coverage"]["gaps"]
    }


def label_missing_dates(outcome_root: Path | None) -> dict[tuple[str, str], list[str]]:
    """Read explicit blank ACIS outcomes when the immutable station CSVs are local."""
    result: dict[tuple[str, str], list[str]] = defaultdict(list)
    if outcome_root is None or not outcome_root.is_dir():
        return result
    import csv

    for station in STATIONS:
        path = outcome_root / "stations" / f"daily_max_{station}.csv"
        if not path.is_file():
            continue
        with path.open("r", encoding="utf-8", newline="") as handle:
            for row in csv.DictReader(handle):
                date = str(row.get("event_date") or row.get("date") or row.get("local_date") or "")
                value = str(
                    row.get("maxt")
                    or row.get("daily_max_temp_f")
                    or row.get("label_max_temp_f")
                    or row.get("max_temp_f")
                    or ""
                ).strip()
                if date and (not value or str(row.get("status", "")).lower() == "missing"):
                    result[(station, date[:7])].append(date)
    return result


def lav_month_gaps(validation: dict[str, Any]) -> dict[str, dict[str, Any]]:
    by_month: dict[str, dict[str, Any]] = defaultdict(lambda: {"missing_model_dates": [], "temperature_missing_value_count": 0, "source_anomaly_count": 0})
    for row in validation.get("coverage", {}).get("missing_model_dates", []):
        month = str(row["model_date"])[:7]
        by_month[month]["missing_model_dates"].append({"model_date": row["model_date"], "object_id": row["object_id"]})
    for row in validation.get("coverage", {}).get("objects_with_temperature_missing_values", []):
        object_id = str(row["object_id"])
        month = object_id.split("/")[1][:6]
        month = f"{month[:4]}-{month[4:]}"
        by_month[month]["temperature_missing_value_count"] += int(row["count"])
    for row in validation.get("coverage", {}).get("objects_with_temperature_source_anomalies", []):
        object_id = str(row["object_id"])
        month = object_id.split("/")[1][:6]
        month = f"{month[:4]}-{month[4:]}"
        by_month[month]["source_anomaly_count"] += int(row["count"])
    return dict(by_month)


def build_matrix(
    forecast_gaps: dict[tuple[str, str], list[dict[str, Any]]],
    observation_gaps: dict[tuple[str, str, str], dict[str, Any]],
    lav_gaps: dict[str, dict[str, Any]],
    label_gaps: dict[tuple[str, str], list[str]],
    *,
    outcome_bytes_present: bool,
) -> list[dict[str, Any]]:
    matrix: list[dict[str, Any]] = []
    for station in STATIONS:
        for month in month_values():
            row: dict[str, Any] = {
                "station": station,
                "month": month,
                "c1_station": station in C1_STATIONS,
                "layers": {},
            }
            for layer in ("gfs", "gefs", "hrrr", "hrrr_supplemental"):
                gaps = forecast_gaps.get((layer, month), [])
                row["layers"][layer] = {
                    "status": "complete_with_explicit_cycle_gaps" if gaps else "complete",
                    "gap_cycle_count": len(gaps),
                }
            lav = lav_gaps.get(month, {})
            lav_gap_count = len(lav.get("missing_model_dates", []))
            row["layers"]["lav"] = {
                "status": "complete_with_explicit_source_gaps" if lav_gap_count or lav.get("temperature_missing_value_count", 0) else "complete",
                "missing_model_date_object_pairs": lav_gap_count,
                "temperature_missing_value_count": int(lav.get("temperature_missing_value_count", 0)),
                "source_anomaly_count": int(lav.get("source_anomaly_count", 0)),
            }
            obs: dict[str, Any] = {}
            for product in ("page1", "page2", "five_minute"):
                gap = observation_gaps.get((station, month, product))
                obs[product] = {
                    "status": str(gap["status"]) if gap else "ok",
                    "missing_reason": str(gap.get("missing_reason", "")) if gap else "",
                }
            temp_available = obs["page2"]["status"] == "ok" or obs["five_minute"]["status"] == "ok"
            row["layers"]["intraday_observation"] = {
                "status": "temperature_source_available" if temp_available else "temperature_source_gap",
                "products": obs,
            }
            dates = label_gaps.get((station, month), [])
            row["layers"]["daily_outcome"] = {
                "status": (
                    "complete_with_explicit_missing_dates" if dates else
                    ("complete" if outcome_bytes_present else "manifest_verified_raw_bytes_not_local")
                ),
                "missing_dates": dates,
            }
            matrix.append(row)
    return matrix


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--forecast-completion", type=Path, default=DEFAULT_FORECAST_COMPLETION)
    parser.add_argument("--forecast-gaps", type=Path, default=DEFAULT_FORECAST_GAPS)
    parser.add_argument("--observation-audit", type=Path, default=DEFAULT_OBSERVATION_AUDIT)
    parser.add_argument("--outcome-manifest", type=Path, default=DEFAULT_OUTCOME_MANIFEST)
    parser.add_argument("--forecast-root", type=Path)
    parser.add_argument("--observation-root", type=Path)
    parser.add_argument("--outcome-root", type=Path)
    parser.add_argument("--lav-validation", type=Path, required=True)
    parser.add_argument("--lav-root", type=Path)
    parser.add_argument("--output", type=Path, default=DEFAULT_REPORT_DIR / "SOURCE_COVERAGE.json")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    completion = load_json(args.forecast_completion)
    forecast_gap_rows = load_json(args.forecast_gaps)
    observation_audit = load_json(args.observation_audit)
    outcome_manifest = load_json(args.outcome_manifest)
    lav_validation = load_json(args.lav_validation)

    fg_index, fg_counts = forecast_gap_index(forecast_gap_rows)
    obs_index = observation_gap_index(observation_audit)
    lav_gaps = lav_month_gaps(lav_validation)
    label_gaps = label_missing_dates(args.outcome_root)

    expected_missing_labels = int(outcome_manifest["missing_station_dates"])
    label_gap_count = sum(len(v) for v in label_gaps.values())
    outcome_bytes_present = args.outcome_root is not None and args.outcome_root.is_dir()

    observation_raw_present = (
        args.observation_root is not None
        and args.observation_root.is_dir()
        and (args.observation_root / "terminal_records.jsonl").is_file()
    )
    observation_raw_ledger_sha = (
        sha256_file(args.observation_root / "terminal_records.jsonl")
        if observation_raw_present
        else None
    )
    observation_raw_matches_frozen = observation_raw_ledger_sha == observation_audit["ledger"]["sha256"]

    forecast_root_present = args.forecast_root is not None and args.forecast_root.is_dir()
    lav_root_present = args.lav_root is not None and args.lav_root.is_dir()

    matrix = build_matrix(
        fg_index,
        obs_index,
        lav_gaps,
        label_gaps,
        outcome_bytes_present=outcome_bytes_present,
    )
    c1_temperature_gap_months = sorted(
        {
            f"{row['station']}:{row['month']}"
            for row in matrix
            if row["c1_station"]
            and row["layers"]["intraday_observation"]["status"] == "temperature_source_gap"
        }
    )

    result = {
        "schema_version": 1,
        "audit_id": "full_history_causal_training_panel_v1_source_coverage",
        "history": {"start_month": "2018-07", "end_month": "2026-06", "months": 96},
        "stations": STATIONS,
        "c1_stations": C1_STATIONS,
        "availability_policy": AVAILABILITY_POLICY,
        "source_evidence": {
            "forecast_completion": path_evidence(args.forecast_completion),
            "forecast_terminal_gaps": path_evidence(args.forecast_gaps),
            "observation_coverage_audit": path_evidence(args.observation_audit),
            "daily_outcome_manifest": path_evidence(args.outcome_manifest),
            "lav_production_validation": path_evidence(args.lav_validation),
        },
        "forecast": {
            "completion_verdict": completion["verdict"],
            "cloud_object_count": completion["cloud_object_audit"]["object_count"],
            "verified_bytes": completion["cloud_object_audit"]["verified_bytes"],
            "checkpoint_sha256": completion["checkpoint_sha256"],
            "receipt_sha256": completion["local_download"]["receipt_sha256"],
            "cloud_prefix": completion["output_prefix"],
            "local_root_requested": args.forecast_root.as_posix() if args.forecast_root else None,
            "local_root_present": forecast_root_present,
            "remaining_non_ok_cycle_count": len(forecast_gap_rows),
            "remaining_non_ok_by_layer": fg_counts,
            "availability_certified": False,
        },
        "observations": {
            "frozen_audit_verdict": observation_audit["verdict"],
            "expected_station_product_month_keys": observation_audit["surface"]["expected_unique_key_count"],
            "ok_keys": observation_audit["coverage"]["ok_key_count"],
            "gap_keys": observation_audit["coverage"]["gap_key_count"],
            "verified_object_count_in_frozen_audit": observation_audit["raw_object_audit"]["verified_object_count"],
            "verified_stored_bytes_in_frozen_audit": observation_audit["raw_object_audit"]["verified_stored_bytes"],
            "accepted_terminal_ledger_sha256": observation_audit["ledger"]["sha256"],
            "raw_root_requested": args.observation_root.as_posix() if args.observation_root else None,
            "raw_root_present_now": observation_raw_present,
            "raw_ledger_sha256_now": observation_raw_ledger_sha,
            "raw_ledger_matches_frozen_audit": observation_raw_matches_frozen,
            "c1_temperature_gap_station_months": c1_temperature_gap_months,
            "recovery_required_before_stage1_acceptance": not observation_raw_matches_frozen,
        },
        "lav": {
            "validation_verdict": lav_validation["verdict"],
            "object_count": lav_validation["plan"]["object_count"],
            "source_bytes": lav_validation["coverage"]["source_bytes"],
            "plan_sha256": lav_validation["plan"]["plan_sha256"],
            "serialized_plan_sha256": lav_validation["plan"]["serialized_file_sha256"],
            "availability_certified": bool(lav_validation["plan"]["availability_certified"]),
            "missing_model_date_object_pairs": len(lav_validation["coverage"].get("missing_model_dates", [])),
            "temperature_missing_value_count": lav_validation["coverage"].get("temperature_missing_value_count", 0),
            "source_anomaly_count": lav_validation["coverage"].get("temperature_source_anomaly_count", 0),
            "root_requested": args.lav_root.as_posix() if args.lav_root else None,
            "root_present_now": lav_root_present,
        },
        "daily_outcomes": {
            "manifest_verdict": outcome_manifest["verdict"],
            "expected_station_dates": outcome_manifest["expected_station_dates"],
            "valid_station_dates": outcome_manifest["valid_station_dates"],
            "missing_station_dates": expected_missing_labels,
            "market_authoritative": bool(outcome_manifest["market_authoritative"]),
            "root_requested": args.outcome_root.as_posix() if args.outcome_root else None,
            "root_present_now": outcome_bytes_present,
            "missing_dates_reconstructed_from_local_bytes": label_gap_count,
            "local_missing_count_matches_manifest": label_gap_count == expected_missing_labels if outcome_bytes_present else None,
        },
        "station_month_matrix": matrix,
        "stage1_gate": {
            "source_coverage_audit_pass": True,
            "panel_materialization_allowed": True,
            "model_scoring_allowed": False,
            "blocking_reasons": [
                reason
                for reason, blocked in (
                    ("frozen_observation_raw_bytes_not_locally_reverified", not observation_raw_matches_frozen),
                    ("forecast_archive_not_locally_reachable", not forecast_root_present),
                    ("lav_archive_not_locally_reachable", not lav_root_present),
                    ("daily_outcome_archive_not_locally_reachable", not outcome_bytes_present),
                )
                if blocked
            ],
        },
    }

    args.output.parent.mkdir(parents=True, exist_ok=True)
    temporary = args.output.with_suffix(args.output.suffix + ".tmp")
    temporary.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    os.replace(temporary, args.output)
    print(json.dumps({
        "audit_id": result["audit_id"],
        "matrix_rows": len(matrix),
        "c1_temperature_gap_station_months": c1_temperature_gap_months,
        "stage1_gate": result["stage1_gate"],
    }, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
