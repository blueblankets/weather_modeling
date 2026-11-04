"""#64: ONE chronologically split-calibration activation test of HRRR #51 head.

All sources are original immutable local Stage1/B/A historical development
data. No downloader/collector, market quotes or production candidate routing.
This score is NOT fresh independent confirmation: the test dates were already
exposed in #51/#56/#63. Refit of previous experiments is not authorized.
"""
from __future__ import annotations

import argparse
import json
import math
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

import score_full_history_feature_family_v1 as family
import score_researcher5_hrrr_signed_geometry_v1 as lineage
import score_researcher5_hrrr_path_gate_v1 as prior_head
import score_researcher5_nonlinear_c1b_v1 as old
from recover_researcher5_frozen_source_v1 import ROOT
from audit_researcher5_hrrr_path_gate_v1 import moving_block_ci


EXPERIMENT = "researcher5_hrrr_calibration_split_v1"
OUT = ROOT / "reports/research" / EXPERIMENT / "scored"
REGISTRY = ROOT / "experiments/registry" / (EXPERIMENT + ".json")
REGISTRY_SHA = "8b7763c6b9e94dd446548de93d0eb7ba3bb4c53b8c94a89e3107d30b00440696"
TEST_KEYS = 42657
FOLDS = 28
GRID = np.arange(40., 111.)
VAL_DAYS = 10
MIN_TRAIN_DAYS = 15
MIN_ACTIVE_VAL_DAYS = 5
MIN_WIN_DAYS = 7
MAX_FOLD_REGRESSIONS = 7
FOLD_BAD_THRESHOLD = 0.005
MAX_WORST_FOLD_DELTA = 0.035
MIN_VAL_BENEFIT = .005


def sha(p: Path):
    return prior_head.sha(p)


def verify_registry():
    data = json.loads(REGISTRY.read_text(encoding="utf-8"))
    if sha(REGISTRY) != REGISTRY_SHA or data["experiment_id"] != EXPERIMENT or data["owner"] != "Researcher 5" or data["search_limit"] != 1:
        raise RuntimeError("post-preregistration content drift: hard stop")
    if not (MIN_TRAIN_DAYS == 15 and VAL_DAYS == 10 and MIN_ACTIVE_VAL_DAYS == 5 and MIN_WIN_DAYS == 7 and MIN_VAL_BENEFIT == .005):
        raise RuntimeError("registered reliability selector implementation drift")
    if not (prior_head.ALPHA == 25 and len(prior_head.A_FEATURES) == 4 and np.array_equal(prior_head.GRID, GRID)):
        raise RuntimeError("original physical HRRR head architecture changed")
    return data


def dates_for_head(cal: list[dict], timezone_name: str, first_test_utc: datetime):
    """Strict label release then original distinct station event-date order."""
    eligible = [i for i, r in enumerate(cal) if prior_head.label_available(timezone_name, r["date"]) <= first_test_utc]
    unique = sorted({cal[i]["date"] for i in eligible})
    v = unique[-VAL_DAYS:]
    t = unique[:-VAL_DAYS]
    return eligible, t, v


def split_activation(decisions: list[str], x: np.ndarray, residual_scores: np.ndarray):
    """Apply only registered date-mean CRPS evidence from final ten V dates."""
    if len(decisions) != len(x) or len(decisions) != len(residual_scores):
        raise RuntimeError("calibration V label/input length differs")
    days = sorted(set(decisions))
    if len(days) != VAL_DAYS:
        return {"active": False, "reason": "fewer_than_10_validation_dates", "validation_dates": len(days)}
    stats = []
    for d in days:
        ix = [i for i, dd in enumerate(decisions) if dd == d]
        vals = residual_scores[ix]
        stats.append({"date": d, "mean_delta_crps_f": float(np.mean(vals)),
                      "has_physical_A": bool(np.any(x[ix, 0] != 0.))})
    gated = sum(row["has_physical_A"] for row in stats)
    wins = sum(row["mean_delta_crps_f"] < -1e-12 for row in stats)
    first = float(np.mean([s["mean_delta_crps_f"] for s in stats[:5]]))
    last = float(np.mean([s["mean_delta_crps_f"] for s in stats[5:]]))
    mean = float(np.mean([s["mean_delta_crps_f"] for s in stats]))
    active = bool(gated >= MIN_ACTIVE_VAL_DAYS and wins >= MIN_WIN_DAYS and
                  mean <= -MIN_VAL_BENEFIT and first < -1e-12 and last < -1e-12)
    return {"active": active, "reason": "validation_pass" if active else "insufficient_chronological_validation_skill",
            "validation_dates": len(days), "A_gated_validation_dates": gated,
            "date_wins": wins, "mean_delta_crps_f": mean,
            "first_five_date_mean_delta_crps_f": first,
            "last_five_date_mean_delta_crps_f": last,
            "by_validation_date": stats}


def summarize(all_rows: list[dict], fold_records: list[dict], lineage_receipt: dict, comparisons: dict):
    result = old.summarize(all_rows, fold_records)
    good = result["verdict"] == "ADVANCE_FRESH_CONFIRMATION_ONLY"
    regressions = [f for f in fold_records if f["delta_crps_f"] > FOLD_BAD_THRESHOLD + 1e-12]
    worst = max((f["delta_crps_f"] for f in fold_records), default=0.)
    fold_safe = len(regressions) <= MAX_FOLD_REGRESSIONS and worst <= MAX_WORST_FOLD_DELTA + 1e-12
    result["verdict"] = "ADVANCE_FRESH_CONFIRMATION_ONLY" if good and fold_safe else "NO_ADVANCE"
    result.update({
        "experiment_id": EXPERIMENT,
        "status": "EXPOSED_RETROSPECTIVE_DEVELOPMENT_ONLY",
        "registered_original_numerical_gates_pass": bool(good),
        "registered_additional_fold_risk_gate_pass": bool(fold_safe),
        "fold_regression_threshold_f": FOLD_BAD_THRESHOLD,
        "fold_regressions_above_threshold": len(regressions),
        "registered_max_fold_regressions": MAX_FOLD_REGRESSIONS,
        "worst_fold_delta_crps_f": float(worst),
        "registered_max_worst_fold_delta_f": MAX_WORST_FOLD_DELTA,
        "folds_with_any_positive_delta": sum(f["delta_crps_f"] > 1e-9 for f in fold_records),
        "active_folds": sum(f["head_activated_for_test"] for f in fold_records),
        "head_fit_train_min_dates": MIN_TRAIN_DAYS,
        "head_validation_last_distinct_dates": VAL_DAYS,
        "inherited_head_alpha": prior_head.ALPHA,
        "source_lineage_preflight": lineage_receipt,
        "frozen_parent_comparison": comparisons,
        "future_accepted_event_and_outcome_dates": 0,
        "fresh_confirmation": False,
        "operational_baseline_changed": False,
        "B_original_model_selection_uses_full_calibration_dates": True,
        "V_is_independent_from_new_head_fit_not_B_scale_selection": True,
        "authorized_to_pursue_production_promotion": False,
    })
    dates = old.event_date_means(all_rows, "delta_crps_f")
    result["seven_observed_date_moving_block_bootstrap"] = moving_block_ci(dates)
    if len(all_rows) != TEST_KEYS or len(fold_records) != FOLDS:
        raise RuntimeError("frozen B scored population changed")
    for st in sorted(result["stations"]):
        station_rows = [r for r in all_rows if r["station"] == st]
        result["stations"][st]["active_test_decisions"] = sum(r["gate_active"] == "1" for r in station_rows)
        result["stations"][st]["calendar_dates"] = len({r["event_local_date"] for r in station_rows})
    result["by_civil_local_time"] = {}
    for name, lo, hi in (("early_05_09", 5, 10), ("mid_10_13", 10, 14), ("late_14_19", 14, 20)):
        subset = [r for r in all_rows if lo <= int(r["local_time"][:2]) < hi]
        result["by_civil_local_time"][name] = {
            "decisions": len(subset), "candidate_minus_B_crps_f": old.mean_station_date(subset, "delta_crps_f"),
            "activated_fraction": float(np.mean([r["gate_active"] == "1" for r in subset]))}
    result["threshold_brier_diagnostics"] = {}
    for threshold in (65, 75, 85, 95):
        brier_b, brier_c, observed = [], [], []
        for row in all_rows:
            target = float(float(row["label_max_temp_f"]) >= threshold)
            a = float(row["b_location_f"])
            c = float(row["candidate_survival_40_to_110_f"].split("|")[threshold-40])
            scale = float(row["b_scale_f"])
            bp = 1. / (1. + math.exp(-max(-40., min(40., (a-threshold)/scale))))
            brier_b.append((bp-target)**2)
            brier_c.append((c-target)**2)
            observed.append(target)
        result["threshold_brier_diagnostics"][str(threshold)] = {
            "baseline_brier": float(np.mean(brier_b)),
            "candidate_brier": float(np.mean(brier_c)),
            "observed_rate": float(np.mean(observed))}
    return result


def run(preflight_only: bool):
    spec = verify_registry()
    if (OUT / "manifest.json").is_file():
        raise RuntimeError("locked single development candidate already scored; refuse rerun")
    cfg, a_meta = lineage.prepare_sources()
    base, bc, _, folds, _, rows, side_b, _, _, _, b_features = family.prepare(cfg, "B")
    parent = old.read_original()
    needed = set()
    for f in folds:
        for kind in ("calibration_dates", "test_dates"):
            for r in base.rows_for_dates(rows[f["station"]], f[kind]):
                needed.add((f["station"], r["date"], r["time"]))
    a = lineage.collect_a(needed, a_meta["output"]["fields"])
    proof = lineage.read_verified_A_B_lineage(needed, a, rows)
    receipt = {
        "status": "SOURCE_PREFLIGHT_SAME_ISSUED_HRRR_CYCLE_ASSUMED_NOT_REAL_RECEIPT",
        "source_A_sha256": sha(lineage.A_CSV), "source_B_sha256": sha(lineage.B_CSV),
        "frozen_B_predictions_sha256": sha(old.B_PREDICTIONS),
        "original_29_model_feature_order_frozen": True,
        "source_A_B_proof": proof,
        "source_cal_and_test_decision_keys": len(needed),
        "raw_source_downloads": False,
    }
    if preflight_only:
        return receipt
    v5 = base.V5
    alphas = list(map(float, cfg["model"]["ridge_alphas"]))
    start, stop, step = map(float, cfg["model"]["scale_grid_degf"])
    scales = np.arange(start, stop + step / 2, step)
    scored = []
    fold_reports = []
    seen = set()
    parity = {"location_f": 0., "scale_f": 0., "crps_f": 0., "label_f": 0.}
    for f in folds:
        st, fid = f["station"], int(f["fold_id"])
        train = [r for r in rows[st] if r["date"] < min(f["calibration_dates"])]
        cal = base.rows_for_dates(rows[st], f["calibration_dates"])
        test = base.rows_for_dates(rows[st], f["test_dates"])
        train, _ = family.append_family(train, side_b, b_features)
        cal, _ = family.append_family(cal, side_b, b_features)
        test, _ = family.append_family(test, side_b, b_features)
        tr, ca, te = v5.arrays(train), v5.arrays(cal), v5.arrays(test)
        B, scale, _ = v5.choose_candidate(tr, ca, GRID, scales, alphas)
        cal_b = v5.candidate_location(ca, v5.predict_ridge(ca["features"], B))
        test_b = v5.candidate_location(te, v5.predict_ridge(te["features"], B))
        b_score = v5.crps_rows(v5.target_survival(te["labels"], GRID), v5.logistic(test_b, GRID, scale))
        for i, row in enumerate(test):
            key = (st, fid, row["date"], row["time"])
            original = parent[key]
            diffs = {"location_f": abs(float(test_b[i]) - float(original["candidate_location_f"])),
                     "scale_f": abs(float(scale) - float(original["candidate_scale_f"])),
                     "crps_f": abs(float(b_score[i]) - float(original["candidate_crps_degf"])),
                     "label_f": abs(float(te["labels"][i]) - float(original["label_max_temp_f"]))}
            for field, value in diffs.items():
                parity[field] = max(parity[field], value)
                if not math.isfinite(value) or value > 1e-7:
                    raise RuntimeError(f"frozen original B changed on {key} {field}: {value}")
            if key in seen:
                raise RuntimeError("duplicate key in original frozen B folds")
            seen.add(key)
        first_test = min(datetime.fromisoformat(r["time"].replace("Z", "+00:00")).astimezone(timezone.utc) for r in test)
        zone = bc["stations"][st]["timezone"]
        eligible, tdates, vdates = dates_for_head(cal, zone, first_test)
        cal_x = prior_head.matrix_for(cal, a, zone)
        test_x = prior_head.matrix_for(test, a, zone)
        no_head_reason = None
        train_count = 0
        select = {"active": False, "reason": "not_enough_training_or_validation_dates",
                  "validation_dates": len(vdates)}
        beta = np.zeros(5, dtype=float)
        if len(tdates) >= MIN_TRAIN_DAYS and len(vdates) == VAL_DAYS:
            train_ids = [i for i in eligible if cal[i]["date"] in set(tdates)]
            val_ids = [i for i in eligible if cal[i]["date"] in set(vdates)]
            train_count = len(train_ids)
            if not train_ids or not val_ids or max(cal[i]["date"] for i in train_ids) >= min(cal[i]["date"] for i in val_ids):
                raise RuntimeError("calibration T/V chronological isolation failed")
            beta = prior_head.fit_head(cal_x[train_ids], ca["labels"][train_ids] - cal_b[train_ids],
                                       [ca["dates"][i] for i in train_ids], v5.date_weights)
            val_candidate, _ = prior_head.location_adjust(cal_b[val_ids], ca["maximum"][val_ids], cal_x[val_ids], beta)
            truth = v5.target_survival(ca["labels"][val_ids], GRID)
            v_b = v5.crps_rows(truth, v5.logistic(cal_b[val_ids], GRID, scale))
            v_c = v5.crps_rows(truth, v5.logistic(val_candidate, GRID, scale))
            select = split_activation([ca["dates"][i] for i in val_ids], cal_x[val_ids], v_c - v_b)
        else:
            select.update({"T_distinct_dates": len(tdates), "V_distinct_dates": len(vdates)})
        active = bool(select["active"])
        if active:
            candidate_location, addition = prior_head.location_adjust(test_b, te["maximum"], test_x, beta)
        else:
            candidate_location, addition = test_b.copy(), np.zeros(len(test), dtype=float)
        cand_survival = v5.logistic(candidate_location, GRID, scale)
        candidate_score = v5.crps_rows(v5.target_survival(te["labels"], GRID), cand_survival)
        fold_rows = []
        for i, row in enumerate(test):
            key = (st, fid, row["date"], row["time"])
            prior = parent[key]
            y = float(te["labels"][i])
            active_row = bool(active and test_x[i, 0] != 0.)
            item = {
                "station": st, "fold_id": fid, "event_local_date": row["date"],
                "decision_time_utc": row["time"], "local_time": prior["local_time"],
                "label_max_temp_f": y, "gate_active": "1" if active_row else "0",
                "fold_head_activated": "1" if active else "0",
                "A_correction_f": float(addition[i]),
                "b_location_f": float(test_b[i]), "candidate_location_f": float(candidate_location[i]),
                "b_scale_f": float(scale), "candidate_scale_f": float(scale),
                "b_crps_f": float(b_score[i]), "candidate_crps_f": float(candidate_score[i]),
                "delta_crps_f": float(candidate_score[i]-b_score[i]),
                "b_absolute_error_f": abs(y-float(test_b[i])),
                "candidate_absolute_error_f": abs(y-float(candidate_location[i])),
                "candidate_survival_40_to_110_f": "|".join(f"{float(q):.9f}" for q in cand_survival[i]),
            }
            if not active_row and (item["A_correction_f"] != 0. or item["candidate_crps_f"] != item["b_crps_f"]):
                raise RuntimeError("failed exact frozen B fallback on inactive/nonphysical row")
            scored.append(item)
            fold_rows.append(item)
        fold_info = {"station": st, "fold_id": fid, "test_rows": len(test),
                     "test_dates": len(set(te["dates"])),
                     "calibration_rows": len(cal), "calibration_dates": len(set(ca["dates"])),
                     "calibration_rows_label_ready_before_test": len(eligible),
                     "head_training_distinct_dates": len(tdates), "head_training_rows": train_count,
                     "head_validation_distinct_dates": len(vdates),
                     "calibration_latest_label_not_ready_count": len(cal)-len(eligible),
                     "validation_rule": select,
                     "head_activated_for_test": active,
                     "head_coefficients_fit_only_on_T": [float(x) for x in beta],
                     "original_B_alpha": float(B["alpha"]), "original_B_scale": float(scale),
                     "first_test_decision_utc": first_test.isoformat(),
                     "gate_count": sum(row["gate_active"] == "1" for row in fold_rows),
                     "delta_crps_f": old.mean_station_date(fold_rows, "delta_crps_f")}
        fold_reports.append(fold_info)
        print(f"TEST {st} f{fid} cal={len(set(ca['dates']))} T={len(tdates)} V={len(vdates)} head={int(active)} delta={fold_info['delta_crps_f']:+.5f}F", flush=True)
    if len(scored) != TEST_KEYS or len(seen) != TEST_KEYS or seen != set(parent) or len(fold_reports) != FOLDS:
        raise RuntimeError("42,657 original benchmark keys/folds not preserved")
    result = summarize(scored, fold_reports, receipt, {"frozen_original_B": {"keys": TEST_KEYS, "folds": FOLDS, "max_diffs": parity}})
    OUT.mkdir(parents=True, exist_ok=True)
    csv_path = OUT / "scored_rows.csv.gz"
    old.write_gzip(csv_path, scored)
    metrics_path = OUT / "metrics.json"
    metrics_path.write_bytes((json.dumps(result, sort_keys=True, indent=2) + "\n").encode())
    receipt.update({"B_exact_parity": parity, "source_B_exact_key_count": TEST_KEYS,
                    "experiment_registry_sha256": sha(REGISTRY)})
    manifest = {"experiment_id": EXPERIMENT, "status": "EXPOSED_DEVELOPMENT_NO_PRODUCTION_PROMOTION",
                "verdict": result["verdict"], "preregistration_sha256": sha(REGISTRY),
                "scorer_sha256": sha(Path(__file__)), "source_proof": receipt,
                "metrics_sha256": sha(metrics_path), "predictions_sha256": sha(csv_path),
                "decision_count": len(scored), "folds": len(fold_reports),
                "source_outcomes_authoritative": False, "fresh_independent_confirmation": False,
                "no_data_download_or_collection": True}
    (OUT / "manifest.json").write_bytes((json.dumps(manifest, sort_keys=True, indent=2) + "\n").encode())
    print(json.dumps({"verdict": result["verdict"],
                      "candidate_minus_B_crps_f": result["equal_station_date_candidate_minus_b_crps_f"],
                      "bootstrap_95pct_ci": result["station_date_bootstrap_95pct_ci"],
                      "active_folds": result["active_folds"],
                      "station_improvements": result["station_point_improvement_count"],
                      "fold_risk_pass": result["registered_additional_fold_risk_gate_pass"]}, indent=2))
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--preflight-only", action="store_true")
    group.add_argument("--score", action="store_true")
    args = parser.parse_args()
    outcome = run(preflight_only=args.preflight_only)
    if args.preflight_only:
        print(json.dumps(outcome, indent=2))
