import csv
import gzip
import hashlib
import json

from scripts.research.audit_kalshi_pre2026_recovery_v1 import (
    NORMALIZED_COLUMNS,
    EXPECTED_2026_COLUMNS,
    audit_calendar_source_manifest,
    audit_normalized_binding,
    audit_recovery_manifest_binding,
    audit_schema,
    audit_s3_independent,
    audit_t24_overlap,
    audit_terminals,
    calendar_targets,
    expected_normalized_row,
    independent_local_event_day_window,
    load_accepted_2026_reference_audit,
    read_latest_ledger,
)


def _store(root, payload):
    raw = json.dumps(payload, separators=(",", ":")).encode()
    digest = hashlib.sha256(raw).hexdigest()
    path = root / "raw" / "sha256" / digest[:2] / f"{digest}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(raw)
    return {
        "raw_response_path": str(path),
        "raw_response_sha256": digest,
        "raw_response_bytes": len(raw),
        "acquired_at_utc": "2026-09-12T00:00:00Z",
        "http_status": 200,
        "ok": True,
        "error": "",
    }


def test_calendar_source_manifest_hash_verifies_legacy_event_page(tmp_path):
    calendar = tmp_path / "calendar.csv"
    fields = [
        "event_date", "series_ticker", "station", "calendar_status", "event_variant_index",
        "event_variant_count", "event_ticker", "event_prefix", "event_title", "event_sub_title",
        "strike_date", "event_last_updated_ts",
    ]
    specs = [
        ("KXHIGHAUS", "KAUS", "HIGHAUS-24JAN01", "HIGHAUS"),
        ("KXHIGHCHI", "KMDW", "HIGHCHI-24JAN01", "HIGHCHI"),
        ("KXHIGHMIA", "KMIA", "HIGHMIA-24JAN01", "HIGHMIA"),
        ("KXHIGHNY", "KNYC", "HIGHNY-24JAN01", "HIGHNY"),
    ]
    rows = [{
        "event_date": "2024-01-01", "series_ticker": series, "station": station,
        "calendar_status": "event_present", "event_variant_index": "1", "event_variant_count": "1",
        "event_ticker": ticker, "event_prefix": prefix, "event_title": "x",
        "event_sub_title": "x", "strike_date": "2024-01-02T04:59:00Z", "event_last_updated_ts": "",
    } for series, station, ticker, prefix in specs]
    with calendar.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    receipts = []
    for series, _, ticker, _ in specs:
        receipt = _store(tmp_path, {
            "events": [{"event_ticker": ticker, "series_ticker": series}],
            "cursor": "",
        })
        receipt.update({
            "series_ticker": series,
            "event_count": 1,
            "endpoint": "/events",
            "url": "https://external-api.kalshi.com/trade-api/v2/events",
            "request_params": {"series_ticker": series, "status": "settled", "limit": 100},
        })
        receipts.append(receipt)
    import scripts.research.audit_kalshi_pre2026_recovery_v1 as audit
    manifest = {
        "calendar_sha256": audit.sha256_file(calendar),
        "source_page_receipts": receipts,
    }
    (tmp_path / "calendar_source_manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    result = audit_calendar_source_manifest(tmp_path, calendar)
    assert result["pass"] is True
    assert result["required_legacy_prefixes_proven"] is True
    assert result["raw_pre2026_event_targets_reconstructed"] == 4
    assert result["calendar_pre2026_event_targets"] == 4

    receipts[0]["endpoint"] = "/wrong-events"
    manifest["source_page_receipts"] = receipts
    (tmp_path / "calendar_source_manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    bad_route = audit_calendar_source_manifest(tmp_path, calendar)
    assert bad_route["pass"] is False
    assert any("route/request identity" in row["error"] for row in bad_route["failure_sample"])


def test_independent_terminal_audit_rederives_hash_counts_ladder_and_timestamps(tmp_path):
    event = "HIGHNY-24JAN01"
    start_ts = 1704085200
    end_ts = 1704171540
    markets = []
    stored = []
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
        markets.append(raw_market)
        candle_receipt = _store(tmp_path, {
            "ticker": ticker,
            "candlesticks": [{
                "end_period_ts": start_ts,
                "yes_bid": {"close": "0.1"},
                "yes_ask": {"close": "0.2"},
                "price": {"close": None},
                "volume": "0.00",
                "open_interest": "0.00",
            }],
        })
        stored.append({
            **candle_receipt,
            "endpoint": f"/historical/markets/{ticker}/candlesticks",
            "url": f"https://external-api.kalshi.com/trade-api/v2/historical/markets/{ticker}/candlesticks",
            "status": "ok",
            "market_ticker": ticker,
            "candle_count": 1,
            "start_ts": start_ts,
            "end_ts": end_ts,
            "market_close_ts": end_ts,
            "period_interval_minutes": 1,
            "request_params": {"start_ts": start_ts, "end_ts": end_ts, "period_interval": 1},
            "first_end_period_ts": start_ts,
            "last_end_period_ts": start_ts,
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
    enumeration = _store(tmp_path, {"markets": markets, "cursor": ""})
    enumeration.update({
        "market_count": 6,
        "endpoint": "/historical/markets",
        "url": "https://external-api.kalshi.com/trade-api/v2/historical/markets",
        "request_params": {"event_ticker": event, "limit": 1000},
    })
    terminal = {
        "terminal_status": "accepted",
        "series_ticker": "KXHIGHNY",
        "station": "KNYC",
        "event_date": "2024-01-01",
        "event_ticker": event,
        "market_count": 6,
        "market_enumeration": enumeration,
        "markets": stored,
        "total_candles": 6,
    }
    target = [{
        "series_ticker": "KXHIGHNY", "station": "KNYC", "event_date": "2024-01-01", "event_ticker": event,
    }]
    result, _ = audit_terminals(target, {("KXHIGHNY", "2024-01-01", event): terminal}, tmp_path)
    assert result["independently_validated_accepted_events"] == 1
    assert result["candles_checked"] == 6
    assert result["all_raw_hashes_valid"] is True
    assert result["all_metadata_consistent"] is True
    assert result["all_candle_identities_unique"] is True
    assert result["all_candle_timestamps_within_request_and_close"] is True
    assert result["independently_recovered_any_candle_station_dates"] == 1
    assert result["independently_usable_station_dates"] == 1

    # Authentic recovery remains accepted when one contract has a genuine empty
    # stream, but it is no longer counted as a strict six-contract candle surface.
    first_ticker = stored[0]["market_ticker"]
    empty_receipt = _store(tmp_path, {"ticker": first_ticker, "candlesticks": []})
    stored[0].update(empty_receipt)
    stored[0]["status"] = "ok_empty"
    stored[0]["candle_count"] = 0
    stored[0]["first_end_period_ts"] = None
    stored[0]["last_end_period_ts"] = None
    terminal["terminal_status"] = "accepted_with_empty_candles"
    terminal["total_candles"] = 5
    partial, _ = audit_terminals(target, {("KXHIGHNY", "2024-01-01", event): terminal}, tmp_path)
    assert partial["independently_validated_accepted_events"] == 1
    assert partial["independently_recovered_any_candle_station_dates"] == 1
    assert partial["independently_usable_station_dates"] == 0

    stored[0]["endpoint"] = "/historical/markets/WRONG/candlesticks"
    bad_route, _ = audit_terminals(target, {("KXHIGHNY", "2024-01-01", event): terminal}, tmp_path)
    assert bad_route["all_metadata_consistent"] is False
    assert any("candlestick route identity mismatch" in row["error"] for row in bad_route["metadata_failures_sample"])


def test_independent_terminal_audit_rejects_tampered_bounds_even_when_candles_fit_tampered_window(tmp_path):
    event = "HIGHNY-24JAN01"
    start_ts = 1704085200
    end_ts = 1704171540
    markets = []
    stored = []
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
        markets.append(raw_market)
        receipt = _store(tmp_path, {"ticker": ticker, "candlesticks": []})
        stored.append({
            **receipt,
            "endpoint": f"/historical/markets/{ticker}/candlesticks",
            "url": f"https://external-api.kalshi.com/trade-api/v2/historical/markets/{ticker}/candlesticks",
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
    enumeration = _store(tmp_path, {"markets": markets, "cursor": ""})
    enumeration.update({
        "market_count": 6,
        "endpoint": "/historical/markets",
        "url": "https://external-api.kalshi.com/trade-api/v2/historical/markets",
        "request_params": {"event_ticker": event, "limit": 1000},
    })
    terminal = {
        "terminal_status": "accepted_with_empty_candles",
        "series_ticker": "KXHIGHNY",
        "station": "KNYC",
        "event_date": "2024-01-01",
        "event_ticker": event,
        "market_count": 6,
        "market_enumeration": enumeration,
        "markets": stored,
        "total_candles": 0,
    }
    target = [{"series_ticker": "KXHIGHNY", "station": "KNYC", "event_date": "2024-01-01", "event_ticker": event}]
    ok, _ = audit_terminals(target, {("KXHIGHNY", "2024-01-01", event): terminal}, tmp_path)
    assert ok["all_metadata_consistent"] is True
    terminal["markets"][0]["end_ts"] = end_ts + 3600
    terminal["markets"][0]["request_params"]["end_ts"] = end_ts + 3600
    bad, _ = audit_terminals(target, {("KXHIGHNY", "2024-01-01", event): terminal}, tmp_path)
    assert bad["all_metadata_consistent"] is False
    assert any("independently derived" in row["error"] for row in bad["metadata_failures_sample"])

    terminal["markets"][0]["end_ts"] = end_ts
    terminal["markets"][0]["request_params"]["end_ts"] = end_ts + 3600
    bad_request, _ = audit_terminals(target, {("KXHIGHNY", "2024-01-01", event): terminal}, tmp_path)
    assert bad_request["all_metadata_consistent"] is False
    assert any("request_params" in row["error"] for row in bad_request["metadata_failures_sample"])

    terminal["markets"][0]["request_params"]["end_ts"] = end_ts
    terminal["markets"][0]["period_interval_minutes"] = 60
    terminal["markets"][0]["request_params"]["period_interval"] = 60
    bad_interval, _ = audit_terminals(target, {("KXHIGHNY", "2024-01-01", event): terminal}, tmp_path)
    assert bad_interval["all_metadata_consistent"] is False
    assert any("request_params" in row["error"] for row in bad_interval["metadata_failures_sample"])


def test_independent_local_event_day_window_is_dst_aware():
    winter_start, winter_end = independent_local_event_day_window("2024-01-01", "KNYC")
    spring_start, spring_end = independent_local_event_day_window("2024-03-10", "KNYC")
    assert winter_end - winter_start == 23 * 3600 + 59 * 60
    assert spring_end - spring_start == 22 * 3600 + 59 * 60


def test_official_s3_anchor_matches_trade_volume_price_and_open_interest(tmp_path):
    event = "HIGHNY-24JAN01"
    ticker = f"{event}-B46.5"
    candle_receipt = _store(tmp_path, {
        "ticker": ticker,
        "candlesticks": [
            {
                "end_period_ts": 100,
                "price": {"open": "0.99", "high": "0.99", "low": "0.99", "close": "0.99"},
                "volume": "4.00", "open_interest": "4.00",
            },
            {
                "end_period_ts": 160,
                "price": {"open": "0.99", "high": "0.99", "low": "0.99", "close": "0.99"},
                "volume": "5.00", "open_interest": "9.00",
            },
        ],
    })
    terminal = {
        "terminal_status": "accepted",
        "markets": [{**candle_receipt, "market_ticker": ticker}],
    }
    latest = {("KXHIGHNY", "2024-01-01", event): terminal}
    s3_rows = [{
        "date": "2024-01-01", "ticker_name": ticker, "report_ticker": "HIGHNY",
        "open_interest": 9.0, "daily_volume": 9, "block_volume": 0, "high": 99, "low": 99, "status": "closed",
    }]
    raw = json.dumps(s3_rows, separators=(",", ":")).encode()
    digest = hashlib.sha256(raw).hexdigest()
    folder = tmp_path / "independent_sources" / "kalshi_public_docs_s3"
    folder.mkdir(parents=True)
    source = folder / f"{digest}.json"
    source.write_bytes(raw)
    receipt = {
        "path": str(source),
        "sha256": digest,
        "bytes": len(raw),
        "url": "https://kalshi-public-docs.s3.amazonaws.com/reporting/market_data_2024-01-01.json",
        "status_code": 200,
    }
    (folder / "market_data_2024-01-01.receipt.json").write_text(json.dumps(receipt), encoding="utf-8")
    result = audit_s3_independent(tmp_path, latest)
    assert result["pass"] is True
    assert result["recovered"]["sum_volume"] == "9.00"
    assert result["recovered"]["trade_high_cents"] == 99
    assert result["recovered"]["final_open_interest"] == "9.00"


def test_calendar_targets_counts_event_variants_separately_but_station_date_once(tmp_path):
    path = tmp_path / "calendar.csv"
    fields = ["event_date", "series_ticker", "station", "calendar_status", "event_ticker", "event_prefix"]
    rows = [
        {"event_date": "2024-02-28", "series_ticker": "KXHIGHCHI", "station": "KMDW", "calendar_status": "event_present", "event_ticker": "HIGHCHI-24FEB28", "event_prefix": "HIGHCHI"},
        {"event_date": "2024-02-28", "series_ticker": "KXHIGHCHI", "station": "KMDW", "calendar_status": "event_present", "event_ticker": "HIGHCHI-2-24FEB28", "event_prefix": "HIGHCHI"},
    ]
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    targets, info = calendar_targets(path)
    assert len(targets) == 2
    assert info["pre2026_event_targets"] == 2
    assert info["pre2026_event_station_dates"] == 1
    assert info["pre2026_event_calendar_dates"] == 1


def test_schema_audit_proves_normalized_timestamp_is_exact_end_period(tmp_path):
    reference = tmp_path / "reference"
    normalized = tmp_path / "normalized"
    reference.mkdir()
    normalized.mkdir()
    with (reference / "KXHIGHNY_1min_2026.csv").open("w", newline="", encoding="utf-8") as handle:
        csv.writer(handle, lineterminator="\n").writerow(EXPECTED_2026_COLUMNS)
    extra = ["open_interest", "candle_interval_min", "source_type", "source_candle_response_sha256", "source_market_response_sha256", "source_acquired_at_utc"]
    header = EXPECTED_2026_COLUMNS + extra
    row = {key: "" for key in header}
    row["candle_ts_utc"] = "2024-01-01 05:00"
    row["end_period_ts"] = "1704085200"
    with gzip.open(normalized / "KXHIGHNY_1min_pre2026.csv.gz", "wt", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=header, lineterminator="\n")
        writer.writeheader()
        writer.writerow(row)
    result = audit_schema(normalized, reference)
    assert result["pass"] is True
    assert result["normalized_rows_scanned"] == 1
    assert result["normalized_candle_ts_utc_end_period_ts_mismatches"] == 0


def test_normalized_binding_rederives_every_field_from_raw(tmp_path):
    raw_root = tmp_path / "rawroot"
    normalized = tmp_path / "normalized"
    normalized.mkdir()
    event = "HIGHNY-24JAN01"
    enum_markets = []
    receipts = []
    for index, suffix in enumerate(("T42", "B42.5", "B44.5", "B46.5", "B48.5", "T49")):
        ticker = f"{event}-{suffix}"
        market = {
            "ticker": ticker,
            "event_ticker": event,
            "strike_type": "between" if suffix.startswith("B") else ("less" if suffix == "T42" else "greater"),
            "floor_strike": 46 if suffix == "B46.5" else None,
            "cap_strike": 47 if suffix == "B46.5" else None,
            "result": "yes" if index == 3 else "no",
            "expiration_value": "47.00",
            "status": "finalized",
            "settlement_ts": "2024-01-02T14:00:00Z",
            "open_time": "2023-12-31T15:00:00Z",
            "close_time": "2024-01-02T04:59:00Z",
        }
        enum_markets.append(market)
        candle = {
            "end_period_ts": 1704085200 + index * 60,
            "yes_bid": {"open": "0.1000", "high": "0.1200", "low": "0.0900", "close": "0.1100"},
            "yes_ask": {"open": "0.2000", "high": "0.2200", "low": "0.1900", "close": "0.2100"},
            "price": {"open": None, "high": None, "low": None, "close": None},
            "volume": "0.00", "open_interest": str(index) + ".00",
        }
        rec = _store(raw_root, {"ticker": ticker, "candlesticks": [candle]})
        rec.update({
            "market_ticker": ticker,
            "period_interval_minutes": 1,
            "acquired_at_utc": "2026-09-12T00:00:00Z",
        })
        receipts.append((market, rec, candle))
    enum_receipt = _store(raw_root, {"markets": enum_markets, "cursor": ""})
    terminal = {
        "terminal_status": "accepted",
        "series_ticker": "KXHIGHNY", "station": "KNYC", "event_date": "2024-01-01", "event_ticker": event,
        "period_interval_minutes": 1,
        "market_enumeration": enum_receipt,
        "markets": [r for _, r, _ in receipts],
    }
    with gzip.open(normalized / "KXHIGHNY_1min_pre2026.csv.gz", "wt", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=NORMALIZED_COLUMNS, lineterminator="\n")
        writer.writeheader()
        for market, receipt, candle in receipts:
            writer.writerow(expected_normalized_row(terminal, market, receipt, candle, "47.00"))
    latest = {("KXHIGHNY", "2024-01-01", event): terminal}
    result = audit_normalized_binding(normalized, raw_root, latest)
    assert result["pass"] is True
    assert result["expected_rows_from_raw"] == 6
    assert result["actual_rows_consumed"] == 6

    # Corrupt one normalized field while keeping structure/count intact.
    with gzip.open(normalized / "KXHIGHNY_1min_pre2026.csv.gz", "rt", newline="", encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    rows[0]["yes_bid_close"] = "0.9900"
    with gzip.open(normalized / "KXHIGHNY_1min_pre2026.csv.gz", "wt", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=NORMALIZED_COLUMNS, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    bad = audit_normalized_binding(normalized, raw_root, latest)
    assert bad["pass"] is False
    assert bad["field_mismatch_rows"] == 1


def test_latest_ledger_reports_conflicting_duplicate_terminal_keys(tmp_path):
    path = tmp_path / "terminal_ledger.jsonl"
    base = {
        "series_ticker": "KXHIGHNY",
        "event_date": "2024-01-01",
        "event_ticker": "HIGHNY-24JAN01",
        "terminal_status": "accepted",
    }
    changed = {**base, "terminal_status": "accepted_with_empty_candles"}
    path.write_text(
        json.dumps(base, sort_keys=True) + "\n" + json.dumps(base, sort_keys=True) + "\n" + json.dumps(changed, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    _, info = read_latest_ledger(path)
    assert info["duplicate_event_key_records"] == 2
    assert info["exact_duplicate_event_key_records"] == 1
    assert info["conflicting_duplicate_event_key_records"] == 1
    assert len(info["conflicting_duplicate_event_key_sample"]) == 1
    assert info["integrity_pass"] is False


def test_latest_ledger_malformed_line_is_hard_integrity_failure(tmp_path):
    path = tmp_path / "terminal_ledger.jsonl"
    good = {
        "series_ticker": "KXHIGHNY",
        "event_date": "2024-01-01",
        "event_ticker": "HIGHNY-24JAN01",
        "terminal_status": "accepted",
    }
    path.write_text(json.dumps(good) + "\n{not-json\n", encoding="utf-8")
    _, info = read_latest_ledger(path)
    assert info["malformed_or_incomplete_lines_ignored"] == 1
    assert info["conflicting_duplicate_event_key_records"] == 0
    assert info["integrity_pass"] is False


def test_recovery_manifest_binding_reconciles_usable_date_sets(tmp_path):
    coverage = tmp_path / "COVERAGE_BY_STATION_DATE.csv"
    with coverage.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(
            handle,
            fieldnames=["station", "event_date", "usable_recovered_station_date", "strict_synchronized_quote_surface_station_date"],
            lineterminator="\n",
        )
        writer.writeheader()
        writer.writerow({
            "station": "KNYC",
            "event_date": "2024-01-01",
            "usable_recovered_station_date": True,
            "strict_synchronized_quote_surface_station_date": True,
        })
    coverage_hash = hashlib.sha256(coverage.read_bytes()).hexdigest()
    raw_collection = {
        "source": "official_kalshi_public_api",
        "access": "unauthenticated_read_only",
        "calendar_csv": "EXPECTED_MARKET_CALENDAR.csv",
        "calendar_sha256": "calendar-sha",
        "start_date": "2024-01-01",
        "end_date": "2025-12-31",
        "market_cutoff_date": "2026-07-14",
        "pre2026_only": True,
        "period_interval_minutes": 1,
        "target_events": 4099,
        "terminal_complete_events_this_pass": 4099,
        "status_counts_this_pass": {"accepted": 4099},
        "reported_candles_this_pass": 0,
        "run_completed_at_utc": "2026-09-13T00:00:00Z",
        "terminal_ledger_sha256": "ledger-sha",
    }
    raw_collection_path = tmp_path / "RAW_RECOVERY_MANIFEST.json"
    raw_collection_path.write_text(json.dumps(raw_collection, sort_keys=True), encoding="utf-8")
    raw_collection_sha = hashlib.sha256(raw_collection_path.read_bytes()).hexdigest()
    collection_summary = {
        "path": str(raw_collection_path),
        "sha256": raw_collection_sha,
        **{key: raw_collection[key] for key in (
            "source", "access", "calendar_csv", "calendar_sha256", "start_date", "end_date",
            "market_cutoff_date", "pre2026_only", "period_interval_minutes", "target_events",
            "terminal_complete_events_this_pass", "status_counts_this_pass", "reported_candles_this_pass",
            "run_completed_at_utc",
        )},
        "terminal_ledger_sha256_at_collection_end": "ledger-sha",
    }
    manifest_path = tmp_path / "RECOVERY_MANIFEST.json"
    manifest = {
        "normalized_rows": 0,
        "normalized_partitions": [],
        "terminal_ledger_sha256": "ledger-sha",
        "collection_manifest": collection_summary,
        "usable_recovered_station_dates": 1,
        "usable_independent_calendar_dates": 1,
        "strict_synchronized_quote_surface_station_dates": 1,
        "strict_synchronized_quote_surface_calendar_dates": 1,
        "coverage_csv": str(coverage),
        "coverage_csv_sha256": coverage_hash,
    }
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    normalized_binding = {"expected_rows_from_raw": 0, "actual_rows_consumed": 0}
    schema = {"normalized_partitions": []}
    ledger_info = {"sha256": "ledger-sha"}
    terminal_audit = {
        "independently_usable_station_date_keys": ["KNYC|2024-01-01"],
        "independently_usable_calendar_date_values": ["2024-01-01"],
        "independently_synchronized_quote_surface_station_date_keys": ["KNYC|2024-01-01"],
        "independently_synchronized_quote_surface_calendar_date_values": ["2024-01-01"],
        "candles_checked": 0,
    }
    accepted_2026 = {"earliest_event_date": "2026-01-01"}
    result = audit_recovery_manifest_binding(
        manifest, manifest_path, normalized_binding, schema, ledger_info, terminal_audit, tmp_path, "calendar-sha", accepted_2026
    )
    assert result["pass"] is True
    assert result["new_recovered_dates_disjoint_from_accepted_2026"] is True
    manifest["usable_independent_calendar_dates"] = 2
    bad = audit_recovery_manifest_binding(
        manifest, manifest_path, normalized_binding, schema, ledger_info, terminal_audit, tmp_path, "calendar-sha", accepted_2026
    )
    assert bad["pass"] is False

    manifest["usable_independent_calendar_dates"] = 1
    raw_collection["target_events"] = 6
    raw_collection_path.write_text(json.dumps(raw_collection, sort_keys=True), encoding="utf-8")
    bad_scope = audit_recovery_manifest_binding(
        manifest, manifest_path, normalized_binding, schema, ledger_info, terminal_audit, tmp_path, "calendar-sha", accepted_2026
    )
    assert bad_scope["pass"] is False
    assert bad_scope["collection_manifest_hash_matches_normalizer_binding"] is False


def test_t24_overlap_requires_frozen_hash_and_exact_value_match(tmp_path, monkeypatch):
    import scripts.research.audit_kalshi_pre2026_recovery_v1 as audit

    t24 = tmp_path / "t24.csv"
    fields = [
        "event_date", "event_ticker", "bracket_ticker", "t24h_yes_bid", "t24h_yes_ask",
        "t24h_trade_price", "actual_temp", "result", "candle_ts_utc",
    ]
    with t24.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, lineterminator="\n")
        writer.writeheader()
        writer.writerow({
            "event_date": "2025-02-01",
            "event_ticker": "KXHIGHLAX-25FEB01",
            "bracket_ticker": "KXHIGHLAX-25FEB01-T65",
            "t24h_yes_bid": "0.1000",
            "t24h_yes_ask": "0.2000",
            "t24h_trade_price": "0.1500",
            "actual_temp": "67.00",
            "result": "yes",
            "candle_ts_utc": "2025-02-01 08:00",
        })
    ts = 1738396800
    receipt = _store(tmp_path, {
        "ticker": "KXHIGHLAX-25FEB01-T65",
        "candlesticks": [{
            "end_period_ts": ts,
            "yes_bid": {"close": "0.1000"},
            "yes_ask": {"close": "0.2000"},
            "price": {"close": "0.1500"},
        }],
    })
    terminal = {
        "terminal_status": "accepted",
        "markets": [{**receipt, "market_ticker": "KXHIGHLAX-25FEB01-T65", "result": "yes", "expiration_value": "67.00"}],
    }
    latest = {("KXHIGHLAX", "2025-02-01", "KXHIGHLAX-25FEB01"): terminal}
    digest = hashlib.sha256(t24.read_bytes()).hexdigest()
    monkeypatch.setattr(audit, "EXPECTED_T24_SHA256", digest)
    result = audit_t24_overlap(t24, latest, tmp_path)
    assert result["pass"] is True
    monkeypatch.setattr(audit, "EXPECTED_T24_SHA256", "0" * 64)
    bad_hash = audit_t24_overlap(t24, latest, tmp_path)
    assert bad_hash["pass"] is False


def test_t24_60m_trade_close_without_exact_1m_trade_is_diagnostic_not_mismatch(tmp_path, monkeypatch):
    import scripts.research.audit_kalshi_pre2026_recovery_v1 as audit

    t24 = tmp_path / "t24.csv"
    fields = [
        "event_date", "event_ticker", "bracket_ticker", "t24h_yes_bid", "t24h_yes_ask",
        "t24h_trade_price", "actual_temp", "result", "candle_ts_utc",
    ]
    with t24.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, lineterminator="\n")
        writer.writeheader()
        writer.writerow({
            "event_date": "2025-02-01", "event_ticker": "KXHIGHLAX-25FEB01",
            "bracket_ticker": "KXHIGHLAX-25FEB01-T65", "t24h_yes_bid": "0.1000",
            "t24h_yes_ask": "0.2000", "t24h_trade_price": "0.1500", "actual_temp": "67.00",
            "result": "yes", "candle_ts_utc": "2025-02-01 08:00",
        })
    receipt = _store(tmp_path, {
        "ticker": "KXHIGHLAX-25FEB01-T65",
        "candlesticks": [{
            "end_period_ts": 1738396800,
            "yes_bid": {"close": "0.1000"},
            "yes_ask": {"close": "0.2000"},
            "price": {"close": None},
        }],
    })
    latest = {("KXHIGHLAX", "2025-02-01", "KXHIGHLAX-25FEB01"): {
        "terminal_status": "accepted",
        "markets": [{**receipt, "market_ticker": "KXHIGHLAX-25FEB01-T65", "result": "yes", "expiration_value": "67.00"}],
    }}
    monkeypatch.setattr(audit, "EXPECTED_T24_SHA256", hashlib.sha256(t24.read_bytes()).hexdigest())
    result = audit_t24_overlap(t24, latest, tmp_path)
    assert result["pass"] is True
    assert result["trade_close_mismatches"] == 0
    assert result["trade_close_point_comparable_rows"] == 0
    assert result["frozen_60m_trade_close_without_exact_1m_trade"] == 1


def test_accepted_2026_reference_timestamp_sample_is_row_level(tmp_path):
    workspace = tmp_path / "workspace"
    repo_root = workspace / ".worktrees" / "branch"
    repo_root.mkdir(parents=True)
    sibling = workspace / ".worktrees" / "kalshi-calendar-coverage-expansion-v1" / "reports" / "research" / "kalshi_calendar_coverage_expansion_v1"
    sibling.mkdir(parents=True)
    (sibling / "MISSINGNESS_AND_CONFLICTS.json").write_text(json.dumps({
        "raw_rows": 1,
        "station_dates": 1,
        "exact_duplicate_rows": 0,
        "record_conflicts": [],
        "definition_conflicts": [],
        "rows_without_two_sided_close_quote": 0,
    }), encoding="utf-8")
    (sibling / "SOURCE_INVENTORY.json").write_text(json.dumps({
        "coverage": {"earliest_event_date": "2026-01-01", "latest_event_date": "2026-01-01"}
    }), encoding="utf-8")
    reference = tmp_path / "reference"
    reference.mkdir()
    sample = reference / "KXHIGHNY_1min_2026.csv"
    row = {field: "" for field in EXPECTED_2026_COLUMNS}
    row["candle_ts_utc"] = "2026-01-01 05:00"
    row["end_period_ts"] = "1767243600"
    with sample.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=EXPECTED_2026_COLUMNS, lineterminator="\n")
        writer.writeheader()
        writer.writerow(row)
    good = load_accepted_2026_reference_audit(repo_root, reference)
    assert good["timestamp_sample_pass"] is True
    row["candle_ts_utc"] = "2026-01-01 05:01"
    with sample.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=EXPECTED_2026_COLUMNS, lineterminator="\n")
        writer.writeheader()
        writer.writerow(row)
    bad = load_accepted_2026_reference_audit(repo_root, reference)
    assert bad["timestamp_sample_pass"] is False
