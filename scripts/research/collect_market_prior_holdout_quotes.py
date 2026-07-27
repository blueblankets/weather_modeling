"""Collect exact Kalshi quotes for the locked market-prior holdout.

The collector enumerates every expected station-date directly from Kalshi,
stores append-only per-bracket evidence, and materializes only exact signal and
60-second-lag quote pairs. It is resumable and never substitutes a nearby
candle.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pandas as pd
import requests


ROOT = Path(__file__).resolve().parent.parent.parent
POLICY_PATH = ROOT / "reports/research/market_prior_correction/locked_policy.json"
DEFAULT_OUTPUT_DIR = ROOT / "data/market_candles/market_prior_holdout"
BASE_URL = "https://external-api.kalshi.com/trade-api/v2"
SERIES_TO_STATION = {
    "KXHIGHTATL": "KATL",
    "KXHIGHTBOS": "KBOS",
    "KXHIGHTDC": "KDCA",
    "KXHIGHDEN": "KDEN",
    "KXHIGHTHOU": "KHOU",
    "KXHIGHLAX": "KLAX",
    "KXHIGHMIA": "KMIA",
    "KXHIGHNY": "KNYC",
    "KXHIGHPHIL": "KPHL",
    "KXHIGHTPHX": "KPHX",
    "KXHIGHTSEA": "KSEA",
    "KXHIGHTSFO": "KSFO",
}


def utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def normalized_text_sha256(path: Path) -> str:
    content = path.read_text(encoding="utf-8").replace("\r\n", "\n")
    return hashlib.sha256(content.encode("utf-8")).hexdigest()


def request_json(
    path: str, params: dict[str, Any] | None = None
) -> tuple[dict[str, Any] | None, str]:
    error = ""
    for attempt in range(8):
        try:
            response = requests.get(
                f"{BASE_URL}{path}", params=params, timeout=60
            )
            if response.status_code == 200:
                return response.json(), ""
            error = f"HTTP {response.status_code}: {response.text[:300]}"
            if response.status_code not in {429, 500, 502, 503, 504}:
                break
        except requests.RequestException as exc:
            error = repr(exc)
        time.sleep(min(90, 2**attempt))
    return None, error


def paginated_markets(path: str, series: str) -> tuple[list[dict[str, Any]], str]:
    markets: list[dict[str, Any]] = []
    cursor = ""
    while True:
        params: dict[str, Any] = {"series_ticker": series, "limit": 1000}
        if cursor:
            params["cursor"] = cursor
        payload, error = request_json(path, params)
        if payload is None:
            return markets, error
        markets.extend(payload.get("markets", []))
        cursor = str(payload.get("cursor") or "")
        if not cursor:
            return markets, ""


def event_date(event_ticker: str) -> str:
    match = re.search(r"-(\d{2}[A-Z]{3}\d{2})$", event_ticker.upper())
    if not match:
        return ""
    try:
        return datetime.strptime(match.group(1), "%y%b%d").strftime("%Y-%m-%d")
    except ValueError:
        return ""


def price(component: dict[str, Any] | None, field: str) -> float | None:
    component = component or {}
    dollars = component.get(f"{field}_dollars")
    if dollars is not None:
        return float(dollars)
    value = component.get(field)
    if value is None:
        return None
    numeric = float(value)
    return numeric / 100 if numeric > 1 else numeric


def exact_pair(
    series: str, ticker: str, decision: int
) -> tuple[dict[str, Any] | None, str, str]:
    params = {
        "period_interval": 1,
        "start_ts": decision - 60,
        "end_ts": decision + 120,
    }
    last_error = ""
    for path in [
        f"/historical/markets/{ticker}/candlesticks",
        f"/series/{series}/markets/{ticker}/candlesticks",
        f"/markets/{ticker}/candlesticks",
    ]:
        payload, error = request_json(path, params)
        last_error = error or last_error
        rows = {
            int(row["end_period_ts"]): row
            for row in (payload or {}).get("candlesticks", [])
            if row.get("end_period_ts") is not None
        }
        signal = rows.get(decision)
        execution = rows.get(decision + 60)
        if signal is None or execution is None:
            continue
        values = {
            "signal_yes_bid": price(signal.get("yes_bid"), "close"),
            "signal_yes_ask": price(signal.get("yes_ask"), "close"),
            "execution_yes_bid": price(execution.get("yes_bid"), "close"),
            "execution_yes_ask": price(execution.get("yes_ask"), "close"),
        }
        if all(value is not None for value in values.values()):
            return values, f"{BASE_URL}{path}", ""
    return None, "", last_error or "exact candle pair absent"


def append_jsonl(path: Path, record: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(record, sort_keys=True) + "\n")
        handle.flush()
        os.fsync(handle.fileno())


def read_evidence(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    records: list[dict[str, Any]] = []
    with path.open(encoding="utf-8") as handle:
        for line in handle:
            if line.strip():
                try:
                    records.append(json.loads(line))
                except json.JSONDecodeError:
                    # The append-only raw evidence may end with a torn line if
                    # the VM stopped during fsync. Canonical output below
                    # contains only parseable, hash-bound records.
                    continue
    return records


def write_jsonl_atomic(path: Path, records: list[dict[str, Any]]) -> None:
    temporary = path.with_suffix(path.suffix + ".tmp")
    with temporary.open("w", encoding="utf-8") as handle:
        for record in records:
            handle.write(json.dumps(record, sort_keys=True) + "\n")
        handle.flush()
        os.fsync(handle.fileno())
    temporary.replace(path)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    parser.add_argument("--delay", type=float, default=0.08)
    args = parser.parse_args()

    policy = json.loads(POLICY_PATH.read_text(encoding="utf-8"))
    start = policy["holdout_start"]
    end = policy["holdout_end"]
    stations = list(policy["holdout_protocol"]["required_stations"])
    expected = pd.MultiIndex.from_product(
        [stations, pd.date_range(start, end).strftime("%Y-%m-%d")],
        names=["station", "event_date"],
    ).to_frame(index=False)
    evidence_path = args.output_dir / "holdout_quote_evidence.jsonl"
    canonical_evidence_path = (
        args.output_dir / "holdout_quote_evidence_canonical.jsonl"
    )
    output_path = args.output_dir / "holdout_quotes.csv"
    coverage_path = args.output_dir / "holdout_quotes.coverage.csv"
    manifest_path = args.output_dir / "holdout_market_manifest.json"
    args.output_dir.mkdir(parents=True, exist_ok=True)
    policy_hash = normalized_text_sha256(POLICY_PATH)
    collector_hash = normalized_text_sha256(Path(__file__).resolve())

    market_by_key: dict[tuple[str, str], dict[str, dict[str, Any]]] = {}
    enumeration_errors: list[dict[str, str]] = []
    for series, station in SERIES_TO_STATION.items():
        combined: dict[str, dict[str, Any]] = {}
        for endpoint in ["/historical/markets", "/markets"]:
            rows, error = paginated_markets(endpoint, series)
            if error:
                enumeration_errors.append(
                    {"series": series, "endpoint": endpoint, "error": error}
                )
            for row in rows:
                ticker = str(row.get("ticker") or "")
                if ticker:
                    combined[ticker] = {
                        **row,
                        "_collector_series_ticker": series,
                    }
        for market in combined.values():
            event = str(market.get("event_ticker") or "")
            date = event_date(event)
            if start <= date <= end:
                market_by_key.setdefault((station, date), {})[
                    str(market["ticker"])
                ] = market

    existing = [
        row
        for row in read_evidence(evidence_path)
        if row.get("policy_normalized_sha256") == policy_hash
        and row.get("collector_normalized_sha256") == collector_hash
    ]
    completed = {
        (row["station"], row["event_date"], row["bracket_ticker"])
        for row in existing
        if row.get("status") == "ok"
    }
    for key, markets in sorted(market_by_key.items()):
        station, date = key
        event_tickers = {
            str(market.get("event_ticker") or "") for market in markets.values()
        }
        if len(event_tickers) != 1:
            continue
        between_markets = [
            market
            for market in markets.values()
            if str(market.get("strike_type") or "") == "between"
        ]
        close_values = [
            str(market.get("close_time") or "") for market in between_markets
        ]
        close_times = {value for value in close_values if value}
        if (
            not between_markets
            or not all(close_values)
            or len(close_times) != 1
        ):
            continue
        close = datetime.fromisoformat(next(iter(close_times)).replace("Z", "+00:00"))
        decision = int(close.timestamp() - 24 * 3600)
        for ticker, market in sorted(markets.items()):
            if str(market.get("strike_type") or "") != "between":
                continue
            if (station, date, ticker) in completed:
                continue
            result = str(market.get("result") or "").lower()
            values, endpoint, error = exact_pair(
                str(
                    market.get("series_ticker")
                    or market.get("_collector_series_ticker")
                    or ""
                ),
                ticker,
                decision,
            )
            status = (
                "unsettled"
                if result not in {"yes", "no"}
                else "ok"
                if values
                else "no_exact_quote_pair"
            )
            record = {
                "station": station,
                "event_date": date,
                "series_ticker": str(
                    market.get("series_ticker")
                    or market.get("_collector_series_ticker")
                    or ""
                ),
                "event_ticker": str(market.get("event_ticker") or ""),
                "bracket_ticker": ticker,
                "strike_type": "between",
                "floor_strike": market.get("floor_strike"),
                "cap_strike": market.get("cap_strike"),
                "actual_temp": market.get("expiration_value"),
                "result": result,
                "market_close_time": close.astimezone(timezone.utc).isoformat(),
                "decision_time": datetime.fromtimestamp(
                    decision, timezone.utc
                ).isoformat(),
                "signal_time": datetime.fromtimestamp(
                    decision, timezone.utc
                ).isoformat(),
                "execution_time": datetime.fromtimestamp(
                    decision + 60, timezone.utc
                ).isoformat(),
                "source_endpoint": endpoint,
                "retrieved_at_utc": utc_now(),
                "policy_normalized_sha256": policy_hash,
                "collector_normalized_sha256": collector_hash,
                "status": status,
                "error": error,
                **(values or {}),
            }
            append_jsonl(evidence_path, record)
            time.sleep(args.delay)

    evidence_records = [
        row
        for row in read_evidence(evidence_path)
        if row.get("policy_normalized_sha256") == policy_hash
        and row.get("collector_normalized_sha256") == collector_hash
    ]
    evidence = pd.DataFrame(evidence_records)
    if not evidence.empty:
        evidence = evidence.sort_values("retrieved_at_utc").drop_duplicates(
            ["station", "event_date", "bracket_ticker"], keep="last"
        )
    canonical_records = evidence.to_dict("records") if not evidence.empty else []
    write_jsonl_atomic(canonical_evidence_path, canonical_records)
    valid = (
        evidence[evidence["status"].eq("ok")].copy()
        if not evidence.empty
        else pd.DataFrame()
    )
    if not valid.empty:
        valid["signal_yes_mid"] = (
            pd.to_numeric(valid["signal_yes_bid"])
            + pd.to_numeric(valid["signal_yes_ask"])
        ) / 2
    valid.to_csv(output_path, index=False)

    event_rows: list[dict[str, Any]] = []
    for row in expected.itertuples(index=False):
        markets = market_by_key.get((row.station, row.event_date), {})
        event_tickers = sorted(
            {
                str(market.get("event_ticker") or "")
                for market in markets.values()
                if market.get("event_ticker")
            }
        )
        between_markets = [
            market
            for market in markets.values()
            if str(market.get("strike_type") or "") == "between"
        ]
        close_values = [
            str(market.get("close_time") or "") for market in between_markets
        ]
        close_time_consistent = bool(
            between_markets
            and all(close_values)
            and len(set(close_values)) == 1
        )
        bracket_rows = int(
            (
                valid["station"].eq(row.station)
                & valid["event_date"].eq(row.event_date)
            ).sum()
        )
        event_rows.append(
            {
                "station": row.station,
                "event_date": row.event_date,
                "event_ticker": event_tickers[0]
                if len(event_tickers) == 1
                else "",
                "enumerated_event_tickers": len(event_tickers),
                "enumerated_between_brackets": sum(
                    str(market.get("strike_type") or "") == "between"
                    for market in markets.values()
                ),
                "close_time_consistent": close_time_consistent,
                "bracket_rows": bracket_rows,
                "status": (
                    "exact_signal_and_lagged_execution"
                    if bracket_rows
                    else "no_exact_quote_pair"
                ),
            }
        )
    coverage = pd.DataFrame(event_rows)
    coverage.to_csv(coverage_path, index=False)
    enumeration_complete = bool(
        not enumeration_errors
        and coverage["enumerated_event_tickers"].eq(1).all()
        and coverage["enumerated_between_brackets"].gt(0).all()
        and coverage["close_time_consistent"].all()
    )
    settled_events = (
        evidence[
            evidence["result"].isin(["yes", "no"])
            & pd.to_numeric(evidence["actual_temp"], errors="coerce").notna()
        ][["station", "event_date"]]
        .drop_duplicates()
        .shape[0]
        if not evidence.empty
        else 0
    )
    minimum_quote_events = int(
        policy["holdout_protocol"]["minimum_exact_quote_events"]
    )
    exact_quote_events = int(coverage["bracket_rows"].gt(0).sum())
    dataset_complete = bool(
        enumeration_complete
        and settled_events == len(expected)
        and exact_quote_events >= minimum_quote_events
    )
    manifest = {
        "generated_at_utc": utc_now(),
        "start": start,
        "end": end,
        "expected_station_dates": len(expected),
        "enumeration_complete": enumeration_complete,
        "dataset_complete": dataset_complete,
        "enumeration_errors": enumeration_errors,
        "exact_quote_station_dates": exact_quote_events,
        "minimum_exact_quote_station_dates": minimum_quote_events,
        "settled_station_dates": settled_events,
        "valid_quote_rows": len(valid),
        "unsettled_rows": int(evidence["status"].eq("unsettled").sum()),
        "evidence_rows": len(evidence),
        "quote_sha256": sha256(output_path),
        "coverage_sha256": sha256(coverage_path),
        "evidence_sha256": sha256(evidence_path),
        "canonical_evidence_sha256": sha256(canonical_evidence_path),
        "policy_normalized_sha256": policy_hash,
        "collector_normalized_sha256": collector_hash,
        "source": "Kalshi public trade-api v2 historical/active market and candlestick endpoints",
        "period_interval_minutes": 1,
        "signal_rule": "candle close ending exactly at decision",
        "execution_rule": "candle close ending exactly 60 seconds after decision",
    }
    manifest_path.write_text(
        json.dumps(manifest, indent=2, sort_keys=True), encoding="utf-8"
    )
    print(json.dumps(manifest, indent=2, sort_keys=True))
    return 0 if dataset_complete else 2


if __name__ == "__main__":
    raise SystemExit(main())
