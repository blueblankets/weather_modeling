"""Independent final audit/report generator for pre-2026 Kalshi candle recovery.

This auditor deliberately does not import the collector or normalizer.  It
re-opens the append-only terminal ledger and content-addressed raw objects,
recomputes hashes/counts/timestamp constraints, checks the independent 2024
Kalshi public-docs S3 representation, checks the preserved 2025 KLAX T-24h
artifact when overlap is available, and writes compact committed audit files.

The large raw and normalized datasets remain outside Git.
"""

from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import json
import math
import re
import subprocess
from collections import Counter, defaultdict
from datetime import date, datetime, time as wall_time, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any, Iterable
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo


FINAL_STATUSES = {"accepted", "accepted_with_empty_candles", "genuine_no_markets"}
ACCEPTED_STATUSES = {"accepted", "accepted_with_empty_candles"}
KALSHI_API_BASE = "https://external-api.kalshi.com/trade-api/v2"
KALSHI_PUBLIC_DOCS_BASE = "https://kalshi-public-docs.s3.amazonaws.com/reporting"
EXPECTED_T24_SHA256 = "195f2ee284b23f66eba170fb5008565f42dfee727e6035045f54575626f45d82"
EXPECTED_2026_COLUMNS = [
    "city", "nws_station", "series_ticker", "event_date", "event_ticker", "bracket_ticker",
    "strike_type", "floor_strike", "cap_strike", "candle_ts_utc", "end_period_ts",
    "yes_bid_open", "yes_bid_high", "yes_bid_low", "yes_bid_close",
    "yes_ask_open", "yes_ask_high", "yes_ask_low", "yes_ask_close", "midpoint",
    "trade_open", "trade_high", "trade_low", "trade_close", "trade_volume", "actual_temp", "result",
]
EXTRA_NORMALIZED_COLUMNS = [
    "open_interest", "candle_interval_min", "source_type", "source_candle_response_sha256",
    "source_market_response_sha256", "source_acquired_at_utc",
]
NORMALIZED_COLUMNS = EXPECTED_2026_COLUMNS + EXTRA_NORMALIZED_COLUMNS
CITY = {
    "KATL": "Atlanta", "KAUS": "Austin", "KBOS": "Boston", "KDCA": "Washington DC",
    "KDEN": "Denver", "KDFW": "Dallas", "KHOU": "Houston", "KLAS": "Las Vegas",
    "KLAX": "Los Angeles", "KMDW": "Chicago", "KMIA": "Miami", "KMSP": "Minneapolis",
    "KMSY": "New Orleans", "KNYC": "New York", "KOKC": "Oklahoma City",
    "KPHL": "Philadelphia", "KPHX": "Phoenix", "KSEA": "Seattle", "KSFO": "San Francisco",
}
STATION_TZ = {
    "KATL": "America/New_York", "KAUS": "America/Chicago", "KBOS": "America/New_York",
    "KDCA": "America/New_York", "KDEN": "America/Denver", "KDFW": "America/Chicago",
    "KHOU": "America/Chicago", "KLAS": "America/Los_Angeles", "KLAX": "America/Los_Angeles",
    "KMDW": "America/Chicago", "KMIA": "America/New_York", "KMSP": "America/Chicago",
    "KMSY": "America/Chicago", "KNYC": "America/New_York", "KOKC": "America/Chicago",
    "KPHL": "America/New_York", "KPHX": "America/Phoenix", "KSEA": "America/Los_Angeles",
    "KSFO": "America/Los_Angeles",
}
EVENT_DATE_RE = re.compile(r"-(\d{2})(JAN|FEB|MAR|APR|MAY|JUN|JUL|AUG|SEP|OCT|NOV|DEC)(\d{2})(?:-|$)")
MONTHS = {m: i for i, m in enumerate(("JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"), 1)}


def sha256_file(path: Path, block: int = 8 * 1024 * 1024) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while True:
            chunk = handle.read(block)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest()


def stable_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def independent_local_event_day_window(event_date: str, station: str) -> tuple[int, int]:
    tz = ZoneInfo(STATION_TZ[station])
    day = date.fromisoformat(event_date)
    start = datetime.combine(day, wall_time(0, 0), tzinfo=tz).astimezone(timezone.utc)
    end = datetime.combine(day, wall_time(23, 59), tzinfo=tz).astimezone(timezone.utc)
    return int(start.timestamp()), int(end.timestamp())


def iso_epoch(value: Any) -> int | None:
    text = str(value or "")
    if not text:
        return None
    try:
        return int(datetime.fromisoformat(text.replace("Z", "+00:00")).timestamp())
    except ValueError:
        return None


def read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def official_api_url_matches(value: Any, endpoint: str) -> bool:
    try:
        parsed = urlsplit(str(value or ""))
    except ValueError:
        return False
    return (
        parsed.scheme == "https"
        and parsed.netloc == "external-api.kalshi.com"
        and parsed.path == f"/trade-api/v2{endpoint}"
    )


def api_receipt_acquisition_metadata_ok(receipt: dict[str, Any]) -> bool:
    """Require the minimal acquisition metadata needed to substantiate provenance."""
    try:
        status = int(receipt.get("http_status", -1))
    except (TypeError, ValueError):
        return False
    acquired = str(receipt.get("acquired_at_utc") or "")
    try:
        datetime.fromisoformat(acquired.replace("Z", "+00:00"))
    except ValueError:
        return False
    return (
        status == 200
        and receipt.get("ok") is True
        and str(receipt.get("error") or "") == ""
    )


def read_latest_ledger(path: Path) -> tuple[dict[tuple[str, str, str], dict[str, Any]], dict[str, Any]]:
    latest: dict[tuple[str, str, str], dict[str, Any]] = {}
    latest_hashes: dict[tuple[str, str, str], str] = {}
    valid_lines = 0
    malformed_lines = 0
    duplicate_key_lines = 0
    exact_duplicate_key_lines = 0
    conflicting_duplicate_key_lines = 0
    conflicting_duplicate_samples: list[dict[str, Any]] = []
    with path.open("r", encoding="utf-8") as handle:
        for line in handle:
            if not line.strip():
                continue
            try:
                value = json.loads(line)
            except json.JSONDecodeError:
                malformed_lines += 1
                continue
            if not isinstance(value, dict):
                malformed_lines += 1
                continue
            key = (
                str(value.get("series_ticker") or ""),
                str(value.get("event_date") or ""),
                str(value.get("event_ticker") or ""),
            )
            if not all(key):
                malformed_lines += 1
                continue
            valid_lines += 1
            digest = hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
            if key in latest:
                duplicate_key_lines += 1
                if latest_hashes[key] == digest:
                    exact_duplicate_key_lines += 1
                else:
                    conflicting_duplicate_key_lines += 1
                    if len(conflicting_duplicate_samples) < 100:
                        conflicting_duplicate_samples.append({
                            "series_ticker": key[0],
                            "event_date": key[1],
                            "event_ticker": key[2],
                            "previous_sha256": latest_hashes[key],
                            "new_sha256": digest,
                        })
            latest[key] = value
            latest_hashes[key] = digest
    return latest, {
        "path": str(path),
        "bytes": path.stat().st_size,
        "sha256": sha256_file(path),
        "valid_json_records": valid_lines,
        "malformed_or_incomplete_lines_ignored": malformed_lines,
        "duplicate_event_key_records": duplicate_key_lines,
        "exact_duplicate_event_key_records": exact_duplicate_key_lines,
        "conflicting_duplicate_event_key_records": conflicting_duplicate_key_lines,
        "conflicting_duplicate_event_key_sample": conflicting_duplicate_samples,
        "latest_unique_event_records": len(latest),
        "integrity_pass": malformed_lines == 0 and conflicting_duplicate_key_lines == 0,
    }


def calendar_targets(path: Path) -> tuple[list[dict[str, str]], dict[str, Any]]:
    with path.open("r", encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    all_series = sorted({r["series_ticker"] for r in rows if r.get("series_ticker")})
    pre = [r for r in rows if "2024-01-01" <= r["event_date"] <= "2025-12-31"]
    targets = [r for r in pre if r["calendar_status"] == "event_present"]
    station_dates = {(r["station"], r["event_date"]) for r in targets}
    dates = {r["event_date"] for r in targets}
    series = Counter(r["series_ticker"] for r in targets)
    prefixes: dict[str, set[str]] = defaultdict(set)
    for row in targets:
        prefixes[row["series_ticker"]].add(row["event_prefix"])
    return targets, {
        "path": str(path),
        "bytes": path.stat().st_size,
        "sha256": sha256_file(path),
        "pre2026_calendar_rows_including_no-event_states": len(pre),
        "pre2026_event_targets": len(targets),
        "pre2026_event_station_dates": len(station_dates),
        "pre2026_event_calendar_dates": len(dates),
        "known_weather_series_in_calendar": len(all_series),
        "series_with_pre2026_events": sorted(series),
        "series_without_pre2026_events": sorted(set(all_series) - set(series)),
        "target_events_by_series": dict(sorted(series.items())),
        "event_prefixes_by_current_series": {k: sorted(v) for k, v in sorted(prefixes.items())},
    }


def parse_event_date_independent(ticker: str) -> str | None:
    match = EVENT_DATE_RE.search(ticker.upper())
    if not match:
        return None
    yy, mon, dd = match.groups()
    try:
        return datetime(2000 + int(yy), MONTHS[mon], int(dd), tzinfo=timezone.utc).date().isoformat()
    except ValueError:
        return None


def audit_calendar_source_manifest(raw_root: Path, calendar_csv: Path) -> dict[str, Any]:
    path = raw_root / "calendar_source_manifest.json"
    if not path.is_file():
        return {"present": False, "pass": False, "path": str(path)}
    manifest = read_json(path)
    receipts = list(manifest.get("source_page_receipts") or []) if isinstance(manifest, dict) else []
    failures: list[dict[str, Any]] = []
    checked = 0
    legacy_prefix_examples: list[dict[str, str]] = []
    seen_legacy: set[tuple[str, str]] = set()
    raw_pre2026_targets: set[tuple[str, str, str]] = set()
    for receipt in receipts:
        current_series = str(receipt.get("series_ticker") or "")
        request_params = receipt.get("request_params") or {}
        try:
            request_limit = int(request_params.get("limit", -1))
        except (TypeError, ValueError):
            request_limit = -1
        if (
            receipt.get("endpoint") != "/events"
            or not official_api_url_matches(receipt.get("url"), "/events")
            or not api_receipt_acquisition_metadata_ok(receipt)
            or str(request_params.get("series_ticker") or "") != current_series
            or str(request_params.get("status") or "") != "settled"
            or request_limit <= 0
        ):
            failures.append({"series_ticker": current_series, "error": "event-page route/request identity mismatch"})
            continue
        try:
            payload = load_raw(raw_root, receipt)
        except Exception as exc:
            failures.append({"series_ticker": receipt.get("series_ticker"), "error": f"{type(exc).__name__}: {exc}"})
            continue
        if not isinstance(payload, dict) or not isinstance(payload.get("events"), list):
            failures.append({"series_ticker": receipt.get("series_ticker"), "error": "raw event page lacks events list"})
            continue
        if int(receipt.get("event_count", -1)) != len(payload["events"]):
            failures.append({"series_ticker": receipt.get("series_ticker"), "error": "event_count mismatch"})
            continue
        checked += 1
        for event in payload["events"]:
            if not isinstance(event, dict):
                continue
            ticker = str(event.get("event_ticker") or "")
            returned_series = str(event.get("series_ticker") or "")
            prefix = ticker.split("-", 1)[0] if ticker else ""
            if current_series and returned_series and returned_series != current_series:
                failures.append({"series_ticker": current_series, "event_ticker": ticker, "error": f"returned series mismatch {returned_series}"})
            if ticker and current_series and prefix and prefix != current_series and (current_series, prefix) not in seen_legacy:
                seen_legacy.add((current_series, prefix))
                legacy_prefix_examples.append({"current_series": current_series, "legacy_event_prefix": prefix, "example_event_ticker": ticker})
            event_day = parse_event_date_independent(ticker)
            if current_series and event_day and "2024-01-01" <= event_day <= "2025-12-31":
                raw_pre2026_targets.add((current_series, event_day, ticker))
    calendar_hash_ok = str(manifest.get("calendar_sha256") or "") == sha256_file(calendar_csv)
    with calendar_csv.open("r", encoding="utf-8", newline="") as handle:
        calendar_rows = list(csv.DictReader(handle))
    calendar_target_set = {
        (r["series_ticker"], r["event_date"], r["event_ticker"])
        for r in calendar_rows
        if r.get("calendar_status") == "event_present"
        and "2024-01-01" <= r.get("event_date", "") <= "2025-12-31"
    }
    missing_from_calendar = sorted(raw_pre2026_targets - calendar_target_set)
    extra_in_calendar = sorted(calendar_target_set - raw_pre2026_targets)
    required_legacy = {
        ("KXHIGHAUS", "HIGHAUS"),
        ("KXHIGHCHI", "HIGHCHI"),
        ("KXHIGHMIA", "HIGHMIA"),
        ("KXHIGHNY", "HIGHNY"),
    }
    legacy_pairs = {(x["current_series"], x["legacy_event_prefix"]) for x in legacy_prefix_examples}
    required_legacy_present = required_legacy <= legacy_pairs
    return {
        "present": True,
        "path": str(path),
        "bytes": path.stat().st_size,
        "sha256": sha256_file(path),
        "source_page_receipts": len(receipts),
        "source_page_receipts_verified": checked,
        "failure_count": len(failures),
        "failure_sample": failures[:100],
        "calendar_hash_matches_manifest": calendar_hash_ok,
        "raw_pre2026_event_targets_reconstructed": len(raw_pre2026_targets),
        "calendar_pre2026_event_targets": len(calendar_target_set),
        "raw_events_missing_from_calendar_count": len(missing_from_calendar),
        "raw_events_missing_from_calendar_sample": [list(x) for x in missing_from_calendar[:100]],
        "calendar_events_absent_from_raw_pages_count": len(extra_in_calendar),
        "calendar_events_absent_from_raw_pages_sample": [list(x) for x in extra_in_calendar[:100]],
        "legacy_prefix_examples_from_hash_verified_event_pages": legacy_prefix_examples,
        "required_legacy_prefixes_proven": required_legacy_present,
        "pass": bool(receipts)
        and checked == len(receipts)
        and not failures
        and calendar_hash_ok
        and not missing_from_calendar
        and not extra_in_calendar
        and required_legacy_present,
    }


def resolve_content_addressed(raw_root: Path, receipt: dict[str, Any]) -> Path:
    digest = str(receipt.get("raw_response_sha256") or "")
    expected_bytes = receipt.get("raw_response_bytes")
    if len(digest) != 64:
        raise ValueError("missing/invalid raw SHA-256")
    candidate = raw_root / "raw" / "sha256" / digest[:2] / f"{digest}.json"
    if not candidate.is_file():
        supplied = Path(str(receipt.get("raw_response_path") or ""))
        candidate = supplied
    if not candidate.is_file():
        raise ValueError(f"raw object missing for {digest}")
    if expected_bytes is not None and candidate.stat().st_size != int(expected_bytes):
        raise ValueError(f"raw byte-count mismatch for {digest}")
    if sha256_file(candidate) != digest:
        raise ValueError(f"raw hash mismatch for {digest}")
    return candidate


def load_raw(raw_root: Path, receipt: dict[str, Any]) -> Any:
    path = resolve_content_addressed(raw_root, receipt)
    return json.loads(path.read_bytes())


def canonical_payload_hash(value: Any) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def _decimal(value: Any) -> Decimal | None:
    if value is None or value == "":
        return None
    try:
        out = Decimal(str(value))
    except InvalidOperation:
        return None
    return out if out.is_finite() else None


def _int_or(value: Any, default: int = -1) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def audit_terminals(
    targets: list[dict[str, str]],
    latest: dict[tuple[str, str, str], dict[str, Any]],
    raw_root: Path,
) -> tuple[dict[str, Any], dict[tuple[str, str, str], dict[str, Any]]]:
    status_counts: Counter[str] = Counter()
    missing_targets: list[dict[str, str]] = []
    nonterminal_targets: list[dict[str, Any]] = []
    raw_objects_checked: set[str] = set()
    raw_hash_failures: list[dict[str, Any]] = []
    metadata_failures: list[dict[str, Any]] = []
    duplicate_exact = 0
    duplicate_conflicting = 0
    timestamp_outside_request = 0
    timestamp_post_close = 0
    candle_count = 0
    empty_markets = 0
    empty_candle_markets = 0
    nonempty_candle_markets = 0
    quote_close_missing_rows = 0
    trade_close_missing_rows = 0
    zero_volume_rows = 0
    one_minute_steps = 0
    multi_minute_gaps = 0
    max_inter_candle_gap_seconds = 0
    accepted_events = 0
    accepted_station_dates: set[tuple[str, str]] = set()
    accepted_dates: set[str] = set()
    recovered_any_candle_station_dates: set[tuple[str, str]] = set()
    recovered_any_candle_dates: set[str] = set()
    usable_station_dates: set[tuple[str, str]] = set()
    usable_dates: set[str] = set()
    synchronized_candle_surface_station_dates: set[tuple[str, str]] = set()
    synchronized_candle_surface_dates: set[str] = set()
    synchronized_quote_surface_station_dates: set[tuple[str, str]] = set()
    synchronized_quote_surface_dates: set[str] = set()
    recovered_series_summary: dict[str, dict[str, Any]] = {}
    market_count = 0
    candle_keys: dict[tuple[str, str, str, int], str] = {}

    for target in targets:
        key = (target["series_ticker"], target["event_date"], target["event_ticker"])
        try:
            independently_derived_local_start_ts, independently_derived_local_end_ts = independent_local_event_day_window(
                target["event_date"], target["station"]
            )
        except (ValueError, KeyError) as exc:
            metadata_failures.append({
                "event_ticker": key[2],
                "error": f"cannot independently derive station-local event-day bounds: {exc}",
            })
            independently_derived_local_start_ts = None
            independently_derived_local_end_ts = None
        terminal = latest.get(key)
        if terminal is None:
            missing_targets.append({k: target[k] for k in ("series_ticker", "station", "event_date", "event_ticker")})
            continue
        status = str(terminal.get("terminal_status") or "")
        status_counts[status] += 1
        if status not in FINAL_STATUSES:
            nonterminal_targets.append({
                "series_ticker": key[0], "event_date": key[1], "event_ticker": key[2], "terminal_status": status,
            })
            continue
        enumeration = terminal.get("market_enumeration") or {}
        enum_params = enumeration.get("request_params") or {}
        expected_enum_endpoint = "/historical/markets"
        try:
            enum_limit = int(enum_params.get("limit", -1))
        except (TypeError, ValueError):
            enum_limit = -1
        if (
            enumeration.get("endpoint") != expected_enum_endpoint
            or not official_api_url_matches(enumeration.get("url"), expected_enum_endpoint)
            or not api_receipt_acquisition_metadata_ok(enumeration)
            or str(enum_params.get("event_ticker") or "") != key[2]
            or enum_limit <= 0
        ):
            metadata_failures.append({
                "event_ticker": key[2],
                "error": "market-enumeration route/request identity mismatch",
                "endpoint": enumeration.get("endpoint"),
                "url": enumeration.get("url"),
                "request_params": enum_params,
            })
        try:
            enumeration_path = resolve_content_addressed(raw_root, enumeration)
            raw_objects_checked.add(str(enumeration.get("raw_response_sha256")))
            enum_payload = json.loads(enumeration_path.read_bytes())
        except Exception as exc:
            raw_hash_failures.append({"event_ticker": key[2], "kind": "market_enumeration", "error": f"{type(exc).__name__}: {exc}"})
            continue
        if not isinstance(enum_payload, dict) or not isinstance(enum_payload.get("markets"), list):
            metadata_failures.append({"event_ticker": key[2], "error": "market enumeration payload lacks markets list"})
            continue
        enum_markets = enum_payload["markets"]
        if int(enumeration.get("market_count", -1)) != len(enum_markets):
            metadata_failures.append({"event_ticker": key[2], "error": "enumeration market_count mismatch"})
        if int(terminal.get("market_count", -1)) != len(enum_markets):
            metadata_failures.append({"event_ticker": key[2], "error": "terminal market_count mismatch"})
        if status == "genuine_no_markets":
            empty_markets += 1
            if enum_markets:
                metadata_failures.append({"event_ticker": key[2], "error": "genuine_no_markets but raw enumeration is nonempty"})
            continue
        stored_markets = list(terminal.get("markets") or [])
        if len(enum_markets) != 6:
            metadata_failures.append({"event_ticker": key[2], "error": f"expected six weather contracts, raw enumeration has {len(enum_markets)}"})
        expected_tickers = {str(m.get("ticker") or "") for m in enum_markets}
        stored_tickers = {str(m.get("market_ticker") or "") for m in stored_markets}
        if expected_tickers != stored_tickers or len(stored_markets) != len(enum_markets):
            metadata_failures.append({"event_ticker": key[2], "error": "market ticker set/count mismatch"})
        event_valid = True
        raw_market_by_ticker = {str(m.get("ticker") or ""): m for m in enum_markets}
        metadata_fields = (
            ("strike_type", "strike_type"),
            ("floor_strike", "floor_strike"),
            ("cap_strike", "cap_strike"),
            ("result", "result"),
            ("expiration_value", "expiration_value"),
            ("status_market", "status"),
            ("settlement_ts", "settlement_ts"),
            ("open_time", "open_time"),
            ("close_time", "close_time"),
        )
        results = [str(m.get("result") or "") for m in stored_markets]
        if len(stored_markets) != 6 or results.count("yes") != 1 or results.count("no") != 5:
            event_valid = False
            metadata_failures.append({"event_ticker": key[2], "error": f"settlement ladder is not one-yes/five-no: {dict(Counter(results))}"})
        local_total = 0
        event_nonempty_market_count = 0
        event_timestamp_sets: list[set[int]] = []
        event_two_sided_quote_timestamp_sets: list[set[int]] = []
        for market in stored_markets:
            market_count += 1
            raw_market = raw_market_by_ticker.get(str(market.get("market_ticker") or ""))
            if raw_market is None:
                event_valid = False
                metadata_failures.append({"event_ticker": key[2], "market_ticker": market.get("market_ticker"), "error": "stored market absent from raw enumeration"})
                continue
            for stored_field, raw_field in metadata_fields:
                if market.get(stored_field) != raw_market.get(raw_field):
                    event_valid = False
                    metadata_failures.append({
                        "event_ticker": key[2],
                        "market_ticker": market.get("market_ticker"),
                        "error": f"stored metadata mismatch for {stored_field}",
                        "stored": market.get(stored_field),
                        "raw": raw_market.get(raw_field),
                    })
            if market.get("status") not in {"ok", "ok_empty"}:
                event_valid = False
                metadata_failures.append({"event_ticker": key[2], "market_ticker": market.get("market_ticker"), "error": "embedded market status not terminal-ok"})
                continue
            expected_candle_endpoint = f"/historical/markets/{market.get('market_ticker')}/candlesticks"
            if (
                market.get("endpoint") != expected_candle_endpoint
                or not official_api_url_matches(market.get("url"), expected_candle_endpoint)
                or not api_receipt_acquisition_metadata_ok(market)
            ):
                event_valid = False
                metadata_failures.append({
                    "event_ticker": key[2],
                    "market_ticker": market.get("market_ticker"),
                    "error": "candlestick route identity mismatch",
                    "endpoint": market.get("endpoint"),
                    "url": market.get("url"),
                })
            try:
                candle_path = resolve_content_addressed(raw_root, market)
                raw_objects_checked.add(str(market.get("raw_response_sha256")))
                payload = json.loads(candle_path.read_bytes())
            except Exception as exc:
                event_valid = False
                raw_hash_failures.append({"event_ticker": key[2], "market_ticker": market.get("market_ticker"), "kind": "candles", "error": f"{type(exc).__name__}: {exc}"})
                continue
            candles = payload.get("candlesticks") if isinstance(payload, dict) else None
            if not isinstance(candles, list):
                event_valid = False
                metadata_failures.append({"event_ticker": key[2], "market_ticker": market.get("market_ticker"), "error": "candlestick payload malformed"})
                continue
            if candles:
                nonempty_candle_markets += 1
                event_nonempty_market_count += 1
            else:
                empty_candle_markets += 1
            if int(market.get("candle_count", -1)) != len(candles):
                event_valid = False
                metadata_failures.append({"event_ticker": key[2], "market_ticker": market.get("market_ticker"), "error": "candle_count mismatch"})
            raw_close_ts = iso_epoch(raw_market.get("close_time"))
            if raw_close_ts is None:
                event_valid = False
                metadata_failures.append({
                    "event_ticker": key[2],
                    "market_ticker": market.get("market_ticker"),
                    "error": "raw market close_time is missing or unparsable",
                })
                continue
            if independently_derived_local_start_ts is None or independently_derived_local_end_ts is None:
                event_valid = False
                continue
            if raw_close_ts < independently_derived_local_start_ts:
                event_valid = False
                metadata_failures.append({
                    "event_ticker": key[2],
                    "market_ticker": market.get("market_ticker"),
                    "error": "raw market close_time precedes independently derived local event day",
                    "raw_close_ts": raw_close_ts,
                    "local_start_ts": independently_derived_local_start_ts,
                })
                continue
            independently_derived_end_ts = min(independently_derived_local_end_ts, raw_close_ts)
            stored_start_ts = market.get("start_ts")
            stored_end_ts = market.get("end_ts")
            stored_close_ts = market.get("market_close_ts")
            if (
                stored_start_ts != independently_derived_local_start_ts
                or stored_end_ts != independently_derived_end_ts
                or stored_close_ts != raw_close_ts
            ):
                event_valid = False
                metadata_failures.append({
                    "event_ticker": key[2],
                    "market_ticker": market.get("market_ticker"),
                    "error": "stored timestamp bounds do not match independently derived local-day/raw-close bounds",
                    "stored": {
                        "start_ts": stored_start_ts,
                        "end_ts": stored_end_ts,
                        "market_close_ts": stored_close_ts,
                    },
                    "derived": {
                        "start_ts": independently_derived_local_start_ts,
                        "end_ts": independently_derived_end_ts,
                        "market_close_ts": raw_close_ts,
                    },
                })
            request_params = market.get("request_params") or {}
            try:
                request_start_ts = int(request_params.get("start_ts", -1))
                request_end_ts = int(request_params.get("end_ts", -1))
                request_period = int(request_params.get("period_interval", -1))
                stored_period = int(market.get("period_interval_minutes", -2))
            except (TypeError, ValueError):
                request_start_ts = request_end_ts = request_period = stored_period = -1
            if (
                request_start_ts != independently_derived_local_start_ts
                or request_end_ts != independently_derived_end_ts
                or request_period != 1
                or stored_period != 1
                or request_period != stored_period
            ):
                event_valid = False
                metadata_failures.append({
                    "event_ticker": key[2],
                    "market_ticker": market.get("market_ticker"),
                    "error": "recorded request_params do not match independently derived bounds/period",
                    "request_params": request_params,
                    "derived_start_ts": independently_derived_local_start_ts,
                    "derived_end_ts": independently_derived_end_ts,
                    "stored_period_interval_minutes": market.get("period_interval_minutes"),
                })
            seen_local: dict[int, str] = {}
            two_sided_quote_timestamps: set[int] = set()
            for candle in candles:
                ts = int(candle["end_period_ts"])
                digest = canonical_payload_hash(candle)
                previous = seen_local.get(ts)
                if previous is not None:
                    if previous == digest:
                        duplicate_exact += 1
                    else:
                        duplicate_conflicting += 1
                    event_valid = False
                else:
                    seen_local[ts] = digest
                identity = (key[0], key[2], str(market.get("market_ticker") or ""), ts)
                previous_global = candle_keys.get(identity)
                if previous_global is not None:
                    if previous_global == digest:
                        duplicate_exact += 1
                    else:
                        duplicate_conflicting += 1
                    event_valid = False
                else:
                    candle_keys[identity] = digest
                if ts < independently_derived_local_start_ts or ts > independently_derived_end_ts:
                    timestamp_outside_request += 1
                    event_valid = False
                if ts > raw_close_ts:
                    timestamp_post_close += 1
                    event_valid = False
                local_total += 1
                bid_close = (candle.get("yes_bid") or {}).get("close") if isinstance(candle, dict) else None
                ask_close = (candle.get("yes_ask") or {}).get("close") if isinstance(candle, dict) else None
                if bid_close is None or ask_close is None:
                    quote_close_missing_rows += 1
                else:
                    two_sided_quote_timestamps.add(ts)
                trade_close = (candle.get("price") or {}).get("close") if isinstance(candle, dict) else None
                if trade_close is None:
                    trade_close_missing_rows += 1
                volume = _decimal(candle.get("volume")) if isinstance(candle, dict) else None
                if volume == Decimal(0):
                    zero_volume_rows += 1
            ordered_ts = sorted(seen_local)
            event_timestamp_sets.append(set(ordered_ts))
            event_two_sided_quote_timestamp_sets.append(two_sided_quote_timestamps)
            for left, right in zip(ordered_ts, ordered_ts[1:]):
                gap = right - left
                max_inter_candle_gap_seconds = max(max_inter_candle_gap_seconds, gap)
                if gap == 60:
                    one_minute_steps += 1
                elif gap > 60:
                    multi_minute_gaps += 1
            first = min(seen_local) if seen_local else None
            last = max(seen_local) if seen_local else None
            if first != market.get("first_end_period_ts") or last != market.get("last_end_period_ts"):
                event_valid = False
                metadata_failures.append({"event_ticker": key[2], "market_ticker": market.get("market_ticker"), "error": "stored first/last timestamp mismatch"})
        if local_total != int(terminal.get("total_candles", -1)):
            event_valid = False
            metadata_failures.append({"event_ticker": key[2], "error": "terminal total_candles mismatch"})
        candle_count += local_total
        if event_valid:
            all_six_streams_nonempty = len(stored_markets) == 6 and event_nonempty_market_count == 6
            synchronized_candle_surface = bool(
                all_six_streams_nonempty
                and len(event_timestamp_sets) == 6
                and set.intersection(*event_timestamp_sets)
            )
            synchronized_quote_surface = bool(
                all_six_streams_nonempty
                and len(event_two_sided_quote_timestamp_sets) == 6
                and all(event_two_sided_quote_timestamp_sets)
                and set.intersection(*event_two_sided_quote_timestamp_sets)
            )
            accepted_events += 1
            accepted_station_dates.add((target["station"], target["event_date"]))
            accepted_dates.add(target["event_date"])
            series_value = recovered_series_summary.setdefault(key[0], {
                "series_ticker": key[0],
                "station": target["station"],
                "validated_events": 0,
                "market_contracts_checked": 0,
                "candles_checked": 0,
                "first_event_date": target["event_date"],
                "last_event_date": target["event_date"],
                "all_six_stream_nonempty_events": 0,
                "synchronized_candle_surface_events": 0,
                "synchronized_two_sided_quote_surface_events": 0,
            })
            series_value["validated_events"] += 1
            series_value["market_contracts_checked"] += len(stored_markets)
            series_value["candles_checked"] += local_total
            series_value["first_event_date"] = min(series_value["first_event_date"], target["event_date"])
            series_value["last_event_date"] = max(series_value["last_event_date"], target["event_date"])
            series_value["all_six_stream_nonempty_events"] += int(all_six_streams_nonempty)
            series_value["synchronized_candle_surface_events"] += int(synchronized_candle_surface)
            series_value["synchronized_two_sided_quote_surface_events"] += int(synchronized_quote_surface)
            if local_total > 0:
                recovered_any_candle_station_dates.add((target["station"], target["event_date"]))
                recovered_any_candle_dates.add(target["event_date"])
            if all_six_streams_nonempty:
                usable_station_dates.add((target["station"], target["event_date"]))
                usable_dates.add(target["event_date"])
                if synchronized_candle_surface:
                    synchronized_candle_surface_station_dates.add((target["station"], target["event_date"]))
                    synchronized_candle_surface_dates.add(target["event_date"])
                if synchronized_quote_surface:
                    synchronized_quote_surface_station_dates.add((target["station"], target["event_date"]))
                    synchronized_quote_surface_dates.add(target["event_date"])

    out = {
        "expected_event_targets": len(targets),
        "latest_ledger_records_for_targets": len(targets) - len(missing_targets),
        "terminal_status_counts": dict(sorted(status_counts.items())),
        "missing_target_count": len(missing_targets),
        "missing_targets_sample": missing_targets[:100],
        "nonterminal_target_count": len(nonterminal_targets),
        "nonterminal_targets_sample": nonterminal_targets[:100],
        "genuine_no_markets_events": empty_markets,
        "independently_validated_accepted_events": accepted_events,
        "independently_validated_station_dates": len(accepted_station_dates),
        "independently_validated_calendar_dates": len(accepted_dates),
        "independently_recovered_any_candle_station_dates": len(recovered_any_candle_station_dates),
        "independently_recovered_any_candle_calendar_dates": len(recovered_any_candle_dates),
        "independently_usable_station_dates": len(usable_station_dates),
        "independently_usable_calendar_dates": len(usable_dates),
        "independently_usable_station_date_keys": [f"{station}|{day}" for station, day in sorted(usable_station_dates)],
        "independently_usable_calendar_date_values": sorted(usable_dates),
        "independently_synchronized_candle_surface_station_dates": len(synchronized_candle_surface_station_dates),
        "independently_synchronized_candle_surface_calendar_dates": len(synchronized_candle_surface_dates),
        "independently_synchronized_quote_surface_station_dates": len(synchronized_quote_surface_station_dates),
        "independently_synchronized_quote_surface_calendar_dates": len(synchronized_quote_surface_dates),
        "independently_synchronized_quote_surface_station_date_keys": [
            f"{station}|{day}" for station, day in sorted(synchronized_quote_surface_station_dates)
        ],
        "independently_synchronized_quote_surface_calendar_date_values": sorted(synchronized_quote_surface_dates),
        "recovered_series_summary": [recovered_series_summary[key] for key in sorted(recovered_series_summary)],
        "market_responses_checked": market_count,
        "candles_checked": candle_count,
        "cadence_missingness": {
            "nonempty_candle_markets": nonempty_candle_markets,
            "successful_empty_candle_markets": empty_candle_markets,
            "one_minute_adjacent_steps": one_minute_steps,
            "multi_minute_gaps": multi_minute_gaps,
            "max_inter_candle_gap_seconds": max_inter_candle_gap_seconds,
            "rows_missing_bid_or_ask_close": quote_close_missing_rows,
            "rows_missing_trade_close": trade_close_missing_rows,
            "zero_volume_rows": zero_volume_rows,
            "strict_usable_definition": "station-date has at least one independently valid six-contract event for which all six contract candle responses are nonempty",
            "synchronized_quote_surface_definition": "station-date has at least one independently valid six-contract event with a common end_period_ts where all six contracts have both yes_bid.close and yes_ask.close",
        },
        "unique_raw_object_hashes_checked": len(raw_objects_checked),
        "raw_hash_failure_count": len(raw_hash_failures),
        "raw_hash_failures_sample": raw_hash_failures[:100],
        "metadata_failure_count": len(metadata_failures),
        "metadata_failures_sample": metadata_failures[:100],
        "exact_duplicate_candle_rows": duplicate_exact,
        "conflicting_duplicate_candle_rows": duplicate_conflicting,
        "timestamps_outside_request_window": timestamp_outside_request,
        "timestamps_after_market_close": timestamp_post_close,
        "all_expected_targets_terminal": not missing_targets and not nonterminal_targets,
        "all_raw_hashes_valid": not raw_hash_failures,
        "all_metadata_consistent": not metadata_failures,
        "all_candle_identities_unique": duplicate_exact == 0 and duplicate_conflicting == 0,
        "all_candle_timestamps_within_request_and_close": timestamp_outside_request == 0 and timestamp_post_close == 0,
    }
    return out, latest


def find_terminal(
    latest: dict[tuple[str, str, str], dict[str, Any]],
    series: str,
    day: str,
    event_ticker: str,
) -> dict[str, Any] | None:
    return latest.get((series, day, event_ticker))


def audit_s3_independent(raw_root: Path, latest: dict[tuple[str, str, str], dict[str, Any]]) -> dict[str, Any]:
    receipt_path = raw_root / "independent_sources" / "kalshi_public_docs_s3" / "market_data_2024-01-01.receipt.json"
    if not receipt_path.is_file():
        return {"status": "missing_independent_s3_receipt", "pass": False}
    receipt = read_json(receipt_path)
    expected_url = f"{KALSHI_PUBLIC_DOCS_BASE}/market_data_2024-01-01.json"
    provenance_ok = (
        receipt.get("url") == expected_url
        and int(receipt.get("status_code", -1)) == 200
        and str(receipt.get("sha256") or "") != ""
    )
    source = Path(str(receipt.get("path") or ""))
    if not source.is_file():
        source = receipt_path.parent / f"{receipt['sha256']}.json"
    hash_ok = source.is_file() and source.stat().st_size == int(receipt["bytes"]) and sha256_file(source) == receipt["sha256"]
    rows = json.loads(source.read_bytes()) if hash_ok else []
    ticker = "HIGHNY-24JAN01-B46.5"
    match = next((r for r in rows if r.get("ticker_name") == ticker), None)
    terminal = find_terminal(latest, "KXHIGHNY", "2024-01-01", "HIGHNY-24JAN01")
    market = None
    candles: list[dict[str, Any]] = []
    if terminal:
        market = next((m for m in terminal.get("markets", []) if m.get("market_ticker") == ticker), None)
        if market:
            try:
                payload = load_raw(raw_root, market)
                candles = list(payload.get("candlesticks") or []) if isinstance(payload, dict) else []
            except Exception:
                candles = []
    volume = sum((_decimal(c.get("volume")) or Decimal(0)) for c in candles)
    trade_values: list[Decimal] = []
    for candle in candles:
        price = candle.get("price") or {}
        for field in ("high", "low"):
            value = _decimal(price.get(field))
            if value is not None:
                trade_values.append(value)
    final_oi = None
    if candles:
        last = max(candles, key=lambda c: int(c["end_period_ts"]))
        final_oi = _decimal(last.get("open_interest"))
    recovered_high_cents = int(max(trade_values) * 100) if trade_values else None
    recovered_low_cents = int(min(trade_values) * 100) if trade_values else None
    checks = {
        "receipt_provenance_is_exact_official_url": provenance_ok,
        "source_hash_matches_receipt": hash_ok,
        "official_s3_row_found": match is not None,
        "recovered_market_found": market is not None,
        "daily_volume_matches": bool(match is not None and volume == Decimal(str(match.get("daily_volume")))),
        "trade_high_matches_cents": bool(match is not None and recovered_high_cents == int(match.get("high"))),
        "trade_low_matches_cents": bool(match is not None and recovered_low_cents == int(match.get("low"))),
        "final_open_interest_matches": bool(match is not None and final_oi == Decimal(str(match.get("open_interest")))),
    }
    return {
        "status": "checked",
        "source": "official Kalshi public-docs daily reporting JSON",
        "receipt_path": str(receipt_path),
        "source_sha256": receipt.get("sha256"),
        "market_ticker": ticker,
        "official_s3": match,
        "recovered": {
            "candles": len(candles),
            "sum_volume": str(volume),
            "trade_high_cents": recovered_high_cents,
            "trade_low_cents": recovered_low_cents,
            "final_open_interest": str(final_oi) if final_oi is not None else None,
        },
        "checks": checks,
        "pass": all(checks.values()),
    }


def normalize_timestamp_text(value: str) -> str:
    text = value.strip()
    if not text:
        return ""
    dt = datetime.strptime(text, "%Y-%m-%d %H:%M").replace(tzinfo=timezone.utc)
    return dt.strftime("%Y-%m-%d %H:%M")


def audit_t24_overlap(
    t24_path: Path,
    latest: dict[tuple[str, str, str], dict[str, Any]],
    raw_root: Path,
) -> dict[str, Any]:
    if not t24_path.is_file():
        return {"status": "missing_t24_file", "pass": False}
    t24_sha256 = sha256_file(t24_path)
    with t24_path.open("r", encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    events_cache: dict[tuple[str, str], tuple[dict[str, Any] | None, dict[str, list[dict[str, Any]]]]] = {}
    compared = 0
    ticker_missing = 0
    timestamp_missing = 0
    bid_mismatch = 0
    ask_mismatch = 0
    trade_mismatch = 0
    trade_comparable = 0
    expected_trade_without_exact_minute_trade = 0
    result_mismatch = 0
    temp_mismatch = 0
    skipped_blank_mid = 0
    mismatch_sample: list[dict[str, Any]] = []

    for row in rows:
        day = row.get("event_date", "")
        event = row.get("event_ticker", "")
        if not day or not event or day >= "2026-01-01":
            continue
        terminal = latest.get(("KXHIGHLAX", day, event))
        if terminal is None or terminal.get("terminal_status") not in ACCEPTED_STATUSES:
            ticker_missing += 1
            continue
        cache_key = (day, event)
        if cache_key not in events_cache:
            by_market: dict[str, list[dict[str, Any]]] = {}
            for market in terminal.get("markets", []):
                try:
                    payload = load_raw(raw_root, market)
                    by_market[str(market.get("market_ticker") or "")] = list(payload.get("candlesticks") or [])
                except Exception:
                    by_market[str(market.get("market_ticker") or "")] = []
            events_cache[cache_key] = (terminal, by_market)
        _, by_market = events_cache[cache_key]
        ticker = row.get("bracket_ticker", "")
        candles = by_market.get(ticker)
        if candles is None:
            ticker_missing += 1
            continue
        target_text = normalize_timestamp_text(row.get("candle_ts_utc", ""))
        if not target_text:
            skipped_blank_mid += 1
            continue
        target_ts = int(datetime.strptime(target_text, "%Y-%m-%d %H:%M").replace(tzinfo=timezone.utc).timestamp())
        candle = next((c for c in candles if int(c.get("end_period_ts", -1)) == target_ts), None)
        if candle is None:
            timestamp_missing += 1
            continue
        compared += 1
        bid = _decimal((candle.get("yes_bid") or {}).get("close"))
        ask = _decimal((candle.get("yes_ask") or {}).get("close"))
        trade = _decimal((candle.get("price") or {}).get("close"))
        expected_bid = _decimal(row.get("t24h_yes_bid"))
        expected_ask = _decimal(row.get("t24h_yes_ask"))
        expected_trade = _decimal(row.get("t24h_trade_price"))
        if expected_bid is not None and bid != expected_bid:
            bid_mismatch += 1
        if expected_ask is not None and ask != expected_ask:
            ask_mismatch += 1
        if expected_trade is not None:
            if trade is None:
                # The frozen source was a 60-minute aggregate. Its trade close is
                # the last trade anywhere in that hour, whereas the exact
                # one-minute candle ending at the same timestamp can legitimately
                # contain no trade at all. That case is not point-comparable.
                expected_trade_without_exact_minute_trade += 1
            else:
                trade_comparable += 1
                if trade != expected_trade:
                    trade_mismatch += 1
        market_meta = next((m for m in terminal.get("markets", []) if m.get("market_ticker") == ticker), {})
        if row.get("result") and str(market_meta.get("result") or "") != row.get("result"):
            result_mismatch += 1
        actual_values = sorted({str(m.get("expiration_value")) for m in terminal.get("markets", []) if m.get("expiration_value") not in (None, "")})
        expected_temp = _decimal(row.get("actual_temp"))
        got_temp = _decimal(actual_values[0]) if len(actual_values) == 1 else None
        if expected_temp is not None and got_temp != expected_temp:
            temp_mismatch += 1
        if len(mismatch_sample) < 25 and any((
            expected_bid is not None and bid != expected_bid,
            expected_ask is not None and ask != expected_ask,
            expected_trade is not None and trade is not None and trade != expected_trade,
        )):
            mismatch_sample.append({
                "event_ticker": event,
                "market_ticker": ticker,
                "candle_ts_utc": target_text,
                "expected_bid": str(expected_bid), "recovered_bid": str(bid),
                "expected_ask": str(expected_ask), "recovered_ask": str(ask),
                "expected_trade": str(expected_trade), "recovered_trade": str(trade),
            })
    value_mismatches = bid_mismatch + ask_mismatch + trade_mismatch + result_mismatch + temp_mismatch
    return {
        "status": "checked",
        "path": str(t24_path),
        "bytes": t24_path.stat().st_size,
        "sha256": t24_sha256,
        "expected_sha256": EXPECTED_T24_SHA256,
        "source_hash_matches_frozen_expected": t24_sha256 == EXPECTED_T24_SHA256,
        "source_rows": len(rows),
        "compared_exact_timestamp_rows": compared,
        "ticker_or_event_missing_rows": ticker_missing,
        "exact_timestamp_missing_rows": timestamp_missing,
        "blank_candle_timestamp_rows_skipped": skipped_blank_mid,
        "bid_close_mismatches": bid_mismatch,
        "ask_close_mismatches": ask_mismatch,
        "trade_close_mismatches": trade_mismatch,
        "trade_close_point_comparable_rows": trade_comparable,
        "frozen_60m_trade_close_without_exact_1m_trade": expected_trade_without_exact_minute_trade,
        "result_mismatches": result_mismatch,
        "actual_temp_mismatches": temp_mismatch,
        "mismatch_sample": mismatch_sample,
        "pass": t24_sha256 == EXPECTED_T24_SHA256 and compared > 0 and value_mismatches == 0,
        "note": "Frozen artifact used 60-minute candles nearest T-24h. Bid/ask closes are point-comparable at an exact shared end timestamp. A 60-minute trade close can be the last trade anywhere inside that hour, so when the exact one-minute endpoint candle has no trade that trade value is reported as aggregation-not-point-comparable rather than a mismatch. When both sources have a trade close at the shared endpoint, equality is required. Market total_volume is intentionally not compared to per-candle volume.",
    }


def audit_schema(normalized_root: Path, reference_2026_dir: Path) -> dict[str, Any]:
    reference_files = sorted(reference_2026_dir.glob("KXHIGH*_1min_2026.csv")) if reference_2026_dir.is_dir() else []
    reference_header: list[str] = []
    if reference_files:
        with reference_files[0].open("r", encoding="utf-8", newline="") as handle:
            reference_header = next(csv.reader(handle))
    normalized_files = sorted(normalized_root.glob("*_1min_pre2026.csv.gz")) if normalized_root.is_dir() else []
    normalized_headers: dict[str, list[str]] = {}
    normalized_hashes: list[dict[str, Any]] = []
    normalized_rows_scanned = 0
    normalized_timestamp_mismatches = 0
    normalized_non_minute_aligned = 0
    for path in normalized_files:
        with gzip.open(path, "rt", encoding="utf-8", newline="") as handle:
            reader = csv.DictReader(handle)
            normalized_headers[path.name] = list(reader.fieldnames or [])
            for row in reader:
                normalized_rows_scanned += 1
                try:
                    ts = int(row["end_period_ts"])
                except (KeyError, TypeError, ValueError):
                    normalized_timestamp_mismatches += 1
                    continue
                expected = datetime.fromtimestamp(ts, tz=timezone.utc).strftime("%Y-%m-%d %H:%M")
                if row.get("candle_ts_utc") != expected:
                    normalized_timestamp_mismatches += 1
                if ts % 60 != 0:
                    normalized_non_minute_aligned += 1
        normalized_hashes.append({"name": path.name, "bytes": path.stat().st_size, "sha256": sha256_file(path)})
    common_prefix_ok = bool(normalized_headers) and all(header[:len(EXPECTED_2026_COLUMNS)] == EXPECTED_2026_COLUMNS for header in normalized_headers.values())
    reference_ok = reference_header == EXPECTED_2026_COLUMNS
    return {
        "reference_2026_files": len(reference_files),
        "reference_header": reference_header,
        "reference_header_matches_locked_expected": reference_ok,
        "normalized_partition_count": len(normalized_files),
        "normalized_common_2026_columns_prefix_matches": common_prefix_ok,
        "normalized_rows_scanned": normalized_rows_scanned,
        "normalized_candle_ts_utc_end_period_ts_mismatches": normalized_timestamp_mismatches,
        "normalized_non_minute_aligned_end_period_ts": normalized_non_minute_aligned,
        "normalized_partitions": normalized_hashes,
        "semantic_mapping": {
            "timestamp": "historical end_period_ts -> identical integer end_period_ts; candle_ts_utc is its UTC minute rendering",
            "quotes": "historical yes_bid/yes_ask OHLC -> canonical yes_bid/yes_ask OHLC; no trade substitution",
            "trades": "historical price OHLC -> canonical trade OHLC; nulls remain null/blank",
            "volume": "historical candle volume -> canonical trade_volume",
            "open_interest": "retained as an extra field; never mapped into volume",
            "legacy_tickers": "exact historical event/market tickers preserved even when prefix differs from current series",
        },
        "pass": reference_ok and common_prefix_ok and normalized_timestamp_mismatches == 0 and normalized_non_minute_aligned == 0,
    }


def raw_ohlc(obj: Any, key: str) -> str:
    if not isinstance(obj, dict):
        return ""
    value = obj.get(key)
    if value is None and f"{key}_dollars" in obj:
        value = obj.get(f"{key}_dollars")
    return "" if value is None else str(value)


def raw_scalar(candle: dict[str, Any], key: str) -> str:
    value = candle.get(key)
    if value is None and f"{key}_fp" in candle:
        value = candle.get(f"{key}_fp")
    return "" if value is None else str(value)


def expected_midpoint(bid: str, ask: str) -> str:
    if not bid or not ask:
        return ""
    try:
        return f"{(Decimal(bid) + Decimal(ask)) / Decimal(2):.4f}"
    except InvalidOperation:
        return ""


def expected_normalized_row(
    terminal: dict[str, Any],
    raw_market: dict[str, Any],
    market_receipt: dict[str, Any],
    candle: dict[str, Any],
    actual_temp: str,
) -> dict[str, str]:
    ts = int(candle["end_period_ts"])
    bid = candle.get("yes_bid") or {}
    ask = candle.get("yes_ask") or {}
    price = candle.get("price") or {}
    bid_close = raw_ohlc(bid, "close")
    ask_close = raw_ohlc(ask, "close")
    station = str(terminal.get("station") or "")
    result = {
        "city": CITY.get(station, station),
        "nws_station": station,
        "series_ticker": str(terminal.get("series_ticker") or ""),
        "event_date": str(terminal.get("event_date") or ""),
        "event_ticker": str(terminal.get("event_ticker") or ""),
        "bracket_ticker": str(raw_market.get("ticker") or ""),
        "strike_type": str(raw_market.get("strike_type") or ""),
        "floor_strike": "" if raw_market.get("floor_strike") is None else str(raw_market.get("floor_strike")),
        "cap_strike": "" if raw_market.get("cap_strike") is None else str(raw_market.get("cap_strike")),
        "candle_ts_utc": datetime.fromtimestamp(ts, tz=timezone.utc).strftime("%Y-%m-%d %H:%M"),
        "end_period_ts": str(ts),
        "yes_bid_open": raw_ohlc(bid, "open"),
        "yes_bid_high": raw_ohlc(bid, "high"),
        "yes_bid_low": raw_ohlc(bid, "low"),
        "yes_bid_close": bid_close,
        "yes_ask_open": raw_ohlc(ask, "open"),
        "yes_ask_high": raw_ohlc(ask, "high"),
        "yes_ask_low": raw_ohlc(ask, "low"),
        "yes_ask_close": ask_close,
        "midpoint": expected_midpoint(bid_close, ask_close),
        "trade_open": raw_ohlc(price, "open"),
        "trade_high": raw_ohlc(price, "high"),
        "trade_low": raw_ohlc(price, "low"),
        "trade_close": raw_ohlc(price, "close"),
        "trade_volume": raw_scalar(candle, "volume"),
        "actual_temp": actual_temp,
        "result": str(raw_market.get("result") or ""),
        "open_interest": raw_scalar(candle, "open_interest"),
        "candle_interval_min": str(market_receipt.get("period_interval_minutes") or terminal.get("period_interval_minutes") or 1),
        "source_type": "official_kalshi_historical_candlestick_api",
        "source_candle_response_sha256": str(market_receipt.get("raw_response_sha256") or ""),
        "source_market_response_sha256": str((terminal.get("market_enumeration") or {}).get("raw_response_sha256") or ""),
        "source_acquired_at_utc": str(market_receipt.get("acquired_at_utc") or ""),
    }
    return result


def independent_event_temp(enum_markets: list[dict[str, Any]]) -> str:
    values = sorted({
        str(m.get("expiration_value")).strip()
        for m in enum_markets
        if m.get("expiration_value") not in (None, "")
    })
    return values[0] if len(values) == 1 else ""


def audit_normalized_binding(
    normalized_root: Path,
    raw_root: Path,
    latest: dict[tuple[str, str, str], dict[str, Any]],
) -> dict[str, Any]:
    accepted = [v for v in latest.values() if v.get("terminal_status") in ACCEPTED_STATUSES and v.get("event_date", "") < "2026-01-01"]
    by_series: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for terminal in accepted:
        by_series[str(terminal.get("series_ticker") or "")].append(terminal)
    for values in by_series.values():
        values.sort(key=lambda t: (str(t.get("event_date") or ""), str(t.get("event_ticker") or "")))

    expected_rows = 0
    actual_rows = 0
    field_mismatch_rows = 0
    missing_actual_rows = 0
    extra_actual_rows = 0
    mismatch_sample: list[dict[str, Any]] = []
    partitions_checked = 0

    for series, terminals in sorted(by_series.items()):
        path = normalized_root / f"{series}_1min_pre2026.csv.gz"
        if not path.is_file():
            # Count expected rows even when the whole partition is missing.
            local_missing = 0
            for terminal in terminals:
                for market in terminal.get("markets", []):
                    try:
                        payload = load_raw(raw_root, market)
                    except Exception:
                        continue
                    count = len(payload.get("candlesticks") or []) if isinstance(payload, dict) else 0
                    expected_rows += count
                    local_missing += count
            missing_actual_rows += local_missing
            continue
        partitions_checked += 1
        with gzip.open(path, "rt", encoding="utf-8", newline="") as handle:
            reader = csv.DictReader(handle)
            if list(reader.fieldnames or []) != NORMALIZED_COLUMNS:
                field_mismatch_rows += 1
                if len(mismatch_sample) < 25:
                    mismatch_sample.append({"series_ticker": series, "error": "normalized header mismatch"})
            for terminal in terminals:
                enum_payload = load_raw(raw_root, terminal.get("market_enumeration") or {})
                enum_markets = list(enum_payload.get("markets") or []) if isinstance(enum_payload, dict) else []
                raw_market_by_ticker = {str(m.get("ticker") or ""): m for m in enum_markets}
                actual_temp = independent_event_temp(enum_markets)
                for market in terminal.get("markets", []):
                    ticker = str(market.get("market_ticker") or "")
                    raw_market = raw_market_by_ticker.get(ticker)
                    if raw_market is None:
                        continue
                    payload = load_raw(raw_root, market)
                    candles = list(payload.get("candlesticks") or []) if isinstance(payload, dict) else []
                    for candle in candles:
                        expected_rows += 1
                        expected = expected_normalized_row(terminal, raw_market, market, candle, actual_temp)
                        actual = next(reader, None)
                        if actual is None:
                            missing_actual_rows += 1
                            continue
                        actual_rows += 1
                        differences = {
                            field: {"expected": expected.get(field, ""), "actual": actual.get(field, "")}
                            for field in NORMALIZED_COLUMNS
                            if expected.get(field, "") != actual.get(field, "")
                        }
                        if differences:
                            field_mismatch_rows += 1
                            if len(mismatch_sample) < 25:
                                mismatch_sample.append({
                                    "series_ticker": series,
                                    "event_ticker": terminal.get("event_ticker"),
                                    "market_ticker": ticker,
                                    "end_period_ts": candle.get("end_period_ts"),
                                    "differences": differences,
                                })
            for _ in reader:
                actual_rows += 1
                extra_actual_rows += 1
    return {
        "accepted_pre2026_events_bound": len(accepted),
        "partitions_checked": partitions_checked,
        "expected_rows_from_raw": expected_rows,
        "actual_rows_consumed": actual_rows,
        "field_mismatch_rows": field_mismatch_rows,
        "missing_actual_rows": missing_actual_rows,
        "extra_actual_rows": extra_actual_rows,
        "mismatch_sample": mismatch_sample,
        "pass": field_mismatch_rows == 0 and missing_actual_rows == 0 and extra_actual_rows == 0 and expected_rows == actual_rows,
    }


def audit_recovery_manifest_binding(
    manifest: dict[str, Any],
    manifest_path: Path,
    normalized_binding: dict[str, Any],
    schema: dict[str, Any],
    ledger_info: dict[str, Any],
    terminal_audit: dict[str, Any],
    raw_root: Path,
    calendar_sha256: str,
    accepted_2026_reference: dict[str, Any],
) -> dict[str, Any]:
    if not isinstance(manifest, dict) or not manifest:
        return {"present": False, "pass": False, "path": str(manifest_path)}
    actual_partitions = {
        item["name"]: {"bytes": item["bytes"], "sha256": item["sha256"]}
        for item in schema.get("normalized_partitions", [])
    }
    declared_partitions: dict[str, dict[str, Any]] = {}
    partition_failures: list[dict[str, Any]] = []
    for item in manifest.get("normalized_partitions", []):
        name = Path(str(item.get("path") or "")).name
        if not name:
            partition_failures.append({"error": "manifest partition lacks path/name", "partition": item})
            continue
        declared_partitions[name] = {
            "bytes": item.get("bytes"),
            "sha256": item.get("sha256"),
            "rows": item.get("rows"),
        }
        actual = actual_partitions.get(name)
        if actual is None:
            partition_failures.append({"name": name, "error": "partition absent from independent filesystem inventory"})
        elif int(item.get("bytes", -1)) != int(actual["bytes"]) or item.get("sha256") != actual["sha256"]:
            partition_failures.append({"name": name, "error": "partition byte/hash mismatch", "declared": declared_partitions[name], "actual": actual})
    undeclared = sorted(set(actual_partitions) - set(declared_partitions))
    if undeclared:
        partition_failures.append({"error": "normalized partitions exist but are absent from manifest", "names": undeclared})
    declared_rows = int(manifest.get("normalized_rows", -1))
    expected_rows = int(normalized_binding.get("expected_rows_from_raw", -2))
    actual_rows = int(normalized_binding.get("actual_rows_consumed", -3))
    ledger_hash_matches = str(manifest.get("terminal_ledger_sha256") or "") == str(ledger_info.get("sha256") or "")
    row_count_matches = declared_rows == expected_rows == actual_rows

    collection_summary = manifest.get("collection_manifest") or {}
    collection_path = Path(str(collection_summary.get("path") or ""))
    if not collection_path.is_absolute():
        collection_path = raw_root / collection_path.name
    collection_hash_matches = (
        collection_path.is_file()
        and str(collection_summary.get("sha256") or "") == sha256_file(collection_path)
    )
    collection_payload: dict[str, Any] = {}
    if collection_hash_matches:
        try:
            value = read_json(collection_path)
        except Exception:
            value = None
        if isinstance(value, dict):
            collection_payload = value
    terminal_status_counts = collection_payload.get("status_counts_this_pass") or {}
    terminal_status_total = sum(_int_or(v) for v in terminal_status_counts.values()) if isinstance(terminal_status_counts, dict) else -1
    terminal_only_statuses = (
        isinstance(terminal_status_counts, dict)
        and set(terminal_status_counts) <= {"accepted", "accepted_with_empty_candles", "genuine_no_markets"}
    )
    collection_scope_matches = bool(collection_payload) and all([
        collection_payload.get("source") == "official_kalshi_public_api",
        collection_payload.get("access") == "unauthenticated_read_only",
        collection_payload.get("calendar_sha256") == calendar_sha256,
        collection_payload.get("start_date") == "2024-01-01",
        collection_payload.get("end_date") == "2025-12-31",
        collection_payload.get("pre2026_only") is True,
        _int_or(collection_payload.get("period_interval_minutes")) == 1,
        _int_or(collection_payload.get("target_events")) == 4099,
        _int_or(collection_payload.get("terminal_complete_events_this_pass")) == 4099,
        terminal_status_total == 4099,
        terminal_only_statuses,
    ])
    collection_ledger_hash_matches = (
        str(collection_payload.get("terminal_ledger_sha256") or "") == str(ledger_info.get("sha256") or "")
        and str(collection_summary.get("terminal_ledger_sha256_at_collection_end") or "") == str(ledger_info.get("sha256") or "")
    )
    collection_candle_count_matches = (
        _int_or(collection_payload.get("reported_candles_this_pass"))
        == _int_or(terminal_audit.get("candles_checked"), -2)
    )
    collection_summary_fields = (
        "source", "access", "calendar_sha256", "start_date", "end_date", "market_cutoff_date",
        "pre2026_only", "period_interval_minutes", "target_events", "terminal_complete_events_this_pass",
        "status_counts_this_pass", "reported_candles_this_pass", "run_completed_at_utc",
    )
    collection_summary_matches_payload = bool(collection_payload) and all(
        collection_summary.get(field) == collection_payload.get(field) for field in collection_summary_fields
    )
    terminal_station_dates = set(terminal_audit.get("independently_usable_station_date_keys") or [])
    terminal_calendar_dates = set(terminal_audit.get("independently_usable_calendar_date_values") or [])
    terminal_sync_quote_station_dates = set(terminal_audit.get("independently_synchronized_quote_surface_station_date_keys") or [])
    terminal_sync_quote_calendar_dates = set(terminal_audit.get("independently_synchronized_quote_surface_calendar_date_values") or [])
    declared_usable_station_dates = int(manifest.get("usable_recovered_station_dates", -1))
    declared_usable_calendar_dates = int(manifest.get("usable_independent_calendar_dates", -1))
    declared_usable_counts_match = (
        declared_usable_station_dates == len(terminal_station_dates)
        and declared_usable_calendar_dates == len(terminal_calendar_dates)
    )
    declared_sync_quote_station_dates = int(manifest.get("strict_synchronized_quote_surface_station_dates", -1))
    declared_sync_quote_calendar_dates = int(manifest.get("strict_synchronized_quote_surface_calendar_dates", -1))
    declared_sync_quote_counts_match = (
        declared_sync_quote_station_dates == len(terminal_sync_quote_station_dates)
        and declared_sync_quote_calendar_dates == len(terminal_sync_quote_calendar_dates)
    )
    coverage_path = Path(str(manifest.get("coverage_csv") or ""))
    if not coverage_path.is_absolute():
        coverage_path = manifest_path.parent / coverage_path
    coverage_hash_matches = (
        coverage_path.is_file()
        and str(manifest.get("coverage_csv_sha256") or "") == sha256_file(coverage_path)
    )
    coverage_station_dates: set[str] = set()
    coverage_calendar_dates: set[str] = set()
    coverage_sync_quote_station_dates: set[str] = set()
    coverage_sync_quote_calendar_dates: set[str] = set()
    if coverage_hash_matches:
        with coverage_path.open("r", encoding="utf-8", newline="") as handle:
            for row in csv.DictReader(handle):
                if str(row.get("usable_recovered_station_date") or "").lower() == "true":
                    station = str(row.get("station") or "")
                    day = str(row.get("event_date") or "")
                    if station and day:
                        coverage_station_dates.add(f"{station}|{day}")
                        coverage_calendar_dates.add(day)
                if str(row.get("strict_synchronized_quote_surface_station_date") or "").lower() == "true":
                    station = str(row.get("station") or "")
                    day = str(row.get("event_date") or "")
                    if station and day:
                        coverage_sync_quote_station_dates.add(f"{station}|{day}")
                        coverage_sync_quote_calendar_dates.add(day)
    coverage_sets_match_terminal = (
        coverage_hash_matches
        and coverage_station_dates == terminal_station_dates
        and coverage_calendar_dates == terminal_calendar_dates
    )
    coverage_sync_quote_sets_match_terminal = (
        coverage_hash_matches
        and coverage_sync_quote_station_dates == terminal_sync_quote_station_dates
        and coverage_sync_quote_calendar_dates == terminal_sync_quote_calendar_dates
    )
    accepted_2026_earliest = str(accepted_2026_reference.get("earliest_event_date") or "")
    recovered_dates_strictly_pre2026 = all(day < "2026-01-01" for day in terminal_calendar_dates)
    disjoint_from_accepted_2026 = (
        recovered_dates_strictly_pre2026
        and bool(accepted_2026_earliest)
        and accepted_2026_earliest >= "2026-01-01"
    )
    return {
        "present": True,
        "path": str(manifest_path),
        "bytes": manifest_path.stat().st_size,
        "sha256": sha256_file(manifest_path),
        "declared_normalized_rows": declared_rows,
        "independent_expected_rows_from_raw": expected_rows,
        "independent_actual_normalized_rows": actual_rows,
        "row_count_matches": row_count_matches,
        "ledger_sha256_matches_final_audited_ledger": ledger_hash_matches,
        "collection_manifest_path": str(collection_path),
        "collection_manifest_hash_matches_normalizer_binding": collection_hash_matches,
        "collection_manifest_full_range_scope_matches": collection_scope_matches,
        "collection_manifest_ledger_sha_matches_final_audited_ledger": collection_ledger_hash_matches,
        "collection_manifest_candle_count_matches_independent_terminal_audit": collection_candle_count_matches,
        "collection_manifest_summary_matches_reloaded_payload": collection_summary_matches_payload,
        "declared_usable_station_dates": declared_usable_station_dates,
        "independent_usable_station_dates": len(terminal_station_dates),
        "declared_usable_calendar_dates": declared_usable_calendar_dates,
        "independent_usable_calendar_dates": len(terminal_calendar_dates),
        "declared_usable_counts_match_independent_terminal_sets": declared_usable_counts_match,
        "declared_synchronized_quote_station_dates": declared_sync_quote_station_dates,
        "independent_synchronized_quote_station_dates": len(terminal_sync_quote_station_dates),
        "declared_synchronized_quote_calendar_dates": declared_sync_quote_calendar_dates,
        "independent_synchronized_quote_calendar_dates": len(terminal_sync_quote_calendar_dates),
        "declared_synchronized_quote_counts_match_independent_terminal_sets": declared_sync_quote_counts_match,
        "coverage_csv_path": str(coverage_path),
        "coverage_csv_hash_matches_manifest": coverage_hash_matches,
        "coverage_usable_sets_match_independent_terminal_sets": coverage_sets_match_terminal,
        "coverage_synchronized_quote_sets_match_independent_terminal_sets": coverage_sync_quote_sets_match_terminal,
        "recovered_dates_strictly_pre2026": recovered_dates_strictly_pre2026,
        "accepted_2026_earliest_event_date": accepted_2026_earliest,
        "new_recovered_dates_disjoint_from_accepted_2026": disjoint_from_accepted_2026,
        "declared_partition_count": len(declared_partitions),
        "independent_partition_count": len(actual_partitions),
        "partition_failure_count": len(partition_failures),
        "partition_failures": partition_failures[:100],
        "pass": (
            row_count_matches
            and ledger_hash_matches
            and collection_hash_matches
            and collection_scope_matches
            and collection_ledger_hash_matches
            and collection_candle_count_matches
            and collection_summary_matches_payload
            and not partition_failures
            and declared_usable_counts_match
            and coverage_sets_match_terminal
            and declared_sync_quote_counts_match
            and coverage_sync_quote_sets_match_terminal
            and disjoint_from_accepted_2026
        ),
    }


def directory_inventory(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {"present": False, "path": str(path)}
    files = [p for p in path.rglob("*") if p.is_file()]
    return {
        "present": True,
        "path": str(path),
        "file_count": len(files),
        "total_bytes": sum(p.stat().st_size for p in files),
    }


def git_value(repo_root: Path, *args: str) -> str:
    try:
        return subprocess.check_output(["git", *args], cwd=repo_root, text=True).strip()
    except (OSError, subprocess.CalledProcessError):
        return ""


def build_source_inventory(
    repo_root: Path,
    raw_root: Path,
    calendar_info: dict[str, Any],
    terminal_audit: dict[str, Any],
    t24_path: Path,
    reference_2026_dir: Path,
) -> dict[str, Any]:
    workspace = repo_root.parents[1] if repo_root.parent.name == ".worktrees" else repo_root
    gce_zip = workspace / "data" / "external" / "legacy_gce_20260703" / "all_weather_data.zip"
    gce_dir = workspace / "data" / "external" / "legacy_gce_20260703" / "kalshi_1min"
    s3_dir = raw_root / "independent_sources" / "kalshi_public_docs_s3"
    s3_receipt = s3_dir / "market_data_2024-01-01.receipt.json"
    raw_objects = raw_root / "raw" / "sha256"
    s3_receipts = []
    if s3_dir.is_dir():
        for receipt_path in sorted(s3_dir.glob("market_data_*.receipt.json")):
            try:
                value = read_json(receipt_path)
            except Exception:
                continue
            if not isinstance(value, dict):
                continue
            s3_receipts.append({
                "receipt_name": receipt_path.name,
                "url": value.get("url"),
                "status_code": value.get("status_code"),
                "bytes": value.get("bytes"),
                "sha256": value.get("sha256"),
                "last_modified": (value.get("headers") or {}).get("last-modified"),
            })
    inventory = {
        "schema_version": 1,
        "git_branch": git_value(repo_root, "branch", "--show-current"),
        "git_head": git_value(repo_root, "rev-parse", "HEAD"),
        "primary_recovery": {
            "source": "official Kalshi public API historical candlestick endpoints",
            "access": "public unauthenticated read-only",
            "api_base": KALSHI_API_BASE,
            "routes": {
                "event_discovery": "/events?series_ticker={current_series}&status=settled&limit={n}&cursor={cursor}",
                "historical_cutoff": "/historical/cutoff",
                "markets_for_event": "/historical/markets?event_ticker={exact_event_ticker}&limit=1000",
                "one_minute_candles": "/historical/markets/{market_ticker}/candlesticks?start_ts={unix}&end_ts={unix}&period_interval=1",
            },
            "raw_root": directory_inventory(raw_root),
            "raw_content_addressed_store": directory_inventory(raw_objects),
            "calendar": calendar_info,
            "recovery_summary": {
                "terminal_status_counts": terminal_audit.get("terminal_status_counts"),
                "validated_events": terminal_audit.get("independently_validated_accepted_events"),
                "validated_station_dates": terminal_audit.get("independently_validated_station_dates"),
                "validated_calendar_dates": terminal_audit.get("independently_validated_calendar_dates"),
                "market_contract_responses_checked": terminal_audit.get("market_responses_checked"),
                "one_minute_candles_checked": terminal_audit.get("candles_checked"),
                "all_six_stream_usable_station_dates": terminal_audit.get("independently_usable_station_dates"),
                "all_six_stream_usable_calendar_dates": terminal_audit.get("independently_usable_calendar_dates"),
                "synchronized_two_sided_quote_surface_station_dates": terminal_audit.get("independently_synchronized_quote_surface_station_dates"),
                "synchronized_two_sided_quote_surface_calendar_dates": terminal_audit.get("independently_synchronized_quote_surface_calendar_dates"),
                "series": terminal_audit.get("recovered_series_summary"),
            },
            "normalized_field_set": NORMALIZED_COLUMNS,
        },
        "independent_official_s3": read_json(s3_receipt) if s3_receipt.is_file() else {"present": False},
        "independent_official_s3_directory": directory_inventory(s3_dir),
        "independent_official_s3_receipts": s3_receipts,
        "preserved_2025_t24": {
            "present": t24_path.is_file(),
            "path": str(t24_path),
            "bytes": t24_path.stat().st_size if t24_path.is_file() else None,
            "sha256": sha256_file(t24_path) if t24_path.is_file() else None,
        },
        "accepted_2026_comparison": directory_inventory(reference_2026_dir),
        "legacy_gce_zip": {
            "present": gce_zip.is_file(),
            "path": str(gce_zip),
            "bytes": gce_zip.stat().st_size if gce_zip.is_file() else None,
            "sha256": sha256_file(gce_zip) if gce_zip.is_file() else None,
        },
        "legacy_gce_extracted": directory_inventory(gce_dir),
        "cloud_compute_used": False,
        "credentials_required_for_recovery": False,
        "third_party_data_used_for_primary_recovery": False,
    }
    return inventory


def load_accepted_2026_reference_audit(repo_root: Path, reference_2026_dir: Path) -> dict[str, Any]:
    workspace = repo_root.parents[1] if repo_root.parent.name == ".worktrees" else repo_root
    sibling = workspace / ".worktrees" / "kalshi-calendar-coverage-expansion-v1" / "reports" / "research" / "kalshi_calendar_coverage_expansion_v1"
    missingness_path = sibling / "MISSINGNESS_AND_CONFLICTS.json"
    source_path = sibling / "SOURCE_INVENTORY.json"
    if not missingness_path.is_file():
        return {"present": False}
    missingness = read_json(missingness_path)
    source = read_json(source_path) if source_path.is_file() else {}
    coverage = source.get("coverage", {}) if isinstance(source, dict) else {}
    timestamp_sample_path = reference_2026_dir / "KXHIGHNY_1min_2026.csv"
    timestamp_sample_rows = 0
    timestamp_sample_mismatches = 0
    timestamp_sample_non_minute = 0
    timestamp_sample_hash = None
    if timestamp_sample_path.is_file():
        timestamp_sample_hash = sha256_file(timestamp_sample_path)
        with timestamp_sample_path.open("r", encoding="utf-8", newline="") as handle:
            reader = csv.DictReader(handle)
            for row in reader:
                timestamp_sample_rows += 1
                try:
                    ts = int(row.get("end_period_ts") or "")
                except ValueError:
                    timestamp_sample_mismatches += 1
                    continue
                if ts % 60 != 0:
                    timestamp_sample_non_minute += 1
                expected = datetime.fromtimestamp(ts, tz=timezone.utc).strftime("%Y-%m-%d %H:%M")
                if row.get("candle_ts_utc") != expected:
                    timestamp_sample_mismatches += 1
    timestamp_sample_pass = (
        timestamp_sample_rows > 0
        and timestamp_sample_mismatches == 0
        and timestamp_sample_non_minute == 0
    )
    return {
        "present": True,
        "source_audit_dir": str(sibling),
        "missingness_audit_sha256": sha256_file(missingness_path),
        "source_inventory_sha256": sha256_file(source_path) if source_path.is_file() else None,
        "raw_rows": missingness.get("raw_rows"),
        "station_dates": missingness.get("station_dates"),
        "exact_duplicate_rows": missingness.get("exact_duplicate_rows"),
        "record_conflict_count": len(missingness.get("record_conflicts") or []),
        "definition_conflict_count": len(missingness.get("definition_conflicts") or []),
        "rows_without_two_sided_close_quote": missingness.get("rows_without_two_sided_close_quote"),
        "calendar_dates": coverage.get("unique_calendar_dates"),
        "earliest_event_date": coverage.get("earliest_event_date"),
        "latest_event_date": coverage.get("latest_event_date"),
        "timestamp_semantics_sample": {
            "file": str(timestamp_sample_path),
            "sha256": timestamp_sample_hash,
            "rows_checked": timestamp_sample_rows,
            "candle_ts_utc_end_period_ts_mismatches": timestamp_sample_mismatches,
            "non_minute_aligned_end_period_ts": timestamp_sample_non_minute,
            "pass": timestamp_sample_pass,
        },
        "timestamp_sample_pass": timestamp_sample_pass,
        "note": "Independent accepted-2026 identity/normalization audit from the parallel calendar-coverage branch; compact facts copied here for parity comparison only.",
    }


def render_report(
    report_dir: Path,
    terminal_audit: dict[str, Any],
    calendar_info: dict[str, Any],
    calendar_source_audit: dict[str, Any],
    ledger_info: dict[str, Any],
    recovery_manifest: dict[str, Any],
    s3: dict[str, Any],
    t24: dict[str, Any],
    schema: dict[str, Any],
    normalized_binding: dict[str, Any],
    recovery_manifest_binding: dict[str, Any],
    accepted_2026_reference: dict[str, Any],
    source_inventory: dict[str, Any],
) -> None:
    usable_dates = int(recovery_manifest.get("usable_independent_calendar_dates") or 0)
    usable_station_dates = int(recovery_manifest.get("usable_recovered_station_dates") or 0)
    any_candle_dates = int(recovery_manifest.get("any_candle_recovered_calendar_dates") or 0)
    any_candle_station_dates = int(recovery_manifest.get("any_candle_recovered_station_dates") or 0)
    synchronized_quote_dates = int(recovery_manifest.get("strict_synchronized_quote_surface_calendar_dates") or 0)
    synchronized_quote_station_dates = int(recovery_manifest.get("strict_synchronized_quote_surface_station_dates") or 0)
    rows = int(recovery_manifest.get("normalized_rows") or 0)
    raw_bytes = int(source_inventory.get("primary_recovery", {}).get("raw_root", {}).get("total_bytes") or 0)
    series_table_lines = [
        "| Series | Station | Validated events | Contracts | Candles | Actual recovered date range | All-six streams | Synchronized quoted surface |",
        "| --- | --- | ---: | ---: | ---: | --- | ---: | ---: |",
    ]
    for item in terminal_audit.get("recovered_series_summary") or []:
        series_table_lines.append(
            f"| `{item.get('series_ticker')}` | `{item.get('station')}` | {int(item.get('validated_events') or 0):,} | "
            f"{int(item.get('market_contracts_checked') or 0):,} | {int(item.get('candles_checked') or 0):,} | "
            f"{item.get('first_event_date')} to {item.get('last_event_date')} | "
            f"{int(item.get('all_six_stream_nonempty_events') or 0):,} | "
            f"{int(item.get('synchronized_two_sided_quote_surface_events') or 0):,} |"
        )
    series_table = "\n".join(series_table_lines)
    normalized_field_text = ", ".join(f"`{field}`" for field in NORMALIZED_COLUMNS)
    series_without_pre2026 = ", ".join(f"`{value}`" for value in calendar_info.get("series_without_pre2026_events") or [])
    final_pass = all([
        calendar_source_audit.get("pass"),
        terminal_audit.get("all_expected_targets_terminal"),
        terminal_audit.get("all_raw_hashes_valid"),
        terminal_audit.get("all_metadata_consistent"),
        terminal_audit.get("all_candle_identities_unique"),
        terminal_audit.get("all_candle_timestamps_within_request_and_close"),
        ledger_info.get("integrity_pass") is True,
        s3.get("pass"),
        t24.get("pass"),
        schema.get("pass"),
        accepted_2026_reference.get("timestamp_sample_pass"),
        normalized_binding.get("pass"),
        recovery_manifest_binding.get("pass"),
    ])
    t24_note = (
        f"The preserved 2025 KLAX T-24h cross-check compared {t24.get('compared_exact_timestamp_rows', 0)} rows and "
        f"reported bid/ask/trade/result/temp mismatches of "
        f"{t24.get('bid_close_mismatches', 0)}/{t24.get('ask_close_mismatches', 0)}/{t24.get('trade_close_mismatches', 0)}/"
        f"{t24.get('result_mismatches', 0)}/{t24.get('actual_temp_mismatches', 0)}; "
        f"{t24.get('frozen_60m_trade_close_without_exact_1m_trade', 0)} frozen 60-minute trade closes were not point-comparable because the exact endpoint minute had no trade."
        if t24.get("status") == "checked" else "The preserved 2025 KLAX T-24h overlap check was not available."
    )
    text = f"""# Kalshi Pre-2026 Candle Recovery V1

Status: **{'PASS' if final_pass else 'INCOMPLETE / FAIL-CLOSED'}**.

## Executive answer

Authentic pre-2026 Kalshi weather candles **are recoverable directly from Kalshi**. The primary source is the official public, unauthenticated historical candlestick API: exact historical event tickers are discovered from the current `/events` series enumeration, historical markets are addressed by the returned event ticker, and one-minute candles are fetched from `/historical/markets/{{market_ticker}}/candlesticks`. These are **official Kalshi candles**, not reconstructed candles and not third-party copies.

For 2024-01-01 through 2025-12-31 the frozen expected calendar contains **{calendar_info['pre2026_event_targets']:,} events**, **{calendar_info['pre2026_event_station_dates']:,} station-dates**, and **{calendar_info['pre2026_event_calendar_dates']:,} independent calendar dates with at least one weather event**. Historical naming changes are preserved: current series can enumerate legacy event prefixes such as `HIGHAUS`, `HIGHCHI`, `HIGHMIA`, and `HIGHNY`; old tickers are never regenerated from the current series name.

The calendar contains **{calendar_info.get('known_weather_series_in_calendar', 0)} known weather series**. Exactly **{len(calendar_info.get('series_with_pre2026_events') or [])}** have events before 2026 and were recovered below; the other **{len(calendar_info.get('series_without_pre2026_events') or [])}** have no pre-2026 events in the authoritative event enumeration: {series_without_pre2026 or '(none)'}.

The completed normalized recovery contains **{rows:,} one-minute candle rows**. Recovery coverage is reported at multiple strengths rather than conflated: **{any_candle_station_dates:,} station-dates / {any_candle_dates:,} calendar dates** have at least some validated candle evidence; **{usable_station_dates:,} station-dates / {usable_dates:,} calendar dates** have at least one event with all six official contract candle streams nonempty and are the primary **recovery-usable** count; and **{synchronized_quote_station_dates:,} station-dates / {synchronized_quote_dates:,} calendar dates** satisfy the stronger condition of at least one common `end_period_ts` where all six contracts have two-sided close quotes. The local raw evidence store occupies **{raw_bytes:,} bytes** and every accepted object is bound to exact request identity, acquisition metadata, byte count, and SHA-256.

## Recovered series, stations, contracts, and fields

{series_table}

The independent terminal audit checked **{terminal_audit.get('market_responses_checked', 0):,} contract responses** and **{terminal_audit.get('candles_checked', 0):,} one-minute candles**. The normalized field set is: {normalized_field_text}.

## Provenance and independent validation

The frozen expected calendar is itself source-bound: **{calendar_source_audit.get('source_page_receipts_verified', 0):,}/{calendar_source_audit.get('source_page_receipts', 0):,}** paginated event-page receipts re-hash and parse cleanly, their `/events` route/request identities are checked, and the materialized calendar hash matches its source manifest. Historical market enumeration and candle receipts are likewise required to bind to the exact `/historical/markets` and `/historical/markets/{{ticker}}/candlesticks` routes with the expected event/ticker and one-minute request parameters. This is also the independent proof that current series enumeration returned legacy-prefix 2024 event tickers rather than the collector guessing them.

The independent official 2024 representation is Kalshi's public reporting object `market_data_2024-01-01.json`. For `HIGHNY-24JAN01-B46.5`, the recovered minute candles reproduce the S3 daily volume, trade high/low, and final open interest check: **{'PASS' if s3.get('pass') else 'FAIL'}**. This S3 object is a daily market-level reporting snapshot, not a candle export and is not mislabeled as one.

{t24_note} This overlap is a final hard gate once the complete recovery is audited: the frozen file hash must match, at least one exact timestamp overlap must compare, and all compared values must agree.

The exact former web candle-CSV request route could not be proven from retained public archives. Wayback preserved a `/market-data` page shell and routing metadata but not the lazy page component required to reconstruct the download implementation. The provable former `/market-data` backend is the daily S3 JSON reporting pattern; historical public code converted that JSON to CSV client-side. This negative UI finding does **not** limit recovery because the underlying official historical candlestick API remains live.

## Timestamp, quote, and schema semantics

Historical candle time is `end_period_ts`: it marks the **end of the candle period**, not its start. The independent audit checked **{terminal_audit.get('candles_checked', 0):,} candles** and found **{terminal_audit.get('timestamps_after_market_close', 0)} post-close timestamps** and **{terminal_audit.get('timestamps_outside_request_window', 0)} request-window violations**. Missing minutes and successful empty candle arrays remain missing; no forward, nearest, or synthetic fill is performed.

Historical `yes_bid` and `yes_ask` objects are BBO quote OHLC. Historical `price` is executed-trade OHLC and is never substituted for quotes. Historical `volume` maps to canonical `trade_volume`; `open_interest` is retained as a separate extra field. Schema parity with the accepted 2026 flattened archive is **{'PASS' if schema.get('pass') else 'FAIL'}**: the locked 2026 column set is preserved as the normalized prefix and historical-only provenance/open-interest fields are appended.

The accepted 2026 identity audit provides a useful duplicate/missingness contrast: **{int(accepted_2026_reference.get('raw_rows') or 0):,} rows**, **{int(accepted_2026_reference.get('exact_duplicate_rows') or 0):,} exact duplicate rows**, **{int(accepted_2026_reference.get('record_conflict_count') or 0)} conflicting duplicate keys**, and **{int(accepted_2026_reference.get('rows_without_two_sided_close_quote') or 0):,} rows without a two-sided close quote**. As an independent timestamp-convention sample, the accepted 2026 KXHIGHNY partition contributes **{int((accepted_2026_reference.get('timestamp_semantics_sample') or {}).get('rows_checked') or 0):,} rows** with **{int((accepted_2026_reference.get('timestamp_semantics_sample') or {}).get('candle_ts_utc_end_period_ts_mismatches') or 0):,}** `candle_ts_utc`/`end_period_ts` mismatches. The recovered pre-2026 audit found **{terminal_audit.get('exact_duplicate_candle_rows', 0):,} exact** and **{terminal_audit.get('conflicting_duplicate_candle_rows', 0):,} conflicting** duplicate candle identities. The historical API is sparse: successful empty market streams and multi-minute gaps are preserved rather than expanded into synthetic minutes. Pre-2026 multi-minute gaps: **{terminal_audit.get('cadence_missingness', {}).get('multi_minute_gaps', 0):,}**; missing trade-close rows: **{terminal_audit.get('cadence_missingness', {}).get('rows_missing_trade_close', 0):,}**.

The normalization is not trusted merely because its headers match. The independent auditor re-derived **{normalized_binding.get('expected_rows_from_raw', 0):,} normalized rows field-by-field from hash-bound raw market/candle responses** and compared them in order to the materialized partitions. Field mismatch rows: **{normalized_binding.get('field_mismatch_rows', 0):,}**; missing/extra rows: **{normalized_binding.get('missing_actual_rows', 0):,}/{normalized_binding.get('extra_actual_rows', 0):,}**. The recovery manifest's row totals, partition hashes/byte counts, final ledger SHA, and the frozen full-range 4,099-event collector manifest are jointly bound and independently re-read: **{'PASS' if recovery_manifest_binding.get('pass') else 'FAIL'}**.

The reported **{usable_dates:,} new independent recovery-usable calendar dates** are also re-derived rather than trusted from the manifest: the coverage CSV's all-six-stream station/date set must exactly match independently validated terminal data, the usable counts must match, and every recovered date must be strictly pre-2026 and therefore disjoint from the accepted 2026 archive. The stronger synchronized two-sided quote-surface count is separately re-derived and bound as well, so partial or asynchronous six-contract histories are never silently promoted to synchronized surfaces.

## Completeness and conflicts

- Expected pre-2026 event targets: **{terminal_audit.get('expected_event_targets', 0):,}**.
- Missing terminal targets: **{terminal_audit.get('missing_target_count', 0):,}**.
- Nonterminal targets: **{terminal_audit.get('nonterminal_target_count', 0):,}**.
- Explicit event-present-but-no-market terminals: **{terminal_audit.get('genuine_no_markets_events', 0):,}**.
- Raw hash failures: **{terminal_audit.get('raw_hash_failure_count', 0):,}**.
- Metadata consistency failures: **{terminal_audit.get('metadata_failure_count', 0):,}**.
- Exact/conflicting duplicate candle identities: **{terminal_audit.get('exact_duplicate_candle_rows', 0):,} / {terminal_audit.get('conflicting_duplicate_candle_rows', 0):,}**.
- Exact/conflicting repeated terminal-ledger records: **{ledger_info.get('exact_duplicate_event_key_records', 0):,} / {ledger_info.get('conflicting_duplicate_event_key_records', 0):,}**. Conflicting repeated terminal records are a hard failure.
- Malformed or incomplete terminal-ledger records: **{ledger_info.get('malformed_or_incomplete_lines_ignored', 0):,}**. Any such line is a hard failure; it is never silently ignored in the final verdict.

## What remains unobtainable

- The exact old browser **one-minute candle CSV button/network request** remembered from the former website remains unproven because the relevant lazy frontend chunk was not retained by the public web archive. The old `/market-data` daily S3 JSON route is proven, but it is a daily reporting feed and is not mislabeled as the candle exporter.
- No separate full pre-2026 one-minute bulk archive was found in Git history, the preserved GCE ZIP, adjacent local project data, or other authorized local archaeology. This is no longer a recovery blocker because the official historical candle API itself remains available.
- Genuine successful empty candle arrays remain empty. They are preserved as authentic exchange evidence and are excluded from the all-six-stream usability count rather than synthesized.
- Events before a series' first observed authoritative event are not invented. If an enumerated event ever has an explicit hash-bound zero-market response, that state is retained separately rather than converted into candle evidence.

No authenticated user action is required for the successful primary recovery path. No Google Cloud VM or paid cloud compute was used.

See `SOURCE_SEARCH_LOG.md`, `ENDPOINT_AND_UI_ROUTE_MAP.json`, `EXPECTED_MARKET_CALENDAR.csv`, `SOURCE_INVENTORY.json`, `RECOVERY_MANIFEST.json`, `COVERAGE_BY_STATION_DATE.csv`, `SCHEMA_PARITY_AUDIT.json`, and `FINAL_INDEPENDENT_AUDIT.json` for machine-readable evidence.
"""
    (report_dir / "REPORT.md").write_text(text, encoding="utf-8")


def render_handoff(
    repo_root: Path,
    report_dir: Path,
    raw_root: Path,
    normalized_root: Path,
    final_audit: dict[str, Any],
) -> None:
    status = git_value(repo_root, "status", "--short")
    commits = git_value(repo_root, "log", "--oneline", "-12")
    raw_inv = directory_inventory(raw_root)
    norm_inv = directory_inventory(normalized_root)
    text = f"""# Kalshi Pre-2026 Candle Recovery V1 — Handoff

## Branch

- Branch: `{git_value(repo_root, 'branch', '--show-current')}`
- Current HEAD when this handoff was generated: `{git_value(repo_root, 'rev-parse', 'HEAD')}`
- Origin main base for this mission: `a23c989010ebefb68f80a57722b39c015251ee42`
- No merge to main was performed.

## Reproduction

```text
python scripts/research/collect_kalshi_pre2026_candles_v1.py --build-calendar --raw-root ../../data/external/kalshi_pre2026_candle_recovery_v1 --calendar-csv reports/research/kalshi_pre2026_candle_recovery_v1/EXPECTED_MARKET_CALENDAR.csv --start-date 2024-01-01 --end-date 2026-09-11
python scripts/research/collect_kalshi_pre2026_candles_v1.py --collect --raw-root ../../data/external/kalshi_pre2026_candle_recovery_v1 --calendar-csv reports/research/kalshi_pre2026_candle_recovery_v1/EXPECTED_MARKET_CALENDAR.csv --start-date 2024-01-01 --end-date 2025-12-31 --requests-per-second 10 --workers 12 --retries 8
python scripts/research/normalize_kalshi_pre2026_candles_v1.py --raw-root ../../data/external/kalshi_pre2026_candle_recovery_v1 --output-root ../../data/processed/kalshi_pre2026_candle_recovery_v1/normalized --report-dir reports/research/kalshi_pre2026_candle_recovery_v1
python scripts/research/audit_kalshi_pre2026_recovery_v1.py --raw-root ../../data/external/kalshi_pre2026_candle_recovery_v1 --normalized-root ../../data/processed/kalshi_pre2026_candle_recovery_v1/normalized --calendar-csv reports/research/kalshi_pre2026_candle_recovery_v1/EXPECTED_MARKET_CALENDAR.csv --report-dir reports/research/kalshi_pre2026_candle_recovery_v1
python -m pytest -q tests/test_collect_kalshi_pre2026_candles_v1.py tests/test_normalize_kalshi_pre2026_candles_v1.py tests/test_audit_kalshi_pre2026_recovery_v1.py
```

## Local bulk artifacts

- Raw root: `{raw_root}` — {raw_inv.get('file_count', 0):,} files, {raw_inv.get('total_bytes', 0):,} bytes.
- Normalized root: `{normalized_root}` — {norm_inv.get('file_count', 0):,} files, {norm_inv.get('total_bytes', 0):,} bytes.
- Raw/normalized bulk data are intentionally outside Git.

## Independent-audit result

- Overall pass: `{final_audit.get('overall_pass')}`
- Expected targets terminal: `{final_audit.get('terminal_recovery', {}).get('all_expected_targets_terminal')}`
- Raw hashes valid: `{final_audit.get('terminal_recovery', {}).get('all_raw_hashes_valid')}`
- Timestamp/request-close audit: `{final_audit.get('terminal_recovery', {}).get('all_candle_timestamps_within_request_and_close')}`
- Official 2024 S3 corroboration: `{final_audit.get('independent_2024_s3', {}).get('pass')}`
- 2025 T24 overlap: `{final_audit.get('independent_2025_t24', {}).get('pass')}`
- Schema parity: `{final_audit.get('schema_parity', {}).get('pass')}`
- Full raw-to-normalized field binding: `{final_audit.get('normalized_raw_binding', {}).get('pass')}`
- Recovery manifest/partition/ledger binding: `{final_audit.get('recovery_manifest_binding', {}).get('pass')}`

## Git checkpoints visible at generation time

```text
{commits}
```

## Worktree status at generation time

```text
{status or '(clean)'}
```

No credentials, cookies, API keys, raw multi-megabyte payloads, or user session material were committed.
"""
    (report_dir / "HANDOFF.md").write_text(text, encoding="utf-8")


def output_hashes(report_dir: Path) -> dict[str, Any]:
    items = []
    for path in sorted(p for p in report_dir.iterdir() if p.is_file() and p.name != "OUTPUT_HASHES.json"):
        items.append({"name": path.name, "bytes": path.stat().st_size, "sha256": sha256_file(path)})
    return {"schema_version": 1, "artifacts": items}


def run(args: argparse.Namespace) -> dict[str, Any]:
    repo_root = args.repo_root.resolve()
    raw_root = args.raw_root.resolve()
    report_dir = args.report_dir.resolve()
    normalized_root = args.normalized_root.resolve()
    calendar_csv = args.calendar_csv.resolve()
    reference_2026_dir = args.reference_2026_dir.resolve()
    t24_path = args.t24_file.resolve()
    report_dir.mkdir(parents=True, exist_ok=True)

    targets, calendar_info = calendar_targets(calendar_csv)
    calendar_source_audit = audit_calendar_source_manifest(raw_root, calendar_csv)
    latest, ledger_info = read_latest_ledger(raw_root / "terminal_ledger.jsonl")
    terminal_audit, latest = audit_terminals(targets, latest, raw_root)
    s3 = audit_s3_independent(raw_root, latest)
    t24 = audit_t24_overlap(t24_path, latest, raw_root)
    schema = audit_schema(normalized_root, reference_2026_dir)
    accepted_2026_reference = load_accepted_2026_reference_audit(repo_root, reference_2026_dir)
    schema["accepted_2026_reference_audit"] = accepted_2026_reference
    schema["pre2026_recovery_characteristics"] = {
        "validated_accepted_events": terminal_audit.get("independently_validated_accepted_events"),
        "validated_station_dates": terminal_audit.get("independently_validated_station_dates"),
        "validated_calendar_dates": terminal_audit.get("independently_validated_calendar_dates"),
        "all_six_stream_usable_station_dates": terminal_audit.get("independently_usable_station_dates"),
        "all_six_stream_usable_calendar_dates": terminal_audit.get("independently_usable_calendar_dates"),
        "synchronized_two_sided_quote_surface_station_dates": terminal_audit.get("independently_synchronized_quote_surface_station_dates"),
        "synchronized_two_sided_quote_surface_calendar_dates": terminal_audit.get("independently_synchronized_quote_surface_calendar_dates"),
        "cadence_missingness": terminal_audit.get("cadence_missingness"),
        "exact_duplicate_candle_rows": terminal_audit.get("exact_duplicate_candle_rows"),
        "conflicting_duplicate_candle_rows": terminal_audit.get("conflicting_duplicate_candle_rows"),
        "timestamps_outside_request_window": terminal_audit.get("timestamps_outside_request_window"),
        "timestamps_after_market_close": terminal_audit.get("timestamps_after_market_close"),
    }
    schema["contract_and_quote_semantics"] = {
        "contract_identity": "exact historical event_ticker and market_ticker are preserved; strike_type/floor_strike/cap_strike are bound to the raw historical market enumeration and are never regenerated from current series names",
        "quotes": "yes_bid and yes_ask are quote OHLC; normalized quote fields come only from those objects",
        "trades": "price is executed-trade OHLC; trade nulls remain blank and are never substituted with quote or midpoint values",
        "volume": "historical candle volume maps to trade_volume; open_interest remains a distinct snapshot field",
        "cadence": "period_interval is hard-gated to one minute, but returned historical rows are sparse; empty streams and gaps are preserved without synthetic fill",
    }
    normalized_binding = audit_normalized_binding(normalized_root, raw_root, latest)
    recovery_manifest_path = report_dir / "RECOVERY_MANIFEST.json"
    recovery_manifest = read_json(recovery_manifest_path) if recovery_manifest_path.is_file() else {}
    recovery_manifest_binding = audit_recovery_manifest_binding(
        recovery_manifest,
        recovery_manifest_path,
        normalized_binding,
        schema,
        ledger_info,
        terminal_audit,
        raw_root,
        str(calendar_info.get("sha256") or ""),
        accepted_2026_reference,
    )
    source_inventory = build_source_inventory(repo_root, raw_root, calendar_info, terminal_audit, t24_path, reference_2026_dir)
    stable_json(report_dir / "SOURCE_INVENTORY.json", source_inventory)
    stable_json(report_dir / "SCHEMA_PARITY_AUDIT.json", schema)

    overall_pass = all([
        calendar_source_audit.get("pass") is True,
        terminal_audit["all_expected_targets_terminal"],
        terminal_audit["all_raw_hashes_valid"],
        terminal_audit["all_metadata_consistent"],
        terminal_audit["all_candle_identities_unique"],
        terminal_audit["all_candle_timestamps_within_request_and_close"],
        ledger_info.get("integrity_pass") is True,
        s3.get("pass") is True,
        t24.get("pass") is True,
        schema.get("pass") is True,
        accepted_2026_reference.get("timestamp_sample_pass") is True,
        normalized_binding.get("pass") is True,
        recovery_manifest_binding.get("pass") is True,
    ])
    final = {
        "schema_version": 1,
        "auditor": str(Path(__file__).relative_to(repo_root)).replace("\\", "/"),
        "auditor_sha256": sha256_file(Path(__file__)),
        "audited_at_utc": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "claim_scope": "independent raw-object/hash/timestamp/schema/provenance audit; no model scoring",
        "calendar": calendar_info,
        "calendar_source_audit": calendar_source_audit,
        "ledger": ledger_info,
        "terminal_recovery": terminal_audit,
        "independent_2024_s3": s3,
        "independent_2025_t24": t24,
        "schema_parity": schema,
        "normalized_raw_binding": normalized_binding,
        "recovery_manifest_binding": recovery_manifest_binding,
        "normalizer_manifest_present": bool(recovery_manifest),
        "normalizer_manifest_sha256": sha256_file(recovery_manifest_path) if recovery_manifest_path.is_file() else None,
        "overall_pass": overall_pass,
        "t24_is_required_for_overall_pass": True,
        "t24_gate_policy": "Frozen 2025 KLAX artifact hash must match, at least one exact timestamp overlap must compare, and bid/ask/result/temp plus every point-comparable trade close must match. A 60-minute trade close is not point-comparable when the exact endpoint one-minute candle has no trade; those cases are counted separately. Missing exact one-minute timestamps are also reported separately because the frozen source used 60-minute aggregation.",
        "accepted_2026_timestamp_sample_required_for_overall_pass": True,
    }
    stable_json(report_dir / "FINAL_INDEPENDENT_AUDIT.json", final)
    render_report(
        report_dir,
        terminal_audit,
        calendar_info,
        calendar_source_audit,
        ledger_info,
        recovery_manifest,
        s3,
        t24,
        schema,
        normalized_binding,
        recovery_manifest_binding,
        accepted_2026_reference,
        source_inventory,
    )
    render_handoff(repo_root, report_dir, raw_root, normalized_root, final)
    stable_json(report_dir / "OUTPUT_HASHES.json", output_hashes(report_dir))
    return final


def main() -> int:
    here = Path(__file__).resolve()
    repo_root = here.parents[2]
    workspace = repo_root.parents[1] if repo_root.parent.name == ".worktrees" else repo_root
    parser = argparse.ArgumentParser()
    parser.add_argument("--repo-root", type=Path, default=repo_root)
    parser.add_argument("--raw-root", type=Path, required=True)
    parser.add_argument("--normalized-root", type=Path, required=True)
    parser.add_argument("--calendar-csv", type=Path, required=True)
    parser.add_argument("--report-dir", type=Path, required=True)
    parser.add_argument("--reference-2026-dir", type=Path, default=workspace / "data/external/legacy_gce_20260703/kalshi_1min")
    parser.add_argument("--t24-file", type=Path, default=repo_root / "strategies/weather_model_error_lax_t24h/data/raw/kalshi_lax_t24h_prices.csv")
    args = parser.parse_args()
    result = run(args)
    print(json.dumps({
        "overall_pass": result["overall_pass"],
        "expected_targets": result["terminal_recovery"]["expected_event_targets"],
        "missing_targets": result["terminal_recovery"]["missing_target_count"],
        "nonterminal_targets": result["terminal_recovery"]["nonterminal_target_count"],
        "candles_checked": result["terminal_recovery"]["candles_checked"],
        "s3_pass": result["independent_2024_s3"].get("pass"),
        "t24_pass": result["independent_2025_t24"].get("pass"),
        "schema_pass": result["schema_parity"].get("pass"),
    }, indent=2, sort_keys=True))
    return 0 if result["overall_pass"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
