"""One preregistered walk-forward reliability blend of frozen C1 and C1+B.

Reads only already-scored, historical, exposed out-of-fold weather predictions.
No new data collection, network access, market data, or model refitting.
"""

from __future__ import annotations

import csv
import gzip
import hashlib
import io
import json
from collections import defaultdict
from datetime import date, timedelta
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
EXP = "researcher6_c1b_reliability_blend_v1"
PARENT = ROOT / "reports/research/full_history_c1_baseline_v1/scored"
FAMILY = ROOT / "reports/research/full_history_feature_mechanisms_v1/scored/B"
DEST = ROOT / "reports/research" / EXP / "scored"
EXPECTED = {
    PARENT / "predictions.csv.gz": "3d067a6cea0da81163cf436423f52835c953de3b406254fd9c824c31fd91d489",
    FAMILY / "predictions.csv.gz": "1f1cb3b930ff6312bb1ac38926b5b65fd0b7c9def9a52e6d0e9b3c1c7cc7660c",
}
GRID = np.arange(40.0, 111.0)
LAMBDA = 0.03
EMBARGO_DAYS = 7
BOOTSTRAP_REPS = 2000
BOOTSTRAP_SEED = 20261103
KEY = ("station", "fold_id", "event_local_date", "decision_time_utc")


def digest(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def read_predictions(path: Path) -> dict[tuple[str, ...], dict[str, str]]:
    result = {}
    with gzip.open(path, "rt", encoding="utf-8", newline="") as f:
        for row in csv.DictReader(f):
            key = tuple(row[k] for k in KEY)
            if key in result:
                raise ValueError(f"duplicate frozen prediction key {key}")
            result[key] = row
    return result


def logistic_survival(locations: np.ndarray, scales: np.ndarray) -> np.ndarray:
    logits = np.clip((locations[:, None] - GRID) / scales[:, None], -40.0, 40.0)
    return 1.0 / (1.0 + np.exp(-logits))


def frozen_input_arrays():
    for path, want in EXPECTED.items():
        if digest(path) != want:
            raise ValueError(f"frozen input SHA-256 mismatch: {path}")
    for folder in (PARENT, FAMILY):
        manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
        if manifest["artifacts"]["predictions"]["sha256"] != EXPECTED[folder / "predictions.csv.gz"]:
            raise ValueError("frozen source manifest disagrees with actual input")

    parent = read_predictions(PARENT / "predictions.csv.gz")
    candidate = read_predictions(FAMILY / "predictions.csv.gz")
    if parent.keys() != candidate.keys() or len(parent) != 42657:
        raise ValueError("not the frozen identical 42,657-key universe")
    parent_folds = json.loads((PARENT / "folds.json").read_text(encoding="utf-8"))
    candidate_folds = json.loads((FAMILY / "folds.json").read_text(encoding="utf-8"))
    fold_ids = {(x["station"], str(x["fold_id"])) for x in parent_folds}
    if len(parent_folds) != 28 or fold_ids != {(x["station"], str(x["fold_id"])) for x in candidate_folds}:
        raise ValueError("original frozen 28 station/fold IDs changed")
    ordered = sorted(parent)
    def num(field: str, source: dict) -> np.ndarray:
        values = np.asarray([float(source[k][field]) for k in ordered], dtype=float)
        if not np.isfinite(values).all():
            raise ValueError(f"non-finite source field {field}")
        return values

    labels = num("label_max_temp_f", parent)
    c_loc, c_scale = num("full_location_f", parent), num("full_scale_f", parent)
    b_loc, b_scale = num("candidate_location_f", candidate), num("candidate_scale_f", candidate)
    for left, right in (
        (labels, num("label_max_temp_f", candidate)),
        (c_loc, num("parent_location_f", candidate)),
        (c_scale, num("parent_scale_f", candidate)),
        (num("full_crps_degf", parent), num("parent_crps_degf", candidate)),
    ):
        if not np.allclose(left, right, rtol=0.0, atol=1e-9):
            raise ValueError("B parent differs from the frozen C1 prediction")

    c, b = logistic_survival(c_loc, c_scale), logistic_survival(b_loc, b_scale)
    truth = (labels[:, None] >= GRID).astype(float)
    c_crps = np.sum((c - truth) ** 2, axis=1)
    b_crps = np.sum((b - truth) ** 2, axis=1)
    if not np.allclose(c_crps, num("full_crps_degf", parent), rtol=0, atol=1e-8):
        raise ValueError("could not reproduce frozen C1 grid CRPS")
    if not np.allclose(b_crps, num("candidate_crps_degf", candidate), rtol=0, atol=1e-8):
        raise ValueError("could not reproduce frozen B grid CRPS")
    return ordered, parent, labels, c, b, truth, b_crps


def fit_weight(
    prior_indices: np.ndarray, c: np.ndarray, b: np.ndarray, truth: np.ndarray, dates: list[str]
) -> float:
    """Minimize prior station-date-average grid CRPS + lambda*(w_B-1)^2."""
    if not len(prior_indices):
        return 1.0
    a_by_day: dict[str, list[float]] = defaultdict(list)
    cross_by_day: dict[str, list[float]] = defaultdict(list)
    delta = b[prior_indices] - c[prior_indices]
    err_c = c[prior_indices] - truth[prior_indices]
    a = np.sum(delta * delta, axis=1)
    cross = np.sum(err_c * delta, axis=1)
    for i, idx in enumerate(prior_indices):
        a_by_day[dates[idx]].append(float(a[i]))
        cross_by_day[dates[idx]].append(float(cross[i]))
    days = sorted(a_by_day)
    avg_a = float(np.mean([np.mean(a_by_day[d]) for d in days]))
    avg_cross = float(np.mean([np.mean(cross_by_day[d]) for d in days]))
    return float(np.clip((LAMBDA - avg_cross) / (LAMBDA + avg_a), 0.0, 1.0))


def walk_forward(keys, c, b, truth):
    stations = sorted({k[0] for k in keys})
    if len(stations) != 8:
        raise ValueError("expected exactly eight stations")
    dates = [k[2] for k in keys]
    groups = defaultdict(list)
    for i, key in enumerate(keys):
        groups[(key[0], int(key[1]))].append(i)
    output = np.full_like(c, np.nan)
    fold_weight = {}
    fold_training = {}
    for station in stations:
        past = []
        previous_end = None
        for fold in sorted(f for s, f in groups if s == station):
            current = groups[(station, fold)]
            first_date = min(date.fromisoformat(dates[i]) for i in current)
            last_date = max(date.fromisoformat(dates[i]) for i in current)
            if previous_end is not None and first_date <= previous_end:
                raise ValueError(f"{station} fold periods overlap or are out of order")
            safe_before = first_date - timedelta(days=EMBARGO_DAYS)
            eligible = np.asarray(
                [i for i in past if date.fromisoformat(dates[i]) <= safe_before], dtype=int
            )
            weight = fit_weight(eligible, c, b, truth, dates)
            output[current] = c[current] * (1.0 - weight) + b[current] * weight
            fold_weight[(station, fold)] = weight
            fold_training[(station, fold)] = {
                "earliest_test_date": first_date.isoformat(),
                "latest_test_date": last_date.isoformat(),
                "previous_fold_rows_used": int(len(eligible)),
                "previous_fold_dates_used": len({dates[i] for i in eligible}),
                "latest_allowed_training_date": safe_before.isoformat(),
                "weight_B": weight,
            }
            past.extend(current)
            previous_end = last_date
    if not np.isfinite(output).all() or np.any(np.diff(output, axis=1) > 1e-12):
        raise ValueError("invalid or nonmonotone mixed survival")
    if output.min() < -1e-12 or output.max() > 1 + 1e-12:
        raise ValueError("survival probabilities outside [0,1]")
    return output, fold_training


def equal_station_date_metrics(keys, baseline, contender):
    dates = defaultdict(lambda: defaultdict(list))
    for i, key in enumerate(keys):
        dates[key[0]][key[2]].append(i)
    station = {}
    paired = {}
    for name, dmap in sorted(dates.items()):
        b_means = np.asarray([float(np.mean(baseline[dmap[d]])) for d in sorted(dmap)])
        p_means = np.asarray([float(np.mean(contender[dmap[d]])) for d in sorted(dmap)])
        diffs = p_means - b_means
        paired[name] = diffs
        station[name] = {
            "dates": len(dmap),
            "decisions": sum(len(indices) for indices in dmap.values()),
            "baseline_crps_degf": float(b_means.mean()),
            "blend_crps_degf": float(p_means.mean()),
            "blend_minus_baseline_degf": float(diffs.mean()),
        }
    return station, paired


def bootstrap(paired):
    rng = np.random.default_rng(BOOTSTRAP_SEED)
    draws = np.zeros(BOOTSTRAP_REPS, dtype=float)
    for diffs in paired.values():
        indexes = rng.integers(0, len(diffs), size=(BOOTSTRAP_REPS, len(diffs)))
        draws += diffs[indexes].mean(axis=1) / len(paired)
    return [float(x) for x in np.quantile(draws, [0.025, 0.975])]


def map_contracts(survival: np.ndarray, *, floor: int, ceiling: int):
    """Correct integer settlement contracts using frozen D011 mapping."""
    if floor >= ceiling or floor < 40 or ceiling >= 110:
        raise ValueError("contract grid must satisfy 40 <= floor < ceiling < 110")
    s = lambda t: survival[:, t - 40]
    below = 1.0 - s(ceiling)               # T < ceiling
    between = s(floor) - s(ceiling + 1)  # floor <= T <= ceiling
    above = s(floor + 1)                 # T > floor
    for values in (below, between, above):
        if not np.isfinite(values).all() or np.min(values) < -1e-10 or np.max(values) > 1 + 1e-10:
            raise ValueError("bad contract probability mapping")
    return below, between, above


def main():
    keys, parent, labels, c, b, truth, b_crps = frozen_input_arrays()
    blend, folds = walk_forward(keys, c, b, truth)
    map_contracts(blend, floor=65, ceiling=70)
    candidate_crps = np.sum((blend - truth) ** 2, axis=1)
    station, paired = equal_station_date_metrics(keys, b_crps, candidate_crps)
    pooled_b = float(np.mean([v["baseline_crps_degf"] for v in station.values()]))
    pooled_c = float(np.mean([v["blend_crps_degf"] for v in station.values()]))
    ci = bootstrap(paired)
    delta = pooled_c - pooled_b
    times = {"05:00-08:59": [], "09:00-13:59": [], "14:00-19:00": []}
    for i, k in enumerate(keys):
        local_time = parent[k]["local_time"]
        band = "05:00-08:59" if local_time < "09:00" else "09:00-13:59" if local_time < "14:00" else "14:00-19:00"
        times[band].append(i)
    time_results = {}
    for band, ix in times.items():
        band_keys = [keys[i] for i in ix]
        band_station, _ = equal_station_date_metrics(band_keys, b_crps[ix], candidate_crps[ix])
        time_results[band] = {
            "decisions": len(ix),
            "blend_minus_baseline_degf": float(np.mean([x["blend_minus_baseline_degf"] for x in band_station.values()])),
        }
    advance = bool(delta <= -0.005 and ci[1] < 0 and all(x["blend_minus_baseline_degf"] <= 0.02 for x in station.values()))
    metrics = {
        "experiment_id": EXP,
        "evidence": "EXPOSED_DEVELOPMENT_ONLY",
        "verdict": "ADVANCE_TO_INDEPENDENT_AUDIT_ONLY" if advance else "REJECT_OR_INCONCLUSIVE",
        "decisions": len(keys),
        "stations": station,
        "baseline_equal_station_date_crps_degf": pooled_b,
        "blend_equal_station_date_crps_degf": pooled_c,
        "blend_minus_baseline_degf": delta,
        "paired_station_date_bootstrap_95pct_ci_degf": ci,
        "bootstrap_reps": BOOTSTRAP_REPS,
        "bootstrap_seed": BOOTSTRAP_SEED,
        "time_band_deltas": time_results,
        "fold_weights": {f"{station}/{fold}": values for (station, fold), values in sorted(folds.items())},
        "source_hashes": {str(path.relative_to(ROOT)): value for path, value in EXPECTED.items()},
        "no_new_downloads": True,
        "no_market_data_used": True,
        "no_exact_settlement_certification": True,
    }
    DEST.mkdir(parents=True, exist_ok=True)
    target = DEST / "predictions.csv.gz"
    fields = list(KEY) + ["local_time", "label_max_temp_f", "baseline_B_crps_degf", "blend_crps_degf", "blend_minus_B_crps_degf", "weight_B"]
    with target.open("wb") as f:
        with gzip.GzipFile(fileobj=f, mode="wb", mtime=0, filename="") as z:
            with io.TextIOWrapper(z, encoding="utf-8", newline="") as out:
                writer = csv.DictWriter(out, fieldnames=fields, lineterminator="\n")
                writer.writeheader()
                for i, k in enumerate(keys):
                    writer.writerow({
                        **dict(zip(KEY, k)),
                        "local_time": parent[k]["local_time"],
                        "label_max_temp_f": labels[i],
                        "baseline_B_crps_degf": b_crps[i],
                        "blend_crps_degf": candidate_crps[i],
                        "blend_minus_B_crps_degf": candidate_crps[i] - b_crps[i],
                        "weight_B": folds[(k[0], int(k[1]))]["weight_B"],
                    })
    metrics_file = DEST / "metrics.json"
    metrics_file.write_text(json.dumps(metrics, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    manifest = {
        "experiment_id": EXP, "status": "EXPOSED_DEVELOPMENT_SCORE", "market_data_used": False,
        "input_hashes": metrics["source_hashes"],
        "artifacts": {
            x.name: {"bytes": x.stat().st_size, "sha256": digest(x)}
            for x in (metrics_file, target)
        },
    }
    (DEST / "manifest.json").write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({
        "verdict": metrics["verdict"],
        "decisions": len(keys),
        "baseline_crps": pooled_b,
        "blend_crps": pooled_c,
        "delta": delta,
        "bootstrap_95pct": ci,
        "by_station": {k: v["blend_minus_baseline_degf"] for k, v in station.items()},
    }, indent=2))


if __name__ == "__main__":
    main()
