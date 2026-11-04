"""One frozen five-minute-trajectory prequential residual experiment (#54).

Reuses the *structure* of the committed #48 OOF method, and adds four causal
five-minute observed temperature increments solely to the nonlinear booster.
The original 29-feature B ridge, OOF ridge-target chronology, and test folds
remain frozen. Missing/ineligible C rows receive unchanged frozen B forecasts.
No data collection, internet downloads, trading or repeated scoring.
"""

from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import importlib.util
import json
import math
import subprocess
import sys
from collections import defaultdict
from datetime import date, timedelta
from pathlib import Path

import numpy as np
from sklearn.ensemble import HistGradientBoostingRegressor

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts/research"))
import audit_researcher6_r5_clean_source_v1 as source  # noqa: E402

EXPERIMENT = "researcher7_five_minute_trajectory_v1"
REGISTRY = ROOT / "experiments/registry" / (EXPERIMENT + ".json")
OUTPUT = ROOT / "reports/research" / EXPERIMENT / "scored"
SIDE_C = ROOT / "reports/research/full_history_feature_mechanisms_v1/sidecars/C.csv.gz"
SIDE_C_MANIFEST = ROOT / "reports/research/full_history_feature_mechanisms_v1/sidecars/C.MANIFEST.json"
ORIGINAL_B = ROOT / "reports/research/full_history_feature_mechanisms_v1/scored/B/predictions.csv.gz"
FEATURES_C = (
    "temp_delta_0_5m_f", "temp_delta_5_10m_f",
    "temp_delta_10_15m_f", "temp_delta_15_20m_f",
)
PREQUENTIAL_REFERENCE_SHA = "2fa334b0cf33e144cf4cc07f088850c1677751efb8eec8ca24f3074f6258feb0"
WIDTH_REFERENCE_SHA = "70b12a3d69d89b48e9a18cbc27b1aa872ab2a266dafd6567053ecd93984938bc"
STATIONS = ("KATL", "KAUS", "KBOS", "KDEN", "KLAX", "KMSY", "KPHX", "KSEA")
OOF_BLOCKS = 4
BLOCK_DAYS = 21
OUTCOME_AGE_DAYS = 7
INNER_RIDGE_ALPHA = 10.0
COMPLETE_C_MIN_DATES = 40
BLENDS = (0.0, 0.25, 0.5)
SEED = 20261103
GRID = np.arange(40., 111., dtype=float)
REQUIRED_KEYS = 42657
REQUIRED_FOLDS = 28


def sha(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for part in iter(lambda: stream.read(1 << 20), b""):
            h.update(part)
    return h.hexdigest()


def ensure_sha(path: Path, expected: str, label: str) -> None:
    if not path.is_file() or sha(path) != expected:
        raise RuntimeError(f"{label} source path/SHA differs from preregistration: {path}")


def committed_prediction_file(path: Path, expected_sha: str) -> dict:
    """Require HEAD's Git blob to match the original frozen external output."""
    path = path.resolve()
    root = Path(subprocess.check_output(
        ["git", "-C", str(path.parent), "rev-parse", "--show-toplevel"],
        text=True,
    ).strip())
    rel = path.relative_to(root).as_posix()
    blob = subprocess.check_output(["git", "-C", str(root), "show", f"HEAD:{rel}"])
    if hashlib.sha256(blob).hexdigest() != expected_sha:
        raise RuntimeError("reference component not committed with expected SHA")
    ensure_sha(path, expected_sha, "reference component")
    return {"commit": subprocess.check_output(
        ["git", "-C", str(root), "rev-parse", "HEAD"], text=True,
    ).strip(), "relative_path": rel, "sha256": expected_sha}


def load_component_scores(path: Path, expected_sha: str) -> tuple[dict, dict]:
    proof = committed_prediction_file(path, expected_sha)
    rows = {}
    with gzip.open(path, "rt", encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        required = {"station", "fold_id", "event_local_date", "decision_time_utc",
                    "candidate_crps_f", "b_crps_f"}
        if not required.issubset(reader.fieldnames or []):
            raise RuntimeError("component source does not have frozen prediction contract")
        for row in reader:
            key = (row["station"], int(row["fold_id"]),
                   row["event_local_date"], row["decision_time_utc"])
            if key in rows:
                raise RuntimeError("component source contains duplicate key")
            rows[key] = row
    if len(rows) != REQUIRED_KEYS:
        raise RuntimeError("component source does not cover all frozen B decisions")
    return rows, proof


def load_C_features(folds: list[dict]) -> tuple[dict[tuple[str,str,str], np.ndarray], dict]:
    """Read only the committed local C-source snapshot required by original folds.

    Filter early unused history while streaming; the OOF ridge still trains on
    complete original B history and needs C only for residual-target dates.
    """
    ensure_sha(SIDE_C, "7138c4b11814aa8908b76efa1c1123a5b9deece45297faa49c91af32f965f485",
               "C original sidecar")
    ensure_sha(SIDE_C_MANIFEST, "c421532f56db927d08456cb896de4c0bfc1a8e328dbbb47a6050a58b77bab669",
               "C original sidecar manifest")
    m = json.loads(SIDE_C_MANIFEST.read_text(encoding="utf-8"))
    if m.get("family") != "C" or m.get("model_scoring_performed") is not False:
        raise RuntimeError("C-sidecar metadata changed or contains scores")
    if m["output"]["sha256"] != sha(SIDE_C):
        raise RuntimeError("C sidecar source identity drift")
    if len(folds) != REQUIRED_FOLDS:
        raise RuntimeError("source fold-count drift")
    earliest = min(date.fromisoformat(min(f["calibration_dates"])) for f in folds)
    latest = max(max(f["test_dates"]) for f in folds)
    first = earliest - timedelta(days=91)
    data: dict[tuple[str,str,str], np.ndarray] = {}
    accepted, partial = 0, 0
    with gzip.open(SIDE_C, "rt", encoding="utf-8", newline="") as file:
        reader = csv.DictReader(file)
        required = {"station", "event_local_date", "decision_time_utc",
                    "obs_5m_history_complete", "missing_reason", *FEATURES_C}
        if not required.issubset(reader.fieldnames or []):
            raise RuntimeError("C source columns changed")
        for row in reader:
            day = row["event_local_date"]
            if day < first.isoformat() or day > latest:
                continue
            key = (row["station"], day, row["decision_time_utc"])
            if key in data:
                raise RuntimeError("C source has duplicate decision key")
            values = np.array([
                float(row[f]) if row[f].strip() else np.nan for f in FEATURES_C
            ])
            valid = (
                row["obs_5m_history_complete"] == "1"
                and not row["missing_reason"].strip()
                and np.isfinite(values).all()
            )
            data[key] = values if valid else np.full(4, np.nan)
            accepted += int(valid)
            partial += int(not valid)
    if not data:
        raise RuntimeError("no original C source rows available")
    return data, {
        "first_target_date": first.isoformat(),
        "last_test_date": latest,
        "rows": len(data), "eligible_rows": accepted,
        "ineligible_rows": partial,
        "c_sidecar_sha256": sha(SIDE_C),
        "c_manifest_sha256": sha(SIDE_C_MANIFEST),
    }


def trajectory_matrix(rows: list[dict], feature_source: dict) -> np.ndarray:
    """Keep the original row order; missing history becomes four NaNs."""
    output = np.empty((len(rows), 4), dtype=float)
    for i, row in enumerate(rows):
        key = (row["station"], row["date"], row["time"])
        output[i] = feature_source.get(key, np.full(4, np.nan))
    return output


def optional_booster_delta(booster, b_features: np.ndarray, c_features: np.ndarray) -> np.ndarray:
    """The preregistered missing-C fallback is exactly zero center correction."""
    complete = np.isfinite(c_features).all(axis=1)
    delta = np.zeros(len(b_features), dtype=float)
    if booster is not None and np.any(complete):
        delta[complete] = booster.predict(np.hstack([b_features[complete], c_features[complete]]))
    return delta


def windows(calibration_start: date) -> list[tuple[date, date, date]]:
    """Ascending target ranges: [C-91,C-70)...[C-28,C-7).

    Returns (start_inclusive, end_exclusive, last_allowed_ridge_train_date).
    End-exclusive + age gap also excludes all outer-calibration labels.
    """
    result = []
    for index in reversed(range(OOF_BLOCKS)):
        start = calibration_start - timedelta(
            days=OUTCOME_AGE_DAYS + (index + 1) * BLOCK_DAYS
        )
        end = start + timedelta(days=BLOCK_DAYS)
        allowed = start - timedelta(days=OUTCOME_AGE_DAYS)
        if end > calibration_start - timedelta(days=OUTCOME_AGE_DAYS):
            raise ValueError("inner OOF target labels too near outer calibration")
        if result and result[-1][1] != start:
            raise ValueError("inner OOF blocks are not contiguous")
        result.append((start, end, allowed))
    if len(result) != OOF_BLOCKS:
        raise ValueError("wrong number of frozen blocks")
    return result


def choose_block_indices(dates: np.ndarray, start: date, end: date, last_train: date):
    if not (last_train < start < end):
        raise ValueError("invalid chronological block boundary")
    # All source panel dates are ISO yyyy-mm-dd and lexicographically ordered.
    training = np.flatnonzero(dates <= last_train.isoformat())
    targets = np.flatnonzero((dates >= start.isoformat()) & (dates < end.isoformat()))
    if np.intersect1d(training, targets).size:
        raise ValueError("inner training/OOF target index collision")
    if any(date.fromisoformat(dates[i]) > last_train for i in training):
        raise ValueError("inner regression fitted on future label")
    if any(not start <= date.fromisoformat(dates[i]) < end for i in targets):
        raise ValueError("inner OOF row outside registered window")
    return training, targets


def train_oof_booster(v5, all_train: dict, calibration_start: date,
                      C_extra: np.ndarray):
    """Fit purged B-only OOF ridges; learn errors from B29 + eligible C4.

    All target rows are excluded from the ridge predicting them. The four
    source-native observed temperature changes are available by their own
    original decision key and are never used to train the underlying ridge.
    """
    x = all_train["features"]
    y = all_train["labels"]
    d = np.asarray(all_train["dates"], dtype="U10")
    if x.shape[1] != 29 or len(x) != len(y) or len(d) != len(y):
        raise ValueError("not the original 29-feature B matrix")
    if C_extra.shape != (len(x), 4):
        raise ValueError("C trajectory must have exactly four values per B row")
    if not np.isfinite(y).all():
        raise ValueError("nonfinite retrospective training outcome")
    if any(s >= calibration_start.isoformat() for s in d):
        raise ValueError("future original-calibration/test row reached learner")
    oof_x = []
    oof_y = []
    oof_dates = []
    metadata = []
    seen_target = set()
    for start, end, latest_train in windows(calibration_start):
        train_ix, target_ix = choose_block_indices(d, start, end, latest_train)
        if len(train_ix) < 1000 or len({d[i] for i in train_ix}) < 30:
            raise ValueError("too few historical rows for prequential ridge")
        if len(target_ix) == 0:
            raise ValueError("empty registered prequential target block")
        if any(int(i) in seen_target for i in target_ix):
            raise ValueError("same OOF row used as residual target twice")
        seen_target.update(map(int, target_ix))
        eligible_mask = np.isfinite(C_extra[target_ix]).all(axis=1)
        selected_ix = target_ix[eligible_mask]
        previous = v5.fit_ridge(
            x[train_ix], y[train_ix] - all_train["base"][train_ix],
            [d[i] for i in train_ix], INNER_RIDGE_ALPHA,
        )
        if len(selected_ix):
            target_vals = {
                "base": all_train["base"][selected_ix],
                "maximum": all_train["maximum"][selected_ix],
            }
            target_centers = v5.candidate_location(
                target_vals, v5.predict_ridge(x[selected_ix], previous)
            )
            residuals = y[selected_ix] - target_centers
            if not np.isfinite(residuals).all():
                raise ValueError("nonfinite eligible C OOF residual targets")
            oof_x.append(np.hstack((x[selected_ix], C_extra[selected_ix])))
            oof_y.append(residuals)
            oof_dates.extend(d[selected_ix].tolist())
        metadata.append({
            "target_first_date": start.isoformat(),
            "target_end_exclusive": end.isoformat(),
            "latest_allowed_ridge_train_date": latest_train.isoformat(),
            "actual_last_ridge_train_date": str(max(d[train_ix])),
            "training_dates": len(set(d[train_ix])),
            "training_rows": len(train_ix),
            "target_dates": len(set(d[target_ix])),
            "target_rows": len(target_ix),
            "target_C_eligible_dates": len(set(d[selected_ix])),
            "target_C_eligible_rows": len(selected_ix),
            "target_C_missing_rows": len(target_ix) - len(selected_ix),
        })
    complete_days = len(set(oof_dates))
    info = {
        "oof_target_rows": sum(len(arr) for arr in oof_y),
        "oof_target_dates": len({d[i] for i in seen_target}),
        "oof_C_eligible_dates": complete_days,
        "oof_C_eligible_fraction": complete_days / len({d[i] for i in seen_target}),
        "oof_row_disjoint": True,
        "blocks": metadata,
        "fixed_inner_ridge_alpha": INNER_RIDGE_ALPHA,
        "frozen_B_features": 29,
        "added_C_features": list(FEATURES_C),
    }
    if complete_days < COMPLETE_C_MIN_DATES:
        info["disabled_no_C_support"] = True
        return None, info
    x_all = np.vstack(oof_x)
    y_all = np.concatenate(oof_y)
    if x_all.shape[1] != 33:
        raise ValueError("augmented booster must see precisely B29+C4 inputs")
    booster = HistGradientBoostingRegressor(
        max_iter=40, learning_rate=0.05, max_leaf_nodes=7,
        min_samples_leaf=120, l2_regularization=100,
        early_stopping=False, random_state=SEED,
    )
    booster.fit(x_all, y_all, sample_weight=v5.date_weights(oof_dates))
    info["disabled_no_C_support"] = False
    return booster, info


def check_survival(prob: np.ndarray):
    if (not np.isfinite(prob).all() or prob.min() < 0 or prob.max() > 1
            or np.any(np.diff(prob, axis=1) > 1e-12)):
        raise ValueError("candidate survival distribution invalid")
    # Canonical D011 integer bands for contiguous floor..ceiling.
    # Here c=60, f=65: P(<60), P(60..65), P(>65) form a partition.
    below = 1.0 - prob[:, 60 - 40]
    between = prob[:, 60 - 40] - prob[:, 66 - 40]
    above = prob[:, 66 - 40]
    if not np.allclose(below + between + above, 1.0, rtol=0, atol=1e-12):
        raise ValueError("integer contract normalization failed")


def by_station_date(scored: list[dict], field: str) -> float:
    groups: dict[str, dict[str, list[float]]] = defaultdict(lambda: defaultdict(list))
    for row in scored:
        groups[row["station"]][row["event_local_date"]].append(float(row[field]))
    return float(np.mean([
        np.mean([np.mean(v) for v in dates.values()])
        for dates in groups.values()
    ]))


def paired_station_date(scored: list[dict], field: str, n: int = 4000,
                        seed: int = SEED) -> dict:
    """Preserve intraday dependence using station-date means as independent units."""
    grouped: dict[str, dict[str, list[float]]] = defaultdict(lambda: defaultdict(list))
    for row in scored:
        grouped[row["station"]][row["event_local_date"]].append(float(row[field]))
    if set(grouped) != set(STATIONS):
        raise RuntimeError(f"not all eight stations have support for {field}")
    rng = np.random.default_rng(seed)
    draws = np.zeros(n, dtype=float)
    station = {}
    for st in STATIONS:
        arr = np.array([np.mean(v) for v in grouped[st].values()], dtype=float)
        sampled = arr[rng.integers(0, len(arr), size=(n, len(arr)))].mean(axis=1)
        draws += sampled / len(STATIONS)
        station[st] = {
            "station_dates": len(arr),
            "mean_delta_f": float(arr.mean()),
            "ci95_f": [float(z) for z in np.quantile(sampled, (0.025, 0.975))],
        }
    return {
        "delta_f": float(np.mean([station[st]["mean_delta_f"] for st in STATIONS])),
        "ci95_f": [float(z) for z in np.quantile(draws, (0.025, 0.975))],
        "by_station": station,
        "decisions": len(scored),
        "independent_station_dates": sum(len(x) for x in grouped.values()),
    }


def diagnostics(scored: list[dict], folds: list[dict]) -> dict:
    grouped: dict[tuple[str, int], list[dict]] = defaultdict(list)
    for row in scored:
        grouped[(row["station"], int(row["fold_id"]))].append(row)
    fold_results = []
    for (station, fold_id), group in sorted(grouped.items()):
        fold_results.append({
            "station": station, "fold_id": fold_id,
            "decisions": len(group),
            "station_dates": len({x["event_local_date"] for x in group}),
            "candidate_minus_B_crps_f": by_station_date(group, "delta_crps_f"),
        })
    bands = {}
    for label, lo, hi in (
        ("05:00-08:59", "05:00", "09:00"),
        ("09:00-13:59", "09:00", "14:00"),
        ("14:00-19:00", "14:00", "19:01"),
    ):
        selection = [r for r in scored if lo <= r["local_time"] < hi]
        bands[label] = {
            "decisions": len(selection),
            "station_dates": len({(r["station"], r["event_local_date"]) for r in selection}),
            "candidate_minus_B_crps_f": by_station_date(selection, "delta_crps_f"),
        }
    conditional = {}
    for name, subset in (
        ("B_complete", [r for r in scored if r["B_features_complete"]]),
        ("B_partial_or_missing", [r for r in scored if not r["B_features_complete"]]),
        ("C_trajectory_eligible", [r for r in scored if r["C_trajectory_eligible"]]),
        ("C_trajectory_B_fallback", [r for r in scored if not r["C_trajectory_eligible"]]),
    ):
        conditional[name] = {
            "decision_count": len(subset),
            "station_date_count": len({(r["station"], r["event_local_date"]) for r in subset}),
            "candidate_minus_B_crps_f": by_station_date(subset, "delta_crps_f") if subset else None,
            "candidate_minus_prequential_48_crps_f": (
                by_station_date(subset, "delta_vs_prequential_48_crps_f") if subset else None
            ),
        }
    return {
        "folds": fold_results, "time_bands": bands,
        "weather_feature_coverage": conditional,
        "train_oof_total_dates_by_fold": {
            f"{f['station']}/{f['fold_id']}": f["oof"]["oof_target_dates"] for f in folds
        },
    }


def score(prequential_path: Path, width_path: Path, preflight_only: bool = False):
    spec = json.loads(REGISTRY.read_text(encoding="utf-8"))
    if spec["experiment_id"] != EXPERIMENT or spec["search_limit"] != 1:
        raise RuntimeError("experiment registration altered")
    if (OUTPUT / "metrics.json").exists():
        raise RuntimeError("registered one-score budget already spent; refusing to overwrite")
    ensure_sha(ORIGINAL_B, source.B_PRED_SHA, "frozen B predictions")
    prequential, prequential_proof = load_component_scores(
        prequential_path, PREQUENTIAL_REFERENCE_SHA,
    )
    width, width_proof = load_component_scores(width_path, WIDTH_REFERENCE_SHA)
    r5 = source.load_r5_scorer()
    r5.guard_registry()
    original = r5.read_original()
    cfg = r5.strict_source_paths(r5.family.load_config(r5.family.CFG))
    base, _bc, _pp, folds, _tmp, rows, side, _eligible, _counts, _m, features = (
        r5.family.prepare(cfg, "B")
    )
    if "B_sidecar" not in source.source_redirects:
        raise RuntimeError("uncertified B feature sidecar path")
    if len(folds) != REQUIRED_FOLDS or len(original) != REQUIRED_KEYS or len(features) != 4:
        raise RuntimeError("original fold/test feature contract changed")
    C_source, C_proof = load_C_features(folds)
    expected_test_keys = {
        (st, dt, tm) for st, _fold, dt, tm in original
    }
    if not expected_test_keys.issubset(C_source):
        raise RuntimeError("C source does not cover original exact test keys")
    by_station_support = {}
    for station in STATIONS:
        keys = [key for key in expected_test_keys if key[0] == station]
        count = sum(np.isfinite(C_source[key]).all() for key in keys)
        by_station_support[station] = {
            "decisions": len(keys), "complete_C_decisions": int(count),
            "complete_C_fraction": float(count / len(keys)),
        }
    population = sum(p["complete_C_decisions"] for p in by_station_support.values())
    if population < int(math.ceil(.90 * REQUIRED_KEYS)) or any(
        p["complete_C_fraction"] < .85 for p in by_station_support.values()
    ):
        raise RuntimeError("frozen C eligibility coverage below registered gate")
    for comparator, label in ((prequential, "#48 prequential"), (width, "#45 width")):
        if set(comparator) != set(original):
            raise RuntimeError(f"{label} key set differs from frozen B")
        for key, row in comparator.items():
            if abs(float(row["b_crps_f"]) - float(original[key]["candidate_crps_degf"])) > 1e-6:
                raise RuntimeError(f"{label} original B prediction identity changed")
    if preflight_only:
        print(json.dumps({
            "status": "PASS_SOURCE_ONLY_NO_MODEL_FIT",
            "test_decisions": REQUIRED_KEYS,
            "C_eligible_decisions": population,
            "C_eligible_by_station": by_station_support,
            "C_source": C_proof,
            "prequential_reference": prequential_proof,
            "width_reference": width_proof,
            "model_scoring_performed": False,
        }, indent=2), flush=True)
        return None
    v5 = base.V5
    alphas = list(map(float, cfg["model"]["ridge_alphas"]))
    s0, s1, step = map(float, cfg["model"]["scale_grid_degf"])
    scales = np.arange(s0, s1 + step / 2, step)
    parent_models, parent_proof = r5.verify_baseline(
        folds, original, base, rows, side, features, v5, alphas, scales
    )
    if parent_proof["verdict"] != "PASS" or parent_proof["decision_keys"] != REQUIRED_KEYS:
        raise RuntimeError("parent parity not established")
    print("FROZEN B PARENT REPRODUCED EXACTLY: 28 folds, 42657 keys", flush=True)
    print(f"C SOURCE CAUSAL HISTORY: {population}/{REQUIRED_KEYS} complete decisions", flush=True)
    scored = []
    fold_training = []
    known = set()
    for fold in folds:
        st, fid = fold["station"], int(fold["fold_id"])
        cal_start = date.fromisoformat(min(fold["calibration_dates"]))
        full = [r for r in rows[st] if r["date"] < cal_start.isoformat()]
        cal = base.rows_for_dates(rows[st], fold["calibration_dates"])
        test = base.rows_for_dates(rows[st], fold["test_dates"])
        if not (max(r["date"] for r in full) < min(r["date"] for r in cal)
                and max(r["date"] for r in cal) < min(r["date"] for r in test)):
            raise RuntimeError("original outer chronology violated")
        full, _ = r5.family.append_family(full, side, features)
        cal, _ = r5.family.append_family(cal, side, features)
        test, _ = r5.family.append_family(test, side, features)
        C_full = trajectory_matrix(full, C_source)
        C_cal = trajectory_matrix(cal, C_source)
        C_test = trajectory_matrix(test, C_source)
        ta, ca, te = v5.arrays(full), v5.arrays(cal), v5.arrays(test)
        ridge, scale = parent_models[(st, fid)]
        booster, oof = train_oof_booster(v5, ta, cal_start, C_full)
        ca_ridge = v5.predict_ridge(ca["features"], ridge)
        te_ridge = v5.predict_ridge(te["features"], ridge)
        if booster is None:
            blend = 0.0
            cal_scores = {str(x): None for x in BLENDS}
            te_delta = np.zeros(len(te_ridge))
        else:
            delta_cal = optional_booster_delta(booster, ca["features"], C_cal)
            cal_target = v5.target_survival(ca["labels"], GRID)
            cal_scores = {}
            for b in BLENDS:
                location = v5.candidate_location(ca, ca_ridge + b * delta_cal)
                cal_scores[str(b)] = v5.equal_date_mean(
                    v5.crps_rows(cal_target, v5.logistic(location, GRID, scale)), ca["dates"]
                )
            blend = min(BLENDS, key=lambda b: (cal_scores[str(b)], b))
            te_delta = optional_booster_delta(booster, te["features"], C_test)
        candidate_location = v5.candidate_location(te, te_ridge + blend * te_delta)
        prob = v5.logistic(candidate_location, GRID, scale)
        check_survival(prob)
        candidate_crps = v5.crps_rows(v5.target_survival(te["labels"], GRID), prob)
        for i, row in enumerate(test):
            key = (st, fid, row["date"], row["time"])
            if key not in original or key in known:
                raise RuntimeError("nonmatching or duplicated frozen B prediction key")
            known.add(key)
            previous = original[key]
            comparison_48, comparison_45 = prequential[key], width[key]
            b_location = float(previous["candidate_location_f"])
            b_crps = float(previous["candidate_crps_degf"])
            candidate_error = float(candidate_crps[i] - b_crps)
            C_available = bool(np.isfinite(C_test[i]).all())
            if not C_available and (
                abs(float(candidate_location[i]) - b_location) > 1e-7
                or abs(candidate_error) > 1e-7
            ):
                raise RuntimeError("missing C history must produce exact B fallback")
            scored.append({
                "station": st, "fold_id": fid, "event_local_date": row["date"],
                "decision_time_utc": row["time"],
                "local_time": previous["local_time"],
                "label_max_temp_f": float(te["labels"][i]),
                "b_location_f": b_location,
                "candidate_location_f": float(candidate_location[i]),
                "b_scale_f": float(scale), "selected_blend": float(blend),
                "B_features_complete": int(np.isfinite(te["features"][i, -4:]).all()),
                "C_trajectory_eligible": int(C_available),
                "prequential_48_crps_f": float(comparison_48["candidate_crps_f"]),
                "width_45_crps_f": float(comparison_45["candidate_crps_f"]),
                "b_crps_f": b_crps, "candidate_crps_f": float(candidate_crps[i]),
                "delta_crps_f": candidate_error,
                "delta_vs_prequential_48_crps_f": float(candidate_crps[i] - float(comparison_48["candidate_crps_f"])),
                "delta_vs_width_45_crps_f": float(candidate_crps[i] - float(comparison_45["candidate_crps_f"])),
                "b_absolute_error_f": abs(float(te["labels"][i]) - b_location),
                "candidate_absolute_error_f": abs(float(te["labels"][i]) - candidate_location[i]),
            })
        fold_training.append({
            "station": st, "fold_id": fid,
            "train_rows_original_B": len(ta["labels"]),
            "calibration_rows": len(ca["labels"]),
            "test_rows": len(te["labels"]),
            "baseline_ridge_alpha": ridge["alpha"],
            "baseline_scale_f": float(scale), "oof": oof,
            "chosen_calibration_blend": float(blend),
            "calibration_crps_by_blend": cal_scores,
            "C_calibration_eligible_rows": int(np.isfinite(C_cal).all(axis=1).sum()),
            "C_test_eligible_rows": int(np.isfinite(C_test).all(axis=1).sum()),
        })
        print(
            f"PREQUENTIAL {st}/{fid}: OOF {oof['oof_target_dates']} dates; "
            f"C-complete {oof['oof_C_eligible_dates']}; "
            f"blend {blend}; {len(test)} test rows", flush=True,
        )
    if len(known) != REQUIRED_KEYS or set(original) != known:
        raise RuntimeError("partial 42657-key frozen comparator coverage")
    metrics = r5.summarize(scored, fold_training)
    evidence = diagnostics(scored, fold_training)
    all_decision_B = paired_station_date(scored, "delta_crps_f")
    all_decision_48 = paired_station_date(scored, "delta_vs_prequential_48_crps_f")
    all_decision_45 = paired_station_date(scored, "delta_vs_width_45_crps_f")
    eligible_rows = [r for r in scored if r["C_trajectory_eligible"]]
    ineligible_rows = [r for r in scored if not r["C_trajectory_eligible"]]
    eligible_B = paired_station_date(eligible_rows, "delta_crps_f")
    eligible_48 = paired_station_date(eligible_rows, "delta_vs_prequential_48_crps_f")
    if any(abs(r["delta_crps_f"]) > 1e-7 for r in ineligible_rows):
        raise RuntimeError("C-ineligible rows have non-frozen B fallback score")
    label = np.array([r["label_max_temp_f"] for r in scored])
    b_loc = np.array([r["b_location_f"] for r in scored])
    c_loc = np.array([r["candidate_location_f"] for r in scored])
    scale = np.array([r["b_scale_f"] for r in scored])
    b_score = np.array([r["b_crps_f"] for r in scored])
    c_score = np.array([r["candidate_crps_f"] for r in scored])
    b_abs, c_abs = np.abs(label-b_loc), np.abs(label-c_loc)
    tail = {
        "B_p95_absolute_error_f": float(np.quantile(b_abs, .95)),
        "candidate_p95_absolute_error_f": float(np.quantile(c_abs, .95)),
        "B_error_ge5_f": float(np.mean(b_abs >= 5)),
        "candidate_error_ge5_f": float(np.mean(c_abs >= 5)),
        "B_p99_row_crps_f": float(np.quantile(b_score, .99)),
        "candidate_p99_row_crps_f": float(np.quantile(c_score, .99)),
        "B_central90_empirical_coverage": float(np.mean(b_abs <= np.log(19)*scale)),
        "candidate_central90_empirical_coverage": float(np.mean(c_abs <= np.log(19)*scale)),
    }
    station_safe = all(
        all_decision_B["by_station"][st]["mean_delta_f"] <= .02
        and all_decision_B["by_station"][st]["ci95_f"][0] <= 0
        and all_decision_48["by_station"][st]["mean_delta_f"] <= .02
        for st in STATIONS
    )
    tails_safe = (
        tail["candidate_p95_absolute_error_f"] <= tail["B_p95_absolute_error_f"] + .25
        and tail["candidate_error_ge5_f"] <= tail["B_error_ge5_f"] + .01
        and tail["candidate_p99_row_crps_f"] <= tail["B_p99_row_crps_f"] + .25
    )
    coverage_safe = abs(tail["candidate_central90_empirical_coverage"] - .9) <= (
        abs(tail["B_central90_empirical_coverage"] - .9) + .03
    )
    point_improved = sum(all_decision_B["by_station"][st]["mean_delta_f"] < 0 for st in STATIONS)
    safety = {
        "parent_source_hashes_28fold_C_geometry_and_availability": True,
        "OOF_targets_strict_7day_purges_and_original_B_parent_reproduced": True,
        "all_42657_original_B_keys_included": len(scored) == REQUIRED_KEYS,
        "C_eligible_41654_or_more_and_station_min_85pct": (
            len(eligible_rows) >= .90 * REQUIRED_KEYS
            and all(v["complete_C_fraction"] >= .85 for v in by_station_support.values())
        ),
        "missing_C_equals_B": all(abs(r["delta_crps_f"]) <= 1e-7 for r in ineligible_rows),
        "station_safety": station_safe,
        "tail_safety": tails_safe,
        "central90_safety": coverage_safe,
    }
    if (all_decision_B["delta_f"] <= -.015
        and all_decision_B["ci95_f"][1] < 0
        and all_decision_48["delta_f"] <= -.003
        and all_decision_48["ci95_f"][1] < 0
        and point_improved >= 6
        and all(safety.values())):
        decision = "ADVANCE_FRESH_CONFIRMATION_ONLY"
    elif any(not ok for ok in safety.values()) or all_decision_B["delta_f"] > -.015 or all_decision_48["delta_f"] > -.003:
        decision = "REJECT"
    else:
        decision = "INCONCLUSIVE"
    metrics["previous_B_only_gate_verdict"] = metrics["verdict"]
    metrics["verdict"] = decision
    metrics["diagnostics"] = evidence
    metrics["full_population_vs_B"] = all_decision_B
    metrics["full_population_vs_48"] = all_decision_48
    metrics["full_population_vs_45"] = all_decision_45
    metrics["valid_C_conditional_vs_B"] = eligible_B
    metrics["valid_C_conditional_vs_48"] = eligible_48
    metrics["tail_and_90pct_coverage"] = tail
    metrics["registered_safety_checks"] = safety
    metrics["registered_station_improvement_count"] = point_improved
    metrics["C_source_provenance"] = C_proof
    metrics["C_test_eligibility_by_station"] = by_station_support
    metrics["C_test_valid_decisions"] = len(eligible_rows)
    metrics["C_test_B_fallback_decisions"] = len(ineligible_rows)
    metrics["prequential_source_commit"] = prequential_proof
    metrics["width_source_commit"] = width_proof
    metrics["baseline_parent_parity"] = parent_proof
    metrics["evidence"] = "EXPOSED_2026_OOF_DEVELOPMENT_ONLY"
    metrics["forecast_source_arrival_verified"] = False
    metrics["exact_Kalshi_settlement_label_bound"] = False
    metrics["no_external_data_downloaded"] = True
    metrics["preregistered_inner_ridge_OOF_targets"] = True
    metrics["preregistered_protocol_sha256"] = sha(REGISTRY)
    metrics["experiment_id"] = EXPERIMENT
    metrics["registered_gate_verdict"] = metrics["verdict"]
    OUTPUT.mkdir(parents=True, exist_ok=True)
    prediction_file = OUTPUT / "predictions.csv.gz"
    r5.write_gzip(prediction_file, scored)
    (OUTPUT / "folds.json").write_bytes(
        (json.dumps(fold_training, sort_keys=True, indent=2) + "\n").encode()
    )
    (OUTPUT / "metrics.json").write_bytes(
        (json.dumps(metrics, sort_keys=True, indent=2) + "\n").encode()
    )
    manifest = {
        "experiment_id": EXPERIMENT,
        "status": "EXPOSED_DEVELOPMENT_ONLY",
        "registration_sha256": sha(REGISTRY),
        "r5_original_scorer_sha256": source.R5_SCRIPT_SHA,
        "frozen_B_sha256": source.B_PRED_SHA,
        "clean_B_sidecar_sha256": source.B_SIDECAR_SHA,
        "C_sidecar_sha256": C_proof["c_sidecar_sha256"],
        "C_sidecar_manifest_sha256": C_proof["c_manifest_sha256"],
        "prequential_reference": prequential_proof,
        "width_reference": width_proof,
        "no_r6_training_or_independent_audit_performed": True,
        "clean_source_redirection": {
            "local_relative_path": source.source_redirects["B_sidecar"]["actual_read_relative_path"],
            "sha256": source.source_redirects["B_sidecar"]["actual_sha256"],
            "opened_unhanded_source_path": False,
        },
        "canonical_stage1_manifest_sha256": "3c9f3d456b4a90efaae1867c2446cd7310f7b8d53c162cdf5c799095885b3325",
        "artifacts": {
            p.name: {"bytes": p.stat().st_size, "sha256": sha(p)}
            for p in (prediction_file, OUTPUT / "folds.json", OUTPUT / "metrics.json")
        },
        "uses_market_prices": False, "new_data_downloaded": False,
        "eligible_for_production": False,
    }
    (OUTPUT / "manifest.json").write_bytes(
        (json.dumps(manifest, sort_keys=True, indent=2) + "\n").encode()
    )
    print(json.dumps({
        "verdict": metrics["verdict"],
        "frozen_B_crps": metrics["equal_station_date_b_crps_f"],
        "candidate_crps": metrics["equal_station_date_candidate_crps_f"],
        "candidate_minus_B": metrics["equal_station_date_candidate_minus_b_crps_f"],
        "candidate_minus_48": all_decision_48["delta_f"],
        "candidate_minus_45": all_decision_45["delta_f"],
        "bootstrap_95pct": all_decision_B["ci95_f"],
        "prequential_48_bootstrap_95pct": all_decision_48["ci95_f"],
        "C_eligible_decisions": len(eligible_rows),
        "C_fallback_decisions": len(ineligible_rows),
        "improved_stations": metrics["station_point_improvement_count"],
        "station_safety": metrics["station_safety_pass"],
        "tail_safety": metrics["tail_safety_pass"],
        "test_keys": len(scored),
    }, indent=2), flush=True)
    return metrics


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--prequential-predictions", type=Path, required=True)
    parser.add_argument("--width-predictions", type=Path, required=True)
    parser.add_argument("--preflight-only", action="store_true")
    args = parser.parse_args()
    score(args.prequential_predictions, args.width_predictions, args.preflight_only)
