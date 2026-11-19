"""Translate market confidence from the latest complete as-of candle ladder."""

import argparse
from bisect import bisect_right
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
import csv
import gzip
import json
from pathlib import Path

import numpy as np

from .fixed_center_market_shape import translated_market_cdf
from .fixed_center_uncertainty_mixture import (
    BASE_RPS, MARKET_RPS, STATIONS, SOURCE_SHA, cuts, market_probabilities, probabilities,
    read_rows, require_published, sha256, summarize, vector,
)


MAX_AGE = 15 * 60
MANIFEST = Path("reports/research/fixed_center_market_shape_v1/PRIOR_QUOTE_COVERAGE.json")


def quote_state(records, decision):
    values, timestamps = [], []
    for clock, midpoint in records:
        index = bisect_right(clock, decision) - 1
        if index < 0 or decision - clock[index] > MAX_AGE:
            return None, None
        timestamps.append(clock[index])
        values.append(midpoint[index])
    total = sum(values)
    if total <= 0:
        return None, None
    return np.array(values) / total, timestamps


def station_forecasts(source, identity, decisions):
    if sha256(source) != identity["sha256"]:
        raise ValueError(f"Archived quote source hash changed: {source.name}")
    wanted = {ticker for _, _, tickers, _, _ in decisions for ticker in tickers}
    records = defaultdict(dict)
    with source.open(newline="", encoding="utf-8") as stream:
        reader = csv.reader(stream)
        header = next(reader)
        columns = [header.index(name) for name in (
            "bracket_ticker", "end_period_ts", "yes_bid_close", "yes_ask_close",
        )]
        ticker_col, clock_col, bid_col, ask_col = columns
        for row in reader:
            ticker = row[ticker_col]
            if ticker not in wanted or not row[bid_col] or not row[ask_col]:
                continue
            bid, ask = float(row[bid_col]), float(row[ask_col])
            if not 0 <= bid <= ask <= 1:
                continue
            clock = int(row[clock_col])
            midpoint = (bid + ask) / 2
            store = records[ticker]
            if store.setdefault(clock, midpoint) != midpoint:
                raise ValueError(f"Conflicting candle closes for {ticker} at {clock}")
    ordered = {ticker: tuple(zip(*sorted(values.items()))) for ticker, values in records.items()}
    forecasts = []
    for index, decision, tickers, thresholds, center in decisions:
        quote, clocks = quote_state([ordered.get(ticker, ((), ())) for ticker in tickers], decision)
        if quote is not None:
            cdf = translated_market_cdf(thresholds, np.cumsum(quote)[:-1], center)
            if np.any(cdf[thresholds < center] > 0.5 + 1e-13) or np.any(cdf[thresholds >= center] < 0.5 - 1e-13):
                raise ValueError("Translated CDF is inconsistent with C1 median")
            forecasts.append((index, quote, probabilities(cdf[None, :])[0], clocks))
    expected = identity["eligible_by_max_age_minutes"]["15"]
    if len(forecasts) != expected:
        raise ValueError(f"Unexpected eligible census for {source.name}: {len(forecasts)} vs {expected}")
    return forecasts


def predict(source, quotes, manifest):
    baseline = []
    decisions = defaultdict(list)
    with gzip.open(source, "rt", encoding="utf-8", newline="") as stream:
        for index, row in enumerate(csv.DictReader(stream)):
            baseline.append(vector(row["c1_fixed_probabilities"]))
            decisions[row["station"]].append((
                index, int(row["decision_epoch"]), row["contract_tickers"].split("|"),
                np.array(cuts(row)), float(row["c1_location_f"]),
            ))
    baseline = np.stack(baseline)
    candidate, raw_market = baseline.copy(), baseline.copy()
    clocks = np.full((len(baseline), 6), -1, dtype=np.int64)
    with ThreadPoolExecutor(max_workers=4) as workers:
        future = [workers.submit(station_forecasts, quotes / manifest[station]["source"],
                                 manifest[station], decisions[station]) for station in STATIONS]
        for completed in future:
            for index, raw, shifted, timestamps in completed.result():
                raw_market[index], candidate[index], clocks[index] = raw, shifted, timestamps
    return baseline, candidate, raw_market, clocks


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("quotes", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    require_published()
    if sha256(args.source) != SOURCE_SHA:
        raise ValueError("Input differs from the authoritative benchmark artifact")
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    c1, candidate, raw_market, clocks = predict(args.source, args.quotes, manifest)
    included = clocks[:, 0] != -1
    if int(included.sum()) != 26892:
        raise ValueError("Complete prior-quote coverage differs from frozen protocol")
    args.output.mkdir(parents=True, exist_ok=False)
    path = args.output / "frozen_arrays.npz"
    np.savez_compressed(path, predictions=candidate, prior_market=raw_market, quote_epochs=clocks)
    (args.output / "frozen_head.json").write_text(json.dumps({
        "source_sha256": SOURCE_SHA, "arrays_sha256": sha256(path), "eligible": int(included.sum()),
    }, indent=2) + "\n", encoding="utf-8")
    keys, bands, match, _, _, _, winners = read_rows(args.source)
    if np.any((match == "exact_minute") & ~included):
        raise ValueError("Earlier matcher lost a same-minute decision")
    market = market_probabilities(args.source)
    stations = np.array([key[0] for key in keys])
    report = summarize(keys, {
        "all": np.ones(len(keys), dtype=bool), "eligible": included,
        "tail_winners": (winners == 0) | (winners == 5), "14_or_later": bands == "14_or_later",
        **{station: stations == station for station in STATIONS},
    }, (c1, candidate, market), winners)
    report["eligible_against_asof_market"] = summarize(keys, {"eligible": included},
                                                      (c1, candidate, raw_market), winners)["eligible"]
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
    print(json.dumps({name: report[name] for name in ("all", "eligible_against_asof_market", "verdict")}, indent=2))


if __name__ == "__main__":
    main()
