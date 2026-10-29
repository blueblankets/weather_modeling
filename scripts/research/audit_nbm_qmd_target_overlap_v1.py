"""Metadata-only QMD 0-18h versus fixed-LST target interval audit."""
from __future__ import annotations

import argparse
import hashlib
import json
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path

EXPERIMENT = "nbm_post_rrfs_transition_source_feasibility_v1"
RULES = Path("configs/intraday_settlement_window_rules_v1.json")
REPORT = Path("reports/research") / EXPERIMENT
OUTPUT = REPORT / "QMD_TARGET_OVERLAP_AUDIT.json"


def parse_utc(value: str) -> datetime:
    value = value[:-1] + "+00:00" if value.endswith("Z") else value
    result = datetime.fromisoformat(value)
    if result.tzinfo is None:
        raise ValueError("UTC timestamps must include a timezone")
    return result.astimezone(timezone.utc)


def interval_relationship(target_start, target_end, source_start, source_end) -> dict:
    if target_end <= target_start or source_end <= source_start:
        raise ValueError("interval ends must be after starts")
    overlap_start, overlap_end = max(target_start, source_start), min(target_end, source_end)
    overlap = max(0, (overlap_end - overlap_start).total_seconds() / 3600)
    before = max(0, (min(target_end, source_start) - target_start).total_seconds() / 3600)
    after = max(0, (target_end - max(target_start, source_end)).total_seconds() / 3600)
    source_before = max(0, (min(target_start, source_end) - source_start).total_seconds() / 3600)
    source_after = max(0, (source_end - max(target_end, source_start)).total_seconds() / 3600)
    stamp = lambda value: value.isoformat().replace("+00:00", "Z")
    return {
        "nominal_overlap_hours": overlap,
        "nominal_target_uncovered_before_source_hours": before,
        "nominal_target_uncovered_after_source_hours": after,
        "nominal_source_overhang_before_target_hours": source_before,
        "nominal_source_overhang_after_target_hours": source_after,
        "full_target_interval_covered": source_start <= target_start and source_end >= target_end,
        "exact_target_interval_match": source_start == target_start and source_end == target_end,
        "overlap_start_utc": stamp(overlap_start) if overlap else None,
        "overlap_end_utc": stamp(overlap_end) if overlap else None,
    }


def build_audit(root: Path) -> dict:
    rules_path, smoke_path = root / RULES, root / REPORT / "SOURCE_SMOKE.json"
    quantile_path = root / REPORT / "QMD_QUANTILE_INDEX_AUDIT.json"
    rules_bytes, smoke_bytes, quantile_bytes = (
        rules_path.read_bytes(), smoke_path.read_bytes(), quantile_path.read_bytes()
    )
    rules, smoke = json.loads(rules_bytes), json.loads(smoke_bytes)
    quantile = json.loads(quantile_bytes)
    if rules["window_operator"] != "fixed_local_standard_time" or rules["interval_convention"] != "[event_date 00:00 LST, next_event_date 00:00 LST)":
        raise ValueError("unexpected settlement interval policy")
    qmd = next(row for row in smoke["objects"] if row.get("product") == "qmd" and row.get("lead_hours") == 18)
    start, end = parse_utc(smoke["source_cycle_utc"]), parse_utc(smoke["valid_time_utc"])
    hours = (end - start).total_seconds() / 3600
    if hours != int(qmd["lead_hours"]):
        raise ValueError("QMD issue-to-valid interval does not match its lead")
    index_path = root / REPORT / qmd["index_local_path"]
    index_hash = hashlib.sha256(index_path.read_bytes()).hexdigest()
    if index_hash.lower() != qmd["index_local_sha256"].lower() or index_hash.lower() != quantile["index"]["sha256"].lower():
        raise ValueError("QMD index identity mismatch")
    event_day = date.fromisoformat(smoke["source_cycle_utc"][:10])
    stations = {}
    for station, rule in sorted(rules["rules"].items()):
        offset = int(rule["standard_utc_offset_minutes"])
        target_start = datetime.combine(event_day, time.min, timezone.utc) - timedelta(minutes=offset)
        target_end = target_start + timedelta(hours=24)
        stations[station] = {
            "series_ticker": rule["series_ticker"],
            "civil_timezone": rule["civil_timezone"],
            "standard_utc_offset_minutes": offset,
            "settlement_window_semantics_status": rule["window_semantics_status"],
            "revision_policy_status": rule["revision_policy_status"],
            "event_date_start_utc": target_start.isoformat().replace("+00:00", "Z"),
            "next_event_date_start_utc": target_end.isoformat().replace("+00:00", "Z"),
            **interval_relationship(target_start, target_end, start, end),
        }
    digest = lambda value: hashlib.sha256(value).hexdigest()
    return {
        "schema_version": 1,
        "experiment_id": EXPERIMENT,
        "board_task_id": 23,
        "researcher": "Researcher 3",
        "audit_type": "metadata_only_nominal_interval_geometry",
        "source_regime": "pre_transition_metadata_only",
        "event_date": event_day.isoformat(),
        "source_field": "TMP:2 m above ground:0-18 hour max fcst",
        "source_cycle_utc": smoke["source_cycle_utc"],
        "source_valid_time_utc": smoke["valid_time_utc"],
        "source_nominal_interval": {
            "start_utc": start.isoformat().replace("+00:00", "Z"),
            "end_utc": end.isoformat().replace("+00:00", "Z"),
            "duration_hours": hours,
            "convention": "[issue time, valid time) for geometric arithmetic only",
            "endpoint_semantics_proven": False,
        },
        "inputs": {
            "settlement_rules_path": RULES.as_posix(),
            "settlement_rules_sha256": digest(rules_bytes),
            "source_smoke_path": smoke_path.relative_to(root).as_posix(),
            "source_smoke_sha256": digest(smoke_bytes),
            "qmd_index_path": index_path.relative_to(root).as_posix(),
            "qmd_index_sha256": index_hash,
            "quantile_audit_path": quantile_path.relative_to(root).as_posix(),
            "quantile_audit_sha256": digest(quantile_bytes),
        },
        "station_windows": stations,
        "forecast_grid_values_read": False,
        "targets_or_labels_read": False,
        "market_data_or_quotes_read": False,
        "predictions_or_scores_produced": False,
        "post_transition_lineage_established": False,
        "first_public_or_local_accepted_receipt_established": False,
        "full_fixed_lst_24_hour_target_covered": False,
        "interpretation_limitations": [
            "This is nominal clock-time overlap, not proof of QMD statistical-processing endpoint semantics.",
            "The 0-18h maximum is not interchangeable with the full 24h fixed-LST daily-high target.",
            "No post-transition lineage, accepted receipt, representativeness, forecast skill, or market value is established.",
            "Any event-time feature requires a causal accepted-input receipt and a separate predeclared evaluation."
        ],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[2])
    parser.add_argument("--output", type=Path, default=None)
    args = parser.parse_args()
    root = args.root.resolve()
    result = build_audit(root)
    output = args.output.resolve() if args.output else root / OUTPUT
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({station: row["nominal_overlap_hours"] for station, row in result["station_windows"].items()}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
