"""Resumable collector for demonstrably missing Kalshi weather-market candles.

This collector is intentionally gap-only: callers must name the series/date
targets to recover. It stores raw API responses content-addressed, records the
endpoint and response hash for every accepted chunk, and never substitutes a
nearby or future candle for an absent minute.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
import time
from datetime import date, datetime, time as wall_time, timedelta, timezone
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import requests

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.research.kalshi_calendar_coverage_expansion_v1 import (
    SERIES_STATION,
    STATION_TZ,
)


BASE_URL = "https://external-api.kalshi.com/trade-api/v2"
SCHEMA_VERSION = 1
TRANSIENT_HTTP = {429, 500, 502, 503, 504}


class EventEnumerationError(ValueError):
    def __init__(self, message: str, evidence: list[dict[str, Any]]):
        super().__init__(message)
        self.evidence = evidence


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def canonical_json_bytes(obj: Any) -> bytes:
    return (json.dumps(obj, sort_keys=True, separators=(",", ":")) + "\n").encode("utf-8")


def object_sha256(obj: Any) -> str:
    return hashlib.sha256(canonical_json_bytes(obj)).hexdigest()


def stable_json(path: Path, obj: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(obj, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    temporary.replace(path)


def append_jsonl(path: Path, obj: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(obj, sort_keys=True) + "\n")
        handle.flush()
        os.fsync(handle.fileno())


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    records: list[dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        try:
            records.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return records


def event_ticker(series: str, event_date: str) -> str:
    if series not in SERIES_STATION:
        raise ValueError(f"unknown series {series}")
    parsed = date.fromisoformat(event_date)
    return f"{series}-{parsed.strftime('%y%b%d').upper()}"


def parse_target(text: str) -> tuple[str, str]:
    if ":" not in text:
        raise ValueError("target must be SERIES:YYYY-MM-DD")
    series, event_date = text.split(":", 1)
    series = series.strip().upper()
    date.fromisoformat(event_date)
    if series not in SERIES_STATION:
        raise ValueError(f"unknown series {series}")
    return series, event_date


def request_json(
    session: requests.Session,
    path: str,
    params: dict[str, Any] | None,
    *,
    timeout: float,
    retries: int,
    delay: float,
) -> dict[str, Any]:
    last_error = ""
    last_status: int | None = None
    url = f"{BASE_URL}{path}"
    for attempt in range(retries):
        try:
            response = session.get(url, params=params, timeout=timeout)
            last_status = response.status_code
            if response.status_code == 200:
                try:
                    payload = response.json()
                except ValueError as exc:
                    return {
                        "ok": False,
                        "status_code": response.status_code,
                        "url": response.url,
                        "payload": None,
                        "error": f"invalid_json:{exc}",
                    }
                return {
                    "ok": True,
                    "status_code": response.status_code,
                    "url": response.url,
                    "payload": payload,
                    "error": "",
                }
            last_error = f"HTTP {response.status_code}: {response.text[:300]}"
            if response.status_code not in TRANSIENT_HTTP:
                break
        except requests.RequestException as exc:
            last_error = repr(exc)
        if delay:
            time.sleep(delay * (attempt + 1))
    return {
        "ok": False,
        "status_code": last_status,
        "url": url,
        "payload": None,
        "error": last_error or "request_failed",
    }


def contract_identity(market: dict[str, Any]) -> dict[str, Any]:
    return {
        key: market.get(key)
        for key in (
            "ticker",
            "event_ticker",
            "strike_type",
            "floor_strike",
            "cap_strike",
            "rules_primary",
            "rules_secondary",
        )
    }


def validate_six_contract_ladder(markets: list[dict[str, Any]], expected_event: str) -> list[dict[str, Any]]:
    if len(markets) != 6:
        raise ValueError(f"expected exactly six markets for {expected_event}, got {len(markets)}")
    if {str(m.get("event_ticker") or "") for m in markets} != {expected_event}:
        raise ValueError(f"ambiguous event identity for {expected_event}")
    tickers = [str(m.get("ticker") or "") for m in markets]
    if any(not ticker for ticker in tickers) or len(set(tickers)) != 6:
        raise ValueError(f"missing or duplicate market ticker for {expected_event}")
    kinds = [str(m.get("strike_type") or "") for m in markets]
    if kinds.count("less") != 1 or kinds.count("between") != 4 or kinds.count("greater") != 1:
        raise ValueError(f"contract-definition change for {expected_event}: strike types={sorted(kinds)}")
    for market in markets:
        kind = str(market.get("strike_type") or "")
        floor = market.get("floor_strike")
        cap = market.get("cap_strike")
        if kind == "less" and cap is None:
            raise ValueError(f"less contract missing cap: {market.get('ticker')}")
        if kind == "between" and (floor is None or cap is None):
            raise ValueError(f"between contract missing bound: {market.get('ticker')}")
        if kind == "greater" and floor is None:
            raise ValueError(f"greater contract missing floor: {market.get('ticker')}")
    return sorted(markets, key=lambda m: str(m["ticker"]))


def enumerate_event(
    session: requests.Session,
    series: str,
    event_date: str,
    *,
    timeout: float,
    retries: int,
    delay: float,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    expected_event = event_ticker(series, event_date)
    observed: dict[str, tuple[dict[str, Any], str]] = {}
    evidence: list[dict[str, Any]] = []
    for path in ("/historical/markets", "/markets"):
        result = request_json(
            session,
            path,
            {"event_ticker": expected_event, "limit": 1000},
            timeout=timeout,
            retries=retries,
            delay=delay,
        )
        payload = result.get("payload") if result["ok"] else None
        rows = payload.get("markets", []) if isinstance(payload, dict) else []
        evidence.append(
            {
                "endpoint": path,
                "url": result["url"],
                "status_code": result["status_code"],
                "ok": result["ok"],
                "error": result["error"],
                "market_count": len(rows) if isinstance(rows, list) else None,
                "response_sha256": object_sha256(payload) if payload is not None else None,
            }
        )
        if not isinstance(rows, list):
            continue
        for market in rows:
            if not isinstance(market, dict):
                raise ValueError(f"malformed market enumeration for {expected_event}")
            ticker = str(market.get("ticker") or "")
            if not ticker:
                raise ValueError(f"enumerated market missing ticker for {expected_event}")
            previous = observed.get(ticker)
            if previous is not None and object_sha256(contract_identity(previous[0])) != object_sha256(contract_identity(market)):
                raise ValueError(f"conflicting contract definition across endpoints for {ticker}")
            observed[ticker] = (market, path)
    try:
        markets = validate_six_contract_ladder([item[0] for item in observed.values()], expected_event)
    except ValueError as exc:
        raise EventEnumerationError(str(exc), evidence) from exc
    return markets, evidence


def local_window(event_date: str, station: str, start_local: str | None, minutes: int | None) -> tuple[int, int]:
    tz = ZoneInfo(STATION_TZ[station])
    day = date.fromisoformat(event_date)
    if start_local is None:
        start = datetime.combine(day, wall_time(0, 0), tzinfo=tz)
        end = datetime.combine(day, wall_time(23, 59), tzinfo=tz)
    else:
        parsed = wall_time.fromisoformat(start_local)
        start = datetime.combine(day, parsed, tzinfo=tz)
        if minutes is None or minutes <= 0:
            raise ValueError("positive --window-minutes required with --window-start-local")
        end = start + timedelta(minutes=minutes - 1)
    return int(start.astimezone(timezone.utc).timestamp()), int(end.astimezone(timezone.utc).timestamp())


def chunk_ranges(start_ts: int, end_ts: int, chunk_minutes: int) -> list[tuple[int, int]]:
    if chunk_minutes <= 0:
        raise ValueError("chunk_minutes must be positive")
    step = chunk_minutes * 60
    out: list[tuple[int, int]] = []
    current = start_ts
    while current <= end_ts:
        chunk_end = min(end_ts, current + step - 60)
        out.append((current, chunk_end))
        current = chunk_end + 60
    return out


def raw_store(root: Path, payload: Any) -> tuple[Path, str]:
    digest = object_sha256(payload)
    path = root / "raw" / "sha256" / f"{digest}.json"
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_suffix(".json.tmp")
        temporary.write_bytes(canonical_json_bytes(payload))
        temporary.replace(path)
    return path, digest


def candle_paths(series: str, ticker: str) -> list[str]:
    return [
        f"/historical/markets/{ticker}/candlesticks",
        f"/series/{series}/markets/{ticker}/candlesticks",
        f"/markets/{ticker}/candlesticks",
    ]


def collect_chunk(
    session: requests.Session,
    series: str,
    ticker: str,
    start_ts: int,
    end_ts: int,
    *,
    timeout: float,
    retries: int,
    delay: float,
) -> dict[str, Any]:
    attempts: list[dict[str, Any]] = []
    params = {"period_interval": 1, "start_ts": start_ts, "end_ts": end_ts}
    for path in candle_paths(series, ticker):
        result = request_json(
            session,
            path,
            params,
            timeout=timeout,
            retries=retries,
            delay=delay,
        )
        payload = result.get("payload") if result["ok"] else None
        rows = payload.get("candlesticks", []) if isinstance(payload, dict) else []
        attempts.append(
            {
                "endpoint": path,
                "url": result["url"],
                "status_code": result["status_code"],
                "ok": result["ok"],
                "error": result["error"],
                "candle_count": len(rows) if isinstance(rows, list) else None,
            }
        )
        if not result["ok"] or not isinstance(rows, list):
            continue
        seen: dict[int, str] = {}
        for row in rows:
            if not isinstance(row, dict) or row.get("end_period_ts") is None:
                raise ValueError(f"malformed candle from {path} for {ticker}")
            ts = int(row["end_period_ts"])
            digest = object_sha256(row)
            previous = seen.get(ts)
            if previous is not None and previous != digest:
                raise ValueError(f"conflicting duplicate candle at {ticker} {ts}")
            seen[ts] = digest
        return {
            "status": "ok" if rows else "ok_empty",
            "endpoint": path,
            "url": result["url"],
            "payload": payload,
            "candle_count": len(rows),
            "attempts": attempts,
        }
    return {
        "status": "unobtainable_from_tested_endpoints",
        "endpoint": "",
        "url": "",
        "payload": None,
        "candle_count": 0,
        "attempts": attempts,
    }


def collect_target(
    session: requests.Session,
    series: str,
    event_date: str,
    output_dir: Path,
    *,
    start_local: str | None,
    window_minutes: int | None,
    chunk_minutes: int,
    timeout: float,
    retries: int,
    delay: float,
) -> dict[str, Any]:
    station = SERIES_STATION[series]
    expected_event = event_ticker(series, event_date)
    markets, enumeration = enumerate_event(
        session,
        series,
        event_date,
        timeout=timeout,
        retries=retries,
        delay=delay,
    )
    start_ts, end_ts = local_window(event_date, station, start_local, window_minutes)
    ledger_path = output_dir / "ledger.jsonl"
    completed = {
        (r.get("series_ticker"), r.get("event_date"), r.get("market_ticker"), r.get("start_ts"), r.get("end_ts")): r
        for r in read_jsonl(ledger_path)
        if r.get("status") in {"ok", "ok_empty"}
    }
    market_summaries: list[dict[str, Any]] = []
    for market in markets:
        ticker = str(market["ticker"])
        contract_path, contract_hash = raw_store(output_dir, {"market": market})
        chunks: list[dict[str, Any]] = []
        for chunk_start, chunk_end in chunk_ranges(start_ts, end_ts, chunk_minutes):
            key = (series, event_date, ticker, chunk_start, chunk_end)
            if key in completed:
                previous = completed[key]
                chunks.append(
                    {
                        "start_ts": chunk_start,
                        "end_ts": chunk_end,
                        "status": previous["status"],
                        "endpoint": previous.get("endpoint", ""),
                        "candle_count": previous.get("candle_count"),
                        "raw_response_sha256": previous.get("raw_response_sha256"),
                        "resumed": True,
                    }
                )
                continue
            fetched = collect_chunk(
                session,
                series,
                ticker,
                chunk_start,
                chunk_end,
                timeout=timeout,
                retries=retries,
                delay=delay,
            )
            raw_path = None
            raw_hash = None
            if fetched["payload"] is not None:
                raw_path, raw_hash = raw_store(output_dir, fetched["payload"])
            record = {
                "schema_version": SCHEMA_VERSION,
                "retrieved_at_utc": utc_now(),
                "station": station,
                "series_ticker": series,
                "event_date": event_date,
                "event_ticker": expected_event,
                "market_ticker": ticker,
                "contract_identity_sha256": contract_hash,
                "contract_raw_path": str(contract_path),
                "start_ts": chunk_start,
                "end_ts": chunk_end,
                "status": fetched["status"],
                "endpoint": fetched["endpoint"],
                "url": fetched["url"],
                "candle_count": fetched["candle_count"],
                "raw_response_sha256": raw_hash,
                "raw_response_path": str(raw_path) if raw_path else None,
                "attempts": fetched["attempts"],
            }
            append_jsonl(ledger_path, record)
            chunks.append({k: record[k] for k in ("start_ts", "end_ts", "status", "endpoint", "candle_count", "raw_response_sha256")})
            if delay:
                time.sleep(delay)
        market_summaries.append(
            {
                "market_ticker": ticker,
                "strike_type": market.get("strike_type"),
                "floor_strike": market.get("floor_strike"),
                "cap_strike": market.get("cap_strike"),
                "contract_identity_sha256": contract_hash,
                "chunks": chunks,
            }
        )
    return {
        "station": station,
        "series_ticker": series,
        "event_date": event_date,
        "event_ticker": expected_event,
        "enumeration": enumeration,
        "window_start_ts": start_ts,
        "window_end_ts": end_ts,
        "market_count": len(markets),
        "markets": market_summaries,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--target", action="append", required=True, help="SERIES:YYYY-MM-DD; repeatable")
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--receipt", type=Path)
    parser.add_argument("--window-start-local", help="HH:MM; omit for the full local event day")
    parser.add_argument("--window-minutes", type=int)
    parser.add_argument("--chunk-minutes", type=int, default=240)
    parser.add_argument("--timeout", type=float, default=30.0)
    parser.add_argument("--retries", type=int, default=3)
    parser.add_argument("--delay", type=float, default=0.05)
    args = parser.parse_args()

    targets = [parse_target(text) for text in args.target]
    args.output_dir.mkdir(parents=True, exist_ok=True)
    session = requests.Session()
    cutoff = request_json(
        session,
        "/historical/cutoff",
        None,
        timeout=args.timeout,
        retries=args.retries,
        delay=args.delay,
    )
    results: list[dict[str, Any]] = []
    for series, event_date in targets:
        try:
            result = collect_target(
                session,
                series,
                event_date,
                args.output_dir,
                start_local=args.window_start_local,
                window_minutes=args.window_minutes,
                chunk_minutes=args.chunk_minutes,
                timeout=args.timeout,
                retries=args.retries,
                delay=args.delay,
            )
            result["target_status"] = "ok"
        except EventEnumerationError as exc:
            conclusive = bool(exc.evidence) and all(item.get("ok") for item in exc.evidence)
            result = {
                "station": SERIES_STATION[series],
                "series_ticker": series,
                "event_date": event_date,
                "event_ticker": event_ticker(series, event_date),
                "target_status": (
                    "fail_closed_event_not_coherently_enumerable"
                    if conclusive
                    else "fail_closed_enumeration_inconclusive_api_error"
                ),
                "error": str(exc),
                "enumeration": exc.evidence,
            }
        results.append(result)
    receipt = {
        "schema_version": SCHEMA_VERSION,
        "collector": str(Path(__file__).resolve()),
        "collector_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        "run_at_utc": utc_now(),
        "claim_scope": "bounded_public_read_only_smoke_or_gap_collection_no_orders_no_model_scoring",
        "historical_cutoff_request": {
            "status_code": cutoff["status_code"],
            "url": cutoff["url"],
            "ok": cutoff["ok"],
            "error": cutoff["error"],
            "payload": cutoff["payload"],
            "response_sha256": object_sha256(cutoff["payload"]) if cutoff["payload"] is not None else None,
        },
        "targets": results,
    }
    if args.receipt:
        stable_json(args.receipt, receipt)
    print(json.dumps(receipt, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
