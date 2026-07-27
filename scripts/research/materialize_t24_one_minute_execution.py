"""Materialize exact T-24 signal and one-minute-lag execution quotes.

The raw files contain Kalshi one-minute candlesticks. For each timestamp-
certified weather prediction, this script requires a quote ending exactly at
the decision minute and a second quote ending exactly one minute later. Signal
features use the first row; executable PnL uses the next candle's closing book.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import pandas as pd


ROOT = Path(__file__).resolve().parent.parent.parent
RAW_DIR = ROOT / "data/raw/kalshi_1min"
DEFAULT_PREDICTIONS = (
    ROOT
    / "reports/research/locked_t24_native_policy"
    / "cloud_run_weather_training_20260725/corrected_evaluator/causal_predictions.csv"
)
DEFAULT_OUTPUT = ROOT / "data/market_candles/t24_one_minute_executable.csv"

FILES = {
    "KATL": "KXHIGHTATL_1min_2026.csv",
    "KBOS": "KXHIGHTBOS_1min_2026.csv",
    "KDCA": "KXHIGHTDC_1min_2026.csv",
    "KDEN": "KXHIGHDEN_1min_2026.csv",
    "KHOU": "KXHIGHTHOU_1min_2026.csv",
    "KLAX": "KXHIGHLAX_1min_2026.csv",
    "KMIA": "KXHIGHMIA_1min_2026.csv",
    "KNYC": "KXHIGHNY_1min_2026.csv",
    "KPHL": "KXHIGHPHIL_1min_2026.csv",
    "KPHX": "KXHIGHTPHX_1min_2026.csv",
    "KSEA": "KXHIGHTSEA_1min_2026.csv",
    "KSFO": "KXHIGHTSFO_1min_2026.csv",
}
USECOLS = [
    "nws_station",
    "series_ticker",
    "event_date",
    "event_ticker",
    "bracket_ticker",
    "strike_type",
    "floor_strike",
    "cap_strike",
    "candle_ts_utc",
    "end_period_ts",
    "yes_bid_open",
    "yes_bid_close",
    "yes_ask_open",
    "yes_ask_close",
    "midpoint",
    "actual_temp",
    "result",
]


def selected_rows(
    path: Path,
    station: str,
    decision_by_date: dict[str, int],
    chunksize: int,
) -> pd.DataFrame:
    frames: list[pd.DataFrame] = []
    for chunk in pd.read_csv(path, usecols=USECOLS, chunksize=chunksize, low_memory=False):
        chunk["event_date"] = chunk["event_date"].astype(str)
        desired = chunk["event_date"].map(decision_by_date)
        keep = (
            chunk["strike_type"].eq("between")
            & chunk["result"].astype(str).str.lower().isin(["yes", "no"])
            & desired.notna()
            & (
                chunk["end_period_ts"].eq(desired)
                | chunk["end_period_ts"].eq(desired + 60)
            )
        )
        if keep.any():
            selected = chunk.loc[keep].copy()
            selected["station"] = station
            selected["decision_unix"] = selected["event_date"].map(decision_by_date).astype("int64")
            selected["phase"] = selected["end_period_ts"].sub(
                selected["decision_unix"]
            ).map({0: "signal", 60: "execution"})
            frames.append(selected)
    if not frames:
        return pd.DataFrame(columns=[*USECOLS, "station", "decision_unix", "phase"])
    return pd.concat(frames, ignore_index=True)


def materialize(predictions: pd.DataFrame, start: str, end: str, chunksize: int) -> pd.DataFrame:
    predictions = predictions.copy()
    predictions["event_date"] = predictions["event_date"].astype(str)
    predictions = predictions[predictions["event_date"].between(start, end)]
    predictions["decision_time"] = pd.to_datetime(predictions["decision_time"], utc=True)
    all_rows: list[pd.DataFrame] = []
    for station, filename in FILES.items():
        city = predictions[predictions["station"].eq(station)]
        decision_by_date = {
            row.event_date: int(row.decision_time.timestamp())
            for row in city.itertuples(index=False)
        }
        if not decision_by_date:
            continue
        all_rows.append(
            selected_rows(RAW_DIR / filename, station, decision_by_date, chunksize)
        )
    rows = pd.concat(all_rows, ignore_index=True)
    conflict_key = ["station", "event_ticker", "bracket_ticker", "phase"]
    conflict_columns = [
        "event_date",
        "floor_strike",
        "cap_strike",
        "result",
        "yes_bid_close",
        "yes_ask_close",
    ]
    conflicts = (
        rows.groupby(conflict_key, dropna=False)[conflict_columns]
        .nunique(dropna=False)
        .gt(1)
        .any(axis=1)
    )
    if conflicts.any():
        examples = conflicts[conflicts].index.tolist()[:5]
        raise ValueError(f"conflicting duplicate candle rows: {examples}")
    key = [
        "station",
        "event_date",
        "event_ticker",
        "bracket_ticker",
        "floor_strike",
        "cap_strike",
        "actual_temp",
        "result",
        "decision_unix",
    ]
    signal = rows[rows["phase"].eq("signal")].copy()
    execution = rows[rows["phase"].eq("execution")].copy()
    signal = signal.sort_values("end_period_ts").drop_duplicates(
        ["station", "event_ticker", "bracket_ticker"], keep="last"
    )
    execution = execution.sort_values("end_period_ts").drop_duplicates(
        ["station", "event_ticker", "bracket_ticker"], keep="first"
    )
    signal = signal[
        [
            *key,
            "series_ticker",
            "candle_ts_utc",
            "yes_bid_close",
            "yes_ask_close",
        ]
    ].rename(
        columns={
            "candle_ts_utc": "signal_ts_utc",
            "yes_bid_close": "signal_yes_bid",
            "yes_ask_close": "signal_yes_ask",
        }
    )
    execution = execution[
        [
            "station",
            "event_ticker",
            "bracket_ticker",
            "candle_ts_utc",
            "yes_bid_close",
            "yes_ask_close",
        ]
    ].rename(
        columns={
            "candle_ts_utc": "execution_ts_utc",
            "yes_bid_close": "execution_yes_bid",
            "yes_ask_close": "execution_yes_ask",
        }
    )
    merged = signal.merge(
        execution,
        on=["station", "event_ticker", "bracket_ticker"],
        how="inner",
        validate="one_to_one",
    )
    price_columns = [
        "signal_yes_bid",
        "signal_yes_ask",
        "execution_yes_bid",
        "execution_yes_ask",
    ]
    merged[price_columns] = merged[price_columns].apply(pd.to_numeric, errors="coerce")
    merged["floor_strike"] = pd.to_numeric(merged["floor_strike"], errors="coerce")
    merged["cap_strike"] = pd.to_numeric(merged["cap_strike"], errors="coerce")
    merged["actual_temp"] = pd.to_numeric(merged["actual_temp"], errors="coerce")
    valid_book = (
        merged[price_columns].notna().all(axis=1)
        & merged[price_columns].ge(0).all(axis=1)
        & merged[price_columns].le(1).all(axis=1)
        & (merged["signal_yes_ask"] >= merged["signal_yes_bid"])
        & (merged["execution_yes_ask"] >= merged["execution_yes_bid"])
    )
    merged = merged[valid_book].copy()
    merged["signal_yes_mid"] = (
        merged["signal_yes_bid"] + merged["signal_yes_ask"]
    ) / 2
    merged["decision_time"] = pd.to_datetime(
        merged["decision_unix"], unit="s", utc=True
    )
    merged["signal_time"] = pd.to_datetime(merged["signal_ts_utc"], utc=True)
    merged["execution_time"] = pd.to_datetime(merged["execution_ts_utc"], utc=True)
    if not (merged["signal_time"] == merged["decision_time"]).all():
        raise ValueError("non-exact signal minute survived")
    if not (
        merged["execution_time"] == merged["decision_time"] + pd.Timedelta(minutes=1)
    ).all():
        raise ValueError("non-next-minute execution quote survived")
    return merged.sort_values(
        ["event_date", "station", "event_ticker", "bracket_ticker"]
    ).reset_index(drop=True)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--predictions", type=Path, default=DEFAULT_PREDICTIONS)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--start", default="2026-01-01")
    parser.add_argument("--end", default="2026-06-30")
    parser.add_argument("--chunksize", type=int, default=200_000)
    args = parser.parse_args()
    predictions = pd.read_csv(args.predictions, low_memory=False)
    output = materialize(predictions, args.start, args.end, args.chunksize)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    output.to_csv(args.output, index=False)
    predicted_events = predictions[
        predictions["event_date"].astype(str).between(args.start, args.end)
    ][["station", "event_date"]].drop_duplicates()
    quote_events = output[["station", "event_date"]].drop_duplicates()
    summary = {
        "start": args.start,
        "end": args.end,
        "rows": len(output),
        "events_with_exact_signal_and_execution": len(quote_events),
        "eligible_weather_prediction_events": len(predicted_events),
        "event_coverage": len(quote_events) / len(predicted_events),
        "stations": sorted(output["station"].unique().tolist()),
        "signal_rule": "one-minute candle ending exactly at the weather decision time",
        "execution_rule": (
            "closing bid/ask in the candle ending exactly one minute later"
        ),
    }
    summary_path = args.output.with_suffix(".manifest.json")
    summary_path.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    coverage = predicted_events.merge(
        output.groupby(["station", "event_date"])
        .size()
        .rename("bracket_rows")
        .reset_index(),
        on=["station", "event_date"],
        how="left",
        validate="one_to_one",
    )
    coverage["bracket_rows"] = coverage["bracket_rows"].fillna(0).astype(int)
    coverage["status"] = coverage["bracket_rows"].gt(0).map(
        {True: "exact_signal_and_lagged_execution", False: "no_exact_quote_pair"}
    )
    coverage.to_csv(args.output.with_suffix(".coverage.csv"), index=False)
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
