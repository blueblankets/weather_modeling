"""Independent score/output reconstruction for Researcher 5's frozen B experiment.

This module reads only committed frozen forecasts and the candidate's stored
decision-level output. It does not import, fit, or execute the candidate model.
"""

from __future__ import annotations

import csv
import gzip
import hashlib
import json
from collections import defaultdict
from pathlib import Path

import numpy as np


ROOT = Path(__file__).resolve().parents[2]
NAME = "researcher5_nonlinear_c1b_v1"
SCORED = ROOT / "reports/research" / NAME / "scored"
ORIGINAL = ROOT / "reports/research/full_history_feature_mechanisms_v1/scored/B/predictions.csv.gz"
REGISTRY = ROOT / "experiments/registry" / (NAME + ".json")
GRID = np.arange(40.0, 111.0)


def digest(path):
    h = hashlib.sha256()
    with path.open("rb") as src:
        for block in iter(lambda: src.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def read_rows(path):
    with gzip.open(path, "rt", encoding="utf-8", newline="") as src:
        return list(csv.DictReader(src))


def key(row):
    return (row["station"], int(row["fold_id"]), row["event_local_date"], row["decision_time_utc"])


def station_date_means(rows, field):
    group = defaultdict(lambda: defaultdict(list))
    for row in rows:
        group[row["station"]][row["event_local_date"]].append(float(row[field]))
    return {st: {day: float(np.mean(vals)) for day, vals in days.items()}
            for st, days in group.items()}


def equal_station_date(rows, field):
    group = station_date_means(rows, field)
    return float(np.mean([np.mean(list(days.values())) for days in group.values()]))


def bootstrap(rows, field, station=None):
    group = station_date_means(rows, field)
    stations = sorted(group) if station is None else [station]
    seed = 20261103 if station is None else 20261103 + int(hashlib.sha256(station.encode()).hexdigest()[:8], 16)
    rng = np.random.default_rng(seed)
    samples = []
    for st in stations:
        values = np.asarray(list(group[st].values()))
        draws = rng.integers(0, len(values), size=(3000, len(values)))
        samples.append(np.mean(values[draws], axis=1))
    return np.quantile(np.mean(samples, axis=0), [.025, .975]).tolist()


def shared_calendar_date_bootstrap(rows, field):
    """Post-score sensitivity: keep cross-station weather days coupled.

    This is an exploratory uncertainty diagnostic, not a replacement for the
    preregistered 3,000-draw station-stratified gate.
    """
    groups = station_date_means(rows, field)
    stations = sorted(groups)
    dates = sorted({d for days in groups.values() for d in days})
    values = np.full((len(dates), len(stations)), np.nan)
    for j, st in enumerate(stations):
        for i, day in enumerate(dates):
            if day in groups[st]:
                values[i, j] = groups[st][day]
    rng = np.random.default_rng(20261103)
    draws = rng.integers(0, len(dates), size=(3000, len(dates)))
    means = np.nanmean(values[draws], axis=1)
    return np.quantile(np.mean(means, axis=1), [.025, .975]).tolist()


def check_equal(name, actual, expected, tol=1e-7):
    error = abs(float(actual) - float(expected))
    if not np.isfinite(error) or error > tol:
        raise RuntimeError(f"independent score failed: {name} {actual} vs {expected} ({error})")


def main():
    manifest = json.loads((SCORED / "manifest.json").read_text(encoding="utf-8"))
    metrics = json.loads((SCORED / "metrics.json").read_text(encoding="utf-8"))
    parity = json.loads((SCORED / "PARENT_REPRODUCTION.json").read_text(encoding="utf-8"))
    if metrics["experiment_id"] != NAME or manifest["experiment_id"] != NAME:
        raise RuntimeError("experiment identity mismatch")
    if digest(REGISTRY) != manifest["registry_sha256"]:
        raise RuntimeError("registry drift")
    if digest(ORIGINAL) != manifest["frozen_b_predictions_sha256"]:
        raise RuntimeError("frozen B file drift")
    source_path = SCORED / "scored_rows.csv.gz"
    if digest(source_path) != manifest["scored_rows_sha256"]:
        raise RuntimeError("candidate output drift")
    if parity["verdict"] != "PASS" or parity["decision_keys"] != 42657:
        raise RuntimeError("original comparator reproduction not passed")
    original = {}
    for r in read_rows(ORIGINAL):
        k = key(r)
        if k in original:
            raise RuntimeError("duplicate original B key")
        original[k] = r
    rows = read_rows(source_path)
    if len(original) != len(rows) or len(rows) != 42657:
        raise RuntimeError("key population drift")
    seen = set()
    station_dates = defaultdict(set)
    fold_counts = defaultdict(int)
    max_prob_error = 0.0
    max_crps_error = 0.0
    max_normalization_error = 0.0
    for r in rows:
        k = key(r)
        if k in seen or k not in original:
            raise RuntimeError(f"duplicate/extraneous candidate key {k}")
        seen.add(k)
        ref = original[k]
        label = float(r["label_max_temp_f"])
        baseline_location = float(r["b_location_f"])
        candidate_location = float(r["candidate_location_f"])
        scale = float(r["b_scale_f"])
        check_equal("label", label, ref["label_max_temp_f"])
        check_equal("baseline location", baseline_location, ref["candidate_location_f"])
        check_equal("baseline scale", scale, ref["candidate_scale_f"])
        check_equal("baseline CRPS", r["b_crps_f"], ref["candidate_crps_degf"])
        check_equal("baseline absolute error", r["b_absolute_error_f"], abs(label - baseline_location))
        check_equal("candidate absolute error", r["candidate_absolute_error_f"], abs(label - candidate_location))
        check_equal("candidate delta CRPS", r["delta_crps_f"], float(r["candidate_crps_f"]) - float(r["b_crps_f"]))
        if not scale > 0:
            raise RuntimeError("nonpositive uncertainty scale")
        survival = np.asarray([float(v) for v in r["candidate_survival_40_to_110_f"].split("|")])
        if len(survival) != len(GRID) or not np.isfinite(survival).all():
            raise RuntimeError("invalid candidate survival vector")
        if np.any(np.diff(survival) > 1e-8) or np.min(survival) < 0 or np.max(survival) > 1:
            raise RuntimeError("nonmonotone/invalid survival probability")
        expected_survival = 1.0 / (1.0 + np.exp(-np.clip((candidate_location - GRID) / scale, -40, 40)))
        max_prob_error = max(max_prob_error, float(np.max(np.abs(survival - expected_survival))))
        if max_prob_error > 1e-7:
            raise RuntimeError("survival distribution does not match location/scale")
        candidate_crps = float(np.sum((expected_survival - (label >= GRID)) ** 2))
        max_crps_error = max(max_crps_error, abs(candidate_crps - float(r["candidate_crps_f"])))
        if max_crps_error > 1e-7:
            raise RuntimeError("CRPS reconstruction differs from candidate file")
        # Independent non-overlap / normalization smoke for an arbitrary contiguous
        # integer partition [<60,60-69,70-79,80-89,>=90].
        survival_at = lambda t: 1.0 / (1.0 + np.exp(-np.clip((candidate_location - t) / scale, -40, 40)))
        bracket_probs = [1 - survival_at(60), survival_at(60) - survival_at(70),
                         survival_at(70) - survival_at(80), survival_at(80) - survival_at(90), survival_at(90)]
        max_normalization_error = max(max_normalization_error, abs(sum(bracket_probs) - 1))
        if min(bracket_probs) < -1e-12 or max_normalization_error > 1e-10:
            raise RuntimeError("invalid integer-temperature bracket mapping")
        station_dates[r["station"]].add(r["event_local_date"])
        fold_counts[(r["station"], int(r["fold_id"]))] += 1

    if seen != set(original) or len(fold_counts) != 28 or len(station_dates) != 8:
        raise RuntimeError("station/fold or comparator key mismatch")
    for field, original_name in (("b_crps_f", "equal_station_date_b_crps_f"),
                                 ("candidate_crps_f", "equal_station_date_candidate_crps_f"),
                                 ("delta_crps_f", "equal_station_date_candidate_minus_b_crps_f")):
        check_equal(original_name, equal_station_date(rows, field), metrics[original_name])
    ci = bootstrap(rows, "delta_crps_f")
    for a, b in zip(ci, metrics["station_date_bootstrap_95pct_ci"]):
        check_equal("pooled bootstrap CI", a, b)
    for st, rec in metrics["stations"].items():
        group = [r for r in rows if r["station"] == st]
        check_equal(st + " pooled", equal_station_date(group, "delta_crps_f"), rec["delta_crps_f"])
        for a, b in zip(bootstrap(group, "delta_crps_f", st), rec["bootstrap_95pct_ci"]):
            check_equal(st + " CI", a, b)
    baseline_abs = np.asarray([float(r["b_absolute_error_f"]) for r in rows])
    candidate_abs = np.asarray([float(r["candidate_absolute_error_f"]) for r in rows])
    baseline_crps = np.asarray([float(r["b_crps_f"]) for r in rows])
    candidate_crps = np.asarray([float(r["candidate_crps_f"]) for r in rows])
    tails = metrics["tails"]
    check_equal("tail p95 MAE", np.quantile(candidate_abs, .95) - np.quantile(baseline_abs, .95), tails["p95_absolute_error_degradation_f"])
    check_equal("tail 5F event rate", np.mean(candidate_abs >= 5) - np.mean(baseline_abs >= 5), tails["ge5f_error_frequency_degradation"])
    check_equal("tail p99 CRPS", np.quantile(candidate_crps, .99) - np.quantile(baseline_crps, .99), tails["p99_crps_degradation_f"])
    gain = equal_station_date(rows, "delta_crps_f")
    improve = sum(metrics["stations"][s]["delta_crps_f"] < 0 for s in metrics["stations"])
    station_pass = all(x["delta_crps_f"] <= .02 and x["bootstrap_95pct_ci"][0] <= 0 for x in metrics["stations"].values())
    tail_pass = tails["p95_absolute_error_degradation_f"] <= .25 and tails["ge5f_error_frequency_degradation"] <= .01 and tails["p99_crps_degradation_f"] <= .25
    accepted = gain <= -.01 and ci[1] < 0 and improve >= 6 and station_pass and tail_pass
    if metrics["verdict"] != ("ADVANCE_FRESH_CONFIRMATION_ONLY" if accepted else "NO_ADVANCE"):
        raise RuntimeError("registered gate assessment mismatch")
    # All 28 fold-level results are retained, including regressions. These are
    # descriptive diagnostics from the single immutable test, not gates for
    # cherry-picking a station or changing the fitted model.
    fold_rows = defaultdict(list)
    for r in rows:
        fold_rows[(r["station"], int(r["fold_id"]))].append(r)
    fold_stability = []
    for (st, fid), group in sorted(fold_rows.items()):
        fold_stability.append({
            "station": st, "fold_id": fid, "decisions": len(group),
            "station_dates": len({r["event_local_date"] for r in group}),
            "start_date": min(r["event_local_date"] for r in group),
            "end_date": max(r["event_local_date"] for r in group),
            "baseline_crps_f": equal_station_date(group, "b_crps_f"),
            "candidate_crps_f": equal_station_date(group, "candidate_crps_f"),
            "delta_crps_f": equal_station_date(group, "delta_crps_f"),
        })
    station_score_details = {}
    for st in sorted(station_dates):
        group = [r for r in rows if r["station"] == st]
        station_score_details[st] = {
            "decisions": len(group), "station_dates": len(station_dates[st]),
            "baseline_crps_f": equal_station_date(group, "b_crps_f"),
            "candidate_crps_f": equal_station_date(group, "candidate_crps_f"),
            "delta_crps_f": equal_station_date(group, "delta_crps_f"),
        }
    outcome = {
        "status": "INDEPENDENT_OUTPUT_RECONSTRUCTION_PASS",
        "scope": "exposed retrospective weather-proxy development, not independent model validation",
        "registry_sha256": digest(REGISTRY),
        "scored_rows_sha256": digest(source_path),
        "frozen_b_predictions_sha256": digest(ORIGINAL),
        "rows": len(rows), "station_count": len(station_dates), "fold_count": len(fold_counts),
        "station_date_count": sum(len(days) for days in station_dates.values()),
        "minimum_event_date": min(min(v) for v in station_dates.values()),
        "maximum_event_date": max(max(v) for v in station_dates.values()),
        "max_survival_reconstruction_error": max_prob_error,
        "max_crps_reconstruction_error": max_crps_error,
        "max_bracket_probability_sum_error": max_normalization_error,
        "equal_station_date_b_crps_f": equal_station_date(rows, "b_crps_f"),
        "equal_station_date_candidate_crps_f": equal_station_date(rows, "candidate_crps_f"),
        "delta_crps_f": gain, "station_date_bootstrap_95pct_ci": ci,
        "point_improved_station_count": improve, "station_guardrail_pass": station_pass,
        "tail_guardrail_pass": tail_pass,
        "verdict_reproduced": metrics["verdict"],
        "station_absolute_scores_and_support": station_score_details,
        "fold_stability_development_diagnostic": fold_stability,
        "nonimproving_fold_count": sum(x["delta_crps_f"] >= 0 for x in fold_stability),
        "exploratory_shared_calendar_date_bootstrap_95pct_ci": shared_calendar_date_bootstrap(rows, "delta_crps_f"),
        "market_or_execution_scoring_performed": False,
    }
    target = SCORED / "INDEPENDENT_OUTPUT_AUDIT.json"
    target.write_text(json.dumps(outcome, sort_keys=True, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(outcome, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
