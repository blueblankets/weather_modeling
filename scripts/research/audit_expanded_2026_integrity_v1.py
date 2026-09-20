"""Independent integrity audit for the frozen expanded-2026 Kalshi weather layer.

This audit intentionally does not fit or score any predictive model.  It
reconstructs source accounting, 2026 ticker identity, overlap differences,
timestamp/local-date semantics, settlement evaluability, and full-day causal
quote-age coverage from the materialized/normalized data.
"""

from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import json
import math
import re
import sys
from collections import Counter, defaultdict
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
from typing import Any, Iterable
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.research.kalshi_calendar_coverage_expansion_v1 import (
    AGE_LIMITS_MIN,
    REQUIRED_COLUMNS,
    SERIES_STATION,
    STATION_TZ,
)
from scripts.research.kalshi_collection_integrity_v1 import verify_collection_terminal_ledger


SCHEMA_VERSION = 1
OVERLAP_END = "2026-07-03"
EVENT_SUFFIX = re.compile(r"-(\d{2}[A-Z]{3}\d{2})$")


def sha256_file(path: Path, block: int = 8 * 1024 * 1024) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while True:
            chunk = handle.read(block)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest()


def stable_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(path.suffix + ".tmp")
    temp.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    temp.replace(path)


def read_json(path: Path) -> dict[str, Any]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError(f"expected JSON object: {path}")
    return payload


def parse_event_date(event_ticker: str) -> date | None:
    match = EVENT_SUFFIX.search(event_ticker)
    if not match:
        return None
    try:
        return datetime.strptime(match.group(1), "%y%b%d").date()
    except ValueError:
        return None


def event_ticker(series: str, event_date: str) -> str:
    day = date.fromisoformat(event_date)
    return f"{series}-{day.strftime('%y%b%d').upper()}"


def canonical_json_identity(row: dict[str, Any]) -> str:
    return hashlib.sha256(
        (json.dumps(row, sort_keys=True, separators=(",", ":")) + "\n").encode("utf-8")
    ).hexdigest()


def raw_payload(collector_dir: Path, digest: str) -> dict[str, Any]:
    path = collector_dir / "raw" / "sha256" / f"{digest}.json"
    if sha256_file(path) != digest:
        raise ValueError(f"raw payload hash mismatch: {path}")
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError(f"raw payload is not object: {path}")
    return payload


def rows_from_chunk(payload: dict[str, Any], chunk: dict[str, Any], ticker: str) -> list[dict[str, Any]]:
    fmt = str(chunk.get("raw_payload_format") or "single_market_candlesticks")
    if fmt == "single_market_candlesticks":
        rows = payload.get("candlesticks", [])
    elif fmt == "event_market_candlesticks_parallel_arrays":
        tickers = payload.get("market_tickers")
        arrays = payload.get("market_candlesticks")
        if not isinstance(tickers, list) or not isinstance(arrays, list) or len(tickers) != len(arrays):
            raise ValueError(f"malformed event payload for {ticker}")
        normalized = [str(value) for value in tickers]
        if normalized.count(ticker) != 1:
            raise ValueError(f"event payload contains {normalized.count(ticker)} arrays for {ticker}")
        rows = arrays[normalized.index(ticker)]
    else:
        raise ValueError(f"unknown raw payload format {fmt!r}")
    if not isinstance(rows, list):
        raise ValueError(f"non-list candle rows for {ticker}")
    return rows


def numeric(value: Any) -> float | None:
    if value in {None, ""}:
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def audit_raw_row_accounting(
    collector_dir: Path,
    terminals: list[dict[str, Any]],
    expanded_manifest: dict[str, Any],
    normalized_manifest: dict[str, Any],
) -> dict[str, Any]:
    raw_rows = 0
    unique_rows = 0
    exact_duplicates = 0
    conflicts = 0
    per_series_raw: Counter[str] = Counter()
    per_series_unique: Counter[str] = Counter()
    per_series_duplicates: Counter[str] = Counter()
    duplicate_events: Counter[tuple[str, str]] = Counter()

    for terminal in terminals:
        if terminal.get("existing_archive_candles"):
            continue
        seen: dict[tuple[str, int], str] = {}
        payload_cache: dict[str, dict[str, Any]] = {}
        for contract in terminal.get("contracts", []):
            ticker = str(contract.get("market_ticker") or "")
            for chunk in contract.get("chunks", []):
                if chunk.get("status") not in {"ok", "ok_empty"}:
                    raise ValueError(f"nonterminal chunk status in terminal record: {chunk.get('status')}")
                digest = str(chunk.get("raw_response_sha256") or "")
                if not digest:
                    if chunk.get("status") == "ok_empty":
                        continue
                    raise ValueError(f"missing raw hash for {ticker}")
                payload = payload_cache.get(digest)
                if payload is None:
                    payload = raw_payload(collector_dir, digest)
                    payload_cache[digest] = payload
                rows = rows_from_chunk(payload, chunk, ticker)
                if len(rows) != int(chunk.get("candle_count", -1)):
                    raise ValueError(f"raw/receipt candle count mismatch for {ticker}")
                raw_rows += len(rows)
                per_series_raw[str(terminal["series_ticker"])] += len(rows)
                for row in rows:
                    if not isinstance(row, dict) or row.get("end_period_ts") is None:
                        raise ValueError(f"malformed candle for {ticker}")
                    key = (ticker, int(row["end_period_ts"]))
                    identity = canonical_json_identity(row)
                    previous = seen.get(key)
                    if previous is None:
                        seen[key] = identity
                        unique_rows += 1
                        per_series_unique[str(terminal["series_ticker"])] += 1
                    elif previous == identity:
                        exact_duplicates += 1
                        per_series_duplicates[str(terminal["series_ticker"])] += 1
                        duplicate_events[(str(terminal["series_ticker"]), str(terminal["event_date"]))] += 1
                    else:
                        conflicts += 1

    expanded_totals = expanded_manifest["totals"]
    normalized_total = int(normalized_manifest["total_rows"])
    legacy_rows = int(expanded_totals["legacy_rows"])
    if raw_rows != 4_789_324:
        raise ValueError(f"unexpected acquired raw API row count: {raw_rows}")
    if conflicts:
        raise ValueError(f"conflicting duplicate API rows: {conflicts}")
    if unique_rows != int(expanded_totals["api_rows"]):
        raise ValueError(f"unique API rows != materialized api_rows: {unique_rows} vs {expanded_totals['api_rows']}")
    if legacy_rows + unique_rows != int(expanded_totals["output_rows"]):
        raise ValueError("legacy + unique API rows != expanded output_rows")
    if int(expanded_totals["output_rows"]) != normalized_total:
        raise ValueError("expanded output_rows != normalized total_rows")

    return {
        "acquired_api_rows": raw_rows,
        "unique_materialized_api_rows": unique_rows,
        "exact_pagination_duplicate_rows": exact_duplicates,
        "conflicting_duplicate_rows": conflicts,
        "legacy_rows": legacy_rows,
        "expanded_rows": int(expanded_totals["output_rows"]),
        "normalized_rows": normalized_total,
        "accounting_equation": f"{legacy_rows} + {unique_rows} = {normalized_total}; raw API {raw_rows} = unique {unique_rows} + exact duplicate {exact_duplicates}",
        "per_series_raw": dict(sorted(per_series_raw.items())),
        "per_series_unique": dict(sorted(per_series_unique.items())),
        "per_series_exact_duplicates": dict(sorted(per_series_duplicates.items())),
        "events_with_pagination_duplicates": len(duplicate_events),
    }


def contract_shape_ok(contracts: list[dict[str, Any]]) -> bool:
    kinds = [str(contract.get("strike_type") or "") for contract in contracts]
    return len(contracts) == 6 and kinds.count("less") == 1 and kinds.count("between") == 4 and kinds.count("greater") == 1


def audit_prefix_and_ladders(collector_dir: Path, terminals: list[dict[str, Any]]) -> dict[str, Any]:
    event_keys: set[tuple[str, str]] = set()
    market_to_event: dict[str, tuple[str, str]] = {}
    market_present = 0
    for terminal in terminals:
        if int(terminal.get("market_count") or 0) == 0:
            continue
        market_present += 1
        series = str(terminal["series_ticker"])
        event_date = str(terminal["event_date"])
        expected_event = event_ticker(series, event_date)
        if str(terminal.get("event_ticker")) != expected_event:
            raise ValueError(f"mixed/legacy event ticker selected for 2026: {terminal.get('event_ticker')}")
        key = (series, event_date)
        if key in event_keys:
            raise ValueError(f"station/date collision: {key}")
        event_keys.add(key)
        contracts = terminal.get("contracts", [])
        if not isinstance(contracts, list) or not contract_shape_ok(contracts):
            raise ValueError(f"incorrect six-contract ladder: {key}")
        tickers = [str(contract.get("market_ticker") or "") for contract in contracts]
        if len(set(tickers)) != 6 or any(not ticker.startswith(expected_event + "-") for ticker in tickers):
            raise ValueError(f"incorrect/mixed contract tickers: {key}")
        for ticker in tickers:
            previous = market_to_event.get(ticker)
            if previous is not None and previous != key:
                raise ValueError(f"duplicate market mapping {ticker}: {previous} vs {key}")
            market_to_event[ticker] = key

    aliases_before_2026 = 0
    indexed_2026_events = 0
    indexed_2026_aliases = 0
    collisions: list[dict[str, Any]] = []
    for index_path in sorted((collector_dir / "bulk_market_indexes").glob("*/*.json")):
        payload = read_json(index_path)
        series = str(payload.get("series_ticker") or "")
        events = payload.get("events", {})
        if not isinstance(events, dict):
            raise ValueError(f"malformed bulk index events: {index_path}")
        by_date: defaultdict[str, set[str]] = defaultdict(set)
        for observed_event in events:
            parsed = parse_event_date(str(observed_event))
            if parsed is None:
                continue
            if parsed < date(2026, 1, 1):
                if not str(observed_event).startswith(series + "-"):
                    aliases_before_2026 += 1
                continue
            if parsed > date(2026, 9, 11):
                continue
            indexed_2026_events += 1
            expected = event_ticker(series, parsed.isoformat())
            if str(observed_event) != expected:
                indexed_2026_aliases += 1
            by_date[parsed.isoformat()].add(str(observed_event))
        for event_date, variants in by_date.items():
            if len(variants) > 1:
                collisions.append({"series_ticker": series, "event_date": event_date, "events": sorted(variants)})
    if indexed_2026_aliases or collisions:
        raise ValueError(f"2026 bulk-index ticker-generation collision: aliases={indexed_2026_aliases} collisions={collisions[:3]}")

    return {
        "market_present_station_dates": market_present,
        "unique_2026_station_date_mappings": len(event_keys),
        "unique_2026_market_tickers": len(market_to_event),
        "station_date_collisions": 0,
        "duplicate_market_mappings": 0,
        "incorrect_six_contract_ladders": 0,
        "mixed_2026_ticker_generations": 0,
        "indexed_2026_event_entries_checked": indexed_2026_events,
        "legacy_alias_event_entries_before_2026": aliases_before_2026,
    }


def frame_equal_mask(old: pd.Series, new: pd.Series) -> pd.Series:
    return old.eq(new) | (old.isna() & new.isna())


def terminal_contract_result(terminal: dict[str, Any], ticker: str) -> str:
    results = {
        str(contract.get("market_ticker")): str(contract.get("result") or "")
        for contract in terminal.get("contracts", [])
    }
    return results.get(ticker, "")


def overlap_cause(
    column: str,
    old_value: Any,
    new_value: Any,
    terminal: dict[str, Any],
    bracket_ticker: str,
) -> str:
    status = str(terminal.get("terminal_status"))
    if column == "result":
        if status == "accepted" and str(new_value) == terminal_contract_result(terminal, bracket_ticker):
            return "authoritative_kalshi_result_overlay"
        if status != "accepted" and str(new_value) == f"conflict:{status}":
            return "fail_closed_nonbinary_settlement_marker"
    if column == "actual_temp" and status == "accepted" and pd.isna(old_value):
        values = [numeric(value) for value in terminal.get("settlement", {}).get("expiration_values", [])]
        values = [value for value in values if value is not None]
        if len(set(values)) <= 1 and values and math.isclose(float(new_value), values[0], rel_tol=0.0, abs_tol=1e-9):
            return "authoritative_kalshi_expiration_value_fill"
    raise ValueError(
        f"unexplained overlap difference column={column} old={old_value!r} new={new_value!r} "
        f"terminal={terminal.get('series_ticker')}:{terminal.get('event_date')} status={status}"
    )


def audit_overlap(
    old_manifest: dict[str, Any],
    new_manifest: dict[str, Any],
    terminal_map: dict[tuple[str, str], dict[str, Any]],
    register_path: Path,
) -> dict[str, Any]:
    old_parts = {str(item["series_ticker"]): item for item in old_manifest["normalized_partitions"]}
    new_parts = {str(item["series_ticker"]): item for item in new_manifest["normalized_partitions"]}
    semantic_columns = list(REQUIRED_COLUMNS)
    grouped: Counter[tuple[str, str, str, str, str, str, str]] = Counter()
    total_old_rows = 0
    differing_cells = 0
    differing_rows = 0
    changed_columns: Counter[str] = Counter()
    new_overlap_rows = 0
    new_overlap_station_dates: Counter[tuple[str, str]] = Counter()

    for series in sorted(SERIES_STATION):
        old = pd.read_parquet(Path(str(old_parts[series]["normalized_path"])), columns=semantic_columns)
        new = pd.read_parquet(Path(str(new_parts[series]["normalized_path"])), columns=semantic_columns)
        old = old[old["event_date"].astype(str) <= OVERLAP_END].reset_index(drop=True)
        new_overlap = new[new["event_date"].astype(str) <= OVERLAP_END].reset_index(drop=True)
        old_dates = set(old["event_date"].astype(str).unique())
        additions = new_overlap[~new_overlap["event_date"].astype(str).isin(old_dates)]
        new_overlap_rows += len(additions)
        if not additions.empty:
            for event_date, group in additions.groupby("event_date", sort=True):
                new_overlap_station_dates[(series, str(event_date))] += len(group)
        new = new_overlap[new_overlap["event_date"].astype(str).isin(old_dates)].reset_index(drop=True)
        if len(old) != len(new):
            raise ValueError(
                f"common overlap row-count mismatch {series}: old={len(old)} new_common={len(new)} "
                f"new_additions={len(additions)}"
            )
        total_old_rows += len(old)
        row_changed = np.zeros(len(old), dtype=bool)
        for column in semantic_columns:
            equal = frame_equal_mask(old[column], new[column])
            if bool(equal.all()):
                continue
            indexes = np.flatnonzero((~equal).to_numpy())
            changed_columns[column] += len(indexes)
            differing_cells += len(indexes)
            row_changed[indexes] = True
            for idx in indexes:
                event_date = str(old.at[idx, "event_date"])
                bracket_ticker = str(old.at[idx, "bracket_ticker"])
                terminal = terminal_map[(series, event_date)]
                old_value = old.at[idx, column]
                new_value = new.at[idx, column]
                cause = overlap_cause(column, old_value, new_value, terminal, bracket_ticker)
                old_text = "<NA>" if pd.isna(old_value) else str(old_value)
                new_text = "<NA>" if pd.isna(new_value) else str(new_value)
                grouped[(series, event_date, bracket_ticker, column, old_text, new_text, cause)] += 1
        differing_rows += int(row_changed.sum())

    register_path.parent.mkdir(parents=True, exist_ok=True)
    with gzip.open(register_path, "wt", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerow(
            [
                "series_ticker",
                "event_date",
                "bracket_ticker",
                "column",
                "old_value",
                "new_value",
                "row_count",
                "evidence_backed_cause",
            ]
        )
        for key, count in sorted(grouped.items()):
            series, event_date, ticker, column, old_value, new_value, cause = key
            writer.writerow([series, event_date, ticker, column, old_value, new_value, count, cause])

    additions_path = register_path.with_name("OVERLAP_NEW_STATION_DATES.csv")
    with additions_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerow(["series_ticker", "event_date", "new_rows", "cause"])
        for (series, event_date), count in sorted(new_overlap_station_dates.items()):
            writer.writerow([series, event_date, count, "previously_absent_station_date_recovered_via_authoritative_kalshi_api"])

    return {
        "overlap_end": OVERLAP_END,
        "semantic_rows_compared": total_old_rows,
        "semantic_columns_compared": semantic_columns,
        "exact_semantic_equality": differing_cells == 0,
        "differing_rows": differing_rows,
        "differing_cells": differing_cells,
        "changed_column_cell_counts": dict(sorted(changed_columns.items())),
        "difference_groups": len(grouped),
        "all_differences_evidence_backed": True,
        "newly_recovered_overlap_station_dates": len(new_overlap_station_dates),
        "newly_recovered_overlap_rows": new_overlap_rows,
        "new_overlap_station_date_register": {
            "path": str(additions_path.resolve()),
            "bytes": additions_path.stat().st_size,
            "sha256": sha256_file(additions_path),
        },
        "difference_register": {
            "path": str(register_path.resolve()),
            "bytes": register_path.stat().st_size,
            "sha256": sha256_file(register_path),
        },
        "excluded_from_comparison": ["source_sha256", "source_acquisition_location"],
        "note": "Rows are normalized semantic columns only; provenance columns necessarily differ because the active source archive changed.",
    }


def audit_prior_excluded_30(
    old_coverage_path: Path,
    terminal_map: dict[tuple[str, str], dict[str, Any]],
    output_path: Path,
) -> dict[str, Any]:
    rows: list[dict[str, Any]] = []
    with old_coverage_path.open("r", encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            if str(row.get("captured_result_values") or "") == "no|yes":
                continue
            key = (str(row["series_ticker"]), str(row["event_date"]))
            terminal = terminal_map[key]
            settlement = terminal.get("settlement", {})
            rows.append(
                {
                    "series_ticker": key[0],
                    "station": row["station"],
                    "event_date": key[1],
                    "old_result_values": row.get("captured_result_values") or "",
                    "old_actual_temp_values": row.get("captured_actual_temp_values") or "",
                    "new_terminal_status": terminal.get("terminal_status"),
                    "new_result_counts": json.dumps(settlement.get("result_counts", {}), sort_keys=True, separators=(",", ":")),
                    "new_expiration_values": json.dumps(settlement.get("expiration_values", []), separators=(",", ":")),
                }
            )
    if len(rows) != 30:
        raise ValueError(f"expected prior excluded set of 30, got {len(rows)}")
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    counts = Counter(str(row["new_terminal_status"]) for row in rows)
    return {
        "rows": len(rows),
        "new_terminal_status_counts": dict(sorted(counts.items())),
        "accepted_from_previously_unresolved": sum(
            1 for row in rows if not row["old_result_values"] and row["new_terminal_status"] == "accepted"
        ),
        "still_malformed_nonbinary": int(counts.get("malformed_or_conflicting_result_state", 0)),
        "register": {"path": str(output_path.resolve()), "bytes": output_path.stat().st_size, "sha256": sha256_file(output_path)},
    }


def audit_settlements(
    terminals: list[dict[str, Any]],
    coverage: dict[tuple[str, str], dict[str, str]],
) -> dict[str, Any]:
    accepted = 0
    malformed = 0
    bracket_checks = 0
    for terminal in terminals:
        key = (str(terminal["series_ticker"]), str(terminal["event_date"]))
        status = str(terminal["terminal_status"])
        row = coverage.get(key)
        if status == "genuine_no_market":
            if row is not None:
                raise ValueError(f"genuine no-market appears in coverage: {key}")
            continue
        if row is None:
            raise ValueError(f"market-present terminal absent from coverage: {key}")
        if status == "accepted":
            accepted += 1
            contracts = terminal.get("contracts", [])
            results = [str(contract.get("result") or "") for contract in contracts]
            if len(contracts) != 6 or results.count("yes") != 1 or results.count("no") != 5:
                raise ValueError(f"accepted settlement not 1-yes/5-no: {key}")
            if str(row.get("settlement_evaluable", "")).lower() != "true":
                raise ValueError(f"accepted terminal not evaluable in coverage: {key}")
            values = [numeric(contract.get("expiration_value")) for contract in contracts]
            numeric_values = sorted({value for value in values if value is not None})
            if len(numeric_values) == 1:
                value = numeric_values[0]
                for contract in contracts:
                    kind = str(contract.get("strike_type") or "")
                    floor = numeric(contract.get("floor_strike"))
                    cap = numeric(contract.get("cap_strike"))
                    expected_yes = (
                        (kind == "less" and cap is not None and value < cap)
                        or (kind == "between" and floor is not None and cap is not None and floor <= value <= cap)
                        or (kind == "greater" and floor is not None and value > floor)
                    )
                    if (str(contract.get("result")) == "yes") != expected_yes:
                        raise ValueError(f"expiration/bracket mismatch: {key} {contract.get('market_ticker')}")
                    bracket_checks += 1
        else:
            malformed += 1
            if str(row.get("settlement_evaluable", "")).lower() == "true":
                raise ValueError(f"nonaccepted terminal remained evaluable: {key}")
    return {
        "accepted_terminals_verified": accepted,
        "malformed_nonbinary_terminals_verified_non_evaluable": malformed,
        "expiration_bracket_contract_checks": bracket_checks,
        "genuine_no_market_absent_from_coverage": True,
    }


def read_coverage(path: Path) -> dict[tuple[str, str], dict[str, str]]:
    out: dict[tuple[str, str], dict[str, str]] = {}
    with path.open("r", encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            key = (str(row["series_ticker"]), str(row["event_date"]))
            if key in out:
                raise ValueError(f"duplicate coverage key {key}")
            out[key] = row
    return out


def decision_epoch_seconds(event_date: str, station: str) -> np.ndarray:
    tz = ZoneInfo(STATION_TZ[station])
    day = date.fromisoformat(event_date)
    start = datetime.combine(day, time(0, 0), tzinfo=tz)
    return np.array(
        [int((start + timedelta(minutes=15 * index)).astimezone(timezone.utc).timestamp()) for index in range(96)],
        dtype=np.int64,
    )


def audit_timestamps_and_causal(
    normalized_manifest: dict[str, Any],
    coverage: dict[tuple[str, str], dict[str, str]],
    legacy_station_dates: set[tuple[str, str]],
) -> dict[str, Any]:
    timestamp_rows = 0
    legacy_rows = 0
    api_only_rows = 0
    legacy_local_date_mismatches = 0
    api_only_local_date_mismatches = 0
    legacy_local_date_offsets: Counter[int] = Counter()
    epoch_mismatches = 0
    nonminute_aligned = 0
    causal_totals = Counter({f"causal_6c_age_le_{limit}m_buckets": 0 for limit in AGE_LIMITS_MIN})
    causal_denominator = 0
    future_quote_uses = 0

    needed = [
        "nws_station",
        "series_ticker",
        "event_date",
        "event_ticker",
        "bracket_ticker",
        "candle_ts_utc",
        "end_period_ts",
        "yes_bid_close",
        "yes_ask_close",
    ]
    for item in normalized_manifest["normalized_partitions"]:
        frame = pd.read_parquet(Path(str(item["normalized_path"])), columns=needed)
        timestamp_rows += len(frame)
        station_values = frame["nws_station"].dropna().astype(str).unique()
        if len(station_values) != 1:
            raise ValueError(f"ambiguous station in partition {item['series_ticker']}: {station_values}")
        station = str(station_values[0])
        ts = pd.to_datetime(frame["candle_ts_utc"], utc=True, errors="raise")
        epoch = pd.to_datetime(frame["end_period_ts"], unit="s", utc=True, errors="raise")
        epoch_mismatches += int((ts != epoch).sum())
        nonminute_aligned += int((pd.to_numeric(frame["end_period_ts"]) % 60 != 0).sum())
        local_dates = ts.dt.tz_convert(STATION_TZ[station]).dt.strftime("%Y-%m-%d")
        event_dates = frame["event_date"].astype(str)
        mismatch = local_dates != event_dates
        legacy_mask = pd.Series(
            [(str(item["series_ticker"]), event_date) in legacy_station_dates for event_date in event_dates],
            index=frame.index,
        )
        legacy_rows += int(legacy_mask.sum())
        api_only_rows += int((~legacy_mask).sum())
        legacy_local_date_mismatches += int((mismatch & legacy_mask).sum())
        api_only_local_date_mismatches += int((mismatch & ~legacy_mask).sum())
        if (mismatch & legacy_mask).any():
            legacy_event_dates = pd.to_datetime(event_dates[mismatch & legacy_mask])
            legacy_candle_dates = pd.to_datetime(local_dates[mismatch & legacy_mask])
            offsets = (legacy_event_dates - legacy_candle_dates).dt.days.astype(int)
            legacy_local_date_offsets.update(offsets.tolist())

        for (event_date, event_ticker_value), event in frame.groupby(["event_date", "event_ticker"], sort=False):
            key = (str(item["series_ticker"]), str(event_date))
            row = coverage[key]
            if str(row.get("settlement_evaluable", "")).lower() != "true":
                continue
            tickers = sorted(event["bracket_ticker"].dropna().astype(str).unique())
            if len(tickers) != 6:
                raise ValueError(f"evaluable event not six-contract: {key}")
            decisions = decision_epoch_seconds(str(event_date), station)
            per_contract: list[np.ndarray] = []
            for ticker in tickers:
                contract = event[event["bracket_ticker"].astype(str) == ticker]
                contract = contract[contract["yes_bid_close"].notna() & contract["yes_ask_close"].notna()]
                values = np.sort(pd.to_numeric(contract["end_period_ts"], errors="raise").astype(np.int64).to_numpy())
                per_contract.append(values)
            causal_denominator += len(decisions)
            for decision in decisions:
                selected: list[int] = []
                for values in per_contract:
                    position = int(np.searchsorted(values, decision, side="right")) - 1
                    if position < 0:
                        selected = []
                        break
                    chosen = int(values[position])
                    if chosen > decision:
                        future_quote_uses += 1
                        raise ValueError(f"future quote selected independently for {key}")
                    selected.append(chosen)
                if len(selected) != 6:
                    continue
                max_age = max((decision - chosen) / 60.0 for chosen in selected)
                for limit in AGE_LIMITS_MIN:
                    if max_age <= limit + 1e-12:
                        causal_totals[f"causal_6c_age_le_{limit}m_buckets"] += 1

    unexpected_legacy_offsets = {
        offset: count for offset, count in legacy_local_date_offsets.items() if abs(int(offset)) > 1
    }
    if (
        epoch_mismatches
        or api_only_local_date_mismatches
        or unexpected_legacy_offsets
        or nonminute_aligned
        or future_quote_uses
    ):
        raise ValueError(
            f"timestamp/causal semantics failure epoch={epoch_mismatches} "
            f"api_local={api_only_local_date_mismatches} legacy_offset={unexpected_legacy_offsets} "
            f"minute={nonminute_aligned} future={future_quote_uses}"
        )
    return {
        "rows_checked": timestamp_rows,
        "candle_ts_utc_equals_end_period_ts": True,
        "all_end_period_ts_minute_aligned": True,
        "legacy_rows": legacy_rows,
        "api_only_rows": api_only_rows,
        "api_only_local_date_mismatch_rows": api_only_local_date_mismatches,
        "all_api_only_candles_map_to_declared_station_local_event_date": True,
        "legacy_local_date_mismatch_rows": legacy_local_date_mismatches,
        "legacy_local_date_offsets_event_minus_candle_days": {
            str(offset): count for offset, count in sorted(legacy_local_date_offsets.items())
        },
        "legacy_local_date_semantics": (
            "Preserved legacy market rows may contain adjacent-day trading candles around the settlement date; "
            "this is retained source history, not reassigned to another event date."
        ),
        "future_quotes_used": 0,
        "causal_evaluable_decision_buckets": causal_denominator,
        "independent_causal_totals": dict(causal_totals),
    }


def audit_accepted_target_accounting(
    terminals: list[dict[str, Any]],
    coverage: dict[tuple[str, str], dict[str, str]],
) -> dict[str, Any]:
    accepted = {(str(row["series_ticker"]), str(row["event_date"])) for row in terminals if row.get("terminal_status") == "accepted"}
    no_market = {(str(row["series_ticker"]), str(row["event_date"])) for row in terminals if row.get("terminal_status") == "genuine_no_market"}
    malformed = {
        (str(row["series_ticker"]), str(row["event_date"]))
        for row in terminals
        if row.get("terminal_status") == "malformed_or_conflicting_result_state"
    }
    coverage_keys = set(coverage)
    if len(accepted) != 4475:
        raise ValueError(f"accepted target count drift: {len(accepted)}")
    if accepted - coverage_keys:
        raise ValueError(f"accepted targets missing from normalized coverage: {sorted(accepted - coverage_keys)[:5]}")
    if no_market & coverage_keys:
        raise ValueError(f"genuine no-market targets present in normalized coverage: {sorted(no_market & coverage_keys)[:5]}")
    if not malformed <= coverage_keys:
        raise ValueError("malformed market-present terminal missing from coverage")
    return {
        "accepted_targets": len(accepted),
        "accepted_targets_accounted_for_in_coverage": len(accepted & coverage_keys),
        "genuine_no_market_targets": len(no_market),
        "genuine_no_market_targets_absent_from_coverage": len(no_market),
        "malformed_market_present_targets": len(malformed),
        "coverage_station_dates": len(coverage_keys),
    }


def run(args: argparse.Namespace) -> dict[str, Any]:
    collector_dir = args.collector_dir.resolve()
    report_dir = args.report_dir.resolve()
    report_dir.mkdir(parents=True, exist_ok=True)
    expanded_manifest = read_json(args.expanded_source_manifest.resolve())
    old_manifest = read_json(args.old_normalized_manifest.resolve())
    new_manifest = read_json(args.new_normalized_manifest.resolve())
    missingness = read_json(args.missingness.resolve())
    integrity = verify_collection_terminal_ledger(collector_dir)
    terminals = integrity["records"]
    terminal_map = {(str(row["series_ticker"]), str(row["event_date"])): row for row in terminals}
    coverage_path = args.coverage_csv.resolve()
    coverage = read_coverage(coverage_path)
    old_coverage = read_coverage(args.old_coverage_csv.resolve())

    accounting = audit_raw_row_accounting(collector_dir, terminals, expanded_manifest, new_manifest)
    target_accounting = audit_accepted_target_accounting(terminals, coverage)
    prefix = audit_prefix_and_ladders(collector_dir, terminals)
    overlap = audit_overlap(
        old_manifest,
        new_manifest,
        terminal_map,
        report_dir / "OVERLAP_DIFFERENCE_REGISTER.csv.gz",
    )
    prior30 = audit_prior_excluded_30(
        args.old_coverage_csv.resolve(),
        terminal_map,
        report_dir / "PRIOR_EXCLUDED_30_STATUS.csv",
    )
    settlements = audit_settlements(terminals, coverage)
    timestamp_causal = audit_timestamps_and_causal(new_manifest, coverage, set(old_coverage))

    expected_totals = missingness["settlement_evaluable"]["causal_decision_bucket_totals"]
    for limit in AGE_LIMITS_MIN:
        key = f"causal_6c_age_le_{limit}m_buckets"
        if int(timestamp_causal["independent_causal_totals"][key]) != int(expected_totals[key]):
            raise ValueError(
                f"independent causal total mismatch {key}: "
                f"{timestamp_causal['independent_causal_totals'][key]} != {expected_totals[key]}"
            )
    if int(timestamp_causal["causal_evaluable_decision_buckets"]) != int(missingness["settlement_evaluable"]["decision_buckets"]):
        raise ValueError("independent causal denominator mismatch")

    payload = {
        "schema_version": SCHEMA_VERSION,
        "verdict": "PASS",
        "collection_terminal_ledger_integrity": {
            key: value for key, value in integrity.items() if key not in {"records", "manifest"}
        },
        "raw_row_accounting": accounting,
        "accepted_target_accounting": target_accounting,
        "legacy_prefix_compatibility": prefix,
        "jan1_jul3_overlap": overlap,
        "previously_excluded_30": prior30,
        "settlement_mapping": settlements,
        "timestamp_and_causal_semantics": timestamp_causal,
        "inputs": {
            "expanded_source_manifest": {"path": str(args.expanded_source_manifest.resolve()), "sha256": sha256_file(args.expanded_source_manifest.resolve())},
            "old_normalized_manifest": {"path": str(args.old_normalized_manifest.resolve()), "sha256": sha256_file(args.old_normalized_manifest.resolve())},
            "new_normalized_manifest": {"path": str(args.new_normalized_manifest.resolve()), "sha256": sha256_file(args.new_normalized_manifest.resolve())},
            "coverage_csv": {"path": str(coverage_path), "sha256": sha256_file(coverage_path)},
            "old_coverage_csv": {"path": str(args.old_coverage_csv.resolve()), "sha256": sha256_file(args.old_coverage_csv.resolve())},
            "missingness": {"path": str(args.missingness.resolve()), "sha256": sha256_file(args.missingness.resolve())},
        },
    }
    stable_json(report_dir / "FINAL_INDEPENDENT_AUDIT.json", payload)
    return payload


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--collector-dir", type=Path, required=True)
    parser.add_argument("--expanded-source-manifest", type=Path, required=True)
    parser.add_argument("--old-normalized-manifest", type=Path, required=True)
    parser.add_argument("--new-normalized-manifest", type=Path, required=True)
    parser.add_argument("--old-coverage-csv", type=Path, required=True)
    parser.add_argument("--coverage-csv", type=Path, required=True)
    parser.add_argument("--missingness", type=Path, required=True)
    parser.add_argument("--report-dir", type=Path, required=True)
    return parser.parse_args()


if __name__ == "__main__":
    parsed = parse_args()
    print(json.dumps(run(parsed), indent=2, sort_keys=True))
