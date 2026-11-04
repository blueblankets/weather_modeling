"""One preregistered signed HRRR-path x NWP displacement correction vs C1+B.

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
from recover_researcher5_frozen_source_v1 import ROOT


EXPERIMENT = "researcher5_hrrr_signed_geometry_v1"
REGISTRY = ROOT / "experiments/registry" / (EXPERIMENT + ".json")
OUT = ROOT / "reports/research" / EXPERIMENT / "scored"
A_CSV = ROOT / "reports/research/full_history_feature_mechanisms_v1/sidecars/A.csv.gz"
A_MANIFEST = ROOT / "reports/research/full_history_feature_mechanisms_v1/sidecars/A.MANIFEST.json"
B_CSV = ROOT / "reports/research/full_history_feature_mechanisms_v1/sidecars/B.csv.gz"
EXPECTED_A = "1cae3286d4f0891754e79f66aebe21f1225ec272b7df02065e2a8a652b6ceba3"
EXPECTED_B = "4c6cb42ab2a35b5b0a6863c32034444065c2555e94626e17397bf2f75ae88375"
EXPECTED_B_PRED = "1f1cb3b930ff6312bb1ac38926b5b65fd0b7c9def9a52e6d0e9b3c1c7cc7660c"
LINEAGE_FILE = ROOT / "reports/research/researcher5_hrrr_signed_geometry_v1/lineage/A_B_SELECTED_CYCLES.csv.gz"
LINEAGE_MANIFEST = ROOT / "reports/research/researcher5_hrrr_signed_geometry_v1/lineage/MANIFEST.json"
PINNED_LINEAGE_FILE_SHA = "f265ae3c227d9a2cd4e56bbb7c796a13cd83865f2f7ad5c92e7da380825ec420"
PINNED_LINEAGE_MANIFEST_SHA = "5e80fcf58ccbc6c3a749ae05451c73dd4f6625684f092561c29f4b8c30d774bf"
PINNED_V5_FEATURE_SCHEMA_SHA = "ea9bee894cb4e7a64933b82833e95918fc51e38b8d6fcc73128577896cd42c44"
EXPECTED_FIRST3 = ["hrrr_minus_operator_base_f", "gfs_minus_operator_base_f", "gefs_mean_minus_operator_base_f"]
A_FEATURES = ["hrrr_path_peak_lead_minutes", "hrrr_path_end_minus_peak_f",
              "hrrr_path_next3h_change_f", "hrrr_path_next3h_range_f"]
GRID = np.arange(40., 111.)
SEED = 20261103
BOOTSTRAPS = 3000
ALPHA = 25.
TOL = 1e-7


def sha(path: Path):
    return previous.sha(path)


def prepare_sources():
    spec = json.loads(REGISTRY.read_text(encoding="utf-8"))
    # Preregistration is frozen in the unalterable first protocol commit;
    # changing registry content later MUST fail before reading labels/scoring.
    if sha(REGISTRY) != "777dcd91ee4d4aabdef065b03adeae2fab047511b5ca3ccaf29ed3d15716e625":
        raise RuntimeError("registered #56 hypothesis bytes changed after prescore commit")
    if spec["experiment_id"] != EXPERIMENT or spec["owner"] != "Researcher 5" or spec["search_limit"] != 1:
        raise RuntimeError("original preregistration changed")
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
    # The source loader verifies the original pinned V5 trainer, whose first
    # three columns are *ordered* HRRR/GFS/GEFS remaining-high minus base.
    # Never infer model displacement from the B residual sidecar instead.
    if int(cfg["model"]["parent_feature_count"]) != 25:
        raise RuntimeError("frozen C1 model feature vector/offset order changed")
    v5_schema_path = ROOT / "configs/intraday_probability_model_v5_operator_residual.json"
    if sha(v5_schema_path) != PINNED_V5_FEATURE_SCHEMA_SHA:
        raise RuntimeError("original V5 named weather input feature schema modified")
    v5_names = json.loads(v5_schema_path.read_text(encoding="utf-8"))["location_residual_model"]["features"]
    if len(v5_names) != 21 or v5_names[:3] != EXPECTED_FIRST3:
        raise RuntimeError("original HRRR/GFS/GEFS first-three ordered B feature semantics changed")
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
    return cfg, a_meta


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


def read_verified_A_B_lineage(needed: set[tuple], source_a: dict[tuple, list[float]], by_station: dict):
    """Fail closed before candidate fitting unless every A/B HRRR cycle agrees.

    Independent prescore proof reselects the HRRR cycle from SHA-pinned local
    forecast caches and matches original corrected-panel B cycle *plus* the
    signed A numeric path and B's actual forecast offsets. Receipts remain
    historical-assumed, never live certified.
    """
    if sha(LINEAGE_FILE) != PINNED_LINEAGE_FILE_SHA or sha(LINEAGE_MANIFEST) != PINNED_LINEAGE_MANIFEST_SHA:
        raise RuntimeError("prescore signed HRRR A/B cycle proof missing or changed")
    meta = json.loads(LINEAGE_MANIFEST.read_text(encoding="utf-8"))
    if (meta.get("status") != "HISTORIC_ASSUMED_CYCLE_AND_SIGNED_PATH_SOURCE_MATCH_NOT_REAL_RECEIPT_CERTIFICATION"
        or meta.get("cycle_file_sha256") != PINNED_LINEAGE_FILE_SHA
        or meta.get("all_keys_A_and_B_same_HRRR_selected_cycle") is not True
        or meta.get("all_signed_A_values_match_reconstruction") is not True
        or meta.get("all_B_HRRR_remaining_max_match_canonical_A_issued_forecast_cycle") is not True
        or meta.get("labels_or_outcomes_read") is not False
        or meta.get("model_fitting_or_scoring_performed") is not False):
        raise RuntimeError("source-cycle lineage certificate contract invalid")
    lineage = {}
    with gzip.open(LINEAGE_FILE, "rt", encoding="utf-8", newline="") as stream:
        for x in csv.DictReader(stream):
            key = (x["station"], x["event_local_date"], x["decision_time_utc"])
            if key not in needed:
                continue
            if key in lineage:
                raise RuntimeError("duplicate prescore A/B selected-cycle key")
            if x["hrrr_selected_cycle_utc"] != x["a_forecast_selected_cycle_utc"]:
                raise RuntimeError("signed A path selected a different HRRR cycle than frozen B")
            if key not in source_a:
                raise RuntimeError("source A path unavailable for verified cycle key")
            for original, name in zip(source_a[key], ("a_path_peak_lead_minutes", "a_path_end_minus_peak_f",
                                                         "a_path_next3h_change_f", "a_path_next3h_range_f")):
                text = x[name]
                if (math.isfinite(original) != bool(text)) or (text and abs(float(text)-original) > 1e-6):
                    raise RuntimeError("signed A numeric forecast changed after cycle proof")
            lineage[key] = x
    if set(lineage) != needed:
        raise RuntimeError(f"A/B cycle proof lacks {len(needed-set(lineage))} required B cal/test decisions")
    for st, rows in by_station.items():
        for r in rows:
            key = (st, r["date"], r["time"])
            if key not in needed:
                continue
            proof = lineage[key]
            base = float(r["base"])
            if not proof["operator_base_f"] or abs(base-float(proof["operator_base_f"])) > 1e-7:
                raise RuntimeError("B location operator base not identical to original Stage1 source")
            for i, field in enumerate(("hrrr_remaining_max_f", "gfs_remaining_max_f", "gefs_mean_max_f")):
                text = proof[field]
                got = float(r["features"][i])
                if text:
                    if not math.isfinite(got) or abs(got-(float(text)-base)) > 1e-7:
                        raise RuntimeError(f"frozen B first-three ordered NWP displacement source mismatch {field}")
                elif math.isfinite(got):
                    raise RuntimeError(f"frozen B unexpectedly supplies unavailable NWP displacement {field}")
    return {"status": "PASS_SOURCE_CYCLE_CONSISTENCY_ASSUMED_NOT_RECEIPT_CERTIFIED",
            "verified_station_date_decision_keys": len(lineage),
            "signed_A_and_B_model_offset_lineage_sha256": sha(LINEAGE_FILE),
            "lineage_manifest_sha256": sha(LINEAGE_MANIFEST)}


def feature_row(vals: list[float], local_hour: float, b_model_offsets: list[float]) -> np.ndarray:
    """Three signed future-path x cross-forecast-displacement interactions.

    B's first 3 feature columns have frozen semantics: HRRR, GFS and GEFS
    remaining-maximum minus the SAME operator base in degrees Fahrenheit.
    Their pairwise offsets thus cancel the common operator base exactly.
    """
    if len(vals) != 4 or not all(math.isfinite(v) for v in vals):
        return np.zeros(3, dtype=float)
    lead, end_peak, next3_change, next3_range = vals
    gate = 60. < lead <= 480. and next3_range >= 1. and 7. <= local_hour <= 15.
    if not gate:
        return np.zeros(3, dtype=float)
    if len(b_model_offsets) != 3:
        raise RuntimeError("B first-three model offsets changed")
    hrrr, gfs, gefs = b_model_offsets
    other = [v for v in (gfs, gefs) if math.isfinite(v)]
    if not math.isfinite(hrrr) or not other:
        return np.zeros(3, dtype=float)
    d = float(np.clip(hrrr - np.mean(other), -8., 8.) / 4.)
    return np.asarray([d * np.clip(next3_change / 4., -2., 2.),
                       d * np.clip(end_peak / 4., -2., 2.),
                       d * np.clip((lead - 180.) / 240., -2., 2.)], dtype=float)


def matrix_for(rows: list[dict], side: dict[tuple, list[float]], timezone_name: str) -> np.ndarray:
    zone = ZoneInfo(timezone_name)
    result = []
    for r in rows:
        key = (r["station"], r["date"], r["time"])
        dt = datetime.fromisoformat(r["time"].replace("Z", "+00:00")).astimezone(zone)
        hour = dt.hour + dt.minute / 60.
        result.append(feature_row(side[key], hour, r["features"][:3]))
    return np.asarray(result)


def label_available(station_tz: str, event_day: str) -> datetime:
    # Outcome contract: 24h after the following CIVIL local midnight. Does
    # not certify actual ACIS publication; qualifying historical assumption.
    next_midnight = datetime.combine(date.fromisoformat(event_day) + timedelta(days=1), time.min,
                                     tzinfo=ZoneInfo(station_tz))
    return (next_midnight + timedelta(hours=24)).astimezone(timezone.utc)


def fit_head(x: np.ndarray, residual: np.ndarray, dates: list[str], date_weights):
    """No intercept, no fit from original B training residuals or test labels."""
    if x.ndim != 2 or x.shape[1] != 3 or x.shape[0] != len(residual):
        raise RuntimeError("gated A feature regression shape changed")
    if not np.all(np.isfinite(x)) or not np.all(np.isfinite(residual)):
        raise RuntimeError("nonfinite residual regression")
    weights = date_weights(dates)
    beta = np.linalg.solve(x.T @ (x * weights[:, None]) + ALPHA * np.eye(3),
                           x.T @ (weights * residual))
    return beta


def location_adjust(original_b: np.ndarray, maximum: np.ndarray, x: np.ndarray, beta: np.ndarray):
    if x.ndim != 2 or x.shape[1] != 3 or len(original_b) != len(x):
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
                   "model_class": "calibration_only_date_weighted_ridge_on_three_signed_A_path_x_NWP_displacements",
                   "historical_source_receipts_certified": False,
                   "authoritative_kalshi_settlement_labels": False,
                   "fresh_independent_station_dates": 0,
                   "promotable": False})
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
    cfg, a_meta = prepare_sources()
    base, bc, _, folds, _, rows, side_b, _, _, _, b_features = family.prepare(cfg, "B")
    original_b = previous.read_original()
    needed = set()
    for fold in folds:
        st = fold["station"]
        for kind in ("calibration_dates", "test_dates"):
            for r in base.rows_for_dates(rows[st], fold[kind]):
                needed.add((st, r["date"], r["time"]))
    side_a = collect_a(needed, a_meta["output"]["fields"])
    source_lineage = read_verified_A_B_lineage(needed, side_a, rows)
    receipt = {"A_csv_sha256": sha(A_CSV), "B_csv_sha256": sha(B_CSV),
               "frozen_B_predictions_sha256": sha(previous.B_PREDICTIONS),
               "source_A_join_keys": len(side_a), "source_B_local_only": True,
               "source_cycle_lineage": source_lineage,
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
        cal_x = matrix_for(cal, side_a, zone)
        test_x = matrix_for(test, side_a, zone)
        beta = fit_head(cal_x[eligible_idx], ca["labels"][eligible_idx] - cal_b[eligible_idx],
                        [ca["dates"][i] for i in eligible_idx], v5.date_weights)
        pred, additions = location_adjust(test_b, te["maximum"], test_x, beta)
        prob = v5.logistic(pred, GRID, scale)
        cand_crps = v5.crps_rows(target, prob)
        gate_count = int(np.count_nonzero(np.any(test_x != 0, axis=1)))
        fold_rows = []
        for i, row in enumerate(test):
            ref = original_b[(st, fid, row["date"], row["time"])]
            label = float(te["labels"][i])
            result = {
                "station": st, "fold_id": fid, "event_local_date": row["date"],
                "decision_time_utc": row["time"], "local_time": ref["local_time"],
                "label_max_temp_f": label, "gate_active": "1" if np.any(test_x[i] != 0) else "0",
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
             "A_test_gate_eligible_decisions": sum(r["gate_active"] == "1" for r in scored),
             "A_test_gate_fraction": float(np.mean([r["gate_active"] == "1" for r in scored])),
             "A_path_missing_or_outside_gate_fallback_rows": sum(r["gate_active"] == "0" for r in scored)}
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
