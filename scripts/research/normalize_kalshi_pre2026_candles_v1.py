"""Normalize recovered official Kalshi historical candles to the accepted 2026 shape.

Bulk normalized rows are written outside Git as gzip CSV partitions. Compact
coverage, manifest, and schema-parity artifacts are written to the report dir.
The source responses are never modified.
"""

from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import json
import math
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.research.collect_kalshi_pre2026_candles_v1 import (
    SERIES_STATION,
    sha256_file,
    stable_json,
)


CITY = {
    "KATL": "Atlanta",
    "KAUS": "Austin",
    "KBOS": "Boston",
    "KDCA": "Washington DC",
    "KDEN": "Denver",
    "KDFW": "Dallas",
    "KHOU": "Houston",
    "KLAS": "Las Vegas",
    "KLAX": "Los Angeles",
    "KMDW": "Chicago",
    "KMIA": "Miami",
    "KMSP": "Minneapolis",
    "KMSY": "New Orleans",
    "KNYC": "New York",
    "KOKC": "Oklahoma City",
    "KPHL": "Philadelphia",
    "KPHX": "Phoenix",
    "KSEA": "Seattle",
    "KSFO": "San Francisco",
}

ACCEPTED_2026_COLUMNS = [
    "city", "nws_station", "series_ticker", "event_date", "event_ticker", "bracket_ticker",
    "strike_type", "floor_strike", "cap_strike", "candle_ts_utc", "end_period_ts",
    "yes_bid_open", "yes_bid_high", "yes_bid_low", "yes_bid_close",
    "yes_ask_open", "yes_ask_high", "yes_ask_low", "yes_ask_close", "midpoint",
    "trade_open", "trade_high", "trade_low", "trade_close", "trade_volume", "actual_temp", "result",
]

EXTRA_COLUMNS = [
    "open_interest",
    "candle_interval_min",
    "source_type",
    "source_candle_response_sha256",
    "source_market_response_sha256",
    "source_acquired_at_utc",
]

OUTPUT_COLUMNS = ACCEPTED_2026_COLUMNS + EXTRA_COLUMNS


def read_terminal_latest(path: Path) -> dict[tuple[str, str, str], dict[str, Any]]:
    latest: dict[tuple[str, str, str], dict[str, Any]] = {}
    if not path.exists():
        return latest
    with path.open("r", encoding="utf-8") as handle:
        for line in handle:
            if not line.strip():
                continue
            try:
                value = json.loads(line)
            except json.JSONDecodeError:
                continue
            if not isinstance(value, dict):
                continue
            key = (
                str(value.get("series_ticker") or ""),
                str(value.get("event_date") or ""),
                str(value.get("event_ticker") or ""),
            )
            if all(key):
                latest[key] = value
    return latest


def resolve_raw_path(receipt: dict[str, Any], raw_root: Path) -> Path:
    digest = str(receipt.get("raw_response_sha256") or "")
    if not digest:
        raise ValueError("receipt lacks raw_response_sha256")
    supplied = Path(str(receipt.get("raw_response_path") or ""))
    candidates = [supplied]
    candidates.append(raw_root / "raw" / "sha256" / digest[:2] / f"{digest}.json")
    for candidate in candidates:
        if candidate.is_file() and sha256_file(candidate) == digest:
            expected_bytes = receipt.get("raw_response_bytes")
            if expected_bytes is not None and candidate.stat().st_size != int(expected_bytes):
                continue
            return candidate
    raise ValueError(f"raw response unavailable or hash mismatch: {digest}")


def read_payload(receipt: dict[str, Any], raw_root: Path) -> dict[str, Any]:
    path = resolve_raw_path(receipt, raw_root)
    value = json.loads(path.read_bytes())
    if not isinstance(value, dict):
        raise ValueError(f"raw payload is not object: {path}")
    return value


def decimal_string(value: Any) -> str:
    if value is None or value == "":
        return ""
    return str(value)


def ohlc_value(obj: Any, key: str) -> str:
    if not isinstance(obj, dict):
        return ""
    if key in obj:
        return decimal_string(obj.get(key))
    return decimal_string(obj.get(f"{key}_dollars"))


def volume_value(candle: dict[str, Any], key: str) -> str:
    if key in candle:
        return decimal_string(candle.get(key))
    return decimal_string(candle.get(f"{key}_fp"))


def midpoint(bid: str, ask: str) -> str:
    if not bid or not ask:
        return ""
    try:
        value = (Decimal(bid) + Decimal(ask)) / Decimal(2)
    except InvalidOperation:
        return ""
    return f"{value:.4f}"


def event_actual_temp(markets: list[dict[str, Any]]) -> tuple[str, str]:
    values = sorted({
        str(m.get("expiration_value")).strip()
        for m in markets
        if m.get("expiration_value") not in (None, "")
    })
    if len(values) == 1:
        return values[0], "unique_expiration_value"
    if not values:
        return "", "unavailable"
    return "", "conflicting_expiration_values"


def iso_minute(ts: int) -> str:
    return datetime.fromtimestamp(ts, tz=timezone.utc).strftime("%Y-%m-%d %H:%M")


def normalized_row(
    terminal: dict[str, Any],
    market_receipt: dict[str, Any],
    candle: dict[str, Any],
    actual_temp: str,
) -> dict[str, Any]:
    series = str(terminal["series_ticker"])
    station = str(terminal["station"])
    ts = int(candle["end_period_ts"])
    bid = candle.get("yes_bid") or {}
    ask = candle.get("yes_ask") or {}
    price = candle.get("price") or {}
    bid_close = ohlc_value(bid, "close")
    ask_close = ohlc_value(ask, "close")
    return {
        "city": CITY.get(station, station),
        "nws_station": station,
        "series_ticker": series,
        "event_date": terminal["event_date"],
        "event_ticker": terminal["event_ticker"],
        "bracket_ticker": market_receipt["market_ticker"],
        "strike_type": market_receipt.get("strike_type") or "",
        "floor_strike": decimal_string(market_receipt.get("floor_strike")),
        "cap_strike": decimal_string(market_receipt.get("cap_strike")),
        "candle_ts_utc": iso_minute(ts),
        "end_period_ts": ts,
        "yes_bid_open": ohlc_value(bid, "open"),
        "yes_bid_high": ohlc_value(bid, "high"),
        "yes_bid_low": ohlc_value(bid, "low"),
        "yes_bid_close": bid_close,
        "yes_ask_open": ohlc_value(ask, "open"),
        "yes_ask_high": ohlc_value(ask, "high"),
        "yes_ask_low": ohlc_value(ask, "low"),
        "yes_ask_close": ask_close,
        "midpoint": midpoint(bid_close, ask_close),
        "trade_open": ohlc_value(price, "open"),
        "trade_high": ohlc_value(price, "high"),
        "trade_low": ohlc_value(price, "low"),
        "trade_close": ohlc_value(price, "close"),
        "trade_volume": volume_value(candle, "volume"),
        "actual_temp": actual_temp,
        "result": market_receipt.get("result") or "",
        "open_interest": volume_value(candle, "open_interest"),
        "candle_interval_min": market_receipt.get("period_interval_minutes") or terminal.get("period_interval_minutes") or 1,
        "source_type": "official_kalshi_historical_candlestick_api",
        "source_candle_response_sha256": market_receipt.get("raw_response_sha256") or "",
        "source_market_response_sha256": (terminal.get("market_enumeration") or {}).get("raw_response_sha256") or "",
        "source_acquired_at_utc": market_receipt.get("acquired_at_utc") or "",
    }


def output_writer(output_root: Path, series: str) -> tuple[gzip.GzipFile, csv.DictWriter]:
    output_root.mkdir(parents=True, exist_ok=True)
    path = output_root / f"{series}_1min_pre2026.csv.gz"
    handle = gzip.open(path, "wt", encoding="utf-8", newline="", compresslevel=6)
    writer = csv.DictWriter(handle, fieldnames=OUTPUT_COLUMNS, lineterminator="\n")
    writer.writeheader()
    return handle, writer


def run(args: argparse.Namespace) -> dict[str, Any]:
    raw_root = args.raw_root.resolve()
    output_root = args.output_root.resolve()
    report_dir = args.report_dir.resolve()
    report_dir.mkdir(parents=True, exist_ok=True)
    latest = read_terminal_latest(raw_root / "terminal_ledger.jsonl")
    accepted = [
        value for value in latest.values()
        if value.get("terminal_status") in {"accepted", "accepted_with_empty_candles"}
    ]
    accepted.sort(key=lambda x: (x["series_ticker"], x["event_date"], x["event_ticker"]))

    handles: dict[str, gzip.GzipFile] = {}
    writers: dict[str, csv.DictWriter] = {}
    series_stats: dict[str, Counter] = defaultdict(Counter)
    coverage: dict[tuple[str, str], dict[str, Any]] = {}
    temp_status_counts = Counter()
    row_count = 0
    exact_duplicate_rows = 0
    conflicting_duplicate_rows = 0
    future_timestamp_violations = 0

    try:
        for terminal in accepted:
            series = str(terminal["series_ticker"])
            station = str(terminal["station"])
            day = str(terminal["event_date"])
            if series not in writers:
                handles[series], writers[series] = output_writer(output_root, series)
            markets = list(terminal.get("markets") or [])
            actual_temp, temp_status = event_actual_temp(markets)
            temp_status_counts[temp_status] += 1
            key = (station, day)
            cov = coverage.setdefault(key, {
                "station": station,
                "series_ticker": series,
                "event_date": day,
                "event_count": 0,
                "event_tickers": [],
                "market_count": 0,
                "nonempty_market_count": 0,
                "full_six_contract_surface_event_count": 0,
                "synchronized_six_contract_candle_event_count": 0,
                "synchronized_six_contract_two_sided_quote_event_count": 0,
                "candle_rows": 0,
                "first_candle_ts_utc": "",
                "last_candle_ts_utc": "",
                "settlement_yes_count": 0,
                "actual_temp_values": set(),
                "all_raw_hashes_verified": True,
                "timestamp_post_close_violations": 0,
            })
            cov["event_count"] += 1
            cov["event_tickers"].append(str(terminal["event_ticker"]))
            cov["market_count"] += len(markets)
            cov["settlement_yes_count"] += sum(1 for m in markets if m.get("result") == "yes")
            if actual_temp:
                cov["actual_temp_values"].add(actual_temp)
            series_stats[series]["events"] += 1
            market_enumeration = terminal.get("market_enumeration") or {}
            try:
                resolve_raw_path(market_enumeration, raw_root)
            except ValueError:
                cov["all_raw_hashes_verified"] = False
            event_nonempty_market_count = 0
            event_timestamp_sets: list[set[int]] = []
            event_two_sided_quote_timestamp_sets: list[set[int]] = []
            for market in markets:
                try:
                    payload = read_payload(market, raw_root)
                except ValueError:
                    cov["all_raw_hashes_verified"] = False
                    continue
                candles = payload.get("candlesticks")
                if not isinstance(candles, list):
                    raise ValueError(f"malformed candle payload for {market.get('market_ticker')}")
                if candles:
                    cov["nonempty_market_count"] += 1
                    event_nonempty_market_count += 1
                event_timestamps: set[int] = set()
                event_two_sided_quotes: set[int] = set()
                seen: dict[int, str] = {}
                close_ts = market.get("market_close_ts")
                for candle in candles:
                    ts = int(candle["end_period_ts"])
                    event_timestamps.add(ts)
                    if ohlc_value(candle.get("yes_bid") or {}, "close") and ohlc_value(candle.get("yes_ask") or {}, "close"):
                        event_two_sided_quotes.add(ts)
                    digest = hashlib.sha256(json.dumps(candle, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
                    previous = seen.get(ts)
                    if previous is not None:
                        if previous == digest:
                            exact_duplicate_rows += 1
                        else:
                            conflicting_duplicate_rows += 1
                    else:
                        seen[ts] = digest
                    if close_ts is not None and ts > int(close_ts):
                        future_timestamp_violations += 1
                        cov["timestamp_post_close_violations"] += 1
                    row = normalized_row(terminal, market, candle, actual_temp)
                    writers[series].writerow(row)
                    row_count += 1
                    cov["candle_rows"] += 1
                    stamp = row["candle_ts_utc"]
                    if not cov["first_candle_ts_utc"] or stamp < cov["first_candle_ts_utc"]:
                        cov["first_candle_ts_utc"] = stamp
                    if not cov["last_candle_ts_utc"] or stamp > cov["last_candle_ts_utc"]:
                        cov["last_candle_ts_utc"] = stamp
                event_timestamp_sets.append(event_timestamps)
                event_two_sided_quote_timestamp_sets.append(event_two_sided_quotes)
                series_stats[series]["markets"] += 1
                series_stats[series]["rows"] += len(candles)
            if len(markets) == 6 and event_nonempty_market_count == 6:
                cov["full_six_contract_surface_event_count"] += 1
                if len(event_timestamp_sets) == 6 and set.intersection(*event_timestamp_sets):
                    cov["synchronized_six_contract_candle_event_count"] += 1
                if (
                    len(event_two_sided_quote_timestamp_sets) == 6
                    and all(event_two_sided_quote_timestamp_sets)
                    and set.intersection(*event_two_sided_quote_timestamp_sets)
                ):
                    cov["synchronized_six_contract_two_sided_quote_event_count"] += 1
    finally:
        for handle in handles.values():
            handle.close()

    coverage_rows = []
    for value in sorted(coverage.values(), key=lambda r: (r["station"], r["event_date"])):
        temps = sorted(value.pop("actual_temp_values"))
        tickers = sorted(set(value.pop("event_tickers")))
        value["event_tickers"] = "|".join(tickers)
        value["actual_temp_values"] = "|".join(temps)
        value["has_six_contract_event"] = value["market_count"] >= 6 and value["market_count"] % 6 == 0
        value["has_any_candles"] = value["candle_rows"] > 0
        value["has_full_six_contract_candle_surface"] = value["full_six_contract_surface_event_count"] > 0
        value["has_synchronized_six_contract_candle_surface"] = value["synchronized_six_contract_candle_event_count"] > 0
        value["has_synchronized_six_contract_two_sided_quote_surface"] = value["synchronized_six_contract_two_sided_quote_event_count"] > 0
        value["all_event_variants_have_full_six_contract_candle_surface"] = (
            value["event_count"] > 0 and value["full_six_contract_surface_event_count"] == value["event_count"]
        )
        value["settlement_resolved_for_all_events"] = value["settlement_yes_count"] == value["event_count"]
        value["recovered_station_date_with_any_candles"] = bool(
            value["has_six_contract_event"]
            and value["has_any_candles"]
            and value["all_raw_hashes_verified"]
            and value["timestamp_post_close_violations"] == 0
        )
        value["usable_recovered_station_date"] = bool(
            value["has_six_contract_event"]
            and value["has_full_six_contract_candle_surface"]
            and value["all_raw_hashes_verified"]
            and value["timestamp_post_close_violations"] == 0
        )
        value["strict_synchronized_quote_surface_station_date"] = bool(
            value["has_six_contract_event"]
            and value["has_synchronized_six_contract_two_sided_quote_surface"]
            and value["all_raw_hashes_verified"]
            and value["timestamp_post_close_violations"] == 0
        )
        coverage_rows.append(value)

    coverage_path = report_dir / "COVERAGE_BY_STATION_DATE.csv"
    if coverage_rows:
        with coverage_path.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=list(coverage_rows[0].keys()), lineterminator="\n")
            writer.writeheader()
            writer.writerows(coverage_rows)
    else:
        coverage_path.write_text("", encoding="utf-8")

    partitions = []
    for series in sorted(series_stats):
        path = output_root / f"{series}_1min_pre2026.csv.gz"
        partitions.append({
            "series_ticker": series,
            "station": SERIES_STATION[series],
            "events": int(series_stats[series]["events"]),
            "markets": int(series_stats[series]["markets"]),
            "rows": int(series_stats[series]["rows"]),
            "path": str(path),
            "bytes": path.stat().st_size,
            "sha256": sha256_file(path),
        })

    recovered_station_dates = len(coverage_rows)
    recovered_calendar_dates = len({r["event_date"] for r in coverage_rows})
    any_candle_station_dates = sum(bool(r["recovered_station_date_with_any_candles"]) for r in coverage_rows)
    any_candle_calendar_dates = len({r["event_date"] for r in coverage_rows if r["recovered_station_date_with_any_candles"]})
    usable_station_dates = sum(bool(r["usable_recovered_station_date"]) for r in coverage_rows)
    unique_dates = len({r["event_date"] for r in coverage_rows if r["usable_recovered_station_date"]})
    synchronized_quote_station_dates = sum(bool(r["strict_synchronized_quote_surface_station_date"]) for r in coverage_rows)
    synchronized_quote_calendar_dates = len({r["event_date"] for r in coverage_rows if r["strict_synchronized_quote_surface_station_date"]})
    collection_manifest_path = raw_root / "RECOVERY_MANIFEST.json"
    collection_manifest_summary: dict[str, Any] | None = None
    if collection_manifest_path.is_file():
        try:
            collection_manifest = json.loads(collection_manifest_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            collection_manifest = None
        if isinstance(collection_manifest, dict):
            collection_manifest_summary = {
                "path": str(collection_manifest_path),
                "sha256": sha256_file(collection_manifest_path),
                "source": collection_manifest.get("source"),
                "access": collection_manifest.get("access"),
                "calendar_csv": collection_manifest.get("calendar_csv"),
                "calendar_sha256": collection_manifest.get("calendar_sha256"),
                "start_date": collection_manifest.get("start_date"),
                "end_date": collection_manifest.get("end_date"),
                "market_cutoff_date": collection_manifest.get("market_cutoff_date"),
                "pre2026_only": collection_manifest.get("pre2026_only"),
                "period_interval_minutes": collection_manifest.get("period_interval_minutes"),
                "target_events": collection_manifest.get("target_events"),
                "terminal_complete_events_this_pass": collection_manifest.get("terminal_complete_events_this_pass"),
                "status_counts_this_pass": collection_manifest.get("status_counts_this_pass"),
                "reported_candles_this_pass": collection_manifest.get("reported_candles_this_pass"),
                "run_completed_at_utc": collection_manifest.get("run_completed_at_utc"),
                "terminal_ledger_sha256_at_collection_end": collection_manifest.get("terminal_ledger_sha256"),
            }
    calendar_manifest_path = raw_root / "calendar_source_manifest.json"
    manifest = {
        "schema_version": 1,
        "source_type": "official_kalshi_historical_candlestick_api",
        "source_access": "public_unauthenticated_read_only",
        "terminal_ledger": str(raw_root / "terminal_ledger.jsonl"),
        "terminal_ledger_sha256": sha256_file(raw_root / "terminal_ledger.jsonl"),
        "collection_manifest": collection_manifest_summary,
        "calendar_source_manifest": {
            "path": str(calendar_manifest_path),
            "sha256": sha256_file(calendar_manifest_path),
        } if calendar_manifest_path.is_file() else None,
        "accepted_terminal_events": len(accepted),
        "normalized_rows": row_count,
        "normalized_partitions": partitions,
        "coverage_station_dates": len(coverage_rows),
        "validated_recovered_station_dates": recovered_station_dates,
        "validated_recovered_calendar_dates": recovered_calendar_dates,
        "any_candle_recovered_station_dates": any_candle_station_dates,
        "any_candle_recovered_calendar_dates": any_candle_calendar_dates,
        "usable_recovered_station_dates": usable_station_dates,
        "usable_independent_calendar_dates": unique_dates,
        "strict_synchronized_quote_surface_station_dates": synchronized_quote_station_dates,
        "strict_synchronized_quote_surface_calendar_dates": synchronized_quote_calendar_dates,
        "usable_definition": "station-date has at least one accepted six-contract event for which all six official one-minute candle streams are nonempty",
        "strict_synchronized_quote_surface_definition": "station-date has at least one accepted six-contract event with a common end_period_ts at which all six contracts have both yes_bid.close and yes_ask.close",
        "actual_temp_status_counts": dict(sorted(temp_status_counts.items())),
        "duplicate_audit": {
            "exact_duplicate_rows_within_response": exact_duplicate_rows,
            "conflicting_duplicate_rows_within_response": conflicting_duplicate_rows,
        },
        "timestamp_audit": {
            "timestamp_field": "end_period_ts",
            "semantics": "end_of_candle_period",
            "post_market_close_violations": future_timestamp_violations,
        },
        "coverage_csv": str(coverage_path),
        "coverage_csv_sha256": sha256_file(coverage_path),
    }
    stable_json(report_dir / "RECOVERY_MANIFEST.json", manifest)

    schema_parity = {
        "schema_version": 1,
        "accepted_2026_reference_columns": ACCEPTED_2026_COLUMNS,
        "pre2026_normalized_columns": OUTPUT_COLUMNS,
        "common_columns_preserved": ACCEPTED_2026_COLUMNS,
        "pre2026_additional_columns": EXTRA_COLUMNS,
        "historical_raw_mapping": {
            "end_period_ts": "end_period_ts (Unix seconds; end of period)",
            "yes_bid_open_high_low_close": "yes_bid.open/high/low/close decimal strings",
            "yes_ask_open_high_low_close": "yes_ask.open/high/low/close decimal strings",
            "trade_open_high_low_close": "price.open/high/low/close decimal strings; null when no trade",
            "trade_volume": "volume decimal string",
            "open_interest": "open_interest decimal string (retained as additional field)",
            "midpoint": "derived only when both bid_close and ask_close exist: (bid+ask)/2",
            "result": "authoritative historical market result",
            "actual_temp": "unique non-empty historical market expiration_value when available; otherwise blank",
        },
        "semantic_differences": {
            "event_ticker": "2024 legacy prefixes can differ from current series ticker (HIGHNY/HIGHCHI/HIGHAUS/HIGHMIA); exact event ticker is preserved",
            "raw_numeric_encoding": "historical endpoint uses decimal strings in nested objects; accepted 2026 CSV stores flattened decimal text/numerics",
            "open_interest": "available in historical candle response but absent from the accepted 2026 required-column set",
            "source_identity": "pre2026 output adds response SHA-256/acquisition/source columns; accepted 2026 audit bound source identity at partition level",
        },
        "timestamp_convention": {
            "raw_field": "end_period_ts",
            "normalized_candle_ts_utc": "UTC minute corresponding exactly to end_period_ts",
            "start_or_end": "end",
            "post_close_violations": future_timestamp_violations,
        },
        "quote_semantics": "yes_bid and yes_ask are quote OHLC; price is executed-trade OHLC and is not substituted for quotes",
        "missingness_policy": "null/missing quote or trade components remain blank; successful empty candle arrays remain explicit and are never synthesized",
        "duplicate_policy": "conflicting same-timestamp duplicates fail collection; exact duplicates are counted and not silently rewritten",
    }
    stable_json(report_dir / "SCHEMA_PARITY_AUDIT.json", schema_parity)
    return manifest


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--raw-root", type=Path, required=True)
    parser.add_argument("--output-root", type=Path, required=True)
    parser.add_argument("--report-dir", type=Path, required=True)
    args = parser.parse_args()
    result = run(args)
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
