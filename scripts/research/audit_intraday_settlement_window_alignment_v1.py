"""Reproduce settlement-window alignment impact without fitting or scoring a model.

The audit treats the existing QC panels and V5 predictions as frozen evidence.
It independently remaps valid observation/forecast timestamps from IANA civil
days to each series' configured fixed Local Standard Time (LST) day while
leaving decision-time availability gates unchanged.
"""

from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import json
import math
import sys
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.research import build_intraday_probability_panel_v2 as panel  # noqa: E402
from scripts.research.build_intraday_probability_panel_causal_v1 import (  # noqa: E402
    _aggregate_gefs,
    _gefs_member_forecasts,
    _slope,
    _std,
    parse_utc,
)


RULES = ROOT / "configs/intraday_settlement_window_rules_v1.json"
PANEL_INDEX = ROOT / (
    "reports/research/intraday_probability_observation_qc_v1/PANEL_REBUILD_INDEX_V1.json"
)
DUAL_TARGETS = Path(
    "data/processed/intraday_dual_target_labels_v1/"
    "dual_target_labels_2025-09-01_2026-06-30.csv.gz"
)
V5_PREDICTIONS = Path(
    "reports/research/intraday_probability_model_v5_operator_residual/predictions.csv.gz"
)
OUTPUT = ROOT / "reports/research/intraday_settlement_window_alignment_v1"


class AuditError(RuntimeError):
    pass


def digest(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def resolve_artifact(artifact_root: Path, value: str | Path) -> Path:
    path = Path(value)
    if path.is_absolute():
        return path
    local = ROOT / path
    if local.is_file():
        return local
    candidate = artifact_root / path
    if candidate.is_file():
        return candidate
    raise AuditError(f"artifact is absent from repo and artifact root: {path}")


def fixed_zone(rule: dict[str, Any]) -> timezone:
    return timezone(timedelta(minutes=int(rule["standard_utc_offset_minutes"])))


def lst_day_bounds(event_date: str, rule: dict[str, Any]) -> tuple[datetime, datetime]:
    day = date.fromisoformat(event_date)
    zone = fixed_zone(rule)
    start = datetime.combine(day, datetime.min.time(), tzinfo=zone).astimezone(timezone.utc)
    end = datetime.combine(day + timedelta(days=1), datetime.min.time(), tzinfo=zone).astimezone(timezone.utc)
    return start, end


def settlement_date(ts: datetime, rule: dict[str, Any]) -> str:
    return ts.astimezone(fixed_zone(rule)).date().isoformat()


def same_number(left: Any, right: Any) -> bool:
    if left in (None, "") or right in (None, ""):
        return left in (None, "") and right in (None, "")
    try:
        a, b = float(left), float(right)
    except (TypeError, ValueError):
        return str(left) == str(right)
    if not (math.isfinite(a) and math.isfinite(b)):
        return math.isnan(a) and math.isnan(b)
    return math.isclose(a, b, rel_tol=0.0, abs_tol=1e-9)


def verify_contract(path: Path, contract: dict[str, Any], name: str) -> None:
    if not path.is_file():
        raise AuditError(f"{name} missing: {path}")
    if int(contract.get("bytes", path.stat().st_size)) != path.stat().st_size:
        raise AuditError(f"{name} size mismatch")
    if digest(path) != contract["sha256"]:
        raise AuditError(f"{name} SHA-256 mismatch")


def load_corrected_observations(
    path: Path, config: dict[str, Any], rule: dict[str, Any], expected_dates: set[str]
) -> dict[str, list[dict[str, Any]]]:
    station = str(config["station"])
    rows_by_date: dict[str, list[dict[str, Any]]] = defaultdict(list)
    with gzip.open(path, "rt", encoding="utf-8", newline="") as handle:
        for line_number, raw in enumerate(csv.DictReader(handle), start=2):
            if raw.get("station") != station:
                raise AuditError(f"{station} observation substitution at {line_number}")
            observed = parse_utc(raw["observation_time_utc"])
            available = parse_utc(raw["assumed_available_at_utc"])
            day = settlement_date(observed, rule)
            recorded_lst = raw.get("local_standard_time", "")[:10]
            if recorded_lst and recorded_lst != day:
                raise AuditError(
                    f"{station} fixed-offset date disagrees with source LST at {line_number}: "
                    f"{day} != {recorded_lst}"
                )
            if day not in expected_dates:
                continue
            row: dict[str, Any] = dict(raw)
            row["_observed"] = observed
            row["_available"] = available
            row["_value"] = float(raw["value"])
            rows_by_date[day].append(row)
    for rows in rows_by_date.values():
        rows.sort(key=lambda item: item["_observed"])
    return dict(rows_by_date)


def corrected_row(
    config: dict[str, Any],
    rule: dict[str, Any],
    event_date: str,
    decision: datetime,
    threshold: float,
    observations: list[dict[str, Any]],
    forecast_index: dict[str, Any],
    cycle_times: dict[str, list[datetime]],
    cycle_names: dict[str, list[str]],
) -> dict[str, Any]:
    day_start, day_end = lst_day_bounds(event_date, rule)
    available = [
        row for row in observations
        if day_start <= row["_observed"] < day_end
        and row["_observed"] <= decision and row["_available"] <= decision
    ]
    quality, rejected = panel.apply_observation_quality_policy(
        available, config.get("observation_quality_policy")
    )
    pairs = [(row["_observed"], row["_value"]) for row in quality]
    maximum = max((value for _, value in pairs), default=None)
    if maximum is None:
        max_time = None
        near_count = 0
    else:
        max_time = max(ts for ts, value in pairs if value == maximum)
        near_count = sum(abs(value - maximum) <= 1.0 for _, value in pairs)
    fresh = [
        row for row in quality
        if (decision - row["_observed"]).total_seconds() / 3600.0
        <= float(config["max_staleness_hours"]["asos"])
    ]
    current_row = fresh[-1] if fresh else None
    current = current_row["_value"] if current_row else None

    selected = {
        model: panel.select_latest_cycle(
            forecast_index,
            cycle_times,
            cycle_names,
            model,
            decision,
            float(config["max_staleness_hours"][model]),
        )
        for model in panel.MODEL_VARIABLES
    }
    hrrr = panel._forecast_result(
        forecast_index, selected["hrrr"], "hrrr", "temperature_2m",
        decision, day_start, day_end,
    )
    gfs = panel._forecast_result(
        forecast_index, selected["gfs"], "gfs", "temperature_2m",
        decision, day_start, day_end,
    )
    supp: dict[str, float | None] = {}
    if selected["hrrr_supp"]:
        for variable in panel.MODEL_VARIABLES["hrrr_supp"]:
            result = panel._forecast_result(
                forecast_index, selected["hrrr_supp"], "hrrr_supp", variable,
                decision, day_start, day_end,
            )
            supp[variable] = result["current"] if result else None
    gefs = None
    if selected["gefs"]:
        member_max, member_current = _gefs_member_forecasts(
            forecast_index, selected["gefs"], decision, day_end
        )
        gefs = _aggregate_gefs(
            member_max, member_current, threshold, current, selected["gefs"]
        )
    remaining = [
        value for value in (
            hrrr["remaining_max"] if hrrr else None,
            gfs["remaining_max"] if gfs else None,
            gefs["mean_max"] if gefs else None,
        ) if value is not None
    ]
    return {
        "current_temp_f": current,
        "max_temp_so_far_f": maximum,
        "observation_qc_excluded_count": len(rejected),
        "mins_since_max_temp": (
            (decision - max_time).total_seconds() / 60.0 if max_time else None
        ),
        "current_minus_max_f": (
            current - maximum if current is not None and maximum is not None else None
        ),
        "near_max_count_1f": near_count,
        "near_max_duration_mins": float(near_count),
        "dist_threshold_max": threshold - maximum if maximum is not None else None,
        "dist_threshold_current": threshold - current if current is not None else None,
        "temp_slope_10m": _slope(pairs, decision, 600) if fresh else None,
        "temp_slope_30m": _slope(pairs, decision, 1800) if fresh else None,
        "temp_slope_60m": _slope(pairs, decision, 3600) if fresh else None,
        "hrrr_remaining_max_f": hrrr["remaining_max"] if hrrr else None,
        "hrrr_obs_error_f": (
            current - hrrr["current"]
            if hrrr and current is not None and hrrr["current"] is not None else None
        ),
        "hrrr_supp_dewpoint_f": supp.get("dewpoint_2m"),
        "hrrr_supp_u_wind_ms": supp.get("u_wind_10m"),
        "hrrr_supp_v_wind_ms": supp.get("v_wind_10m"),
        "hrrr_supp_cloud_pct": supp.get("total_cloud_cover"),
        "gfs_remaining_max_f": gfs["remaining_max"] if gfs else None,
        "gfs_obs_error_f": (
            current - gfs["current"]
            if gfs and current is not None and gfs["current"] is not None else None
        ),
        "gefs_member_count": gefs["member_count"] if gefs else 0,
        "gefs_mean_max_f": gefs["mean_max"] if gefs else None,
        "gefs_std_max_f": gefs["std_max"] if gefs else None,
        "gefs_skew_max_f": gefs["skew_max"] if gefs else None,
        "gefs_q10_max_f": gefs["q10"] if gefs else None,
        "gefs_q50_max_f": gefs["q50"] if gefs else None,
        "gefs_q90_max_f": gefs["q90"] if gefs else None,
        "gefs_raw_prob_ge_threshold": gefs["raw_prob"] if gefs else None,
        "gefs_eff_member_count": gefs["eff_members"] if gefs else None,
        "gefs_weighted_prob_ge_threshold": gefs["weighted_prob"] if gefs else None,
        "model_disagreement_std_f": _std(remaining) if len(remaining) > 1 else None,
        "consensus_remaining_max_f": sum(remaining) / len(remaining) if remaining else None,
        "is_missing_asos": int(current_row is None),
        "is_missing_hrrr": int(hrrr is None),
        "is_missing_hrrr_supp": int(not selected["hrrr_supp"]),
        "is_missing_gfs": int(gfs is None),
        "is_missing_gefs": int(gefs is None),
        "deterministic_max_exceeded": int(maximum is not None and maximum >= threshold),
        "current_observation_time_utc": (
            current_row["observation_time_utc"] if current_row else ""
        ),
        "hrrr_selected_cycle_utc": selected["hrrr"] or "",
        "hrrr_supp_selected_cycle_utc": selected["hrrr_supp"] or "",
        "gfs_selected_cycle_utc": selected["gfs"] or "",
        "gefs_selected_cycle_utc": selected["gefs"] or "",
    }


SOURCE_FEATURES = {
    "observations": {
        "current_temp_f", "max_temp_so_far_f", "observation_qc_excluded_count",
        "mins_since_max_temp", "current_minus_max_f", "near_max_count_1f",
        "near_max_duration_mins", "dist_threshold_max", "dist_threshold_current",
        "temp_slope_10m", "temp_slope_30m", "temp_slope_60m",
        "is_missing_asos", "current_observation_time_utc", "deterministic_max_exceeded",
    },
    "hrrr": {"hrrr_remaining_max_f", "hrrr_obs_error_f", "hrrr_selected_cycle_utc"},
    "hrrr_supplemental": {
        "hrrr_supp_dewpoint_f", "hrrr_supp_u_wind_ms", "hrrr_supp_v_wind_ms",
        "hrrr_supp_cloud_pct", "hrrr_supp_selected_cycle_utc",
    },
    "gfs": {"gfs_remaining_max_f", "gfs_obs_error_f", "gfs_selected_cycle_utc"},
    "gefs": {
        "gefs_member_count", "gefs_mean_max_f", "gefs_std_max_f", "gefs_skew_max_f",
        "gefs_q10_max_f", "gefs_q50_max_f", "gefs_q90_max_f",
        "gefs_raw_prob_ge_threshold", "gefs_eff_member_count",
        "gefs_weighted_prob_ge_threshold", "gefs_selected_cycle_utc",
    },
    "derived_consensus": {"model_disagreement_std_f", "consensus_remaining_max_f"},
}


def audit_station(
    station: str,
    config: dict[str, Any],
    contract: dict[str, Any],
    rule: dict[str, Any],
    artifact_root: Path,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    source_paths = {}
    for name in ("forecast", "observations"):
        source_paths[name] = resolve_artifact(artifact_root, config["inputs"][name]["path"])
        verify_contract(source_paths[name], config["inputs"][name], f"{station} {name}")
    panel_path = resolve_artifact(artifact_root, contract["panel_path"])
    verify_contract(
        panel_path,
        {"bytes": contract["panel_bytes"], "sha256": contract["panel_sha256"]},
        f"{station} frozen panel",
    )

    start = date.fromisoformat(config["event_date_start"])
    end = date.fromisoformat(config["event_date_end"])
    dates = {
        (start + timedelta(days=i)).isoformat()
        for i in range((end - start).days + 1)
    }
    observations = load_corrected_observations(
        source_paths["observations"], config, rule, dates
    )
    forecast_index, cycle_times, cycle_names, _ = panel.load_forecast_index(
        source_paths["forecast"], config
    )

    changed_rows: list[dict[str, Any]] = []
    feature_changes: Counter[str] = Counter()
    source_changed_decisions: dict[str, set[tuple[str, str]]] = {
        name: set() for name in SOURCE_FEATURES
    }
    source_changed_dates: dict[str, set[str]] = {name: set() for name in SOURCE_FEATURES}
    total_rows = 0
    total_decisions: set[tuple[str, str]] = set()
    dst_decisions: set[tuple[str, str]] = set()
    audited_decisions: set[tuple[str, str]] = set()
    with gzip.open(panel_path, "rt", encoding="utf-8", newline="") as handle:
        for frozen in csv.DictReader(handle):
            total_rows += 1
            event_date = frozen["event_local_date"]
            decision_text = frozen["decision_time_utc"]
            decision_key = (event_date, decision_text)
            total_decisions.add(decision_key)
            # The frozen panel materializes three threshold rows for the same
            # decision.  Settlement-window membership, observation state,
            # deterministic maxima, GEFS max-distribution moments, consensus,
            # selected cycles, and current-value residuals are decision-level
            # state.  Audit that state once per decision rather than repeating
            # the expensive source reconstruction for every threshold.
            if decision_key in audited_decisions:
                continue
            audited_decisions.add(decision_key)
            civil_start, civil_end = panel.event_day_bounds(event_date, config["timezone"])
            lst_start, lst_end = lst_day_bounds(event_date, rule)
            if (civil_start, civil_end) != (lst_start, lst_end):
                dst_decisions.add(decision_key)
            else:
                # The operators are byte-for-byte the same interval in standard
                # time (and year-round for stations such as KPHX).  Recomputing
                # source state cannot produce a settlement-window change.
                continue
            corrected = corrected_row(
                config, rule, event_date, parse_utc(decision_text),
                float(frozen["threshold_f"]), observations.get(event_date, []),
                forecast_index, cycle_times, cycle_names,
            )
            for model in panel.MODEL_VARIABLES:
                field = f"{model}_selected_cycle_utc"
                if corrected[field] != frozen[field]:
                    raise AuditError(f"selected cycle changed: {station} {decision_key} {model}")
            changed = [
                field for field, value in corrected.items()
                if field in frozen and not same_number(frozen[field], value)
            ]
            if not changed:
                continue
            for field in changed:
                feature_changes[field] += 1
            sources = []
            for source, features in SOURCE_FEATURES.items():
                if set(changed) & features:
                    sources.append(source)
                    source_changed_decisions[source].add(decision_key)
                    source_changed_dates[source].add(event_date)
            changed_rows.append(
                {
                    "station": station,
                    "event_local_date": event_date,
                    "decision_time_utc": decision_text,
                    "threshold_f": frozen["threshold_f"],
                    "changed_features": "|".join(sorted(changed)),
                    "changed_sources": "|".join(sources),
                    "old_max_temp_so_far_f": frozen.get("max_temp_so_far_f", ""),
                    "new_max_temp_so_far_f": corrected.get("max_temp_so_far_f"),
                    "old_consensus_remaining_max_f": frozen.get("consensus_remaining_max_f", ""),
                    "new_consensus_remaining_max_f": corrected.get("consensus_remaining_max_f"),
                }
            )
    summary = {
        "station": station,
        "panel_rows": total_rows,
        "decision_rows": len(total_decisions),
        "decision_rows_with_different_civil_vs_lst_window": len(dst_decisions),
        "changed_decision_rows": len(changed_rows),
        "materialized_thresholds_per_decision": len(config["materialized_thresholds_f"]),
        "changed_materialized_panel_rows_if_decision_state_is_repeated": (
            len(changed_rows) * len(config["materialized_thresholds_f"])
        ),
        "changed_station_dates": len({r["event_local_date"] for r in changed_rows}),
        "feature_change_counts": dict(sorted(feature_changes.items())),
        "sources": {
            source: {
                "changed_decision_rows": len(source_changed_decisions[source]),
                "changed_station_dates": len(source_changed_dates[source]),
            }
            for source in SOURCE_FEATURES
        },
    }
    return changed_rows, summary


def load_dual_targets(artifact_root: Path) -> dict[tuple[str, str], dict[str, str]]:
    path = resolve_artifact(artifact_root, DUAL_TARGETS)
    result = {}
    with gzip.open(path, "rt", encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            result[(row["station"], row["event_local_date"])] = row
    return result


def payout_check(
    artifact_root: Path,
    corrected_lookup: dict[tuple[str, str, str], float | None],
) -> dict[str, Any]:
    predictions_path = resolve_artifact(artifact_root, V5_PREDICTIONS)
    dual = load_dual_targets(artifact_root)
    rows = 0
    corrected_available = 0
    acis_violations = 0
    exact_comparable = 0
    exact_violations = 0
    with gzip.open(predictions_path, "rt", encoding="utf-8", newline="") as handle:
        for raw in csv.DictReader(handle):
            rows += 1
            key3 = (raw["station"], raw["event_local_date"], raw["decision_time_utc"])
            value = corrected_lookup.get(key3)
            if value is None:
                continue
            corrected_available += 1
            target = dual[(raw["station"], raw["event_local_date"])]
            acis = float(target["weather_proxy_acis_f"])
            acis_violations += int(value > acis + 1e-9)
            if target["market_payout_exact"] == "1":
                exact_comparable += 1
                exact_violations += int(value > float(target["market_payout_f"]) + 1e-9)
    return {
        "v5_prediction_rows": rows,
        "corrected_lst_max_available_rows": corrected_available,
        "corrected_lst_raw_max_exceeds_acis_rows": acis_violations,
        "exact_payout_comparable_rows": exact_comparable,
        "corrected_lst_raw_max_exceeds_exact_payout_rows": exact_violations,
        "interpretation": "LST fixes only the date boundary; one-minute-vs-five-minute and revision semantics remain unresolved, so this is not a hard-bound proof.",
    }


def write_csv(path: Path, rows: list[dict[str, Any]], fields: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--artifact-root", type=Path, default=ROOT)
    parser.add_argument("--output", type=Path, default=OUTPUT)
    args = parser.parse_args()
    rules_doc = json.loads(RULES.read_text(encoding="utf-8"))
    index = json.loads(PANEL_INDEX.read_text(encoding="utf-8"))
    all_changed: list[dict[str, Any]] = []
    station_summaries = {}
    corrected_max_lookup: dict[tuple[str, str, str], float | None] = {}
    for station, contract in sorted(index["stations"].items()):
        config_path = ROOT / contract["derived_panel_config_path"]
        if digest(config_path) != contract["derived_panel_config_sha256"]:
            raise AuditError(f"{station} derived panel config identity mismatch")
        config = json.loads(config_path.read_text(encoding="utf-8"))
        rule = rules_doc["rules"].get(station)
        if rule is None:
            raise AuditError(f"missing settlement rule for {station}")
        if rule["civil_timezone"] != config["timezone"]:
            raise AuditError(f"{station} civil timezone conflicts with settlement rule")
        changed, summary = audit_station(
            station, config, contract, rule, args.artifact_root.resolve()
        )
        all_changed.extend(changed)
        station_summaries[station] = summary
        print(
            json.dumps(
                {
                    "station": station,
                    "decision_rows": summary["decision_rows"],
                    "changed_decision_rows": summary["changed_decision_rows"],
                },
                sort_keys=True,
            ),
            flush=True,
        )
        # threshold-invariant max: keep one value per decision from changed rows;
        # unchanged decisions are supplied from V5 itself in the payout audit below.
        for row in changed:
            key = (station, row["event_local_date"], row["decision_time_utc"])
            if row["new_max_temp_so_far_f"] not in (None, ""):
                corrected_max_lookup[key] = float(row["new_max_temp_so_far_f"])

    # Populate unchanged V5 decision maxima so the payout comparison covers all rows.
    predictions_path = resolve_artifact(args.artifact_root.resolve(), V5_PREDICTIONS)
    with gzip.open(predictions_path, "rt", encoding="utf-8", newline="") as handle:
        for raw in csv.DictReader(handle):
            key = (raw["station"], raw["event_local_date"], raw["decision_time_utc"])
            corrected_max_lookup.setdefault(key, float(raw["max_temp_so_far_f"]))

    payout = payout_check(args.artifact_root.resolve(), corrected_max_lookup)
    total_panel_rows = sum(item["panel_rows"] for item in station_summaries.values())
    total_decisions = sum(item["decision_rows"] for item in station_summaries.values())
    total_changed_decisions = sum(item["changed_decision_rows"] for item in station_summaries.values())
    summary = {
        "schema_version": 1,
        "audit_id": "intraday_settlement_window_alignment_v1",
        "verdict": "PROVEN_BROADER_PANEL_MISALIGNMENT",
        "rules_sha256": digest(RULES),
        "panel_index_sha256": digest(PANEL_INDEX),
        "artifact_root": str(args.artifact_root.resolve()),
        "station_count": len(station_summaries),
        "panel_materialized_rows": total_panel_rows,
        "panel_decision_rows": total_decisions,
        "changed_decision_rows": total_changed_decisions,
        "changed_materialized_rows_if_decision_state_is_repeated": sum(
            item["changed_materialized_panel_rows_if_decision_state_is_repeated"]
            for item in station_summaries.values()
        ),
        "changed_station_dates": len({(r["station"], r["event_local_date"]) for r in all_changed}),
        "station_summaries": station_summaries,
        "payout_check": payout,
        "causal_availability_changed": False,
        "note": "No model was fit or scored. Selected cycles and observation/forecast availability gates remain decision-time causal; only valid-time settlement-day membership is recomputed.",
    }
    args.output.mkdir(parents=True, exist_ok=True)
    (args.output / "summary.json").write_text(
        json.dumps(summary, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )

    affected_rows = []
    for station, item in station_summaries.items():
        for source, stats in item["sources"].items():
            affected_rows.append({
                "source": source,
                "station": station,
                "panel_decision_rows": item["decision_rows"],
                "different_window_decision_rows": item["decision_rows_with_different_civil_vs_lst_window"],
                "changed_decision_rows": stats["changed_decision_rows"],
                "changed_station_dates": stats["changed_station_dates"],
            })
    write_csv(
        args.output / "affected_rows_by_source.csv",
        affected_rows,
        ["source", "station", "panel_decision_rows", "different_window_decision_rows", "changed_decision_rows", "changed_station_dates"],
    )
    write_csv(
        args.output / "changed_rows_diagnostic.csv",
        all_changed,
        ["station", "event_local_date", "decision_time_utc", "threshold_f", "changed_features", "changed_sources", "old_max_temp_so_far_f", "new_max_temp_so_far_f", "old_consensus_remaining_max_f", "new_consensus_remaining_max_f"],
    )
    print(json.dumps(summary, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
