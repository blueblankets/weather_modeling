"""No-fit audit of #56 immutable scored-row arithmetic and serial uncertainty.

This verifies the saved prediction/score contract; it is NOT an independent
retraining audit, genuinely new time period, or outcome-source certification.
"""
from __future__ import annotations

import csv
import gzip
import hashlib
import json
from collections import defaultdict
from pathlib import Path

import numpy as np

from recover_researcher5_frozen_source_v1 import ROOT

SOURCE = ROOT / "reports/research/researcher5_hrrr_signed_geometry_v1/scored"
ORIGINAL = ROOT / "reports/research/full_history_feature_mechanisms_v1/scored/B/predictions.csv.gz"
REGISTRY = ROOT / "experiments/registry/researcher5_hrrr_signed_geometry_v1.json"
SCORER = ROOT / "scripts/research/score_researcher5_hrrr_signed_geometry_v1.py"
EXPECTED_PRECOMMITTED_REGISTRY = "777dcd91ee4d4aabdef065b03adeae2fab047511b5ca3ccaf29ed3d15716e625"
PRIOR_51 = ROOT / "reports/research/researcher5_hrrr_path_gate_v1/scored/scored_rows.csv.gz"
PRIOR_51_SHA = "435f7b9893ceef6893c4cba93a52171418d7565ece1ebe6fb2f003330009a275"
N = 3000
SEED = 20261103


def digest(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def rows(path):
    with gzip.open(path, "rt", newline="", encoding="utf-8") as handle:
        yield from csv.DictReader(handle)


def independent_score(location: float, scale: float, truth: float) -> float:
    grid = np.arange(40., 111.)
    z = np.clip((location - grid) / scale, -40., 40.)
    survival = 1. / (1. + np.exp(-z))
    return float(np.sum((survival - (truth >= grid).astype(float)) ** 2))


def moving_block_ci(by_station_date: dict[str, dict[str, float]], width: int = 7) -> dict:
    rng = np.random.default_rng(SEED)
    by_station = []
    for st, days in sorted(by_station_date.items()):
        vals = np.asarray([v for _, v in sorted(days.items())])
        n = len(vals)
        if n < width:
            raise RuntimeError("not enough independent dates for 7-day block bootstrap")
        blocks_per_draw = int(np.ceil(n / width))
        starts = rng.integers(0, n - width + 1, size=(N, blocks_per_draw))
        block_offsets = np.arange(width)
        sampled = vals[(starts[:, :, None] + block_offsets[None, None, :]).reshape(N, -1)[:, :n]]
        by_station.append(sampled.mean(axis=1))
    pooled = np.mean(by_station, axis=0)
    return {"resamples": N, "seed": SEED, "block_width_consecutive_observed_station_dates": width,
            "pooled_95pct_ci": [float(v) for v in np.quantile(pooled, [.025, .975])],
            "point_estimate_f": float(np.mean([np.mean(list(days.values())) for days in by_station_date.values()]))}


def audit():
    manifest = json.loads((SOURCE / "manifest.json").read_text())
    metrics = json.loads((SOURCE / "metrics.json").read_text())
    if (digest(REGISTRY) != EXPECTED_PRECOMMITTED_REGISTRY
        or manifest.get("registration_sha256") != EXPECTED_PRECOMMITTED_REGISTRY
        or manifest.get("scorer_sha256") != digest(SCORER)):
        raise RuntimeError("scored model not bound to precommitted registry and exact scoring source")
    if (manifest["prediction_rows"] != 42657 or manifest["verdict"] not in ("ADVANCE_FRESH_CONFIRMATION_ONLY", "NO_ADVANCE")
        or manifest["predictions_sha256"] != digest(SOURCE / "scored_rows.csv.gz")
        or manifest["metrics_sha256"] != digest(SOURCE / "metrics.json")):
        raise RuntimeError("saved candidate evidence was modified")
    original = {}
    for r in rows(ORIGINAL):
        key = (r["station"], int(r["fold_id"]), r["event_local_date"], r["decision_time_utc"])
        if key in original:
            raise RuntimeError("duplicate original B forecast")
        original[key] = r
    if len(original) != 42657:
        raise RuntimeError("B comparator population changed")
    if digest(PRIOR_51) != PRIOR_51_SHA:
        raise RuntimeError("original #51 development reference changed")
    prior_51 = {}
    for r in rows(PRIOR_51):
        key = (r["station"], int(r["fold_id"]), r["event_local_date"], r["decision_time_utc"])
        if key in prior_51:
            raise RuntimeError("duplicate frozen #51 development key")
        prior_51[key] = r
    if set(prior_51) != set(original):
        raise RuntimeError("#51 saved comparator decision population differs")
    seen = set()
    max_diffs = defaultdict(float)
    gate_counts = defaultdict(int)
    by_station_date = defaultdict(lambda: defaultdict(list))
    vs_51_date = defaultdict(lambda: defaultdict(list))
    b_mae = []
    c_mae = []
    for r in rows(SOURCE / "scored_rows.csv.gz"):
        key = (r["station"], int(r["fold_id"]), r["event_local_date"], r["decision_time_utc"])
        if key in seen or key not in original:
            raise RuntimeError("candidate key duplicate or not frozen B")
        seen.add(key)
        b = original[key]
        truth = float(b["label_max_temp_f"])
        location = float(r["candidate_location_f"])
        b_location = float(b["candidate_location_f"])
        scale = float(b["candidate_scale_f"])
        delta = float(r["A_correction_f"])
        gate = r["gate_active"]
        if gate not in ("0", "1") or not (abs(delta) <= 1 + 1e-10):
            raise RuntimeError("invalid gate or bounded A correction")
        gate_counts[gate] += 1
        if gate == "0" and (delta != 0. or location != float(r["b_location_f"])):
            raise RuntimeError("gated-off row was not frozen B")
        if float(r["candidate_scale_f"]) != scale or float(r["b_scale_f"]) != scale:
            raise RuntimeError("B logistic width changed")
        comparisons = {
            "B_location": abs(float(r["b_location_f"]) - b_location),
            "B_CRPS": abs(float(r["b_crps_f"]) - float(b["candidate_crps_degf"])),
            "truth": abs(float(r["label_max_temp_f"]) - truth),
            "candidate_CRPS": abs(independent_score(location, scale, truth) - float(r["candidate_crps_f"])),
            "delta_CRPS": abs(float(r["delta_crps_f"]) - (float(r["candidate_crps_f"]) - float(r["b_crps_f"]))),
        }
        for name, value in comparisons.items():
            max_diffs[name] = max(max_diffs[name], value)
            if value > (1e-7 if name == "candidate_CRPS" else 1e-9):
                raise RuntimeError(f"saved arithmetic defect for {key} {name}: {value}")
        scored = np.asarray([float(q) for q in r["candidate_survival_40_to_110_f"].split("|")])
        if len(scored) != 71 or not np.all(np.isfinite(scored)) or np.any(np.diff(scored) > 1e-8):
            raise RuntimeError("invalid predictive CDF")
        if abs(float(np.sum((scored-(truth >= np.arange(40.,111.)).astype(float))**2)) - float(r["candidate_crps_f"])) > 1e-6:
            raise RuntimeError("serialized survival and candidate score mismatch")
        by_station_date[r["station"]][r["event_local_date"]].append(float(r["delta_crps_f"]))
        vs_51_date[r["station"]][r["event_local_date"]].append(
            float(r["candidate_crps_f"]) - float(prior_51[key]["candidate_crps_f"]))
        b_mae.append(abs(truth - b_location))
        c_mae.append(abs(truth - location))
    if len(seen) != len(original) or gate_counts["1"] + gate_counts["0"] != 42657:
        raise RuntimeError("candidate row count/identity mismatch")
    dates = {st: {day: float(np.mean(vals)) for day, vals in days.items()} for st, days in by_station_date.items()}
    dates_vs51 = {st: {day: float(np.mean(vals)) for day, vals in days.items()} for st, days in vs_51_date.items()}
    block = moving_block_ci(dates)
    if abs(block["point_estimate_f"] - metrics["equal_station_date_candidate_minus_b_crps_f"]) > 1e-10:
        raise RuntimeError("independent grouped primary CRPS discrepancy")
    return {
        "status": "PASS_OUTPUT_ARITHMETIC_NOT_INDEPENDENT_TRAINING",
        "experiment_id": "researcher5_hrrr_signed_geometry_v1",
        "original_B_comparator_SHA256": digest(ORIGINAL),
        "precommitted_registry_sha256_verified": EXPECTED_PRECOMMITTED_REGISTRY,
        "scorer_code_sha256_verified": digest(SCORER),
        "candidate_manifest_SHA256": digest(SOURCE / "manifest.json"),
        "prediction_count": len(seen), "station_date_count": sum(len(v) for v in dates.values()),
        "gate_counts": dict(gate_counts), "maximum_absolute_reconstruction_diff_f": dict(max_diffs),
        "blocked_7day_date_bootstrap": block,
        "secondary_exploratory_vs_original_51": {
            "prior_51_source_sha256": PRIOR_51_SHA,
            "candidate_56_minus_51_station_date_CRPS_f": float(np.mean([np.mean(list(days.values())) for days in dates_vs51.values()])),
            "reuse_of_exposed_folds_not_independent_confirmation": True},
        "b_decision_MAE_f": float(np.mean(b_mae)),
        "candidate_decision_MAE_f": float(np.mean(c_mae)),
        "station_date_uncertainty_independently_proven_new": False,
        "source_receipt_timing_certified": False,
        "outcome_exact_settlement_certified": False,
        "historical_development_only": True,
    }


if __name__ == "__main__":
    result = audit()
    output = SOURCE / "OUTPUT_ARITHMETIC_AUDIT.json"
    output.write_bytes((json.dumps(result, sort_keys=True, indent=2) + "\n").encode())
    print(json.dumps(result, indent=2))
