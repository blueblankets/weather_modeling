"""One frozen prequential residual-learning comparison against original C1+B.

Uses existing 29-feature local weather panels; requires exact SHA-pinned
sources and original B reproduction before candidate scoring. Inner residual
targets come from ridges trained exclusively before their OOF dates.
No new data, network, label-time inference, market prices or trading actions.
"""

from __future__ import annotations

import csv
import gzip
import hashlib
import importlib.util
import json
import math
import sys
from collections import defaultdict
from datetime import date, timedelta
from pathlib import Path

import numpy as np
from sklearn.ensemble import HistGradientBoostingRegressor

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts/research"))
import audit_researcher6_r5_clean_source_v1 as source  # noqa: E402

EXPERIMENT = "researcher6_prequential_residual_v1"
REGISTRY = ROOT / "experiments/registry" / (EXPERIMENT + ".json")
OUTPUT = ROOT / "reports/research" / EXPERIMENT / "scored"
OOF_BLOCKS = 4
BLOCK_DAYS = 21
OUTCOME_AGE_DAYS = 7
INNER_RIDGE_ALPHA = 10.0
COMPLETE_B_MIN_DATES = 40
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


def train_oof_booster(v5, all_train: dict, calibration_start: date):
    """Fit ridge strictly BEFORE each prediction block, then booster on OOF errors.

    Never obtains residual targets from a ridge that has trained on the target
    row. Never uses calibration or test observations to generate OOF labels.
    """
    x = all_train["features"]
    y = all_train["labels"]
    d = np.asarray(all_train["dates"], dtype="U10")
    if x.shape[1] != 29 or len(x) != len(y) or len(d) != len(y):
        raise ValueError("not the original 29-feature B matrix")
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
        previous = v5.fit_ridge(
            x[train_ix], y[train_ix] - all_train["base"][train_ix],
            [d[i] for i in train_ix], INNER_RIDGE_ALPHA,
        )
        target_vals = {
            "base": all_train["base"][target_ix],
            "maximum": all_train["maximum"][target_ix],
        }
        target_centers = v5.candidate_location(
            target_vals, v5.predict_ridge(x[target_ix], previous)
        )
        residuals = y[target_ix] - target_centers
        if not np.isfinite(residuals).all():
            raise ValueError("nonfinite OOF residual target")
        oof_x.append(x[target_ix])
        oof_y.append(residuals)
        oof_dates.extend(d[target_ix].tolist())
        metadata.append({
            "target_first_date": start.isoformat(),
            "target_end_exclusive": end.isoformat(),
            "latest_allowed_ridge_train_date": latest_train.isoformat(),
            "actual_last_ridge_train_date": str(max(d[train_ix])),
            "training_dates": len(set(d[train_ix])),
            "training_rows": len(train_ix),
            "target_dates": len(set(d[target_ix])),
            "target_rows": len(target_ix),
            "target_complete_B_days": len({
                str(d[i]) for i in target_ix if np.isfinite(x[i, -4:]).all()
            }),
        })
    x_all = np.vstack(oof_x)
    y_all = np.concatenate(oof_y)
    complete_days = len({
        day for day, feature_row in zip(oof_dates, x_all, strict=True)
        if np.isfinite(feature_row[-4:]).all()
    })
    info = {
        "oof_target_rows": len(y_all),
        "oof_target_dates": len(set(oof_dates)),
        "oof_complete_B_dates": complete_days,
        "oof_complete_B_fraction": complete_days / len(set(oof_dates)),
        "oof_row_disjoint": True,
        "blocks": metadata,
        "fixed_inner_ridge_alpha": INNER_RIDGE_ALPHA,
    }
    if complete_days < COMPLETE_B_MIN_DATES:
        info["disabled_no_B_support"] = True
        return None, info
    booster = HistGradientBoostingRegressor(
        max_iter=40, learning_rate=0.05, max_leaf_nodes=7,
        min_samples_leaf=120, l2_regularization=100,
        early_stopping=False, random_state=SEED,
    )
    booster.fit(x_all, y_all, sample_weight=v5.date_weights(oof_dates))
    info["disabled_no_B_support"] = False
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
    ):
        conditional[name] = {
            "decision_count": len(subset),
            "station_date_count": len({(r["station"], r["event_local_date"]) for r in subset}),
            "candidate_minus_B_crps_f": by_station_date(subset, "delta_crps_f") if subset else None,
        }
    return {
        "folds": fold_results, "time_bands": bands,
        "weather_feature_coverage": conditional,
        "train_oof_total_dates_by_fold": {
            f"{f['station']}/{f['fold_id']}": f["oof"]["oof_target_dates"] for f in folds
        },
    }


def score():
    spec = json.loads(REGISTRY.read_text(encoding="utf-8"))
    if spec["experiment_id"] != EXPERIMENT or spec["search_limit"] != 1:
        raise RuntimeError("experiment registration altered")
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
        ta, ca, te = v5.arrays(full), v5.arrays(cal), v5.arrays(test)
        ridge, scale = parent_models[(st, fid)]
        booster, oof = train_oof_booster(v5, ta, cal_start)
        ca_ridge = v5.predict_ridge(ca["features"], ridge)
        te_ridge = v5.predict_ridge(te["features"], ridge)
        if booster is None:
            blend = 0.0
            cal_scores = {str(x): None for x in BLENDS}
            te_delta = np.zeros(len(te_ridge))
        else:
            delta_cal = booster.predict(ca["features"])
            cal_target = v5.target_survival(ca["labels"], GRID)
            cal_scores = {}
            for b in BLENDS:
                location = v5.candidate_location(ca, ca_ridge + b * delta_cal)
                cal_scores[str(b)] = v5.equal_date_mean(
                    v5.crps_rows(cal_target, v5.logistic(location, GRID, scale)), ca["dates"]
                )
            blend = min(BLENDS, key=lambda b: (cal_scores[str(b)], b))
            te_delta = booster.predict(te["features"])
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
            b_location = float(previous["candidate_location_f"])
            b_crps = float(previous["candidate_crps_degf"])
            scored.append({
                "station": st, "fold_id": fid, "event_local_date": row["date"],
                "decision_time_utc": row["time"],
                "local_time": previous["local_time"],
                "label_max_temp_f": float(te["labels"][i]),
                "b_location_f": b_location,
                "candidate_location_f": float(candidate_location[i]),
                "b_scale_f": float(scale), "selected_blend": float(blend),
                "B_features_complete": int(np.isfinite(te["features"][i, -4:]).all()),
                "b_crps_f": b_crps, "candidate_crps_f": float(candidate_crps[i]),
                "delta_crps_f": float(candidate_crps[i] - b_crps),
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
        })
        print(
            f"PREQUENTIAL {st}/{fid}: OOF {oof['oof_target_dates']} dates; "
            f"B-complete {oof['oof_complete_B_dates']}; "
            f"blend {blend}; {len(test)} test rows", flush=True,
        )
    if len(known) != REQUIRED_KEYS or set(original) != known:
        raise RuntimeError("partial 42657-key frozen comparator coverage")
    metrics = r5.summarize(scored, fold_training)
    evidence = diagnostics(scored, fold_training)
    metrics["diagnostics"] = evidence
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
    (OUTPUT / "folds.json").write_text(
        json.dumps(fold_training, sort_keys=True, indent=2) + "\n", encoding="utf-8"
    )
    (OUTPUT / "metrics.json").write_text(
        json.dumps(metrics, sort_keys=True, indent=2) + "\n", encoding="utf-8"
    )
    manifest = {
        "experiment_id": EXPERIMENT,
        "status": "EXPOSED_DEVELOPMENT_ONLY",
        "registration_sha256": sha(REGISTRY),
        "r5_original_scorer_sha256": source.R5_SCRIPT_SHA,
        "frozen_B_sha256": source.B_PRED_SHA,
        "clean_B_sidecar_sha256": source.B_SIDECAR_SHA,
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
    (OUTPUT / "manifest.json").write_text(
        json.dumps(manifest, sort_keys=True, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps({
        "verdict": metrics["verdict"],
        "frozen_B_crps": metrics["equal_station_date_b_crps_f"],
        "candidate_crps": metrics["equal_station_date_candidate_crps_f"],
        "candidate_minus_B": metrics["equal_station_date_candidate_minus_b_crps_f"],
        "bootstrap_95pct": metrics["station_date_bootstrap_95pct_ci"],
        "improved_stations": metrics["station_point_improvement_count"],
        "station_safety": metrics["station_safety_pass"],
        "tail_safety": metrics["tail_safety_pass"],
        "test_keys": len(scored),
    }, indent=2), flush=True)
    return metrics


if __name__ == "__main__":
    score()
