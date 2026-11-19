"""Historical same-minute market shape translated to the frozen C1 median."""

import argparse
import csv
import gzip
import json
from pathlib import Path

import numpy as np

from .fixed_center_uncertainty_mixture import (
    BANDS, BASE_RPS, MARKET_RPS, SOURCE_SHA, STATIONS,
    cuts, market_probabilities, read_rows, require_published, sha256, summarize, vector,
)


TAIL_WIDTH = 2.0


def market_median(thresholds, cumulative):
    index = int(np.searchsorted(cumulative, 0.5, side="left"))
    if index == 0:
        return thresholds[0] + TAIL_WIDTH * np.log(0.5 / cumulative[0])
    if index == len(thresholds):
        return thresholds[-1] + TAIL_WIDTH * np.log((1 - cumulative[-1]) / 0.5)
    prev = index - 1
    fraction = (0.5 - cumulative[prev]) / (cumulative[index] - cumulative[prev])
    return thresholds[prev] + fraction * (thresholds[index] - thresholds[prev])


def translated_market_cdf(thresholds, cumulative, location):
    median = market_median(thresholds, cumulative)
    points = thresholds + median - location
    result = np.interp(points, thresholds, cumulative)
    lower = points < thresholds[0]
    upper = points > thresholds[-1]
    result[lower] = cumulative[0] * np.exp((points[lower] - thresholds[0]) / TAIL_WIDTH)
    result[upper] = 1 - (1 - cumulative[-1]) * np.exp(-(points[upper] - thresholds[-1]) / TAIL_WIDTH)
    result[thresholds == location] = 0.5
    return result


def eligible(row):
    quote_times = vector(row["selected_quote_epochs"])
    decision = float(row["decision_epoch"])
    completion = float(row["market_completion_epoch"])
    return (row["match_type"] == "exact_minute" and len(quote_times) == 6
            and np.all(np.isfinite(quote_times)) and np.max(quote_times) == completion <= decision)


def predict(source):
    c1, candidate, included = [], [], []
    with gzip.open(source, "rt", encoding="utf-8", newline="") as stream:
        for row in csv.DictReader(stream):
            baseline = vector(row["c1_fixed_probabilities"])
            c1.append(baseline)
            use = eligible(row)
            included.append(use)
            if not use:
                candidate.append(baseline)
                continue
            thresholds = np.array(cuts(row))
            cumulative = np.cumsum(vector(row["market_probabilities"]))[:-1]
            center = float(row["c1_location_f"])
            forecast_cdf = translated_market_cdf(thresholds, cumulative, center)
            if np.any(forecast_cdf[thresholds < center] > 0.5 + 1e-13) or np.any(
                forecast_cdf[thresholds >= center] < 0.5 - 1e-13
            ):
                raise ValueError("Translated CDF is inconsistent with frozen C1 median")
            candidate.append(np.diff(forecast_cdf, prepend=0, append=1))
    c1, candidate, included = np.stack(c1), np.stack(candidate), np.array(included)
    if included.sum() != 10652 or len(included) != 31412:
        raise ValueError("Quote eligibility census changed")
    if not np.all(np.isfinite(candidate)) or np.any(candidate < -1e-13):
        raise ValueError("Invalid translated bracket probabilities")
    np.testing.assert_allclose(candidate.sum(axis=1), 1.0, atol=1e-13, rtol=0)
    return c1, candidate, included


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    require_published()
    if sha256(args.source) != SOURCE_SHA:
        raise ValueError("Input differs from the authoritative benchmark artifact")
    c1, candidate, included = predict(args.source)
    args.output.mkdir(parents=True, exist_ok=False)
    prediction_path = args.output / "probabilities.npy"
    np.save(prediction_path, candidate, allow_pickle=False)
    stamp = {"source_sha256": SOURCE_SHA, "predictions_sha256": sha256(prediction_path), "exact_minute": int(included.sum())}
    (args.output / "frozen_head.json").write_text(json.dumps(stamp, indent=2) + "\n", encoding="utf-8")
    keys, bands, match, _, _, _, winners = read_rows(args.source)
    np.testing.assert_array_equal(included, match == "exact_minute")
    stations = np.array([key[0] for key in keys])
    masks = {
        "all": np.ones(len(keys), dtype=bool), "exact_minute": included,
        "tail_winners": (winners == 0) | (winners == 5),
        **{band: bands == band for band in BANDS},
        **{station: stations == station for station in STATIONS},
    }
    report = summarize(keys, masks, (c1, candidate, market_probabilities(args.source)), winners)
    overall = report["all"]
    np.testing.assert_allclose([overall["c1_rps"], overall["kalshi_rps"]], [BASE_RPS, MARKET_RPS], atol=1e-9, rtol=0)
    safe = all(report[station]["candidate_minus_c1_ci95"][0] <= 0
               and report[station]["candidate_minus_c1"] <= 0.001 for station in STATIONS)
    safe &= report["tail_winners"]["candidate_minus_c1"] <= 0.001
    report["verdict"] = {
        "safety_pass": safe, "90_percent_target_met": overall["gap_closed"] >= 0.90,
        "development_pass": safe and overall["candidate_minus_c1"] <= -0.002
        and overall["candidate_minus_c1_ci95"][1] < 0,
    }
    (args.output / "metrics.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({name: report[name] for name in ("all", "exact_minute", "verdict")}, indent=2))


if __name__ == "__main__":
    main()
