"""Read-only, training-free score/chronology audit for #48 saved predictions.

Independently reconstructs 42,657 logistic CRPS rows from scored location,
scale and proxy labels, then compares to SHA-pinned frozen B. Reports one
non-gating seven-day station-date moving-block bootstrap sensitivity.
"""
from __future__ import annotations

import csv
import gzip
import hashlib
import json
import math
from collections import defaultdict
from datetime import date, timedelta
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
EXPERIMENT = "researcher6_prequential_residual_v1"
OUT = ROOT / "reports/research" / EXPERIMENT / "scored"
ORIGINAL = ROOT / "reports/research/full_history_feature_mechanisms_v1/scored/B/predictions.csv.gz"
FOLDS = ROOT / "reports/research/full_history_c1_baseline_v1/scored/folds.json"
GRID = np.arange(40., 111., dtype=float)
BOOTSTRAPS = 3000
SEED = 20261103
KEY = ("station", "fold_id", "event_local_date", "decision_time_utc")


def sha(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def read_gzip(path: Path):
    with gzip.open(path, "rt", encoding="utf-8", newline="") as stream:
        yield from csv.DictReader(stream)


def crps_from_location(label: float, location: float, scale: float) -> float:
    if not all(math.isfinite(x) for x in (label, location, scale)) or scale <= 0:
        raise ValueError("nonfinite label/center/scale")
    logits = np.clip((location - GRID) / scale, -40., 40.)
    survival = 1. / (1. + np.exp(-logits))
    if not np.all(np.diff(survival) <= 1e-12):
        raise ValueError("non-monotone logistic survival")
    target = (label >= GRID).astype(float)
    score = float(np.sum((survival - target) ** 2))
    # D011 integer bracket partition at floor=60 and ceiling=65.
    below = 1 - survival[20]
    between = survival[20] - survival[26]
    above = survival[26]
    if any(not 0 <= p <= 1 for p in (below, between, above)):
        raise ValueError("integer bracket probability negative/out of range")
    if abs(below + between + above - 1.0) > 1e-12:
        raise ValueError("integer bracket probabilities do not sum to one")
    return score


def station_date_means(scores: dict[tuple[str, str], list[float]]):
    by_station = defaultdict(dict)
    for (station, event_date), values in scores.items():
        by_station[station][event_date] = float(np.mean(values))
    return by_station


def pooled_equal_station_date(scores: dict[tuple[str, str], list[float]]):
    groups = station_date_means(scores)
    return float(np.mean([np.mean(list(days.values())) for days in groups.values()]))


def moving_week_block_bootstrap(scores: dict[tuple[str, str], list[float]]):
    groups = station_date_means(scores)
    if len(groups) != 8:
        raise ValueError("not the complete eight-station baseline universe")
    rng = np.random.default_rng(SEED)
    all_draws = np.zeros(BOOTSTRAPS, dtype=float)
    for station, day_scores in sorted(groups.items()):
        values = np.array([day_scores[d] for d in sorted(day_scores)], dtype=float)
        n = len(values)
        if n < 14:
            raise ValueError(f"insufficient independent dates at {station}")
        total_blocks = int(math.ceil(n / 7))
        starts = rng.integers(0, n - 7 + 1, size=(BOOTSTRAPS, total_blocks))
        indices = (starts[:, :, None] + np.arange(7)[None, None, :]).reshape(BOOTSTRAPS, -1)
        all_draws += values[indices[:, :n]].mean(axis=1) / len(groups)
    return [float(x) for x in np.quantile(all_draws, [0.025, 0.975])]


def run():
    manifest = json.loads((OUT / "manifest.json").read_text(encoding="utf-8"))
    metrics = json.loads((OUT / "metrics.json").read_text(encoding="utf-8"))
    folds_scored = json.loads((OUT / "folds.json").read_text(encoding="utf-8"))
    for name, metadata in manifest["artifacts"].items():
        p = OUT / name
        if not p.is_file() or sha(p) != metadata["sha256"] or p.stat().st_size != metadata["bytes"]:
            raise ValueError(f"candidate score output changed: {name}")
    if sha(ORIGINAL) != manifest["frozen_B_sha256"]:
        raise ValueError("original B frozen reference changed")
    baseline = {}
    for row in read_gzip(ORIGINAL):
        k = tuple(row[x] for x in KEY)
        if k in baseline:
            raise ValueError("duplicate baseline key")
        baseline[k] = row
    if len(baseline) != 42657:
        raise ValueError("not the original 42657 B key universe")
    original_folds = {
        (r["station"], str(r["fold_id"])): r
        for r in json.loads(FOLDS.read_text(encoding="utf-8"))
    }
    if len(original_folds) != 28 or len(folds_scored) != 28:
        raise ValueError("fold count mismatch")
    for fold in folds_scored:
        key = (fold["station"], str(fold["fold_id"]))
        if key not in original_folds:
            raise ValueError("unknown source fold")
        cal = date.fromisoformat(min(original_folds[key]["calibration_dates"]))
        seen = set()
        for block in fold["oof"]["blocks"]:
            start = date.fromisoformat(block["target_first_date"])
            end = date.fromisoformat(block["target_end_exclusive"])
            max_fit = date.fromisoformat(block["actual_last_ridge_train_date"])
            bound = date.fromisoformat(block["latest_allowed_ridge_train_date"])
            if not (max_fit <= bound == start - timedelta(days=7)
                    and end <= cal - timedelta(days=7)
                    and block["target_dates"] >= 1 and (end-start).days == 21):
                raise ValueError(f"OOF chronology/embargo violation: {key}")
            if any(d in seen for d in (start + timedelta(days=i) for i in range(21))):
                raise ValueError("overlapping inner OOF targets")
            seen.update(start + timedelta(days=i) for i in range(21))
        if len(seen) != 84 or fold["oof"]["oof_complete_B_dates"] < 40:
            raise ValueError("missing OOF chronology/coverage")
    b_values = defaultdict(list)
    candidate_values = defaultdict(list)
    delta_values = defaultdict(list)
    count = 0
    source_max = {"baseline_location": 0., "baseline_scale": 0., "baseline_crps": 0.,
                  "candidate_crps": 0.}
    for row in read_gzip(OUT / "predictions.csv.gz"):
        key = tuple(row[x] for x in KEY)
        if key not in baseline:
            raise ValueError(f"extra or duplicate model decision key: {key}")
        reference = baseline.pop(key)
        label = float(row["label_max_temp_f"])
        if abs(label-float(reference["label_max_temp_f"])) > 1e-9:
            raise ValueError("changed original event label")
        l_b = float(row["b_location_f"])
        l_c = float(row["candidate_location_f"])
        scale = float(row["b_scale_f"])
        expected_b = crps_from_location(label, l_b, scale)
        expected_c = crps_from_location(label, l_c, scale)
        deviations = {
            "baseline_location": abs(l_b - float(reference["candidate_location_f"])),
            "baseline_scale": abs(scale - float(reference["candidate_scale_f"])),
            "baseline_crps": abs(expected_b - float(row["b_crps_f"])),
            "candidate_crps": abs(expected_c - float(row["candidate_crps_f"])),
        }
        for k, v in deviations.items():
            source_max[k] = max(source_max[k], v)
            if v > 1e-8:
                raise ValueError(f"original or candidate score mismatch {key} {k} {v}")
        if abs(float(row["delta_crps_f"]) - (expected_c - expected_b)) > 1e-8:
            raise ValueError(f"wrong paired per-decision delta at {key}")
        day = (row["station"], row["event_local_date"])
        b_values[day].append(expected_b)
        candidate_values[day].append(expected_c)
        delta_values[day].append(expected_c - expected_b)
        count += 1
    if baseline or count != 42657 or len(delta_values) != 814:
        raise ValueError("original 42,657-key / 814-date universe altered")
    b_mean = pooled_equal_station_date(b_values)
    c_mean = pooled_equal_station_date(candidate_values)
    delta_mean = pooled_equal_station_date(delta_values)
    if abs(b_mean - metrics["equal_station_date_b_crps_f"]) > 1e-8:
        raise ValueError("B score mean not reproduced")
    if abs(c_mean - metrics["equal_station_date_candidate_crps_f"]) > 1e-8:
        raise ValueError("candidate score mean not reproduced")
    if abs(delta_mean - metrics["equal_station_date_candidate_minus_b_crps_f"]) > 1e-8:
        raise ValueError("paired score mean not reproduced")
    audit = {
        "experiment_id": EXPERIMENT,
        "result": "INDEPENDENT_SAVED_OUTPUT_RECONSTRUCTION_PASS",
        "candidate_training_rerun": False,
        "baseline_SHA256": sha(ORIGINAL),
        "candidate_prediction_SHA256": sha(OUT / "predictions.csv.gz"),
        "manifest_SHA256": sha(OUT / "manifest.json"),
        "decisions": count,
        "station_dates": len(delta_values),
        "stations": len({st for st, _ in delta_values}),
        "folds": len(folds_scored),
        "max_row_absolute_difference": source_max,
        "baseline_CRPS_f": b_mean,
        "candidate_CRPS_f": c_mean,
        "candidate_minus_B_CRPS_f": delta_mean,
        "nonovertuned_secondary_7day_moving_block_95pct_CI_f": moving_week_block_bootstrap(delta_values),
        "used_new_data": False,
        "used_market_data": False,
        "not_prospective_confirmation": True,
    }
    (OUT / "SAVED_OUTPUT_AUDIT.json").write_text(
        json.dumps(audit, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    print(json.dumps(audit, sort_keys=True, indent=2))
    return audit


if __name__ == "__main__":
    run()
