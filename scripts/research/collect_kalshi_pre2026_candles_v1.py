"""Resumable official Kalshi pre-2026 weather candle collector.

Design constraints:
* Public, read-only Kalshi endpoints only. No credentials are read or logged.
* Historical event tickers are discovered from /events and are never guessed.
* Raw HTTP response bytes are preserved unchanged in a content-addressed store.
* Every skip on resume verifies the referenced raw object SHA-256 first.
* Terminal records are append-only JSONL; a corrupt/incomplete record is not trusted.
* Successful empty responses are preserved as evidence and never nearest-filled.

The primary acquisition surface is the local event day at one-minute cadence.  This
matches the project's accepted 2026 archive surface while keeping raw historical
responses under data/external (ignored by Git).
"""

from __future__ import annotations

import argparse
import concurrent.futures
import csv
import hashlib
import json
import os
import re
import threading
import time
from dataclasses import dataclass
from datetime import date, datetime, time as wall_time, timedelta, timezone
from pathlib import Path
from typing import Any, Iterable
from urllib.parse import urlencode
from zoneinfo import ZoneInfo

import requests


BASE_URL = "https://external-api.kalshi.com/trade-api/v2"
SCHEMA_VERSION = 1
TRANSIENT_HTTP = {408, 425, 429, 500, 502, 503, 504}
MONTHS = {m: i for i, m in enumerate(
    ("JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"), 1
)}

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

EVENT_DATE_RE = re.compile(r"-(\d{2})(JAN|FEB|MAR|APR|MAY|JUN|JUL|AUG|SEP|OCT|NOV|DEC)(\d{2})(?:-|$)")
LEDGER_LOCK = threading.Lock()


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def sha256_bytes(payload: bytes) -> str:
    return hashlib.sha256(payload).hexdigest()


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
    tmp = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    tmp.write_text(json.dumps(value, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    tmp.replace(path)


def append_jsonl(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with LEDGER_LOCK:
        with path.open("a", encoding="utf-8", newline="\n") as handle:
            handle.write(json.dumps(value, sort_keys=True) + "\n")
            handle.flush()
            os.fsync(handle.fileno())


def parse_event_date(event_ticker: str) -> date:
    match = EVENT_DATE_RE.search(event_ticker.upper())
    if not match:
        raise ValueError(f"cannot parse daily event date from ticker {event_ticker!r}")
    yy, mon, dd = match.groups()
    return date(2000 + int(yy), MONTHS[mon], int(dd))


def local_event_day_window(event_date: date, station: str) -> tuple[int, int]:
    tz = ZoneInfo(STATION_TZ[station])
    start = datetime.combine(event_date, wall_time(0, 0), tzinfo=tz)
    end = datetime.combine(event_date, wall_time(23, 59), tzinfo=tz)
    return int(start.astimezone(timezone.utc).timestamp()), int(end.astimezone(timezone.utc).timestamp())


def cutoff_date_from_payload(payload: Any) -> date:
    if not isinstance(payload, dict) or not payload.get("market_settled_ts"):
        raise ValueError("historical cutoff payload missing market_settled_ts")
    return datetime.fromisoformat(str(payload["market_settled_ts"]).replace("Z", "+00:00")).date()


def canonical_market_endpoint(event_date: date, cutoff_date: date) -> str:
    return "/historical/markets" if event_date < cutoff_date else "/markets"


def canonical_candle_endpoint(series: str, ticker: str, event_date: date, cutoff_date: date) -> str:
    if event_date < cutoff_date:
        return f"/historical/markets/{ticker}/candlesticks"
    return f"/series/{series}/markets/{ticker}/candlesticks"


class RateLimiter:
    """Thread-safe minimum spacing between HTTP starts."""

    def __init__(self, requests_per_second: float):
        if requests_per_second <= 0:
            raise ValueError("requests_per_second must be positive")
        self.spacing = 1.0 / requests_per_second
        self._lock = threading.Lock()
        self._next = 0.0

    def wait(self) -> None:
        with self._lock:
            now = time.monotonic()
            delay = max(0.0, self._next - now)
            if delay:
                time.sleep(delay)
            self._next = max(self._next, time.monotonic()) + self.spacing


@dataclass
class RawResponse:
    ok: bool
    status_code: int | None
    url: str
    params: dict[str, Any]
    content: bytes | None
    headers: dict[str, str]
    payload: Any
    error: str
    attempts: int


def selected_headers(response: requests.Response) -> dict[str, str]:
    allowed = {
        "content-type",
        "content-length",
        "date",
        "etag",
        "last-modified",
        "cache-control",
        "retry-after",
        "x-request-id",
    }
    return {k.lower(): v for k, v in response.headers.items() if k.lower() in allowed}


def request_raw_json(
    session: requests.Session,
    path: str,
    params: dict[str, Any] | None,
    *,
    limiter: RateLimiter,
    timeout: float,
    retries: int,
) -> RawResponse:
    if retries <= 0:
        raise ValueError("retries must be positive")
    params = dict(params or {})
    last_status: int | None = None
    last_error = ""
    request_url = f"{BASE_URL}{path}"
    last_url = request_url
    last_headers: dict[str, str] = {}
    for attempt in range(1, retries + 1):
        limiter.wait()
        try:
            # Always retry from the clean endpoint URL. response.url already
            # contains the previous query string and must never be reused with
            # params, or requests will duplicate query parameters after a 429.
            response = session.get(request_url, params=params or None, timeout=timeout)
            last_status = response.status_code
            last_headers = selected_headers(response)
            last_url = response.url
            content = bytes(response.content)
            if response.status_code == 200:
                try:
                    payload = json.loads(content)
                except (json.JSONDecodeError, UnicodeDecodeError) as exc:
                    return RawResponse(False, response.status_code, response.url, params, content, last_headers, None, f"invalid_json:{exc}", attempt)
                return RawResponse(True, response.status_code, response.url, params, content, last_headers, payload, "", attempt)
            last_error = f"HTTP {response.status_code}"
            if response.status_code not in TRANSIENT_HTTP:
                return RawResponse(False, response.status_code, response.url, params, content, last_headers, None, last_error, attempt)
            retry_after = 0.0
            try:
                retry_after = float(response.headers.get("Retry-After", "0") or 0)
            except ValueError:
                retry_after = 0.0
        except requests.RequestException as exc:
            content = None
            last_error = f"{type(exc).__name__}:{exc}"
            retry_after = 0.0
        if attempt < retries:
            backoff = min(30.0, max(retry_after, 0.5 * (2 ** (attempt - 1))))
            time.sleep(backoff)
    return RawResponse(False, last_status, last_url, params, None, last_headers, None, last_error or "request_failed", retries)


def raw_object_path(root: Path, digest: str) -> Path:
    return root / "raw" / "sha256" / digest[:2] / f"{digest}.json"


def preserve_raw(root: Path, response: RawResponse) -> dict[str, Any]:
    if response.content is None:
        return {
            "raw_response_path": None,
            "raw_response_sha256": None,
            "raw_response_bytes": None,
        }
    digest = sha256_bytes(response.content)
    path = raw_object_path(root, digest)
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        if sha256_file(path) != digest:
            raise RuntimeError(f"existing raw object hash mismatch: {path}")
        if path.read_bytes() != response.content:
            raise RuntimeError(f"raw object collision/content mismatch: {path}")
    else:
        tmp = path.with_name(f"{path.name}.{os.getpid()}.{threading.get_ident()}.tmp")
        tmp.write_bytes(response.content)
        if path.exists():
            tmp.unlink(missing_ok=True)
        else:
            tmp.replace(path)
    return {
        "raw_response_path": str(path),
        "raw_response_sha256": digest,
        "raw_response_bytes": len(response.content),
    }


def receipt(response: RawResponse, root: Path, *, endpoint: str) -> dict[str, Any]:
    raw = preserve_raw(root, response)
    return {
        "acquired_at_utc": utc_now(),
        "endpoint": endpoint,
        "request_params": response.params,
        "url": response.url,
        "http_status": response.status_code,
        "http_headers": response.headers,
        "attempts": response.attempts,
        "ok": response.ok,
        "error": response.error,
        **raw,
    }


def verify_raw_reference(value: dict[str, Any]) -> bool:
    path_text = value.get("raw_response_path")
    digest = value.get("raw_response_sha256")
    size = value.get("raw_response_bytes")
    if not path_text or not digest:
        return False
    path = Path(path_text)
    if not path.is_file():
        return False
    if size is not None and path.stat().st_size != int(size):
        return False
    return sha256_file(path) == digest


def load_payload_from_receipt(value: dict[str, Any]) -> Any:
    if not verify_raw_reference(value):
        raise ValueError("raw receipt verification failed")
    return json.loads(Path(value["raw_response_path"]).read_bytes())


def paginate_events(
    series: str,
    root: Path,
    *,
    session: requests.Session,
    limiter: RateLimiter,
    timeout: float,
    retries: int,
    limit: int = 100,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    cursor = ""
    seen_cursors: set[str] = set()
    seen_page_fingerprints: set[str] = set()
    seen_tickers: dict[str, str] = {}
    pages: list[dict[str, Any]] = []
    events: list[dict[str, Any]] = []
    while True:
        params: dict[str, Any] = {"series_ticker": series, "status": "settled", "limit": limit}
        if cursor:
            params["cursor"] = cursor
        response = request_raw_json(session, "/events", params, limiter=limiter, timeout=timeout, retries=retries)
        page_receipt = receipt(response, root, endpoint="/events")
        if not response.ok:
            page_receipt["event_count"] = None
            pages.append(page_receipt)
            raise RuntimeError(f"event pagination failed for {series}: {response.error}")
        if not isinstance(response.payload, dict) or "events" not in response.payload:
            raise ValueError(f"malformed events page for {series}: top-level object/events key required")
        payload = response.payload
        rows = payload["events"]
        if not isinstance(rows, list):
            raise ValueError(f"malformed events page for {series}: events must be a list")
        page_receipt["event_count"] = len(rows) if isinstance(rows, list) else None
        pages.append(page_receipt)
        # Fingerprint the event rows rather than the entire response so that a
        # backend returning the same page under a different cursor is still
        # detected.  The cursor itself is pagination metadata, not page data.
        page_fingerprint = sha256_bytes(
            json.dumps(rows, sort_keys=True, separators=(",", ":")).encode()
        )
        if page_fingerprint in seen_page_fingerprints:
            raise ValueError(f"duplicate events page payload detected for {series}: {page_fingerprint}")
        seen_page_fingerprints.add(page_fingerprint)
        for event in rows:
            if not isinstance(event, dict) or not event.get("event_ticker"):
                raise ValueError(f"malformed event for {series}")
            ticker = str(event["event_ticker"])
            returned_series = str(event.get("series_ticker") or "")
            if returned_series and returned_series != series:
                raise ValueError(f"event {ticker} returned under wrong series {returned_series}; expected {series}")
            event_digest = hashlib.sha256(json.dumps(event, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
            previous = seen_tickers.get(ticker)
            if previous is not None and previous != event_digest:
                raise ValueError(f"conflicting duplicate event {ticker}")
            if previous is None:
                seen_tickers[ticker] = event_digest
                events.append(event)
        next_cursor = str(payload.get("cursor") or "")
        if not next_cursor:
            break
        if next_cursor == cursor or next_cursor in seen_cursors:
            raise ValueError(f"cursor loop/duplicate page detected for {series}: {next_cursor!r} page={page_fingerprint}")
        seen_cursors.add(next_cursor)
        cursor = next_cursor
    return events, pages


def calendar_dates(start: date, end: date) -> Iterable[date]:
    current = start
    while current <= end:
        yield current
        current += timedelta(days=1)


def build_expected_calendar(
    root: Path,
    output_csv: Path,
    *,
    start_date: date,
    end_date: date,
    rps: float,
    timeout: float,
    retries: int,
) -> dict[str, Any]:
    if end_date < start_date:
        raise ValueError("end date precedes start date")
    limiter = RateLimiter(rps)
    session = requests.Session()
    all_rows: list[dict[str, Any]] = []
    source_receipts: list[dict[str, Any]] = []
    series_summary: dict[str, Any] = {}
    for series, station in sorted(SERIES_STATION.items()):
        events, pages = paginate_events(series, root, session=session, limiter=limiter, timeout=timeout, retries=retries)
        source_receipts.extend({"series_ticker": series, **page} for page in pages)
        by_date: dict[date, list[dict[str, Any]]] = {}
        unparsable: list[str] = []
        for event in events:
            ticker = str(event["event_ticker"])
            try:
                day = parse_event_date(ticker)
            except ValueError:
                unparsable.append(ticker)
                continue
            day_events = by_date.setdefault(day, [])
            if all(str(existing.get("event_ticker") or "") != ticker for existing in day_events):
                day_events.append(event)
        observed_dates = sorted(by_date)
        first = observed_dates[0] if observed_dates else None
        last = observed_dates[-1] if observed_dates else None
        in_range_events = 0
        missing_within_span = 0
        for day in calendar_dates(start_date, end_date):
            day_events = sorted(by_date.get(day, []), key=lambda e: str(e.get("event_ticker") or ""))
            if day_events:
                status = "event_present"
                in_range_events += len(day_events)
                for variant_index, event in enumerate(day_events, 1):
                    ticker = str(event.get("event_ticker") or "")
                    prefix = ticker.split("-", 1)[0] if ticker else ""
                    all_rows.append({
                        "event_date": day.isoformat(),
                        "series_ticker": series,
                        "station": station,
                        "calendar_status": status,
                        "event_variant_index": variant_index,
                        "event_variant_count": len(day_events),
                        "event_ticker": ticker,
                        "event_prefix": prefix,
                        "event_title": str(event.get("title") or ""),
                        "event_sub_title": str(event.get("sub_title") or ""),
                        "strike_date": str(event.get("strike_date") or ""),
                        "event_last_updated_ts": str(event.get("last_updated_ts") or ""),
                    })
                continue
            elif first is None or day < first:
                status = "before_first_observed_event"
            elif day > last:
                status = "after_last_observed_settled_event"
            else:
                status = "no_daily_event_within_observed_span"
                missing_within_span += 1
            all_rows.append({
                "event_date": day.isoformat(),
                "series_ticker": series,
                "station": station,
                "calendar_status": status,
                "event_variant_index": "",
                "event_variant_count": 0,
                "event_ticker": "",
                "event_prefix": "",
                "event_title": "",
                "event_sub_title": "",
                "strike_date": "",
                "event_last_updated_ts": "",
            })
        series_summary[series] = {
            "station": station,
            "enumerated_settled_events_all_history": len(events),
            "first_observed_event_date": first.isoformat() if first else None,
            "last_observed_event_date": last.isoformat() if last else None,
            "in_range_events": in_range_events,
            "missing_within_observed_span": missing_within_span,
            "event_prefixes_in_range": sorted({
                str(event["event_ticker"]).split("-", 1)[0]
                for d in observed_dates if start_date <= d <= end_date
                for event in by_date[d]
            }),
            "unparsable_event_tickers": unparsable,
        }
    output_csv.parent.mkdir(parents=True, exist_ok=True)
    fields = [
        "event_date", "series_ticker", "station", "calendar_status", "event_variant_index", "event_variant_count", "event_ticker", "event_prefix",
        "event_title", "event_sub_title", "strike_date", "event_last_updated_ts",
    ]
    with output_csv.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, lineterminator="\n")
        writer.writeheader()
        writer.writerows(sorted(all_rows, key=lambda r: (r["event_date"], r["series_ticker"])))
    manifest = {
        "schema_version": SCHEMA_VERSION,
        "built_at_utc": utc_now(),
        "start_date": start_date.isoformat(),
        "end_date": end_date.isoformat(),
        "rows": len(all_rows),
        "calendar_sha256": sha256_file(output_csv),
        "event_present_rows": sum(r["calendar_status"] == "event_present" for r in all_rows),
        "series": series_summary,
        "source_page_receipts": source_receipts,
    }
    stable_json(root / "calendar_source_manifest.json", manifest)
    return manifest


def load_calendar(path: Path) -> list[dict[str, str]]:
    with path.open("r", encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def market_close_ts(market: dict[str, Any]) -> int | None:
    value = market.get("close_time")
    if not value:
        return None
    return int(datetime.fromisoformat(str(value).replace("Z", "+00:00")).timestamp())


def validate_market_ladder(markets: list[dict[str, Any]], event_ticker: str) -> list[dict[str, Any]]:
    if not markets:
        return []
    if len(markets) != 6:
        raise ValueError(f"expected exactly six weather contracts for {event_ticker}, got {len(markets)}")
    if any(str(m.get("event_ticker") or "") != event_ticker for m in markets):
        raise ValueError(f"market/event identity mismatch for {event_ticker}")
    tickers = [str(m.get("ticker") or "") for m in markets]
    if any(not t for t in tickers) or len(tickers) != len(set(tickers)):
        raise ValueError(f"missing/duplicate market ticker for {event_ticker}")
    return sorted(markets, key=lambda m: str(m["ticker"]))


def fetch_event_markets(
    event_ticker: str,
    event_date: date,
    cutoff_date: date,
    root: Path,
    *,
    session: requests.Session,
    limiter: RateLimiter,
    timeout: float,
    retries: int,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    endpoint = canonical_market_endpoint(event_date, cutoff_date)
    response = request_raw_json(
        session,
        endpoint,
        {"event_ticker": event_ticker, "limit": 1000},
        limiter=limiter,
        timeout=timeout,
        retries=retries,
    )
    rec = receipt(response, root, endpoint=endpoint)
    if not response.ok:
        rec["market_count"] = None
        return [], rec
    if not isinstance(response.payload, dict) or "markets" not in response.payload:
        raise ValueError(f"malformed markets payload for {event_ticker}: top-level object/markets key required")
    payload = response.payload
    rows = payload["markets"]
    if not isinstance(rows, list):
        raise ValueError(f"malformed markets payload for {event_ticker}: markets must be a list")
    rec["market_count"] = len(rows)
    rec["cursor"] = payload.get("cursor")
    if payload.get("cursor"):
        raise ValueError(f"unexpected paginated >1000-market event {event_ticker}")
    return validate_market_ladder(rows, event_ticker), rec


def market_receipt_path(root: Path, series: str, event_date: str, ticker: str) -> Path:
    safe = re.sub(r"[^A-Za-z0-9_.-]", "_", ticker)
    return root / "receipts" / "candles" / series / event_date / f"{safe}.json"


def validate_candle_payload(payload: Any, start_ts: int, end_ts: int) -> tuple[int, int | None, int | None]:
    if not isinstance(payload, dict) or not isinstance(payload.get("candlesticks"), list):
        raise ValueError("malformed candlestick payload")
    candles = payload["candlesticks"]
    seen: dict[int, str] = {}
    for candle in candles:
        if not isinstance(candle, dict) or candle.get("end_period_ts") is None:
            raise ValueError("candlestick missing end_period_ts")
        ts = int(candle["end_period_ts"])
        if ts < start_ts or ts > end_ts:
            raise ValueError(f"candle end timestamp outside request window: {ts} not in [{start_ts}, {end_ts}]")
        digest = hashlib.sha256(json.dumps(candle, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
        previous = seen.get(ts)
        if previous is not None:
            if previous != digest:
                raise ValueError(f"conflicting duplicate candle at {ts}")
            # One market can have at most one candle for a given period end.
            # Preserve the raw object for forensics, but do not accept a
            # duplicated bar as a valid normalized source page.
            raise ValueError(f"exact duplicate candle at {ts}")
        seen[ts] = digest
    timestamps = sorted(seen)
    return len(candles), (timestamps[0] if timestamps else None), (timestamps[-1] if timestamps else None)


def collect_market_day(
    series: str,
    event_date: str,
    market: dict[str, Any],
    root: Path,
    *,
    session: requests.Session,
    limiter: RateLimiter,
    timeout: float,
    retries: int,
    period_interval: int,
    cutoff_date: date,
) -> dict[str, Any]:
    ticker = str(market["ticker"])
    station = SERIES_STATION[series]
    start_ts, end_ts = local_event_day_window(date.fromisoformat(event_date), station)
    close_ts = market_close_ts(market)
    if close_ts is None:
        return {
            "schema_version": SCHEMA_VERSION,
            "series_ticker": series,
            "station": station,
            "event_date": event_date,
            "event_ticker": market.get("event_ticker"),
            "market_ticker": ticker,
            "period_interval_minutes": period_interval,
            "start_ts": start_ts,
            "end_ts": end_ts,
            "market_close_ts": None,
            "status": "metadata_ambiguous_missing_close_time",
            "candle_count": 0,
            "resumed_verified": False,
            "raw_response_path": None,
            "raw_response_sha256": None,
            "raw_response_bytes": None,
        }
    if close_ts < start_ts:
        return {
            "schema_version": SCHEMA_VERSION,
            "series_ticker": series,
            "station": station,
            "event_date": event_date,
            "event_ticker": market.get("event_ticker"),
            "market_ticker": ticker,
            "period_interval_minutes": period_interval,
            "start_ts": start_ts,
            "end_ts": end_ts,
            "market_close_ts": close_ts,
            "status": "metadata_ambiguous_close_before_event_day",
            "candle_count": 0,
            "resumed_verified": False,
            "raw_response_path": None,
            "raw_response_sha256": None,
            "raw_response_bytes": None,
        }
    end_ts = min(end_ts, close_ts)
    rec_path = market_receipt_path(root, series, event_date, ticker)
    if rec_path.exists():
        try:
            previous = json.loads(rec_path.read_text(encoding="utf-8"))
            if previous.get("status") in {"ok", "ok_empty"} and verify_raw_reference(previous):
                payload = load_payload_from_receipt(previous)
                count, first_ts, last_ts = validate_candle_payload(payload, int(previous["start_ts"]), int(previous["end_ts"]))
                if count == int(previous.get("candle_count", -1)):
                    return {**previous, "resumed_verified": True}
        except (OSError, ValueError, json.JSONDecodeError):
            pass
    endpoint = canonical_candle_endpoint(series, ticker, date.fromisoformat(event_date), cutoff_date)
    params = {"start_ts": start_ts, "end_ts": end_ts, "period_interval": period_interval}
    response = request_raw_json(session, endpoint, params, limiter=limiter, timeout=timeout, retries=retries)
    rec = receipt(response, root, endpoint=endpoint)
    rec.update({
        "schema_version": SCHEMA_VERSION,
        "series_ticker": series,
        "station": station,
        "event_date": event_date,
        "event_ticker": market.get("event_ticker"),
        "market_ticker": ticker,
        "period_interval_minutes": period_interval,
        "start_ts": start_ts,
        "end_ts": end_ts,
        "market_close_ts": close_ts,
        "resumed_verified": False,
    })
    if response.ok:
        count, first_ts, last_ts = validate_candle_payload(response.payload, start_ts, end_ts)
        if close_ts is not None and last_ts is not None and last_ts > close_ts:
            raise ValueError(f"future/post-close candle for {ticker}: {last_ts}>{close_ts}")
        rec.update({
            "status": "ok" if count else "ok_empty",
            "candle_count": count,
            "first_end_period_ts": first_ts,
            "last_end_period_ts": last_ts,
        })
        stable_json(rec_path, rec)
    else:
        rec.update({
            "status": "retryable_api_failure" if response.status_code in TRANSIENT_HTTP or response.status_code is None else "permanent_api_failure",
            "candle_count": 0,
            "first_end_period_ts": None,
            "last_end_period_ts": None,
        })
    return rec


def terminal_records(root: Path) -> list[dict[str, Any]]:
    ledger = root / "terminal_ledger.jsonl"
    if not ledger.exists():
        return []
    out = []
    for line in ledger.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        try:
            value = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(value, dict):
            out.append(value)
    return out


def terminal_is_verified(value: dict[str, Any]) -> bool:
    if value.get("terminal_status") not in {"accepted", "accepted_with_empty_candles", "genuine_no_markets"}:
        return False
    enumeration = value.get("market_enumeration") or {}
    if not verify_raw_reference(enumeration):
        return False
    try:
        enumeration_payload = load_payload_from_receipt(enumeration)
    except (ValueError, OSError, json.JSONDecodeError):
        return False
    if not isinstance(enumeration_payload, dict) or not isinstance(enumeration_payload.get("markets"), list):
        return False
    enumerated_markets = enumeration_payload["markets"]
    if int(enumeration.get("market_count", -1)) != len(enumerated_markets):
        return False
    stored_markets = list(value.get("markets") or [])
    if int(value.get("market_count", -1)) != len(enumerated_markets):
        return False
    if value.get("terminal_status") == "genuine_no_markets":
        return len(enumerated_markets) == 0 and len(stored_markets) == 0
    if len(enumerated_markets) != 6:
        return False
    results = [str(m.get("result") or "") for m in enumerated_markets]
    if results.count("yes") != 1 or results.count("no") != 5:
        return False
    if len(stored_markets) != len(enumerated_markets):
        return False
    expected_tickers = {str(m.get("ticker") or "") for m in enumerated_markets}
    stored_tickers = {str(m.get("market_ticker") or "") for m in stored_markets}
    if not expected_tickers or expected_tickers != stored_tickers:
        return False
    enumerated_by_ticker = {str(m.get("ticker") or ""): m for m in enumerated_markets}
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
    station = str(value.get("station") or "")
    event_date_text = str(value.get("event_date") or "")
    try:
        local_start_ts, local_end_ts = local_event_day_window(date.fromisoformat(event_date_text), station)
    except (ValueError, KeyError):
        return False
    total_candles = 0
    for market in stored_markets:
        if market.get("status") not in {"ok", "ok_empty"}:
            return False
        raw_market = enumerated_by_ticker.get(str(market.get("market_ticker") or ""))
        if raw_market is None:
            return False
        for stored_field, raw_field in metadata_fields:
            if market.get(stored_field) != raw_market.get(raw_field):
                return False
        close_ts = market_close_ts(raw_market)
        if close_ts is None or close_ts < local_start_ts:
            return False
        expected_end_ts = min(local_end_ts, close_ts)
        if int(market.get("start_ts", -1)) != local_start_ts:
            return False
        if int(market.get("end_ts", -1)) != expected_end_ts:
            return False
        if int(market.get("market_close_ts", -1)) != close_ts:
            return False
        params = market.get("request_params") or {}
        try:
            request_start_ts = int(params.get("start_ts", -1))
            request_end_ts = int(params.get("end_ts", -1))
            request_period = int(params.get("period_interval", -1))
            stored_period = int(market.get("period_interval_minutes", -2))
        except (TypeError, ValueError):
            return False
        if request_start_ts != local_start_ts or request_end_ts != expected_end_ts:
            return False
        if request_period != 1 or stored_period != 1 or request_period != stored_period:
            return False
        if not verify_raw_reference(market):
            return False
        try:
            payload = load_payload_from_receipt(market)
            count, first_ts, last_ts = validate_candle_payload(
                payload,
                int(market["start_ts"]),
                int(market["end_ts"]),
            )
        except (ValueError, OSError, json.JSONDecodeError):
            return False
        if count != int(market.get("candle_count", -1)):
            return False
        if first_ts != market.get("first_end_period_ts"):
            return False
        if last_ts != market.get("last_end_period_ts"):
            return False
        if last_ts is not None and last_ts > close_ts:
            return False
        total_candles += count
    if total_candles != int(value.get("total_candles", -1)):
        return False
    expected_status = "accepted_with_empty_candles" if any(
        int(m.get("candle_count", 0)) == 0 for m in stored_markets
    ) else "accepted"
    if value.get("terminal_status") != expected_status:
        return False
    return True


def collect_event(
    row: dict[str, str],
    root: Path,
    *,
    session: requests.Session,
    limiter: RateLimiter,
    timeout: float,
    retries: int,
    period_interval: int,
    prior_terminal: dict[tuple[str, str, str], dict[str, Any]],
    cutoff_date: date,
) -> dict[str, Any]:
    series = row["series_ticker"]
    day = row["event_date"]
    event_ticker = row["event_ticker"]
    key = (series, day, event_ticker)
    previous = prior_terminal.get(key)
    if previous is not None and terminal_is_verified(previous):
        return {**previous, "resumed_terminal_verified": True}
    markets, enumeration = fetch_event_markets(
        event_ticker,
        date.fromisoformat(day),
        cutoff_date,
        root,
        session=session,
        limiter=limiter,
        timeout=timeout,
        retries=retries,
    )
    base = {
        "schema_version": SCHEMA_VERSION,
        "completed_at_utc": utc_now(),
        "series_ticker": series,
        "station": row["station"],
        "event_date": day,
        "event_ticker": event_ticker,
        "event_prefix": row.get("event_prefix"),
        "period_interval_minutes": period_interval,
        "market_enumeration": enumeration,
        "resumed_terminal_verified": False,
    }
    if not enumeration.get("ok"):
        return {**base, "terminal_status": "retryable_enumeration_failure", "market_count": None, "markets": []}
    if not markets:
        record = {**base, "terminal_status": "genuine_no_markets", "market_count": 0, "markets": []}
        append_jsonl(root / "terminal_ledger.jsonl", record)
        prior_terminal[key] = record
        return record
    candle_receipts = []
    terminal_status = "accepted"
    for market in markets:
        item = collect_market_day(
            series,
            day,
            market,
            root,
            session=session,
            limiter=limiter,
            timeout=timeout,
            retries=retries,
            period_interval=period_interval,
            cutoff_date=cutoff_date,
        )
        item.update({
            "strike_type": market.get("strike_type"),
            "floor_strike": market.get("floor_strike"),
            "cap_strike": market.get("cap_strike"),
            "result": market.get("result"),
            "expiration_value": market.get("expiration_value"),
            "status_market": market.get("status"),
            "settlement_ts": market.get("settlement_ts"),
            "open_time": market.get("open_time"),
            "close_time": market.get("close_time"),
        })
        candle_receipts.append(item)
        if item["status"] == "ok_empty" and terminal_status == "accepted":
            terminal_status = "accepted_with_empty_candles"
        elif item["status"] not in {"ok", "ok_empty"}:
            terminal_status = "retryable_candle_failure" if item["status"] == "retryable_api_failure" else "nonterminal_candle_failure"
            break
    record = {
        **base,
        "terminal_status": terminal_status,
        "market_count": len(markets),
        "markets": candle_receipts,
        "total_candles": sum(int(x.get("candle_count") or 0) for x in candle_receipts),
    }
    if terminal_status in {"accepted", "accepted_with_empty_candles"}:
        append_jsonl(root / "terminal_ledger.jsonl", record)
        prior_terminal[key] = record
    return record


def fetch_historical_cutoff(
    root: Path,
    *,
    session: requests.Session,
    limiter: RateLimiter,
    timeout: float,
    retries: int,
) -> tuple[date, dict[str, Any]]:
    response = request_raw_json(session, "/historical/cutoff", {}, limiter=limiter, timeout=timeout, retries=retries)
    rec = receipt(response, root, endpoint="/historical/cutoff")
    if not response.ok:
        raise RuntimeError(f"historical cutoff request failed: {response.error}")
    cutoff = cutoff_date_from_payload(response.payload)
    rec["market_cutoff_date"] = cutoff.isoformat()
    return cutoff, rec


def compact_terminal_index(root: Path) -> dict[tuple[str, str, str], dict[str, Any]]:
    out: dict[tuple[str, str, str], dict[str, Any]] = {}
    for value in terminal_records(root):
        series = str(value.get("series_ticker") or "")
        day = str(value.get("event_date") or "")
        event_ticker = str(value.get("event_ticker") or "")
        if series and day and event_ticker:
            out[(series, day, event_ticker)] = value
    return out


def run_backfill(
    root: Path,
    calendar_csv: Path,
    *,
    pre2026_only: bool,
    series_filter: set[str] | None,
    start_date: date,
    end_date: date,
    rps: float,
    timeout: float,
    retries: int,
    period_interval: int,
    max_events: int | None,
    workers: int,
) -> dict[str, Any]:
    rows = [
        row for row in load_calendar(calendar_csv)
        if row["calendar_status"] == "event_present"
        and start_date <= date.fromisoformat(row["event_date"]) <= end_date
        and (not pre2026_only or row["event_date"] < "2026-01-01")
        and (series_filter is None or row["series_ticker"] in series_filter)
    ]
    rows.sort(key=lambda r: (r["event_date"], r["series_ticker"]))
    if max_events is not None:
        rows = rows[:max_events]
    limiter = RateLimiter(rps)
    with requests.Session() as cutoff_session:
        cutoff_date, cutoff_receipt = fetch_historical_cutoff(
            root,
            session=cutoff_session,
            limiter=limiter,
            timeout=timeout,
            retries=retries,
        )
    prior = compact_terminal_index(root)
    status_counts: dict[str, int] = {}
    completed = 0
    total_candles = 0
    if workers <= 0:
        raise ValueError("workers must be positive")

    def _one(row: dict[str, str]) -> tuple[dict[str, str], dict[str, Any]]:
        # requests.Session is not documented as thread-safe; use one session per
        # event task while sharing only the global rate limiter/raw store.
        try:
            with requests.Session() as session:
                result = collect_event(
                    row,
                    root,
                    session=session,
                    limiter=limiter,
                    timeout=timeout,
                    retries=retries,
                    period_interval=period_interval,
                    prior_terminal=prior,
                    cutoff_date=cutoff_date,
                )
        except Exception as exc:
            # A single malformed/ambiguous event must fail closed without
            # aborting thousands of unrelated recoverable events.  Nothing is
            # appended to the terminal ledger for this status, so a corrected
            # rerun will retry it.
            result = {
                "schema_version": SCHEMA_VERSION,
                "series_ticker": row["series_ticker"],
                "station": row["station"],
                "event_date": row["event_date"],
                "event_ticker": row["event_ticker"],
                "terminal_status": "worker_exception_nonterminal",
                "error": f"{type(exc).__name__}: {exc}",
                "market_count": None,
                "markets": [],
                "total_candles": 0,
            }
        return row, result

    # Keep only a bounded amount of work queued.  This matters for an operator
    # interruption: Ctrl-C should leave at most a small number of in-flight
    # events, not thousands of already-submitted tasks that the executor then
    # waits to drain.  Completed terminal events remain append-only/resumable.
    pool = concurrent.futures.ThreadPoolExecutor(max_workers=workers)
    pending: dict[concurrent.futures.Future[tuple[dict[str, str], dict[str, Any]]], dict[str, str]] = {}
    row_iter = iter(rows)
    max_inflight = max(workers, workers * 2)

    def _fill() -> None:
        while len(pending) < max_inflight:
            try:
                row = next(row_iter)
            except StopIteration:
                break
            pending[pool.submit(_one, row)] = row

    interrupted = False
    try:
        _fill()
        index = 0
        while pending:
            done, _ = concurrent.futures.wait(
                pending,
                return_when=concurrent.futures.FIRST_COMPLETED,
            )
            for future in done:
                pending.pop(future, None)
                row, result = future.result()
                index += 1
                status = str(result.get("terminal_status") or "unknown")
                status_counts[status] = status_counts.get(status, 0) + 1
                if status in {"accepted", "accepted_with_empty_candles", "genuine_no_markets"}:
                    completed += 1
                total_candles += int(result.get("total_candles") or 0)
                if index % 25 == 0 or status not in {"accepted", "accepted_with_empty_candles", "genuine_no_markets"}:
                    print(
                        f"progress={index}/{len(rows)} {row['event_date']} {row['series_ticker']} {row['event_ticker']} "
                        f"-> {status} candles={result.get('total_candles', 0)}",
                        flush=True,
                    )
            _fill()
    except KeyboardInterrupt:
        interrupted = True
        for future in pending:
            future.cancel()
        raise
    finally:
        # On interruption, cancel queued work and wait only for the bounded set
        # of already-running event tasks to finish their current safe writes.
        pool.shutdown(wait=True, cancel_futures=interrupted)
    manifest = {
        "schema_version": SCHEMA_VERSION,
        "run_completed_at_utc": utc_now(),
        "source": "official_kalshi_public_api",
        "access": "unauthenticated_read_only",
        "calendar_csv": str(calendar_csv),
        "calendar_sha256": sha256_file(calendar_csv),
        "start_date": start_date.isoformat(),
        "end_date": end_date.isoformat(),
        "pre2026_only": pre2026_only,
        "period_interval_minutes": period_interval,
        "market_cutoff_date": cutoff_date.isoformat(),
        "cutoff_receipt": cutoff_receipt,
        "workers": workers,
        "target_events": len(rows),
        "terminal_complete_events_this_pass": completed,
        "status_counts_this_pass": dict(sorted(status_counts.items())),
        "reported_candles_this_pass": total_candles,
        "terminal_ledger": str(root / "terminal_ledger.jsonl"),
        "terminal_ledger_sha256": sha256_file(root / "terminal_ledger.jsonl") if (root / "terminal_ledger.jsonl").exists() else None,
    }
    stable_json(root / "RECOVERY_MANIFEST.json", manifest)
    return manifest


def parse_series_filter(values: list[str] | None) -> set[str] | None:
    if not values:
        return None
    out = {v.strip().upper() for v in values if v.strip()}
    unknown = sorted(out - set(SERIES_STATION))
    if unknown:
        raise ValueError(f"unknown series: {unknown}")
    return out


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--raw-root", type=Path, required=True)
    parser.add_argument("--calendar-csv", type=Path, required=True)
    parser.add_argument("--build-calendar", action="store_true")
    parser.add_argument("--collect", action="store_true")
    parser.add_argument("--start-date", default="2024-01-01")
    parser.add_argument("--end-date", default="2026-09-11")
    parser.add_argument("--series", action="append")
    parser.add_argument("--requests-per-second", type=float, default=4.0)
    parser.add_argument("--timeout", type=float, default=30.0)
    parser.add_argument("--retries", type=int, default=6)
    parser.add_argument("--period-interval", type=int, default=1, choices=(1, 60, 1440))
    parser.add_argument("--include-2026", action="store_true")
    parser.add_argument("--max-events", type=int)
    parser.add_argument("--workers", type=int, default=6)
    args = parser.parse_args()

    if not args.build_calendar and not args.collect:
        parser.error("choose --build-calendar and/or --collect")
    start = date.fromisoformat(args.start_date)
    end = date.fromisoformat(args.end_date)
    if end < start:
        parser.error("end date precedes start date")
    args.raw_root.mkdir(parents=True, exist_ok=True)
    if args.build_calendar:
        manifest = build_expected_calendar(
            args.raw_root,
            args.calendar_csv,
            start_date=start,
            end_date=end,
            rps=args.requests_per_second,
            timeout=args.timeout,
            retries=args.retries,
        )
        print(json.dumps({
            "calendar_rows": manifest["rows"],
            "event_present_rows": manifest["event_present_rows"],
            "calendar_sha256": manifest["calendar_sha256"],
        }, indent=2, sort_keys=True))
    if args.collect:
        manifest = run_backfill(
            args.raw_root,
            args.calendar_csv,
            pre2026_only=not args.include_2026,
            series_filter=parse_series_filter(args.series),
            start_date=start,
            end_date=end,
            rps=args.requests_per_second,
            timeout=args.timeout,
            retries=args.retries,
            period_interval=args.period_interval,
            max_events=args.max_events,
            workers=args.workers,
        )
        print(json.dumps(manifest, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
