#!/usr/bin/env python3
"""Capture and recheck final Kalshi records for the frozen exact-minute sample.

This is a source-lineage audit only. It does not read weather probabilities,
compute model scores, evaluate trades, or use current quotes. It retrieves only
the frozen market/event identities from Kalshi's unauthenticated public API.
"""

from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import json
import os
import tempfile
import time
from contextlib import contextmanager
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any, Iterable
from urllib.parse import urlencode

import requests


BASE_URL = "https://external-api.kalshi.com/trade-api/v2"
EXPECTED_SOURCE_SHA256 = "0f6cf97fc4f069cf2d598253f0abe1a6fab0c1ae8e67950d9a828e8de1331f77"
EXPECTED_EXACT_ROWS = 10_652
EXPECTED_STATION_DATES = 755
EXPECTED_STATIONS = 8
EXPECTED_EVENTS = 755
EXPECTED_MARKETS = 4_530
SCHEMA_VERSION = 1


class CaptureError(RuntimeError):
    """Raised when an input, capture, or source response fails closed."""


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def canonical_json_bytes(value: Any) -> bytes:
    return json.dumps(value, sort_keys=True, ensure_ascii=True, separators=(",", ":")).encode("utf-8")


def sha256_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def event_for_market_ticker(ticker: str) -> str:
    event_ticker, sep, _bracket = ticker.rpartition("-")
    if not sep or not event_ticker:
        raise CaptureError(f"market ticker has no event suffix: {ticker!r}")
    return event_ticker


def source_plan_from_rows(rows: Iterable[dict[str, str]]) -> dict[str, Any]:
    """Read only frozen identities, selected quote epochs, and payout index."""
    exact_rows = 0
    station_dates: set[tuple[str, str]] = set()
    stations: set[str] = set()
    market_to_event: dict[str, str] = {}
    events: dict[str, dict[str, Any]] = {}
    quote_epoch_mismatches = 0

    for row in rows:
        if row.get("match_type") != "exact_minute":
            continue
        exact_rows += 1
        station = str(row.get("station") or "")
        event_date = str(row.get("event_local_date") or "")
        decision_epoch = str(row.get("decision_epoch") or "")
        tickers = [value for value in str(row.get("contract_tickers") or "").split("|") if value]
        epochs = [value for value in str(row.get("selected_quote_epochs") or "").split("|") if value]
        if not station or not event_date or len(tickers) != 6 or len(set(tickers)) != 6:
            raise CaptureError("exact-minute row has incomplete station/date/six-ticker identity")
        if len(epochs) != 6 or not decision_epoch or any(value != decision_epoch for value in epochs):
            quote_epoch_mismatches += 1
        event_ids = {event_for_market_ticker(ticker) for ticker in tickers}
        if len(event_ids) != 1:
            raise CaptureError(f"one exact-minute row spans multiple events: {sorted(event_ids)}")
        event_ticker = next(iter(event_ids))
        try:
            winner_index = int(row["winner_index"])
        except (KeyError, TypeError, ValueError) as exc:
            raise CaptureError("exact-minute row has an invalid winner index") from exc
        if not 0 <= winner_index < len(tickers):
            raise CaptureError(f"winner index outside six-contract ladder for {event_ticker}")

        station_dates.add((station, event_date))
        stations.add(station)
        previous = events.get(event_ticker)
        candidate = {
            "station": station,
            "event_local_date": event_date,
            "market_tickers": tickers,
            "winner_index": winner_index,
        }
        if previous is not None and previous != candidate:
            raise CaptureError(f"inconsistent frozen identity/label rows for {event_ticker}")
        events[event_ticker] = candidate
        for ticker in tickers:
            old_event = market_to_event.setdefault(ticker, event_ticker)
            if old_event != event_ticker:
                raise CaptureError(f"market ticker maps to multiple events: {ticker}")

    if exact_rows != EXPECTED_EXACT_ROWS:
        raise CaptureError(f"expected {EXPECTED_EXACT_ROWS} exact-minute rows, found {exact_rows}")
    if len(station_dates) != EXPECTED_STATION_DATES or len(stations) != EXPECTED_STATIONS:
        raise CaptureError("pinned station/date coverage differs from the registration")
    if len(events) != EXPECTED_EVENTS or len(market_to_event) != EXPECTED_MARKETS:
        raise CaptureError("pinned event/market identity coverage differs from the registration")
    if quote_epoch_mismatches:
        raise CaptureError(f"{quote_epoch_mismatches} exact-minute rows have nonmatching quote epochs")

    return {
        "exact_minute_rows": exact_rows,
        "stations": sorted(stations),
        "station_count": len(stations),
        "station_date_count": len(station_dates),
        "events": events,
        "market_to_event": market_to_event,
        "quote_epoch_mismatches": quote_epoch_mismatches,
    }


def read_source_plan(path: Path) -> tuple[dict[str, Any], str]:
    if not path.is_file():
        raise CaptureError(f"source artifact does not exist: {path}")
    digest = sha256_file(path)
    if digest.lower() != EXPECTED_SOURCE_SHA256:
        raise CaptureError(f"source artifact SHA-256 mismatch: {digest}")
    with gzip.open(path, "rt", encoding="utf-8", newline="") as handle:
        plan = source_plan_from_rows(csv.DictReader(handle))
    return plan, digest


def market_stable_record(market: dict[str, Any]) -> dict[str, Any]:
    fields = (
        "ticker", "event_ticker", "status", "result", "settlement_ts",
        "settlement_value_dollars", "settlement_floor_dollars", "expiration_value",
        "rules_primary", "rules_secondary", "strike_type", "floor_strike",
        "cap_strike", "created_time", "updated_time",
    )
    stable = {field: market.get(field) for field in fields if field in market}
    stable["is_provisional_present"] = "is_provisional" in market
    if "is_provisional" in market:
        stable["is_provisional"] = market["is_provisional"]
    return stable


def event_stable_record(event: dict[str, Any]) -> dict[str, Any]:
    fields = (
        "event_ticker", "series_ticker", "title", "category", "strike_date",
        "strike_period", "settlement_sources", "last_updated_ts",
    )
    return {field: event.get(field) for field in fields if field in event}


def record_set_sha256(kind: str, records: list[dict[str, Any]]) -> str:
    if kind == "markets":
        normalized = sorted(
            ((str(row.get("ticker") or ""), market_stable_record(row)) for row in records),
            key=lambda item: item[0],
        )
    elif kind == "events":
        normalized = sorted(
            ((str(row.get("event_ticker") or ""), event_stable_record(row)) for row in records),
            key=lambda item: item[0],
        )
    else:
        raise CaptureError(f"unknown source record kind: {kind}")
    return sha256_bytes(canonical_json_bytes(normalized))


def validate_market_response(
    payload: dict[str, Any], requested: list[str], market_to_event: dict[str, str]
) -> list[dict[str, Any]]:
    records = payload.get("markets")
    if not isinstance(records, list):
        raise CaptureError("historical markets response has no markets array")
    by_ticker: dict[str, dict[str, Any]] = {}
    for record in records:
        if not isinstance(record, dict):
            raise CaptureError("historical markets response contains a nonobject record")
        ticker = str(record.get("ticker") or "")
        if not ticker or ticker in by_ticker:
            raise CaptureError(f"missing or duplicate market ticker in response: {ticker!r}")
        by_ticker[ticker] = record
    missing = sorted(set(requested) - set(by_ticker))
    unexpected = sorted(set(by_ticker) - set(requested))
    if missing or unexpected:
        raise CaptureError(f"market batch mismatch; missing={missing[:5]}, unexpected={unexpected[:5]}")
    for ticker, record in by_ticker.items():
        expected_event = market_to_event.get(ticker)
        if record.get("event_ticker") != expected_event:
            raise CaptureError(f"market {ticker} returned unexpected event {record.get('event_ticker')!r}")
    return [by_ticker[ticker] for ticker in requested]


def validate_event_response(payload: dict[str, Any], requested: list[str]) -> list[dict[str, Any]]:
    records = payload.get("events")
    if not isinstance(records, list):
        raise CaptureError("events response has no events array")
    by_ticker: dict[str, dict[str, Any]] = {}
    for record in records:
        if not isinstance(record, dict):
            raise CaptureError("events response contains a nonobject record")
        ticker = str(record.get("event_ticker") or "")
        if not ticker or ticker in by_ticker:
            raise CaptureError(f"missing or duplicate event ticker in response: {ticker!r}")
        by_ticker[ticker] = record
    missing = sorted(set(requested) - set(by_ticker))
    unexpected = sorted(set(by_ticker) - set(requested))
    if missing or unexpected:
        raise CaptureError(f"event batch mismatch; missing={missing[:5]}, unexpected={unexpected[:5]}")
    return [by_ticker[ticker] for ticker in requested]


def atomic_write(path: Path, content: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp_name, path)
    finally:
        if os.path.exists(temp_name):
            os.unlink(temp_name)


def append_jsonl(path: Path, row: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("ab") as handle:
        handle.write(canonical_json_bytes(row) + b"\n")
        handle.flush()
        os.fsync(handle.fileno())


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    rows: list[dict[str, Any]] = []
    with path.open("rb") as handle:
        for line_number, raw in enumerate(handle, start=1):
            try:
                value = json.loads(raw)
            except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                raise CaptureError(f"corrupt receipt ledger line {line_number}: {path}") from exc
            if not isinstance(value, dict):
                raise CaptureError(f"nonobject receipt ledger line {line_number}: {path}")
            rows.append(value)
    return rows


@contextmanager
def exclusive_lock(path: Path):
    path.parent.mkdir(parents=True, exist_ok=True)
    handle = path.open("a+b")
    locked = False
    try:
        if os.name == "nt":
            import msvcrt

            handle.seek(0, os.SEEK_END)
            if handle.tell() == 0:
                handle.write(b"\0")
                handle.flush()
            handle.seek(0)
            try:
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            except OSError as exc:
                raise CaptureError(f"capture lock is already held: {path}") from exc
            locked = True
        else:
            import fcntl

            try:
                fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError as exc:
                raise CaptureError(f"capture lock is already held: {path}") from exc
            locked = True
        yield
    finally:
        if locked:
            if os.name == "nt":
                import msvcrt

                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                import fcntl

                fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
        handle.close()


def batches(values: list[str], size: int) -> list[list[str]]:
    if size < 1:
        raise ValueError("batch size must be positive")
    return [values[start : start + size] for start in range(0, len(values), size)]


def capture_config(
    source_path: Path, source_sha: str, plan: dict[str, Any], batch_size: int,
    request_interval_seconds: float,
) -> dict[str, Any]:
    return {
        "schema_version": SCHEMA_VERSION,
        "experiment_id": "causal_market_prior_exact_minute_v1",
        "board_task_id": 24,
        "source_artifact_path": str(source_path.resolve()),
        "source_artifact_sha256": source_sha,
        "source_commit": "792759098c80caa6df2a959313e7c8d5c63fa64e",
        "exact_minute_rows": plan["exact_minute_rows"],
        "station_count": plan["station_count"],
        "station_date_count": plan["station_date_count"],
        "event_count": len(plan["events"]),
        "market_ticker_count": len(plan["market_to_event"]),
        "base_url": BASE_URL,
        "market_endpoint": "/historical/markets?tickers=...",
        "event_endpoint": "/events?tickers=...",
        "batch_size": batch_size,
        "request_interval_seconds": request_interval_seconds,
        "passes": 2,
        "auth": "none; public GET only",
        "payload_format": "gzip-compressed response bodies; body SHA-256 recorded before compression",
    }


def read_and_verify_batch(output_dir: Path, receipt: dict[str, Any], plan: dict[str, Any]) -> dict[str, Any]:
    path = output_dir / str(receipt["payload_path"])
    if not path.is_file():
        raise CaptureError(f"accepted batch payload is missing: {path}")
    compressed = path.read_bytes()
    if sha256_bytes(compressed) != receipt.get("payload_gzip_sha256"):
        raise CaptureError(f"compressed payload hash mismatch: {path}")
    body = gzip.decompress(compressed)
    if sha256_bytes(body) != receipt.get("response_body_sha256"):
        raise CaptureError(f"response body hash mismatch: {path}")
    payload = json.loads(body)
    requested = list(receipt.get("requested_ids") or [])
    if receipt.get("kind") == "markets":
        records = validate_market_response(payload, requested, plan["market_to_event"])
    else:
        records = validate_event_response(payload, requested)
    if record_set_sha256(str(receipt["kind"]), records) != receipt.get("stable_records_sha256"):
        raise CaptureError(f"stable record digest mismatch: {path}")
    return payload


def accepted_receipt(
    output_dir: Path, receipts: list[dict[str, Any]], pass_id: int, kind: str, batch_index: int, plan: dict[str, Any]
) -> dict[str, Any] | None:
    found = [
        row for row in receipts
        if row.get("pass_id") == pass_id
        and row.get("kind") == kind
        and row.get("batch_index") == batch_index
        and row.get("status") == "accepted"
    ]
    if len(found) > 1:
        raise CaptureError(f"multiple accepted receipts for pass {pass_id} {kind} batch {batch_index}")
    if found:
        read_and_verify_batch(output_dir, found[0], plan)
        return found[0]
    return None


def request_batch(
    *, session: requests.Session, output_dir: Path, receipt_path: Path,
    pass_id: int, kind: str, batch_index: int, requested: list[str],
    plan: dict[str, Any], interval: float, retry_limit: int,
    last_request_started: list[float | None],
) -> dict[str, Any]:
    endpoint = "/historical/markets" if kind == "markets" else "/events"
    params = {"tickers": ",".join(requested)}
    url = f"{BASE_URL}{endpoint}?{urlencode(params)}"
    for attempt in range(1, retry_limit + 1):
        previous_start = last_request_started[0]
        if previous_start is not None:
            wait = interval - (time.monotonic() - previous_start)
            if wait > 0:
                time.sleep(wait)
        started = time.monotonic()
        last_request_started[0] = started
        started_utc = utc_now()
        response = None
        try:
            response = session.get(url, timeout=(10, 45))
            body = response.content
            if response.status_code == 200:
                payload = json.loads(body)
                records = (
                    validate_market_response(payload, requested, plan["market_to_event"])
                    if kind == "markets"
                    else validate_event_response(payload, requested)
                )
                compressed = gzip.compress(body, compresslevel=9, mtime=0)
                payload_rel = Path("payloads") / f"pass{pass_id}_{kind}_{batch_index:04d}.json.gz"
                atomic_write(output_dir / payload_rel, compressed)
                receipt = {
                    "schema_version": SCHEMA_VERSION,
                    "pass_id": pass_id,
                    "kind": kind,
                    "batch_index": batch_index,
                    "status": "accepted",
                    "attempt": attempt,
                    "request_started_utc": started_utc,
                    "received_at_utc": utc_now(),
                    "request_url": response.url,
                    "requested_ids": requested,
                    "requested_count": len(requested),
                    "returned_count": len(records),
                    "http_status": response.status_code,
                    "response_body_bytes": len(body),
                    "response_body_sha256": sha256_bytes(body),
                    "payload_path": payload_rel.as_posix(),
                    "payload_gzip_bytes": len(compressed),
                    "payload_gzip_sha256": sha256_bytes(compressed),
                    "stable_records_sha256": record_set_sha256(kind, records),
                }
                append_jsonl(receipt_path, receipt)
                print(f"pass {pass_id} {kind} batch {batch_index}: accepted {len(records)} records")
                return receipt

            retryable = response.status_code in {408, 425, 429, 500, 502, 503, 504}
            error = f"HTTP {response.status_code}: {response.text[:300]}"
            status = "retryable_failure" if retryable else "terminal_failure"
        except (requests.RequestException, json.JSONDecodeError) as exc:
            status = "retryable_failure"
            error = f"{type(exc).__name__}: {exc}"
            retryable = True
        except CaptureError as exc:
            status = "terminal_failure"
            error = str(exc)
            retryable = False

        failure = {
            "schema_version": SCHEMA_VERSION,
            "pass_id": pass_id,
            "kind": kind,
            "batch_index": batch_index,
            "status": status,
            "attempt": attempt,
            "request_started_utc": started_utc,
            "received_at_utc": utc_now(),
            "request_url": url,
            "requested_ids": requested,
            "requested_count": len(requested),
            "http_status": response.status_code if response is not None else None,
            "error": error,
        }
        append_jsonl(receipt_path, failure)
        if not retryable or attempt == retry_limit:
            raise CaptureError(f"{kind} batch {batch_index} failed: {error}")
        delay = min(30.0, 2.0 ** (attempt - 1))
        retry_after = None
        if response is not None:
            try:
                retry_after = float(response.headers.get("Retry-After", ""))
            except (AttributeError, TypeError, ValueError):
                retry_after = None
        if retry_after is not None and retry_after > 0:
            delay = max(delay, retry_after)
        elapsed = time.monotonic() - started
        time.sleep(max(delay, interval - elapsed))
    raise AssertionError("retry loop fell through")


def collect(
    *, source_path: Path, output_dir: Path, batch_size: int = 50,
    request_interval_seconds: float = 1.0, retry_limit: int = 5, resume: bool = False,
) -> dict[str, Any]:
    if request_interval_seconds < 1.0:
        raise CaptureError("public API request interval must be at least one second")
    plan, source_sha = read_source_plan(source_path)
    config = capture_config(
        source_path, source_sha, plan, batch_size, request_interval_seconds
    )
    receipts_path = output_dir / "request_receipts.jsonl"
    run_path = output_dir / "run.json"
    if output_dir.exists() and any(output_dir.iterdir()) and not run_path.exists():
        raise CaptureError(f"output directory is nonempty but has no run identity: {output_dir}")
    output_dir.mkdir(parents=True, exist_ok=True)

    with exclusive_lock(output_dir / ".capture.lock"):
        if run_path.exists():
            if not resume:
                raise CaptureError("capture already exists; pass --resume to continue it")
            existing = json.loads(run_path.read_text(encoding="utf-8"))
            for key, value in config.items():
                if existing.get(key) != value:
                    raise CaptureError(f"resume config mismatch for {key}")
        else:
            if resume:
                raise CaptureError("--resume requested but no run.json exists")
            atomic_write(run_path, canonical_json_bytes({**config, "created_at_utc": utc_now()}) + b"\n")

        market_batches = batches(sorted(plan["market_to_event"]), batch_size)
        event_batches = batches(sorted(plan["events"]), batch_size)
        with requests.Session() as session:
            session.headers.update({"Accept": "application/json"})
            last_request_started: list[float | None] = [None]
            for pass_id in (1, 2):
                for kind, planned in (("events", event_batches), ("markets", market_batches)):
                    for batch_index, requested in enumerate(planned, start=1):
                        existing_receipts = read_jsonl(receipts_path)
                        if accepted_receipt(output_dir, existing_receipts, pass_id, kind, batch_index, plan):
                            print(f"pass {pass_id} {kind} batch {batch_index}: verified saved receipt")
                            continue
                        request_batch(
                            session=session,
                            output_dir=output_dir,
                            receipt_path=receipts_path,
                            pass_id=pass_id,
                            kind=kind,
                            batch_index=batch_index,
                            requested=requested,
                            plan=plan,
                            interval=request_interval_seconds,
                            retry_limit=retry_limit,
                            last_request_started=last_request_started,
                        )
        audit = build_audit(output_dir, plan, config, batch_size)
        audit_bytes = canonical_json_bytes(audit) + b"\n"
        atomic_write(output_dir / "audit_summary.json", audit_bytes)
        manifest = build_manifest(output_dir, config, audit, audit_bytes)
        atomic_write(output_dir / "source_manifest.json", canonical_json_bytes(manifest) + b"\n")
        return audit


def collect_pass(
    output_dir: Path, pass_id: int, kind: str, planned: list[list[str]], plan: dict[str, Any],
) -> dict[str, dict[str, Any]]:
    receipts = read_jsonl(output_dir / "request_receipts.jsonl")
    observed: dict[str, dict[str, Any]] = {}
    for batch_index, requested in enumerate(planned, start=1):
        accepted = [
            row for row in receipts
            if row.get("pass_id") == pass_id and row.get("kind") == kind
            and row.get("batch_index") == batch_index and row.get("status") == "accepted"
        ]
        if len(accepted) != 1:
            raise CaptureError(f"expected one accepted receipt for pass {pass_id} {kind} batch {batch_index}")
        payload = read_and_verify_batch(output_dir, accepted[0], plan)
        records = (
            validate_market_response(payload, requested, plan["market_to_event"])
            if kind == "markets"
            else validate_event_response(payload, requested)
        )
        key_name = "ticker" if kind == "markets" else "event_ticker"
        for record in records:
            key = str(record[key_name])
            if key in observed:
                raise CaptureError(f"duplicate {kind} identity across batches: {key}")
            observed[key] = record
    return observed


def build_market_identity_ledger(
    output_dir: Path,
    plan: dict[str, Any],
    markets_by_pass: dict[int, dict[str, dict[str, Any]]],
    events_by_pass: dict[int, dict[str, dict[str, Any]]],
) -> tuple[int, str]:
    """Write a compact per-ticker identity ledger without quote fields."""
    receipts = [
        row for row in read_jsonl(output_dir / "request_receipts.jsonl")
        if row.get("status") == "accepted"
    ]
    receipt_by_identity: dict[tuple[int, str, str], dict[str, Any]] = {}
    for receipt in receipts:
        pass_id = int(receipt["pass_id"])
        kind = str(receipt["kind"])
        for source_id in receipt["requested_ids"]:
            key = (pass_id, kind, str(source_id))
            if key in receipt_by_identity:
                raise CaptureError(f"multiple accepted receipts for {key}")
            receipt_by_identity[key] = receipt

    rows: list[dict[str, Any]] = []
    for event_ticker, event_info in sorted(plan["events"].items()):
        expected_winner = int(event_info["winner_index"])
        event_records = {pass_id: events_by_pass[pass_id][event_ticker] for pass_id in (1, 2)}
        for index, market_ticker in enumerate(event_info["market_tickers"]):
            records = {pass_id: markets_by_pass[pass_id][market_ticker] for pass_id in (1, 2)}
            expected_result = "yes" if index == expected_winner else "no"
            market = records[2]
            market_receipts = {
                pass_id: receipt_by_identity[(pass_id, "markets", market_ticker)]
                for pass_id in (1, 2)
            }
            event_receipts = {
                pass_id: receipt_by_identity[(pass_id, "events", event_ticker)]
                for pass_id in (1, 2)
            }
            rules = {
                "rules_primary": market.get("rules_primary"),
                "rules_secondary": market.get("rules_secondary"),
            }
            sources = event_records[2].get("settlement_sources")
            rows.append({
                "event_ticker": event_ticker,
                "market_ticker": market_ticker,
                "station": event_info["station"],
                "event_local_date": event_info["event_local_date"],
                "expected_result_from_frozen_label": expected_result,
                "exchange_result": str(market.get("result") or "missing").lower(),
                "label_exchange_result_match": str(market.get("result") or "").lower() == expected_result,
                "status": market.get("status"),
                "settlement_ts": market.get("settlement_ts"),
                "is_provisional_present": "is_provisional" in market,
                "is_provisional": market.get("is_provisional"),
                "rules_primary_sha256": sha256_bytes(canonical_json_bytes(market.get("rules_primary")))
                if market.get("rules_primary") else None,
                "rules_secondary_sha256": sha256_bytes(canonical_json_bytes(market.get("rules_secondary")))
                if market.get("rules_secondary") else None,
                "rule_bundle_sha256": sha256_bytes(canonical_json_bytes(rules)),
                "market_stable_record_sha256": sha256_bytes(canonical_json_bytes(market_stable_record(market))),
                "event_settlement_sources_sha256": sha256_bytes(canonical_json_bytes(sources)),
                "event_settlement_source_names": sorted(
                    str(source.get("name") or "") for source in (sources or [])
                    if isinstance(source, dict)
                ),
                "market_observations": [
                    {
                        "pass_id": pass_id,
                        "received_at_utc": market_receipts[pass_id]["received_at_utc"],
                        "response_body_sha256": market_receipts[pass_id]["response_body_sha256"],
                    }
                    for pass_id in (1, 2)
                ],
                "event_observations": [
                    {
                        "pass_id": pass_id,
                        "received_at_utc": event_receipts[pass_id]["received_at_utc"],
                        "response_body_sha256": event_receipts[pass_id]["response_body_sha256"],
                    }
                    for pass_id in (1, 2)
                ],
            })
    ledger_bytes = b"".join(canonical_json_bytes(row) + b"\n" for row in rows)
    atomic_write(output_dir / "market_identity_ledger.jsonl", ledger_bytes)
    return len(rows), sha256_bytes(ledger_bytes)


def parse_decimal(value: Any) -> Decimal | None:
    if value in (None, ""):
        return None
    try:
        return Decimal(str(value))
    except InvalidOperation:
        return None


def build_audit(output_dir: Path, plan: dict[str, Any], config: dict[str, Any], batch_size: int) -> dict[str, Any]:
    tickers = sorted(plan["market_to_event"])
    event_tickers = sorted(plan["events"])
    market_batches = batches(tickers, batch_size)
    event_batches = batches(event_tickers, batch_size)
    markets_by_pass = {pass_id: collect_pass(output_dir, pass_id, "markets", market_batches, plan) for pass_id in (1, 2)}
    events_by_pass = {pass_id: collect_pass(output_dir, pass_id, "events", event_batches, plan) for pass_id in (1, 2)}
    identity_ledger_count, identity_ledger_sha256 = build_market_identity_ledger(
        output_dir, plan, markets_by_pass, events_by_pass
    )

    market_recheck_mismatches = [
        ticker for ticker in tickers
        if sha256_bytes(canonical_json_bytes(market_stable_record(markets_by_pass[1][ticker])))
        != sha256_bytes(canonical_json_bytes(market_stable_record(markets_by_pass[2][ticker])))
    ]
    event_recheck_mismatches = [
        ticker for ticker in event_tickers
        if sha256_bytes(canonical_json_bytes(event_stable_record(events_by_pass[1][ticker])))
        != sha256_bytes(canonical_json_bytes(event_stable_record(events_by_pass[2][ticker])))
    ]

    status_counts: dict[str, int] = {}
    result_counts: dict[str, int] = {}
    provisional_presence = {"true": 0, "false": 0, "absent": 0, "other": 0}
    rules_complete = 0
    settlement_timestamp_complete = 0
    settled_value_matches_result = 0
    finalized_results = 0
    market_updates_after_settlement = 0
    for market in markets_by_pass[2].values():
        status = str(market.get("status") or "missing")
        result = str(market.get("result") or "missing").lower()
        status_counts[status] = status_counts.get(status, 0) + 1
        result_counts[result] = result_counts.get(result, 0) + 1
        if result in {"yes", "no"} and status == "finalized" and market.get("settlement_ts"):
            finalized_results += 1
        if market.get("settlement_ts"):
            settlement_timestamp_complete += 1
        if market.get("rules_primary") and market.get("rules_secondary"):
            rules_complete += 1
        if "is_provisional" not in market:
            provisional_presence["absent"] += 1
        elif market["is_provisional"] is True:
            provisional_presence["true"] += 1
        elif market["is_provisional"] is False:
            provisional_presence["false"] += 1
        else:
            provisional_presence["other"] += 1
        payout = parse_decimal(market.get("settlement_value_dollars"))
        if payout == (Decimal("1") if result == "yes" else Decimal("0")) and result in {"yes", "no"}:
            settled_value_matches_result += 1
        updated = market.get("updated_time")
        settled = market.get("settlement_ts")
        if updated and settled:
            try:
                updated_dt = datetime.fromisoformat(str(updated).replace("Z", "+00:00"))
                settled_dt = datetime.fromisoformat(str(settled).replace("Z", "+00:00"))
                if updated_dt > settled_dt:
                    market_updates_after_settlement += 1
            except ValueError:
                pass

    label_outcome_mismatches: list[dict[str, str]] = []
    for event_ticker, event_info in sorted(plan["events"].items()):
        winner_index = int(event_info["winner_index"])
        for index, ticker in enumerate(event_info["market_tickers"]):
            market = markets_by_pass[2][ticker]
            expected_result = "yes" if index == winner_index else "no"
            actual_result = str(market.get("result") or "").lower()
            if actual_result != expected_result:
                label_outcome_mismatches.append({
                    "event_ticker": event_ticker,
                    "market_ticker": ticker,
                    "expected_from_frozen_winner_index": expected_result,
                    "api_result": actual_result or "missing",
                })

    source_counts: dict[str, int] = {}
    source_records_complete = 0
    for event in events_by_pass[2].values():
        sources = event.get("settlement_sources")
        valid_sources = (
            isinstance(sources, list)
            and bool(sources)
            and all(
                isinstance(source, dict)
                and bool(source.get("name"))
                and bool(source.get("url"))
                for source in sources
            )
        )
        if valid_sources:
            source_records_complete += 1
            for source in sources:
                name = str(source.get("name") or "missing_name") if isinstance(source, dict) else "invalid_source"
                source_counts[name] = source_counts.get(name, 0) + 1

    all_market_ids = len(markets_by_pass[2]) == EXPECTED_MARKETS
    all_event_ids = len(events_by_pass[2]) == EXPECTED_EVENTS
    payout_current_records_complete = (
        finalized_results == EXPECTED_MARKETS
        and settlement_timestamp_complete == EXPECTED_MARKETS
        and rules_complete == EXPECTED_MARKETS
        and settled_value_matches_result == EXPECTED_MARKETS
    )
    explicit_nonprovisional = provisional_presence["false"] == EXPECTED_MARKETS
    rechecks_stable = not market_recheck_mismatches and not event_recheck_mismatches
    label_payout_agreement = not label_outcome_mismatches
    event_sources_complete = source_records_complete == EXPECTED_EVENTS
    source_gate_conditions = {
        "all_frozen_market_tickers_returned": all_market_ids,
        "all_frozen_event_tickers_returned": all_event_ids,
        "all_current_market_records_finalized_with_settlement_and_rules": payout_current_records_complete,
        "all_current_market_records_explicitly_nonprovisional": explicit_nonprovisional,
        "all_current_market_records_stable_across_two_reads": rechecks_stable,
        "all_event_sources_present": event_sources_complete,
        "frozen_winner_index_matches_exchange_outcomes": label_payout_agreement,
        "exact_minute_quote_epochs_match_decision": plan["quote_epoch_mismatches"] == 0,
        "historical_rule_version_bound_to_quote_time": False,
        "exchange_adjudication_receipt_identity_available": False,
    }
    return {
        "schema_version": SCHEMA_VERSION,
        "experiment_id": config["experiment_id"],
        "board_task_id": config["board_task_id"],
        "source_artifact_sha256": config["source_artifact_sha256"],
        "market_identity_ledger_path": "market_identity_ledger.jsonl",
        "market_identity_ledger_row_count": identity_ledger_count,
        "market_identity_ledger_sha256": identity_ledger_sha256,
        "capture_input_counts": {
            "exact_minute_rows": plan["exact_minute_rows"],
            "stations": plan["station_count"],
            "station_dates": plan["station_date_count"],
            "events": EXPECTED_EVENTS,
            "market_tickers": EXPECTED_MARKETS,
            "quote_epoch_mismatches": plan["quote_epoch_mismatches"],
        },
        "market_status_counts": dict(sorted(status_counts.items())),
        "market_result_counts": dict(sorted(result_counts.items())),
        "provisional_field_presence": provisional_presence,
        "market_records_with_settlement_timestamp": settlement_timestamp_complete,
        "market_records_with_both_rule_fields": rules_complete,
        "market_records_with_final_yes_no_and_settlement_timestamp": finalized_results,
        "market_records_with_settlement_value_matching_result": settled_value_matches_result,
        "market_updated_after_settlement_count": market_updates_after_settlement,
        "event_records_with_settlement_sources": source_records_complete,
        "settlement_source_name_counts": dict(sorted(source_counts.items())),
        "market_recheck_mismatch_count": len(market_recheck_mismatches),
        "market_recheck_mismatch_tickers": market_recheck_mismatches,
        "event_recheck_mismatch_count": len(event_recheck_mismatches),
        "event_recheck_mismatch_tickers": event_recheck_mismatches,
        "frozen_label_vs_exchange_outcome_mismatch_count": len(label_outcome_mismatches),
        "frozen_label_vs_exchange_outcome_mismatches": label_outcome_mismatches,
        "source_gate_conditions": source_gate_conditions,
        "source_record_capture_status": "PASS" if all(source_gate_conditions.values()) else "PARTIAL",
        "interpretation": "source-only audit; no candidate score, RPS, market edge, or trading result computed",
        "remaining_lineage_limitations": [
            "The public response is a current final-record snapshot; it does not expose a prior rule-version timeline.",
            "The public response has no exchange-side adjudication receipt ID; local retrieval timestamps and body hashes identify the two observations only.",
            "The public response does not provide a rule-version history tied to each frozen quote timestamp.",
            "An absent is_provisional field is recorded as absent and is not interpreted as an explicit false value; explicit nonprovisional status is required for PASS.",
            "The experiment's stored historical metrics remain exposed-label diagnostics and are not rehabilitated or rescored by this capture.",
        ],
    }


def build_manifest(output_dir: Path, config: dict[str, Any], audit: dict[str, Any], audit_bytes: bytes) -> dict[str, Any]:
    receipts_path = output_dir / "request_receipts.jsonl"
    receipts = read_jsonl(receipts_path)
    accepted = [row for row in receipts if row.get("status") == "accepted"]
    return {
        "schema_version": SCHEMA_VERSION,
        "capture_status": "complete" if audit["source_record_capture_status"] == "PASS" else "complete_with_lineage_gaps",
        "config": config,
        "collector_sha256": sha256_file(Path(__file__).resolve()),
        "audit_summary_sha256": sha256_bytes(audit_bytes),
        "receipt_ledger_sha256": sha256_file(receipts_path),
        "accepted_batch_count": len(accepted),
        "accepted_batches": [
            {
                "pass_id": row["pass_id"], "kind": row["kind"], "batch_index": row["batch_index"],
                "requested_count": row["requested_count"], "response_body_sha256": row["response_body_sha256"],
                "payload_path": row["payload_path"], "payload_gzip_sha256": row["payload_gzip_sha256"],
                "received_at_utc": row["received_at_utc"],
            }
            for row in sorted(accepted, key=lambda item: (item["pass_id"], item["kind"], item["batch_index"]))
        ],
        "audit_summary": audit,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-artifact", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--batch-size", type=int, default=50)
    parser.add_argument("--request-interval-seconds", type=float, default=1.0)
    parser.add_argument("--retry-limit", type=int, default=5)
    parser.add_argument("--resume", action="store_true")
    args = parser.parse_args()
    if args.batch_size < 1 or args.batch_size > 50:
        raise SystemExit("--batch-size must be between 1 and 50 to keep public requests bounded")
    try:
        audit = collect(
            source_path=args.source_artifact,
            output_dir=args.output_dir,
            batch_size=args.batch_size,
            request_interval_seconds=args.request_interval_seconds,
            retry_limit=args.retry_limit,
            resume=args.resume,
        )
    except (CaptureError, OSError, json.JSONDecodeError, requests.RequestException) as exc:
        raise SystemExit(str(exc)) from exc
    print(json.dumps(audit, indent=2, sort_keys=True))
    return 0 if audit["source_record_capture_status"] == "PASS" else 2


if __name__ == "__main__":
    raise SystemExit(main())
