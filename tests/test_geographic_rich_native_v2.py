from __future__ import annotations

import importlib.util
import hashlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
import pytest
from requests.structures import CaseInsensitiveDict


ROOT = Path(__file__).resolve().parent.parent
RESEARCH = ROOT / "scripts/research"
sys.path.insert(0, str(RESEARCH))


def load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


quotes = load_module(
    "collect_geographic_holdout_quotes_v2",
    RESEARCH / "collect_geographic_holdout_quotes_v2.py",
)
noaa = load_module(
    "collect_noaa_native_geographic_v2",
    RESEARCH / "collect_noaa_native_geographic_v2.py",
)
evaluator = load_module(
    "evaluate_geographic_rich_native_holdout_v2",
    RESEARCH / "evaluate_geographic_rich_native_holdout_v2.py",
)


POLICY_PATH = ROOT / "configs/geographic_rich_native_transfer_v2.json"
HTTP_DATE = "Wed, 01 Apr 2026 03:00:00 GMT"


class FakeResponse:
    def __init__(
        self,
        status_code: int,
        headers: dict[str, str],
        content: bytes = b"",
    ):
        self.status_code = status_code
        self.headers = CaseInsensitiveDict(headers)
        self.content = content


class FakeSession:
    def __init__(
        self,
        head_responses: list[FakeResponse],
        get_responses: list[FakeResponse],
    ):
        self.head_responses = list(head_responses)
        self.get_responses = list(get_responses)
        self.calls: list[tuple[str, str, dict[str, str]]] = []

    def head(
        self,
        url: str,
        timeout: int,
        allow_redirects: bool,
    ) -> FakeResponse:
        assert timeout == 60
        assert allow_redirects is True
        self.calls.append(("HEAD", url, {}))
        return self.head_responses.pop(0)

    def get(
        self,
        url: str,
        headers: dict[str, str],
        timeout: int,
    ) -> FakeResponse:
        assert timeout in {60, 90}
        self.calls.append(("GET", url, dict(headers)))
        return self.get_responses.pop(0)


def identity_headers(
    etag: str,
    content_length: int,
    last_modified: str = HTTP_DATE,
) -> dict[str, str]:
    return {
        "ETag": etag,
        "Last-Modified": last_modified,
        "Content-Length": str(content_length),
    }


def certified_session(
    *,
    idx_status: int = 200,
    range_status: int = 206,
    content_range: str = "bytes 2-5/10",
    idx_get_headers: dict[str, str] | None = None,
    range_get_headers: dict[str, str] | None = None,
    recheck_idx_headers: dict[str, str] | None = None,
    recheck_grib_headers: dict[str, str] | None = None,
) -> tuple[FakeSession, bytes, bytes]:
    index_payload = (
        b"1:2:d=2026040100:TMP:2 m above ground:anl:\n"
        b"2:6:d=2026040100:DPT:2 m above ground:anl:\n"
    )
    range_payload = b"abcd"
    idx_headers = identity_headers('"idx-v1"', len(index_payload))
    grib_headers = identity_headers('"grib-v1"', 10)
    range_headers = range_get_headers or {
        "ETag": '"grib-v1"',
        "Last-Modified": HTTP_DATE,
        "Content-Length": str(len(range_payload)),
        "Content-Range": content_range,
    }
    session = FakeSession(
        [
            FakeResponse(200, idx_headers),
            FakeResponse(200, grib_headers),
            FakeResponse(200, recheck_idx_headers or idx_headers),
            FakeResponse(200, recheck_grib_headers or grib_headers),
        ],
        [
            FakeResponse(
                idx_status, idx_get_headers or idx_headers, index_payload
            ),
            FakeResponse(range_status, range_headers, range_payload),
        ],
    )
    return session, index_payload, range_payload


def policy():
    return json.loads(POLICY_PATH.read_text(encoding="utf-8"))


def station(code: str = "KAUS"):
    _, stations = quotes.load_policy(POLICY_PATH)
    return next(item for item in stations if item["station"] == code)


def test_only_coverage_certified_quote_events_enter_analysis():
    candles = pd.DataFrame(
        [
            {"station": "KAUS", "event_date": "2026-04-01", "value": 1},
            {"station": "KAUS", "event_date": "2026-04-02", "value": 2},
        ]
    )
    coverage = pd.DataFrame(
        [
            {
                "station": "KAUS",
                "event_date": "2026-04-01",
                "analysis_eligible": True,
            },
            {
                "station": "KAUS",
                "event_date": "2026-04-02",
                "analysis_eligible": False,
            },
        ]
    )

    filtered = evaluator.coverage_eligible_candles(candles, coverage)

    assert filtered[["station", "event_date", "value"]].to_dict("records") == [
        {"station": "KAUS", "event_date": "2026-04-01", "value": 1}
    ]
    assert filtered["coverage_certified"].eq(True).all()


def test_local_trade_pnl_uses_executable_yes_and_no_asks_with_locked_rounding():
    scored = pd.DataFrame(
        [
            {
                "station": "KAUS",
                "event_date": "2026-04-01",
                "bracket_ticker": "YES",
                "probability": 0.90,
                "yes_bid": 0.39,
                "yes_ask": 0.40,
                "execution_yes_bid": 0.40,
                "execution_yes_ask": 0.41,
                "result_yes": 1.0,
            },
            {
                "station": "KDFW",
                "event_date": "2026-04-01",
                "bracket_ticker": "NO",
                "probability": 0.10,
                "yes_bid": 0.60,
                "yes_ask": 0.61,
                "execution_yes_bid": 0.65,
                "execution_yes_ask": 0.66,
                "result_yes": 0.0,
            },
        ]
    )

    trades = evaluator.trades_for_v2(scored, 0.03, 0.07)
    by_ticker = trades.set_index("bracket_ticker")

    assert by_ticker.loc["YES", "side"] == "yes"
    assert by_ticker.loc["YES", "execution_price"] == 0.41
    assert by_ticker.loc["YES", "execution_cost"] == 0.43
    assert by_ticker.loc["YES", "pnl"] == pytest.approx(0.57)
    assert by_ticker.loc["NO", "side"] == "no"
    assert by_ticker.loc["NO", "execution_price"] == 0.35
    assert by_ticker.loc["NO", "execution_cost"] == 0.37
    assert by_ticker.loc["NO", "pnl"] == pytest.approx(0.63)


def market(
    ticker: str,
    result: str,
    floor: float,
    cap: float,
    actual: float = 70,
):
    return {
        "ticker": ticker,
        "event_ticker": "KXHIGHAUS-26APR01",
        "status": "settled",
        "strike_type": "between",
        "floor_strike": floor,
        "cap_strike": cap,
        "result": result,
        "expiration_value": actual,
        "settlement_ts": "2026-04-02T12:00:00Z",
        "rules_primary": (
            "Measured at Austin-Bergstrom International Airport. "
            "The last trading time is 11:59 PM."
        ),
        "rules_secondary": "",
        # Deliberately unrelated to contractual LTT.
        "close_time": "2026-04-02T06:00:00Z",
    }


def event_record(
    ticker: str,
    result: str,
    floor: float,
    cap: float,
    actual: float = 70,
    quote_status: str = "ok",
):
    times = quotes.contractual_times(
        "2026-04-01", "America/Chicago"
    )
    signal = {"end_period_ts": times["decision_ts"]}
    execution = {"end_period_ts": times["execution_ts"]}
    row = {
        "record_type": quotes.RECORD_TYPE,
        "station": "KAUS",
        "event_date": "2026-04-01",
        "series_ticker": "KXHIGHAUS",
        "event_ticker": "KXHIGHAUS-26APR01",
        "market_ticker": ticker,
        "market_status": "settled",
        "strike_type": "between",
        "floor_strike": floor,
        "cap_strike": cap,
        "result": result,
        "expiration_value": actual,
        "decision_ts": times["decision_ts"],
        "execution_ts": times["execution_ts"],
        "decision_time_utc": times["decision_time_utc"],
        "execution_time_utc": times["execution_time_utc"],
        "schedule_verified": True,
        "settlement_station_verified": True,
        "event_validation_status": "pending",
        "quote_status": quote_status,
        "api_retrieval_certified": True,
        "successful_endpoints": ["/historical/markets/test/candlesticks"],
        "market_record": market(ticker, result, floor, cap, actual),
        "signal_candle": signal if quote_status == "ok" else None,
        "execution_candle": execution if quote_status == "ok" else None,
        "signal_yes_bid": 0.4 if quote_status == "ok" else None,
        "signal_yes_ask": 0.5 if quote_status == "ok" else None,
        "execution_yes_bid": 0.41 if quote_status == "ok" else None,
        "execution_yes_ask": 0.51 if quote_status == "ok" else None,
    }
    return row


def test_contractual_timestamp_ignores_api_close_time():
    values = quotes.contractual_times("2026-04-01", "America/Chicago")
    assert values["contractual_ltt_local"].startswith("2026-04-01T23:59:00-05:00")
    assert values["decision_time_utc"] == "2026-04-01T04:59:00+00:00"
    assert values["execution_ts"] - values["decision_ts"] == 60
    assert values["contractual_ltt_utc"] == "2026-04-02T04:59:00+00:00"


def test_contract_schedule_uses_rules_station_and_event_date():
    ok, errors = quotes.verify_contract_schedule(
        market("A", "yes", 69, 70),
        "2026-04-01",
        station(),
        policy(),
    )
    assert ok
    assert errors == []


def test_contract_schedule_fails_wrong_station_even_with_close_time():
    item = market("A", "yes", 69, 70)
    item["rules_primary"] = (
        "Measured at Chicago O'Hare. The last trading time is 11:59 PM."
    )
    ok, errors = quotes.verify_contract_schedule(
        item, "2026-04-01", station(), policy()
    )
    assert not ok
    assert "rules_do_not_name_configured_settlement_station" in errors


def test_event_requires_exactly_one_yes_and_consistent_expiration():
    records = [
        event_record("LOW", "yes", 69, 70),
        event_record("HIGH", "no", 71, 72),
    ]
    valid, errors, actual = quotes.validate_settled_event(records)
    assert valid
    assert errors == []
    assert actual == 70

    records[1]["result"] = "yes"
    valid, errors, _ = quotes.validate_settled_event(records)
    assert not valid
    assert "event_does_not_have_exactly_one_yes" in errors


def test_event_rejects_result_expiration_disagreement():
    records = [
        event_record("LOW", "no", 69, 70),
        event_record("HIGH", "yes", 71, 72),
    ]
    valid, errors, _ = quotes.validate_settled_event(records)
    assert not valid
    assert any(error.startswith("result_expiration_inconsistent") for error in errors)


def test_event_rejects_mixed_bracket_timestamps():
    records = [
        event_record("LOW", "yes", 69, 70),
        event_record("HIGH", "no", 71, 72),
    ]
    records[1]["execution_ts"] += 60
    valid, errors, _ = quotes.validate_settled_event(records)
    assert not valid
    assert "mixed_bracket_timestamps" in errors


def test_event_requires_settled_market_status():
    records = [
        event_record("LOW", "yes", 69, 70),
        event_record("HIGH", "no", 71, 72),
    ]
    records[0]["market_status"] = "closed"
    valid, errors, _ = quotes.validate_settled_event(records)
    assert not valid
    assert "market_status_not_settled" in errors


def test_canonical_quote_evidence_uses_latest_retrieval_not_best_outcome():
    older = event_record("LOW", "yes", 69, 70)
    newer = event_record(
        "LOW", "yes", 69, 70, quote_status="no_exact_candle_pair"
    )
    for row, retrieved in (
        (older, "2026-07-01T00:00:00Z"),
        (newer, "2026-07-01T01:00:00Z"),
    ):
        row["policy_canonical_sha256"] = "p"
        row["collector_normalized_sha256"] = "c"
        row["retrieved_at_utc"] = retrieved
    older, newer = quotes.finalize_event_records([older, newer])

    canonical = quotes.canonicalize_evidence(
        [older, newer], policy_hash="p", collector_hash="c"
    )

    assert len(canonical) == 1
    assert canonical[0]["quote_status"] == "no_exact_candle_pair"


def test_canonical_quote_evidence_rejects_same_version_conflict():
    first = event_record("LOW", "yes", 69, 70)
    second = event_record("LOW", "yes", 69, 70)
    for row in (first, second):
        row["policy_canonical_sha256"] = "p"
        row["collector_normalized_sha256"] = "c"
        row["retrieved_at_utc"] = "2026-07-01T00:00:00Z"
    second["request_errors"] = [{"endpoint": "x", "error": "changed"}]
    first, second = quotes.finalize_event_records([first, second])

    with pytest.raises(RuntimeError, match="conflicting quote evidence"):
        quotes.canonicalize_evidence(
            [first, second], policy_hash="p", collector_hash="c"
        )


def test_exact_candle_pair_distinguishes_certified_absence_from_api_failure(
    monkeypatch,
):
    monkeypatch.setattr(quotes.v1, "candle_paths", lambda *_: ["/one"])
    monkeypatch.setattr(
        quotes.v1,
        "request_json",
        lambda *_args, **_kwargs: (None, "HTTP 503"),
    )
    failed = quotes.exact_candle_pair_v2(
        object(), "https://example.test", "S", "M", 1000, 1, 1, 0
    )
    assert failed["status"] == "api_retrieval_failed"
    assert failed["successful_endpoints"] == []

    monkeypatch.setattr(
        quotes.v1,
        "request_json",
        lambda *_args, **_kwargs: ({"candlesticks": []}, ""),
    )
    absent = quotes.exact_candle_pair_v2(
        object(), "https://example.test", "S", "M", 1000, 1, 1, 0
    )
    assert absent["status"] == "no_exact_candle_pair"
    assert absent["successful_endpoints"] == ["/one"]


def test_malformed_candle_response_is_not_certified_absence(monkeypatch):
    monkeypatch.setattr(quotes.v1, "candle_paths", lambda *_: ["/one"])
    monkeypatch.setattr(
        quotes.v1,
        "request_json",
        lambda *_args, **_kwargs: ({"candlesticks": "bad"}, ""),
    )
    result = quotes.exact_candle_pair_v2(
        object(), "https://example.test", "S", "M", 1000, 1, 1, 0
    )
    assert result["status"] == "api_retrieval_failed"
    assert result["successful_endpoints"] == []
    assert "not a list" in result["request_errors"][0]["error"]


def test_materialization_requires_complete_event_ladder():
    records = quotes.finalize_event_records(
        [
            event_record("LOW", "yes", 69, 70),
            event_record("HIGH", "no", 71, 72),
        ]
    )
    frame = quotes.materialize_quotes(records)
    assert len(frame) == 2
    assert frame["execution_ts"].sub(frame["decision_ts"]).eq(60).all()

    records[0]["quote_status"] = "no_exact_candle_pair"
    assert quotes.materialize_quotes(records).empty


def test_coverage_separates_hard_validity_from_quote_eligibility():
    records = quotes.finalize_event_records(
        [
            event_record("LOW", "yes", 69, 70, quote_status="ok"),
            event_record(
                "HIGH", "no", 71, 72, quote_status="no_exact_candle_pair"
            ),
        ]
    )
    enumeration = {
        "record_type": quotes.ENUMERATION_TYPE,
        "station": "KAUS",
        "enumeration_verified": True,
        "market_index": [
            {
                "market_ticker": row["market_ticker"],
                "event_date": "2026-04-01",
            }
            for row in records
        ],
    }
    coverage = quotes.build_coverage(
        [
            {
                "station": "KAUS",
                "series_ticker": "KXHIGHAUS",
                "event_date": "2026-04-01",
            }
        ],
        [enumeration, *records],
    )
    assert bool(coverage.iloc[0]["hard_validation_pass"])
    assert not bool(coverage.iloc[0]["analysis_eligible"])
    assert coverage.iloc[0]["status"] == "exact_quotes_incomplete"


def test_dst_local_days_are_physically_complete():
    assert len(noaa.expected_valid_times("2026-03-08", "America/Chicago")) == 23
    assert len(noaa.expected_valid_times("2026-11-01", "America/Chicago")) == 25
    assert len(noaa.expected_valid_times("2026-04-01", "America/Chicago")) == 24


def test_hrrr_candidates_are_only_extended_cycles_and_cover_day():
    jobs = noaa.candidate_cycles(
        "2026-04-01", station(), "hrrr_conus", policy()
    )
    assert len(jobs) == 4
    assert {job.run_time.hour for job in jobs} <= {0, 6, 12, 18}
    for job in jobs:
        leads = [
            int((valid - job.run_time).total_seconds() / 3600)
            for valid in job.valid_times
        ]
        assert min(leads) >= 0
        assert max(leads) < policy()["noaa_forecast_hours"]
        assert len(job.valid_times) == 24


def test_spring_dst_collects_every_causally_capable_extended_cycle():
    jobs = noaa.candidate_cycles(
        "2026-03-08", station(), "hrrr_conus", policy()
    )
    assert len(jobs) == 4
    assert all(len(job.valid_times) == 23 for job in jobs)
    assert all(job.run_time <= noaa.contractual_signal(
        "2026-03-08", station(), policy()
    ) for job in jobs)


def test_gfs_uses_same_causal_cycle_selection_rule():
    hrrr = noaa.candidate_cycles(
        "2026-04-01", station(), "hrrr_conus", policy()
    )
    gfs = noaa.candidate_cycles(
        "2026-04-01", station(), "gfs_025", policy()
    )
    assert [job.run_time for job in hrrr] == [job.run_time for job in gfs]


def test_noaa_weather_history_starts_at_data_start_not_market_launch():
    jobs = noaa.build_jobs(policy(), [station()])
    assert jobs[0].event_date == policy()["data_start"]
    assert jobs[-1].event_date == policy()["holdout_end"]
    assert "2026-01-01" in {job.event_date for job in jobs}


def test_source_availability_must_be_max_of_grib_and_index():
    frame = pd.DataFrame(
        {
            "noaa_grib_last_modified_utc": pd.to_datetime(
                ["2026-03-31T22:00:00Z"], utc=True
            ),
            "noaa_idx_last_modified_utc": pd.to_datetime(
                ["2026-03-31T22:03:00Z"], utc=True
            ),
        }
    )
    observed = frame[
        ["noaa_grib_last_modified_utc", "noaa_idx_last_modified_utc"]
    ].max(axis=1)
    assert observed.iloc[0] == pd.Timestamp("2026-03-31T22:03:00Z")


def test_noaa_slice_persists_strict_identity_certificate():
    session, index_payload, range_payload = certified_session()
    result = noaa.download_slice(
        "hrrr_conus",
        datetime(2026, 4, 1, tzinfo=timezone.utc),
        0,
        session=session,
    )

    assert result["byte_range"] == "2-5"
    assert result["grib_object_length"] == 10
    assert result["idx_object_length"] == len(index_payload)
    assert result["grib_range_content_length"] == len(range_payload)
    assert result["grib_content_range"] == "bytes 2-5/10"
    assert result["grib_range_payload_sha256"] == hashlib.sha256(
        range_payload
    ).hexdigest()
    assert result["idx_full_payload_sha256"] == hashlib.sha256(
        index_payload
    ).hexdigest()
    assert result["grib_etag"] == result["grib_range_etag"]
    assert result["grib_etag"] == result["grib_recheck_etag"]
    assert result["idx_etag"] == result["idx_get_etag"]
    assert result["idx_etag"] == result["idx_recheck_etag"]
    assert result["http_status_grib_head_initial"] == 200
    assert result["http_status_idx_head_initial"] == 200
    assert result["http_status_grib_range_get"] == 206
    assert result["http_status_idx_get"] == 200
    assert result["http_status_grib_head_recheck"] == 200
    assert result["http_status_idx_head_recheck"] == 200
    assert result["initial_access_time"] <= result["recheck_access_time"]
    assert session.calls[2][2]["If-Match"] == '"idx-v1"'
    assert session.calls[3][2]["If-Match"] == '"grib-v1"'
    assert session.calls[3][2]["Range"] == "bytes=2-5"

    certificate_columns = {
        "noaa_initial_access_time_utc",
        "noaa_recheck_access_time_utc",
        "noaa_grib_object_length",
        "noaa_idx_object_length",
        "noaa_grib_range_content_length",
        "noaa_grib_content_range",
        "noaa_grib_range_payload_sha256",
        "noaa_idx_full_payload_sha256",
        "http_status_grib_head_initial",
        "http_status_idx_head_initial",
        "http_status_grib_range_get",
        "http_status_idx_get",
        "http_status_grib_head_recheck",
        "http_status_idx_head_recheck",
    }
    assert certificate_columns <= set(noaa.OUTPUT_COLUMNS)


@pytest.mark.parametrize(
    ("idx_status", "range_status", "message"),
    [
        (412, 206, "index GET was not HTTP 200"),
        (200, 200, "GRIB byte-range request was not HTTP 206"),
    ],
)
def test_noaa_slice_rejects_wrong_get_statuses(
    idx_status: int,
    range_status: int,
    message: str,
):
    session, _, _ = certified_session(
        idx_status=idx_status, range_status=range_status
    )
    with pytest.raises(ValueError, match=message):
        noaa.download_slice(
            "hrrr_conus",
            datetime(2026, 4, 1, tzinfo=timezone.utc),
            0,
            session=session,
        )


def test_noaa_slice_rejects_wrong_content_range():
    session, _, _ = certified_session(content_range="bytes 2-6/10")
    with pytest.raises(ValueError, match="wrong Content-Range"):
        noaa.download_slice(
            "hrrr_conus",
            datetime(2026, 4, 1, tzinfo=timezone.utc),
            0,
            session=session,
        )


def test_noaa_slice_rejects_get_identity_change():
    session, index_payload, _ = certified_session()
    changed = identity_headers('"idx-v2"', len(index_payload))
    session, _, _ = certified_session(idx_get_headers=changed)
    with pytest.raises(ValueError, match="index GET identity changed"):
        noaa.download_slice(
            "hrrr_conus",
            datetime(2026, 4, 1, tzinfo=timezone.utc),
            0,
            session=session,
        )

    changed_range = {
        "ETag": '"grib-v2"',
        "Last-Modified": HTTP_DATE,
        "Content-Length": "4",
        "Content-Range": "bytes 2-5/10",
    }
    session, _, _ = certified_session(range_get_headers=changed_range)
    with pytest.raises(
        ValueError, match="GRIB range GET identity differs"
    ):
        noaa.download_slice(
            "hrrr_conus",
            datetime(2026, 4, 1, tzinfo=timezone.utc),
            0,
            session=session,
        )


@pytest.mark.parametrize(
    ("headers", "message"),
    [
        (
            {
                "Last-Modified": HTTP_DATE,
                "Content-Length": "10",
            },
            "lacks ETag",
        ),
        (
            {
                "ETag": '"grib-v1"',
                "Content-Length": "10",
            },
            "lacks Last-Modified",
        ),
        (
            {
                "ETag": '"grib-v1"',
                "Last-Modified": HTTP_DATE,
                "Content-Length": "0",
            },
            "non-positive Content-Length",
        ),
        (
            {
                "ETag": 'W/"grib-v1"',
                "Last-Modified": HTTP_DATE,
                "Content-Length": "10",
            },
            "weak ETag",
        ),
    ],
)
def test_noaa_identity_requires_complete_positive_head_metadata(
    headers: dict[str, str],
    message: str,
):
    with pytest.raises(ValueError, match=message):
        noaa.response_identity(
            FakeResponse(200, headers), "initial GRIB HEAD", 200
        )


@pytest.mark.parametrize(
    ("changed_headers", "message"),
    [
        (identity_headers('"idx-v2"', 94), "recheck index HEAD identity changed"),
        (identity_headers('"idx-v1"', 95), "recheck index HEAD identity changed"),
    ],
)
def test_noaa_slice_rejects_recheck_index_identity_change(
    changed_headers: dict[str, str],
    message: str,
):
    session, index_payload, _ = certified_session()
    changed_headers["Content-Length"] = str(
        len(index_payload)
        if changed_headers["ETag"] == '"idx-v2"'
        else len(index_payload) + 1
    )
    session, _, _ = certified_session(recheck_idx_headers=changed_headers)
    with pytest.raises(ValueError, match=message):
        noaa.download_slice(
            "hrrr_conus",
            datetime(2026, 4, 1, tzinfo=timezone.utc),
            0,
            session=session,
        )


def test_noaa_slice_rejects_recheck_grib_identity_change():
    session, _, _ = certified_session(
        recheck_grib_headers=identity_headers('"grib-v2"', 10)
    )
    with pytest.raises(ValueError, match="recheck GRIB HEAD identity changed"):
        noaa.download_slice(
            "gfs_025",
            datetime(2026, 4, 1, tzinfo=timezone.utc),
            0,
            session=session,
        )


def test_noaa_slice_requires_one_deterministic_bounded_tmp2m_range():
    duplicate = (
        "1:2:d=x:TMP:2 m above ground:anl:\n"
        "2:4:d=x:TMP:2 m above ground:fcst:\n"
    )
    with pytest.raises(ValueError, match="exactly one"):
        noaa.exact_tmp2m_range(duplicate, 10)
    with pytest.raises(ValueError, match="outside GRIB length"):
        noaa.exact_tmp2m_range(
            "1:11:d=x:TMP:2 m above ground:anl:\n", 10
        )


def test_collect_job_writes_certificate_into_normalized_row_hash(monkeypatch):
    session, _, _ = certified_session()
    certificate = noaa.download_slice(
        "hrrr_conus",
        datetime(2026, 4, 1, tzinfo=timezone.utc),
        0,
        session=session,
    )
    monkeypatch.setattr(
        noaa,
        "download_slice",
        lambda *_args, **_kwargs: dict(certificate),
    )
    monkeypatch.setattr(
        noaa.native,
        "decode_kord_temp_f",
        lambda _payload: (70.25, 30.2, -97.7),
    )
    job = noaa.Job(
        station="KAUS",
        event_date="2026-04-01",
        model_key="hrrr_conus",
        run_time=datetime(2026, 4, 1, tzinfo=timezone.utc),
        valid_times=(datetime(2026, 4, 1, tzinfo=timezone.utc),),
    )
    rows, error = noaa.collect_job(
        job,
        {
            "name": "Austin",
            "lat": 30.2,
            "lon": -97.7,
            "timezone": "America/Chicago",
        },
        workers=1,
        policy_hash="p" * 64,
        collector_hash="c" * 64,
    )
    assert error == ""
    assert len(rows) == 1
    row = rows[0]
    assert set(row) == set(noaa.OUTPUT_COLUMNS)
    assert row["source_schema_version"] == 3
    assert row["noaa_grib_content_range"] == "bytes 2-5/10"
    assert row["noaa_grib_range_payload_sha256"] == certificate[
        "grib_range_payload_sha256"
    ]
    assert row["noaa_idx_full_payload_sha256"] == certificate[
        "idx_full_payload_sha256"
    ]
    assert row["source_record_sha256"] == evaluator.normalized_source_row_hash(
        row
    )


def test_block_inference_returns_block_p_and_positive_interval():
    dates = pd.date_range("2026-04-01", "2026-04-30", freq="D")
    trades = pd.DataFrame(
        {"event_date": dates.strftime("%Y-%m-%d"), "pnl": [1.0] * len(dates)}
    )
    p_value, interval = evaluator.moving_block_inference(
        trades, 5000, 123, "2026-04-01", "2026-04-30", 7
    )
    assert p_value < 0.05
    assert interval[0] > 0
    assert interval[1] >= interval[0]


def test_evaluator_requires_recheck_for_exact_unmodified_noaa_inputs(
    tmp_path: Path,
):
    locked = policy()
    policy_copy = tmp_path / "policy.json"
    policy_copy.write_bytes(POLICY_PATH.read_bytes())
    noaa_dir = tmp_path / "noaa"
    noaa_dir.mkdir()
    snapshot = noaa_dir / "snapshots_kaus.csv"
    snapshot.write_text("station,value\nKAUS,70\n", encoding="utf-8")
    snapshot_sha = quotes.v1.file_sha256(snapshot)
    collector_manifest = {
        "file_hashes_sha256": {snapshot.name: snapshot_sha},
    }
    collector_path = noaa_dir / "manifest.json"
    collector_path.write_text(
        json.dumps(collector_manifest), encoding="utf-8"
    )
    completed = datetime.now(timezone.utc).isoformat()
    recheck_manifest = {
        "schema_version": 1,
        "tool": "recheck_geographic_v2_noaa_sources",
        "complete": True,
        "completed_at_utc": completed,
        "policy": {
            "raw_sha256": quotes.v1.file_sha256(policy_copy),
            "expected_raw_sha256": quotes.v1.file_sha256(policy_copy),
            "normalized_sha256": quotes.v1.normalized_file_sha256(policy_copy),
            "canonical_sha256": quotes.v1.object_sha256(locked),
        },
        "collector_manifest": {
            "sha256": quotes.v1.file_sha256(collector_path),
        },
        "declared_input_files": [
            {
                "name": snapshot.name,
                "claimed_sha256": snapshot_sha,
                "sha256": snapshot_sha,
            }
        ],
        "unique_source_url_count": 1,
        "checked_source_count": 1,
        "sources": [{"url": "https://example.test/a", "status": "match"}],
        "conflicts": [],
        "errors": [],
    }
    recheck_path = noaa_dir / "noaa_source_recheck_manifest.json"
    recheck_path.write_text(json.dumps(recheck_manifest), encoding="utf-8")

    observed = evaluator.verify_noaa_source_recheck(
        locked,
        policy_copy,
        noaa_dir,
        collector_path,
        recheck_path,
    )
    assert observed == quotes.v1.file_sha256(recheck_path)

    snapshot.write_text("station,value\nKAUS,71\n", encoding="utf-8")
    with pytest.raises(RuntimeError, match="post-recheck local mutation"):
        evaluator.verify_noaa_source_recheck(
            locked,
            policy_copy,
            noaa_dir,
            collector_path,
            recheck_path,
        )


def test_missingness_report_stratifies_outcome_and_liquidity():
    coverage = pd.DataFrame(
        {
            "station": ["KAUS"] * 6,
            "analysis_eligible": [True, True, True, False, False, False],
            "expiration_value": [60, 65, 70, 75, 80, 85],
            "event_volume": [1, 2, 3, 10, 20, 30],
            "event_open_interest": [2, 3, 4, 20, 30, 40],
            "min_execution_spread": [0.1, 0.1, 0.2, None, None, None],
        }
    )
    report = evaluator.missingness_report(coverage, {"KAUS"})
    assert {"eligible_summary", "expiration_value_quantile"} <= set(
        report["report_type"]
    )
    assert {"True", "False"} <= set(
        report.loc[
            report["report_type"].eq("eligible_summary"), "stratum"
        ]
    )


def test_policy_marks_replication_not_pristine_confirmation():
    locked = policy()
    assert "after prior exposure" in locked["holdout_class"]
    assert "not pristine independent confirmation" in locked[
        "confirmation_scope"
    ].lower()
    assert locked["minimum_exact_quote_coverage_overall"] == 0.9
    assert locked["minimum_exact_quote_coverage_per_station"] == 0.9


def test_locked_policy_hashes_verify_before_any_data_access():
    locked = policy()
    assert "PENDING_LOCK" not in json.dumps(locked)
    stations = evaluator.verify_policy(locked, POLICY_PATH.resolve())
    assert len(stations) == 20


def test_runner_contains_bundle_generation_sha_and_dependency_pins():
    runner = (
        RESEARCH / "gcp_geographic_rich_native_v2_startup.sh"
    ).read_text(encoding="utf-8")
    for token in (
        "GEO_V2_BUNDLE_GENERATION",
        "GEO_V2_BUNDLE_SHA256",
        "GEO_V2_RUNNER_SHA256",
        "recheck_geographic_v2_noaa_sources.py",
        "--noaa-source-recheck-manifest",
        "numpy==2.2.6",
        "pandas==2.3.3",
        "requests==2.34.2",
        "scikit-learn==1.7.2",
        "cfgrib==0.9.15.1",
    ):
        assert token in runner


def test_quote_collector_never_subtracts_from_close_time():
    source = (
        RESEARCH / "collect_geographic_holdout_quotes_v2.py"
    ).read_text(encoding="utf-8")
    assert "close_ts - 24" not in source
    assert "market close_time minus 24" not in source
    assert "api_close_time_used_for_decision" in source


def test_normalized_noaa_row_hash_is_string_stable():
    row = {column: "" for column in noaa.OUTPUT_COLUMNS}
    row["station"] = "KAUS"
    row["temperature_2m_f"] = "70.25"
    expected = evaluator.normalized_source_row_hash(row)
    normalized = {
        column: "" if row.get(column) is None else str(row.get(column))
        for column in noaa.OUTPUT_COLUMNS
        if column != "source_record_sha256"
    }
    assert expected == quotes.v1.object_sha256(normalized)


def test_contractual_signal_is_timezone_aware():
    signal = noaa.contractual_signal(
        "2026-04-01", station(), policy()
    )
    assert signal.tzinfo == timezone.utc
    assert signal == datetime(2026, 4, 1, 4, 59, tzinfo=timezone.utc)
