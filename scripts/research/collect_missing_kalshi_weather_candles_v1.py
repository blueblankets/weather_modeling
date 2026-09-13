"""Resumable collector for demonstrably missing Kalshi weather-market candles.

This collector is intentionally gap-only: callers must name the series/date
targets to recover. It stores raw API responses content-addressed, records the
endpoint and response hash for every accepted chunk, and never substitutes a
nearby or future candle for an absent minute.
"""

from __future__ import annotations

import argparse
import concurrent.futures
import hashlib
import json
import math
import os
import re
import sys
import threading
import time
from collections import Counter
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
SCHEMA_VERSION = 2
TRANSIENT_HTTP = {429, 500, 502, 503, 504}
TERMINAL_TARGET_STATUSES = {
    "accepted",
    "genuine_no_market",
    "ticker_or_series_mapping_failure",
    "market_exists_candles_unavailable",
    "candles_exist_settlement_unresolved",
    "malformed_or_conflicting_result_state",
    "evidence_backed_permanent_api_failure",
    "existing_source_api_conflict",
}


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
        if delay and attempt + 1 < retries:
            base = max(delay, 0.25)
            backoff = min(8.0, base * (2 ** attempt))
            if last_status == 429:
                try:
                    retry_after = float(response.headers.get("Retry-After", "0"))
                except (TypeError, ValueError, UnboundLocalError):
                    retry_after = 0.0
                backoff = max(backoff, min(30.0, retry_after))
            time.sleep(backoff)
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
        temporary = path.with_name(
            f"{path.name}.{os.getpid()}.{threading.get_ident()}.tmp"
        )
        temporary.write_bytes(canonical_json_bytes(payload))
        if path.exists():
            temporary.unlink(missing_ok=True)
        else:
            temporary.replace(path)
    return path, digest


def cutoff_date_from_payload(payload: Any) -> date:
    if not isinstance(payload, dict):
        raise ValueError("historical cutoff payload is not an object")
    value = payload.get("market_settled_ts")
    if not value:
        raise ValueError("historical cutoff missing market_settled_ts")
    return datetime.fromisoformat(str(value).replace("Z", "+00:00")).date()


def canonical_market_endpoint(event_date: str, cutoff_date: date) -> str:
    return "/historical/markets" if date.fromisoformat(event_date) < cutoff_date else "/markets"


def canonical_candle_endpoint(series: str, ticker: str, event_date: str, cutoff_date: date) -> str:
    if date.fromisoformat(event_date) < cutoff_date:
        return f"/historical/markets/{ticker}/candlesticks"
    return f"/series/{series}/markets/{ticker}/candlesticks"


def settlement_summary(markets: list[dict[str, Any]]) -> dict[str, Any]:
    statuses = sorted({str(m.get("status") or "") for m in markets})
    results = [str(m.get("result") or "") for m in markets]
    expiration_values = sorted({str(m.get("expiration_value") or "") for m in markets})
    settlement_ts = sorted({str(m.get("settlement_ts") or "") for m in markets})
    numeric_expirations: list[float] = []
    numeric_parse_error = False
    for value in expiration_values:
        if value == "":
            continue
        try:
            number = float(value)
        except ValueError:
            numeric_parse_error = True
            continue
        if not math.isfinite(number):
            numeric_parse_error = True
            continue
        numeric_expirations.append(number)
    malformed = (
        any(result not in {"yes", "no", ""} for result in results)
        or (all(result in {"yes", "no"} for result in results) and results.count("yes") != 1)
        or numeric_parse_error
        or len(numeric_expirations) > 1
    )
    bracket_consistency: list[dict[str, Any]] = []
    if not malformed and len(numeric_expirations) == 1 and all(result in {"yes", "no"} for result in results):
        value = numeric_expirations[0]
        for market in markets:
            kind = str(market.get("strike_type") or "")
            floor = market.get("floor_strike")
            cap = market.get("cap_strike")
            expected_yes = (
                (kind == "less" and cap is not None and value < float(cap))
                or (kind == "between" and floor is not None and cap is not None and float(floor) <= value <= float(cap))
                or (kind == "greater" and floor is not None and value > float(floor))
            )
            actual_yes = str(market.get("result") or "") == "yes"
            bracket_consistency.append(
                {
                    "ticker": market.get("ticker"),
                    "expected_result": "yes" if expected_yes else "no",
                    "actual_result": market.get("result"),
                    "matches": expected_yes == actual_yes,
                }
            )
        if any(not item["matches"] for item in bracket_consistency):
            malformed = True
    resolved = (
        not malformed
        and statuses == ["finalized"]
        and len(markets) == 6
        and results.count("yes") == 1
        and results.count("no") == 5
        and len(settlement_ts) == 1
        and settlement_ts[0] != ""
    )
    return {
        "resolved": resolved,
        "malformed": malformed,
        "statuses": statuses,
        "result_counts": dict(sorted(Counter(results).items())),
        "expiration_values": expiration_values,
        "settlement_ts": settlement_ts,
        "bracket_consistency": bracket_consistency,
        "scoring_basis": (
            "authoritative_result_plus_expiration_value"
            if len(numeric_expirations) == 1
            else "authoritative_winning_contract_result"
        ),
    }


def terminal_contracts_as_markets(record: dict[str, Any]) -> list[dict[str, Any]]:
    markets: list[dict[str, Any]] = []
    for contract in record.get("contracts", []):
        if not isinstance(contract, dict):
            continue
        markets.append(
            {
                "ticker": contract.get("market_ticker"),
                "event_ticker": record.get("event_ticker"),
                "strike_type": contract.get("strike_type"),
                "floor_strike": contract.get("floor_strike"),
                "cap_strike": contract.get("cap_strike"),
                "result": contract.get("result"),
                "expiration_value": contract.get("expiration_value"),
                "settlement_ts": contract.get("settlement_ts"),
                "status": contract.get("status"),
            }
        )
    return markets


def repair_terminal_settlement_classifications(output_dir: Path) -> list[dict[str, Any]]:
    """Reclassify stale derived settlement terminals from preserved evidence.

    Raw API objects and candle receipts are immutable.  This only repairs a
    terminal classification when the already-preserved six contract records
    now satisfy the current, stricter settlement classifier.  In particular,
    historical Kalshi responses may place ``expiration_value`` only on the
    winning market while leaving the five losing markets blank.
    """
    repaired: list[dict[str, Any]] = []
    for path in sorted((output_dir / "terminal").glob("KXHIGH*/*.json")):
        record = json.loads(path.read_text(encoding="utf-8"))
        old_status = str(record.get("terminal_status") or "")
        if old_status not in {
            "malformed_or_conflicting_result_state",
            "candles_exist_settlement_unresolved",
        }:
            continue
        markets = terminal_contracts_as_markets(record)
        if len(markets) != 6:
            continue
        settlement = settlement_summary(markets)
        if not settlement["resolved"]:
            continue
        updated = dict(record)
        updated["terminal_status"] = "accepted"
        updated["settlement"] = settlement
        updated["reclassified_at_utc"] = utc_now()
        history = list(updated.get("classification_history", []))
        history.append(
            {
                "from": old_status,
                "to": "accepted",
                "reason": "recomputed_from_preserved_contract_evidence",
            }
        )
        updated["classification_history"] = history
        stable_json(path, updated)
        repaired.append(
            {
                "series_ticker": updated.get("series_ticker"),
                "event_date": updated.get("event_date"),
                "from": old_status,
                "to": "accepted",
            }
        )
    return repaired


def full_enumeration(
    session: requests.Session,
    series: str,
    event_date: str,
    cutoff_date: date,
    output_dir: Path,
    *,
    timeout: float,
    retries: int,
    delay: float,
) -> dict[str, Any]:
    expected_event = event_ticker(series, event_date)
    endpoint = canonical_market_endpoint(event_date, cutoff_date)
    result = request_json(
        session,
        endpoint,
        {"event_ticker": expected_event, "limit": 1000},
        timeout=timeout,
        retries=retries,
        delay=delay,
    )
    raw_path = None
    raw_hash = None
    rows: list[dict[str, Any]] = []
    if result["payload"] is not None:
        raw_path, raw_hash = raw_store(output_dir, result["payload"])
        payload_rows = result["payload"].get("markets", []) if isinstance(result["payload"], dict) else []
        if isinstance(payload_rows, list):
            rows = payload_rows
    receipt = {
        "retrieved_at_utc": utc_now(),
        "endpoint": endpoint,
        "url": result["url"],
        "status_code": result["status_code"],
        "ok": result["ok"],
        "error": result["error"],
        "market_count": len(rows) if result["ok"] else None,
        "raw_response_sha256": raw_hash,
        "raw_response_path": str(raw_path) if raw_path else None,
    }
    if not result["ok"]:
        retryable = result["status_code"] is None or result["status_code"] in TRANSIENT_HTTP
        return {"status": "retryable_api_failure" if retryable else "evidence_backed_permanent_api_failure", "markets": [], "receipt": receipt}
    if not rows:
        return {"status": "genuine_no_market", "markets": [], "receipt": receipt}
    try:
        markets = validate_six_contract_ladder(rows, expected_event)
    except ValueError as exc:
        return {"status": "ticker_or_series_mapping_failure", "markets": rows, "receipt": receipt, "error": str(exc)}
    return {"status": "ok", "markets": markets, "receipt": receipt}


def bulk_market_index_path(output_dir: Path, endpoint: str, series: str) -> Path:
    if endpoint not in {"/historical/markets", "/markets"}:
        raise ValueError(f"unsupported bulk market endpoint: {endpoint}")
    tier = "historical" if endpoint == "/historical/markets" else "current"
    return output_dir / "bulk_market_indexes" / tier / f"{series}.json"


def fetch_series_market_index(
    session: requests.Session,
    series: str,
    endpoint: str,
    output_dir: Path,
    *,
    timeout: float,
    retries: int,
    delay: float,
) -> dict[str, Any]:
    """Fetch a complete series market listing once and cache it durably.

    The historical market list supports ``series_ticker`` plus cursor
    pagination.  Using that authoritative listing avoids one market-list
    request per station-date while preserving the exact raw API pages and
    hashes used to prove both market presence and genuine absence.
    """
    cache_path = bulk_market_index_path(output_dir, endpoint, series)
    if cache_path.exists():
        cached = json.loads(cache_path.read_text(encoding="utf-8"))
        if (
            cached.get("schema_version") == SCHEMA_VERSION
            and cached.get("complete") is True
            and cached.get("endpoint") == endpoint
            and cached.get("series_ticker") == series
            and isinstance(cached.get("events"), dict)
            and isinstance(cached.get("pages"), list)
        ):
            return {**cached, "cache_path": str(cache_path), "resumed": True}

    pages: list[dict[str, Any]] = []
    events: dict[str, list[dict[str, Any]]] = {}
    cursor = ""
    seen_cursors: set[str] = set()
    page_number = 0
    while True:
        params: dict[str, Any] = {"series_ticker": series, "limit": 1000}
        if cursor:
            params["cursor"] = cursor
        result = request_json(
            session,
            endpoint,
            params,
            timeout=timeout,
            retries=retries,
            delay=delay,
        )
        if not result["ok"]:
            raise RuntimeError(
                f"bulk enumeration failed for {series} {endpoint}: "
                f"status={result['status_code']} error={result['error']}"
            )
        payload = result.get("payload")
        if not isinstance(payload, dict) or not isinstance(payload.get("markets"), list):
            raise ValueError(f"malformed bulk market page for {series} {endpoint}")
        raw_path, raw_hash = raw_store(output_dir, payload)
        rows = payload["markets"]
        page_number += 1
        pages.append(
            {
                "page_number": page_number,
                "url": result["url"],
                "status_code": result["status_code"],
                "market_count": len(rows),
                "raw_response_sha256": raw_hash,
                "raw_response_path": str(raw_path),
                "request_cursor": cursor,
                "next_cursor": str(payload.get("cursor") or ""),
            }
        )
        for market in rows:
            if not isinstance(market, dict):
                raise ValueError(f"non-object market in bulk page for {series} {endpoint}")
            observed_event = str(market.get("event_ticker") or "")
            ticker = str(market.get("ticker") or "")
            if not observed_event or not ticker:
                raise ValueError(f"market missing event/ticker in bulk page for {series} {endpoint}")
            allowed_event_prefixes = {series}
            if series.startswith("KX"):
                allowed_event_prefixes.add(series[2:])
            observed_prefix = observed_event.split("-", 1)[0]
            if observed_prefix not in allowed_event_prefixes:
                raise ValueError(
                    f"series filter returned wrong event {observed_event} for {series} {endpoint}"
                )
            events.setdefault(observed_event, []).append(
                {"market": market, "source_page_sha256": raw_hash}
            )
        next_cursor = str(payload.get("cursor") or "")
        if not next_cursor:
            break
        if next_cursor in seen_cursors:
            raise ValueError(f"cursor cycle for {series} {endpoint}: {next_cursor}")
        seen_cursors.add(next_cursor)
        cursor = next_cursor
        if delay:
            time.sleep(delay)

    cache = {
        "schema_version": SCHEMA_VERSION,
        "complete": True,
        "retrieved_at_utc": utc_now(),
        "series_ticker": series,
        "endpoint": endpoint,
        "page_count": len(pages),
        "market_count": sum(int(page["market_count"]) for page in pages),
        "pages": pages,
        "events": events,
    }
    stable_json(cache_path, cache)
    return {**cache, "cache_path": str(cache_path), "resumed": False}


def full_enumeration_from_series_index(
    series: str,
    event_date: str,
    cutoff_date: date,
    index: dict[str, Any],
) -> dict[str, Any]:
    expected_event = event_ticker(series, event_date)
    endpoint = canonical_market_endpoint(event_date, cutoff_date)
    if index.get("complete") is not True:
        raise ValueError(f"incomplete series market index for {series} {endpoint}")
    if index.get("series_ticker") != series or index.get("endpoint") != endpoint:
        raise ValueError(f"wrong series market index for {series} {endpoint}")
    events = index.get("events")
    if not isinstance(events, dict):
        raise ValueError(f"malformed series market index for {series} {endpoint}")
    entries = events.get(expected_event, [])
    if not isinstance(entries, list):
        raise ValueError(f"malformed event entry for {expected_event}")
    rows: list[dict[str, Any]] = []
    source_hashes: set[str] = set()
    for entry in entries:
        if not isinstance(entry, dict) or not isinstance(entry.get("market"), dict):
            raise ValueError(f"malformed indexed market for {expected_event}")
        rows.append(entry["market"])
        source_hash = str(entry.get("source_page_sha256") or "")
        if source_hash:
            source_hashes.add(source_hash)
    # Proving absence requires the complete page set, not an empty subset.
    if not rows:
        for page in index.get("pages", []):
            if isinstance(page, dict) and page.get("raw_response_sha256"):
                source_hashes.add(str(page["raw_response_sha256"]))
    hashes = sorted(source_hashes)
    receipt = {
        "retrieved_at_utc": index.get("retrieved_at_utc"),
        "endpoint": endpoint,
        "url": "",
        "status_code": 200,
        "ok": True,
        "error": "",
        "market_count": len(rows),
        "enumeration_mode": "series_cursor_pages",
        "bulk_market_index_path": index.get("cache_path"),
        "source_page_sha256s": hashes,
        "enumeration_evidence_sha256": object_sha256(
            {
                "endpoint": endpoint,
                "series_ticker": series,
                "event_ticker": expected_event,
                "source_page_sha256s": hashes,
            }
        ),
        "raw_response_sha256": hashes[0] if len(hashes) == 1 else None,
    }
    if not rows:
        return {"status": "genuine_no_market", "markets": [], "receipt": receipt}
    try:
        markets = validate_six_contract_ladder(rows, expected_event)
    except ValueError as exc:
        return {
            "status": "ticker_or_series_mapping_failure",
            "markets": rows,
            "receipt": receipt,
            "error": str(exc),
        }
    return {"status": "ok", "markets": markets, "receipt": receipt}


def full_chunk_receipt_path(
    output_dir: Path,
    series: str,
    event_date: str,
    ticker: str,
    start_ts: int,
    end_ts: int,
) -> Path:
    safe_ticker = re.sub(r"[^A-Za-z0-9_.-]+", "_", ticker)
    return output_dir / "chunk_receipts" / series / event_date / safe_ticker / f"{start_ts}-{end_ts}.json"


def collect_canonical_chunk(
    session: requests.Session,
    series: str,
    event_date: str,
    ticker: str,
    cutoff_date: date,
    output_dir: Path,
    start_ts: int,
    end_ts: int,
    *,
    timeout: float,
    retries: int,
    delay: float,
) -> dict[str, Any]:
    receipt_path = full_chunk_receipt_path(output_dir, series, event_date, ticker, start_ts, end_ts)
    if receipt_path.exists():
        previous = json.loads(receipt_path.read_text(encoding="utf-8"))
        if previous.get("status") in {"ok", "ok_empty"}:
            return {**previous, "resumed": True}

    endpoint = canonical_candle_endpoint(series, ticker, event_date, cutoff_date)
    params = {"period_interval": 1, "start_ts": start_ts, "end_ts": end_ts}
    result = request_json(
        session,
        endpoint,
        params,
        timeout=timeout,
        retries=retries,
        delay=delay,
    )
    raw_path = None
    raw_hash = None
    rows: list[dict[str, Any]] | None = None
    if result["payload"] is not None:
        raw_path, raw_hash = raw_store(output_dir, result["payload"])
        payload_rows = result["payload"].get("candlesticks", []) if isinstance(result["payload"], dict) else None
        rows = payload_rows if isinstance(payload_rows, list) else None
    if result["ok"] and rows is not None:
        seen: dict[int, str] = {}
        for row in rows:
            if not isinstance(row, dict) or row.get("end_period_ts") is None:
                raise ValueError(f"malformed candle from {endpoint} for {ticker}")
            ts = int(row["end_period_ts"])
            digest = object_sha256(row)
            previous = seen.get(ts)
            if previous is not None and previous != digest:
                raise ValueError(f"conflicting duplicate candle at {ticker} {ts}")
            seen[ts] = digest
        status = "ok" if rows else "ok_empty"
    else:
        status = "retryable_api_failure" if result["status_code"] is None or result["status_code"] in TRANSIENT_HTTP else "permanent_api_failure"
    receipt = {
        "schema_version": SCHEMA_VERSION,
        "retrieved_at_utc": utc_now(),
        "series_ticker": series,
        "event_date": event_date,
        "market_ticker": ticker,
        "start_ts": start_ts,
        "end_ts": end_ts,
        "status": status,
        "endpoint": endpoint,
        "url": result["url"],
        "status_code": result["status_code"],
        "error": result["error"],
        "candle_count": len(rows) if rows is not None else 0,
        "raw_response_sha256": raw_hash,
        "raw_response_path": str(raw_path) if raw_path else None,
        "resumed": False,
    }
    if status in {"ok", "ok_empty", "permanent_api_failure"}:
        stable_json(receipt_path, receipt)
    return receipt


def current_event_chunk_receipt_path(
    output_dir: Path,
    series: str,
    event_date: str,
    start_ts: int,
    end_ts: int,
) -> Path:
    return output_dir / "event_chunk_receipts" / series / event_date / f"{start_ts}-{end_ts}.json"


def collect_current_event_candles(
    session: requests.Session,
    series: str,
    event_date: str,
    market_tickers: list[str],
    output_dir: Path,
    start_ts: int,
    end_ts: int,
    *,
    timeout: float,
    retries: int,
    delay: float,
) -> dict[str, Any]:
    """Collect current-era candles for all six event contracts together.

    Kalshi's event-candlestick endpoint returns parallel ``market_tickers`` and
    ``market_candlesticks`` arrays.  Responses are preserved byte-for-byte via
    the content-addressed JSON store; each per-contract chunk points at that
    same raw response hash so downstream materialization can independently
    select only its ticker's candle array.
    """
    expected = sorted(str(ticker) for ticker in market_tickers)
    if len(expected) != 6 or len(set(expected)) != 6:
        raise ValueError(f"expected six unique event market tickers for {series} {event_date}")
    receipt_path = current_event_chunk_receipt_path(output_dir, series, event_date, start_ts, end_ts)
    if receipt_path.exists():
        previous = json.loads(receipt_path.read_text(encoding="utf-8"))
        if previous.get("status") == "ok" and sorted(previous.get("market_tickers", [])) == expected:
            return {**previous, "resumed": True}

    endpoint = f"/series/{series}/events/{event_ticker(series, event_date)}/candlesticks"
    page_start = start_ts
    page_number = 0
    pages: list[dict[str, Any]] = []
    contract_chunks: dict[str, list[dict[str, Any]]] = {ticker: [] for ticker in expected}
    while page_start <= end_ts:
        params = {"period_interval": 1, "start_ts": page_start, "end_ts": end_ts}
        result = request_json(
            session,
            endpoint,
            params,
            timeout=timeout,
            retries=retries,
            delay=delay,
        )
        if not result["ok"]:
            status = (
                "retryable_api_failure"
                if result["status_code"] is None or result["status_code"] in TRANSIENT_HTTP
                else "permanent_api_failure"
            )
            return {
                "schema_version": SCHEMA_VERSION,
                "status": status,
                "series_ticker": series,
                "event_date": event_date,
                "event_ticker": event_ticker(series, event_date),
                "endpoint": endpoint,
                "status_code": result["status_code"],
                "error": result["error"],
                "start_ts": start_ts,
                "end_ts": end_ts,
                "pages": pages,
                "market_tickers": expected,
                "contract_chunks": contract_chunks,
                "resumed": False,
            }
        payload = result.get("payload")
        if not isinstance(payload, dict):
            raise ValueError(f"event candlestick payload is not an object for {series} {event_date}")
        response_tickers = payload.get("market_tickers")
        response_candles = payload.get("market_candlesticks")
        if not isinstance(response_tickers, list) or not isinstance(response_candles, list):
            raise ValueError(f"malformed event candlestick arrays for {series} {event_date}")
        if len(response_tickers) != len(response_candles):
            raise ValueError(f"event candlestick ticker/array length mismatch for {series} {event_date}")
        normalized_tickers = [str(ticker) for ticker in response_tickers]
        if sorted(normalized_tickers) != expected or len(set(normalized_tickers)) != 6:
            raise ValueError(
                f"event candlestick market identity mismatch for {series} {event_date}: "
                f"expected={expected} got={sorted(normalized_tickers)}"
            )
        raw_path, raw_hash = raw_store(output_dir, payload)
        page_number += 1
        page_counts: dict[str, int] = {}
        for ticker, rows in zip(normalized_tickers, response_candles):
            if not isinstance(rows, list):
                raise ValueError(f"non-list event candle array for {ticker}")
            seen: dict[int, str] = {}
            for row in rows:
                if not isinstance(row, dict) or row.get("end_period_ts") is None:
                    raise ValueError(f"malformed event candle for {ticker}")
                ts = int(row["end_period_ts"])
                if ts < page_start or ts > end_ts:
                    raise ValueError(
                        f"event candle outside requested range for {ticker}: {ts} not in [{page_start}, {end_ts}]"
                    )
                digest = object_sha256(row)
                previous = seen.get(ts)
                if previous is not None and previous != digest:
                    raise ValueError(f"conflicting duplicate event candle at {ticker} {ts}")
                seen[ts] = digest
            page_counts[ticker] = len(rows)
            contract_chunks[ticker].append(
                {
                    "schema_version": SCHEMA_VERSION,
                    "retrieved_at_utc": utc_now(),
                    "series_ticker": series,
                    "event_date": event_date,
                    "market_ticker": ticker,
                    "start_ts": page_start,
                    "end_ts": end_ts,
                    "status": "ok" if rows else "ok_empty",
                    "endpoint": endpoint,
                    "url": result["url"],
                    "status_code": result["status_code"],
                    "error": "",
                    "candle_count": len(rows),
                    "raw_response_sha256": raw_hash,
                    "raw_response_path": str(raw_path),
                    "raw_payload_format": "event_market_candlesticks_parallel_arrays",
                    "event_page_number": page_number,
                    "resumed": False,
                }
            )
        adjusted = payload.get("adjusted_end_ts")
        pages.append(
            {
                "page_number": page_number,
                "request_start_ts": page_start,
                "request_end_ts": end_ts,
                "adjusted_end_ts": adjusted,
                "raw_response_sha256": raw_hash,
                "raw_response_path": str(raw_path),
                "candle_counts": page_counts,
            }
        )
        if adjusted in {None, ""}:
            break
        try:
            adjusted_ts = int(adjusted)
        except (TypeError, ValueError) as exc:
            raise ValueError(f"invalid adjusted_end_ts for {series} {event_date}: {adjusted!r}") from exc
        if adjusted_ts >= end_ts:
            break
        if adjusted_ts <= page_start:
            raise ValueError(
                f"non-progressing adjusted_end_ts for {series} {event_date}: {adjusted_ts} <= {page_start}"
            )
        # Kalshi documents adjusted_end_ts as the next request's start_ts.
        # Any boundary duplicate is harmless and is independently de-duplicated
        # by exact candle identity during materialization.
        page_start = adjusted_ts
        if delay:
            time.sleep(delay)

    receipt = {
        "schema_version": SCHEMA_VERSION,
        "retrieved_at_utc": utc_now(),
        "status": "ok",
        "series_ticker": series,
        "event_date": event_date,
        "event_ticker": event_ticker(series, event_date),
        "endpoint": endpoint,
        "start_ts": start_ts,
        "end_ts": end_ts,
        "market_tickers": expected,
        "pages": pages,
        "contract_chunks": contract_chunks,
        "resumed": False,
    }
    stable_json(receipt_path, receipt)
    return receipt


def load_existing_archive_index(coverage_csv: Path, source_inventory_json: Path) -> tuple[set[tuple[str, str]], dict[str, dict[str, Any]]]:
    existing: set[tuple[str, str]] = set()
    if coverage_csv.exists():
        import csv

        with coverage_csv.open("r", encoding="utf-8", newline="") as handle:
            for row in csv.DictReader(handle):
                if str(row.get("six_contract_complete", "")).lower() == "true":
                    existing.add((str(row["series_ticker"]), str(row["event_date"])))
    identities: dict[str, dict[str, Any]] = {}
    if source_inventory_json.exists():
        inventory = json.loads(source_inventory_json.read_text(encoding="utf-8"))
        for item in inventory.get("sources", {}).get("legacy_gce_extracted", {}).get("files", []):
            name = str(item.get("name") or "")
            match = re.match(r"(KXHIGH[A-Z]+)_1min_2026\.csv$", name)
            if match:
                identities[match.group(1)] = {
                    "name": name,
                    "bytes": item.get("bytes"),
                    "sha256": item.get("sha256"),
                }
    return existing, identities


def terminal_record_path(output_dir: Path, series: str, event_date: str) -> Path:
    return output_dir / "terminal" / series / f"{event_date}.json"


def load_terminal_record(output_dir: Path, series: str, event_date: str) -> dict[str, Any] | None:
    path = terminal_record_path(output_dir, series, event_date)
    if not path.exists():
        return None
    try:
        record = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return None
    return record if record.get("terminal_status") in TERMINAL_TARGET_STATUSES else None


def collect_full_target(
    series: str,
    event_date: str,
    cutoff_date: date,
    output_dir: Path,
    existing_archive_dates: set[tuple[str, str]],
    existing_source_identities: dict[str, dict[str, Any]],
    bulk_market_index: dict[str, Any] | None = None,
    *,
    chunk_minutes: int,
    timeout: float,
    retries: int,
    delay: float,
) -> dict[str, Any]:
    previous_terminal = load_terminal_record(output_dir, series, event_date)
    if previous_terminal is not None:
        return {**previous_terminal, "resumed_terminal": True}

    station = SERIES_STATION[series]
    session = requests.Session()
    if bulk_market_index is None:
        enumeration = full_enumeration(
            session,
            series,
            event_date,
            cutoff_date,
            output_dir,
            timeout=timeout,
            retries=retries,
            delay=delay,
        )
    else:
        enumeration = full_enumeration_from_series_index(
            series,
            event_date,
            cutoff_date,
            bulk_market_index,
        )
    existing = (series, event_date) in existing_archive_dates
    base = {
        "schema_version": SCHEMA_VERSION,
        "classified_at_utc": utc_now(),
        "station": station,
        "series_ticker": series,
        "event_date": event_date,
        "event_ticker": event_ticker(series, event_date),
        "historical_cutoff_date": cutoff_date.isoformat(),
        "enumeration": enumeration["receipt"],
        "existing_archive_candles": existing,
        "existing_archive_source": existing_source_identities.get(series) if existing else None,
        "resumed_terminal": False,
    }
    if enumeration["status"] != "ok":
        status = enumeration["status"]
        if status == "genuine_no_market" and existing:
            status = "existing_source_api_conflict"
        record = {**base, "terminal_status": status, "error": enumeration.get("error", ""), "market_count": len(enumeration.get("markets", []))}
        if status in TERMINAL_TARGET_STATUSES:
            stable_json(terminal_record_path(output_dir, series, event_date), record)
        return record

    markets = enumeration["markets"]
    settlement = settlement_summary(markets)
    contract_receipts: list[dict[str, Any]] = []
    for market in markets:
        contract_path, contract_hash = raw_store(output_dir, {"market": market})
        contract_receipts.append(
            {
                "market_ticker": market["ticker"],
                "strike_type": market.get("strike_type"),
                "floor_strike": market.get("floor_strike"),
                "cap_strike": market.get("cap_strike"),
                "result": market.get("result"),
                "expiration_value": market.get("expiration_value"),
                "settlement_ts": market.get("settlement_ts"),
                "status": market.get("status"),
                "contract_identity_sha256": contract_hash,
                "contract_raw_path": str(contract_path),
                "chunks": [],
            }
        )

    candle_failure = None
    if not existing:
        start_ts, end_ts = local_window(event_date, station, None, None)
        use_individual_chunks = date.fromisoformat(event_date) < cutoff_date
        if not use_individual_chunks:
            event_candles = collect_current_event_candles(
                session,
                series,
                event_date,
                [str(contract["market_ticker"]) for contract in contract_receipts],
                output_dir,
                start_ts,
                end_ts,
                timeout=timeout,
                retries=retries,
                delay=delay,
            )
            if event_candles["status"] == "ok":
                chunks_by_ticker = event_candles["contract_chunks"]
                for contract in contract_receipts:
                    ticker = str(contract["market_ticker"])
                    chunks = chunks_by_ticker.get(ticker)
                    if not isinstance(chunks, list):
                        raise ValueError(f"event candle receipt missing contract chunks for {ticker}")
                    contract["chunks"].extend(chunks)
            elif event_candles["status"] == "retryable_api_failure":
                candle_failure = "retryable_api_failure"
            else:
                # A permanent event-endpoint failure does not prove the
                # canonical per-market endpoint is unavailable. Fall back to
                # individual market requests before terminalizing the gap.
                use_individual_chunks = True

        if use_individual_chunks and candle_failure is None:
            for contract in contract_receipts:
                for chunk_start, chunk_end in chunk_ranges(start_ts, end_ts, chunk_minutes):
                    chunk = collect_canonical_chunk(
                        session,
                        series,
                        event_date,
                        str(contract["market_ticker"]),
                        cutoff_date,
                        output_dir,
                        chunk_start,
                        chunk_end,
                        timeout=timeout,
                        retries=retries,
                        delay=delay,
                    )
                    contract["chunks"].append(chunk)
                    if chunk["status"] == "retryable_api_failure":
                        candle_failure = "retryable_api_failure"
                        break
                    if chunk["status"] == "permanent_api_failure":
                        candle_failure = "market_exists_candles_unavailable"
                        break
                if candle_failure:
                    break
    if candle_failure == "retryable_api_failure":
        return {**base, "terminal_status": "retryable_api_failure", "market_count": 6, "settlement": settlement, "contracts": contract_receipts}
    if candle_failure == "market_exists_candles_unavailable":
        status = "market_exists_candles_unavailable"
    elif settlement["malformed"]:
        status = "malformed_or_conflicting_result_state"
    elif not settlement["resolved"]:
        status = "candles_exist_settlement_unresolved"
    else:
        status = "accepted"
    record = {
        **base,
        "terminal_status": status,
        "market_count": 6,
        "settlement": settlement,
        "candle_source": "legacy_gce_20260703" if existing else "kalshi_public_api",
        "contracts": contract_receipts,
    }
    stable_json(terminal_record_path(output_dir, series, event_date), record)
    return record


def target_dates(start_date: str, end_date: str) -> list[str]:
    start = date.fromisoformat(start_date)
    end = date.fromisoformat(end_date)
    if end < start:
        raise ValueError("end date precedes start date")
    out: list[str] = []
    current = start
    while current <= end:
        out.append(current.isoformat())
        current += timedelta(days=1)
    return out


def candidate_is_fully_settled(
    candidate: date,
    cutoff_date: date,
    *,
    timeout: float,
    retries: int,
    delay: float,
) -> bool:
    session = requests.Session()
    event_date = candidate.isoformat()
    for series in sorted(SERIES_STATION):
        endpoint = canonical_market_endpoint(event_date, cutoff_date)
        result = request_json(
            session,
            endpoint,
            {"event_ticker": event_ticker(series, event_date), "limit": 1000},
            timeout=timeout,
            retries=retries,
            delay=delay,
        )
        if not result["ok"]:
            return False
        rows = result["payload"].get("markets", []) if isinstance(result["payload"], dict) else []
        if not isinstance(rows, list):
            return False
        if not rows:
            continue
        try:
            markets = validate_six_contract_ladder(rows, event_ticker(series, event_date))
        except ValueError:
            return False
        if not settlement_summary(markets)["resolved"]:
            return False
    return True


def discover_latest_fully_settled_date(
    cutoff_date: date,
    *,
    timeout: float,
    retries: int,
    delay: float,
) -> date:
    candidate = datetime.now(timezone.utc).date()
    for _ in range(14):
        if candidate_is_fully_settled(candidate, cutoff_date, timeout=timeout, retries=retries, delay=delay):
            return candidate
        candidate -= timedelta(days=1)
    raise RuntimeError("could not establish a fully settled date within the last 14 days")


def rebuild_terminal_ledger(output_dir: Path, start_date: str, end_date: str) -> dict[str, Any]:
    rows: list[dict[str, Any]] = []
    missing: list[dict[str, str]] = []
    for event_date in target_dates(start_date, end_date):
        for series in sorted(SERIES_STATION):
            record = load_terminal_record(output_dir, series, event_date)
            if record is None:
                missing.append({"series_ticker": series, "event_date": event_date})
                continue
            rows.append(record)
    ledger_path = output_dir / "terminal_ledger.jsonl"
    ledger_path.parent.mkdir(parents=True, exist_ok=True)
    with ledger_path.open("w", encoding="utf-8", newline="\n") as handle:
        for row in sorted(rows, key=lambda r: (r["event_date"], r["series_ticker"])):
            handle.write(json.dumps(row, sort_keys=True) + "\n")
    counts = Counter(str(row["terminal_status"]) for row in rows)
    return {
        "terminal_ledger_path": str(ledger_path),
        "terminal_ledger_sha256": hashlib.sha256(ledger_path.read_bytes()).hexdigest(),
        "terminal_rows": len(rows),
        "terminal_status_counts": dict(sorted(counts.items())),
        "missing_or_unexamined": missing,
    }


def run_full_backfill(args: argparse.Namespace) -> int:
    args.output_dir.mkdir(parents=True, exist_ok=True)
    repaired = repair_terminal_settlement_classifications(args.output_dir)
    if repaired:
        print(
            f"reclassified {len(repaired)} terminal settlement records from preserved evidence",
            file=sys.stderr,
            flush=True,
        )
    cutoff_request = request_json(
        requests.Session(),
        "/historical/cutoff",
        None,
        timeout=args.timeout,
        retries=args.retries,
        delay=args.delay,
    )
    if not cutoff_request["ok"]:
        raise RuntimeError(f"historical cutoff unavailable: {cutoff_request['error']}")
    cutoff_payload_path, cutoff_hash = raw_store(args.output_dir, cutoff_request["payload"])
    cutoff_date = cutoff_date_from_payload(cutoff_request["payload"])
    end_date = args.end_date or discover_latest_fully_settled_date(
        cutoff_date,
        timeout=args.timeout,
        retries=args.retries,
        delay=args.delay,
    ).isoformat()
    existing_dates, existing_identities = load_existing_archive_index(
        args.existing_coverage_csv,
        args.existing_source_inventory,
    )
    all_targets = [(series, day) for day in target_dates(args.start_date, end_date) for series in sorted(SERIES_STATION)]
    pending_initial = [(s, d) for s, d in all_targets if load_terminal_record(args.output_dir, s, d) is None]
    required_indexes = sorted(
        {
            (canonical_market_endpoint(event_date, cutoff_date), series)
            for series, event_date in pending_initial
        }
    )
    bulk_indexes: dict[tuple[str, str], dict[str, Any]] = {}
    bulk_session = requests.Session()
    for endpoint, series in required_indexes:
        print(f"bulk market index {endpoint} {series}", file=sys.stderr, flush=True)
        bulk_indexes[(endpoint, series)] = fetch_series_market_index(
            bulk_session,
            series,
            endpoint,
            args.output_dir,
            timeout=args.timeout,
            retries=args.retries,
            delay=args.delay,
        )
    for pass_number in range(1, args.max_passes + 1):
        pending = [(s, d) for s, d in all_targets if load_terminal_record(args.output_dir, s, d) is None]
        if not pending:
            break
        print(f"full-backfill pass {pass_number}: {len(pending)} pending targets", file=sys.stderr, flush=True)
        with concurrent.futures.ThreadPoolExecutor(max_workers=args.workers) as pool:
            futures = {
                pool.submit(
                    collect_full_target,
                    series,
                    event_date,
                    cutoff_date,
                    args.output_dir,
                    existing_dates,
                    existing_identities,
                    bulk_indexes[(canonical_market_endpoint(event_date, cutoff_date), series)],
                    chunk_minutes=args.chunk_minutes,
                    timeout=args.timeout,
                    retries=args.retries,
                    delay=args.delay,
                ): (series, event_date)
                for series, event_date in pending
            }
            completed_count = 0
            for future in concurrent.futures.as_completed(futures):
                series, event_date = futures[future]
                try:
                    result = future.result()
                except Exception as exc:
                    print(f"ERROR {series}:{event_date}: {type(exc).__name__}: {exc}", file=sys.stderr, flush=True)
                    continue
                completed_count += 1
                if completed_count % 100 == 0 or result.get("terminal_status") not in {"accepted", "genuine_no_market"}:
                    print(
                        f"pass {pass_number} progress {completed_count}/{len(pending)} {series}:{event_date} -> {result.get('terminal_status')}",
                        file=sys.stderr,
                        flush=True,
                    )
    ledger = rebuild_terminal_ledger(args.output_dir, args.start_date, end_date)
    manifest = {
        "schema_version": SCHEMA_VERSION,
        "collector": str(Path(__file__).resolve()),
        "collector_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        "run_completed_at_utc": utc_now(),
        "claim_scope": "complete_public_read_only_weather_market_calendar_backfill_no_orders_no_model_scoring",
        "start_date": args.start_date,
        "end_date": end_date,
        "expected_series": sorted(SERIES_STATION),
        "expected_target_count": len(all_targets),
        "historical_cutoff": {
            "payload": cutoff_request["payload"],
            "date": cutoff_date.isoformat(),
            "raw_response_sha256": cutoff_hash,
            "raw_response_path": str(cutoff_payload_path),
        },
        "existing_archive_station_dates": len(existing_dates),
        **ledger,
    }
    stable_json(args.output_dir / "COLLECTION_MANIFEST.json", manifest)
    print(json.dumps(manifest, indent=2, sort_keys=True))
    return 0 if not ledger["missing_or_unexamined"] else 2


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
    parser.add_argument("--target", action="append", help="SERIES:YYYY-MM-DD; repeatable")
    parser.add_argument("--full-backfill", action="store_true", help="enumerate the complete 19-series daily calendar")
    parser.add_argument("--start-date", default="2026-01-01")
    parser.add_argument("--end-date", help="inclusive YYYY-MM-DD; omit in --full-backfill mode to discover latest fully settled date")
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--receipt", type=Path)
    parser.add_argument(
        "--existing-coverage-csv",
        type=Path,
        default=ROOT / "reports/research/kalshi_calendar_coverage_expansion_v1/COVERAGE_BY_STATION_DATE.csv",
    )
    parser.add_argument(
        "--existing-source-inventory",
        type=Path,
        default=ROOT / "reports/research/kalshi_calendar_coverage_expansion_v1/SOURCE_INVENTORY.json",
    )
    parser.add_argument("--window-start-local", help="HH:MM; omit for the full local event day")
    parser.add_argument("--window-minutes", type=int)
    parser.add_argument("--chunk-minutes", type=int, default=1440)
    parser.add_argument("--timeout", type=float, default=30.0)
    parser.add_argument("--retries", type=int, default=5)
    parser.add_argument("--delay", type=float, default=0.1)
    parser.add_argument("--workers", type=int, default=3)
    parser.add_argument("--max-passes", type=int, default=4)
    args = parser.parse_args()

    if args.full_backfill:
        if args.target:
            parser.error("--target and --full-backfill are mutually exclusive")
        if args.window_start_local or args.window_minutes:
            parser.error("bounded windows are not allowed in --full-backfill mode")
        if args.workers <= 0 or args.max_passes <= 0:
            parser.error("--workers and --max-passes must be positive")
        return run_full_backfill(args)
    if not args.target:
        parser.error("provide at least one --target or use --full-backfill")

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
