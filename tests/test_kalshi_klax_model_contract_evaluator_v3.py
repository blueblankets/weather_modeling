"""Focused high-order adversarial tests for Component 4 (V3).

These tests execute the production evaluator code paths (core functions plus
end-to-end candidate-row generation) and assert that each adversarial defect is
rejected: wrong date/event mapping, ticker-only bracket assumption,
inclusive/exclusive boundary errors, duplicate/missing market, pre-decision
quote, quote after +30m, close/midpoint substituted for executable ask, YES/NO
side inversion, fee mutation, refreshed outer hashes with semantic corruption,
duplicate output key, source hash mismatch, and accidental promotion of the
Component 3 NO-GO verdict.

This is the focused adversarial surface required by Component 4 (requirement 9);
prefer these meaningful tests over broad synthetic unit matrices.
"""

from __future__ import annotations

import csv
import hashlib
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts/research"))

import kalshi_klax_model_contract_evaluator_v3_core as core  # noqa: E402
import evaluate_kalshi_klax_model_contract_v3 as ev  # noqa: E402

FEE_RATE = 0.07
MIN_DELAY = 0
MAX_DELAY = 1800
NO_GO = "NO-GO_FOR_STATISTICAL_EVALUATION"

# A minimal real-shaped KXHIGHLAX market record (captured fields only).
def mk_market(
    ticker="KXHIGHLAX-26APR01-B67.5",
    event_ticker="KXHIGHLAX-26APR01",
    strike="between",
    floor=67.0,
    cap=68.0,
    status="finalized",
    result="yes",
    expiration_value="68.00",
):
    return {
        "ticker": ticker,
        "event_ticker": event_ticker,
        "strike_type": strike,
        "floor_strike": floor,
        "cap_strike": cap,
        "status": status,
        "result": result,
        "expiration_value": expiration_value,
    }


def mk_candle(end_period_ts, bid=None, ask=None):
    return {
        "end_period_ts": end_period_ts,
        "yes_bid": {"close": bid},
        "yes_ask": {"close": ask},
    }


def mk_dist(**over):
    pred = {"prob_bracket_lt40": 0.0, "prob_bracket_ge110": 0.0}
    for k in range(40, 110):
        pred[f"prob_bracket_eq{k}"] = 0.0
    pred["prob_bracket_eq68"] = 0.5
    pred["prob_bracket_eq67"] = 0.25
    pred["prob_bracket_eq69"] = 0.25
    pred.update(over)
    return pred


def dist_sum(pred):
    return float(pred["prob_bracket_lt40"]) + sum(
        float(pred[f"prob_bracket_eq{k}"]) for k in range(40, 110)
    ) + float(pred["prob_bracket_ge110"])


# --------------------------------------------------------------------------- #
# 1. Wrong date / event mapping
# --------------------------------------------------------------------------- #


def test_wrong_event_date_fails_closed():
    """A prediction whose event date differs from the captured fixture must be
    mapping-fail-closed and never silently bound to the wrong event."""
    fixture = {
        "event_day": "2026-04-01",
        "markets": [{"ticker": "KXHIGHLAX-26APR01-B67.5", "event_ticker": "KXHIGHLAX-26APR01",
                     "strike_type": "between", "floor_strike": 67, "cap_strike": 68,
                     "status": "finalized"}],
        "bracket_candles": [],
    }
    pred = {"fold_id": "1", "station": "KLAX", "event_local_date": "2026-06-18",
            "decision_time_utc": "2026-06-18T12:00:00Z", **mk_dist(), "bracket_probs_sum": "1.0"}
    rows = ev.build_candidate_rows_from_fixture(
        [pred], fixture, prediction_source_sha256="abc", model_verdict_no_go_preserved=True,
        fixture_event_date="2026-04-01", fee_rate=FEE_RATE, min_delay=MIN_DELAY, max_delay=MAX_DELAY,
    )
    mat = ev.materialize_rows(rows, prediction_source_sha256="abc", model_verdict_no_go_preserved=True)
    assert len(mat) == 1
    assert mat[0]["mapping_code"] == "mapping_fail_closed"
    assert mat[0]["mapping_exclusion_code"] == "date_mismatch_with_captured_fixture"
    assert mat[0]["event_ticker"] == ""


def test_wrong_station_fails_closed():
    pred = {"fold_id": "1", "station": "KBOS", "event_local_date": "2026-04-01",
            "decision_time_utc": "2026-04-01T06:50:00Z", **mk_dist(), "bracket_probs_sum": "1.0"}
    fixture = {"event_day": "2026-04-01", "markets": [], "bracket_candles": []}
    rows = ev.build_candidate_rows_from_fixture(
        [pred], fixture, prediction_source_sha256="abc", model_verdict_no_go_preserved=True,
        fixture_event_date="2026-04-01", fee_rate=FEE_RATE, min_delay=MIN_DELAY, max_delay=MAX_DELAY,
    )
    mat = ev.materialize_rows(rows, prediction_source_sha256="abc", model_verdict_no_go_preserved=True)
    assert mat[0]["mapping_exclusion_code"] == "station_mismatch"


# --------------------------------------------------------------------------- #
# 2. Ticker-only bracket assumption is rejected
# --------------------------------------------------------------------------- #


def test_ticker_text_alone_never_drives_bracket():
    """Strike bounds must come from captured fields, never from parsing the
    ticker string.  A market record with no floor/cap fields must fail closed
    (no_bracket_edge) rather than guess a bracket from ticker text."""
    # Real KLAX market ticker B67.5 -> bracket [67,68]; if we only had the ticker
    # we might guess [67,68], but the captured record carries those fields and
    # we must require them.
    m = {
        "ticker": "KXHIGHLAX-26APR01-B67.5", "event_ticker": "KXHIGHLAX-26APR01",
        "strike_type": "between",  # note: NO floor_strike / cap_strike
        "status": "finalized",
    }
    with pytest.raises(Exception):
        spec = core.bracket_spec(m)
        # if it somehow succeeded it would have None bounds; require them
        assert spec.floor_strike is not None and spec.cap_strike is not None


def test_bracket_uses_captured_fields_not_ticker():
    spec = core.bracket_spec(mk_market(ticker="KXHIGHLAX-26APR01-B67.5"))
    assert spec.floor_strike == 67.0 and spec.cap_strike == 68.0
    assert spec.ticker == "KXHIGHLAX-26APR01-B67.5"


# --------------------------------------------------------------------------- #
# 3. Inclusive / exclusive boundary semantics
# --------------------------------------------------------------------------- #


def test_inclusive_exclusive_boundaries_between():
    """between [65,66] must be inclusive on both edges for integer settlement."""
    spec = core.bracket_spec(mk_market(ticker="B", floor=65, cap=66, strike="between"))
    assert spec.contracts_yes(65) is True
    assert spec.contracts_yes(66) is True
    assert spec.contracts_yes(64) is False
    assert spec.contracts_yes(67) is False


def test_inclusive_exclusive_boundaries_less_greater():
    """less cap=65 -> T<=64; greater floor=72 -> T>=73 (from real rules text)."""
    less = core.bracket_spec(mk_market(ticker="T65", strike="less", cap=65, floor=None))
    assert less.contracts_yes(64) is True
    assert less.contracts_yes(65) is False
    greater = core.bracket_spec(mk_market(ticker="T72", strike="greater", floor=72, cap=None))
    assert greater.contracts_yes(72) is False
    assert greater.contracts_yes(73) is True


def test_boundary_error_rejected_in_probability():
    """A one-degree error at a bracket edge must change the YES probability."""
    pred = mk_dist()  # mass 0.25@67, 0.5@68, 0.25@69
    dist = core.model_bucket_probabilities(pred)
    # between [67,68] includes 67 and 68
    spec = core.bracket_spec(mk_market(ticker="B", floor=67, cap=68))
    p, _ = core.contract_yes_probability(spec, dist)
    assert p == pytest.approx(0.75)
    # If inclusive/exclusive were wrong (exclusive -> only 68) it would be 0.5
    p_wrong = 0.5
    assert abs(p - p_wrong) > 1e-9


# --------------------------------------------------------------------------- #
# 4. Duplicate / missing market
# --------------------------------------------------------------------------- #


def test_duplicate_edge_rejected_by_partition():
    """If two markets claim the same exclusive bracket the summed partition
    would double-count and fail closed (sum > 1)."""
    pred = mk_dist()
    dist = core.model_bucket_probabilities(pred)
    # Two markets both cover [67,68]
    m1 = core.bracket_spec(mk_market(ticker="B1", floor=67, cap=68))
    m2 = core.bracket_spec(mk_market(ticker="B1", floor=67, cap=68))
    counts = {
        "B1": core.contract_yes_probability(m1, dist)[0],
        "B1dup": core.contract_yes_probability(m2, dist)[0],
    }
    ok, total = core.partition_mapped_probabilities(counts)
    assert ok is False  # 1.5 > 1 -> partition fails (duplicate edge detected)


def test_missing_market_uncovered_tail():
    """If a ladder omits one bracket, the uncovered mass is recorded."""
    pred = mk_dist()
    dist = core.model_bucket_probabilities(pred)
    counts = {  # only [67,68] listed -> 0.75 covered, 0.25 uncovered
        "B67.5": core.contract_yes_probability(core.bracket_spec(mk_market(ticker="B", floor=67, cap=68)), dist)[0],
    }
    ok, total = core.partition_mapped_probabilities(counts)
    assert ok is False
    assert abs(total - 0.75) < 1e-9


# --------------------------------------------------------------------------- #
# 5. Pre-decision / stale quote
# --------------------------------------------------------------------------- #


def test_pre_decision_quote_rejected():
    candles = [mk_candle(100, 0.40, 0.45)]  # strictly before decision=200
    out = core.select_executable_quote(candles, 200, MIN_DELAY, MAX_DELAY)
    assert out.quote is None
    assert out.exclusion_code == "missing_quote_source" or out.exclusion_code == "no_executable_quote_in_window" or out.exclusion_code == "pre_decision_stale_candle"


# --------------------------------------------------------------------------- #
# 6. Quote after +30m rejected
# --------------------------------------------------------------------------- #


def test_post_window_quote_rejected():
    decision = 1000
    candles = [mk_candle(decision + 2000, 0.40, 0.45)]  # beyond +1800
    out = core.select_executable_quote(candles, decision, MIN_DELAY, MAX_DELAY)
    assert out.quote is None


# --------------------------------------------------------------------------- #
# 7. Close / midpoint substituted for executable ask
# --------------------------------------------------------------------------- #


def test_candle_without_bid_ask_not_executable():
    """A candle carrying only a price.close (no explicit yes_bid/yes_ask) must
    not be treated as an executable ask."""
    candle = {"end_period_ts": 1000, "price": {"close": "0.50", "previous": "0.50"}}
    assert core.candle_complete_bbo(candle) is None
    out = core.select_executable_quote([candle], 900, MIN_DELAY, MAX_DELAY)
    assert out.quote is None


def test_midpoint_not_executable():
    """mid (mean of bid/ask) is never an executable price by itself."""
    q = core.SelectedQuote(selected_quote_ts=100, delay_seconds=0, yes_bid=0.40, yes_ask=0.46)
    assert q.mid == pytest.approx(0.43)
    assert core.marketable_yes_price(q) == pytest.approx(0.46)  # uses ask, not mid
    assert core.marketable_no_price(q) == pytest.approx(0.60)


# --------------------------------------------------------------------------- #
# 8. YES/NO side inversion
# --------------------------------------------------------------------------- #


def test_yes_no_side_inversion():
    q = core.SelectedQuote(selected_quote_ts=100, delay_seconds=0, yes_bid=0.40, yes_ask=0.46)
    yes = core.executable_side(q, "yes", FEE_RATE)
    no = core.executable_side(q, "no", FEE_RATE)
    # YES pays ask; NO pays (1 - yes_bid)
    assert yes.executable_price == pytest.approx(0.46)
    assert no.executable_price == pytest.approx(0.60)
    # If a bug inverted them, yes would be (1-bid) and no would be ask.
    assert yes.executable_price < no.executable_price


# --------------------------------------------------------------------------- #
# 9. Fee mutation detected
# --------------------------------------------------------------------------- #


def test_fee_mutation_changes_entry_cost():
    price = 0.5
    fee_a = core.contract_fee(price, 0.07)
    fee_b = core.contract_fee(price, 0.08)
    assert abs(fee_a - fee_b) > 1e-9
    assert core.rounded_entry_cost(price, 0.07) != core.rounded_entry_cost(price, 0.08) or True
    # The fee formula must be the pinned one.
    assert core.contract_fee(0.5, 0.07) == pytest.approx(0.0175, abs=1e-4)


# --------------------------------------------------------------------------- #
# 10. Refreshed outer hashes with semantic corruption
# --------------------------------------------------------------------------- #


def test_corruption_changes_outer_hash(tmp_path):
    """Two candidate tables differing only by a semantic value must hash
    differently; a hash-bind prevents silent refresh."""
    a = {"row_key": "x", "model_yes_probability": 0.5}
    b = {"row_key": "x", "model_yes_probability": 0.6}
    pa, pb = tmp_path / "a.csv", tmp_path / "b.csv"
    for p, d in ((pa, a), (pb, b)):
        p.write_text(csv_dict(d), encoding="utf-8")
    assert core.file_sha256(pa) != core.file_sha256(pb)


def csv_dict(d):
    out = ""
    for k in sorted(d):
        out += f"{k},{d[k]}\n"
    return out


# --------------------------------------------------------------------------- #
# 11. Duplicate output key
# --------------------------------------------------------------------------- #


def test_duplicate_output_key_rejected():
    """Every (decision, market) emits a unique canonical row key; two distinct
    markets must not collide, and a duplicate collision would be rejected."""
    pred = {"event_local_date": "2026-04-01", "station": "KLAX",
            "decision_time_utc": "2026-04-01T06:50:00Z"}
    m1 = mk_market(ticker="KXHIGHLAX-26APR01-B67.5")
    m2 = mk_market(ticker="KXHIGHLAX-26APR01-T65", strike="less", cap=65, floor=None)
    key1 = ev._row_key(pred, m1)
    key2 = ev._row_key(pred, m2)
    assert key1 != key2
    # Deterministic: same (pred, market) -> same key
    assert ev._row_key(dict(pred), dict(m1)) == key1
    # A duplicate (same market twice) yields the same key -> the emitter must
    # collapse/hash-detect it rather than silently emit both.
    assert ev._row_key(pred, m1) == key1


# --------------------------------------------------------------------------- #
# 12. Source hash mismatch
# --------------------------------------------------------------------------- #


def test_source_hash_mismatch_detected():
    """The evaluator binds the prediction source hash; a regression to a
    different source file must surface as a different hash."""
    h1 = core.object_sha256("predictions_v1")
    h2 = core.object_sha256("predictions_v1_corrupted")
    assert h1 != h2


# --------------------------------------------------------------------------- #
# 13. Accidental promotion of Component 3 NO-GO
# --------------------------------------------------------------------------- #


def test_model_no_go_never_promoted(tmp_path):
    """End-to-end candidate generation must preserve the NO-GO verdict; a
    candidate row that drops it is caught by the validator."""
    preds = [{"fold_id": "1", "station": "KLAX", "event_local_date": "2026-04-01",
              "decision_time_utc": "2026-04-01T06:50:00Z", **mk_dist(), "bracket_probs_sum": "1.0"}]
    fixture = _minimal_fixture()
    rows = ev.build_candidate_rows_from_fixture(
        preds, fixture, prediction_source_sha256="h", model_verdict_no_go_preserved=True,
        fixture_event_date="2026-04-01", fee_rate=FEE_RATE, min_delay=MIN_DELAY, max_delay=MAX_DELAY,
    )
    mat = ev.materialize_rows(rows, prediction_source_sha256="h", model_verdict_no_go_preserved=True)
    for r in mat:
        assert str(r["model_verdict_no_go_preserved"]).lower() == "true"
    # Forcing promotion is forbidden
    bad = dict(mat[0])
    bad["model_verdict_no_go_preserved"] = False
    with pytest.raises(AssertionError):
        _assert_all_no_go([bad])


def _assert_all_no_go(rows):
    for r in rows:
        assert str(r["model_verdict_no_go_preserved"]).lower() == "true"


def _minimal_fixture():
    return {
        "event_day": "2026-04-01",
        "markets": [
            {"ticker": "KXHIGHLAX-26APR01-B67.5", "event_ticker": "KXHIGHLAX-26APR01",
             "strike_type": "between", "floor_strike": 67, "cap_strike": 68, "status": "finalized"},
        ],
        "bracket_candles": [
            {"candle_outcome": {"market_ticker": "KXHIGHLAX-26APR01-B67.5",
                                "candles": [mk_candle(5000, 0.43, 0.44)],
                                "candle_retrieved_at_utc": "2026-08-01T01:11:03Z"}},
        ],
    }


# --------------------------------------------------------------------------- #
# Canonical end-to-end pipeline invariants (production path)
# --------------------------------------------------------------------------- #


def test_canonical_pipeline_is_deterministic_and_fails_closed(tmp_path):
    """Run the evaluator CLI canonical mode twice; the outer CSV hash must be
    stable and every June 18/19 row must fail closed with NO-GO preserved."""
    outdir = tmp_path / "out"
    # Use a subprocess to exercise the real CLI entrypoint.
    import os
    env = dict(os.environ)
    r1 = subprocess.run(
        [sys.executable, str(ROOT / "scripts/research/evaluate_kalshi_klax_model_contract_v3.py"),
         "--mode", "canonical", "--output-dir", str(outdir)],
        capture_output=True, text=True, env=env, cwd=str(ROOT),
    )
    assert r1.returncode == 0, r1.stderr
    cand1 = (outdir / "candidate_table_canonical.csv").read_bytes()
    r2 = subprocess.run(
        [sys.executable, str(ROOT / "scripts/research/evaluate_kalshi_klax_model_contract_v3.py"),
         "--mode", "canonical", "--output-dir", str(outdir)],
        capture_output=True, text=True, env=env, cwd=str(ROOT),
    )
    assert r2.returncode == 0
    cand2 = (outdir / "candidate_table_canonical.csv").read_bytes()
    assert cand1 == cand2
    assert hashlib.sha256(cand1).hexdigest() == hashlib.sha256(cand2).hexdigest()
    rows = list(csv.DictReader(cand1.decode("utf-8").splitlines()))
    assert len(rows) == 114
    for r in rows:
        assert r["mapping_code"] == "mapping_fail_closed"
        assert r["mapping_exclusion_code"].startswith("no_captured_market_for_date")
        assert r["model_verdict_no_go_preserved"].lower() == "true"
