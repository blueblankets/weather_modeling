"""Walk-forward distribution-only recalibration of the corrected C1 benchmark."""

import argparse
import csv
from datetime import date, timedelta
import gzip
from hashlib import file_digest
import json
from pathlib import Path
import subprocess

import numpy as np
from scipy.optimize import minimize
from scipy.special import expit, softmax


SOURCE_SHA = "0f6cf97fc4f069cf2d598253f0abe1a6fab0c1ae8e67950d9a828e8de1331f77"
BRANCH = "codex/researcher-x-fixed-center-uncertainty-v1"
STATIONS = ("KATL", "KAUS", "KBOS", "KDEN", "KLAX", "KMSY", "KPHX", "KSEA")
BANDS = ("before_08", "08_to_10", "10_to_12", "12_to_14", "14_or_later")
SCALES = np.array([1.0, 0.15, 0.45, 2.3])
PRIOR = np.array([-2.5, -2.0, -2.0])
BASE_SHARE = 0.10
RIDGE = 0.002
BASE_RPS = 0.08820384644044979
MARKET_RPS = 0.0565395712


def sha256(path):
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def require_published():
    def git(*args):
        return subprocess.check_output(["git", *args], text=True).strip()

    if git("branch", "--show-current") != BRANCH or git("status", "--porcelain"):
        raise ValueError("Run the experiment on its clean, registered branch")
    if git("rev-parse", "HEAD") != git("rev-parse", f"refs/remotes/origin/{BRANCH}"):
        raise ValueError("Publish the preregistered code and protocol before fitting")


def vector(value):
    return np.array([float(item) for item in value.split("|")])


def cuts(row):
    kinds = row["contract_strike_types"].split("|")
    floors = row["contract_floor_strikes"].split("|")
    caps = row["contract_cap_strikes"].split("|")
    if kinds != ["less", *(["between"] * 4), "greater"]:
        raise ValueError(f"Unexpected contract ladder {kinds}")
    thresholds = [float(caps[0]), *(float(cap) + 1 for cap in caps[1:5])]
    if thresholds[:-1] != [float(floor) for floor in floors[1:5]]:
        raise ValueError("Interior contracts are not contiguous")
    if thresholds[-1] != float(floors[-1]) + 1 or not np.all(np.diff(thresholds) > 0):
        raise ValueError("Invalid terminal strike")
    return thresholds


def features(row):
    center = float(row["c1_location_f"])
    high = float(row["max_temp_so_far_f"])
    current = float(row["current_temp_f"])
    spread = float(row["gefs_std_max_f"] or "nan")
    disagreement = float(row["model_disagreement_std_f"] or "nan")
    late = float(row["local_time_band"] in BANDS[-2:])
    headroom = np.clip((center - high) / 5.0, -1, 2) if np.isfinite(high) else 0
    cooling = np.clip((high - current) / 5.0, -1, 2) if np.isfinite(high + current) else 0
    return [
        1.0,
        *(float(row["station"] == station) for station in STATIONS[1:]),
        *(float(row["local_time_band"] == band) for band in BANDS[1:]),
        headroom, cooling, late * headroom, late * cooling,
        np.clip(spread / 3.0, 0, 3) if np.isfinite(spread) else 0,
        np.clip(disagreement / 3.0, 0, 3) if np.isfinite(disagreement) else 0,
        float(not np.isfinite(high)), float(not np.isfinite(current)),
        float(not np.isfinite(spread)), float(not np.isfinite(disagreement)),
    ]


def read_rows(source):
    keys, bands, match, predictors, relative, baseline, winners = [], [], [], [], [], [], []
    with gzip.open(source, "rt", encoding="utf-8", newline="") as stream:
        for row in csv.DictReader(stream):
            station, day = row["station"], date.fromisoformat(row["event_local_date"])
            if station not in STATIONS or row["local_time_band"] not in BANDS:
                raise ValueError("Unexpected airport or decision band")
            keys.append((station, day, row["decision_time_utc"]))
            bands.append(row["local_time_band"])
            match.append(row["match_type"])
            predictors.append(features(row))
            thresholds = np.array(cuts(row))
            relative.append((thresholds - float(row["c1_location_f"])) / float(row["c1_scale_f"]))
            baseline.append(np.cumsum(vector(row["c1_fixed_probabilities"]))[:-1])
            winners.append(int(row["winner_index"]))
    if len(keys) != 31412 or len(set(keys)) != 31412 or len({key[:2] for key in keys}) != 840:
        raise ValueError("Benchmark decision census differs from the preregistration")
    return keys, np.array(bands), np.array(match), np.array(predictors), np.array(relative), np.array(baseline), np.array(winners)


def group_weights(keys):
    events, per_station = {}, {}
    for station, day, _ in keys:
        if (station, day) not in events:
            per_station[station] = per_station.get(station, 0) + 1
            events[station, day] = 0
        events[station, day] += 1
    return np.array([
        1.0 / (len(per_station) * per_station[station] * events[station, day])
        for station, day, _ in keys
    ])


def mixture(parameters, predictors, components):
    logits = predictors @ parameters
    weights = softmax(np.column_stack((np.zeros(len(logits)), logits)), axis=1)
    average = np.einsum("nc,ntc->nt", weights, components)
    return BASE_SHARE * components[:, :, 0] + (1 - BASE_SHARE) * average, weights, average


def fit_side(predictors, components, observed, mask, row_weights):
    initial = np.zeros((predictors.shape[1], len(PRIOR)))
    initial[0] = PRIOR
    cut_weights = mask * row_weights[:, None] / observed.shape[1]

    def loss_and_gradient(flat):
        parameters = flat.reshape(initial.shape)
        cdf, weights, average = mixture(parameters, predictors, components)
        residual = cdf - observed
        penalty = parameters - initial
        derivative = weights[:, None, 1:] * (components[:, :, 1:] - average[:, :, None])
        derivative *= 1 - BASE_SHARE
        by_row = np.einsum("nt,ntc->nc", 2 * cut_weights * residual, derivative)
        loss = np.sum(cut_weights * residual**2) + 0.5 * RIDGE * np.sum(penalty**2)
        gradient = predictors.T @ by_row + RIDGE * penalty
        return loss, gradient.ravel()

    fit = minimize(loss_and_gradient, initial.ravel(), jac=True, method="L-BFGS-B",
                   options={"maxiter": 250, "ftol": 1e-12, "gtol": 1e-7})
    if not fit.success or not np.all(np.isfinite(fit.x)):
        raise ValueError(f"Mixture fit failed: {fit.message}")
    return fit.x.reshape(initial.shape)


def probabilities(cdf):
    masses = np.diff(cdf, axis=1, prepend=0.0, append=1.0)
    if not np.all(np.isfinite(masses)) or np.any(masses < -1e-13):
        raise ValueError("Invalid candidate CDF")
    return np.maximum(masses, 0.0)


def monday(day):
    return day - timedelta(days=day.weekday())


def fit_forecasts(keys, predictors, relative, baseline, winners):
    components = expit(relative[:, :, None] / SCALES)
    np.testing.assert_allclose(components[:, :, 0], baseline, atol=1e-12, rtol=0)
    days = np.array([key[1] for key in keys])
    weeks = np.array([monday(day) for day in days])
    result = baseline.copy()
    states = []
    for week in sorted(set(weeks)):
        train = days <= week - timedelta(days=7)
        test = weeks == week
        past_keys = [key for key, use in zip(keys, train) if use]
        support = {key[:2] for key in past_keys}
        trained = len(support) >= 96 and len({k[0] for k in support}) >= 6 and len(set(days[train])) >= 12
        state = {"week": str(week), "training_station_dates": len(support), "test_rows": int(test.sum()), "fitted": trained}
        if trained:
            observed = winners[train, None] <= np.arange(relative.shape[1])
            weights = group_weights(past_keys)
            lower = relative[train] < 0
            for side, mask in (("lower", lower), ("upper", ~lower)):
                parameters = fit_side(predictors[train], components[train], observed, mask, weights)
                prediction, _, _ = mixture(parameters, predictors[test], components[test])
                use = (relative[test] < 0) if side == "lower" else (relative[test] >= 0)
                result[test] = np.where(use, prediction, result[test])
                state[side] = parameters.tolist()
        states.append(state)
    return probabilities(result), states


def market_probabilities(source):
    with gzip.open(source, "rt", encoding="utf-8", newline="") as stream:
        return np.stack([vector(row["market_probabilities"]) for row in csv.DictReader(stream)])


def summarize(keys, masks, forecasts, winners):
    observed = winners[:, None] <= np.arange(forecasts[0].shape[1] - 1)
    rps = np.stack([np.mean((np.cumsum(values, axis=1)[:, :-1] - observed)**2, axis=1) for values in forecasts], axis=1)
    hits = np.stack([np.argmax(values, axis=1) == winners for values in forecasts], axis=1)
    report = {}
    for label, mask in masks.items():
        selected_keys = [key for key, use in zip(keys, mask) if use]
        weights = group_weights(selected_keys)
        scores = weights @ rps[mask]
        c1, candidate, market = map(float, scores)
        event_scores = {}
        for key, scores_row in zip(selected_keys, rps[mask]):
            event_scores.setdefault(key[0], {}).setdefault(key[1], []).append(scores_row)
        draws = np.zeros((10000, 3))
        rng = np.random.default_rng(20261119)
        for events in event_scores.values():
            means = np.stack([np.mean(rows, axis=0) for rows in events.values()])
            draw = rng.integers(len(means), size=(len(draws), len(means)))
            draws += means[draw].mean(axis=1) / len(event_scores)
        interval = np.quantile(draws[:, 1] - draws[:, 0], [0.025, 0.975])
        report[label] = {
            "rows": int(mask.sum()), "c1_rps": c1, "candidate_rps": candidate, "kalshi_rps": market,
            "gap_closed": (c1 - candidate) / (c1 - market), "candidate_minus_c1": candidate - c1,
            "candidate_minus_c1_ci95": interval.tolist(), "top_bracket_accuracy": (weights @ hits[mask]).tolist(),
        }
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path, help="New local output directory")
    args = parser.parse_args()
    require_published()
    if sha256(args.source) != SOURCE_SHA:
        raise ValueError("Input differs from the authoritative benchmark artifact")
    keys, bands, match, predictors, relative, baseline, winners = read_rows(args.source)
    forecast, states = fit_forecasts(keys, predictors, relative, baseline, winners)
    args.output.mkdir(parents=True, exist_ok=False)
    prediction_path = args.output / "probabilities.npy"
    np.save(prediction_path, forecast, allow_pickle=False)
    head = {"source_sha256": SOURCE_SHA, "predictions_sha256": sha256(prediction_path), "weekly_states": states}
    (args.output / "frozen_head.json").write_text(json.dumps(head, indent=2) + "\n", encoding="utf-8")
    market = market_probabilities(args.source)
    station_names = np.array([key[0] for key in keys])
    masks = {
        "all": np.ones(len(keys), dtype=bool), "exact_minute": match == "exact_minute",
        "tail_winners": (winners == 0) | (winners == 5),
        **{band: bands == band for band in BANDS},
        **{station: station_names == station for station in STATIONS},
    }
    metrics = summarize(keys, masks, (probabilities(baseline), forecast, market), winners)
    overall = metrics["all"]
    np.testing.assert_allclose([overall["c1_rps"], overall["kalshi_rps"]],
                               [BASE_RPS, MARKET_RPS], atol=1e-9, rtol=0)
    guard = all(metrics[station]["candidate_minus_c1_ci95"][0] <= 0 and
                metrics[station]["candidate_minus_c1"] <= 0.001 for station in STATIONS)
    guard &= metrics["tail_winners"]["candidate_minus_c1"] <= 0.001
    metrics["verdict"] = {
        "safety_pass": guard, "90_percent_target_met": overall["gap_closed"] >= 0.90,
        "development_pass": guard and overall["candidate_minus_c1"] <= -0.002
        and overall["candidate_minus_c1_ci95"][1] < 0,
    }
    (args.output / "metrics.json").write_text(json.dumps(metrics, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"all": overall, "verdict": metrics["verdict"]}, indent=2))


if __name__ == "__main__":
    main()
