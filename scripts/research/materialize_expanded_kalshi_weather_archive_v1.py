"""Materialize a deterministic expanded Kalshi weather-candle archive.

The frozen legacy 19-series CSV archive remains immutable.  This bridge copies
those rows into a new external-data directory, overlays authoritative Kalshi
contract result state from the complete collection ledger, and appends only
API-collected station-dates that were absent from the legacy archive.

No minute is synthesized, no later candle substitutes for a missing minute,
and ACIS/NWS weather outcomes are never used as Kalshi settlement evidence.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.research.kalshi_calendar_coverage_expansion_v1 import (
    REQUIRED_COLUMNS,
    SERIES_STATION,
)
from scripts.research.kalshi_collection_integrity_v1 import verify_collection_terminal_ledger


SCHEMA_VERSION = 1
MATERIALIZABLE_API_STATUSES = {
    "accepted",
    "candles_exist_settlement_unresolved",
    "malformed_or_conflicting_result_state",
}
FAIL_CLOSED_LEGACY_RESULT_STATUSES = {
    "existing_source_api_conflict",
    "malformed_or_conflicting_result_state",
    "candles_exist_settlement_unresolved",
    "ticker_or_series_mapping_failure",
}


def sha256_file(path: Path, block: int = 8 * 1024 * 1024) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while True:
            chunk = handle.read(block)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest()


def stable_json(path: Path, obj: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(obj, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    temporary.replace(path)


def clean_float(value: Any) -> float | None:
    if value is None or value == "":
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def nested_dollars(row: dict[str, Any], group: str, field: str) -> float | None:
    nested = row.get(group)
    if not isinstance(nested, dict):
        return None
    # Current Trade API candles use *_dollars fixed-point field names, while
    # the historical candlestick endpoint retains the older bare OHLC names.
    # Prefer the current field when both are present, but preserve exact
    # historical values rather than silently converting them to missing.
    value = nested.get(f"{field}_dollars")
    if value in {None, ""}:
        value = nested.get(field)
    return clean_float(value)


def flatten_candle(
    candle: dict[str, Any],
    *,
    city: str,
    station: str,
    series: str,
    event_date: str,
    event_ticker: str,
    contract: dict[str, Any],
    actual_temp: float | None,
) -> dict[str, Any]:
    timestamp = int(candle["end_period_ts"])
    ts_utc = datetime.fromtimestamp(timestamp, tz=timezone.utc).strftime("%Y-%m-%d %H:%M")
    yes_bid_close = nested_dollars(candle, "yes_bid", "close")
    yes_ask_close = nested_dollars(candle, "yes_ask", "close")
    midpoint = (
        (yes_bid_close + yes_ask_close) / 2.0
        if yes_bid_close is not None and yes_ask_close is not None
        else None
    )
    price = candle.get("price") if isinstance(candle.get("price"), dict) else {}
    result = str(contract.get("result") or "")
    row = {
        "city": city,
        "nws_station": station,
        "series_ticker": series,
        "event_date": event_date,
        "event_ticker": event_ticker,
        "bracket_ticker": contract["market_ticker"],
        "strike_type": contract.get("strike_type"),
        "floor_strike": contract.get("floor_strike"),
        "cap_strike": contract.get("cap_strike"),
        "candle_ts_utc": ts_utc,
        "end_period_ts": timestamp,
        "yes_bid_open": nested_dollars(candle, "yes_bid", "open"),
        "yes_bid_high": nested_dollars(candle, "yes_bid", "high"),
        "yes_bid_low": nested_dollars(candle, "yes_bid", "low"),
        "yes_bid_close": yes_bid_close,
        "yes_ask_open": nested_dollars(candle, "yes_ask", "open"),
        "yes_ask_high": nested_dollars(candle, "yes_ask", "high"),
        "yes_ask_low": nested_dollars(candle, "yes_ask", "low"),
        "yes_ask_close": yes_ask_close,
        "midpoint": midpoint,
        "trade_open": nested_dollars(candle, "price", "open"),
        "trade_high": nested_dollars(candle, "price", "high"),
        "trade_low": nested_dollars(candle, "price", "low"),
        "trade_close": nested_dollars(candle, "price", "close"),
        "trade_volume": clean_float(
            candle.get("volume_fp")
            if candle.get("volume_fp") not in {None, ""}
            else candle.get("volume")
        ),
        "actual_temp": actual_temp,
        "result": result,
    }
    return {column: row.get(column) for column in REQUIRED_COLUMNS}


def load_collection_manifest(collector_dir: Path) -> dict[str, Any]:
    path = collector_dir / "COLLECTION_MANIFEST.json"
    if not path.exists():
        raise FileNotFoundError(f"missing collection manifest: {path}")
    manifest = json.loads(path.read_text(encoding="utf-8"))
    if manifest.get("missing_or_unexamined"):
        raise ValueError("collection manifest is incomplete: missing_or_unexamined is nonempty")
    if int(manifest.get("terminal_rows", -1)) != int(manifest.get("expected_target_count", -2)):
        raise ValueError("collection manifest terminal row count does not equal expected target count")
    return manifest


def load_terminals(collector_dir: Path) -> dict[tuple[str, str], dict[str, Any]]:
    terminals: dict[tuple[str, str], dict[str, Any]] = {}
    terminal_root = collector_dir / "terminal"
    for path in sorted(terminal_root.glob("KXHIGH*/*.json")):
        record = json.loads(path.read_text(encoding="utf-8"))
        key = (str(record["series_ticker"]), str(record["event_date"]))
        if key in terminals and terminals[key] != record:
            raise ValueError(f"conflicting terminal records for {key}")
        terminals[key] = record
    return terminals


def series_city(legacy_path: Path) -> str:
    with legacy_path.open("r", encoding="utf-8", newline="") as handle:
        row = next(csv.DictReader(handle), None)
    if row is None or not row.get("city"):
        raise ValueError(f"cannot determine city from {legacy_path}")
    return str(row["city"])


def authoritative_result_map(terminal: dict[str, Any]) -> dict[str, str]:
    return {
        str(contract["market_ticker"]): str(contract.get("result") or "")
        for contract in terminal.get("contracts", [])
    }


def terminal_actual_temp(terminal: dict[str, Any]) -> float | None:
    values = terminal.get("settlement", {}).get("expiration_values", [])
    numeric = [clean_float(value) for value in values if value not in {None, ""}]
    numeric = [value for value in numeric if value is not None]
    if len(numeric) > 1:
        raise ValueError(
            f"multiple expiration values for {terminal.get('series_ticker')} {terminal.get('event_date')}: {numeric}"
        )
    return numeric[0] if numeric else None


def raw_payload(collector_dir: Path, digest: str) -> dict[str, Any]:
    path = collector_dir / "raw" / "sha256" / f"{digest}.json"
    if not path.exists():
        raise FileNotFoundError(f"missing raw object {digest}: {path}")
    if sha256_file(path) != digest:
        raise ValueError(f"raw object hash mismatch: {path}")
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError(f"raw object is not a JSON object: {path}")
    return payload


def candle_rows_from_chunk_payload(
    payload: dict[str, Any],
    chunk: dict[str, Any],
    market_ticker: str,
) -> list[dict[str, Any]]:
    payload_format = str(chunk.get("raw_payload_format") or "single_market_candlesticks")
    if payload_format == "single_market_candlesticks":
        candles = payload.get("candlesticks", [])
        if not isinstance(candles, list):
            raise ValueError(f"candlestick payload malformed for {market_ticker}")
        return candles
    if payload_format == "event_market_candlesticks_parallel_arrays":
        tickers = payload.get("market_tickers")
        arrays = payload.get("market_candlesticks")
        if not isinstance(tickers, list) or not isinstance(arrays, list) or len(tickers) != len(arrays):
            raise ValueError(f"event candlestick payload malformed for {market_ticker}")
        normalized = [str(ticker) for ticker in tickers]
        if normalized.count(market_ticker) != 1:
            raise ValueError(
                f"event candlestick payload does not contain exactly one {market_ticker}: {normalized}"
            )
        candles = arrays[normalized.index(market_ticker)]
        if not isinstance(candles, list):
            raise ValueError(f"event candle array malformed for {market_ticker}")
        return candles
    raise ValueError(f"unknown candle raw payload format for {market_ticker}: {payload_format}")


def write_api_terminal_rows(
    writer: csv.DictWriter,
    collector_dir: Path,
    terminal: dict[str, Any],
    *,
    city: str,
) -> tuple[int, int]:
    station = str(terminal["station"])
    series = str(terminal["series_ticker"])
    event_date = str(terminal["event_date"])
    event_ticker = str(terminal["event_ticker"])
    actual_temp = terminal_actual_temp(terminal) if terminal.get("terminal_status") == "accepted" else None
    rows_written = 0
    fail_closed_rows = 0
    for contract in terminal.get("contracts", []):
        market_ticker = str(contract.get("market_ticker") or "")
        effective_contract = dict(contract)
        if terminal.get("terminal_status") != "accepted":
            effective_contract["result"] = f"conflict:{terminal.get('terminal_status')}"
        seen_ts: dict[int, str] = {}
        for chunk in contract.get("chunks", []):
            if chunk.get("status") not in {"ok", "ok_empty"}:
                raise ValueError(
                    f"non-accepted candle chunk for {contract.get('market_ticker')}: {chunk.get('status')}"
                )
            digest = chunk.get("raw_response_sha256")
            if not digest:
                if chunk.get("status") == "ok_empty":
                    continue
                raise ValueError(f"missing raw response hash for {contract.get('market_ticker')}")
            payload = raw_payload(collector_dir, str(digest))
            candles = candle_rows_from_chunk_payload(payload, chunk, market_ticker)
            if len(candles) != int(chunk.get("candle_count", -1)):
                raise ValueError(f"candle count mismatch for {contract.get('market_ticker')}")
            for candle in candles:
                if not isinstance(candle, dict) or candle.get("end_period_ts") is None:
                    raise ValueError(f"malformed candle for {contract.get('market_ticker')}")
                ts = int(candle["end_period_ts"])
                identity = hashlib.sha256(
                    (json.dumps(candle, sort_keys=True, separators=(",", ":")) + "\n").encode("utf-8")
                ).hexdigest()
                previous = seen_ts.get(ts)
                if previous is not None:
                    if previous != identity:
                        raise ValueError(f"conflicting duplicate API candle for {contract.get('market_ticker')} {ts}")
                    continue
                seen_ts[ts] = identity
                writer.writerow(
                    flatten_candle(
                        candle,
                        city=city,
                        station=station,
                        series=series,
                        event_date=event_date,
                        event_ticker=event_ticker,
                        contract=effective_contract,
                        actual_temp=actual_temp,
                    )
                )
                rows_written += 1
                if terminal.get("terminal_status") != "accepted":
                    fail_closed_rows += 1
    return rows_written, fail_closed_rows


def materialize_series(
    series: str,
    legacy_path: Path,
    output_path: Path,
    collector_dir: Path,
    terminals: dict[tuple[str, str], dict[str, Any]],
) -> dict[str, Any]:
    city = series_city(legacy_path)
    station = SERIES_STATION[series]
    output_path.parent.mkdir(parents=True, exist_ok=True)
    temporary = output_path.with_suffix(output_path.suffix + ".tmp")
    legacy_rows = 0
    api_rows = 0
    corrected_result_rows = 0
    fail_closed_result_rows = 0
    filled_expiration_rows = 0
    with legacy_path.open("r", encoding="utf-8", newline="") as source, temporary.open(
        "w", encoding="utf-8", newline=""
    ) as destination:
        reader = csv.DictReader(source)
        if reader.fieldnames != list(REQUIRED_COLUMNS):
            raise ValueError(f"legacy schema mismatch for {legacy_path}: {reader.fieldnames}")
        writer = csv.DictWriter(destination, fieldnames=list(REQUIRED_COLUMNS), lineterminator="\n")
        writer.writeheader()
        for row in reader:
            if row.get("series_ticker") != series or row.get("nws_station") != station:
                raise ValueError(f"legacy mapping mismatch in {legacy_path}")
            terminal = terminals.get((series, str(row["event_date"])))
            if terminal and terminal.get("terminal_status") == "accepted":
                results = authoritative_result_map(terminal)
                ticker = str(row["bracket_ticker"])
                if ticker not in results:
                    raise ValueError(
                        f"accepted API/legacy contract identity mismatch for {series} "
                        f"{row['event_date']}: {ticker} absent from API ladder"
                    )
                authoritative = results[ticker]
                if authoritative not in {"yes", "no"}:
                    raise ValueError(
                        f"accepted terminal has non-binary result for {ticker}: {authoritative!r}"
                    )
                if row.get("result") != authoritative:
                    row["result"] = authoritative
                    corrected_result_rows += 1
                actual_temp = terminal_actual_temp(terminal)
                if actual_temp is not None and row.get("actual_temp", "") in {"", None}:
                    row["actual_temp"] = actual_temp
                    filled_expiration_rows += 1
            elif terminal and terminal.get("terminal_status") in FAIL_CLOSED_LEGACY_RESULT_STATUSES:
                marker = f"conflict:{terminal['terminal_status']}"
                if row.get("result") != marker:
                    row["result"] = marker
                    fail_closed_result_rows += 1
            writer.writerow({column: row.get(column, "") for column in REQUIRED_COLUMNS})
            legacy_rows += 1

        api_terminals = sorted(
            (
                record
                for (record_series, _), record in terminals.items()
                if record_series == series
                and record.get("terminal_status") in MATERIALIZABLE_API_STATUSES
                and not record.get("existing_archive_candles")
            ),
            key=lambda record: str(record["event_date"]),
        )
        for terminal in api_terminals:
            written, fail_closed_written = write_api_terminal_rows(writer, collector_dir, terminal, city=city)
            api_rows += written
            fail_closed_result_rows += fail_closed_written

    temporary.replace(output_path)
    return {
        "series_ticker": series,
        "station": station,
        "city": city,
        "legacy_source_path": str(legacy_path.resolve()),
        "legacy_source_sha256": sha256_file(legacy_path),
        "legacy_rows": legacy_rows,
        "api_rows": api_rows,
        "corrected_result_rows": corrected_result_rows,
        "fail_closed_result_rows": fail_closed_result_rows,
        "filled_expiration_rows": filled_expiration_rows,
        "output_path": str(output_path.resolve()),
        "output_rows": legacy_rows + api_rows,
        "output_bytes": output_path.stat().st_size,
        "output_sha256": sha256_file(output_path),
    }


def run(args: argparse.Namespace) -> dict[str, Any]:
    collector_dir = args.collector_dir.resolve()
    legacy_source_dir = args.legacy_source_dir.resolve()
    output_dir = args.output_dir.resolve()
    integrity = verify_collection_terminal_ledger(collector_dir)
    collection_manifest = integrity["manifest"]
    terminals = {
        (str(record["series_ticker"]), str(record["event_date"])): record
        for record in integrity["records"]
    }
    expected = int(collection_manifest["expected_target_count"])
    if len(terminals) != expected:
        raise ValueError(f"terminal file count {len(terminals)} != expected target count {expected}")

    status_counts = Counter(str(record.get("terminal_status")) for record in terminals.values())
    series_results: list[dict[str, Any]] = []
    for series in sorted(SERIES_STATION):
        legacy_path = legacy_source_dir / f"{series}_1min_2026.csv"
        if not legacy_path.exists():
            raise FileNotFoundError(legacy_path)
        output_path = output_dir / legacy_path.name
        series_results.append(
            materialize_series(series, legacy_path, output_path, collector_dir, terminals)
        )

    manifest = {
        "schema_version": SCHEMA_VERSION,
        "materializer": str(Path(__file__).resolve()),
        "materializer_sha256": sha256_file(Path(__file__)),
        "source_collection_completed_at_utc": collection_manifest.get("run_completed_at_utc"),
        "collection_manifest_path": str((collector_dir / "COLLECTION_MANIFEST.json").resolve()),
        "collection_manifest_sha256": sha256_file(collector_dir / "COLLECTION_MANIFEST.json"),
        "collection_terminal_ledger_integrity": {
            key: value
            for key, value in integrity.items()
            if key not in {"records", "manifest"}
        },
        "collection_terminal_status_counts": dict(sorted(status_counts.items())),
        "legacy_source_dir": str(legacy_source_dir),
        "output_dir": str(output_dir),
        "series": series_results,
        "totals": {
            "legacy_rows": sum(int(item["legacy_rows"]) for item in series_results),
            "api_rows": sum(int(item["api_rows"]) for item in series_results),
            "output_rows": sum(int(item["output_rows"]) for item in series_results),
            "output_bytes": sum(int(item["output_bytes"]) for item in series_results),
            "corrected_result_rows": sum(int(item["corrected_result_rows"]) for item in series_results),
            "fail_closed_result_rows": sum(int(item["fail_closed_result_rows"]) for item in series_results),
            "filled_expiration_rows": sum(int(item["filled_expiration_rows"]) for item in series_results),
        },
        "policies": {
            "legacy_rows_immutable_source": True,
            "result_overlay_source": "authoritative Kalshi collected market result only",
            "conflicting_legacy_results": "marked non-evaluable in derived copy; original legacy source remains unchanged",
            "actual_temp_fill_source": "Kalshi expiration_value only; never ACIS/NWS proxy",
            "missing_minute_synthesis": False,
            "forward_fill": False,
        },
    }
    stable_json(output_dir.parent / "EXPANDED_SOURCE_MANIFEST.json", manifest)
    return manifest


def parse_args() -> argparse.Namespace:
    repo = Path(__file__).resolve().parents[2]
    workspace = repo.parents[1] if repo.parent.name == ".worktrees" else repo
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--legacy-source-dir",
        type=Path,
        default=workspace / "data/external/legacy_gce_20260703/kalshi_1min",
    )
    parser.add_argument(
        "--collector-dir",
        type=Path,
        default=workspace / "data/external/kalshi_weather_calendar_backfill_v1",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=workspace / "data/external/kalshi_weather_calendar_expanded_v1/kalshi_1min",
    )
    return parser.parse_args()


if __name__ == "__main__":
    print(json.dumps(run(parse_args()), indent=2, sort_keys=True))
