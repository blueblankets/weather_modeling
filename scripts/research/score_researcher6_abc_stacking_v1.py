"""Frozen retrospective A/B/C out-of-fold survival stacking, no downloads."""

from __future__ import annotations

import csv
import gzip
import hashlib
import importlib.util
import io
import json
from collections import defaultdict
from datetime import date, timedelta
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
EXPERIMENT = "researcher6_abc_stacking_v1"
SOURCE = ROOT / "reports/research/full_history_feature_mechanisms_v1/scored"
OUTPUT = ROOT / "reports/research" / EXPERIMENT / "scored"
SOURCE_HASHES = {
    "A": "745f43b16e55d954011204f43b623b328c44bd210386c30fd6abc193e921b96b",
    "B": "1f1cb3b930ff6312bb1ac38926b5b65fd0b7c9def9a52e6d0e9b3c1c7cc7660c",
    "C": "98920135d8ee7d17b6a96e1b119756964bb44435531ad14508c6af32136b7e24",
}
LAMBDA = 0.01
EMBARGO_DAYS = 7
GRID_SIZE = 4

helper_path = ROOT / "scripts/research/score_researcher6_c1b_reliability_blend_v1.py"
spec = importlib.util.spec_from_file_location("frozen_researcher6_reliability_helpers", helper_path)
assert spec is not None and spec.loader is not None
core = importlib.util.module_from_spec(spec)
spec.loader.exec_module(core)


def load_source_probabilities(keys, parent, labels, truth):
    probabilities = {}
    for family, wanted in SOURCE_HASHES.items():
        directory = SOURCE / family
        path = directory / "predictions.csv.gz"
        if core.digest(path) != wanted:
            raise ValueError(f"{family} scored gzip identity changed")
        manifest = json.loads((directory / "manifest.json").read_text(encoding="utf-8"))
        if manifest["artifacts"]["predictions"]["sha256"] != wanted:
            raise ValueError(f"{family} original source manifest identity mismatch")
        rows = core.read_predictions(path)
        if rows.keys() != set(keys) or len(rows) != 42657:
            raise ValueError(f"{family} does not share original key set")
        for key in keys:
            source, base = rows[key], parent[key]
            if (
                abs(float(source["label_max_temp_f"]) - float(base["label_max_temp_f"])) > 1e-9
                or abs(float(source["parent_location_f"]) - float(base["full_location_f"])) > 1e-9
                or abs(float(source["parent_scale_f"]) - float(base["full_scale_f"])) > 1e-9
                or abs(float(source["parent_crps_degf"]) - float(base["full_crps_degf"])) > 1e-9
            ):
                raise ValueError(f"{family} parent C1/label changed at {key}")
        locations = np.array([float(rows[k]["candidate_location_f"]) for k in keys])
        scales = np.array([float(rows[k]["candidate_scale_f"]) for k in keys])
        if not np.isfinite(locations).all() or not np.isfinite(scales).all() or (scales <= 0).any():
            raise ValueError(f"{family} invalid frozen parameter")
        p = core.logistic_survival(locations, scales)
        crps = np.sum((p - truth) ** 2, axis=1)
        saved = np.array([float(rows[k]["candidate_crps_degf"]) for k in keys])
        if not np.allclose(crps, saved, rtol=0.0, atol=1e-8):
            raise ValueError(f"{family} stored CRPS could not be reproduced")
        probabilities[family] = p
    return probabilities


def choose_weights(prior, pa, pb, pc, truth, dates):
    """Select from the preregistered 15 candidate simplex weights."""
    if not len(prior):
        return (0.0, 1.0, 0.0)
    da = pa[prior] - pb[prior]
    dc = pc[prior] - pb[prior]
    err = pb[prior] - truth[prior]
    terms = np.stack(
        (
            np.sum(da * da, axis=1),
            np.sum(dc * dc, axis=1),
            np.sum(da * dc, axis=1),
            np.sum(err * da, axis=1),
            np.sum(err * dc, axis=1),
        ),
        axis=1,
    )
    daily: dict[str, list[np.ndarray]] = defaultdict(list)
    for i, idx in enumerate(prior):
        daily[dates[idx]].append(terms[i])
    a2, c2, ac, ea, ec = np.mean(
        np.stack([np.mean(daily[d], axis=0) for d in sorted(daily)]), axis=0
    )
    candidates = []
    for i in range(GRID_SIZE + 1):
        for j in range(GRID_SIZE + 1 - i):
            wa, wc = i / GRID_SIZE, j / GRID_SIZE
            wb = 1.0 - wa - wc
            excess = (2 * wa * ea + 2 * wc * ec + wa * wa * a2
                      + wc * wc * c2 + 2 * wa * wc * ac
                      + LAMBDA * (wa * wa + wc * wc))
            candidates.append((float(excess), -wb, wa, (wa, wb, wc)))
    return min(candidates)[3]


def score_weights(keys, predictions, truth):
    pa, pb, pc = (predictions[k] for k in "ABC")
    dates = [k[2] for k in keys]
    groups = defaultdict(list)
    for i, key in enumerate(keys):
        groups[(key[0], int(key[1]))].append(i)
    mixture = np.full_like(pb, np.nan)
    fold_metadata = {}
    for station in sorted({k[0] for k in keys}):
        earlier_indices = []
        last_test_end = None
        for fold in sorted(f for s, f in groups if s == station):
            idx = groups[(station, fold)]
            first = min(date.fromisoformat(dates[i]) for i in idx)
            last = max(date.fromisoformat(dates[i]) for i in idx)
            if last_test_end is not None and first <= last_test_end:
                raise ValueError("OOF folds overlap or are out of chronological order")
            cutoff = first - timedelta(days=EMBARGO_DAYS)
            prior = np.array(
                [i for i in earlier_indices if date.fromisoformat(dates[i]) <= cutoff],
                dtype=int,
            )
            wa, wb, wc = choose_weights(prior, pa, pb, pc, truth, dates)
            mixture[idx] = wa * pa[idx] + wb * pb[idx] + wc * pc[idx]
            fold_metadata[f"{station}/{fold}"] = {
                "weights_A_B_C": [wa, wb, wc],
                "earliest_test_date": first.isoformat(),
                "latest_test_date": last.isoformat(),
                "latest_allowed_prior_date": cutoff.isoformat(),
                "eligible_prior_rows": len(prior),
                "eligible_prior_dates": len({dates[i] for i in prior}),
            }
            earlier_indices.extend(idx)
            last_test_end = last
    if not np.isfinite(mixture).all() or np.any(np.diff(mixture, axis=1) > 1e-12):
        raise ValueError("mixed survival missing or nonmonotonic")
    if mixture.min() < 0 or mixture.max() > 1:
        raise ValueError("mixed survival outside 0..1")
    core.map_contracts(mixture, floor=65, ceiling=70)
    return mixture, fold_metadata


def evaluate():
    keys, parent, labels, _pC1, _pB, truth, baseline_scores = core.frozen_input_arrays()
    alternatives = load_source_probabilities(keys, parent, labels, truth)
    if not np.allclose(alternatives["B"], _pB, atol=0, rtol=0):
        raise ValueError("reconstructed family B differs from fixed baseline")
    mixture, folds = score_weights(keys, alternatives, truth)
    mixed_scores = np.sum((mixture - truth) ** 2, axis=1)
    station, paired = core.equal_station_date_metrics(keys, baseline_scores, mixed_scores)
    ci = core.bootstrap(paired)
    b_score = float(np.mean([v["baseline_crps_degf"] for v in station.values()]))
    mixed_score = float(np.mean([v["blend_crps_degf"] for v in station.values()]))
    improvement = mixed_score - b_score
    bands = {}
    for name, lower, upper in [
        ("05:00-08:59", "05:00", "09:00"),
        ("09:00-13:59", "09:00", "14:00"),
        ("14:00-19:00", "14:00", "19:01"),
    ]:
        indices = [i for i, k in enumerate(keys) if lower <= parent[k]["local_time"] < upper]
        s, _ = core.equal_station_date_metrics(
            [keys[i] for i in indices], baseline_scores[indices], mixed_scores[indices]
        )
        bands[name] = {
            "decisions": len(indices),
            "A_B_C_minus_B_crps_degf": float(np.mean([v["blend_minus_baseline_degf"] for v in s.values()])),
        }
    advance = bool(improvement <= -0.002 and ci[1] < 0 and
                   all(v["blend_minus_baseline_degf"] <= 0.02 for v in station.values()))
    metrics = {
        "experiment_id": EXPERIMENT,
        "verdict": "ADVANCE_TO_INDEPENDENT_AUDIT_ONLY" if advance else "NO_ADVANCE",
        "evidence": "RETROSPECTIVE_EXPOSED_OOF",
        "n_decisions": len(keys),
        "n_station_folds": len(folds),
        "baseline_equal_station_date_crps_degf": b_score,
        "ABC_equal_station_date_crps_degf": mixed_score,
        "ABC_minus_B_crps_degf": improvement,
        "station_date_bootstrap_95pct_ci_degf": ci,
        "bootstrap_seed": core.BOOTSTRAP_SEED,
        "bootstrap_reps": core.BOOTSTRAP_REPS,
        "stations": station,
        "time_bands": bands,
        "fold_weights": folds,
        "source_prediction_hashes": SOURCE_HASHES,
        "no_new_data_downloads": True,
        "no_market_data_used": True,
        "no_exact_settlement_claim": True,
    }
    OUTPUT.mkdir(parents=True, exist_ok=True)
    pfile = OUTPUT / "predictions.csv.gz"
    fields = list(core.KEY) + [
        "local_time", "label_max_temp_f", "B_crps_degf", "ABC_crps_degf",
        "ABC_minus_B_crps_degf", "weight_A", "weight_B", "weight_C",
    ]
    with pfile.open("wb") as f:
        with gzip.GzipFile(fileobj=f, filename="", mtime=0, mode="wb") as z:
            with io.TextIOWrapper(z, encoding="utf-8", newline="") as out:
                writer = csv.DictWriter(out, fieldnames=fields, lineterminator="\n")
                writer.writeheader()
                for i, k in enumerate(keys):
                    wa, wb, wc = folds[f"{k[0]}/{k[1]}"]["weights_A_B_C"]
                    writer.writerow({
                        **dict(zip(core.KEY, k)),
                        "local_time": parent[k]["local_time"],
                        "label_max_temp_f": labels[i],
                        "B_crps_degf": baseline_scores[i],
                        "ABC_crps_degf": mixed_scores[i],
                        "ABC_minus_B_crps_degf": mixed_scores[i] - baseline_scores[i],
                        "weight_A": wa, "weight_B": wb, "weight_C": wc,
                    })
    mfile = OUTPUT / "metrics.json"
    mfile.write_text(json.dumps(metrics, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    manifest = {
        "experiment_id": EXPERIMENT,
        "source_prediction_hashes": SOURCE_HASHES,
        "market_prices_used": False,
        "artifacts": {
            x.name: {"bytes": x.stat().st_size, "sha256": core.digest(x)}
            for x in (mfile, pfile)
        },
    }
    (OUTPUT / "manifest.json").write_text(
        json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    print(json.dumps({
        "verdict": metrics["verdict"],
        "n_decisions": len(keys),
        "baseline_B": b_score,
        "stacked_ABC": mixed_score,
        "difference": improvement,
        "ci95": ci,
        "station_deltas": {s: v["blend_minus_baseline_degf"] for s, v in station.items()},
        "non_B_folds": sum(f["weights_A_B_C"][1] < 1 for f in folds.values()),
    }, indent=2))


if __name__ == "__main__":
    evaluate()
