import csv
import hashlib
import json

from scripts.research.audit_kalshi_pre2026_recovery_v1 import (
    audit_calendar_source_manifest,
    audit_s3_independent,
    audit_terminals,
    calendar_targets,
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
    }


def test_calendar_source_manifest_hash_verifies_legacy_event_page(tmp_path):
    calendar = tmp_path / "calendar.csv"
    fields = [
        "event_date", "series_ticker", "station", "calendar_status", "event_variant_index",
        "event_variant_count", "event_ticker", "event_prefix", "event_title", "event_sub_title",
        "strike_date", "event_last_updated_ts",
    ]
    row = {
        "event_date": "2024-01-01", "series_ticker": "KXHIGHNY", "station": "KNYC",
        "calendar_status": "event_present", "event_variant_index": "1", "event_variant_count": "1",
        "event_ticker": "HIGHNY-24JAN01", "event_prefix": "HIGHNY", "event_title": "x",
        "event_sub_title": "x", "strike_date": "2024-01-02T04:59:00Z", "event_last_updated_ts": "",
    }
    with calendar.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, lineterminator="\n")
        writer.writeheader()
        writer.writerow(row)
    receipt = _store(tmp_path, {
        "events": [{"event_ticker": "HIGHNY-24JAN01", "series_ticker": "KXHIGHNY"}],
        "cursor": "",
    })
    receipt.update({"series_ticker": "KXHIGHNY", "event_count": 1})
    import scripts.research.audit_kalshi_pre2026_recovery_v1 as audit
    manifest = {
        "calendar_sha256": audit.sha256_file(calendar),
        "source_page_receipts": [receipt],
    }
    (tmp_path / "calendar_source_manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    result = audit_calendar_source_manifest(tmp_path, calendar)
    assert result["pass"] is True
    assert result["legacy_prefix_examples_from_hash_verified_event_pages"] == [{
        "current_series": "KXHIGHNY",
        "legacy_event_prefix": "HIGHNY",
        "example_event_ticker": "HIGHNY-24JAN01",
    }]


def test_independent_terminal_audit_rederives_hash_counts_ladder_and_timestamps(tmp_path):
    event = "HIGHNY-24JAN01"
    markets = []
    stored = []
    for index, suffix in enumerate(("T42", "B42.5", "B44.5", "B46.5", "B48.5", "T49")):
        ticker = f"{event}-{suffix}"
        result = "yes" if index == 3 else "no"
        markets.append({"ticker": ticker, "event_ticker": event, "result": result})
        candle_receipt = _store(tmp_path, {
            "ticker": ticker,
            "candlesticks": [{
                "end_period_ts": 100,
                "yes_bid": {"close": "0.1"},
                "yes_ask": {"close": "0.2"},
                "price": {"close": None},
                "volume": "0.00",
                "open_interest": "0.00",
            }],
        })
        stored.append({
            **candle_receipt,
            "status": "ok",
            "market_ticker": ticker,
            "candle_count": 1,
            "start_ts": 100,
            "end_ts": 100,
            "market_close_ts": 100,
            "first_end_period_ts": 100,
            "last_end_period_ts": 100,
            "result": result,
        })
    enumeration = _store(tmp_path, {"markets": markets, "cursor": ""})
    enumeration["market_count"] = 6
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
    receipt = {"path": str(source), "sha256": digest, "bytes": len(raw)}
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
