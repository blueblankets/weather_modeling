"""Collect auditable contractual T-24 and exact +60-second Kalshi quotes.

V2 never derives a decision timestamp from ``close_time``.  The contractual
Last Trading Time (LTT) is constructed from the event date as 23:59 in the
configured settlement-station timezone, checked against the event ticker and
market rules, and shifted by exactly 24 hours.  Complete raw market records,
raw candles, enumeration evidence, deterministic canonical evidence, coverage,
and a hash manifest are retained.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import time
from datetime import date, datetime, time as wall_time, timedelta, timezone
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import pandas as pd
import requests


ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))
import collect_geographic_holdout_quotes as v1  # noqa: E402


DEFAULT_POLICY = ROOT / "configs/geographic_rich_native_transfer_v2.json"
DEFAULT_OUTPUT_DIR = ROOT / "data/market_candles/geographic_holdout_v2"
BASE_URL = v1.BASE_URL
SCHEMA_VERSION = 3
RECORD_TYPE = "market_quote_settlement_v2"
ENUMERATION_TYPE = "series_enumeration_v2"
TERMINAL_QUOTE_STATUSES = {
    "ok",
    "no_exact_candle_pair",
    "incomplete_exact_bbo",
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
    "contractual_ltt_local",
    "contractual_ltt_utc",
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
    "volume",
    "open_interest",
    "signal_end_period_ts",
    "execution_end_period_ts",
    "signal_yes_bid",
    "signal_yes_ask",
    "signal_yes_mid",
    "execution_yes_bid",
    "execution_yes_ask",
    "execution_yes_mid",
    "execution_spread",
    "market_source_endpoint",
    "candle_source_endpoint",
    "schedule_verified",
    "settlement_station_verified",
    "event_validation_status",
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
    "enumeration_verified",
    "enumerated_markets",
    "settled_markets",
    "exact_quote_markets",
    "missing_exact_quote_markets",
    "schedule_verified_markets",
    "station_verified_markets",
    "yes_results",
    "expiration_value",
    "event_volume",
    "event_open_interest",
    "min_execution_spread",
    "all_markets_share_timestamps",
    "settlement_consistent",
    "api_retrieval_certified",
    "hard_validation_pass",
    "analysis_eligible",
    "status",
]


def load_policy(path: Path) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Load v2 and its hash-pinned v1 station catalog."""

    policy = json.loads(path.read_text(encoding="utf-8"))
    if policy.get("name") != "geographic_rich_native_transfer_v2":
        raise ValueError("not the geographic v2 policy")
    catalog_path = ROOT / str(policy["station_catalog_source"])
    observed = v1.normalized_file_sha256(catalog_path)
    expected = str(policy["station_catalog_source_normalized_sha256"])
    if observed != expected:
        raise ValueError(
            f"station catalog hash mismatch: expected {expected}, got {observed}"
        )
    catalog = json.loads(catalog_path.read_text(encoding="utf-8"))
    patterns = policy.get("settlement_rule_regex_by_station", {})
    stations: list[dict[str, Any]] = []
    for station, details in sorted(catalog["stations"].items()):
        if station not in patterns:
            raise ValueError(f"missing settlement rule regex for {station}")
        stations.append(
            {
                "station": station,
                "series_ticker": str(details["series_ticker"]),
                "timezone": str(details["timezone"]),
                "holdout_start": v1.parse_iso_date(
                    details["holdout_start"], f"{station}.holdout_start"
                ),
                "holdout_end": v1.parse_iso_date(
                    details["holdout_end"], f"{station}.holdout_end"
                ),
                "settlement_rule_regex": str(patterns[station]),
            }
        )
    return policy, stations


def contractual_times(
    event_day: str,
    timezone_name: str,
    ltt_text: str = "23:59:00",
    signal_offset_seconds: int = -86400,
    execution_offset_seconds: int = 60,
) -> dict[str, Any]:
    """Derive LTT, signal, and execution from the target local calendar day."""

    target = date.fromisoformat(event_day)
    parsed_time = wall_time.fromisoformat(ltt_text)
    local_ltt = datetime.combine(
        target, parsed_time, tzinfo=ZoneInfo(timezone_name)
    )
    ltt_utc = local_ltt.astimezone(timezone.utc)
    signal = ltt_utc + timedelta(seconds=signal_offset_seconds)
    execution = signal + timedelta(seconds=execution_offset_seconds)
    return {
        "contractual_ltt_local": local_ltt.isoformat(),
        "contractual_ltt_utc": ltt_utc.isoformat(),
        "decision_ts": v1.exact_epoch_seconds(signal),
        "decision_time_utc": signal.isoformat(),
        "execution_ts": v1.exact_epoch_seconds(execution),
        "execution_time_utc": execution.isoformat(),
    }


def rules_text(market: dict[str, Any]) -> str:
    return "\n".join(
        str(market.get(field) or "")
        for field in ("rules_primary", "rules_secondary")
    )


def exact_candle_pair_v2(
    session: requests.Session,
    base_url: str,
    series_ticker: str,
    market_ticker: str,
    decision_ts: int,
    timeout: float,
    retries: int,
    delay: float,
) -> dict[str, Any]:
    """Fetch the exact pair while distinguishing absence from API failure."""

    params = {
        "period_interval": 1,
        "start_ts": decision_ts - 60,
        "end_ts": decision_ts + 120,
    }
    request_errors: list[dict[str, str]] = []
    successful_endpoints: list[str] = []
    best_partial: dict[str, Any] | None = None
    for path in v1.candle_paths(series_ticker, market_ticker):
        payload, error = v1.request_json(
            session, base_url, path, params, timeout, retries
        )
        if error:
            request_errors.append({"endpoint": path, "error": error})
            if delay:
                time.sleep(delay)
            continue
        if not isinstance(payload, dict):
            request_errors.append(
                {"endpoint": path, "error": "response payload was not an object"}
            )
            if delay:
                time.sleep(delay)
            continue
        rows = payload.get("candlesticks")
        if not isinstance(rows, list):
            request_errors.append(
                {"endpoint": path, "error": "candlesticks was not a list"}
            )
            if delay:
                time.sleep(delay)
            continue
        by_end: dict[int, dict[str, Any]] = {}
        malformed = False
        for row in rows:
            if not isinstance(row, dict):
                malformed = True
                break
            try:
                end_period_ts = int(row["end_period_ts"])
            except (KeyError, TypeError, ValueError):
                malformed = True
                break
            previous = by_end.get(end_period_ts)
            if previous is not None and v1.object_sha256(previous) != v1.object_sha256(
                row
            ):
                malformed = True
                break
            by_end[end_period_ts] = row
        if malformed:
            request_errors.append(
                {
                    "endpoint": path,
                    "error": "candlesticks contained malformed or conflicting rows",
                }
            )
            if delay:
                time.sleep(delay)
            continue
        successful_endpoints.append(path)
        signal = by_end.get(decision_ts)
        execution = by_end.get(decision_ts + 60)
        if signal is None or execution is None:
            if delay:
                time.sleep(delay)
            continue
        values = v1.candle_values(signal, execution)
        partial = {
            "status": "incomplete_exact_bbo",
            "error_code": "exact_candles_present_but_bbo_close_incomplete",
            "candle_source_endpoint": path,
            "signal_candle": signal,
            "execution_candle": execution,
            "request_errors": request_errors,
            "successful_endpoints": successful_endpoints,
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
        "status": (
            "no_exact_candle_pair"
            if successful_endpoints
            else "api_retrieval_failed"
        ),
        "error_code": (
            "required_end_period_ts_pair_absent"
            if successful_endpoints
            else "no_candle_endpoint_returned_successfully"
        ),
        "candle_source_endpoint": "",
        "signal_candle": None,
        "execution_candle": None,
        "request_errors": request_errors,
        "successful_endpoints": successful_endpoints,
        "signal_yes_bid": None,
        "signal_yes_ask": None,
        "execution_yes_bid": None,
        "execution_yes_ask": None,
    }


def verify_contract_schedule(
    market: dict[str, Any],
    event_day: str,
    station: dict[str, Any],
    policy: dict[str, Any],
) -> tuple[bool, list[str]]:
    """Check the independently derived schedule against contract evidence."""

    errors: list[str] = []
    ticker_day = v1.event_date(str(market.get("event_ticker") or ""))
    if ticker_day != event_day:
        errors.append("event_ticker_date_mismatch")
    text = rules_text(market)
    if not re.search(str(policy["last_trading_time_rule_regex"]), text):
        errors.append("rules_do_not_name_23_59_last_trading_time")
    if not re.search(station["settlement_rule_regex"], text):
        errors.append("rules_do_not_name_configured_settlement_station")

    expected_ltt = contractual_times(
        event_day,
        station["timezone"],
        str(policy["contractual_last_trading_time_local"]),
        int(policy["signal_offset_seconds"]),
        int(policy["execution_offset_seconds"]),
    )["contractual_ltt_utc"]
    # If Kalshi exposes a structured LTT field, it must agree exactly.  The
    # automatic close_time field is preserved but deliberately not consulted.
    for field in (
        "last_trading_time",
        "last_trading_time_utc",
        "last_trading_time_ts",
    ):
        raw = market.get(field)
        if raw in (None, ""):
            continue
        try:
            if field.endswith("_ts"):
                observed = datetime.fromtimestamp(
                    int(raw), timezone.utc
                ).isoformat()
            else:
                observed = v1.parse_utc_timestamp(raw).isoformat()
        except (TypeError, ValueError, OverflowError):
            errors.append(f"invalid_structured_{field}")
        else:
            if observed != expected_ltt:
                errors.append(f"structured_{field}_mismatch")
    return not errors, errors


def numeric(value: Any) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def bracket_should_resolve_yes(market: dict[str, Any], actual: float) -> bool:
    strike_type = str(market.get("strike_type") or "").lower()
    floor = numeric(market.get("floor_strike"))
    cap = numeric(market.get("cap_strike"))
    if strike_type == "between" and floor is not None and cap is not None:
        return floor <= actual <= cap
    if strike_type == "greater" and floor is not None:
        return actual > floor
    if strike_type == "less" and cap is not None:
        return actual <= cap
    raise ValueError(f"unsupported or incomplete strike {strike_type!r}")


def validate_settled_event(
    records: list[dict[str, Any]],
) -> tuple[bool, list[str], float | None]:
    """Require a coherent complete bracket ladder and settlement."""

    errors: list[str] = []
    if not records:
        return False, ["event_has_no_markets"], None
    event_tickers = {str(row.get("event_ticker") or "") for row in records}
    if len(event_tickers) != 1 or "" in event_tickers:
        errors.append("ambiguous_event_ticker")
    times = {
        (row.get("decision_ts"), row.get("execution_ts")) for row in records
    }
    if len(times) != 1:
        errors.append("mixed_bracket_timestamps")
    if any(not row.get("schedule_verified") for row in records):
        errors.append("schedule_not_verified_for_every_market")
    if any(not row.get("settlement_station_verified") for row in records):
        errors.append("station_not_verified_for_every_market")
    results = [str(row.get("result") or "").lower() for row in records]
    statuses = [str(row.get("market_status") or "").lower() for row in records]
    if any(value != "settled" for value in statuses):
        errors.append("market_status_not_settled")
    if any(value not in {"yes", "no"} for value in results):
        errors.append("unsettled_market")
    if results.count("yes") != 1:
        errors.append("event_does_not_have_exactly_one_yes")
    actuals = [numeric(row.get("expiration_value")) for row in records]
    if any(value is None for value in actuals):
        errors.append("missing_or_invalid_expiration_value")
        actual = None
    else:
        rounded = {round(float(value), 8) for value in actuals if value is not None}
        actual = float(actuals[0]) if len(rounded) == 1 else None
        if actual is None:
            errors.append("inconsistent_expiration_value")
    if actual is not None and all(value in {"yes", "no"} for value in results):
        for row, result in zip(records, results, strict=True):
            try:
                expected = bracket_should_resolve_yes(row["market_record"], actual)
            except ValueError:
                errors.append(
                    f"unsupported_strike:{row.get('market_ticker', '')}"
                )
                continue
            if expected != (result == "yes"):
                errors.append(
                    f"result_expiration_inconsistent:{row.get('market_ticker', '')}"
                )
    return not errors, sorted(set(errors)), actual


def market_record(
    station: dict[str, Any],
    event_day: str,
    selected: dict[str, Any],
    pair: dict[str, Any],
    policy: dict[str, Any],
    policy_hash: str,
    collector_hash: str,
) -> dict[str, Any]:
    market = selected["market"]
    schedule_ok, contract_errors = verify_contract_schedule(
        market, event_day, station, policy
    )
    times = contractual_times(
        event_day,
        station["timezone"],
        str(policy["contractual_last_trading_time_local"]),
        int(policy["signal_offset_seconds"]),
        int(policy["execution_offset_seconds"]),
    )
    station_ok = not any(
        error == "rules_do_not_name_configured_settlement_station"
        for error in contract_errors
    )
    core: dict[str, Any] = {
        "evidence_schema_version": SCHEMA_VERSION,
        "record_type": RECORD_TYPE,
        "station": station["station"],
        "event_date": event_day,
        "series_ticker": station["series_ticker"],
        "event_ticker": str(market.get("event_ticker") or ""),
        "market_ticker": str(market.get("ticker") or ""),
        "market_status": market.get("status"),
        "strike_type": market.get("strike_type"),
        "floor_strike": market.get("floor_strike"),
        "cap_strike": market.get("cap_strike"),
        "close_time": market.get("close_time"),
        **times,
        "settlement_ts": market.get("settlement_ts"),
        "expiration_value": market.get("expiration_value"),
        "result": market.get("result"),
        "rules_primary": market.get("rules_primary"),
        "rules_secondary": market.get("rules_secondary"),
        "created_time": market.get("created_time"),
        "updated_time": market.get("updated_time"),
        "volume": market.get("volume_fp", market.get("volume")),
        "open_interest": market.get(
            "open_interest_fp", market.get("open_interest")
        ),
        "market_source_endpoint": selected["endpoint"],
        "candle_source_endpoint": pair["candle_source_endpoint"],
        "market_record": market,
        "signal_candle": pair["signal_candle"],
        "execution_candle": pair["execution_candle"],
        "signal_yes_bid": pair["signal_yes_bid"],
        "signal_yes_ask": pair["signal_yes_ask"],
        "execution_yes_bid": pair["execution_yes_bid"],
        "execution_yes_ask": pair["execution_yes_ask"],
        "schedule_verified": schedule_ok,
        "settlement_station_verified": station_ok,
        "contract_validation_errors": contract_errors,
        "quote_status": pair["status"],
        "quote_error_code": pair["error_code"],
        "event_validation_status": "pending",
        "event_validation_errors": [],
        "market_record_sha256": v1.object_sha256(market),
        "signal_candle_sha256": (
            v1.object_sha256(pair["signal_candle"])
            if pair["signal_candle"] is not None
            else None
        ),
        "execution_candle_sha256": (
            v1.object_sha256(pair["execution_candle"])
            if pair["execution_candle"] is not None
            else None
        ),
        "policy_canonical_sha256": policy_hash,
        "collector_normalized_sha256": collector_hash,
    }
    record = {
        **core,
        "retrieved_at_utc": v1.utc_now(),
        "request_errors": pair["request_errors"],
        "successful_endpoints": pair.get("successful_endpoints", []),
        "api_retrieval_certified": bool(pair.get("successful_endpoints")),
    }
    record["evidence_content_sha256"] = record_content_hash(record)
    return record


def finalize_event_records(
    records: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    valid, errors, _ = validate_settled_event(records)
    finalized: list[dict[str, Any]] = []
    for original in records:
        row = dict(original)
        row["event_validation_status"] = "pass" if valid else "fail"
        row["event_validation_errors"] = errors
        stable = canonical_evidence(row)
        stable.pop("evidence_content_sha256", None)
        row["evidence_content_sha256"] = v1.object_sha256(stable)
        finalized.append(row)
    return finalized


def enumeration_record(
    station: dict[str, Any],
    selected: dict[str, dict[str, Any]],
    endpoint_errors: list[dict[str, str]],
    policy_hash: str,
    collector_hash: str,
) -> dict[str, Any]:
    in_window = []
    for ticker, item in sorted(selected.items()):
        day = v1.event_date(str(item["market"].get("event_ticker") or ""))
        if station["holdout_start"] <= day <= station["holdout_end"]:
            in_window.append(
                {
                    "market_ticker": ticker,
                    "event_ticker": item["market"].get("event_ticker"),
                    "event_date": day,
                    "market_record_sha256": v1.object_sha256(item["market"]),
                    "source_endpoint": item["endpoint"],
                }
            )
    core = {
        "evidence_schema_version": SCHEMA_VERSION,
        "record_type": ENUMERATION_TYPE,
        "station": station["station"],
        "series_ticker": station["series_ticker"],
        "holdout_start": station["holdout_start"],
        "holdout_end": station["holdout_end"],
        "market_index": in_window,
        "market_count": len(in_window),
        "endpoints_attempted": list(v1.MARKET_ENDPOINTS),
        "endpoint_errors": endpoint_errors,
        "enumeration_verified": not endpoint_errors,
        "policy_canonical_sha256": policy_hash,
        "collector_normalized_sha256": collector_hash,
    }
    core["evidence_content_sha256"] = v1.object_sha256(core)
    return {**core, "retrieved_at_utc": v1.utc_now()}


def canonical_evidence(record: dict[str, Any]) -> dict[str, Any]:
    return {
        key: value
        for key, value in record.items()
        if key != "retrieved_at_utc"
    }


def record_content_hash(record: dict[str, Any]) -> str:
    stable = canonical_evidence(record)
    stable.pop("evidence_content_sha256", None)
    return v1.object_sha256(stable)


def evidence_rank(record: dict[str, Any]) -> tuple[str, str, str]:
    """Rank only by authoritative and retrieval time, never by outcome."""

    return (
        str(record.get("updated_time") or record.get("retrieved_at_utc") or ""),
        str(record.get("retrieved_at_utc") or ""),
        str(record.get("evidence_content_sha256") or ""),
    )


def canonicalize_evidence(
    records: list[dict[str, Any]],
    policy_hash: str,
    collector_hash: str,
) -> list[dict[str, Any]]:
    current = [
        row
        for row in records
        if row.get("policy_canonical_sha256") == policy_hash
        and row.get("collector_normalized_sha256") == collector_hash
        and row.get("record_type") in {RECORD_TYPE, ENUMERATION_TYPE}
    ]
    grouped: dict[tuple[str, str, str], list[dict[str, Any]]] = {}
    for row in current:
        if row["record_type"] == ENUMERATION_TYPE:
            key = (ENUMERATION_TYPE, str(row.get("station") or ""), "")
        else:
            key = (
                RECORD_TYPE,
                str(row.get("station") or ""),
                str(row.get("market_ticker") or ""),
            )
        grouped.setdefault(key, []).append(row)
    canonical: list[dict[str, Any]] = []
    for key, rows in sorted(grouped.items()):
        by_rank: dict[tuple[str, str], set[str]] = {}
        for row in rows:
            rank = evidence_rank(row)[:2]
            by_rank.setdefault(rank, set()).add(record_content_hash(row))
        conflicts = [
            rank for rank, hashes in by_rank.items() if len(hashes) > 1
        ]
        if conflicts:
            raise RuntimeError(
                f"conflicting quote evidence at the same version for {key}: "
                f"{conflicts}"
            )
        canonical.append(canonical_evidence(max(rows, key=evidence_rank)))
    return canonical


def market_records(canonical: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [row for row in canonical if row.get("record_type") == RECORD_TYPE]


def materialize_quotes(canonical: list[dict[str, Any]]) -> pd.DataFrame:
    rows: list[dict[str, Any]] = []
    grouped: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for record in market_records(canonical):
        grouped.setdefault(
            (str(record["station"]), str(record["event_date"])), []
        ).append(record)
    for records in grouped.values():
        if (
            any(row.get("event_validation_status") != "pass" for row in records)
            or any(row.get("quote_status") != "ok" for row in records)
            or len(
                {
                    (row.get("decision_ts"), row.get("execution_ts"))
                    for row in records
                }
            )
            != 1
        ):
            continue
        for record in records:
            if record.get("strike_type") != "between":
                continue
            row = {column: record.get(column) for column in QUOTE_COLUMNS}
            row["bracket_ticker"] = record["market_ticker"]
            row["decision_time"] = record["decision_time_utc"]
            row["signal_time"] = record["decision_time_utc"]
            row["execution_time"] = record["execution_time_utc"]
            row["actual_temp"] = record["expiration_value"]
            row["signal_end_period_ts"] = (
                record.get("signal_candle") or {}
            ).get("end_period_ts")
            row["execution_end_period_ts"] = (
                record.get("execution_candle") or {}
            ).get("end_period_ts")
            row["signal_yes_mid"] = (
                float(record["signal_yes_bid"])
                + float(record["signal_yes_ask"])
            ) / 2
            row["execution_yes_mid"] = (
                float(record["execution_yes_bid"])
                + float(record["execution_yes_ask"])
            ) / 2
            row["execution_spread"] = (
                float(record["execution_yes_ask"])
                - float(record["execution_yes_bid"])
            )
            rows.append(row)
    frame = pd.DataFrame(rows, columns=QUOTE_COLUMNS)
    if not frame.empty:
        frame = frame.sort_values(
            ["station", "event_date", "market_ticker"], kind="stable"
        ).reset_index(drop=True)
    return frame


def expected_station_dates(
    stations: list[dict[str, Any]],
) -> list[dict[str, str]]:
    return [
        {
            "station": station["station"],
            "series_ticker": station["series_ticker"],
            "event_date": day.strftime("%Y-%m-%d"),
        }
        for station in stations
        for day in pd.date_range(
            station["holdout_start"], station["holdout_end"], freq="D"
        )
    ]


def build_coverage(
    expected: list[dict[str, str]],
    canonical: list[dict[str, Any]],
) -> pd.DataFrame:
    enumerations = {
        row["station"]: row
        for row in canonical
        if row.get("record_type") == ENUMERATION_TYPE
    }
    grouped: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for row in market_records(canonical):
        grouped.setdefault((row["station"], row["event_date"]), []).append(row)
    rows: list[dict[str, Any]] = []
    for item in expected:
        key = (item["station"], item["event_date"])
        records = grouped.get(key, [])
        enumeration = enumerations.get(item["station"], {})
        index_tickers = {
            row["market_ticker"]
            for row in enumeration.get("market_index", [])
            if row.get("event_date") == item["event_date"]
        }
        record_tickers = {row["market_ticker"] for row in records}
        enumeration_verified = bool(
            enumeration.get("enumeration_verified")
            and index_tickers
            and index_tickers == record_tickers
        )
        settled = sum(
            str(row.get("result") or "").lower() in {"yes", "no"}
            for row in records
        )
        exact = sum(row.get("quote_status") == "ok" for row in records)
        schedules = sum(bool(row.get("schedule_verified")) for row in records)
        stations_ok = sum(
            bool(row.get("settlement_station_verified")) for row in records
        )
        yes_results = sum(
            str(row.get("result") or "").lower() == "yes" for row in records
        )
        values = {
            numeric(row.get("expiration_value"))
            for row in records
            if numeric(row.get("expiration_value")) is not None
        }
        timestamps = {
            (row.get("decision_ts"), row.get("execution_ts")) for row in records
        }
        event_valid = bool(
            records
            and all(
                row.get("event_validation_status") == "pass" for row in records
            )
        )
        api_certified = bool(
            records
            and all(row.get("api_retrieval_certified") for row in records)
        )
        hard_pass = bool(
            enumeration_verified and event_valid and api_certified
        )
        analysis_eligible = bool(hard_pass and exact == len(records))
        spreads = [
            float(row["execution_yes_ask"])
            - float(row["execution_yes_bid"])
            for row in records
            if row.get("execution_yes_ask") is not None
            and row.get("execution_yes_bid") is not None
        ]
        if not enumeration_verified:
            status = "enumeration_or_event_missing"
        elif not event_valid:
            status = "contract_or_settlement_invalid"
        elif not analysis_eligible:
            status = "exact_quotes_incomplete"
        else:
            status = "complete"
        rows.append(
            {
                **item,
                "event_ticker": (
                    next(iter({row["event_ticker"] for row in records}), "")
                ),
                "enumeration_verified": enumeration_verified,
                "enumerated_markets": len(records),
                "settled_markets": settled,
                "exact_quote_markets": exact,
                "missing_exact_quote_markets": len(records) - exact,
                "schedule_verified_markets": schedules,
                "station_verified_markets": stations_ok,
                "yes_results": yes_results,
                "expiration_value": (
                    next(iter(values)) if len(values) == 1 else None
                ),
                "event_volume": sum(
                    numeric(row.get("volume")) or 0 for row in records
                ),
                "event_open_interest": sum(
                    numeric(row.get("open_interest")) or 0 for row in records
                ),
                "min_execution_spread": min(spreads) if spreads else None,
                "all_markets_share_timestamps": len(timestamps) == 1,
                "settlement_consistent": event_valid,
                "api_retrieval_certified": api_certified,
                "hard_validation_pass": hard_pass,
                "analysis_eligible": analysis_eligible,
                "status": status,
            }
        )
    return pd.DataFrame(rows, columns=COVERAGE_COLUMNS)


def integrity_paths(output_dir: Path) -> dict[str, Path]:
    return {
        "raw": output_dir / "geographic_holdout_v2_evidence.raw.jsonl",
        "canonical": (
            output_dir / "geographic_holdout_v2_evidence.canonical.jsonl"
        ),
        "quotes": output_dir / "geographic_holdout_v2_quotes.csv",
        "coverage": output_dir / "geographic_holdout_v2_coverage.csv",
        "manifest": output_dir / "geographic_holdout_v2_manifest.json",
    }


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--policy", type=Path, default=DEFAULT_POLICY)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    parser.add_argument("--delay", type=float, default=0.08)
    parser.add_argument("--timeout", type=float, default=60)
    parser.add_argument("--retries", type=int, default=8)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    if args.delay < 0 or args.timeout <= 0 or args.retries < 1:
        raise ValueError("invalid request controls")
    policy_path = args.policy.resolve()
    policy, stations = load_policy(policy_path)
    policy_hash = v1.object_sha256(policy)
    collector_hash = v1.normalized_file_sha256(Path(__file__).resolve())
    expected_collector_hash = policy[
        "implementation_hashes_normalized_sha256"
    ]["scripts/research/collect_geographic_holdout_quotes_v2.py"]
    if (
        expected_collector_hash == "PENDING_LOCK"
        or collector_hash != expected_collector_hash
    ):
        raise RuntimeError("collector does not match the locked v2 policy")
    paths = integrity_paths(args.output_dir.resolve())
    args.output_dir.mkdir(parents=True, exist_ok=True)
    prior = v1.read_jsonl(paths["raw"])
    completed = {
        (
            str(row.get("station") or ""),
            str(row.get("market_ticker") or ""),
        )
        for row in prior
        if row.get("record_type") == RECORD_TYPE
        and row.get("policy_canonical_sha256") == policy_hash
        and row.get("collector_normalized_sha256") == collector_hash
        and row.get("quote_status") in TERMINAL_QUOTE_STATUSES
        and row.get("api_retrieval_certified") is True
        and row.get("event_validation_status") in {"pass", "fail"}
    }

    session = requests.Session()
    session.headers.update(
        {
            "Accept": "application/json",
            "User-Agent": "kalshi-weather-research/geographic-v2",
        }
    )
    for station in stations:
        endpoint_rows: dict[str, list[dict[str, Any]]] = {}
        station_errors: list[dict[str, str]] = []
        for endpoint in v1.MARKET_ENDPOINTS:
            rows, error = v1.paginated_markets(
                session,
                BASE_URL,
                endpoint,
                station["series_ticker"],
                args.timeout,
                args.retries,
                args.delay,
            )
            endpoint_rows[endpoint] = rows
            if error:
                station_errors.append({"endpoint": endpoint, "error": error})
        selected = v1.select_markets(endpoint_rows)
        v1.append_jsonl(
            paths["raw"],
            enumeration_record(
                station,
                selected,
                station_errors,
                policy_hash,
                collector_hash,
            ),
        )
        selected_by_day: dict[str, list[tuple[str, dict[str, Any]]]] = {}
        for ticker, item in selected.items():
            day = v1.event_date(str(item["market"].get("event_ticker") or ""))
            if not (
                day
                and station["holdout_start"] <= day <= station["holdout_end"]
            ):
                continue
            selected_by_day.setdefault(day, []).append((ticker, item))
        for day, selected_event in sorted(selected_by_day.items()):
            # Resume at event granularity. Event validation depends on the
            # complete ladder, so a partially completed event is recollected
            # in full instead of validating a surviving subset.
            if all(
                (station["station"], ticker) in completed
                for ticker, _ in selected_event
            ):
                continue
            records: list[dict[str, Any]] = []
            for ticker, item in sorted(selected_event):
                times = contractual_times(
                    day,
                    station["timezone"],
                    str(policy["contractual_last_trading_time_local"]),
                    int(policy["signal_offset_seconds"]),
                    int(policy["execution_offset_seconds"]),
                )
                pair = exact_candle_pair_v2(
                    session,
                    BASE_URL,
                    station["series_ticker"],
                    ticker,
                    int(times["decision_ts"]),
                    args.timeout,
                    args.retries,
                    args.delay,
                )
                records.append(
                    market_record(
                        station,
                        day,
                        item,
                        pair,
                        policy,
                        policy_hash,
                        collector_hash,
                    )
                )
            for row in finalize_event_records(records):
                v1.append_jsonl(paths["raw"], row)
                if args.delay:
                    time.sleep(args.delay)

    all_raw = v1.read_jsonl(paths["raw"])
    canonical = canonicalize_evidence(
        all_raw, policy_hash, collector_hash
    )
    v1.atomic_write_jsonl(paths["canonical"], canonical)
    quotes = materialize_quotes(canonical)
    v1.atomic_write_csv(paths["quotes"], quotes)
    coverage = build_coverage(expected_station_dates(stations), canonical)
    v1.atomic_write_csv(paths["coverage"], coverage)

    dataset_complete = bool(
        len(coverage)
        and coverage["hard_validation_pass"].astype(bool).all()
        and all(
            row.get("api_retrieval_certified") is True
            for row in canonical
            if row.get("record_type") == RECORD_TYPE
        )
        and sum(
            not row.get("enumeration_verified", False)
            for row in canonical
            if row.get("record_type") == ENUMERATION_TYPE
        )
        == 0
    )
    manifest = {
        "manifest_schema_version": SCHEMA_VERSION,
        "generated_at_utc": v1.utc_now(),
        "dataset_complete": dataset_complete,
        "analysis_eligible_station_dates": int(
            coverage["analysis_eligible"].astype(bool).sum()
        ),
        "expected_station_dates": len(coverage),
        "uncertified_api_market_records": sum(
            row.get("api_retrieval_certified") is not True
            for row in canonical
            if row.get("record_type") == RECORD_TYPE
        ),
        "policy_file_sha256": v1.file_sha256(policy_path),
        "policy_normalized_sha256": v1.normalized_file_sha256(policy_path),
        "policy_canonical_sha256": policy_hash,
        "collector_normalized_sha256": collector_hash,
        "raw_evidence_sha256": v1.file_sha256(paths["raw"]),
        "canonical_evidence_sha256": v1.file_sha256(paths["canonical"]),
        "quotes_csv_sha256": v1.file_sha256(paths["quotes"]),
        "coverage_csv_sha256": v1.file_sha256(paths["coverage"]),
        "source": "Kalshi public Trade API v2",
        "decision_source": "contractual_event_date_local_23_59",
        "api_close_time_used_for_decision": False,
        "execution_offset_seconds": int(policy["execution_offset_seconds"]),
        "nearby_candle_substitution": False,
    }
    v1.atomic_write_json(paths["manifest"], manifest)
    print(json.dumps(manifest, indent=2, sort_keys=True))
    return 0 if dataset_complete else 2


if __name__ == "__main__":
    raise SystemExit(main())
