"""Predeclared, retrospective nonlinear location-residual test against frozen C1+B.

All input data are already in the repository or its existing local parent tree.
In particular, no network or collector APIs are used. Do not change this
scorer, its single candidate, or its evaluation rules based on test outcomes.
"""

from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import io
import json
import math
from collections import defaultdict
from pathlib import Path

import numpy as np
from sklearn.ensemble import HistGradientBoostingRegressor

import score_full_history_feature_family_v1 as family
from recover_researcher5_frozen_source_v1 import recover

ROOT = Path(__file__).resolve().parents[2]
EXPERIMENT = "researcher5_nonlinear_c1b_v1"
REGISTRY = ROOT / "experiments" / "registry" / (EXPERIMENT + ".json")
OUTPUT = ROOT / "reports" / "research" / EXPERIMENT / "scored"
B_PREDICTIONS = (
    ROOT / "reports/research/full_history_feature_mechanisms_v1/scored/B/predictions.csv.gz"
)
EXPECTED_B_SHA256 = "1f1cb3b930ff6312bb1ac38926b5b65fd0b7c9def9a52e6d0e9b3c1c7cc7660c"
GRID = np.arange(40.0, 111.0)
BLENDS = (0.0, 0.25, 0.5)
BOOTSTRAPS = 3000
SEED = 20261103
TOL = 1e-7


def sha(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def guard_registry() -> dict:
    spec = json.loads(REGISTRY.read_text(encoding="utf-8"))
    if (spec["experiment_id"], spec["owner"], spec["search_limit"]) != (
        EXPERIMENT, "Researcher 5", 1
    ):
        raise RuntimeError("experiment registry changed")
    if sha(B_PREDICTIONS) != EXPECTED_B_SHA256:
        raise RuntimeError("frozen C1+B predictions have changed")
    return spec


def read_original() -> dict[tuple, dict]:
    result = {}
    with gzip.open(B_PREDICTIONS, "rt", encoding="utf-8", newline="") as stream:
        for row in csv.DictReader(stream):
            key = (row["station"], int(row["fold_id"]), row["event_local_date"], row["decision_time_utc"])
            if key in result:
                raise RuntimeError(f"duplicate frozen B key: {key}")
            result[key] = row
    if len(result) != 42657:
        raise RuntimeError(f"expected 42657 frozen B decision keys, got {len(result)}")
    return result


def verified_reference(relative_path: str, expected_sha: str, expected_bytes: int | None = None) -> Path:
    """Recover frozen byte identities solely from the immutable Git revision."""
    path, receipt = recover(relative_path, expected_sha, expected_bytes)
    if sha(path) != receipt["original_sha256"]:
        raise RuntimeError("clean-source recovery drifted")
    return path.resolve()


def strict_source_paths(cfg: dict) -> dict:
    """Keep the committed config untouched; redirect only inputs to hash-identical originals."""
    for artifact in cfg["parent"]["artifacts"].values():
        if artifact["path"].endswith(".json"):
            artifact["path"] = str(verified_reference(artifact["path"], artifact["sha256"], int(artifact["bytes"])))
        else:
            original = ROOT / artifact["path"]
            if not original.is_file() or original.stat().st_size != int(artifact["bytes"]) or sha(original) != artifact["sha256"]:
                raise RuntimeError("unchanged binary frozen artifact was unavailable")
    b = cfg["families"]["B"]
    b["manifest_path"] = str(verified_reference(
        b["manifest_path"], "22a2a90c45738f6bfbe978b853e1c0a9231c5fff0eb63c704c6bff045f91ad62", 3340
    ))
    return cfg


def verify_baseline(folds, original, base, rows, side, features, v5, alphas, scales):
    """Recreate every original B location/scale/CRPS before fitting any booster."""
    models = {}
    verified = set()
    max_diffs = {"location_f": 0.0, "scale_f": 0.0, "crps_f": 0.0}
    for f in folds:
        st, fid = f["station"], int(f["fold_id"])
        full = [r for r in rows[st] if r["date"] < min(f["calibration_dates"])]
        cal = base.rows_for_dates(rows[st], f["calibration_dates"])
        test = base.rows_for_dates(rows[st], f["test_dates"])
        full, _ = family.append_family(full, side, features)
        cal, _ = family.append_family(cal, side, features)
        test, _ = family.append_family(test, side, features)
        ta, ca, te = v5.arrays(full), v5.arrays(cal), v5.arrays(test)
        model, scale, _ = v5.choose_candidate(ta, ca, GRID, scales, alphas)
        loc = v5.candidate_location(te, v5.predict_ridge(te["features"], model))
        crps = v5.crps_rows(v5.target_survival(te["labels"], GRID), v5.logistic(loc, GRID, scale))
        for i, row in enumerate(test):
            key = (st, fid, row["date"], row["time"])
            if key not in original:
                raise RuntimeError(f"missing original comparator key {key}")
            ref = original[key]
            for field, actual, ref_field in (
                ("location_f", loc[i], "candidate_location_f"),
                ("scale_f", scale, "candidate_scale_f"),
                ("crps_f", crps[i], "candidate_crps_degf"),
            ):
                error = abs(float(actual) - float(ref[ref_field]))
                max_diffs[field] = max(max_diffs[field], error)
                if not math.isfinite(error) or error > TOL:
                    raise RuntimeError(f"frozen B reproduction failed {key} {field}: {error}")
            if abs(te["labels"][i] - float(ref["label_max_temp_f"])) > TOL:
                raise RuntimeError(f"label mismatch with original comparator at {key}")
            verified.add(key)
        models[(st, fid)] = (model, scale)
        print(f"PARITY {st} fold {fid}: {len(test)} matched B test keys", flush=True)
    if verified != set(original):
        raise RuntimeError(f"test-key mismatch: missing {len(set(original) - verified)} original keys")
    return models, {"verdict": "PASS", "decision_keys": len(verified), "fold_count": len(folds),
                    "max_absolute_difference": max_diffs,
                    "frozen_b_predictions_sha256": EXPECTED_B_SHA256,
                    "experiment_registry_sha256": sha(REGISTRY)}


def candidate_location(v5, values, ridge, correction, weight):
    return v5.candidate_location(values, ridge + float(weight) * correction)


def integer_bracket_probabilities(location: float, scale: float, interior: list[tuple[int, int]]) -> list[float]:
    """Lower open, inclusive interior ranges, and upper open on the Kalshi integer grid.

    Interior ranges must cover consecutive integer degrees. If the first
    interior range starts at `c+1` and the last ends at `f`, the lower
    probability is 1-S(c+1), each middle probability is S(a)-S(b+1), and
    upper probability is S(f+1). This is independent of the CRPS grid bounds.
    """
    if not interior or any(b < a for a, b in interior):
        raise ValueError("nonempty ordered inclusive interior bands required")
    if any(interior[i + 1][0] != interior[i][1] + 1 for i in range(len(interior) - 1)):
        raise ValueError("integer brackets must be contiguous")
    if not scale > 0 or not math.isfinite(location):
        raise ValueError("finite location and positive scale required")

    def s(threshold: int) -> float:
        return 1.0 / (1.0 + math.exp(-max(-40.0, min(40.0, (location - threshold) / scale))))

    first = interior[0][0]
    last = interior[-1][1]
    probabilities = [1.0 - s(first)]
    probabilities += [s(a) - s(b + 1) for a, b in interior]
    probabilities.append(s(last + 1))
    if min(probabilities) < -1e-12 or abs(sum(probabilities) - 1) > 1e-10:
        raise RuntimeError("Kalshi bracket probability normalization failed")
    return probabilities


def event_date_means(scored, field: str) -> dict[str, dict[str, float]]:
    by_station = defaultdict(lambda: defaultdict(list))
    for row in scored:
        by_station[row["station"]][row["event_local_date"]].append(float(row[field]))
    return {st: {day: float(np.mean(vals)) for day, vals in days.items()}
            for st, days in by_station.items()}


def mean_station_date(scored, field: str) -> float:
    data = event_date_means(scored, field)
    return float(np.mean([np.mean(list(days.values())) for days in data.values()]))


def date_ci(scored, field: str, station: str | None = None) -> list[float]:
    groups = event_date_means(scored, field)
    stations = sorted(groups) if station is None else [station]
    rng = np.random.default_rng(SEED if station is None else SEED + int(hashlib.sha256(station.encode()).hexdigest()[:8], 16))
    samples = []
    for st in stations:
        data = np.asarray(list(groups[st].values()), dtype=float)
        indices = rng.integers(0, len(data), size=(BOOTSTRAPS, len(data)))
        samples.append(np.mean(data[indices], axis=1))
    return [float(x) for x in np.quantile(np.mean(samples, axis=0), [.025, .975])]


def write_gzip(path: Path, data: list[dict]):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("wb") as raw:
        with gzip.GzipFile(fileobj=raw, mode="wb", mtime=0, filename="") as compressed:
            with io.TextIOWrapper(compressed, encoding="utf-8", newline="") as stream:
                writer = csv.DictWriter(stream, fieldnames=list(data[0]), lineterminator="\n")
                writer.writeheader()
                writer.writerows(data)


def summarize(scored, folds):
    delta = "delta_crps_f"
    pooled = mean_station_date(scored, delta)
    interval = date_ci(scored, delta)
    station_stats = {}
    station_pass = True
    improved = 0
    for st in sorted({row["station"] for row in scored}):
        ss = [r for r in scored if r["station"] == st]
        point = mean_station_date(ss, delta)
        ci = date_ci(ss, delta, st)
        passed = point <= 0.02 and ci[0] <= 0
        station_stats[st] = {"decisions": len(ss), "delta_crps_f": point, "bootstrap_95pct_ci": ci,
                             "station_safety_pass": passed}
        station_pass &= passed
        improved += int(point < 0)
    b_abs = np.asarray([r["b_absolute_error_f"] for r in scored])
    c_abs = np.asarray([r["candidate_absolute_error_f"] for r in scored])
    b_crps = np.asarray([r["b_crps_f"] for r in scored])
    c_crps = np.asarray([r["candidate_crps_f"] for r in scored])
    tails = {
        "p95_absolute_error_degradation_f": float(np.quantile(c_abs, .95) - np.quantile(b_abs, .95)),
        "ge5f_error_frequency_degradation": float(np.mean(c_abs >= 5) - np.mean(b_abs >= 5)),
        "p99_crps_degradation_f": float(np.quantile(c_crps, .99) - np.quantile(b_crps, .99)),
    }
    tails_pass = (tails["p95_absolute_error_degradation_f"] <= .25 and
                  tails["ge5f_error_frequency_degradation"] <= .01 and
                  tails["p99_crps_degradation_f"] <= .25)
    overall = pooled <= -.01 and interval[1] < 0 and improved >= 6
    verdict = "ADVANCE_FRESH_CONFIRMATION_ONLY" if overall and station_pass and tails_pass else "NO_ADVANCE"
    return {
        "experiment_id": EXPERIMENT, "verdict": verdict, "evidence": "exposed retrospective development",
        "decision_count": len(scored), "fold_count": len(folds),
        "equal_station_date_b_crps_f": mean_station_date(scored, "b_crps_f"),
        "equal_station_date_candidate_crps_f": mean_station_date(scored, "candidate_crps_f"),
        "equal_station_date_candidate_minus_b_crps_f": pooled,
        "station_date_bootstrap_95pct_ci": interval,
        "mean_decision_b_mae_f": float(np.mean(b_abs)),
        "mean_decision_candidate_mae_f": float(np.mean(c_abs)),
        "station_point_improvement_count": improved,
        "pooled_gate_pass": overall, "station_safety_pass": station_pass,
        "tail_safety_pass": tails_pass,
        "stations": station_stats, "tails": tails,
        "blend_by_fold": folds,
        "weather_proxy_only": True, "market_prices_used": False,
        "confirmed_model_improvement": False,
    }


def run(preflight_only: bool):
    if not preflight_only and (OUTPUT / "manifest.json").is_file():
        raise RuntimeError("single frozen #42 development score is immutable; use --preflight-only and the independent saved-row audit")
    guard_registry()
    original = read_original()
    cfg = strict_source_paths(family.load_config(family.CFG))
    base, _, _, folds, _, rows, side, _, _, _, features = family.prepare(cfg, "B")
    v5 = base.V5
    alphas = [float(x) for x in cfg["model"]["ridge_alphas"]]
    g0, g1, gstep = map(float, cfg["model"]["threshold_grid_degf"])
    if (g0, g1, gstep) != (40, 110, 1) or len(features) != 4:
        raise RuntimeError("frozen B feature/grid contract changed")
    s0, s1, step = map(float, cfg["model"]["scale_grid_degf"])
    scales = np.arange(s0, s1 + step / 2, step)
    models, parity = verify_baseline(folds, original, base, rows, side, features, v5, alphas, scales)
    existing = OUTPUT / "PARENT_REPRODUCTION.json"
    if existing.is_file() and json.loads(existing.read_text()) != parity:
        raise RuntimeError("clean-source B parity differs from original immutable parent reproduction")
    if not preflight_only:
        OUTPUT.mkdir(parents=True, exist_ok=True)
        if not existing.exists():
            existing.write_text(json.dumps(parity, indent=2, sort_keys=True) + "\n")
    print("FROZEN PARENT REPRODUCED ON ALL 28 FOLDS", flush=True)
    if preflight_only:
        proof = ROOT / "reports/research/researcher5_nonlinear_c1b_v1/CLEAN_GIT_PARENT_REPLAY.json"
        proof.write_bytes((json.dumps({"status": "EXACT_CLEAN_SOURCE_PARENT_REPLAY_PASS",
                                     "original_parent_reproduction": parity,
                                     "independent_clean_git_recovery_used": True,
                                     "dirty_other_worktrees_accessed": False}, indent=2, sort_keys=True) + "\n").encode("utf-8"))
        return parity

    scored = []
    trained = []
    for f in folds:
        st, fid = f["station"], int(f["fold_id"])
        full = [r for r in rows[st] if r["date"] < min(f["calibration_dates"])]
        cal = base.rows_for_dates(rows[st], f["calibration_dates"])
        test = base.rows_for_dates(rows[st], f["test_dates"])
        full, _ = family.append_family(full, side, features)
        cal, _ = family.append_family(cal, side, features)
        test, _ = family.append_family(test, side, features)
        ta, ca, te = v5.arrays(full), v5.arrays(cal), v5.arrays(test)
        ridge, scale = models[(st, fid)]
        t_ridge = v5.predict_ridge(ta["features"], ridge)
        t_location = v5.candidate_location(ta, t_ridge)
        booster = HistGradientBoostingRegressor(
            max_iter=40, learning_rate=.05, max_leaf_nodes=7, min_samples_leaf=120,
            l2_regularization=100, early_stopping=False, random_state=SEED,
        )
        booster.fit(ta["features"], ta["labels"] - t_location,
                    sample_weight=v5.date_weights(ta["dates"]))
        cal_delta = booster.predict(ca["features"])
        cal_ridge = v5.predict_ridge(ca["features"], ridge)
        cal_target = v5.target_survival(ca["labels"], GRID)
        scores = {}
        for blend in BLENDS:
            location = candidate_location(v5, ca, cal_ridge, cal_delta, blend)
            prob = v5.logistic(location, GRID, scale)
            scores[blend] = v5.equal_date_mean(v5.crps_rows(cal_target, prob), ca["dates"])
        blend = min(BLENDS, key=lambda x: (scores[x], x))
        test_ridge = v5.predict_ridge(te["features"], ridge)
        loc = candidate_location(v5, te, test_ridge, booster.predict(te["features"]), blend)
        prob = v5.logistic(loc, GRID, scale)
        crps = v5.crps_rows(v5.target_survival(te["labels"], GRID), prob)
        for i, row in enumerate(test):
            key = (st, fid, row["date"], row["time"])
            b = original[key]
            b_loc = float(b["candidate_location_f"])
            b_crps = float(b["candidate_crps_degf"])
            label = float(te["labels"][i])
            scored.append({
                "station": st, "fold_id": fid, "event_local_date": row["date"],
                "decision_time_utc": row["time"], "label_max_temp_f": label,
                "b_location_f": b_loc, "candidate_location_f": float(loc[i]),
                "b_scale_f": scale, "selected_blend": blend,
                "b_crps_f": b_crps, "candidate_crps_f": float(crps[i]),
                "delta_crps_f": float(crps[i]) - b_crps,
                "b_absolute_error_f": abs(label - b_loc),
                "candidate_absolute_error_f": abs(label - float(loc[i])),
                "candidate_survival_40_to_110_f": "|".join(f"{float(p):.9f}" for p in prob[i]),
            })
        trained.append({"station": st, "fold_id": fid, "training_rows": len(full),
                        "calibration_rows": len(cal), "test_rows": len(test),
                        "frozen_b_alpha": ridge["alpha"], "frozen_b_scale_f": scale,
                        "selected_blend": blend, "calibration_crps_by_blend": {str(k): v for k, v in scores.items()}})
        print(f"CANDIDATE {st} fold {fid}: {len(test)} test rows, calibration blend {blend}", flush=True)
    if len(scored) != len(original) or len({(r["station"], r["fold_id"], r["event_local_date"], r["decision_time_utc"]) for r in scored}) != len(original):
        raise RuntimeError("candidate lost or duplicated frozen B test keys")
    metrics = summarize(scored, trained)
    pred = OUTPUT / "scored_rows.csv.gz"
    write_gzip(pred, scored)
    manifest = {"experiment_id": EXPERIMENT, "evidence": "exposed retrospective development",
                "registry_sha256": sha(REGISTRY), "frozen_b_predictions_sha256": sha(B_PREDICTIONS),
                "scorer_sha256": sha(Path(__file__)), "rows": len(scored),
                "scored_rows_sha256": sha(pred), "original_b_reproduction": parity}
    (OUTPUT / "metrics.json").write_text(json.dumps(metrics, sort_keys=True, indent=2) + "\n")
    (OUTPUT / "manifest.json").write_text(json.dumps(manifest, sort_keys=True, indent=2) + "\n")
    print(json.dumps({"verdict": metrics["verdict"], "pooled_delta_crps_f": metrics["equal_station_date_candidate_minus_b_crps_f"], "ci": metrics["station_date_bootstrap_95pct_ci"], "station_improvements": metrics["station_point_improvement_count"], "safety_pass": metrics["station_safety_pass"] and metrics["tail_safety_pass"]}, indent=2), flush=True)
    return metrics


def main():
    p = argparse.ArgumentParser()
    mode = p.add_mutually_exclusive_group(required=True)
    mode.add_argument("--preflight-only", action="store_true")
    mode.add_argument("--score", action="store_true")
    args = p.parse_args()
    run(preflight_only=args.preflight_only)


if __name__ == "__main__":
    main()
