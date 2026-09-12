import json
from datetime import date

import pytest

from scripts.research.collect_kalshi_pre2026_candles_v1 import (
    BASE_URL,
    RawResponse,
    RateLimiter,
    append_jsonl,
    canonical_candle_endpoint,
    canonical_market_endpoint,
    collect_event,
    collect_market_day,
    cutoff_date_from_payload,
    fetch_event_markets,
    local_event_day_window,
    market_receipt_path,
    paginate_events,
    parse_event_date,
    preserve_raw,
    request_raw_json,
    run_backfill,
    sha256_bytes,
    terminal_is_verified,
    validate_candle_payload,
    validate_market_ladder,
    verify_raw_reference,
)


def test_legacy_ticker_generation_is_parsed_without_current_series_guessing():
    assert parse_event_date("HIGHNY-24JAN01") == date(2024, 1, 1)
    assert parse_event_date("HIGHAUS-24JUL04") == date(2024, 7, 4)
    assert parse_event_date("KXHIGHLAX-25FEB01") == date(2025, 2, 1)


def test_unparseable_event_ticker_fails_closed():
    with pytest.raises(ValueError, match="cannot parse"):
        parse_event_date("KXHIGHNY-WEEKLY")


def test_cutoff_routes_historical_and_current():
    cutoff = cutoff_date_from_payload({"market_settled_ts": "2026-07-14T00:00:00Z"})
    assert canonical_market_endpoint(date(2026, 7, 13), cutoff) == "/historical/markets"
    assert canonical_market_endpoint(date(2026, 7, 14), cutoff) == "/markets"
    assert canonical_candle_endpoint("KXHIGHNY", "OLD", date(2024, 1, 1), cutoff) == "/historical/markets/OLD/candlesticks"
    assert canonical_candle_endpoint("KXHIGHNY", "NEW", date(2026, 8, 1), cutoff) == "/series/KXHIGHNY/markets/NEW/candlesticks"


def test_local_window_is_exact_local_day_and_dst_aware():
    start, end = local_event_day_window(date(2024, 1, 1), "KNYC")
    assert end - start == 23 * 3600 + 59 * 60
    # DST spring-forward day has only 23 elapsed hours but still ends at local 23:59.
    dst_start, dst_end = local_event_day_window(date(2024, 3, 10), "KNYC")
    assert dst_end - dst_start == 22 * 3600 + 59 * 60


def _ladder(event="HIGHNY-24JAN01"):
    return [
        {"ticker": f"{event}-T42", "event_ticker": event},
        {"ticker": f"{event}-B42.5", "event_ticker": event},
        {"ticker": f"{event}-B44.5", "event_ticker": event},
        {"ticker": f"{event}-B46.5", "event_ticker": event},
        {"ticker": f"{event}-B48.5", "event_ticker": event},
        {"ticker": f"{event}-T49", "event_ticker": event},
    ]


def test_market_ladder_rejects_wrong_event_or_duplicate_ticker():
    assert len(validate_market_ladder(_ladder(), "HIGHNY-24JAN01")) == 6
    with pytest.raises(ValueError, match="exactly six"):
        validate_market_ladder(_ladder()[:-1], "HIGHNY-24JAN01")
    wrong = _ladder()
    wrong[0]["event_ticker"] = "HIGHNY-24JAN02"
    with pytest.raises(ValueError, match="identity mismatch"):
        validate_market_ladder(wrong, "HIGHNY-24JAN01")
    duplicate = _ladder()
    duplicate[-1]["ticker"] = duplicate[0]["ticker"]
    with pytest.raises(ValueError, match="duplicate"):
        validate_market_ladder(duplicate, "HIGHNY-24JAN01")


def test_candles_are_end_timestamps_and_future_window_rows_fail_closed():
    payload = {
        "candlesticks": [
            {"end_period_ts": 100, "price": {"open": "0.1", "close": "0.2"}},
            {"end_period_ts": 160, "price": {"open": "0.2", "close": "0.3"}},
        ]
    }
    count, first, last = validate_candle_payload(payload, 100, 160)
    assert (count, first, last) == (2, 100, 160)
    bad = {"candlesticks": payload["candlesticks"] + [{"end_period_ts": 220}]}
    with pytest.raises(ValueError, match="outside request window"):
        validate_candle_payload(bad, 100, 160)


def test_conflicting_duplicate_candle_page_fails_closed():
    payload = {
        "candlesticks": [
            {"end_period_ts": 100, "price": {"close": "0.20"}},
            {"end_period_ts": 100, "price": {"close": "0.21"}},
        ]
    }
    with pytest.raises(ValueError, match="conflicting duplicate"):
        validate_candle_payload(payload, 100, 160)


def test_exact_duplicate_candle_page_fails_closed():
    candle = {"end_period_ts": 100, "price": {"close": "0.20"}}
    with pytest.raises(ValueError, match="exact duplicate"):
        validate_candle_payload({"candlesticks": [candle, dict(candle)]}, 100, 160)


def test_malformed_candle_response_fails_closed():
    with pytest.raises(ValueError, match="malformed"):
        validate_candle_payload({"not_candles": []}, 0, 60)
    with pytest.raises(ValueError, match="missing end_period_ts"):
        validate_candle_payload({"candlesticks": [{}]}, 0, 60)


def test_raw_response_is_preserved_byte_exact_and_hash_verified(tmp_path):
    content = b'{"candlesticks":[{"end_period_ts":100}],"ticker":"X"}\n'
    response = RawResponse(
        ok=True,
        status_code=200,
        url="https://example.test/x?a=1",
        params={"a": 1},
        content=content,
        headers={"content-type": "application/json"},
        payload=json.loads(content),
        error="",
        attempts=1,
    )
    stored = preserve_raw(tmp_path, response)
    path = tmp_path / "raw" / "sha256" / stored["raw_response_sha256"][:2] / f'{stored["raw_response_sha256"]}.json'
    assert path.read_bytes() == content
    assert verify_raw_reference(stored)
    path.write_bytes(b"tampered")
    assert not verify_raw_reference(stored)


def test_rate_limiter_rejects_invalid_rate():
    with pytest.raises(ValueError):
        RateLimiter(0)


class _Response:
    def __init__(self, status_code, url, content, headers=None):
        self.status_code = status_code
        self.url = url
        self.content = content
        self.headers = headers or {}


class _RetrySession:
    def __init__(self):
        self.calls = []
        self.responses = [
            _Response(429, f"{BASE_URL}/events?limit=100", b'{"msg":"rate limited"}', {"Retry-After": "0"}),
            _Response(200, f"{BASE_URL}/events?limit=100", b'{"events":[],"cursor":""}'),
        ]

    def get(self, url, params=None, timeout=None):
        self.calls.append((url, dict(params or {}), timeout))
        return self.responses.pop(0)


def test_retry_after_429_reuses_clean_endpoint_not_previous_response_url(monkeypatch):
    monkeypatch.setattr("scripts.research.collect_kalshi_pre2026_candles_v1.time.sleep", lambda _: None)
    session = _RetrySession()
    result = request_raw_json(
        session,
        "/events",
        {"limit": 100},
        limiter=RateLimiter(1000000),
        timeout=1,
        retries=2,
    )
    assert result.ok
    assert len(session.calls) == 2
    assert session.calls[0][0] == f"{BASE_URL}/events"
    assert session.calls[1][0] == f"{BASE_URL}/events"
    assert session.calls[0][1] == {"limit": 100}
    assert session.calls[1][1] == {"limit": 100}


def test_request_rejects_nonpositive_retries():
    with pytest.raises(ValueError, match="retries must be positive"):
        request_raw_json(
            _RetrySession(),
            "/events",
            {},
            limiter=RateLimiter(1000000),
            timeout=1,
            retries=0,
        )


def test_nontransient_http_does_not_retry():
    class _One404:
        def __init__(self):
            self.calls = 0

        def get(self, url, params=None, timeout=None):
            self.calls += 1
            return _Response(404, url, b'{"msg":"missing"}')

    session = _One404()
    result = request_raw_json(
        session,
        "/events",
        {},
        limiter=RateLimiter(1000000),
        timeout=1,
        retries=5,
    )
    assert result.ok is False
    assert result.status_code == 404
    assert result.attempts == 1
    assert session.calls == 1


def test_retry_after_header_takes_precedence(monkeypatch):
    sleeps = []
    monkeypatch.setattr("scripts.research.collect_kalshi_pre2026_candles_v1.time.sleep", lambda value: sleeps.append(value))
    session = _RetrySession()
    session.responses[0].headers["Retry-After"] = "2.5"
    result = request_raw_json(
        session,
        "/events",
        {"limit": 100},
        limiter=RateLimiter(1000000),
        timeout=1,
        retries=2,
    )
    assert result.ok
    assert any(value >= 2.5 for value in sleeps)


def test_rate_limiter_enforces_shared_spacing(monkeypatch):
    clock = {"now": 100.0}
    sleeps = []

    def _monotonic():
        return clock["now"]

    def _sleep(value):
        sleeps.append(value)
        clock["now"] += value

    monkeypatch.setattr("scripts.research.collect_kalshi_pre2026_candles_v1.time.monotonic", _monotonic)
    monkeypatch.setattr("scripts.research.collect_kalshi_pre2026_candles_v1.time.sleep", _sleep)
    limiter = RateLimiter(2.0)
    limiter.wait()
    limiter.wait()
    assert sleeps == [0.5]


class _SequenceSession:
    def __init__(self, payloads):
        self.payloads = list(payloads)
        self.calls = []

    def get(self, url, params=None, timeout=None):
        self.calls.append((url, dict(params or {})))
        payload = self.payloads.pop(0)
        content = json.dumps(payload, separators=(",", ":")).encode()
        return _Response(200, url, content, {"Content-Type": "application/json"})


def test_event_pagination_uses_cursor_and_keeps_legacy_exact_tickers(tmp_path):
    session = _SequenceSession([
        {"events": [{"event_ticker": "KXHIGHNY-25JAN01"}], "cursor": "next-page"},
        {"events": [{"event_ticker": "HIGHNY-24JAN01"}], "cursor": ""},
    ])
    events, pages = paginate_events(
        "KXHIGHNY",
        tmp_path,
        session=session,
        limiter=RateLimiter(1000000),
        timeout=1,
        retries=1,
        limit=100,
    )
    assert [e["event_ticker"] for e in events] == ["KXHIGHNY-25JAN01", "HIGHNY-24JAN01"]
    assert len(pages) == 2
    assert session.calls[0][1] == {"series_ticker": "KXHIGHNY", "status": "settled", "limit": 100}
    assert session.calls[1][1]["cursor"] == "next-page"


def test_duplicate_cursor_page_fails_closed(tmp_path):
    session = _SequenceSession([
        {"events": [{"event_ticker": "HIGHNY-24JAN02"}], "cursor": "same"},
        {"events": [{"event_ticker": "HIGHNY-24JAN01"}], "cursor": "same"},
    ])
    with pytest.raises(ValueError, match="cursor loop"):
        paginate_events(
            "KXHIGHNY",
            tmp_path,
            session=session,
            limiter=RateLimiter(1000000),
            timeout=1,
            retries=1,
        )


def test_duplicate_event_page_under_new_cursor_fails_closed(tmp_path):
    repeated = [{"event_ticker": "HIGHNY-24JAN01", "series_ticker": "KXHIGHNY"}]
    session = _SequenceSession([
        {"events": repeated, "cursor": "cursor-a"},
        {"events": repeated, "cursor": "cursor-b"},
    ])
    with pytest.raises(ValueError, match="duplicate events page payload"):
        paginate_events(
            "KXHIGHNY",
            tmp_path,
            session=session,
            limiter=RateLimiter(1000000),
            timeout=1,
            retries=1,
        )


def test_explicit_zero_historical_markets_is_preserved_not_guessed(tmp_path):
    session = _SequenceSession([{"markets": [], "cursor": ""}])
    markets, receipt = fetch_event_markets(
        "HIGHNY-24JAN01",
        date(2024, 1, 1),
        date(2026, 7, 14),
        tmp_path,
        session=session,
        limiter=RateLimiter(1000000),
        timeout=1,
        retries=1,
    )
    assert markets == []
    assert receipt["ok"] is True
    assert receipt["market_count"] == 0
    assert verify_raw_reference(receipt)


def test_fetch_event_markets_routes_on_cutoff_date(tmp_path):
    old = _SequenceSession([{"markets": [], "cursor": ""}])
    fetch_event_markets(
        "HIGHNY-24JAN01",
        date(2024, 1, 1),
        date(2026, 7, 14),
        tmp_path,
        session=old,
        limiter=RateLimiter(1000000),
        timeout=1,
        retries=1,
    )
    assert old.calls[0][0] == f"{BASE_URL}/historical/markets"

    current = _SequenceSession([{"markets": [], "cursor": ""}])
    fetch_event_markets(
        "KXHIGHNY-26AUG01",
        date(2026, 8, 1),
        date(2026, 7, 14),
        tmp_path,
        session=current,
        limiter=RateLimiter(1000000),
        timeout=1,
        retries=1,
    )
    assert current.calls[0][0] == f"{BASE_URL}/markets"


def test_resume_verifies_raw_hash_and_skips_network(tmp_path):
    series = "KXHIGHNY"
    event_date = "2024-01-01"
    market = {
        "ticker": "HIGHNY-24JAN01-B46.5",
        "event_ticker": "HIGHNY-24JAN01",
        "close_time": "2024-01-02T04:59:00Z",
    }
    start_ts, end_ts = local_event_day_window(date.fromisoformat(event_date), "KNYC")
    raw = json.dumps({"candlesticks": [{"end_period_ts": start_ts}], "ticker": market["ticker"]}, separators=(",", ":")).encode()
    digest = sha256_bytes(raw)
    raw_path = tmp_path / "raw" / "sha256" / digest[:2] / f"{digest}.json"
    raw_path.parent.mkdir(parents=True)
    raw_path.write_bytes(raw)
    rec_path = market_receipt_path(tmp_path, series, event_date, market["ticker"])
    rec_path.parent.mkdir(parents=True)
    rec_path.write_text(json.dumps({
        "status": "ok",
        "candle_count": 1,
        "start_ts": start_ts,
        "end_ts": end_ts,
        "raw_response_path": str(raw_path),
        "raw_response_sha256": digest,
        "raw_response_bytes": len(raw),
        "market_ticker": market["ticker"],
    }), encoding="utf-8")

    class _MustNotCall:
        def get(self, *args, **kwargs):
            raise AssertionError("network should not be used for verified resume")

    result = collect_market_day(
        series,
        event_date,
        market,
        tmp_path,
        session=_MustNotCall(),
        limiter=RateLimiter(1000000),
        timeout=1,
        retries=1,
        period_interval=1,
        cutoff_date=date(2026, 7, 14),
    )
    assert result["resumed_verified"] is True
    assert result["candle_count"] == 1


def test_corrupt_resume_raw_forces_recollection(tmp_path):
    series = "KXHIGHNY"
    event_date = "2024-01-01"
    market = {
        "ticker": "HIGHNY-24JAN01-B46.5",
        "event_ticker": "HIGHNY-24JAN01",
        "close_time": "2024-01-02T04:59:00Z",
    }
    start_ts, end_ts = local_event_day_window(date.fromisoformat(event_date), "KNYC")
    stale = b'{"candlesticks":[]}'
    digest = sha256_bytes(stale)
    raw_path = tmp_path / "raw" / "sha256" / digest[:2] / f"{digest}.json"
    raw_path.parent.mkdir(parents=True)
    raw_path.write_bytes(b"corrupt")
    rec_path = market_receipt_path(tmp_path, series, event_date, market["ticker"])
    rec_path.parent.mkdir(parents=True)
    rec_path.write_text(json.dumps({
        "status": "ok_empty",
        "candle_count": 0,
        "start_ts": start_ts,
        "end_ts": end_ts,
        "raw_response_path": str(raw_path),
        "raw_response_sha256": digest,
        "raw_response_bytes": len(stale),
        "market_ticker": market["ticker"],
    }), encoding="utf-8")

    payload = {"candlesticks": [{"end_period_ts": start_ts}], "ticker": market["ticker"]}
    session = _SequenceSession([payload])
    result = collect_market_day(
        series,
        event_date,
        market,
        tmp_path,
        session=session,
        limiter=RateLimiter(1000000),
        timeout=1,
        retries=1,
        period_interval=1,
        cutoff_date=date(2026, 7, 14),
    )
    assert len(session.calls) == 1
    assert result["resumed_verified"] is False
    assert result["candle_count"] == 1
    assert verify_raw_reference(result)


def test_terminal_jsonl_is_append_only(tmp_path):
    path = tmp_path / "terminal.jsonl"
    append_jsonl(path, {"event_ticker": "A"})
    append_jsonl(path, {"event_ticker": "B"})
    lines = path.read_text(encoding="utf-8").splitlines()
    assert [json.loads(line)["event_ticker"] for line in lines] == ["A", "B"]


def test_completed_terminal_event_resumes_without_network_or_ledger_append(tmp_path):
    event = "HIGHNY-24JAN01"
    series = "KXHIGHNY"
    day = "2024-01-01"
    market_payload = {"markets": [], "cursor": ""}
    market_bytes = json.dumps(market_payload, separators=(",", ":")).encode()
    market_digest = sha256_bytes(market_bytes)
    market_path = tmp_path / "raw" / "sha256" / market_digest[:2] / f"{market_digest}.json"
    market_path.parent.mkdir(parents=True)
    market_path.write_bytes(market_bytes)
    enumeration = {
        "ok": True,
        "market_count": 0,
        "raw_response_path": str(market_path),
        "raw_response_sha256": market_digest,
        "raw_response_bytes": len(market_bytes),
    }
    terminal = {
        "terminal_status": "genuine_no_markets",
        "series_ticker": series,
        "station": "KNYC",
        "event_date": day,
        "event_ticker": event,
        "market_enumeration": enumeration,
        "market_count": 0,
        "markets": [],
        "total_candles": 0,
    }
    ledger = tmp_path / "terminal_ledger.jsonl"
    append_jsonl(ledger, terminal)
    before = ledger.read_bytes()

    class _MustNotCall:
        def get(self, *args, **kwargs):
            raise AssertionError("network should not be used for a verified terminal resume")

    row = {
        "series_ticker": series,
        "station": "KNYC",
        "event_date": day,
        "event_ticker": event,
        "event_prefix": "HIGHNY",
    }
    result = collect_event(
        row,
        tmp_path,
        session=_MustNotCall(),
        limiter=RateLimiter(1000000),
        timeout=1,
        retries=1,
        period_interval=1,
        prior_terminal={(series, day, event): terminal},
        cutoff_date=date(2026, 7, 14),
    )
    assert result["resumed_terminal_verified"] is True
    assert ledger.read_bytes() == before


def test_terminal_resume_rejects_stale_metadata_even_when_raw_hashes_are_valid(tmp_path):
    event = "HIGHNY-24JAN01"
    market_payload = {"markets": [], "cursor": ""}
    raw = json.dumps(market_payload, separators=(",", ":")).encode()
    digest = sha256_bytes(raw)
    path = tmp_path / "raw" / "sha256" / digest[:2] / f"{digest}.json"
    path.parent.mkdir(parents=True)
    path.write_bytes(raw)
    terminal = {
        "terminal_status": "genuine_no_markets",
        "market_count": 1,  # corrupt metadata: raw object has zero markets
        "market_enumeration": {
            "market_count": 0,
            "raw_response_path": str(path),
            "raw_response_sha256": digest,
            "raw_response_bytes": len(raw),
        },
        "markets": [],
    }
    assert terminal_is_verified(terminal) is False


def test_terminal_resume_rejects_market_metadata_not_matching_raw_enumeration(tmp_path):
    event = "HIGHNY-24JAN01"
    start_ts = 1704085200  # 2024-01-01 00:00 America/New_York
    end_ts = 1704171540    # 2024-01-01 23:59 America/New_York / raw close
    raw_markets = []
    stored_markets = []
    for index, suffix in enumerate(("T42", "B42.5", "B44.5", "B46.5", "B48.5", "T49")):
        ticker = f"{event}-{suffix}"
        result = "yes" if index == 3 else "no"
        raw_market = {
            "ticker": ticker,
            "event_ticker": event,
            "strike_type": "between" if suffix.startswith("B") else ("less" if suffix == "T42" else "greater"),
            "floor_strike": 46 if suffix == "B46.5" else None,
            "cap_strike": 47 if suffix == "B46.5" else None,
            "result": result,
            "expiration_value": "47.00",
            "status": "finalized",
            "settlement_ts": "2024-01-02T14:00:00Z",
            "open_time": "2023-12-31T15:00:00Z",
            "close_time": "2024-01-02T04:59:00Z",
        }
        raw_markets.append(raw_market)
        raw = json.dumps({"ticker": ticker, "candlesticks": []}, separators=(",", ":")).encode()
        digest = sha256_bytes(raw)
        path = tmp_path / "raw" / "sha256" / digest[:2] / f"{digest}.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(raw)
        stored_markets.append({
            "status": "ok_empty",
            "market_ticker": ticker,
            "candle_count": 0,
            "start_ts": start_ts,
            "end_ts": end_ts,
            "market_close_ts": end_ts,
            "period_interval_minutes": 1,
            "request_params": {"start_ts": start_ts, "end_ts": end_ts, "period_interval": 1},
            "first_end_period_ts": None,
            "last_end_period_ts": None,
            "raw_response_path": str(path),
            "raw_response_sha256": digest,
            "raw_response_bytes": len(raw),
            "strike_type": raw_market["strike_type"],
            "floor_strike": raw_market["floor_strike"],
            "cap_strike": raw_market["cap_strike"],
            "result": raw_market["result"],
            "expiration_value": raw_market["expiration_value"],
            "status_market": raw_market["status"],
            "settlement_ts": raw_market["settlement_ts"],
            "open_time": raw_market["open_time"],
            "close_time": raw_market["close_time"],
        })
    enum_raw = json.dumps({"markets": raw_markets, "cursor": ""}, separators=(",", ":")).encode()
    enum_digest = sha256_bytes(enum_raw)
    enum_path = tmp_path / "raw" / "sha256" / enum_digest[:2] / f"{enum_digest}.json"
    enum_path.parent.mkdir(parents=True, exist_ok=True)
    enum_path.write_bytes(enum_raw)
    terminal = {
        "terminal_status": "accepted_with_empty_candles",
        "series_ticker": "KXHIGHNY",
        "station": "KNYC",
        "event_date": "2024-01-01",
        "event_ticker": event,
        "market_count": 6,
        "total_candles": 0,
        "market_enumeration": {
            "market_count": 6,
            "raw_response_path": str(enum_path),
            "raw_response_sha256": enum_digest,
            "raw_response_bytes": len(enum_raw),
        },
        "markets": stored_markets,
    }
    assert terminal_is_verified(terminal) is True
    terminal["markets"][3]["result"] = "no"
    assert terminal_is_verified(terminal) is False


def test_terminal_resume_rejects_tampered_timestamp_bounds_even_with_valid_raw_hashes(tmp_path):
    event = "HIGHNY-24JAN01"
    start_ts = 1704085200
    end_ts = 1704171540
    raw_markets = []
    stored_markets = []
    for index, suffix in enumerate(("T42", "B42.5", "B44.5", "B46.5", "B48.5", "T49")):
        ticker = f"{event}-{suffix}"
        result = "yes" if index == 3 else "no"
        raw_market = {
            "ticker": ticker,
            "event_ticker": event,
            "strike_type": "between",
            "floor_strike": index,
            "cap_strike": index + 1,
            "result": result,
            "expiration_value": "47.00",
            "status": "finalized",
            "settlement_ts": "2024-01-02T14:00:00Z",
            "open_time": "2023-12-31T15:00:00Z",
            "close_time": "2024-01-02T04:59:00Z",
        }
        raw_markets.append(raw_market)
        raw = json.dumps({"ticker": ticker, "candlesticks": []}, separators=(",", ":")).encode()
        digest = sha256_bytes(raw)
        path = tmp_path / "raw" / "sha256" / digest[:2] / f"{digest}.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(raw)
        stored_markets.append({
            "status": "ok_empty",
            "market_ticker": ticker,
            "candle_count": 0,
            "start_ts": start_ts,
            "end_ts": end_ts,
            "market_close_ts": end_ts,
            "period_interval_minutes": 1,
            "request_params": {"start_ts": start_ts, "end_ts": end_ts, "period_interval": 1},
            "first_end_period_ts": None,
            "last_end_period_ts": None,
            "raw_response_path": str(path),
            "raw_response_sha256": digest,
            "raw_response_bytes": len(raw),
            "strike_type": raw_market["strike_type"],
            "floor_strike": raw_market["floor_strike"],
            "cap_strike": raw_market["cap_strike"],
            "result": raw_market["result"],
            "expiration_value": raw_market["expiration_value"],
            "status_market": raw_market["status"],
            "settlement_ts": raw_market["settlement_ts"],
            "open_time": raw_market["open_time"],
            "close_time": raw_market["close_time"],
        })
    enum_raw = json.dumps({"markets": raw_markets, "cursor": ""}, separators=(",", ":")).encode()
    enum_digest = sha256_bytes(enum_raw)
    enum_path = tmp_path / "raw" / "sha256" / enum_digest[:2] / f"{enum_digest}.json"
    enum_path.parent.mkdir(parents=True, exist_ok=True)
    enum_path.write_bytes(enum_raw)
    terminal = {
        "terminal_status": "accepted_with_empty_candles",
        "series_ticker": "KXHIGHNY",
        "station": "KNYC",
        "event_date": "2024-01-01",
        "event_ticker": event,
        "market_count": 6,
        "total_candles": 0,
        "market_enumeration": {
            "market_count": 6,
            "raw_response_path": str(enum_path),
            "raw_response_sha256": enum_digest,
            "raw_response_bytes": len(enum_raw),
        },
        "markets": stored_markets,
    }
    assert terminal_is_verified(terminal) is True
    terminal["markets"][0]["end_ts"] = end_ts + 3600
    terminal["markets"][0]["request_params"]["end_ts"] = end_ts + 3600
    assert terminal_is_verified(terminal) is False
    terminal["markets"][0]["end_ts"] = end_ts
    terminal["markets"][0]["request_params"]["end_ts"] = end_ts + 3600
    assert terminal_is_verified(terminal) is False
    terminal["markets"][0]["request_params"]["end_ts"] = end_ts
    terminal["markets"][0]["period_interval_minutes"] = 60
    terminal["markets"][0]["request_params"]["period_interval"] = 60
    assert terminal_is_verified(terminal) is False
    terminal["markets"][0]["period_interval_minutes"] = "bad"
    terminal["markets"][0]["request_params"]["period_interval"] = "bad"
    assert terminal_is_verified(terminal) is False


def test_run_backfill_interrupt_has_bounded_submission(monkeypatch, tmp_path):
    import scripts.research.collect_kalshi_pre2026_candles_v1 as module

    rows = [{
        "calendar_status": "event_present",
        "event_date": f"2024-01-{day:02d}",
        "series_ticker": "KXHIGHNY",
        "station": "KNYC",
        "event_ticker": f"HIGHNY-24JAN{day:02d}",
        "event_prefix": "HIGHNY",
    } for day in range(1, 21)]
    monkeypatch.setattr(module, "load_calendar", lambda _: rows)
    monkeypatch.setattr(module, "fetch_historical_cutoff", lambda *a, **k: (date(2026, 7, 14), {"ok": True}))
    monkeypatch.setattr(module, "compact_terminal_index", lambda _: {})

    class _FakeFuture:
        def __init__(self):
            self.cancelled = False

        def cancel(self):
            self.cancelled = True
            return True

    class _FakePool:
        instance = None

        def __init__(self, max_workers):
            self.max_workers = max_workers
            self.submitted = []
            self.shutdown_args = None
            _FakePool.instance = self

        def submit(self, fn, row):
            future = _FakeFuture()
            self.submitted.append((future, row))
            return future

        def shutdown(self, wait=True, cancel_futures=False):
            self.shutdown_args = (wait, cancel_futures)

    monkeypatch.setattr(module.concurrent.futures, "ThreadPoolExecutor", _FakePool)
    monkeypatch.setattr(module.concurrent.futures, "wait", lambda *a, **k: (_ for _ in ()).throw(KeyboardInterrupt()))

    calendar = tmp_path / "calendar.csv"
    calendar.write_text("placeholder\n", encoding="utf-8")
    with pytest.raises(KeyboardInterrupt):
        run_backfill(
            tmp_path,
            calendar,
            pre2026_only=True,
            series_filter=None,
            start_date=date(2024, 1, 1),
            end_date=date(2024, 1, 20),
            rps=1000,
            timeout=1,
            retries=1,
            period_interval=1,
            max_events=None,
            workers=2,
        )
    pool = _FakePool.instance
    assert pool is not None
    assert len(pool.submitted) == 4  # max_inflight = workers * 2
    assert all(future.cancelled for future, _ in pool.submitted)
    assert pool.shutdown_args == (True, True)


@pytest.mark.parametrize("payload", [[], None, {}, {"markets": None}])
def test_malformed_or_ambiguous_market_200_is_not_zero_market_evidence(tmp_path, payload):
    session = _SequenceSession([payload])
    with pytest.raises(ValueError, match="malformed markets payload"):
        fetch_event_markets(
            "HIGHNY-24JAN01",
            date(2024, 1, 1),
            date(2026, 7, 14),
            tmp_path,
            session=session,
            limiter=RateLimiter(1000000),
            timeout=1,
            retries=1,
        )


@pytest.mark.parametrize("payload", [[], None, {}, {"events": None}])
def test_malformed_or_ambiguous_event_200_cannot_truncate_pagination(tmp_path, payload):
    session = _SequenceSession([payload])
    with pytest.raises(ValueError, match="malformed events page"):
        paginate_events(
            "KXHIGHNY",
            tmp_path,
            session=session,
            limiter=RateLimiter(1000000),
            timeout=1,
            retries=1,
        )


def test_missing_close_time_fails_closed_before_network(tmp_path):
    class _MustNotCall:
        def get(self, *args, **kwargs):
            raise AssertionError("network should not be used without market close_time")

    result = collect_market_day(
        "KXHIGHNY",
        "2024-01-01",
        {"ticker": "HIGHNY-24JAN01-B46.5", "event_ticker": "HIGHNY-24JAN01"},
        tmp_path,
        session=_MustNotCall(),
        limiter=RateLimiter(1000000),
        timeout=1,
        retries=1,
        period_interval=1,
        cutoff_date=date(2026, 7, 14),
    )
    assert result["status"] == "metadata_ambiguous_missing_close_time"
    assert result["raw_response_sha256"] is None
