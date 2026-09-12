"""Deterministic inventory and causal-coverage audit for historical Kalshi weather candles.

This program intentionally does not fit or score a weather model.  It treats a
market quote as causally available at decision time t only when its candle
timestamp is <= t.  Forward matches are emitted only as a diagnostic.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import os
import re
import zipfile
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
from typing import Any, Iterable
from zoneinfo import ZoneInfo

import pandas as pd
import numpy as np


SCHEMA_VERSION = 1
AGE_LIMITS_MIN = (0, 1, 2, 5, 10, 15, 30, 60)
DECISION_START = time(0, 0)
DECISION_END = time(23, 45)
LEGACY_DECISION_START = time(5, 0)
LEGACY_DECISION_END = time(19, 0)
DECISION_STEP_MIN = 15

SERIES_STATION = {
    "KXHIGHAUS": "KAUS",
    "KXHIGHCHI": "KMDW",
    "KXHIGHDEN": "KDEN",
    "KXHIGHLAX": "KLAX",
    "KXHIGHMIA": "KMIA",
    "KXHIGHNY": "KNYC",
    "KXHIGHPHIL": "KPHL",
    "KXHIGHTATL": "KATL",
    "KXHIGHTBOS": "KBOS",
    "KXHIGHTDAL": "KDFW",
    "KXHIGHTDC": "KDCA",
    "KXHIGHTHOU": "KHOU",
    "KXHIGHTLV": "KLAS",
    "KXHIGHTMIN": "KMSP",
    "KXHIGHTNOLA": "KMSY",
    "KXHIGHTOKC": "KOKC",
    "KXHIGHTPHX": "KPHX",
    "KXHIGHTSEA": "KSEA",
    "KXHIGHTSFO": "KSFO",
}

STATION_TZ = {
    "KATL": "America/New_York",
    "KAUS": "America/Chicago",
    "KBOS": "America/New_York",
    "KDCA": "America/New_York",
    "KDEN": "America/Denver",
    "KDFW": "America/Chicago",
    "KHOU": "America/Chicago",
    "KLAS": "America/Los_Angeles",
    "KLAX": "America/Los_Angeles",
    "KMDW": "America/Chicago",
    "KMIA": "America/New_York",
    "KMSP": "America/Chicago",
    "KMSY": "America/Chicago",
    "KNYC": "America/New_York",
    "KOKC": "America/Chicago",
    "KPHL": "America/New_York",
    "KPHX": "America/Phoenix",
    "KSEA": "America/Los_Angeles",
    "KSFO": "America/Los_Angeles",
}

REQUIRED_COLUMNS = (
    "city",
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
    "yes_bid_high",
    "yes_bid_low",
    "yes_bid_close",
    "yes_ask_open",
    "yes_ask_high",
    "yes_ask_low",
    "yes_ask_close",
    "midpoint",
    "trade_open",
    "trade_high",
    "trade_low",
    "trade_close",
    "trade_volume",
    "actual_temp",
    "result",
)


def sha256_file(path: Path, block: int = 8 * 1024 * 1024) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while True:
            chunk = handle.read(block)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest()


def sha256_stream(handle: Any, block: int = 8 * 1024 * 1024) -> str:
    digest = hashlib.sha256()
    while True:
        chunk = handle.read(block)
        if not chunk:
            break
        digest.update(chunk)
    return digest.hexdigest()


def stable_json(path: Path, obj: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def decision_times(
    local_date: date,
    station: str,
    start: time = DECISION_START,
    end: time = DECISION_END,
) -> list[datetime]:
    tz = ZoneInfo(STATION_TZ[station])
    current = datetime.combine(local_date, start, tzinfo=tz)
    end_dt = datetime.combine(local_date, end, tzinfo=tz)
    out: list[datetime] = []
    while current <= end_dt:
        out.append(current.astimezone(timezone.utc))
        current += timedelta(minutes=DECISION_STEP_MIN)
    return out


def clean_float(value: Any) -> float | None:
    if value is None or pd.isna(value) or value == "":
        return None
    x = float(value)
    return x if math.isfinite(x) else None


def contract_signature(row: pd.Series) -> tuple[str, float | None, float | None]:
    return (
        str(row["strike_type"]),
        clean_float(row["floor_strike"]),
        clean_float(row["cap_strike"]),
    )


def source_csvs(source_dir: Path) -> list[Path]:
    return sorted(source_dir.glob("KXHIGH*_1min_2026.csv"))


def validate_active_source_manifest_binding(
    manifest_payload: dict[str, Any],
    source_dir: Path,
    csvs: list[Path],
    source_hashes: dict[str, str],
    normalized_series: list[dict[str, Any]],
) -> dict[str, Any]:
    """Bind a supplied expanded-source manifest to the exact CSV bytes audited."""
    items = manifest_payload.get("series")
    if not isinstance(items, list):
        raise ValueError("active source manifest missing series list")
    by_series: dict[str, dict[str, Any]] = {}
    for item in items:
        if not isinstance(item, dict) or not item.get("series_ticker"):
            raise ValueError("active source manifest contains malformed series entry")
        series = str(item["series_ticker"])
        if series in by_series:
            raise ValueError(f"active source manifest duplicates series {series}")
        by_series[series] = item

    normalized_by_series = {str(item["series_ticker"]): item for item in normalized_series}
    observed_series = set(normalized_by_series)
    if set(by_series) != observed_series:
        raise ValueError(
            f"active source manifest series mismatch: manifest={sorted(by_series)} observed={sorted(observed_series)}"
        )
    manifest_output_dir = manifest_payload.get("output_dir")
    if manifest_output_dir and Path(str(manifest_output_dir)).resolve() != source_dir.resolve():
        raise ValueError(
            f"active source manifest output_dir mismatch: {Path(str(manifest_output_dir)).resolve()} != {source_dir.resolve()}"
        )

    csv_by_name = {path.name: path.resolve() for path in csvs}
    if len(csv_by_name) != len(csvs):
        raise ValueError("duplicate active source CSV basenames")
    bound: list[dict[str, Any]] = []
    for series in sorted(observed_series):
        item = by_series[series]
        normalized = normalized_by_series[series]
        source_path = Path(str(normalized["source_file"])).resolve()
        manifest_path = Path(str(item.get("output_path") or "")).resolve()
        if manifest_path != source_path:
            raise ValueError(f"active source manifest path mismatch for {series}: {manifest_path} != {source_path}")
        if csv_by_name.get(source_path.name) != source_path:
            raise ValueError(f"active source file for {series} not in audited source directory: {source_path}")
        observed_hash = source_hashes[source_path.name]
        if str(item.get("output_sha256") or "") != observed_hash:
            raise ValueError(f"active source manifest SHA-256 mismatch for {series}")
        if int(item.get("output_bytes", -1)) != source_path.stat().st_size:
            raise ValueError(f"active source manifest byte-count mismatch for {series}")
        if int(item.get("output_rows", -1)) != int(normalized["row_count"]):
            raise ValueError(f"active source manifest row-count mismatch for {series}")
        bound.append(
            {
                "series_ticker": series,
                "path": str(source_path),
                "bytes": source_path.stat().st_size,
                "rows": int(normalized["row_count"]),
                "sha256": observed_hash,
            }
        )
    return {
        "verified": True,
        "series_count": len(bound),
        "source_dir": str(source_dir.resolve()),
        "series": bound,
    }


@dataclass
class EventAudit:
    row: dict[str, Any]
    contract_defs: list[dict[str, Any]]
    definition_conflicts: list[dict[str, Any]]
    record_conflicts: list[dict[str, Any]]
    exact_duplicate_rows: int
    bucket_rows: list[dict[str, Any]]


def _quote_match_detail(
    event: pd.DataFrame,
    event_date: date,
    station: str,
    tickers: list[str],
    *,
    start: time = DECISION_START,
    end: time = DECISION_END,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    # Store sorted nanosecond timestamps rather than repeatedly filtering pandas
    # Series at each decision point.  np.searchsorted preserves the exact same
    # latest-<=t / first->t semantics in O(log n) per contract and decision.
    by_contract: dict[str, np.ndarray] = {}
    for ticker in tickers:
        c = event[event["bracket_ticker"] == ticker].copy()
        c = c[c["yes_bid_close"].notna() & c["yes_ask_close"].notna()]
        by_contract[ticker] = np.sort(c["_ts"].astype("int64").to_numpy())

    result: dict[str, Any] = {f"causal_6c_age_le_{limit}m_buckets": 0 for limit in AGE_LIMITS_MIN}
    result.update(
        {
            "decision_bucket_count": len(decision_times(event_date, station, start, end)),
            "causal_6c_any_age_buckets": 0,
            "forward_6c_available_buckets": 0,
            "forward_6c_delay_le_1m_buckets": 0,
            "forward_6c_delay_le_2m_buckets": 0,
            "forward_6c_delay_le_5m_buckets": 0,
            "forward_6c_delay_le_10m_buckets": 0,
            "forward_max_delay_min_median": None,
            "forward_max_delay_min_p95": None,
            "causal_max_quote_age_min_median": None,
            "causal_max_quote_age_min_p95": None,
        }
    )
    if len(tickers) != 6:
        return result, []

    causal_max_ages: list[float] = []
    forward_max_delays: list[float] = []
    bucket_rows: list[dict[str, Any]] = []
    for dt in decision_times(event_date, station, start, end):
        ts = pd.Timestamp(dt)
        ts_ns = ts.value
        causal_ages: list[float] = []
        forward_delays: list[float] = []
        causal_ok = True
        forward_ok = True
        for ticker in tickers:
            times = by_contract[ticker]
            prior_idx = int(np.searchsorted(times, ts_ns, side="right")) - 1
            if prior_idx < 0:
                causal_ok = False
            else:
                age = (ts_ns - int(times[prior_idx])) / 60_000_000_000.0
                if age < -1e-9:
                    raise AssertionError("negative causal quote age")
                causal_ages.append(age)
            later_idx = int(np.searchsorted(times, ts_ns, side="right"))
            if later_idx >= len(times):
                forward_ok = False
            else:
                delay = (int(times[later_idx]) - ts_ns) / 60_000_000_000.0
                if delay <= 0:
                    raise AssertionError("nonpositive forward delay")
                forward_delays.append(delay)
        if causal_ok:
            max_age = max(causal_ages)
            causal_max_ages.append(max_age)
            result["causal_6c_any_age_buckets"] += 1
            for limit in AGE_LIMITS_MIN:
                if max_age <= limit + 1e-9:
                    result[f"causal_6c_age_le_{limit}m_buckets"] += 1
        else:
            max_age = None
        if forward_ok:
            max_delay = max(forward_delays)
            forward_max_delays.append(max_delay)
            result["forward_6c_available_buckets"] += 1
            for limit in (1, 2, 5, 10):
                if max_delay <= limit + 1e-9:
                    result[f"forward_6c_delay_le_{limit}m_buckets"] += 1
        else:
            max_delay = None
        local_dt = dt.astimezone(ZoneInfo(STATION_TZ[station]))
        bucket_row = {
            "local_time": local_dt.strftime("%H:%M"),
            "causal_6c_any_age": int(causal_ok),
            "causal_max_quote_age_min": max_age,
            "forward_6c_available": int(forward_ok),
            "forward_max_delay_min": max_delay,
        }
        for limit in AGE_LIMITS_MIN:
            bucket_row[f"causal_6c_age_le_{limit}m"] = int(
                causal_ok and max_age is not None and max_age <= limit + 1e-9
            )
        for limit in (1, 2, 5, 10):
            bucket_row[f"forward_6c_delay_le_{limit}m"] = int(
                forward_ok and max_delay is not None and max_delay <= limit + 1e-9
            )
        bucket_rows.append(bucket_row)

    if causal_max_ages:
        series = pd.Series(causal_max_ages)
        result["causal_max_quote_age_min_median"] = round(float(series.median()), 6)
        result["causal_max_quote_age_min_p95"] = round(float(series.quantile(0.95)), 6)
    if forward_max_delays:
        series = pd.Series(forward_max_delays)
        result["forward_max_delay_min_median"] = round(float(series.median()), 6)
        result["forward_max_delay_min_p95"] = round(float(series.quantile(0.95)), 6)
    return result, bucket_rows


def _quote_match_stats(
    event: pd.DataFrame,
    event_date: date,
    station: str,
    tickers: list[str],
    *,
    start: time = DECISION_START,
    end: time = DECISION_END,
) -> dict[str, Any]:
    return _quote_match_detail(event, event_date, station, tickers, start=start, end=end)[0]


def audit_event(event: pd.DataFrame) -> EventAudit:
    series_values = sorted(event["series_ticker"].dropna().astype(str).unique())
    station_values = sorted(event["nws_station"].dropna().astype(str).unique())
    date_values = sorted(event["event_date"].dropna().astype(str).unique())
    event_tickers = sorted(event["event_ticker"].dropna().astype(str).unique())
    if len(series_values) != 1 or len(station_values) != 1 or len(date_values) != 1 or len(event_tickers) != 1:
        raise ValueError(
            f"ambiguous event identity series={series_values} station={station_values} "
            f"dates={date_values} events={event_tickers}"
        )
    series = series_values[0]
    station = station_values[0]
    event_date_s = date_values[0]
    event_ticker = event_tickers[0]
    expected_station = SERIES_STATION.get(series)
    if expected_station is None or station != expected_station:
        raise ValueError(f"fail-closed station mapping for {series}: raw={station} expected={expected_station}")

    definition_conflicts: list[dict[str, Any]] = []
    contract_defs: list[dict[str, Any]] = []
    for ticker, group in event.groupby("bracket_ticker", sort=True):
        signature_frame = group[["strike_type", "floor_strike", "cap_strike"]].drop_duplicates()
        signatures = sorted(
            [
                (
                    str(r.strike_type),
                    clean_float(r.floor_strike),
                    clean_float(r.cap_strike),
                )
                for r in signature_frame.itertuples(index=False)
            ],
            key=str,
        )
        if len(signatures) != 1:
            definition_conflicts.append({"bracket_ticker": ticker, "signatures": signatures})
            continue
        kind, floor, cap = signatures[0]
        contract_defs.append({"bracket_ticker": str(ticker), "strike_type": kind, "floor_strike": floor, "cap_strike": cap})

    key_cols = ["series_ticker", "event_ticker", "bracket_ticker", "end_period_ts"]
    quote_cols = [
        "candle_ts_utc", "strike_type", "floor_strike", "cap_strike",
        "yes_bid_open", "yes_bid_high", "yes_bid_low", "yes_bid_close",
        "yes_ask_open", "yes_ask_high", "yes_ask_low", "yes_ask_close",
        "midpoint", "trade_open", "trade_high", "trade_low", "trade_close", "trade_volume",
        "actual_temp", "result",
    ]
    dup_mask = event.duplicated(key_cols, keep=False)
    exact_duplicate_rows = 0
    record_conflicts: list[dict[str, Any]] = []
    if dup_mask.any():
        dup = event.loc[dup_mask, key_cols + quote_cols].copy()
        dup["_payload_hash"] = pd.util.hash_pandas_object(
            dup[quote_cols], index=False, categorize=True
        ).to_numpy()
        grouped = (
            dup.groupby(key_cols, dropna=False, sort=True)["_payload_hash"]
            .agg(row_count="size", payload_count="nunique")
            .reset_index()
        )
        exact = grouped[grouped["payload_count"] == 1]
        exact_duplicate_rows = int((exact["row_count"] - 1).sum())
        conflicts = grouped[grouped["payload_count"] > 1]
        for r in conflicts.itertuples(index=False):
            key = [getattr(r, c) for c in key_cols]
            record_conflicts.append(
                {
                    "key": [None if pd.isna(x) else x for x in key],
                    "row_count": int(r.row_count),
                    "payload_count": int(r.payload_count),
                }
            )

    tickers = sorted(event["bracket_ticker"].dropna().astype(str).unique())
    event_day = date.fromisoformat(event_date_s)
    match_stats, bucket_rows = _quote_match_detail(event, event_day, station, tickers)
    legacy_stats = _quote_match_stats(
        event,
        event_day,
        station,
        tickers,
        start=LEGACY_DECISION_START,
        end=LEGACY_DECISION_END,
    )
    quote_present = event["yes_bid_close"].notna() & event["yes_ask_close"].notna()
    actuals = sorted({float(x) for x in event["actual_temp"].dropna().unique() if math.isfinite(float(x))})
    results = sorted(event["result"].dropna().astype(str).unique())

    row = {
        "station": station,
        "series_ticker": series,
        "event_date": event_date_s,
        "event_ticker": event_ticker,
        "raw_row_count": int(len(event)),
        "first_candle_ts_utc": event["_ts"].min().isoformat().replace("+00:00", "Z"),
        "last_candle_ts_utc": event["_ts"].max().isoformat().replace("+00:00", "Z"),
        "contract_count": len(tickers),
        "six_contract_complete": len(tickers) == 6 and not definition_conflicts,
        "rows_with_two_sided_close_quote": int(quote_present.sum()),
        "rows_without_two_sided_close_quote": int((~quote_present).sum()),
        "captured_actual_temp_values": "|".join(str(x) for x in actuals),
        "captured_result_values": "|".join(results),
        "settlement_evaluable": results == ["no", "yes"],
        "definition_conflict_count": len(definition_conflicts),
        "record_conflict_count": len(record_conflicts),
        "exact_duplicate_rows": exact_duplicate_rows,
        **match_stats,
        **{f"legacy_05_19_{k}": v for k, v in legacy_stats.items()},
    }
    for bucket in bucket_rows:
        bucket.update(
            {
                "station": station,
                "series_ticker": series,
                "event_date": event_date_s,
                "event_ticker": event_ticker,
                "settlement_evaluable": results == ["no", "yes"],
            }
        )
    return EventAudit(
        row,
        contract_defs,
        definition_conflicts,
        record_conflicts,
        exact_duplicate_rows,
        bucket_rows,
    )


def read_series(path: Path) -> pd.DataFrame:
    header = list(pd.read_csv(path, nrows=0).columns)
    missing = [c for c in REQUIRED_COLUMNS if c not in header]
    if missing:
        raise ValueError(f"{path}: missing required columns {missing}")
    df = pd.read_csv(path, usecols=list(REQUIRED_COLUMNS), low_memory=False)
    df["_ts"] = pd.to_datetime(df["candle_ts_utc"], utc=True, errors="raise")
    epoch = pd.to_datetime(df["end_period_ts"], unit="s", utc=True, errors="raise")
    if not (epoch == df["_ts"]).all():
        mismatch = int((epoch != df["_ts"]).sum())
        raise ValueError(f"{path}: candle_ts_utc/end_period_ts mismatch in {mismatch} rows")
    for c in ("floor_strike", "cap_strike", "yes_bid_close", "yes_ask_close", "actual_temp"):
        df[c] = pd.to_numeric(df[c], errors="coerce")
    return df


def load_settlement_audit(repo_root: Path) -> dict[tuple[str, str], dict[str, Any]]:
    path = repo_root / "reports/research/intraday_kalshi_settlement_rule_audit_v1/AUDIT_V1.json"
    if not path.exists():
        return {}
    data = json.loads(path.read_text(encoding="utf-8"))
    out: dict[tuple[str, str], dict[str, Any]] = {}
    for station, info in data.get("stations", {}).items():
        start = date.fromisoformat(info["event_date_start"])
        end = date.fromisoformat(info["event_date_end"])
        missing = set(info.get("missing_expiration_dates", []))
        mismatch_dates = {m["event_local_date"]: m for m in info.get("label_mismatches", [])}
        d = start
        while d <= end:
            ds = d.isoformat()
            out[(station, ds)] = {
                "kalshi_settlement_capture_status": "missing" if ds in missing else "captured",
                "kalshi_vs_proxy_status": "mismatch" if ds in mismatch_dates else ("not_comparable" if ds in missing else "match"),
                "settlement_audit_source": str(path.relative_to(repo_root)).replace("\\", "/"),
            }
            d += timedelta(days=1)
    return out


def inventory_cloud_market_artifacts(cloud_root: Path) -> dict[str, Any]:
    if not cloud_root.exists():
        return {"present": False, "files": []}
    candidates = sorted(
        p for p in cloud_root.rglob("*")
        if p.is_file() and ("market_candles" in p.parts or re.search(r"(?:quotes|market).*\.(?:csv|jsonl|json)$", p.name, re.I))
    )
    files: list[dict[str, Any]] = []
    for path in candidates:
        rel = str(path.relative_to(cloud_root)).replace("\\", "/")
        entry: dict[str, Any] = {"path": rel, "bytes": path.stat().st_size, "sha256": sha256_file(path)}
        if path.suffix.lower() == ".csv" and path.stat().st_size < 100_000_000:
            try:
                frame = pd.read_csv(path, low_memory=False)
                entry["rows"] = len(frame)
                for col in ("station", "nws_station", "series_ticker", "event_date", "event_local_date"):
                    if col in frame.columns:
                        vals = sorted(frame[col].dropna().astype(str).unique())
                        entry[f"{col}_unique"] = vals[:100]
                        entry[f"{col}_unique_count"] = len(vals)
            except Exception as exc:  # inventory only; preserve the failure
                entry["read_error"] = f"{type(exc).__name__}: {exc}"
        files.append(entry)
    return {"present": True, "file_count": len(files), "files": files}


def run_audit(args: argparse.Namespace) -> None:
    repo_root = Path(args.repo_root).resolve()
    source_dir = Path(args.source_dir).resolve()
    zip_path = Path(args.zip_path).resolve()
    report_dir = Path(args.report_dir).resolve()
    report_dir.mkdir(parents=True, exist_ok=True)
    output_dir = Path(args.output_dir).resolve()
    output_dir.mkdir(parents=True, exist_ok=True)

    csvs = source_csvs(source_dir)
    if len(csvs) != 19:
        raise SystemExit(f"expected 19 source CSVs, found {len(csvs)} in {source_dir}")

    file_inventory: list[dict[str, Any]] = []
    extracted_hashes: dict[str, str] = {}
    for path in csvs:
        digest = sha256_file(path)
        extracted_hashes[path.name] = digest
        file_inventory.append({"name": path.name, "bytes": path.stat().st_size, "sha256": digest})

    zip_sha = sha256_file(zip_path)
    zip_members: list[dict[str, Any]] = []
    with zipfile.ZipFile(zip_path) as archive:
        for info in sorted((i for i in archive.infolist() if not i.is_dir()), key=lambda x: x.filename):
            with archive.open(info, "r") as handle:
                member_hash = sha256_stream(handle)
            name = Path(info.filename).name
            zip_members.append(
                {
                    "name": info.filename,
                    "bytes": info.file_size,
                    "compressed_bytes": info.compress_size,
                    "sha256": member_hash,
                    "matches_extracted_sha256": extracted_hashes.get(name) == member_hash,
                }
            )

    coverage_rows: list[dict[str, Any]] = []
    decision_bucket_rows: list[dict[str, Any]] = []
    mapping_events: list[dict[str, Any]] = []
    definition_conflicts: list[dict[str, Any]] = []
    record_conflicts: list[dict[str, Any]] = []
    totals = Counter()
    normalized_series: list[dict[str, Any]] = []
    settlement = load_settlement_audit(repo_root)

    for path in csvs:
        frame = read_series(path)
        normalized_path = output_dir / f"{path.stem}.parquet"
        normalized = frame.drop(columns=["_ts"]).copy()
        normalized["source_sha256"] = extracted_hashes[path.name]
        normalized["source_acquisition_location"] = str(path)
        normalized.to_parquet(normalized_path, index=False, compression="zstd")
        normalized_series.append(
            {
                "series_ticker": str(frame["series_ticker"].iloc[0]),
                "source_file": str(path),
                "source_bytes": path.stat().st_size,
                "source_sha256": extracted_hashes[path.name],
                "normalized_path": str(normalized_path),
                "normalized_bytes": normalized_path.stat().st_size,
                "normalized_sha256": sha256_file(normalized_path),
                "row_count": len(frame),
                "first_timestamp": frame["_ts"].min().isoformat().replace("+00:00", "Z"),
                "last_timestamp": frame["_ts"].max().isoformat().replace("+00:00", "Z"),
            }
        )
        totals["raw_rows"] += len(frame)
        for (_, _), event in frame.groupby(["event_date", "event_ticker"], sort=True):
            audited = audit_event(event)
            key = (audited.row["station"], audited.row["event_date"])
            audited.row.update(
                settlement.get(
                    key,
                    {
                        "kalshi_settlement_capture_status": "not_in_existing_settlement_audit",
                        "kalshi_vs_proxy_status": "not_in_existing_settlement_audit",
                        "settlement_audit_source": "",
                    },
                )
            )
            coverage_rows.append(audited.row)
            decision_bucket_rows.extend(audited.bucket_rows)
            mapping_events.append(
                {
                    "station": audited.row["station"],
                    "series_ticker": audited.row["series_ticker"],
                    "event_date": audited.row["event_date"],
                    "event_ticker": audited.row["event_ticker"],
                    "contracts": audited.contract_defs,
                }
            )
            for item in audited.definition_conflicts:
                definition_conflicts.append({**{k: audited.row[k] for k in ("station", "series_ticker", "event_date", "event_ticker")}, **item})
            for item in audited.record_conflicts:
                record_conflicts.append({**{k: audited.row[k] for k in ("station", "series_ticker", "event_date", "event_ticker")}, **item})
            totals["exact_duplicate_rows"] += audited.exact_duplicate_rows

    coverage = pd.DataFrame(coverage_rows).sort_values(["station", "event_date"]).reset_index(drop=True)
    coverage_path = report_dir / "COVERAGE_BY_STATION_DATE.csv"
    coverage.to_csv(coverage_path, index=False, lineterminator="\n")

    bucket_detail = pd.DataFrame(decision_bucket_rows)
    bucket_detail_path = output_dir / "decision_bucket_match_detail.parquet"
    bucket_detail.to_parquet(bucket_detail_path, index=False, compression="zstd")
    bucket_detail_artifact = {
        "path": str(bucket_detail_path),
        "rows": len(bucket_detail),
        "bytes": bucket_detail_path.stat().st_size,
        "sha256": sha256_file(bucket_detail_path),
        "contains_exact_forward_delay": True,
        "forward_policy": "first strictly later two-sided candle independently per contract; exact maximum six-contract delay retained per decision bucket",
    }
    bucket_metric_cols = [
        "causal_6c_any_age",
        *[f"causal_6c_age_le_{limit}m" for limit in AGE_LIMITS_MIN],
        "forward_6c_available",
        "forward_6c_delay_le_1m",
        "forward_6c_delay_le_2m",
        "forward_6c_delay_le_5m",
        "forward_6c_delay_le_10m",
    ]
    bucket_coverage = (
        bucket_detail.groupby(["station", "local_time"], sort=True)[bucket_metric_cols]
        .agg(["count", "sum"])
    )
    bucket_coverage.columns = [f"{metric}_{agg}" for metric, agg in bucket_coverage.columns]
    bucket_coverage = bucket_coverage.reset_index()
    for metric in bucket_metric_cols:
        bucket_coverage[f"{metric}_fraction"] = (
            bucket_coverage[f"{metric}_sum"] / bucket_coverage[f"{metric}_count"]
        )
    bucket_coverage.to_csv(
        report_dir / "COVERAGE_BY_LOCAL_DECISION_BUCKET.csv",
        index=False,
        lineterminator="\n",
    )

    delay_bins = [-math.inf, 1, 2, 5, 10, 30, 60, math.inf]
    delay_labels = ["<=1m", ">1-2m", ">2-5m", ">5-10m", ">10-30m", ">30-60m", ">60m"]
    forward_rows = bucket_detail[bucket_detail["forward_max_delay_min"].notna()].copy()
    forward_rows["delay_stratum"] = pd.cut(
        forward_rows["forward_max_delay_min"],
        bins=delay_bins,
        labels=delay_labels,
        right=True,
        include_lowest=True,
    )
    strata_rows: list[dict[str, Any]] = []
    for scope, scoped in (
        ("all_raw_station_dates", bucket_detail),
        ("settlement_evaluable_station_dates", bucket_detail[bucket_detail["settlement_evaluable"]]),
    ):
        available = scoped[scoped["forward_max_delay_min"].notna()].copy()
        available["delay_stratum"] = pd.cut(
            available["forward_max_delay_min"],
            bins=delay_bins,
            labels=delay_labels,
            right=True,
            include_lowest=True,
        )
        counts = available["delay_stratum"].value_counts(sort=False)
        for label in delay_labels:
            strata_rows.append(
                {
                    "scope": scope,
                    "delay_stratum": label,
                    "decision_buckets": int(counts.get(label, 0)),
                    "scope_decision_buckets": len(scoped),
                }
            )
        strata_rows.append(
            {
                "scope": scope,
                "delay_stratum": "no_complete_future_six_contract_state",
                "decision_buckets": int(scoped["forward_max_delay_min"].isna().sum()),
                "scope_decision_buckets": len(scoped),
            }
        )
    forward_strata = pd.DataFrame(strata_rows)
    forward_strata["fraction_of_scope"] = (
        forward_strata["decision_buckets"] / forward_strata["scope_decision_buckets"]
    )
    forward_strata.to_csv(
        report_dir / "FORWARD_DELAY_STRATA.csv",
        index=False,
        lineterminator="\n",
    )

    station_summary: dict[str, Any] = {}
    for station, group in coverage.groupby("station", sort=True):
        station_summary[station] = {
            "series_ticker": group["series_ticker"].iloc[0],
            "station_dates": len(group),
            "earliest_event_date": group["event_date"].min(),
            "latest_event_date": group["event_date"].max(),
            "six_contract_complete_dates": int(group["six_contract_complete"].sum()),
            "raw_rows": int(group["raw_row_count"].sum()),
        }

    age_totals = {
        f"causal_6c_age_le_{limit}m_buckets": int(coverage[f"causal_6c_age_le_{limit}m_buckets"].sum())
        for limit in AGE_LIMITS_MIN
    }
    evaluable_coverage = coverage[coverage["settlement_evaluable"]].copy()
    evaluable_age_totals = {
        f"causal_6c_age_le_{limit}m_buckets": int(
            evaluable_coverage[f"causal_6c_age_le_{limit}m_buckets"].sum()
        )
        for limit in AGE_LIMITS_MIN
    }
    legacy_age_totals = {
        f"causal_6c_age_le_{limit}m_buckets": int(
            coverage[f"legacy_05_19_causal_6c_age_le_{limit}m_buckets"].sum()
        )
        for limit in AGE_LIMITS_MIN
    }
    cloud_inventory = inventory_cloud_market_artifacts(Path(args.cloud_root).resolve())

    external_source_manifest: dict[str, Any] | None = None
    if args.source_manifest:
        source_manifest_path = Path(args.source_manifest).resolve()
        if not source_manifest_path.exists():
            raise SystemExit(f"source manifest not found: {source_manifest_path}")
        source_manifest_payload = json.loads(source_manifest_path.read_text(encoding="utf-8"))
        manifest_binding = validate_active_source_manifest_binding(
            source_manifest_payload,
            source_dir,
            csvs,
            extracted_hashes,
            normalized_series,
        )
        external_source_manifest = {
            "path": str(source_manifest_path),
            "bytes": source_manifest_path.stat().st_size,
            "sha256": sha256_file(source_manifest_path),
            "payload": source_manifest_payload,
            "binding": manifest_binding,
        }

    source_inventory = {
        "schema_version": SCHEMA_VERSION,
        "inventory_stage": "final_existing_source_inventory",
        "git_base": args.git_base,
        "sources": {
            "active_source_csvs": {
                "path": str(source_dir),
                "file_count": len(csvs),
                "total_bytes": sum(p.stat().st_size for p in csvs),
                "files": file_inventory,
            },
            "legacy_gce_base_zip": {
                "path": str(zip_path),
                "bytes": zip_path.stat().st_size,
                "sha256": zip_sha,
                "members": zip_members,
                "all_members_match_extracted": all(x["matches_extracted_sha256"] for x in zip_members),
            },
            "active_source_manifest": external_source_manifest,
            "downloaded_google_cloud_market_artifacts": cloud_inventory,
            "repo_tracked_raw_kalshi_1min_present": (repo_root / "data/raw/kalshi_1min").exists(),
        },
        "coverage": {
            "unique_calendar_dates": int(coverage["event_date"].nunique()),
            "unique_station_dates": len(coverage),
            "settlement_evaluable_calendar_dates": int(evaluable_coverage["event_date"].nunique()),
            "settlement_evaluable_station_dates": len(evaluable_coverage),
            "station_count": int(coverage["station"].nunique()),
            "series_count": int(coverage["series_ticker"].nunique()),
            "earliest_event_date": coverage["event_date"].min(),
            "latest_event_date": coverage["event_date"].max(),
            "station_summary": station_summary,
        },
    }
    stable_json(report_dir / "SOURCE_INVENTORY.json", source_inventory)

    mapping_audit = {
        "schema_version": SCHEMA_VERSION,
        "series_station_mapping": SERIES_STATION,
        "station_timezones": STATION_TZ,
        "event_count": len(mapping_events),
        "events_with_exactly_six_contracts": int(coverage["six_contract_complete"].sum()),
        "definition_conflicts": definition_conflicts,
        "event_contracts": mapping_events,
        "bracket_semantics": {
            "less": "settlement_value < cap_strike",
            "between": "floor_strike <= settlement_value <= cap_strike",
            "greater": "settlement_value > floor_strike",
        },
    }
    stable_json(report_dir / "CONTRACT_MAPPING_AUDIT.json", mapping_audit)

    missingness = {
        "schema_version": SCHEMA_VERSION,
        "raw_rows": int(totals["raw_rows"]),
        "station_dates": len(coverage),
        "six_contract_incomplete_station_dates": int((~coverage["six_contract_complete"]).sum()),
        "rows_without_two_sided_close_quote": int(coverage["rows_without_two_sided_close_quote"].sum()),
        "exact_duplicate_rows": int(totals["exact_duplicate_rows"]),
        "record_conflicts": record_conflicts,
        "definition_conflicts": definition_conflicts,
        "causal_decision_bucket_totals": age_totals,
        "settlement_evaluable": {
            "station_dates": len(evaluable_coverage),
            "calendar_dates": int(evaluable_coverage["event_date"].nunique()),
            "decision_buckets": int(evaluable_coverage["decision_bucket_count"].sum()),
            "causal_decision_bucket_totals": evaluable_age_totals,
        },
        "decision_surface": {
            "primary": "all 96 quarter-hour buckets from 00:00 through 23:45 local event date; diagnostic coverage grid only, not a production decision-time assumption",
            "legacy_comparison": "57 quarter-hour buckets from 05:00 through 19:00 local, retained only to reproduce prior feasibility accounting",
            "legacy_05_19_causal_decision_bucket_totals": legacy_age_totals,
        },
        "forward_diagnostic": {
            "policy": "first strictly later two-sided candle independently per contract; never used as causal state",
            "exact_delay_artifact": bucket_detail_artifact,
            "delay_strata_csv": str((report_dir / "FORWARD_DELAY_STRATA.csv").resolve()),
            "six_contract_available_buckets": int(coverage["forward_6c_available_buckets"].sum()),
            "delay_le_1m_buckets": int(coverage["forward_6c_delay_le_1m_buckets"].sum()),
            "delay_le_2m_buckets": int(coverage["forward_6c_delay_le_2m_buckets"].sum()),
            "delay_le_5m_buckets": int(coverage["forward_6c_delay_le_5m_buckets"].sum()),
            "delay_le_10m_buckets": int(coverage["forward_6c_delay_le_10m_buckets"].sum()),
        },
    }
    stable_json(report_dir / "MISSINGNESS_AND_CONFLICTS.json", missingness)

    manifest = {
        "schema_version": SCHEMA_VERSION,
        "normalizer": str(Path(__file__).relative_to(repo_root)).replace("\\", "/"),
        "normalizer_sha256": sha256_file(Path(__file__)),
        "normalization_policy": {
            "preserve_raw_columns": True,
            "synthesize_missing_quotes": False,
            "source_identity_columns": ["source_sha256", "source_acquisition_location"],
            "ambiguous_station_mapping": "fail_closed",
            "ambiguous_contract_definition": "record_conflict_and_exclude_from_six_contract_complete",
            "causal_match": "latest two-sided quote with timestamp <= decision time independently per contract",
            "forward_diagnostic": "first two-sided quote with timestamp > decision time independently per contract",
            "decision_surface": "00:00-23:45 local event day in 15-minute buckets; 05:00-19:00 retained only as a labeled legacy comparison",
        },
        "source_zip_sha256": zip_sha,
        "source_manifest_sha256": external_source_manifest["sha256"] if external_source_manifest else None,
        "source_csv_count": len(csvs),
        "normalized_partitions": normalized_series,
        "decision_bucket_match_detail": bucket_detail_artifact,
        "total_rows": int(totals["raw_rows"]),
    }
    stable_json(report_dir / "NORMALIZED_DATASET_MANIFEST.json", manifest)

    print(json.dumps({
        "calendar_dates": int(coverage["event_date"].nunique()),
        "station_dates": len(coverage),
        "settlement_evaluable_calendar_dates": int(evaluable_coverage["event_date"].nunique()),
        "settlement_evaluable_station_dates": len(evaluable_coverage),
        "raw_rows": int(totals["raw_rows"]),
        "six_contract_complete": int(coverage["six_contract_complete"].sum()),
        **age_totals,
        "record_conflicts": len(record_conflicts),
        "definition_conflicts": len(definition_conflicts),
    }, indent=2, sort_keys=True))


def parse_args() -> argparse.Namespace:
    here = Path(__file__).resolve()
    repo = here.parents[2]
    workspace = repo.parents[1] if repo.parent.name == ".worktrees" else repo
    parser = argparse.ArgumentParser()
    parser.add_argument("--repo-root", default=str(repo))
    parser.add_argument("--source-dir", default=str(workspace / "data/external/legacy_gce_20260703/kalshi_1min"))
    parser.add_argument("--zip-path", default=str(workspace / "data/external/legacy_gce_20260703/all_weather_data.zip"))
    parser.add_argument(
        "--report-dir",
        default=str(repo / "reports/research/kalshi_calendar_coverage_expansion_v1"),
    )
    parser.add_argument("--source-manifest")
    parser.add_argument("--cloud-root", default=str(workspace / "data/external/google_cloud"))
    parser.add_argument("--output-dir", default=str(workspace / "data/processed/kalshi_calendar_coverage_expansion_v1/normalized"))
    parser.add_argument("--git-base", default="a23c989010ebefb68f80a57722b39c015251ee42")
    return parser.parse_args()


if __name__ == "__main__":
    run_audit(parse_args())
