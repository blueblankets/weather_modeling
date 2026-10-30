from __future__ import annotations

import gzip
import hashlib
import importlib.util
import json
import sys
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import pytest
import requests


MODULE_PATH = (
    Path(__file__).resolve().parents[1]
    / "scripts"
    / "research"
    / "audit_kalshi_exact_minute_outcomes_v1.py"
)
SPEC = importlib.util.spec_from_file_location("audit_kalshi_exact_minute_outcomes_v1", MODULE_PATH)
assert SPEC and SPEC.loader
audit = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = audit
SPEC.loader.exec_module(audit)


EVENT = "KXHIGHAUS-26APR24"
TICKERS = [f"{EVENT}-B{i}" for i in range(6)]


def configure_small_population(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(audit, "EXPECTED_EXACT_ROWS", 1)
    monkeypatch.setattr(audit, "EXPECTED_STATION_DATES", 1)
    monkeypatch.setattr(audit, "EXPECTED_STATIONS", 1)
    monkeypatch.setattr(audit, "EXPECTED_EVENTS", 1)
    monkeypatch.setattr(audit, "EXPECTED_MARKETS", 6)


def write_source(path: Path) -> str:
    row = {
        "match_type": "exact_minute",
        "station": "KAUS",
        "event_local_date": "2026-04-24",
        "decision_epoch": "1777010100",
        "selected_quote_epochs": "|".join(["1777010100"] * 6),
        "contract_tickers": "|".join(TICKERS),
        "winner_index": "2",
    }
    body = (",".join(row) + "\n" + ",".join(row.values()) + "\n").encode()
    path.write_bytes(gzip.compress(body, mtime=0))
    return hashlib.sha256(path.read_bytes()).hexdigest()


def make_market_records() -> dict[str, dict[str, object]]:
    return {
        ticker: {
            "ticker": ticker,
            "event_ticker": EVENT,
            "status": "finalized",
            "result": "yes" if index == 2 else "no",
            "settlement_ts": "2026-04-25T12:00:00Z",
            "settlement_value_dollars": "1.00" if index == 2 else "0.00",
            "rules_primary": "Official NWS daily climate report",
            "rules_secondary": "Use the listed station and local date",
            "is_provisional": False,
        }
        for index, ticker in enumerate(TICKERS)
    }


class FakeResponse:
    def __init__(self, url: str, payload: dict[str, object], status_code: int = 200):
        self.url = url
        self.status_code = status_code
        self.content = json.dumps(payload, separators=(",", ":")).encode()
        self.text = self.content.decode()
        self.headers: dict[str, str] = {}


class FakeSession:
    def __init__(self, markets: dict[str, dict[str, object]], event: dict[str, object]):
        self.headers: dict[str, str] = {}
        self.markets = markets
        self.event = event
        self.calls: list[str] = []

    def __enter__(self):
        return self

    def __exit__(self, *_exc):
        return False

    def get(self, url: str, timeout=None):
        self.calls.append(url)
        parsed = urlparse(url)
        requested = parse_qs(parsed.query)["tickers"][0].split(",")
        if parsed.path.endswith("/historical/markets"):
            return FakeResponse(url, {"markets": [self.markets[ticker] for ticker in requested]})
        return FakeResponse(url, {"events": [self.event for _ in requested]})


def test_source_plan_rejects_quote_epoch_mismatch(monkeypatch: pytest.MonkeyPatch):
    configure_small_population(monkeypatch)
    row = {
        "match_type": "exact_minute",
        "station": "KAUS",
        "event_local_date": "2026-04-24",
        "decision_epoch": "1777010100",
        "selected_quote_epochs": "|".join(["1777010101"] * 6),
        "contract_tickers": "|".join(TICKERS),
        "winner_index": "2",
    }
    with pytest.raises(audit.CaptureError, match="quote epochs"):
        audit.source_plan_from_rows([row])


def test_request_retry_does_not_reuse_previous_http_status(monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    monkeypatch.setattr(audit.time, "sleep", lambda _delay: None)

    class FailingSession:
        def __init__(self):
            self.calls = 0

        def get(self, url: str, timeout=None):
            self.calls += 1
            if self.calls == 1:
                return FakeResponse(url, {}, status_code=503)
            raise requests.Timeout("connection timed out")

    receipt_path = tmp_path / "request_receipts.jsonl"
    with pytest.raises(audit.CaptureError, match="timed out"):
        audit.request_batch(
            session=FailingSession(), output_dir=tmp_path, receipt_path=receipt_path,
            pass_id=1, kind="markets", batch_index=1, requested=[TICKERS[0]],
            plan={"market_to_event": {TICKERS[0]: EVENT}}, interval=1.0, retry_limit=2,
            last_request_started=[None],
        )
    failures = audit.read_jsonl(receipt_path)
    assert [row["http_status"] for row in failures] == [503, None]
    assert [row["status"] for row in failures] == ["retryable_failure"] * 2


def test_successful_requests_are_paced_at_the_configured_interval(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
):
    clock = [0.0]
    starts: list[float] = []

    def fake_sleep(seconds: float) -> None:
        clock[0] += seconds

    class TimedSession:
        def get(self, url: str, timeout=None):
            starts.append(clock[0])
            clock[0] += 0.05
            ticker = TICKERS[len(starts) - 1]
            record = {"ticker": ticker, "event_ticker": EVENT}
            return FakeResponse(url, {"markets": [record]})

    monkeypatch.setattr(audit.time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(audit.time, "sleep", fake_sleep)
    last_request_started: list[float | None] = [None]
    receipt_path = tmp_path / "request_receipts.jsonl"
    for index, ticker in enumerate(TICKERS[:2], start=1):
        audit.request_batch(
            session=TimedSession(), output_dir=tmp_path, receipt_path=receipt_path,
            pass_id=1, kind="markets", batch_index=index, requested=[ticker],
            plan={"market_to_event": {ticker: EVENT}}, interval=1.0, retry_limit=1,
            last_request_started=last_request_started,
        )
    assert starts == pytest.approx([0.0, 1.0])


def test_collect_verifies_realistic_response_and_resumes_from_receipts(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
):
    configure_small_population(monkeypatch)
    monkeypatch.setattr(audit.time, "sleep", lambda _delay: None)
    source_path = tmp_path / "frozen.csv.gz"
    monkeypatch.setattr(audit, "EXPECTED_SOURCE_SHA256", write_source(source_path))
    output_dir = tmp_path / "capture"
    markets = make_market_records()
    event = {
        "event_ticker": EVENT,
        "series_ticker": "KXHIGHAUS",
        "title": "Austin high temperature",
        "settlement_sources": [{"name": "NWS Climatological Report Austin", "url": "https://weather.gov"}],
        "last_updated_ts": "2026-04-25T12:00:00Z",
    }
    sessions: list[FakeSession] = []

    def new_session():
        session = FakeSession(markets, event)
        sessions.append(session)
        return session

    monkeypatch.setattr(audit.requests, "Session", new_session)
    result = audit.collect(
        source_path=source_path, output_dir=output_dir, batch_size=50,
        request_interval_seconds=1.0, retry_limit=2,
    )

    assert result["source_record_capture_status"] == "PARTIAL"
    assert result["source_gate_conditions"]["all_current_market_records_stable_across_two_reads"]
    assert not result["source_gate_conditions"]["historical_rule_version_bound_to_quote_time"]
    assert not result["source_gate_conditions"]["exchange_adjudication_receipt_identity_available"]
    assert result["frozen_label_vs_exchange_outcome_mismatch_count"] == 0
    assert result["market_identity_ledger_row_count"] == 6
    assert len(sessions[0].calls) == 4  # Events and markets, each read twice.
    identity_rows = [json.loads(line) for line in (output_dir / "market_identity_ledger.jsonl").read_text().splitlines()]
    assert len(identity_rows) == 6
    assert all("yes_bid" not in row and "yes_ask" not in row for row in identity_rows)
    assert all(row["is_provisional_present"] for row in identity_rows)
    assert identity_rows[2]["label_exchange_result_match"] is True

    resumed = audit.collect(
        source_path=source_path, output_dir=output_dir, batch_size=50,
        request_interval_seconds=1.0, retry_limit=2, resume=True,
    )
    assert resumed == result
    assert len(sessions) == 2
    assert sessions[1].calls == []


def test_atomic_write_replaces_target_without_leaving_temporary_files(tmp_path: Path):
    target = tmp_path / "nested" / "ledger.json"
    audit.atomic_write(target, b"first")
    audit.atomic_write(target, b"second")
    assert target.read_bytes() == b"second"
    assert list(target.parent.iterdir()) == [target]

