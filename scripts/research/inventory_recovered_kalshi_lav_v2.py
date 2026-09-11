"""Metadata-only inventory for the recovered Kalshi/LAV V2 benchmark."""

from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import json
from collections import defaultdict
from pathlib import Path


REPORT_DIR = Path("reports/research/lav_vs_kalshi_benchmark_v2")
WEATHER = Path("reports/research/lav_native_feature_integration_v1/predictions.csv.gz")
EXPECTED_WEATHER_SHA = "d73e8c7b0b9a6d1706be86ff97e7daf7c6468f2284a807238ea6b50d8acab053"
HEADER = [
    "city", "nws_station", "series_ticker", "event_date", "event_ticker",
    "bracket_ticker", "strike_type", "floor_strike", "cap_strike",
    "candle_ts_utc", "end_period_ts", "yes_bid_open", "yes_bid_high",
    "yes_bid_low", "yes_bid_close", "yes_ask_open", "yes_ask_high",
    "yes_ask_low", "yes_ask_close", "midpoint", "trade_open", "trade_high",
    "trade_low", "trade_close", "trade_volume", "actual_temp", "result",
]
FILES = {
    "KATL": ("KXHIGHTATL_1min_2026.csv", "ea63513f715e23c0782407d362d1d4d2517fff992dd6703bd8af99d9278d518d"),
    "KAUS": ("KXHIGHAUS_1min_2026.csv", "67a2347856ce62308ab86cf5560ffe0a88ead582aac2bc1fc762f61687ee02c0"),
    "KBOS": ("KXHIGHTBOS_1min_2026.csv", "8c8c6196015a3df0bcc754fa5a286ba3ffc984cd6c4b7756ae1d0ae7c17d1166"),
    "KDEN": ("KXHIGHDEN_1min_2026.csv", "826eca15d1e5f1334600e1251bd68620c435cb41489e09330e5251f33143796f"),
    "KLAX": ("KXHIGHLAX_1min_2026.csv", "63fc7a0d9bb0fe174884c1e18a44ebe0a63ce73939f7f653c6289cf65b8fdcd7"),
    "KMSY": ("KXHIGHTNOLA_1min_2026.csv", "4f2b7d8e620f60dbaf9d23915fb109c247a906cc07d2f37055303a3186a24841"),
    "KPHX": ("KXHIGHTPHX_1min_2026.csv", "e918d05cfca8fb3ba0ae560a27bff6e5d4196be41ce83d8544909befaa078d2c"),
    "KSEA": ("KXHIGHTSEA_1min_2026.csv", "d2ebcaceb7a71f17717b12f7b40607f3e74b7b0e3faf5a74efa3661b52e235bb"),
}


def digest(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--repo", type=Path, default=Path.cwd())
    parser.add_argument("--market-root", type=Path)
    args = parser.parse_args()
    repo = args.repo.resolve()
    market_root = (args.market_root or (repo.parent / "data/external/legacy_gce_20260703/kalshi_1min")).resolve()
    weather_path = repo / WEATHER
    if digest(weather_path) != EXPECTED_WEATHER_SHA:
        raise RuntimeError("weather hash mismatch")
    with gzip.open(weather_path, "rt", encoding="utf-8", newline="") as handle:
        weather_rows = [
            row for row in csv.DictReader(handle)
            if int(row["availability_lag_minutes"]) == 30
        ]
    weather_station_dates = {(row["station"], row["event_local_date"]) for row in weather_rows}
    inventory = []
    market_station_dates: set[tuple[str, str]] = set()
    exact_mappings: dict[str, dict[str, list[dict[str, object]]]] = defaultdict(dict)
    for station, (filename, expected_hash) in FILES.items():
        path = market_root / filename
        actual_hash = digest(path)
        if actual_hash != expected_hash:
            raise RuntimeError(f"hash mismatch for {filename}")
        rows = 0
        dates: set[str] = set()
        events: dict[str, dict[str, tuple[str, str, str]]] = defaultdict(dict)
        event_dates: dict[str, str] = {}
        series_values: set[str] = set()
        with path.open("r", encoding="utf-8", newline="") as handle:
            reader = csv.reader(handle)
            if next(reader) != HEADER:
                raise RuntimeError(f"schema mismatch for {filename}")
            for row in reader:
                rows += 1
                nws_station, series, date, event, ticker = row[1:6]
                if nws_station != station:
                    raise RuntimeError(f"station mismatch in {filename}")
                series_values.add(series)
                dates.add(date)
                if event in event_dates and event_dates[event] != date:
                    raise RuntimeError(f"event date conflict for {event}")
                event_dates[event] = date
                market_station_dates.add((station, date))
                definition = (row[6], row[7], row[8])
                prior = events[event].setdefault(ticker, definition)
                if prior != definition:
                    raise RuntimeError(f"conflicting contract metadata for {ticker}")
        for event, contracts in sorted(events.items()):
            date = event_dates[event]
            ordered = [
                {"bracket_ticker": ticker, "strike_type": value[0],
                 "floor_strike": value[1] or None, "cap_strike": value[2] or None}
                for ticker, value in sorted(contracts.items())
            ]
            exact_mappings[station][date] = ordered
        inventory.append({
            "station": station,
            "filename": filename,
            "bytes": path.stat().st_size,
            "sha256": actual_hash,
            "rows": rows,
            "series_tickers": sorted(series_values),
            "event_dates": len(dates),
            "date_min": min(dates),
            "date_max": max(dates),
        })
    missing = sorted(weather_station_dates - market_station_dates)
    output = {
        "schema_version": 1,
        "mode": "METADATA_ONLY_BEFORE_PRICE_AND_OUTCOME_SCORING",
        "market_root": str(market_root),
        "weather_sha256": EXPECTED_WEATHER_SHA,
        "weather_primary_rows": len(weather_rows),
        "weather_station_dates": len(weather_station_dates),
        "covered_weather_station_dates": len(weather_station_dates) - len(missing),
        "missing_weather_station_dates": missing,
        "files": inventory,
        "exact_contract_mappings": exact_mappings,
        "zip_excluded": {
            "reason": "compressed copy of the extracted candle files; not a separate input",
            "path": "data/external/legacy_gce_20260703/all_weather_data.zip",
            "sha256": "4c99b1d0dd8d01d9bf7559e8697913d9a091d990f6b06364fdbdac66419c4612"
        }
    }
    target = repo / REPORT_DIR / "MARKET_METADATA_INVENTORY.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(output, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({k: output[k] for k in ("weather_primary_rows", "weather_station_dates", "covered_weather_station_dates")}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
