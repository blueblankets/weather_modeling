"""Frozen #55 signed two-piece logistic temperature-distribution experiment.

Trains NO new center or scale model. Reconstructs original B on all 28 folds,
selects each signed tail skew solely on the original preceding CALIBRATION
dates, and scores the exact 42,657 original test keys once. Optional secondary
arm applies the SAME coefficients to previously saved (unmodified) #48 center.
Only local SHA-verified data; no new source acquisition or market inputs.
"""
from __future__ import annotations

import csv
import gzip
import hashlib
import json
import math
import sys
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts/research"))
import audit_researcher6_r5_clean_source_v1 as source  # noqa: E402

ID = "researcher6_asymmetric_logistic_v1"
REGISTRY = ROOT / "experiments/registry" / (ID + ".json")
OUTPUT = ROOT / "reports/research" / ID / "scored"
REF48 = ROOT / "reports/research/researcher6_prequential_residual_v1/scored/predictions.csv.gz"
REF48_SHA = "2fa334b0cf33e144cf4cc07f088850c1677751efb8eec8ca24f3074f6258feb0"
GRID = np.arange(40., 111., 1.)
SKEWS = (-0.45, -0.30, -0.15, 0., 0.15, 0.30, 0.45)
BANDS = (("morning", "05:00", "09:00"), ("midday", "09:00", "14:00"),
         ("late", "14:00", "19:01"))
PENALTY = 0.015
MIN_DATES = 21
CI_SEED = 20261103


def sha(path: Path):
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for blob in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(blob)
    return h.hexdigest()


def skewed_survival(loc: np.ndarray, scale: float, skew: float, grid=GRID):
    """Continuous 0.5-median asymmetric logistic upper-tail survival.

    At fixed median loc, lower-tail effective scale = scale*(1+skew);
    upper-tail effective scale = scale*(1-skew). For skew=0 this equals
    precisely the original clipped symmetric logistic reference.
    """
    if not (-1. < skew < 1.) or scale <= 0 or not math.isfinite(scale):
        raise ValueError("invalid skew or scale")
    if not np.isfinite(loc).all():
        raise ValueError("invalid centers")
    diff = loc[:, None] - grid[None, :]
    scale_by_threshold = np.where(diff > 0, scale * (1 + skew), scale * (1 - skew))
    exponent = np.clip(diff / scale_by_threshold, -40., 40.)
    result = 1.0 / (1.0 + np.exp(-exponent))
    if (not np.isfinite(result).all() or np.any(np.diff(result, axis=1) > 1e-12)
            or np.any(result < 0) or np.any(result > 1)):
        raise ValueError("nonmonotone/out-of-bounds survival")
    return result


def central90(loc: float, scale: float, skew: float, observed: float):
    """0.05..0.95 interval from the actual asymmetric CDF, not 80% interval."""
    lo = loc - math.log(19) * scale * (1.0 + skew)
    hi = loc + math.log(19) * scale * (1.0 - skew)
    return int(lo <= observed <= hi), float(hi - lo)


def local_band(time_utc: str, timezone_name: str) -> str:
    timestamp = datetime.fromisoformat(time_utc.replace("Z", "+00:00"))
    if timestamp.tzinfo is None:
        raise ValueError("decision timestamp lacks timezone")
    civil = timestamp.astimezone(ZoneInfo(timezone_name)).strftime("%H:%M")
    bands = [name for name, start, end in BANDS if start <= civil < end]
    if len(bands) != 1:
        raise ValueError(f"decision outside registered 05:00-19:00 grid: {civil}")
    return bands[0]


def date_mean(values: np.ndarray, dates: list[str]):
    grouped: dict[str, list[float]] = defaultdict(list)
    for day, value in zip(dates, values, strict=True):
        grouped[day].append(float(value))
    return float(np.mean([np.mean(x) for x in grouped.values()]))


def calibrate_band(
    locations: np.ndarray, labels: np.ndarray, dates: list[str], scale: float
):
    n_dates = len(set(dates))
    if n_dates < MIN_DATES:
        return 0., {str(e): None for e in SKEWS}, n_dates
    target = (labels[:, None] >= GRID[None, :]).astype(float)
    scores = {}
    for skew in SKEWS:
        prob = skewed_survival(locations, scale, skew)
        crps = np.sum((prob - target) ** 2, axis=1)
        scores[str(skew)] = date_mean(crps, dates)
    selected = min(SKEWS, key=lambda e: (scores[str(e)] + PENALTY * e * e, abs(e), e))
    return float(selected), scores, n_dates


def read48():
    if sha(REF48) != REF48_SHA:
        raise RuntimeError("saved #48 candidate artifact changed")
    keyed = {}
    with gzip.open(REF48, "rt", newline="", encoding="utf-8") as stream:
        for r in csv.DictReader(stream):
            key = (r["station"], int(r["fold_id"]), r["event_local_date"], r["decision_time_utc"])
            if key in keyed:
                raise ValueError("duplicate #48 key")
            keyed[key] = r
    if len(keyed) != 42657:
        raise RuntimeError("saved #48 prediction count changed")
    return keyed


def grouped_date_mean(rows, value):
    day: dict[tuple[str, str], list[float]] = defaultdict(list)
    for r in rows:
        day[(r["station"], r["event_local_date"])].append(float(r[value]))
    st: dict[str, list[float]] = defaultdict(list)
    for (station, _date), v in day.items():
        st[station].append(float(np.mean(v)))
    return float(np.mean([np.mean(v) for v in st.values()]))


def per_fold(rows):
    grouped: dict[tuple[str, int], list[dict]] = defaultdict(list)
    for r in rows:
        grouped[(r["station"], int(r["fold_id"]))].append(r)
    return [{
        "station": st, "fold_id": fold, "decisions": len(group),
        "station_dates": len({r["event_local_date"] for r in group}),
        "delta_crps_f": grouped_date_mean(group, "delta_crps_f"),
        "secondary_delta_48_f": grouped_date_mean(group, "secondary_delta_48_f"),
    } for (st, fold), group in sorted(grouped.items())]


def run():
    spec = json.loads(REGISTRY.read_text(encoding="utf-8"))
    if spec["experiment_id"] != ID or spec["search_limit"] != 1:
        raise ValueError("invalid frozen registry")
    r5 = source.load_r5_scorer()
    r5.guard_registry()
    original = r5.read_original()
    ref48 = read48()
    config = r5.strict_source_paths(r5.family.load_config(r5.family.CFG))
    base, _bc, _pp, folds, _tmp, rows, side, _eligible, _counts, _manifest, features = (
        r5.family.prepare(config, "B")
    )
    if source.source_redirects.get("B_sidecar", {}).get("actual_sha256") != source.B_SIDECAR_SHA:
        raise RuntimeError("B physical source is not the original clean local sidecar")
    if len(folds) != 28 or len(original) != 42657 or set(original) != set(ref48):
        raise ValueError("exact frozen key universe changed")
    tz = json.loads((ROOT / "reports/research/full_history_c1_b_shadow_v1/SHADOW_INPUT_SCHEMA.json").read_text(encoding="utf-8"))["station_timezones"]
    v5 = base.V5
    alphas = list(map(float, config["model"]["ridge_alphas"]))
    s0, s1, step = map(float, config["model"]["scale_grid_degf"])
    scales = np.arange(s0, s1 + step / 2, step)
    parents, proof = r5.verify_baseline(folds, original, base, rows, side, features, v5, alphas, scales)
    if proof["verdict"] != "PASS" or proof["decision_keys"] != 42657:
        raise RuntimeError("frozen B parent reproduction failed")
    print("FROZEN B EXACT PARENT AND 42,657 TEST KEYS REPRODUCED", flush=True)
    scored = []
    coefficients = []
    used_keys = set()
    for fold in folds:
        station, fid = fold["station"], int(fold["fold_id"])
        cal = base.rows_for_dates(rows[station], fold["calibration_dates"])
        test = base.rows_for_dates(rows[station], fold["test_dates"])
        if not (max(fold["calibration_dates"]) < min(fold["test_dates"])
                and (datetime.fromisoformat(min(fold["test_dates"])) -
                     datetime.fromisoformat(max(fold["calibration_dates"]))).days >= 2):
            raise ValueError("outer fold calibration/test embargo broken")
        cal, _ = r5.family.append_family(cal, side, features)
        test, _ = r5.family.append_family(test, side, features)
        ca, te = v5.arrays(cal), v5.arrays(test)
        ridge, scale = parents[(station, fid)]
        cal_loc = v5.candidate_location(ca, v5.predict_ridge(ca["features"], ridge))
        cal_bands = np.array([local_band(r["time"], tz[station]) for r in cal])
        test_bands = np.array([local_band(r["time"], tz[station]) for r in test])
        selected = {}
        notes = {}
        for band, _, _ in BANDS:
            idx = np.flatnonzero(cal_bands == band)
            selected[band], cal_scores, n_dates = calibrate_band(
                cal_loc[idx], ca["labels"][idx], [ca["dates"][i] for i in idx], scale
            )
            notes[band] = {"skew": selected[band], "calibration_date_count": n_dates,
                           "calibration_decision_count": int(len(idx)),
                           "calibration_CRPS_by_skew": cal_scores}
        te_loc = v5.candidate_location(te, v5.predict_ridge(te["features"], ridge))
        prob = np.empty((len(test), len(GRID)))
        for band, _, _ in BANDS:
            idx = np.flatnonzero(test_bands == band)
            if len(idx):
                prob[idx] = skewed_survival(te_loc[idx], scale, selected[band])
        targets = (te["labels"][:, None] >= GRID[None, :]).astype(float)
        candidate_crps = np.sum((prob - targets) ** 2, axis=1)
        for i, r in enumerate(test):
            key = (station, fid, r["date"], r["time"])
            if key in used_keys or key not in original or key not in ref48:
                raise ValueError("duplicate or missing test key")
            used_keys.add(key)
            b_row, prior = original[key], ref48.pop(key)
            b_center = float(b_row["candidate_location_f"])
            b_crps = float(b_row["candidate_crps_degf"])
            if abs(te_loc[i] - b_center) > 1e-8 or abs(scale-float(b_row["candidate_scale_f"])) > 1e-10:
                raise ValueError("frozen B location or scale changed")
            label = float(te["labels"][i])
            if (abs(label - float(b_row["label_max_temp_f"])) > 1e-10
                    or abs(label - float(prior["label_max_temp_f"])) > 1e-10
                    or abs(scale-float(prior["b_scale_f"])) > 1e-10):
                raise ValueError("prior #48/comparator label or scale changed")
            skew = selected[test_bands[i]]
            second_center = float(prior["candidate_location_f"])
            second_crps = float(np.sum((
                skewed_survival(np.array([second_center]), scale, skew)[0] - targets[i]
            ) ** 2))
            cal_90, interval_width = central90(b_center, scale, skew, label)
            b_90, _ = central90(b_center, scale, 0.0, label)
            scored.append({
                "station": station, "fold_id": fid, "event_local_date": r["date"],
                "decision_time_utc": r["time"], "local_time": b_row["local_time"],
                "time_band": test_bands[i], "selected_skew": skew,
                "label_max_temp_f": label, "b_location_f": b_center,
                "candidate_location_f": b_center, "b_scale_f": scale,
                "b_crps_f": b_crps, "candidate_crps_f": float(candidate_crps[i]),
                "delta_crps_f": float(candidate_crps[i]-b_crps),
                "b_absolute_error_f": abs(label-b_center),
                "candidate_absolute_error_f": abs(label-b_center),
                "B_features_complete": int(np.isfinite(te["features"][i,-4:]).all()),
                "baseline_90pct_coverage": b_90, "candidate_90pct_coverage": cal_90,
                "candidate_90pct_width_f": interval_width,
                "ref48_location_f": second_center,
                "ref48_crps_f": float(prior["candidate_crps_f"]),
                "secondary_ref48_skew_crps_f": second_crps,
                "secondary_delta_48_f": second_crps-float(prior["candidate_crps_f"]),
            })
        coefficients.append({
            "station": station, "fold_id": fid,
            "calibration_start": min(fold["calibration_dates"]),
            "calibration_end": max(fold["calibration_dates"]),
            "test_start": min(fold["test_dates"]), "test_end": max(fold["test_dates"]),
            "baseline_original_alpha": float(ridge["alpha"]),
            "baseline_original_scale_f": float(scale), "bands": notes,
        })
        print("ASYM", station, fid, {b: selected[b] for b,_,_ in BANDS}, flush=True)
    if len(used_keys) != 42657 or set(original) != used_keys or ref48:
        raise RuntimeError("not 42,657 exact frozen test keys")
    base_summary = r5.summarize(scored, coefficients)
    pooled = base_summary["equal_station_date_candidate_minus_b_crps_f"]
    interval = base_summary["station_date_bootstrap_95pct_ci"]
    primary_pass = (pooled <= -0.005 and interval[1] < 0
                    and base_summary["station_point_improvement_count"] >= 6
                    and base_summary["station_safety_pass"] and base_summary["tail_safety_pass"])
    by_clock = {}
    for name,_,_ in BANDS:
        subset = [r for r in scored if r["time_band"] == name]
        by_clock[name] = {
            "count": len(subset),
            "dates": len({(r["station"],r["event_local_date"]) for r in subset}),
            "delta_crps_f": grouped_date_mean(subset, "delta_crps_f"),
            "coverage_B_90pct": float(np.mean([r["baseline_90pct_coverage"] for r in subset])),
            "coverage_candidate_90pct": float(np.mean([r["candidate_90pct_coverage"] for r in subset])),
        }
    full = {
        **base_summary,
        "experiment_id": ID,
        "verdict": "ADVANCE_FRESH_CONFIRMATION_ONLY" if primary_pass else "NO_ADVANCE",
        "primary_development_gate_pass": bool(primary_pass),
        "station_date_count": len({(r["station"],r["event_local_date"]) for r in scored}),
        "secondary_48_reference_crps_f": grouped_date_mean(scored,"ref48_crps_f"),
        "secondary_48_plus_skew_crps_f": grouped_date_mean(scored,"secondary_ref48_skew_crps_f"),
        "secondary_skew_minus_48_crps_f": grouped_date_mean(scored,"secondary_delta_48_f"),
        "band_diagnostics": by_clock,
        "fold_diagnostics": per_fold(scored),
        "signed_skew_selection_counts": dict(Counter(str(r["selected_skew"]) for r in scored)),
        "mean_90pct_coverage_B": float(np.mean([r["baseline_90pct_coverage"] for r in scored])),
        "mean_90pct_coverage_candidate": float(np.mean([r["candidate_90pct_coverage"] for r in scored])),
        "mean_candidate_90pct_width_f": float(np.mean([r["candidate_90pct_width_f"] for r in scored])),
        "registration_SHA256": sha(REGISTRY),
        "frozen_B_parent_parity": proof,
        "candidate_source_receipt_confirmed": False,
        "candidate_settlement_exact_label_confirmed": False,
        "retrospective_development_only": True,
        "new_weather_data_downloaded": False,
        "number_of_registered_model_configs_scored": 1,
    }
    OUTPUT.mkdir(parents=True, exist_ok=True)
    r5.write_gzip(OUTPUT / "predictions.csv.gz", scored)
    (OUTPUT / "coefficients.json").write_text(json.dumps(coefficients, indent=2, sort_keys=True)+"\n", encoding="utf-8")
    (OUTPUT / "metrics.json").write_text(json.dumps(full, indent=2, sort_keys=True)+"\n", encoding="utf-8")
    manifest = {
        "experiment_id": ID, "registration_sha256": sha(REGISTRY),
        "original_B_SHA256": source.B_PRED_SHA, "clean_B_sidecar_SHA256": source.B_SIDECAR_SHA,
        "secondary_48_SHA256": REF48_SHA,
        "stage1_manifest_SHA256": "3c9f3d456b4a90efaae1867c2446cd7310f7b8d53c162cdf5c799095885b3325",
        "status": "EXPOSED_DEVELOPMENT_NO_PRODUCTION",
        "artifacts": {p.name: {"sha256":sha(p), "bytes":p.stat().st_size}
                      for p in [OUTPUT / "predictions.csv.gz",OUTPUT / "coefficients.json",OUTPUT / "metrics.json"]}
    }
    (OUTPUT / "manifest.json").write_text(json.dumps(manifest, indent=2, sort_keys=True)+"\n", encoding="utf-8")
    print(json.dumps({
        "verdict":full["verdict"],"B":full["equal_station_date_b_crps_f"],
        "asym":full["equal_station_date_candidate_crps_f"],
        "delta":pooled,"CI":interval,
        "improving_stations":full["station_point_improvement_count"],
        "vs48":full["secondary_skew_minus_48_crps_f"],
        "stations_pass":full["station_safety_pass"],
        "tails_pass":full["tail_safety_pass"]
    },indent=2),flush=True)
    return full


if __name__=="__main__":
    run()
