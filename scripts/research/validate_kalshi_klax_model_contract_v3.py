"""Component 4 independent validator (V3) -- does NOT import evaluator code.

This standalone validator re-derives the Component 4 evaluation from the raw
captured payloads and the input contract WITHOUT importing any function from
``kalshi_klax_model_contract_evaluator_v3_core`` or the evaluator CLI.  The
arithmetic here is an independent implementation of the same semantics so the
evaluator's outputs can be audited rather than trusted by construction.

For the canonical run it re-derives, per prediction row, whether a real
captured KLAX market payload exists for the row's (station, event_local_date)
from the captured coverage inventory, and requires every row to fail closed
with ``no_captured_market_for_date`` for the Component 3 held-out dates
(2026-06-18/19).  For the fixture run it re-derives, per (decision, contract)
pair, the mapping, contract YES probability under exact inclusive/exclusive
bounds, partition verification, causal quote-window selection, executable
YES/NO side + fee, EV diagnostics, candidate row key, and the preserved model
NO-GO verdict, then compares against the evaluator's candidate table.

The validator intentionally re-implements (not re-imports) the following, using
only Python stdlib:
  * event-date / contract / bracket mapping
  * model probability aggregation to per-contract YES probability
  * causal quote-window selection (first valid BBO in [decision, decision+1800])
  * YES/NO side conversion and 0.07 fee schedule
  * gross / net EV diagnostics
  * candidate row keys, exclusions, and outer artifact hashes
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
from datetime import date, datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent.parent

CANONICAL = "canonical"
FIXTURE = "fixture"
FEE_RATE = 0.07
MIN_DELAY = 0
MAX_DELAY = 1800
MODEL_NO_GO = "NO-GO_FOR_STATISTICAL_EVALUATION"

ACC_STATUSES = {"finalized", "settled"}


# --------------------------------------------------------------------------- #
# Independent hashing helpers
# --------------------------------------------------------------------------- #


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _canonical_sha(value) -> str:
    s = json.dumps(value, ensure_ascii=True, separators=(",", ":"), sort_keys=True)
    return _sha256_bytes(s.encode("utf-8"))


def _file_sha(path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


# --------------------------------------------------------------------------- #
# Independent clock / bracket / mapping
# --------------------------------------------------------------------------- #


def _canonical_ltt_utc_epoch(event_day: str) -> int:
    """Independent 11:59 PM ET clock on the event date."""
    d = date.fromisoformat(event_day)
    local = datetime.combine(d, datetime.min.time(), tzinfo=ZoneInfo("America/New_York"))
    ltt = local.replace(hour=23, minute=59, second=0, microsecond=0)
    return int(ltt.astimezone(timezone.utc).timestamp())


def _decision_ts_from_iso(iso: str) -> int:
    norm = iso.replace("Z", "+00:00") if iso.endswith("Z") else iso
    dt = datetime.fromisoformat(norm)
    ts = dt.timestamp()
    if not ts.is_integer():
        raise ValueError("non-integer decision timestamp")
    return int(ts)


def _event_date_from_ticker(event_ticker: str) -> str:
    tail = (event_ticker or "").split("-")[-1]
    try:
        return datetime.strptime(tail, "%y%b%d").date().isoformat()
    except (ValueError, IndexError):
        return ""


def _bracket(market: dict) -> tuple[str, float | None, float | None]:
    return (
        str(market.get("strike_type") or "").lower(),
        None if market.get("floor_strike") is None else float(market["floor_strike"]),
        None if market.get("cap_strike") is None else float(market["cap_strike"]),
    )


def _contract_yes(actual: float, strike: str, floor, cap) -> bool:
    if strike == "between":
        return floor <= actual <= cap
    if strike in {"greater", "floor"}:
        return actual > floor
    if strike in {"less", "cap"}:
        return actual < cap
    if strike == "range":
        return actual >= floor
    raise ValueError(f"strike {strike}")


# --------------------------------------------------------------------------- #
# Independent probability aggregation
# --------------------------------------------------------------------------- #


def _bracket_sum(pred: dict, lo: int, hi: int) -> float:
    total = 0.0
    for k in range(lo, hi + 1):
        total += float(pred.get(f"prob_bracket_eq{k}", 0.0))
    return total


def _contract_yes_prob(pred: dict, market: dict) -> float:
    strike, floor, cap = _bracket(market)
    below = float(pred.get("prob_bracket_lt40", 0.0))
    above = float(pred.get("prob_bracket_ge110", 0.0))
    if strike == "between":
        lo_i = int(math.floor(floor)) if floor is not None else None
        hi_i = int(math.ceil(cap)) if cap is not None else None
        lo_i = lo_i if lo_i is not None else 40
        hi_i = hi_i if hi_i is not None else 109
        p = _bracket_sum(pred, lo_i, hi_i)
    elif strike in {"greater", "floor"}:
        f = floor if floor is not None else -(10 ** 9)
        lo_i = int(math.ceil(f + 1.0))
        p = _bracket_sum(pred, lo_i, 109) + above
    elif strike in {"less", "cap"}:
        c = cap if cap is not None else 10 ** 9
        hi_i = int(math.ceil(c - 1.0))
        p = below + _bracket_sum(pred, 40, hi_i)
    elif strike == "range":
        f = floor if floor is not None else -(10 ** 9)
        lo_i = int(math.ceil(f))
        p = _bracket_sum(pred, lo_i, 109) + above
    else:
        raise ValueError(f"strike {strike}")
    p = min(1.0, max(0.0, p))
    return p


def _model_total(pred: dict) -> float:
    return float(pred.get("prob_bracket_lt40", 0.0)) + _bracket_sum(pred, 40, 109) + float(
        pred.get("prob_bracket_ge110", 0.0)
    )


# --------------------------------------------------------------------------- #
# Independent quote-window selection
# --------------------------------------------------------------------------- #


def _quote_open_high_low(candle: dict) -> tuple[float | None, float | None, float | None]:
    try:
        end = int(candle["end_period_ts"])
    except (KeyError, TypeError, ValueError):
        return None, None, None
    yb = candle.get("yes_bid")
    ya = candle.get("yes_ask")
    bid = float(yb.get("close")) if isinstance(yb, dict) and yb.get("close") is not None else None
    ask = float(ya.get("close")) if isinstance(ya, dict) and ya.get("close") is not None else None
    return end, bid, ask


def _select_quote(candles: list, decision_ts: int, min_delay: int, max_delay: int):
    """First conflict-free complete BBO in [decision+min, decision+max]."""
    low = decision_ts + min_delay
    high = decision_ts + max_delay
    best: dict[int, tuple[float, float]] = {}
    for candle in candles:
        end, bid, ask = _quote_open_high_low(candle)
        if end is None:
            continue
        if end in best:
            continue
        if not (low <= end <= high):
            continue
        if bid is None or ask is None:
            continue
        if not (0.0 <= bid <= ask <= 1.0):
            continue
        # conflict check
        same = [c for c in candles if _quote_open_high_low(c)[0] == end]
        if len(same) > 1 and len({_canonical_sha(c) for c in same}) > 1:
            continue
        best[end] = (bid, ask)
    if not best:
        return None
    ts = min(best)
    bid, ask = best[ts]
    return {"selected_quote_ts": ts, "delay_seconds": ts - decision_ts, "yes_bid": bid, "yes_ask": ask}


# --------------------------------------------------------------------------- #
# Independent fees / EV
# --------------------------------------------------------------------------- #


def _ceil_to(value: float, decimals: int) -> float:
    scale = 10 ** decimals
    return math.ceil(value * scale - 1e-12) / scale


def _fee(price: float) -> float:
    return _ceil_to(FEE_RATE * price * (1.0 - price), 4)


def _taker_side(quote: dict, side: str) -> dict:
    if side == "yes":
        price = quote["yes_ask"]
    elif side == "no":
        price = round(1.0 - quote["yes_bid"], 10)
    else:
        raise ValueError(side)
    fee = _fee(price)
    return {"side": side, "price": price, "fee": fee, "entry": _ceil_to(price + fee, 2)}


def _ev(p: float, side: str, price: float, fee: float) -> dict:
    gross = p if side == "yes" else 1.0 - p
    net = gross - price - fee
    return {"gross_ev": round(gross, 12), "net_ev": round(net, 12)}


def _row_key(pred: dict, market_ticker: str) -> str:
    return f"{pred.get('event_local_date')}|{pred.get('station')}|{pred.get('decision_time_utc')}|{market_ticker}"


# --------------------------------------------------------------------------- #
# Load helpers
# --------------------------------------------------------------------------- #


def _load_predictions(path) -> list[dict]:
    rows = []
    with open(path, encoding="utf-8", newline="") as fh:
        for r in csv.DictReader(fh):
            rows.append(dict(r))
    return rows


def _load_coverage(path) -> dict[str, str]:
    out = {}
    with open(path, encoding="utf-8", newline="") as fh:
        for r in csv.DictReader(fh):
            if r.get("station") == "KLAX" and r.get("series_ticker") == "KXHIGHLAX":
                out[(r.get("event_date") or "").strip()] = (r.get("status") or "").strip()
    return out


def _load_fixture_markets(path):
    data = json.loads(Path(path).read_bytes())
    markets = []
    for m in data.get("markets", []):
        mm = m.get("market") if isinstance(m, dict) and "market" in m else m
        markets.append(mm)
    candles = {}
    for bc in data.get("bracket_candles", []):
        co = bc.get("candle_outcome") or {}
        tk = (co.get("market_ticker") or "").upper()
        candles[tk] = [c for c in co.get("candles", []) if isinstance(c, dict)]
    return data, markets, candles


def _load_candidates(path) -> list[dict]:
    with open(path, encoding="utf-8", newline="") as fh:
        return list(csv.DictReader(fh))


# --------------------------------------------------------------------------- #
# Canonical-mode independent recompute
# --------------------------------------------------------------------------- #


def _recompute_canonical(preds, coverage) -> dict:
    """Every Component 3 prediction row must fail closed on mapping."""
    rows = []
    for pred in preds:
        status = coverage.get((pred.get("event_local_date") or "").strip())
        expected = "no_captured_market_for_date" if status is None else f"no_captured_market_for_date:{status}"
        rows.append(
            {
                "row_key": _row_key(pred, "(no_market)"),
                "expected_exclusion": expected,
                "expected_df": _model_total(pred),
            }
        )
    return rows


# --------------------------------------------------------------------------- #
# Fixture-mode independent recompute
# --------------------------------------------------------------------------- #


def _recompute_fixture(preds, fixture_data, markets, candles, fixture_event_date) -> dict:
    expected_rows = {}
    for pred in preds:
        if (pred.get("event_local_date") or "") != fixture_event_date:
            continue
        if abs(_model_total(pred) - 1.0) > 1e-6:
            continue
        decision_ts = _decision_ts_from_iso(pred["decision_time_utc"])
        counts = {}
        for m in markets:
            ticker = m.get("ticker") or m.get("market_ticker")
            if not ticker:
                continue
            status = (m.get("status") or "").lower()
            strike, floor, cap = _bracket(m)
            key = _row_key(pred, ticker)
            if status not in ACC_STATUSES or strike not in {"between", "greater", "less", "floor", "cap", "range"}:
                expected_rows[key] = {"excluded": True, "exclusion": "mapping_excluded"}
                continue
            counts[ticker] = _contract_yes_prob(pred, m)
        partition_sum = sum(counts.values())
        partition_ok = abs(partition_sum - 1.0) <= 1e-9
        for m in markets:
            ticker = m.get("ticker") or m.get("market_ticker")
            if not ticker:
                continue
            key = _row_key(pred, ticker)
            if key in expected_rows:
                continue
            p_yes = counts[ticker]
            quote = _select_quote(candles.get(ticker.upper(), []), decision_ts, MIN_DELAY, MAX_DELAY)
            rec = {"excluded": bool(quote is None), "p_yes": p_yes,
                   "partition_ok": partition_ok, "partition_sum": partition_sum}
            if quote is not None:
                yes = _taker_side(quote, "yes")
                no = _taker_side(quote, "no")
                yes_ev = _ev(p_yes, "yes", yes["price"], yes["fee"])
                no_ev = _ev(p_yes, "no", no["price"], no["fee"])
                chosen = no if no_ev["net_ev"] > yes_ev["net_ev"] else yes
                ev = no_ev if no_ev["net_ev"] > yes_ev["net_ev"] else yes_ev
                rec.update(
                    {
                        "quote_ts": quote["selected_quote_ts"],
                        "delay_seconds": quote["delay_seconds"],
                        "yes_bid": quote["yes_bid"],
                        "yes_ask": quote["yes_ask"],
                        "side": chosen["side"],
                        "price": chosen["price"],
                        "fee": chosen["fee"],
                        "entry": chosen["entry"],
                        "gross_ev": ev["gross_ev"],
                        "net_ev": ev["net_ev"],
                    }
                )
            expected_rows[key] = rec
    return expected_rows


# --------------------------------------------------------------------------- #
# Comparison
# --------------------------------------------------------------------------- #


def _float_eq(a, b, tol=1e-9) -> bool:
    if a is None or b is None:
        return a is None and b is None
    try:
        return abs(float(a) - float(b)) <= tol
    except (TypeError, ValueError):
        return str(a) == str(b)


def _compare_canonical(rows, expected) -> list[str]:
    errors = []
    if len(rows) != len(expected):
        errors.append(f"row count mismatch: {len(rows)} != {len(expected)}")
    by_key = {r.get("row_key"): r for r in rows}
    for e in expected:
        r = by_key.get(e["row_key"])
        if r is None:
            errors.append(f"missing row_key {e['row_key']}")
            continue
        if r.get("mapping_code") != "mapping_fail_closed":
            errors.append(f"{e['row_key']}: mapping_code {r.get('mapping_code')} != mapping_fail_closed")
        if r.get("mapping_exclusion_code") != e["expected_exclusion"]:
            errors.append(f"{e['row_key']}: exclusion {r.get('mapping_exclusion_code')} != {e['expected_exclusion']}")
        if not str(r.get("model_verdict_no_go_preserved")).lower() == "true":
            errors.append(f"{e['row_key']}: model NO-GO not preserved")
        for bad in ("pnl", "settlement_sample_fit", "profitability"):
            if bad in {k.lower() for k in r}:
                errors.append(f"{e['row_key']}: forbidden field {bad}")
    return errors


def _compare_fixture(rows, expected, fixture_event_date) -> list[str]:
    errors = []
    by_key = {r.get("row_key"): r for r in rows}
    if str(rows[0].get("event_local_date")) != fixture_event_date:
        errors.append("fixture mode event_local_date mismatch")
    for key, e in expected.items():
        r = by_key.get(key)
        if r is None:
            errors.append(f"missing row_key {key}")
            continue
        if e["excluded"]:
            if str(r.get("mapping_code")) == "mapping_fail_closed":
                continue
            if not str(r.get("quote_exclusion_code") or ""):
                errors.append(f"{key}: expected quote exclusion but selected")
            continue
        # mapped & selected
        if str(r.get("mapping_code")) not in {"mapped_ok", "mapped_but_partition_failed"}:
            errors.append(f"{key}: mapping_code {r.get('mapping_code')}")
        if not _float_eq(r.get("model_yes_probability"), e["p_yes"]):
            errors.append(f"{key}: P_yes {r.get('model_yes_probability')} != {e['p_yes']}")
        if not _float_eq(r.get("partition_sum_represented"), e["partition_sum"]):
            errors.append(f"{key}: partition_sum {r.get('partition_sum_represented')} != {e['partition_sum']}")
        if bool(r.get("mapping_code") == "mapped_ok") != e["partition_ok"]:
            errors.append(f"{key}: partition_ok flag mismatch")
        if r.get("quote_exclusion_code"):
            errors.append(f"{key}: unexpected quote exclusion {r.get('quote_exclusion_code')}")
        if not _float_eq(r.get("yes_bid"), e["yes_bid"]) or not _float_eq(r.get("yes_ask"), e["yes_ask"]):
            errors.append(f"{key}: BBO {r.get('yes_bid')}/{r.get('yes_ask')} != {e['yes_bid']}/{e['yes_ask']}")
        if not _float_eq(r.get("delay_seconds"), e["delay_seconds"]):
            errors.append(f"{key}: delay {r.get('delay_seconds')} != {e['delay_seconds']}")
        if str(r.get("recommended_side")) != e["side"]:
            errors.append(f"{key}: side {r.get('recommended_side')} != {e['side']}")
        if not _float_eq(r.get("executable_price"), e["price"]):
            errors.append(f"{key}: price {r.get('executable_price')} != {e['price']}")
        if not _float_eq(r.get("trade_fee"), e["fee"], 1e-6):
            errors.append(f"{key}: fee {r.get('trade_fee')} != {e['fee']}")
        if not _float_eq(r.get("gross_ev"), e["gross_ev"]):
            errors.append(f"{key}: gross_ev {r.get('gross_ev')} != {e['gross_ev']}")
        if not _float_eq(r.get("net_ev"), e["net_ev"]):
            errors.append(f"{key}: net_ev {r.get('net_ev')} != {e['net_ev']}")
        # NO-GO preserved
        if not str(r.get("model_verdict_no_go_preserved")).lower() == "true":
            errors.append(f"{key}: model NO-GO not preserved")
        for bad in ("pnl", "settlement_sample_fit", "profitability"):
            if bad in {k.lower() for k in r}:
                errors.append(f"{key}: forbidden field {bad}")
    # extra rows in output not expected
    if len(by_key) != len(expected):
        extra = set(by_key) - set(expected)
        if extra:
            errors.append(f"unexpected extra rows: {sorted(extra)[:5]}")
    return errors


def _outer_hash(path) -> str:
    return _file_sha(path)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=[CANONICAL, FIXTURE], default=CANONICAL)
    parser.add_argument("--predictions", required=True)
    parser.add_argument("--coverage",
                        default=str(ROOT / "data/market_candles/geographic_holdout_v3/geographic_holdout_v3_coverage.csv"))
    parser.add_argument("--fixture", required=False)
    parser.add_argument("--candidates", required=True)
    parser.add_argument("--verdict", required=False,
                        default=str(ROOT / "reports/research/intraday_probability_model_v1/verdict.json"))
    parser.add_argument("--output", required=False)
    args = parser.parse_args()

    preds = _load_predictions(args.predictions)
    cands = _load_candidates(args.candidates)
    errors: list[str] = []
    fixture_event_date = ""
    n_expected = 0

    if args.mode == CANONICAL:
        coverage = _load_coverage(args.coverage)
        expected = _recompute_canonical(preds, coverage)
        n_expected = len(expected)
        errors = _compare_canonical(cands, expected)
    else:
        if not args.fixture:
            raise SystemExit("--fixture required in fixture mode")
        data, markets, candles = _load_fixture_markets(args.fixture)
        fixture_event_date = str(data.get("event_day") or "")
        expected = _recompute_fixture(preds, data, markets, candles, fixture_event_date)
        n_expected = len(expected)
        errors = _compare_fixture(cands, expected, fixture_event_date)

    # Model NO-GO preservation gate from the verdict file.
    verdict = json.loads(Path(args.verdict).read_text(encoding="utf-8"))
    model_verdict = str(verdict.get("verdict") or "")
    if model_verdict != MODEL_NO_GO:
        errors.append(f"model verdict {model_verdict} is not the expected NO-GO")
    for r in cands:
        if not str(r.get("model_verdict_no_go_preserved")).lower() == "true":
            errors.append(f"row {r.get('row_key')} does not preserve model NO-GO")

    outer_hash = _outer_hash(args.candidates)
    result = {
        "status": "PASS" if not errors else "FAIL",
        "mode": args.mode,
        "n_candidate_rows": len(cands),
        "n_expected_recomputed": n_expected,
        "errors": sorted(errors),
        "candidates_csv_sha256_recomputed": outer_hash,
        "model_verdict_expected": MODEL_NO_GO,
    }

    if args.output:
        Path(args.output).write_text(json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0 if not errors else 1


if __name__ == "__main__":
    raise SystemExit(main())
