"""Collect resumable, exact T-24 Kalshi quotes and settlement evidence.

The collector is intentionally generic: a policy JSON supplies a ``stations``
mapping, and each station independently specifies ``series_ticker``,
``holdout_start``, and ``holdout_end``. Both historical and active public
market endpoints are enumerated. For every selected market, the collector
requires one-minute bid/ask candles whose ``end_period_ts`` values equal the
market close time minus 24 hours and that timestamp plus exactly 60 seconds.
Nearby candles are never substituted.

Raw evidence is append-only and retains the complete selected market record and
the two raw candle rows. Canonical evidence, materialized quote/coverage CSVs,
and a hash-bound manifest are rebuilt deterministically after every run. A
successful market record is skipped on later runs with the same policy and
collector hashes, while unsettled, incomplete, and failed records are retried.
Only Kalshi's unauthenticated public Trade API v2 endpoints are used.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import time
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Iterable

import pandas as pd
import requests


ROOT = Path(__file__).resolve().parent.parent.parent
DEFAULT_OUTPUT_DIR = ROOT / "data/market_candles/geographic_holdout"
BASE_URL = "https://external-api.kalshi.com/trade-api/v2"
SCHEMA_VERSION = 1
MARKET_ENDPOINTS = ("/historical/markets", "/markets")
CANONICAL_EXCLUDED_FIELDS = {
    "retrieved_at_utc",
    "request_errors",
}

QUOTE_COLUMNS = [
    "station",
    "event_date",
    "series_ticker",
    "event_ticker",
    "market_ticker",
    "bracket_ticker",
    "market_status",
    "strike_type",
    "floor_strike",
    "cap_strike",
    "close_time",
    "decision_ts",
    "decision_time_utc",
    "decision_time",
    "signal_time",
    "execution_ts",
    "execution_time_utc",
    "execution_time",
    "settlement_ts",
    "expiration_value",
    "actual_temp",
    "result",
    "rules_primary",
    "rules_secondary",
    "created_time",
    "updated_time",
    "signal_end_period_ts",
    "execution_end_period_ts",
    "signal_yes_bid",
    "signal_yes_ask",
    "signal_yes_mid",
    "execution_yes_bid",
    "execution_yes_ask",
    "execution_yes_mid",
    "market_source_endpoint",
    "candle_source_endpoint",
    "market_record_sha256",
    "signal_candle_sha256",
    "execution_candle_sha256",
    "evidence_content_sha256",
]

COVERAGE_COLUMNS = [
    "station",
    "series_ticker",
    "event_date",
    "event_ticker",
    "enumerated_event_tickers",
    "enumerated_markets",
    "settled_markets",
    "exact_quote_markets",
    "missing_exact_quote_markets",
    "all_markets_settled",
    "all_markets_have_exact_quotes",
    "status",
]


def utc_now() -> str:
    """Return a compact UTC retrieval timestamp."""

    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def canonical_json_bytes(value: Any) -> bytes:
    """Serialize JSON with stable key ordering and no insignificant spaces."""

    return json.dumps(
        value,
        ensure_ascii=True,
        separators=(",", ":"),
        sort_keys=True,
    ).encode("utf-8")


def object_sha256(value: Any) -> str:
    return hashlib.sha256(canonical_json_bytes(value)).hexdigest()


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def normalized_file_sha256(path: Path) -> str:
    content = path.read_text(encoding="utf-8").replace("\r\n", "\n")
    return hashlib.sha256(content.encode("utf-8")).hexdigest()


def parse_iso_date(value: Any, label: str) -> str:
    try:
        return date.fromisoformat(str(value)).isoformat()
    except ValueError as exc:
        raise ValueError(f"{label} must be an ISO date (YYYY-MM-DD)") from exc


def load_policy(path: Path) -> tuple[dict[str, Any], list[dict[str, str]]]:
    """Load and validate the generic station policy."""

    try:
        policy = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"cannot read policy JSON {path}: {exc}") from exc
    stations = policy.get("stations")
    if not isinstance(stations, dict) or not stations:
        raise ValueError("policy.stations must be a non-empty mapping")

    normalized: list[dict[str, str]] = []
    for station, config in sorted(stations.items()):
        if not isinstance(station, str) or not station.strip():
            raise ValueError("policy station keys must be non-empty strings")
        if not isinstance(config, dict):
            raise ValueError(f"policy.stations.{station} must be an object")
        missing = {
            field
            for field in ("series_ticker", "holdout_start", "holdout_end")
            if not config.get(field)
        }
        if missing:
            fields = ", ".join(sorted(missing))
            raise ValueError(f"policy.stations.{station} missing: {fields}")
        start = parse_iso_date(
            config["holdout_start"], f"{station}.holdout_start"
        )
        end = parse_iso_date(config["holdout_end"], f"{station}.holdout_end")
        if start > end:
            raise ValueError(f"{station}: holdout_start is after holdout_end")
        series = str(config["series_ticker"]).strip().upper()
        if not series:
            raise ValueError(f"{station}.series_ticker must not be empty")
        normalized.append(
            {
                "station": station.strip().upper(),
                "series_ticker": series,
                "holdout_start": start,
                "holdout_end": end,
            }
        )
    station_names = [row["station"] for row in normalized]
    if len(station_names) != len(set(station_names)):
        raise ValueError("station keys must be unique after uppercasing")
    return policy, normalized


def request_json(
    session: requests.Session,
    base_url: str,
    path: str,
    params: dict[str, Any],
    timeout: float,
    retries: int,
) -> tuple[dict[str, Any] | None, str]:
    """GET JSON with bounded retries and no authentication."""

    error = ""
    for attempt in range(retries):
        try:
            response = session.get(
                f"{base_url}{path}",
                params=params,
                timeout=timeout,
            )
            if response.status_code == 200:
                payload = response.json()
                if not isinstance(payload, dict):
                    return None, "response JSON was not an object"
                return payload, ""
            error = f"HTTP {response.status_code}: {response.text[:300]}"
            if response.status_code not in {429, 500, 502, 503, 504}:
                break
        except (requests.RequestException, ValueError) as exc:
            error = repr(exc)
        if attempt + 1 < retries:
            time.sleep(min(90.0, float(2**attempt)))
    return None, error or "request failed without an error message"


def paginated_markets(
    session: requests.Session,
    base_url: str,
    endpoint: str,
    series_ticker: str,
    timeout: float,
    retries: int,
    delay: float,
) -> tuple[list[dict[str, Any]], str]:
    """Enumerate one market endpoint completely for one series."""

    markets: list[dict[str, Any]] = []
    cursor = ""
    seen_cursors: set[str] = set()
    while True:
        params: dict[str, Any] = {
            "series_ticker": series_ticker,
            "limit": 1000,
        }
        if cursor:
            params["cursor"] = cursor
        payload, error = request_json(
            session, base_url, endpoint, params, timeout, retries
        )
        if payload is None:
            return markets, error
        rows = payload.get("markets", [])
        if not isinstance(rows, list):
            return markets, "response markets field was not a list"
        markets.extend(row for row in rows if isinstance(row, dict))
        next_cursor = str(payload.get("cursor") or "")
        if not next_cursor:
            return markets, ""
        if next_cursor in seen_cursors:
            return markets, "pagination cursor repeated"
        seen_cursors.add(next_cursor)
        cursor = next_cursor
        if delay:
            time.sleep(delay)


def event_date(event_ticker: str) -> str:
    """Extract the conventional YYMONDD Kalshi event suffix."""

    match = re.search(r"(?:^|-)(\d{2}[A-Z]{3}\d{2})$", event_ticker.upper())
    if not match:
        return ""
    try:
        return datetime.strptime(match.group(1), "%y%b%d").date().isoformat()
    except ValueError:
        return ""


def parse_utc_timestamp(value: Any) -> datetime:
    if not isinstance(value, str) or not value:
        raise ValueError("timestamp is absent")
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        raise ValueError("timestamp has no UTC offset")
    return parsed.astimezone(timezone.utc)


def exact_epoch_seconds(value: datetime) -> int:
    """Reject close times that cannot map exactly to a one-second boundary."""

    timestamp = value.timestamp()
    if not timestamp.is_integer():
        raise ValueError("timestamp is not on an exact one-second boundary")
    return int(timestamp)


def market_rank(candidate: dict[str, Any]) -> tuple[int, str, int, str]:
    """Prefer settled, newer, historical records with a stable final tie."""

    market = candidate["market"]
    settled = int(str(market.get("result") or "").lower() in {"yes", "no"})
    updated = str(
        market.get("updated_time")
        or market.get("settlement_ts")
        or market.get("close_time")
        or ""
    )
    historical = int(candidate["endpoint"] == "/historical/markets")
    return settled, updated, historical, object_sha256(market)


def select_markets(
    endpoint_rows: dict[str, list[dict[str, Any]]],
) -> dict[str, dict[str, Any]]:
    """Select one deterministic source record per market ticker."""

    candidates: dict[str, list[dict[str, Any]]] = {}
    for endpoint in MARKET_ENDPOINTS:
        for market in endpoint_rows.get(endpoint, []):
            ticker = str(market.get("ticker") or "")
            if ticker:
                candidates.setdefault(ticker, []).append(
                    {"endpoint": endpoint, "market": market}
                )
    return {
        ticker: max(rows, key=market_rank)
        for ticker, rows in sorted(candidates.items())
    }


def quote_close(component: Any, field: str = "close") -> float | None:
    """Read a Kalshi dollar or cent quote without altering raw evidence."""

    if not isinstance(component, dict):
        return None
    dollars = component.get(f"{field}_dollars")
    if dollars is not None:
        try:
            return float(dollars)
        except (TypeError, ValueError):
            return None
    value = component.get(field)
    if value is None:
        return None
    try:
        numeric = float(value)
    except (TypeError, ValueError):
        return None
    return numeric / 100.0 if numeric > 1.0 else numeric


def candle_values(
    signal: dict[str, Any], execution: dict[str, Any]
) -> dict[str, float | None]:
    return {
        "signal_yes_bid": quote_close(signal.get("yes_bid")),
        "signal_yes_ask": quote_close(signal.get("yes_ask")),
        "execution_yes_bid": quote_close(execution.get("yes_bid")),
        "execution_yes_ask": quote_close(execution.get("yes_ask")),
    }


def candle_paths(series_ticker: str, market_ticker: str) -> list[str]:
    return [
        f"/historical/markets/{market_ticker}/candlesticks",
        f"/series/{series_ticker}/markets/{market_ticker}/candlesticks",
        f"/markets/{market_ticker}/candlesticks",
    ]


def exact_candle_pair(
    session: requests.Session,
    base_url: str,
    series_ticker: str,
    market_ticker: str,
    decision_ts: int,
    timeout: float,
    retries: int,
    delay: float,
) -> dict[str, Any]:
    """Fetch an exact pair or return a stable failure classification."""

    params = {
        "period_interval": 1,
        "start_ts": decision_ts - 60,
        "end_ts": decision_ts + 120,
    }
    request_errors: list[dict[str, str]] = []
    best_partial: dict[str, Any] | None = None
    for path in candle_paths(series_ticker, market_ticker):
        payload, error = request_json(
            session, base_url, path, params, timeout, retries
        )
        if error:
            request_errors.append({"endpoint": path, "error": error})
        rows = (payload or {}).get("candlesticks", [])
        if not isinstance(rows, list):
            request_errors.append(
                {"endpoint": path, "error": "candlesticks was not a list"}
            )
            rows = []
        by_end: dict[int, dict[str, Any]] = {}
        for row in rows:
            if not isinstance(row, dict):
                continue
            try:
                end_period_ts = int(row["end_period_ts"])
            except (KeyError, TypeError, ValueError):
                continue
            by_end.setdefault(end_period_ts, row)
        signal = by_end.get(decision_ts)
        execution = by_end.get(decision_ts + 60)
        if signal is None or execution is None:
            if delay:
                time.sleep(delay)
            continue
        values = candle_values(signal, execution)
        partial = {
            "status": "incomplete_exact_bbo",
            "error_code": "exact_candles_present_but_bbo_close_incomplete",
            "candle_source_endpoint": path,
            "signal_candle": signal,
            "execution_candle": execution,
            "request_errors": request_errors,
            **values,
        }
        if all(value is not None for value in values.values()):
            partial["status"] = "ok"
            partial["error_code"] = ""
            return partial
        if best_partial is None:
            best_partial = partial
        if delay:
            time.sleep(delay)
    if best_partial is not None:
        return best_partial
    return {
        "status": "no_exact_candle_pair",
        "error_code": "required_end_period_ts_pair_absent",
        "candle_source_endpoint": "",
        "signal_candle": None,
        "execution_candle": None,
        "request_errors": request_errors,
        "signal_yes_bid": None,
        "signal_yes_ask": None,
        "execution_yes_bid": None,
        "execution_yes_ask": None,
    }


def append_jsonl(path: Path, record: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8", newline="\n") as handle:
        handle.write(canonical_json_bytes(record).decode("ascii") + "\n")
        handle.flush()
        os.fsync(handle.fileno())


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    content = path.read_text(encoding="utf-8")
    lines = content.splitlines()
    final_append_may_be_torn = bool(content and not content.endswith("\n"))
    records: list[dict[str, Any]] = []
    for line_number, line in enumerate(lines, start=1):
        if not line.strip():
            continue
        try:
            value = json.loads(line)
        except json.JSONDecodeError as exc:
            if final_append_may_be_torn and line_number == len(lines):
                continue
            raise ValueError(
                f"malformed JSONL evidence at {path}:{line_number}"
            ) from exc
        if not isinstance(value, dict):
            raise ValueError(
                f"non-object JSONL evidence at {path}:{line_number}"
            )
        records.append(value)
    return records


def atomic_write_bytes(path: Path, content: bytes) -> None:
    temporary = path.with_name(path.name + ".tmp")
    with temporary.open("wb") as handle:
        handle.write(content)
        handle.flush()
        os.fsync(handle.fileno())
    temporary.replace(path)


def atomic_write_json(path: Path, value: Any) -> None:
    content = json.dumps(
        value, ensure_ascii=True, indent=2, sort_keys=True
    ).encode("utf-8") + b"\n"
    atomic_write_bytes(path, content)


def atomic_write_jsonl(path: Path, records: Iterable[dict[str, Any]]) -> None:
    content = b"".join(
        canonical_json_bytes(record) + b"\n" for record in records
    )
    atomic_write_bytes(path, content)


def atomic_write_csv(path: Path, frame: pd.DataFrame) -> None:
    content = frame.to_csv(
        index=False,
        lineterminator="\n",
        na_rep="",
        float_format="%.10g",
    ).encode("utf-8")
    atomic_write_bytes(path, content)


def stable_evidence(record: dict[str, Any]) -> dict[str, Any]:
    """Remove retrieval-only fields from canonical evidence."""

    return {
        key: value
        for key, value in record.items()
        if key not in CANONICAL_EXCLUDED_FIELDS
    }


def evidence_rank(record: dict[str, Any]) -> tuple[int, str, str]:
    rank = {
        "ok": 5,
        "incomplete_exact_bbo": 4,
        "no_exact_candle_pair": 3,
        "unsettled": 2,
        "invalid_close_time": 1,
    }.get(str(record.get("status") or ""), 0)
    updated = str(record.get("updated_time") or "")
    return rank, updated, object_sha256(stable_evidence(record))


def canonicalize_evidence(
    records: list[dict[str, Any]],
    policy_hash: str,
    collector_hash: str,
) -> list[dict[str, Any]]:
    current = [
        record
        for record in records
        if record.get("policy_canonical_sha256") == policy_hash
        and record.get("collector_normalized_sha256") == collector_hash
        and record.get("record_type") == "market_quote_settlement"
    ]
    grouped: dict[tuple[str, str, str], list[dict[str, Any]]] = {}
    for record in current:
        key = (
            str(record.get("station") or ""),
            str(record.get("event_date") or ""),
            str(record.get("market_ticker") or ""),
        )
        if all(key):
            grouped.setdefault(key, []).append(record)
    canonical = [
        stable_evidence(max(rows, key=evidence_rank))
        for _, rows in sorted(grouped.items())
    ]
    return canonical


def market_record(
    station: dict[str, str],
    event_day: str,
    selected: dict[str, Any],
    pair: dict[str, Any] | None,
    policy_hash: str,
    collector_hash: str,
) -> dict[str, Any]:
    """Construct one raw append-only evidence record."""

    market = selected["market"]
    ticker = str(market.get("ticker") or "")
    result = str(market.get("result") or "").lower()
    close_time = market.get("close_time")
    decision_ts: int | None = None
    if pair is None:
        status = "invalid_close_time"
        error_code = "market_close_time_missing_or_invalid"
        signal_candle = None
        execution_candle = None
        candle_endpoint = ""
        request_errors: list[dict[str, str]] = []
        values: dict[str, float | None] = {
            "signal_yes_bid": None,
            "signal_yes_ask": None,
            "execution_yes_bid": None,
            "execution_yes_ask": None,
        }
    else:
        decision_ts = int(pair["decision_ts"])
        status = str(pair["status"])
        error_code = str(pair["error_code"])
        signal_candle = pair["signal_candle"]
        execution_candle = pair["execution_candle"]
        candle_endpoint = str(pair["candle_source_endpoint"])
        request_errors = list(pair["request_errors"])
        values = {
            field: pair[field]
            for field in (
                "signal_yes_bid",
                "signal_yes_ask",
                "execution_yes_bid",
                "execution_yes_ask",
            )
        }
        if result not in {"yes", "no"}:
            status = "unsettled"
            error_code = "market_result_not_final"

    core: dict[str, Any] = {
        "evidence_schema_version": SCHEMA_VERSION,
        "record_type": "market_quote_settlement",
        "station": station["station"],
        "event_date": event_day,
        "series_ticker": station["series_ticker"],
        "event_ticker": str(market.get("event_ticker") or ""),
        "market_ticker": ticker,
        "market_status": market.get("status"),
        "strike_type": market.get("strike_type"),
        "floor_strike": market.get("floor_strike"),
        "cap_strike": market.get("cap_strike"),
        "close_time": close_time,
        "decision_ts": decision_ts,
        "decision_time_utc": (
            datetime.fromtimestamp(decision_ts, timezone.utc).isoformat()
            if decision_ts is not None
            else None
        ),
        "execution_ts": decision_ts + 60 if decision_ts is not None else None,
        "execution_time_utc": (
            datetime.fromtimestamp(decision_ts + 60, timezone.utc).isoformat()
            if decision_ts is not None
            else None
        ),
        # These values are preserved exactly as returned by the market API.
        "settlement_ts": market.get("settlement_ts"),
        "expiration_value": market.get("expiration_value"),
        "result": market.get("result"),
        "rules_primary": market.get("rules_primary"),
        "rules_secondary": market.get("rules_secondary"),
        "created_time": market.get("created_time"),
        "updated_time": market.get("updated_time"),
        "market_source_endpoint": selected["endpoint"],
        "candle_source_endpoint": candle_endpoint,
        "market_record": market,
        "signal_candle": signal_candle,
        "execution_candle": execution_candle,
        "market_record_sha256": object_sha256(market),
        "signal_candle_sha256": (
            object_sha256(signal_candle) if signal_candle is not None else None
        ),
        "execution_candle_sha256": (
            object_sha256(execution_candle)
            if execution_candle is not None
            else None
        ),
        "policy_canonical_sha256": policy_hash,
        "collector_normalized_sha256": collector_hash,
        "status": status,
        "error_code": error_code,
        **values,
    }
    core["evidence_content_sha256"] = object_sha256(core)
    return {
        **core,
        "retrieved_at_utc": utc_now(),
        "request_errors": request_errors,
    }


def materialize_quotes(canonical: list[dict[str, Any]]) -> pd.DataFrame:
    rows: list[dict[str, Any]] = []
    grouped: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for record in canonical:
        grouped.setdefault(
            (str(record.get("station") or ""), str(record.get("event_date") or "")),
            [],
        ).append(record)
    for _, records in sorted(grouped.items()):
        between = [
            record
            for record in records
            if record.get("strike_type") == "between"
        ]
        # Market-distribution features and bracket selection require the whole
        # between-bracket ladder. A partially quoted ladder is a coverage
        # exclusion, never an invitation to trade the surviving rows.
        if not between or any(record.get("status") != "ok" for record in between):
            continue
        for record in between:
            row = {column: record.get(column) for column in QUOTE_COLUMNS}
            row["bracket_ticker"] = record.get("market_ticker")
            row["decision_time"] = record.get("decision_time_utc")
            row["signal_time"] = record.get("decision_time_utc")
            row["execution_time"] = record.get("execution_time_utc")
            row["actual_temp"] = record.get("expiration_value")
            row["signal_end_period_ts"] = (
                record.get("signal_candle") or {}
            ).get("end_period_ts")
            row["execution_end_period_ts"] = (
                record.get("execution_candle") or {}
            ).get("end_period_ts")
            row["signal_yes_mid"] = (
                float(record["signal_yes_bid"]) + float(record["signal_yes_ask"])
            ) / 2.0
            row["execution_yes_mid"] = (
                float(record["execution_yes_bid"])
                + float(record["execution_yes_ask"])
            ) / 2.0
            rows.append(row)
    frame = pd.DataFrame(rows, columns=QUOTE_COLUMNS)
    if not frame.empty:
        frame = frame.sort_values(
            ["station", "event_date", "event_ticker", "market_ticker"],
            kind="stable",
        ).reset_index(drop=True)
    return frame


def expected_station_dates(
    stations: list[dict[str, str]],
) -> list[dict[str, str]]:
    expected: list[dict[str, str]] = []
    for station in stations:
        for day in pd.date_range(
            station["holdout_start"], station["holdout_end"], freq="D"
        ):
            expected.append(
                {
                    "station": station["station"],
                    "series_ticker": station["series_ticker"],
                    "event_date": day.date().isoformat(),
                }
            )
    return expected


def build_coverage(
    expected: list[dict[str, str]],
    selected_by_station_date: dict[
        tuple[str, str], dict[str, dict[str, Any]]
    ],
    canonical: list[dict[str, Any]],
) -> pd.DataFrame:
    evidence_by_key = {
        (
            str(record["station"]),
            str(record["event_date"]),
            str(record["market_ticker"]),
        ): record
        for record in canonical
    }
    rows: list[dict[str, Any]] = []
    for item in expected:
        station = item["station"]
        day = item["event_date"]
        markets = selected_by_station_date.get((station, day), {})
        event_tickers = sorted(
            {
                str(selected["market"].get("event_ticker") or "")
                for selected in markets.values()
                if selected["market"].get("event_ticker")
            }
        )
        evidence = [
            evidence_by_key.get((station, day, ticker))
            for ticker in sorted(markets)
        ]
        settled = sum(
            str((record or {}).get("result") or "").lower() in {"yes", "no"}
            for record in evidence
        )
        exact = sum(
            (record or {}).get("status") == "ok" for record in evidence
        )
        market_count = len(markets)
        one_event = len(event_tickers) == 1
        all_settled = bool(market_count and settled == market_count)
        all_exact = bool(market_count and exact == market_count)
        if not markets:
            status = "event_not_enumerated"
        elif not one_event:
            status = "ambiguous_event_ticker"
        elif not all_settled:
            status = "settlement_incomplete"
        elif not all_exact:
            status = "exact_quotes_incomplete"
        else:
            status = "complete"
        rows.append(
            {
                "station": station,
                "series_ticker": item["series_ticker"],
                "event_date": day,
                "event_ticker": (
                    event_tickers[0] if len(event_tickers) == 1 else ""
                ),
                "enumerated_event_tickers": len(event_tickers),
                "enumerated_markets": market_count,
                "settled_markets": settled,
                "exact_quote_markets": exact,
                "missing_exact_quote_markets": market_count - exact,
                "all_markets_settled": all_settled,
                "all_markets_have_exact_quotes": all_exact,
                "status": status,
            }
        )
    return pd.DataFrame(rows, columns=COVERAGE_COLUMNS)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Collect exact public Kalshi T-24 and +60-second quote/settlement "
            "evidence for station windows declared in a policy JSON."
        )
    )
    parser.add_argument(
        "--policy",
        type=Path,
        required=True,
        help=(
            "JSON file with a stations mapping; each value must contain "
            "series_ticker, holdout_start, and holdout_end."
        ),
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=DEFAULT_OUTPUT_DIR,
        help=f"Output directory (default: {DEFAULT_OUTPUT_DIR}).",
    )
    parser.add_argument(
        "--delay",
        type=float,
        default=0.08,
        help="Seconds to sleep between public API requests (default: 0.08).",
    )
    parser.add_argument(
        "--timeout",
        type=float,
        default=60.0,
        help="Per-request timeout in seconds (default: 60).",
    )
    parser.add_argument(
        "--retries",
        type=int,
        default=8,
        help="Maximum attempts for each HTTP request (default: 8).",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    if args.delay < 0:
        raise ValueError("--delay must be non-negative")
    if args.timeout <= 0:
        raise ValueError("--timeout must be positive")
    if args.retries < 1:
        raise ValueError("--retries must be at least 1")

    policy_path = args.policy.resolve()
    output_dir = args.output_dir.resolve()
    policy, stations = load_policy(policy_path)
    policy_hash = object_sha256(policy)
    policy_file_hash = file_sha256(policy_path)
    collector_path = Path(__file__).resolve()
    collector_hash = normalized_file_sha256(collector_path)

    output_dir.mkdir(parents=True, exist_ok=True)
    raw_path = output_dir / "geographic_holdout_evidence.raw.jsonl"
    canonical_path = output_dir / "geographic_holdout_evidence.canonical.jsonl"
    quotes_path = output_dir / "geographic_holdout_quotes.csv"
    coverage_path = output_dir / "geographic_holdout_coverage.csv"
    manifest_path = output_dir / "geographic_holdout_manifest.json"

    previous = read_jsonl(raw_path)
    completed = {
        (
            str(record.get("station") or ""),
            str(record.get("event_date") or ""),
            str(record.get("market_ticker") or ""),
        )
        for record in previous
        if record.get("policy_canonical_sha256") == policy_hash
        and record.get("collector_normalized_sha256") == collector_hash
        and (
            record.get("status") == "ok"
            or (
                record.get("status")
                in {"no_exact_candle_pair", "incomplete_exact_bbo"}
                and not record.get("request_errors")
            )
        )
    }

    session = requests.Session()
    session.headers.update(
        {
            "Accept": "application/json",
            "User-Agent": (
                "kalshi-weather-research/"
                "collect-geographic-holdout-quotes"
            ),
        }
    )
    endpoint_errors: list[dict[str, str]] = []
    selected_by_station_date: dict[
        tuple[str, str], dict[str, dict[str, Any]]
    ] = {}

    for station in stations:
        endpoint_rows: dict[str, list[dict[str, Any]]] = {}
        for endpoint in MARKET_ENDPOINTS:
            rows, error = paginated_markets(
                session=session,
                base_url=BASE_URL,
                endpoint=endpoint,
                series_ticker=station["series_ticker"],
                timeout=args.timeout,
                retries=args.retries,
                delay=args.delay,
            )
            endpoint_rows[endpoint] = rows
            if error:
                endpoint_errors.append(
                    {
                        "station": station["station"],
                        "series_ticker": station["series_ticker"],
                        "endpoint": endpoint,
                        "error": error,
                    }
                )
            if args.delay:
                time.sleep(args.delay)

        for ticker, selected in select_markets(endpoint_rows).items():
            market = selected["market"]
            day = event_date(str(market.get("event_ticker") or ""))
            if not (
                day
                and station["holdout_start"] <= day <= station["holdout_end"]
            ):
                continue
            selected_by_station_date.setdefault(
                (station["station"], day), {}
            )[ticker] = selected

        station_dates = [
            key
            for key in selected_by_station_date
            if key[0] == station["station"]
        ]
        for key in sorted(station_dates):
            day = key[1]
            for ticker, selected in sorted(
                selected_by_station_date[key].items()
            ):
                identity = (station["station"], day, ticker)
                if identity in completed:
                    continue
                market = selected["market"]
                try:
                    close = parse_utc_timestamp(market.get("close_time"))
                    close_ts = exact_epoch_seconds(close)
                except (TypeError, ValueError):
                    pair = None
                else:
                    decision_ts = close_ts - 24 * 60 * 60
                    pair = exact_candle_pair(
                        session=session,
                        base_url=BASE_URL,
                        series_ticker=station["series_ticker"],
                        market_ticker=ticker,
                        decision_ts=decision_ts,
                        timeout=args.timeout,
                        retries=args.retries,
                        delay=args.delay,
                    )
                    pair["decision_ts"] = decision_ts
                record = market_record(
                    station=station,
                    event_day=day,
                    selected=selected,
                    pair=pair,
                    policy_hash=policy_hash,
                    collector_hash=collector_hash,
                )
                append_jsonl(raw_path, record)
                if args.delay:
                    time.sleep(args.delay)

    all_raw = read_jsonl(raw_path)
    canonical = canonicalize_evidence(
        all_raw, policy_hash=policy_hash, collector_hash=collector_hash
    )
    atomic_write_jsonl(canonical_path, canonical)

    quotes = materialize_quotes(canonical)
    atomic_write_csv(quotes_path, quotes)
    expected = expected_station_dates(stations)
    coverage = build_coverage(expected, selected_by_station_date, canonical)
    atomic_write_csv(coverage_path, coverage)

    enumeration_complete = not endpoint_errors
    station_dates_complete = bool(
        len(coverage)
        and coverage["status"]
        .isin({"complete", "exact_quotes_incomplete"})
        .all()
    )
    dataset_complete = bool(enumeration_complete and station_dates_complete)
    manifest = {
        "manifest_schema_version": SCHEMA_VERSION,
        "generated_at_utc": utc_now(),
        "dataset_complete": dataset_complete,
        "enumeration_complete": enumeration_complete,
        "station_dates_complete": station_dates_complete,
        "station_count": len(stations),
        "expected_station_dates": len(expected),
        "complete_station_dates": int(
            coverage["status"].eq("complete").sum()
        ),
        "enumerated_markets": int(coverage["enumerated_markets"].sum()),
        "exact_quote_markets": int(coverage["exact_quote_markets"].sum()),
        "canonical_evidence_rows": len(canonical),
        "materialized_quote_rows": len(quotes),
        "endpoint_errors": endpoint_errors,
        "policy_path": str(policy_path),
        "policy_file_sha256": policy_file_hash,
        "policy_normalized_sha256": normalized_file_sha256(policy_path),
        "policy_canonical_sha256": policy_hash,
        "collector_path": str(collector_path),
        "collector_normalized_sha256": collector_hash,
        "raw_evidence_sha256": file_sha256(raw_path),
        "canonical_evidence_sha256": file_sha256(canonical_path),
        "quotes_csv_sha256": file_sha256(quotes_path),
        "quote_sha256": file_sha256(quotes_path),
        "coverage_csv_sha256": file_sha256(coverage_path),
        "source": "Kalshi public Trade API v2",
        "base_url": BASE_URL,
        "market_endpoints": list(MARKET_ENDPOINTS),
        "period_interval_minutes": 1,
        "signal_rule": (
            "one-minute candle close with end_period_ts exactly equal to "
            "market close_time minus 24 hours"
        ),
        "execution_rule": (
            "one-minute candle close with end_period_ts exactly 60 seconds "
            "after the signal end_period_ts"
        ),
        "nearby_candle_substitution": False,
        "public_api_only": True,
    }
    atomic_write_json(manifest_path, manifest)
    print(json.dumps(manifest, indent=2, sort_keys=True))
    return 0 if dataset_complete else 2


if __name__ == "__main__":
    raise SystemExit(main())
