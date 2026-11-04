"""Predeclared four-feature hour interaction against hash-locked C1+B.

All inputs are existing local files. Run only after the preregistration, this
script and tests are committed. Fails closed if the frozen parent cannot be
reproduced on each scored decision.
"""
from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import importlib.util
import json
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
CANONICAL_SOURCE = ROOT.parent / "full-history-causal-training-panel-v1"
EXPERIMENT = "time_gated_residual_interactions_v1"
REGISTRY = ROOT / "experiments/registry" / (EXPERIMENT + ".json")
FAMILY_PATH = ROOT / "scripts/research/score_full_history_feature_family_v1.py"
SCORED_B = ROOT / "reports/research/full_history_feature_mechanisms_v1/scored/B"
OUTPUT = ROOT / "reports/research" / EXPERIMENT / "scored"
ALPHAS = (0.1, 1.0, 10.0, 100.0, 1000.0)
RESIDUAL_FEATURES = (25, 26, 27, 28)
SEED = 20261103
BOOTSTRAPS = 4000


def digest(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as src:
        for part in iter(lambda: src.read(1 << 20), b""):
            h.update(part)
    return h.hexdigest()


def load_module(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def add_interactions(matrix: np.ndarray) -> np.ndarray:
    """Recover local clock from the two accepted C1 harmonic features."""
    if matrix.ndim != 2 or matrix.shape[1] != 29:
        raise ValueError("expected exact frozen 29-feature B matrix")
    sine = matrix[:, 15]
    cosine = matrix[:, 16]
    if not np.all(np.isfinite(sine) & np.isfinite(cosine)):
        raise ValueError("missing local-clock features")
    hour = (np.arctan2(sine, cosine) % (2 * np.pi)) * 12 / np.pi
    if np.any((hour < 5 - 1e-8) | (hour > 19 + 1e-8)):
        raise ValueError("decision outside predeclared 05:00-19:00 local grid")
    h = np.clip((hour - 5) / 14, 0, 1)
    interactions = matrix[:, RESIDUAL_FEATURES] * h[:, None]
    return np.column_stack((matrix, interactions))


def rows_to_arrays(rows: list[dict], side: dict, features: list[str], family, v5):
    joined, present = family.append_family(rows, side, features)
    values = v5.arrays(joined)
    if values["features"].shape[1] != 29:
        raise RuntimeError("parent B feature count changed")
    return values, add_interactions(values["features"]), present


def select_model(v5, train: dict, matrix: np.ndarray, cal: dict, cal_x: np.ndarray,
                 grid: np.ndarray, scale: float):
    target = v5.target_survival(cal["labels"], grid)
    selected = None
    for alpha in ALPHAS:
        model = v5.fit_ridge(matrix, train["labels"] - train["base"], train["dates"], alpha)
        location = v5.candidate_location(cal, v5.predict_ridge(cal_x, model))
        score = v5.equal_date_mean(v5.crps_rows(target, v5.logistic(location, grid, scale)), cal["dates"])
        choice = (float(score), -float(alpha), model)
        if selected is None or choice[:2] < selected[:2]:
            selected = choice
    return selected[2], selected[0]


def load_locked_parent(reg: dict) -> tuple[dict, dict, dict]:
    expected = {
        "predictions.csv.gz": reg["parent_predictions_sha256"],
        "manifest.json": reg["parent_scored_manifest_sha256"],
    }
    for name, sha in expected.items():
        path = SCORED_B / name
        if not path.is_file() or digest(path) != sha:
            raise RuntimeError(f"frozen B artifact mismatch: {path}")
    with gzip.open(SCORED_B / "predictions.csv.gz", "rt", newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    parent = {}
    for row in rows:
        key = (row["station"], int(row["fold_id"]), row["event_local_date"], row["decision_time_utc"])
        if key in parent:
            raise RuntimeError("duplicate frozen parent key")
        parent[key] = row
    folds = {(r["station"], int(r["fold_id"])): r
             for r in json.loads((SCORED_B / "folds.json").read_text(encoding="utf-8"))}
    if len(parent) != 42657 or len(folds) != 28:
        raise RuntimeError("frozen parent row/fold count drift")
    return parent, folds, json.loads((SCORED_B / "manifest.json").read_text(encoding="utf-8"))


def assess(rows: list[dict]) -> dict:
    diff = "candidate_minus_b_crps_f"
    # The frozen B helper resamples station-dates, never 15-minute rows.
    family = load_module(FAMILY_PATH, "frozen_family_summary")
    primary = family.equal_station_date(rows, diff)
    ci = family.bootstrap(rows, diff, SEED, BOOTSTRAPS)
    stations = {}
    for st in sorted({r["station"] for r in rows}):
        selected = [r for r in rows if r["station"] == st]
        stations[st] = {
            "dates": len({r["event_local_date"] for r in selected}),
            "decisions": len(selected),
            "delta_crps_f": family.equal_station_date(selected, diff),
            "date_bootstrap_95pct_ci": family.station_bootstrap(rows, diff, st, SEED, BOOTSTRAPS),
            "delta_mae_f": float(np.mean([r["candidate_abs_error_f"] - r["b_abs_error_f"] for r in selected])),
        }
    b_abs = np.asarray([r["b_abs_error_f"] for r in rows]); c_abs = np.asarray([r["candidate_abs_error_f"] for r in rows])
    b_crps = np.asarray([r["b_crps_f"] for r in rows]); c_crps = np.asarray([r["candidate_crps_f"] for r in rows])
    tail = {
        "delta_p95_abs_error_f": float(np.quantile(c_abs, .95) - np.quantile(b_abs, .95)),
        "delta_p99_crps_f": float(np.quantile(c_crps, .99) - np.quantile(b_crps, .99)),
    }
    improved = sum(x["delta_crps_f"] < 0 for x in stations.values())
    station_safe = all(x["date_bootstrap_95pct_ci"][0] <= 0 for x in stations.values())
    passed = (primary <= -.01 and ci[1] < 0 and improved >= 6 and station_safe
              and tail["delta_p95_abs_error_f"] <= .25 and tail["delta_p99_crps_f"] <= .25)
    return {
        "experiment_id": EXPERIMENT,
        "status": "RETROSPECTIVE_EXPOSED_DEVELOPMENT",
        "verdict": "ADVANCE_TO_FRESH_CONFIRMATION_ONLY" if passed else "REJECT_NO_PROMOTION",
        "decisions": len(rows), "stations_count": len(stations),
        "candidate_minus_b_equal_station_date_crps_f": primary,
        "bootstrap_95pct_ci_f": ci,
        "parent_b_equal_station_date_crps_f": family.equal_station_date(rows, "b_crps_f"),
        "candidate_equal_station_date_crps_f": family.equal_station_date(rows, "candidate_crps_f"),
        "stations_improved": improved, "station_safety_pass": station_safe,
        "tails": tail, "stations": stations, "advance_gate_pass": passed,
        "market_inputs_used": False, "downloaded_data": False,
        "limitations": "Exposed retrospective labels, assumed as-of availability, ACIS proxy, not independent confirmation or trade PnL",
    }


def run() -> dict:
    reg = json.loads(REGISTRY.read_text(encoding="utf-8"))
    if reg["experiment_id"] != EXPERIMENT or reg["phase"] != "preregistered_before_first_score":
        raise RuntimeError("invalid preregistration")
    parent, parent_folds, parent_manifest = load_locked_parent(reg)
    family = load_module(FAMILY_PATH, "frozen_family")
    # The original hashed release is on disk in this repository-local checkout.
    # Later branches reserialized several JSON metadata files, preserving their
    # parsed contents but changing SHA-256. Read the byte-exact release without
    # modifying any existing checkout, score, source, or benchmark file.
    if not CANONICAL_SOURCE.is_dir():
        raise RuntimeError("missing byte-exact local frozen release checkout")
    family.ROOT = CANONICAL_SOURCE
    family.CFG = CANONICAL_SOURCE / "reports/research/full_history_feature_mechanisms_v1/config.json"
    family.BASE_SCRIPT = CANONICAL_SOURCE / "scripts/research/evaluate_full_history_c1_baseline_v1.py"
    c = family.load_config(family.CFG)
    base, bc, _, folds, _, by_station, side, eligibility, counts, side_manifest, features = family.prepare(c, "B")
    if side_manifest["output"]["sha256"] != reg["parent_sidecar_sha256"]:
        raise RuntimeError("B source sidecar identity drift")
    v5 = base.V5
    grid = np.arange(40, 111, dtype=float)
    output = []
    fold_reports = []
    seen = set()
    for fold in folds:
        st, fid = fold["station"], int(fold["fold_id"])
        original = by_station[st]
        full = [r for r in original if r["date"] < min(fold["calibration_dates"])]
        calibration = base.rows_for_dates(original, fold["calibration_dates"])
        test = base.rows_for_dates(original, fold["test_dates"])
        t, tx, _ = rows_to_arrays(full, side, features, family, v5)
        ca, cax, _ = rows_to_arrays(calibration, side, features, family, v5)
        te, tex, _ = rows_to_arrays(test, side, features, family, v5)
        pf = parent_folds[(st, fid)]
        if (len(full), len(calibration), len(test)) != (pf["full_training_rows"], pf["calibration_rows"], pf["test_rows"]):
            raise RuntimeError(f"B fold counts drift at {st}/{fid}")
        scale = float(pf["candidate_scale_f"])
        b = v5.fit_ridge(t["features"], t["labels"]-t["base"], t["dates"], float(pf["candidate_alpha"]))
        b_loc = v5.candidate_location(te, v5.predict_ridge(te["features"], b))
        b_crps = v5.crps_rows(v5.target_survival(te["labels"], grid), v5.logistic(b_loc, grid, scale))
        for i, r in enumerate(test):
            key = (st, fid, r["date"], r["time"])
            if key not in parent or key in seen:
                raise RuntimeError("frozen parent key mismatch")
            stored = parent[key]
            if (abs(b_loc[i] - float(stored["candidate_location_f"])) > 1e-8
                    or abs(b_crps[i] - float(stored["candidate_crps_degf"])) > 1e-8):
                raise RuntimeError(f"frozen B prediction/score reproduction failure at {key}")
            seen.add(key)
        candidate, cal_score = select_model(v5, t, tx, ca, cax, grid, scale)
        cand_loc = v5.candidate_location(te, v5.predict_ridge(tex, candidate))
        cand_crps = v5.crps_rows(v5.target_survival(te["labels"], grid), v5.logistic(cand_loc, grid, scale))
        for i, r in enumerate(test):
            output.append({
                "station": st, "fold_id": fid, "event_local_date": r["date"], "decision_time_utc": r["time"],
                "b_location_f": float(b_loc[i]), "candidate_location_f": float(cand_loc[i]),
                "label_max_temp_f": float(te["labels"][i]), "b_crps_f": float(b_crps[i]),
                "candidate_crps_f": float(cand_crps[i]), "candidate_minus_b_crps_f": float(cand_crps[i]-b_crps[i]),
                "b_abs_error_f": float(abs(b_loc[i]-te["labels"][i])),
                "candidate_abs_error_f": float(abs(cand_loc[i]-te["labels"][i])),
            })
        fold_reports.append({"station": st, "fold_id": fid, "training": len(full), "calibration": len(calibration),
                             "test": len(test), "alpha": float(candidate["alpha"]), "fixed_b_scale": scale,
                             "candidate_calibration_crps_f": cal_score, "parent_reproduced": True})
        print(f"PASS parent reproduced; candidate fold {st}/{fid}: {len(test)} matching rows", flush=True)
    if len(seen) != 42657 or seen != set(parent):
        raise RuntimeError("incomplete matched test universe")
    if not all(np.isfinite(float(r["candidate_crps_f"])) for r in output):
        raise RuntimeError("nonfinite candidate CRPS")
    metrics = assess(output)
    OUTPUT.mkdir(parents=True, exist_ok=True)
    predictions = OUTPUT / "predictions.csv.gz"
    family.write_gzip(predictions, output)
    folds_out = OUTPUT / "folds.json"
    folds_out.write_text(json.dumps(fold_reports, sort_keys=True, indent=2)+"\n", encoding="utf-8")
    metrics_out = OUTPUT / "metrics.json"
    metrics_out.write_text(json.dumps(metrics, sort_keys=True, indent=2)+"\n", encoding="utf-8")
    manifest = {
        "experiment_id": EXPERIMENT, "verdict": metrics["verdict"], "parents_reproduced": 28,
        "registry_sha256": digest(REGISTRY), "scorer_sha256": digest(Path(__file__)),
        "parent_scored_manifest_sha256": reg["parent_scored_manifest_sha256"],
        "parent_predictions_sha256": reg["parent_predictions_sha256"],
        "parent_sidecar_sha256": reg["parent_sidecar_sha256"],
        "output": {p.name: {"sha256": digest(p), "bytes": p.stat().st_size}
                   for p in (predictions, folds_out, metrics_out)},
        "market_used": False, "downloaded_data": False,
    }
    (OUTPUT / "manifest.json").write_text(json.dumps(manifest, sort_keys=True, indent=2)+"\n", encoding="utf-8")
    return metrics


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.parse_args()
    report = run()
    print(json.dumps({k: report[k] for k in ("verdict", "decisions", "candidate_minus_b_equal_station_date_crps_f", "bootstrap_95pct_ci_f", "stations_improved", "advance_gate_pass")}, indent=2))
