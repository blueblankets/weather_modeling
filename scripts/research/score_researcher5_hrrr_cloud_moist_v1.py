"""One preregistered HRRR supplementary issued cloud/moisture path correction versus frozen C1+B.

Owner development experiment #51. No source downloads or new weather data.
The frozen benchmark is never modified. Historical as-of is assumed, not
receipt-certified. Historical observations are ACIS proxy, not exact payout.
"""
from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import json
import math
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta, time, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np

import score_full_history_feature_family_v1 as family
import score_researcher5_nonlinear_c1b_v1 as previous
import score_researcher5_hrrr_path_gate_v1 as original_a
import score_researcher5_hrrr_signed_geometry_v1 as source_proof
from audit_researcher5_hrrr_path_gate_v1 import moving_block_ci
from recover_researcher5_frozen_source_v1 import ROOT


EXPERIMENT = "researcher5_hrrr_cloud_moist_path_v1"
REGISTRY = ROOT / "experiments/registry" / (EXPERIMENT + ".json")
OUT = ROOT / "reports/research" / EXPERIMENT / "scored"
SUPP = ROOT / "reports/research" / EXPERIMENT / "lineage/HRRR_SUPP_ISSUED_PATH.csv.gz"
SUPP_MANIFEST = SUPP.parent / "MANIFEST.json"
REGISTRY_SHA = "10a02c0189fa319ff2b0043d1e31dd9ad5befb564105fb412850c3d1dc65259c"
SUPP_SHA = "dfdbf5efabb82583d2f39b639c7e04d170526841004e8dcb6c433d973a8fd4f6"
SUPP_META_SHA = "a3f9152609bd150d6983baef47dced9ec7d2ce84b7af097bdd41f1f2199dc90e"
A_CSV = ROOT / "reports/research/full_history_feature_mechanisms_v1/sidecars/A.csv.gz"
A_MANIFEST = ROOT / "reports/research/full_history_feature_mechanisms_v1/sidecars/A.MANIFEST.json"
B_CSV = ROOT / "reports/research/full_history_feature_mechanisms_v1/sidecars/B.csv.gz"
EXPECTED_A = "1cae3286d4f0891754e79f66aebe21f1225ec272b7df02065e2a8a652b6ceba3"
EXPECTED_B = "4c6cb42ab2a35b5b0a6863c32034444065c2555e94626e17397bf2f75ae88375"
EXPECTED_B_PRED = "1f1cb3b930ff6312bb1ac38926b5b65fd0b7c9def9a52e6d0e9b3c1c7cc7660c"
A_FEATURES = ["hrrr_path_peak_lead_minutes", "hrrr_path_end_minus_peak_f",
              "hrrr_path_next3h_change_f", "hrrr_path_next3h_range_f"]
SUPP_FEATURES = ["cloud_end_minus_start_pct", "cloud_mean_minus_start_pct",
                 "dewpoint_depression_end_minus_start_f"]
GRID = np.arange(40., 111.)
SEED = 20261103
BOOTSTRAPS = 3000
ALPHA = 25.
TOL = 1e-7


def sha(path: Path):
    return previous.sha(path)


def prepare_sources():
    spec = json.loads(REGISTRY.read_text(encoding="utf-8"))
    if sha(REGISTRY) != REGISTRY_SHA or spec["experiment_id"] != EXPERIMENT or spec["owner"] != "Researcher 5" or spec["search_limit"] != 1:
        raise RuntimeError("original preregistration changed")
    if sha(SUPP) != SUPP_SHA or sha(SUPP_MANIFEST) != SUPP_META_SHA:
        raise RuntimeError("pre-score issued-supplemental label-free sidecar changed or was not frozen")
    supp_meta=json.loads(SUPP_MANIFEST.read_text(encoding="utf-8"))
    if (supp_meta.get("status") != "LABEL_FREE_ISSUED_HRRR_CLOUD_MOIST_SOURCE_ONLY_ASSUMED_AVAILABLE_NOT_CERTIFIED"
        or supp_meta["output_sha256"] != SUPP_SHA or supp_meta["output_rows"] != 62472
        or supp_meta["labels_or_outcomes_read"] is not False
        or supp_meta["model_fitting_or_scoring_performed"] is not False
        or supp_meta["original_B_A_same_cycle_proof_sha256"] != source_proof.PINNED_LINEAGE_FILE_SHA
        or supp_meta["fields"] != ["station","event_local_date","decision_time_utc", "hrrr_cycle_utc","hrrr_supp_cycle_utc",
                                   *SUPP_FEATURES,"forecast_first_valid_utc","forecast_last_valid_utc", "forecast_source_sha256","missing_reason"]):
        raise RuntimeError("pre-score forecast path source manifest contract invalid")
    if sha(A_CSV) != EXPECTED_A or sha(B_CSV) != EXPECTED_B or sha(previous.B_PREDICTIONS) != EXPECTED_B_PRED:
        raise RuntimeError("frozen A, B or original comparator identity mismatch")
    a_meta = json.loads(A_MANIFEST.read_text(encoding="utf-8"))
    if (a_meta.get("family") != "A" or a_meta.get("verdict") != "PASS"
        or a_meta["output"]["sha256"] != EXPECTED_A
        or a_meta["feature_columns"] != A_FEATURES
        or a_meta["labels_or_outcomes_read"] is not False
        or a_meta["market_or_outcome_data_read"] is not False
        or a_meta["model_scoring_performed"] is not False):
        raise RuntimeError("original HRRR future path sidecar contract changed")
    cfg = previous.strict_source_paths(family.load_config(family.CFG))
    if len(cfg["families"]["B"]["feature_columns"]) != 4:
        raise RuntimeError("frozen B residual feature count changed")
    # The ORIGINAL A and B manifests contain a historical absolute path into
    # the unhanded dirty source tree. Never follow it. Materialize a derived
    # local only B manifest with identical source, keys and bytes but a clean
    # *local* B.csv.gz path; verify source hash before creating the adapter.
    old = json.loads(Path(cfg["families"]["B"]["manifest_path"]).read_text())
    if old["output"]["sha256"] != EXPECTED_B or not old["output"]["path"].replace("\\", "/").endswith("/B.csv.gz"):
        raise RuntimeError("B manifest source artifact path/hash unexpected")
    old["output"]["path"] = B_CSV.as_posix()
    output = ROOT / "data/interim/researcher5_hrrr_path_gate_v1/B_SAFE_MANIFEST.json"
    output.parent.mkdir(parents=True, exist_ok=True)
    serialized = (json.dumps(old, sort_keys=True, separators=(",", ":")) + "\n").encode()
    if output.exists() and output.read_bytes() != serialized:
        raise RuntimeError("clean local B manifest was modified")
    if not output.exists():
        output.write_bytes(serialized)
    cfg["families"]["B"]["manifest_path"] = output.as_posix()
    return cfg, a_meta, supp_meta


def collect_a(needed: set[tuple], expected_fields: list[str]) -> dict[tuple, list[float]]:
    rows = {}
    with gzip.open(A_CSV, "rt", encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        if reader.fieldnames != expected_fields:
            raise RuntimeError("original A sidecar feature/source schema mismatch")
        for r in reader:
            key = (r["station"], r["event_local_date"], r["decision_time_utc"])
            if key not in needed:
                continue
            if key in rows:
                raise RuntimeError("duplicate frozen A decision key")
            vals = []
            for name in A_FEATURES:
                try:
                    val = float(r[name]) if r[name].strip() else float("nan")
                except ValueError:
                    raise RuntimeError("nonnumeric HRRR A path source")
                vals.append(val if math.isfinite(val) else float("nan"))
            if any(math.isfinite(v) for v in vals) and not all(math.isfinite(v) for v in vals):
                raise RuntimeError("partial A sidecar row invalid; expected all-or-none")
            rows[key] = vals
    if len(rows) != len(needed):
        raise RuntimeError(f"A path sidecar missing {len(needed) - len(rows)} original B keys")
    return rows


def collect_supp(needed: set[tuple], fields: list[str]):
    """Read a fully pinned source-only supplement; require same issued HRRR cycle."""
    out={}
    with gzip.open(SUPP,"rt",encoding="utf-8",newline="") as handle:
        reader=csv.DictReader(handle)
        if reader.fieldnames != fields:
            raise RuntimeError("cloud/moisture future feature source column order changed")
        for r in reader:
            key=(r["station"],r["event_local_date"],r["decision_time_utc"])
            if key not in needed:continue
            if key in out:raise RuntimeError("duplicate supplement decision key")
            prior_cycle=r["hrrr_cycle_utc"]
            supp_cycle=r["hrrr_supp_cycle_utc"]
            vals=[]
            for field in SUPP_FEATURES:
                txt=r[field]
                vals.append(float(txt) if txt else float("nan"))
            if any(math.isfinite(v) for v in vals) and not all(math.isfinite(v) for v in vals):
                raise RuntimeError("partial supplemental future weather feature cannot be used")
            if all(math.isfinite(v) for v in vals):
                if (not prior_cycle or prior_cycle != supp_cycle or r["missing_reason"] or
                    not r["forecast_first_valid_utc"] or not r["forecast_last_valid_utc"]):
                    raise RuntimeError("supplemental path must use same issued B HRRR cycle")
                decision=original_a.datetime.fromisoformat(key[2].replace("Z","+00:00"))
                first=original_a.datetime.fromisoformat(r["forecast_first_valid_utc"].replace("Z","+00:00"))
                last=original_a.datetime.fromisoformat(r["forecast_last_valid_utc"].replace("Z","+00:00"))
                if not (decision < first and last <= decision + timedelta(hours=3) and last-first >= timedelta(hours=2)):
                    raise RuntimeError("supplemental forecast features cite invalid valid-time range")
                if abs(vals[0])>100+1e-8 or abs(vals[1])>100+1e-8:
                    raise RuntimeError("supplemental cloud feature impossible 0..100 range")
            elif r["forecast_first_valid_utc"] or r["forecast_last_valid_utc"]:
                raise RuntimeError("missing path cannot retain used future forecast support")
            out[key]=(vals,prior_cycle,supp_cycle)
    if set(out)!=needed:
        raise RuntimeError(f"supplemental source incomplete: {len(needed-set(out))} original B/A cal/test decision keys missing")
    return out


def feature_row(supp_vals: list[float], a_vals: list[float], local_hour: float) -> np.ndarray:
    """Fixed physical heating gate; *new* predictors are future cloud and moisture."""
    if not original_a.feature_row(a_vals,local_hour)[0] or not all(math.isfinite(v) for v in supp_vals):
        return np.zeros(4, dtype=float)
    cloud_delta,cloud_mean_delta,dewpoint_delta=supp_vals
    return np.asarray([1.,np.clip(cloud_delta/100.,-1.,1.),
                       np.clip(cloud_mean_delta/100.,-1.,1.),
                       np.clip(dewpoint_delta/10.,-2.,2.)],dtype=float)


def matrix_for(rows: list[dict], side_a: dict[tuple, list[float]],
               side_supp: dict[tuple,tuple], timezone_name: str) -> np.ndarray:
    zone = ZoneInfo(timezone_name)
    result = []
    for r in rows:
        key = (r["station"], r["date"], r["time"])
        dt = datetime.fromisoformat(r["time"].replace("Z", "+00:00")).astimezone(zone)
        hour = dt.hour + dt.minute / 60.
        result.append(feature_row(side_supp[key][0],side_a[key],hour))
    return np.asarray(result)


def label_available(station_tz: str, event_day: str) -> datetime:
    # Outcome contract: 24h after the following CIVIL local midnight. Does
    # not certify actual ACIS publication; qualifying historical assumption.
    next_midnight = datetime.combine(date.fromisoformat(event_day) + timedelta(days=1), time.min,
                                     tzinfo=ZoneInfo(station_tz))
    return (next_midnight + timedelta(hours=24)).astimezone(timezone.utc)


def fit_head(x: np.ndarray, residual: np.ndarray, dates: list[str], date_weights):
    """No intercept, no fit from original B training residuals or test labels."""
    if x.ndim != 2 or x.shape[1] != 4 or x.shape[0] != len(residual):
        raise RuntimeError("gated A feature regression shape changed")
    if not np.all(np.isfinite(x)) or not np.all(np.isfinite(residual)):
        raise RuntimeError("nonfinite residual regression")
    weights = date_weights(dates)
    beta = np.linalg.solve(x.T @ (x * weights[:, None]) + ALPHA * np.eye(4),
                           x.T @ (weights * residual))
    return beta


def location_adjust(original_b: np.ndarray, maximum: np.ndarray, x: np.ndarray, beta: np.ndarray):
    if x.ndim != 2 or x.shape[1] != 4 or len(original_b) != len(x):
        raise RuntimeError("candidate input width changed")
    addition = .5 * np.clip(x @ beta, -2., 2.)
    result = np.maximum(maximum, original_b + addition)
    if np.any(result + 1e-10 < maximum):
        raise RuntimeError("original observation floor changed")
    return result, addition


def summarize(scored: list[dict], folds: list[dict], a_cov: dict):
    # Use unchanged original #42 numeric safety rules; this candidate has a
    # distinct preregistration and no direct dependency on #42 test scores.
    result = previous.summarize(scored, folds)
    result.update({"experiment_id": EXPERIMENT,
                   "status": "EXPOSED_RETROSPECTIVE_DEVELOPMENT_ONLY",
                   "predeclared_primary_gate_met": result["verdict"] == "ADVANCE_FRESH_CONFIRMATION_ONLY",
                   "regime_coverage": a_cov,
                   "model_class": "calibration_only_date_weighted_ridge_on_same_cycle_HRRR_cloud_moisture_future_path",
                   "historical_source_receipts_certified": False,
                   "authoritative_kalshi_settlement_labels": False,
                   "fresh_independent_station_dates": 0,
                   "promotable": False,
                   "source_supplementary_future_cloud_and_dewpoint": True,
                   "secondary_seven_observed_date_bootstrap": moving_block_ci(previous.event_date_means(scored,"delta_crps_f"))})
    for st in sorted(result["stations"]):
        st_rows = [r for r in scored if r["station"] == st]
        result["stations"][st]["candidate_gate_count"] = sum(r["gate_active"] == "1" for r in st_rows)
        result["stations"][st]["station_dates"] = len({r["event_local_date"] for r in st_rows})
    result["adverse_folds"] = [
        {"station": fold["station"], "fold_id": fold["fold_id"], "delta_crps_f": fold["delta_crps_f"],
         "gate_count": fold["gate_count"]}
        for fold in folds if fold["delta_crps_f"] > 1e-9
    ]
    for band, lo, hi in (("early_05_09", 5, 10), ("mid_10_13", 10, 14), ("late_14_19", 14, 20)):
        subset = [r for r in scored if lo <= int(r["local_time"][:2]) < hi]
        result.setdefault("by_local_time_band", {})[band] = {
            "decisions": len(subset), "delta_crps_f": previous.mean_station_date(subset, "delta_crps_f"),
            "gate_fraction": float(np.mean([r["gate_active"] == "1" for r in subset]))}
    for thr in (65, 75, 85, 95):
        j = thr - 40
        target = np.asarray([float(float(r["label_max_temp_f"]) >= thr) for r in scored])
        bc = np.asarray([1. / (1. + np.exp(-np.clip((float(r["b_location_f"]) - thr) / float(r["b_scale_f"]), -40, 40))) for r in scored])
        cand = np.asarray([float(r["candidate_survival_40_to_110_f"].split("|")[j]) for r in scored])
        result.setdefault("threshold_brier_diagnostics", {})[str(thr)] = {
            "b_brier": float(np.mean((bc-target)**2)),
            "candidate_brier": float(np.mean((cand-target)**2)),
            "observed": float(np.mean(target)),
            "b_mean_prob": float(np.mean(bc)),
            "candidate_mean_prob": float(np.mean(cand))}
    return result


def run(preflight: bool = False):
    if (OUT / "manifest.json").exists():
        raise RuntimeError("frozen first candidate score already exists; repeated development scoring prohibited")
    cfg, a_meta, supp_meta = prepare_sources()
    base, bc, _, folds, _, rows, side_b, _, _, _, b_features = family.prepare(cfg, "B")
    original_b = previous.read_original()
    needed = set()
    for fold in folds:
        st = fold["station"]
        for kind in ("calibration_dates", "test_dates"):
            for r in base.rows_for_dates(rows[st], fold[kind]):
                needed.add((st, r["date"], r["time"]))
    side_a = collect_a(needed, a_meta["output"]["fields"])
    side_supp = collect_supp(needed,supp_meta["fields"])
    prior_source = source_proof.read_verified_A_B_lineage(needed,side_a,rows)
    for key,(values,h_cycle,s_cycle) in side_supp.items():
        # Same HRRR cycle checked against the independent label-free #56 proof
        # in the sidecar builder and again for each model-eligible decision.
        if all(math.isfinite(v) for v in values) and (not h_cycle or h_cycle != s_cycle):
            raise RuntimeError(f"supplemental model cycle differs from original B at {key}")
    receipt = {"A_csv_sha256": sha(A_CSV), "B_csv_sha256": sha(B_CSV),
               "supplement_csv_sha256":sha(SUPP),"supplement_manifest_sha256":sha(SUPP_MANIFEST),
               "supplement_assumed_available":not supp_meta["actual_collector_first_receipt_or_feature_ready_certified"],
               "original_A_B_source_only_proof":prior_source,
               "frozen_B_predictions_sha256": sha(previous.B_PREDICTIONS),
               "source_A_join_keys": len(side_a), "source_B_local_only": True,
               "no_foreign_worktree_read": True,
               "stage1_manifest_sha256": cfg["stage1"]["panel_manifest_sha256"],
               "label_source": "ACIS_proxy_daily_high_not_Kalshi_exact",
               "source_availability_policy": "assumed_not_certified"}
    if preflight:
        return {"status": "SOURCES_PREFLIGHT_ONLY_NO_MODEL_SCORE", **receipt}
    v5 = base.V5
    alphas = list(map(float, cfg["model"]["ridge_alphas"]))
    s0, s1, ss = map(float, cfg["model"]["scale_grid_degf"])
    scales = np.arange(s0, s1 + ss / 2, ss)
    scored = []
    fold_reports = []
    matched = set()
    parity_max = {"location_f": 0., "scale_f": 0., "crps_f": 0., "label_f": 0.}
    for fold in folds:
        st = fold["station"]
        fid = int(fold["fold_id"])
        all_rows = rows[st]
        full = [r for r in all_rows if r["date"] < min(fold["calibration_dates"])]
        cal = base.rows_for_dates(all_rows, fold["calibration_dates"])
        test = base.rows_for_dates(all_rows, fold["test_dates"])
        full, _ = family.append_family(full, side_b, b_features)
        cal, _ = family.append_family(cal, side_b, b_features)
        test, _ = family.append_family(test, side_b, b_features)
        ta, ca, te = v5.arrays(full), v5.arrays(cal), v5.arrays(test)
        model, scale, _ = v5.choose_candidate(ta, ca, GRID, scales, alphas)
        cal_b = v5.candidate_location(ca, v5.predict_ridge(ca["features"], model))
        test_b = v5.candidate_location(te, v5.predict_ridge(te["features"], model))
        b_probs = v5.logistic(test_b, GRID, scale)
        target = v5.target_survival(te["labels"], GRID)
        b_crps = v5.crps_rows(target, b_probs)
        for i, row in enumerate(test):
            k = (st, fid, row["date"], row["time"])
            ref = original_b[k]
            diffs = {
                "location_f": abs(float(test_b[i]) - float(ref["candidate_location_f"])),
                "scale_f": abs(scale - float(ref["candidate_scale_f"])),
                "crps_f": abs(float(b_crps[i]) - float(ref["candidate_crps_degf"])),
                "label_f": abs(float(te["labels"][i]) - float(ref["label_max_temp_f"])),
            }
            for name, diff in diffs.items():
                parity_max[name] = max(parity_max[name], diff)
                if not math.isfinite(diff) or diff > TOL:
                    raise RuntimeError(f"frozen B mismatch {k} {name}: {diff}")
            if k in matched:
                raise RuntimeError("duplicate benchmark key across folds")
            matched.add(k)
        zone = bc["stations"][st]["timezone"]
        first_test_decision = min(datetime.fromisoformat(r["time"].replace("Z", "+00:00")).astimezone(timezone.utc) for r in test)
        eligible_idx = [i for i, r in enumerate(cal) if label_available(zone, r["date"]) <= first_test_decision]
        if len(eligible_idx) < 25:
            raise RuntimeError("not enough calibration labels available before test")
        excluded = len(cal) - len(eligible_idx)
        cal_x = matrix_for(cal, side_a, side_supp, zone)
        test_x = matrix_for(test, side_a, side_supp, zone)
        beta = fit_head(cal_x[eligible_idx], ca["labels"][eligible_idx] - cal_b[eligible_idx],
                        [ca["dates"][i] for i in eligible_idx], v5.date_weights)
        pred, additions = location_adjust(test_b, te["maximum"], test_x, beta)
        prob = v5.logistic(pred, GRID, scale)
        cand_crps = v5.crps_rows(target, prob)
        gate_count = int(np.count_nonzero(test_x[:, 0]))
        fold_rows = []
        for i, row in enumerate(test):
            ref = original_b[(st, fid, row["date"], row["time"])]
            label = float(te["labels"][i])
            result = {
                "station": st, "fold_id": fid, "event_local_date": row["date"],
                "decision_time_utc": row["time"], "local_time": ref["local_time"],
                "label_max_temp_f": label, "gate_active": "1" if test_x[i, 0] else "0",
                "A_correction_f": float(additions[i]),
                "b_location_f": float(test_b[i]), "candidate_location_f": float(pred[i]),
                "b_scale_f": scale, "candidate_scale_f": scale,
                "b_crps_f": float(b_crps[i]), "candidate_crps_f": float(cand_crps[i]),
                "delta_crps_f": float(cand_crps[i] - b_crps[i]),
                "b_absolute_error_f": abs(label - float(test_b[i])),
                "candidate_absolute_error_f": abs(label - float(pred[i])),
                "candidate_survival_40_to_110_f": "|".join(f"{float(x):.9f}" for x in prob[i]),
            }
            if result["gate_active"] == "0" and (result["A_correction_f"] != 0. or result["candidate_crps_f"] != result["b_crps_f"]):
                raise RuntimeError("no-A or gated-out forecast was not exact frozen B fallback")
            scored.append(result)
            fold_rows.append(result)
        fold_reports.append({
            "station": st, "fold_id": fid, "test_rows": len(test),
            "test_dates": len(set(te["dates"])), "calibration_dates": len(set(ca["dates"])),
            "calibration_rows": len(cal), "calibration_labels_available_before_test": len(eligible_idx),
            "calibration_labels_rejected_late": excluded,
            "first_test_decision_utc": first_test_decision.isoformat(),
            "frozen_b_alpha": float(model["alpha"]), "frozen_b_scale_f": float(scale),
            "gate_count": gate_count,
            "beta_calibration_only": [float(x) for x in beta],
            "delta_crps_f": previous.mean_station_date(fold_rows, "delta_crps_f"),
        })
        print(f"TEST {st} fold={fid} {len(test)} keys gate={gate_count} delta={fold_reports[-1]['delta_crps_f']:.5f}F", flush=True)
    if len(matched) != 42657 or matched != set(original_b) or len(scored) != 42657:
        raise RuntimeError("missing or duplicated original frozen benchmark rows")
    a_cov = {"A_source_population_needed_keys": len(side_a),
             "HRRR_supp_issued_source_population_needed_keys":len(side_supp),
             "HRRR_supp_source_only_covered_keys":sum(all(math.isfinite(x) for x in s[0]) for s in side_supp.values()),
             "HRRR_supp_test_head_active_decisions": sum(r["gate_active"] == "1" for r in scored),
             "HRRR_supp_test_head_active_fraction": float(np.mean([r["gate_active"] == "1" for r in scored])),
             "exact_B_fallback_decisions": sum(r["gate_active"] == "0" for r in scored)}
    summary = summarize(scored, fold_reports, a_cov)
    OUT.mkdir(parents=True, exist_ok=True)
    pred = OUT / "scored_rows.csv.gz"
    previous.write_gzip(pred, scored)
    metrics = OUT / "metrics.json"
    metrics.write_bytes((json.dumps(summary, sort_keys=True, indent=2) + "\n").encode())
    manifest = {"schema_version": 1, "experiment_id": EXPERIMENT,
                "status": "EXPOSED_DEVELOPMENT_NO_PROMOTION", "verdict": summary["verdict"],
                "registration_sha256": sha(REGISTRY), "scorer_sha256": sha(Path(__file__)),
                "source_receipts": receipt, "original_b_parity": {"keys": len(matched), "folds": len(folds), "max_diffs": parity_max},
                "metrics_sha256": sha(metrics), "predictions_sha256": sha(pred), "prediction_rows": len(scored),
                "independent_confirmation": False, "uses_market_prices": False,
                "frozen_operational_B_changed": False}
    (OUT / "manifest.json").write_bytes((json.dumps(manifest, indent=2, sort_keys=True) + "\n").encode())
    print(json.dumps({"verdict": summary["verdict"], "delta_crps_f": summary["equal_station_date_candidate_minus_b_crps_f"],
                      "ci": summary["station_date_bootstrap_95pct_ci"], "gate_frac": a_cov["A_test_gate_fraction"],
                      "stations": summary["station_point_improvement_count"], "tail_safety": summary["tail_safety_pass"]}, indent=2))
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--preflight-only", action="store_true")
    group.add_argument("--score", action="store_true")
    args = parser.parse_args()
    result = run(preflight=args.preflight_only)
    if args.preflight_only:
        print(json.dumps(result, indent=2))
