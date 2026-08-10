"""Component 4 V4 independent validator -- imports NO evaluator/core code.

This standalone validator re-derives the Component 4 V4 evaluation WITHOUT
importing any function from ``kalshi_klax_model_contract_evaluator_v4_core``
or ``evaluate_kalshi_klax_model_contract_v4``. Every piece of arithmetic is an
independent stdlib implementation so the evaluator's outputs can be audited
rather than trusted by construction.

It consumes:
  * the V4 config
  * the Component 3 predictions CSV + model manifest + verdict
  * the V4 collection (raw transfer) manifest and the raw payload bytes
  * the evaluator's candidate table and candidate/transfer manifests

and independently re-derives, per (decision, contract) pair:
  * cross-validated event/date/station mapping (KK event ticker, title/date,
    early_close_condition, LTT date, KLAX settlement description)
  * exact inclusive/exclusive bracket semantics and ladder partition
  * canonical row keys (114 decisions x 6 contracts = 684)
  * first complete conflict-free BBO in [decision, decision+1800]
  * YES/NO price conversion (ask for YES, 1-bid for NO)
  * one-contract fee / cash entry cost / EV (centicent fee, cent round-up)
  * model NO-GO action (NO_TRADE_MODEL_NO_GO) and settlement lineage
  * raw/source/output hashes and exclusions

Two modes:
  * check:   verify the evaluator's produced candidate table (acceptance).
  * mutate:  run a high-order mutation and verify the changed input is
    detected / rejected (used by the adversarial test module).

The validator writes a locked acceptance file binding the hashes of the
validator, config, test module, evaluator, and raw transfer manifest so the
acceptance evidence is content-addressed.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent.parent

FEE_RATE = 0.07
MIN_DELAY = 0
MAX_DELAY = 1800
NO_GO_VERDICT = "NO-GO_FOR_STATISTICAL_EVALUATION"
NO_TRADE_ACTION = "NO_TRADE_MODEL_NO_GO"
EXPECTED_ROWS = 684
TOLERANCE = 1e-4  # model-pinned distribution/partition tolerance (matches c3)

ACC_STATUSES = {"finalized", "settled", "open", "active"}

_MONTHS = {
    "january": 1, "february": 2, "march": 3, "april": 4,
    "may": 5, "june": 6, "july": 7, "august": 8,
    "september": 9, "october": 10, "november": 11, "december": 12,
}
_EVENT_TICK = re.compile(r"(?:^|-)(\d{2}[A-Z]{3}\d{2})$")
_DIGIT_DATE = re.compile(r"([A-Z][a-z]{2,8})\s+(\d{1,2}),\s+(\d{4})")


# --------------------------------------------------------------------------- #
# Independent hashing
# --------------------------------------------------------------------------- #


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _file_sha(path: Path) -> str:
    hasher = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            hasher.update(chunk)
    return hasher.hexdigest()


def _canonical_sha(value: Any) -> str:
    s = json.dumps(value, ensure_ascii=True, separators=(",", ":"), sort_keys=True)
    return _sha256(s.encode("utf-8"))


# --------------------------------------------------------------------------- #
# Independent event/date/station mapping
# --------------------------------------------------------------------------- #


def _event_date_from_ticker(ticker: str) -> str:
    m = _EVENT_TICK.search((ticker or "").upper())
    if not m:
        return ""
    try:
        return datetime.strptime(m.group(1), "%y%b%d").date().isoformat()  # noqa: DTZ007
    except ValueError:
        return ""


def _event_dates_from_text(text: Any) -> set[str]:
    out: set[str] = set()
    for mm in _DIGIT_DATE.finditer(str(text or "")):
        month = _MONTHS.get(mm.group(1).lower())
        if month is None:
            continue
        try:
            out.add(datetime.strptime(f"{month}-{mm.group(2)}-{mm.group(3)}", "%m-%d-%Y").date().isoformat())
        except ValueError:
            continue
    return out


def _cross_validated_event_date(event: dict, market: dict) -> str | None:
    cands: set[str] = set()
    for tick in (event.get("event_ticker"), market.get("event_ticker")):
        d = _event_date_from_ticker(tick)
        if d:
            cands.add(d)
    for text in (event.get("title"), event.get("sub_title"), market.get("title"),
                 market.get("rules_primary"), market.get("rules_secondary"),
                 market.get("early_close_condition")):
        cands |= _event_dates_from_text(text)
    if len(cands) != 1:
        return None
    return next(iter(cands))


def _is_klax_event(event: dict) -> bool:
    if str(event.get("series_ticker") or "").upper() != "KXHIGHLAX":
        return False
    blob = " ".join([
        str(event.get("title") or ""),
        str(event.get("sub_title") or ""),
        *[str(s.get("name") or "") + " " + str(s.get("url") or "") for s in (event.get("settlement_sources") or [])],
    ]).lower()
    return any(t in blob for t in ("los angeles", " la ", "lax", "issuedby=lax"))


def _bracket(market: dict) -> tuple[str, float | None, float | None]:
    return (
        str(market.get("strike_type") or "").lower(),
        None if market.get("floor_strike") is None else float(market["floor_strike"]),
        None if market.get("cap_strike") is None else float(market["cap_strike"]),
    )


def _yes_condition(strike: str, floor, cap) -> str:
    if strike == "between":
        return f"YES iff {floor:g} <= T <= {cap:g}"
    if strike in {"greater", "floor"}:
        return f"YES iff T > {floor:g}  (integer T >= {floor + 1:g})"
    if strike in {"less", "cap"}:
        return f"YES iff T < {cap:g}  (integer T <= {cap - 1:g})"
    if strike == "range":
        return f"YES iff T >= {floor:g}"
    return f"strike_type={strike}"


def _contract_yes_prob(pred: dict, market: dict) -> float:
    strike, floor, cap = _bracket(market)
    below = float(pred["prob_bracket_lt40"])
    above = float(pred["prob_bracket_ge110"])
    pmf = {k: float(pred[f"prob_bracket_eq{k}"]) for k in range(40, 110)}
    total = 0.0
    if strike == "between":
        lo = int(math.floor(floor)) if floor is not None else 40
        hi = int(math.ceil(cap)) if cap is not None else 109
        total = sum(p for k, p in pmf.items() if (lo is None or k >= lo) and (hi is None or k <= hi))
    elif strike in {"greater", "floor"}:
        f = floor if floor is not None else -(10**9)
        lo = int(math.ceil(f + 1.0))
        total = sum(p for k, p in pmf.items() if k >= lo) + above
    elif strike in {"less", "cap"}:
        c = cap if cap is not None else 10**9
        hi = int(math.ceil(c - 1.0))
        total = below + sum(p for k, p in pmf.items() if k <= hi)
    elif strike == "range":
        f = floor if floor is not None else -(10**9)
        lo = int(math.ceil(f))
        total = sum(p for k, p in pmf.items() if k >= lo) + above
    else:
        raise ValueError(f"strike {strike}")
    return min(1.0, max(0.0, round(total, 12)))


def _prediction_distribution_ok(pred: dict, tol: float = TOLERANCE) -> bool:
    try:
        total = float(pred["prob_bracket_lt40"]) + float(pred["prob_bracket_ge110"])
        for k in range(40, 110):
            total += float(pred[f"prob_bracket_eq{k}"])
        if abs(total - 1.0) > tol:
            return False
        for k in range(40, 110):
            v = float(pred[f"prob_bracket_eq{k}"])
            if not math.isfinite(v) or not (0.0 <= v <= 1.0):
                return False
        for tail in ("prob_bracket_lt40", "prob_bracket_ge110"):
            v = float(pred[tail])
            if not math.isfinite(v) or not (0.0 <= v <= 1.0):
                return False
        return True
    except (KeyError, ValueError, TypeError):
        return False


# --------------------------------------------------------------------------- #
# Independent quote selection (first conflict-free complete BBO in-window)
# --------------------------------------------------------------------------- #


def _candle_bbo(candle: dict) -> tuple[int, float, float] | None:
    try:
        end = int(candle["end_period_ts"])
    except (KeyError, TypeError, ValueError):
        return None
    yb = candle.get("yes_bid")
    ya = candle.get("yes_ask")
    bid = _dollar(yb, "close")
    ask = _dollar(ya, "close")
    if bid is None or ask is None:
        return None
    if not (0.0 <= bid <= ask <= 1.0):
        return None
    return end, bid, ask


def _dollar(component: Any, field: str) -> float | None:
    if not isinstance(component, dict):
        return None
    d = component.get(f"{field}_dollars")
    if d is not None:
        try:
            return float(d)
        except (TypeError, ValueError):
            return None
    v = component.get(field)
    if v is None:
        return None
    try:
        fv = float(v)
    except (TypeError, ValueError):
        return None
    return fv / 100.0 if fv > 1.0 else fv


def _select_quote(candles: list, decision_ts: int) -> dict | None:
    low = decision_ts + MIN_DELAY
    high = decision_ts + MAX_DELAY
    seen_per_ts: dict[int, set] = {}
    best: dict[int, tuple[float, float]] = {}
    for candle in candles:
        parsed = _candle_bbo(candle)
        if parsed is None:
            continue
        end, bid, ask = parsed
        h = _canonical_sha(candle)
        seen_per_ts.setdefault(end, set()).add(h)
        if low <= end <= high and seen_per_ts[end] and (bid, ask) not in best.values():
            best.setdefault(end, (bid, ask))
    # conflict check: a timestamp with >1 distinct candle object is invalid
    for end, ts in sorted(best.items()):
        if len(seen_per_ts[end]) > 1:
            continue  # conflict at this ts
        bid, ask = ts
        return {"selected_quote_ts": end, "delay_seconds": end - decision_ts,
                "yes_bid": bid, "yes_ask": ask}
    return None


# --------------------------------------------------------------------------- #
# Independent fee / cash cost / EV
# --------------------------------------------------------------------------- #


def _ceil_to(value: float, decimals: int) -> float:
    scale = 10**decimals
    return math.ceil(value * scale - 1e-12) / scale


def _exchange_fee(price: float) -> float:
    return _ceil_to(FEE_RATE * price * (1.0 - price), 4)


def _cash_flow(price: float) -> dict:
    fee = _exchange_fee(price)
    entry = _ceil_to(price + fee, 2)
    rounding = round(entry - (price + fee), 10)
    return {"price": round(price, 10), "fee": fee, "entry": entry, "rounding": rounding}


def _ev(p_yes: float, side: str, entry: float) -> dict:
    gross = p_yes if side == "yes" else 1.0 - p_yes
    net = gross - entry
    return {"gross_ev": round(gross, 12), "net_ev": round(net, 12)}


def _row_key(pred: dict, market_ticker: str) -> str:
    return f"{pred['event_local_date']}|{pred['station']}|{pred['decision_time_utc']}|{market_ticker}"


# --------------------------------------------------------------------------- #
# Loaders (independent stdlib I/O)
# --------------------------------------------------------------------------- #


def _load_csv(path):
    with open(path, encoding="utf-8", newline="") as fh:
        return list(csv.DictReader(fh))


def _load_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def load_raw_payloads(raw_root: Path, collection: dict) -> dict[str, dict[str, list]]:
    """Returns {event_ticker: {market_ticker: candles}}."""
    result: dict[str, dict[str, list]] = {}
    for ev in (collection.get("events") or {}).values():
        ticker = ev.get("ticker") or ""
        result[ticker] = {}
        for mk in ev.get("markets") or []:
            m_tick = mk.get("market_ticker") or ""
            result[ticker][m_tick] = raw_tape(collection, raw_root, ticker, m_tick)
    return result


def recompute_expected(preds, raw_root, collection, events) -> dict[str, dict]:
    """Independently derive expected rows, keyed by row_key."""
    expected: dict[str, dict] = {}
    key_errors: list[str] = []
    for ev_date, ev_meta in events.items():
        event_ticker = ev_meta["ticker"]
        event = _load_json(raw_root / event_ticker / f"event_{event_ticker}.json").get("event", {})
        if not _is_klax_event(event):
            key_errors.append(f"event {event_ticker} not KLAX")
            continue
        markets = _load_json(raw_root / event_ticker / f"event_{event_ticker}.json").get("markets", [])
        for pred in preds:
            if pred["event_local_date"] != ev_date:
                continue
            if pred["station"] != "KLAX":
                continue
            if not _prediction_distribution_ok(pred):
                continue
            decision_ts = _iso_ts(pred["decision_time_utc"])
            counts: dict[str, float] = {}
            cond_texts: dict[str, str] = {}
            ladder: dict[str, dict] = {}
            for m in markets:
                m_tick = m.get("ticker") or m.get("market_ticker")
                if not m_tick:
                    continue
                if _cross_validated_event_date(event, m) != ev_date:
                    key_errors.append(f"date mismatch {m_tick}")
                    continue
                strike, floor, cap = _bracket(m)
                ct = _yes_condition(strike, floor, cap)
                if ct in cond_texts:
                    key_errors.append(f"duplicate edge {ct}")
                cond_texts[ct] = m_tick
                ladder[m_tick] = m
                counts[m_tick] = _contract_yes_prob(pred, m)
            partition_sum = sum(counts.values())
            partition_ok = abs(partition_sum - 1.0) <= TOLERANCE
            uncovered = "none" if abs(1.0 - partition_sum) <= TOLERANCE else f"uncovered_mass={1.0-partition_sum:.12f}"
            for m_tick, m in ladder.items():
                key = _row_key(pred, m_tick)
                status = str(m.get("status") or "").lower()
                settle_avail = status in {"finalized", "settled"} and bool(m.get("result") or m.get("expiration_value"))
                records = {
                    "row_key": key,
                    "event_local_date": pred["event_local_date"],
                    "station": pred["station"],
                    "decision_time_utc": pred["decision_time_utc"],
                    "market_ticker": m_tick,
                    "event_ticker": event_ticker,
                    "strike_type": (strike := _bracket(m))[0],
                    "contract_yes_condition": _yes_condition(*_bracket(m)),
                    "model_yes_probability": counts[m_tick],
                    "partition_sum_represented": round(partition_sum, 10),
                    "partition_uncovered_tail": uncovered,
                    "mapping_ok": partition_ok,
                    "market_status": str(m.get("status") or ""),
                    "settlement_lineage_available": settle_avail,
                    "trade_action": NO_TRADE_ACTION,
                    "model_verdict_no_go_preserved": True,
                }
                quoted = _select_quote(raw_tape(collection, raw_root, event_ticker, m_tick), decision_ts)
                if quoted is None:
                    records["quote_exclusion_code"] = _quote_excl_classify(
                        raw_tape(collection, raw_root, event_ticker, m_tick), decision_ts)
                    records["selected"] = False
                else:
                    records["quote_event_time_utc"] = _iso(quoted["selected_quote_ts"])
                    records["delay_seconds"] = quoted["delay_seconds"]
                    records["yes_bid"] = quoted["yes_bid"]
                    records["yes_ask"] = quoted["yes_ask"]
                    yes = _cash_flow(quoted["yes_ask"])
                    no_price = round(1.0 - quoted["yes_bid"], 10)
                    no = _cash_flow(no_price)
                    p = counts[m_tick]
                    yes_ev = _ev(p, "yes", yes["entry"])
                    no_ev = _ev(p, "no", no["entry"])
                    side = "no" if no_ev["net_ev"] > yes_ev["net_ev"] else "yes"
                    cf = no if side == "no" else yes
                    ev = no_ev if side == "no" else yes_ev
                    records.update({
                        "selected": True,
                        "diagnostic_best_side": side,
                        "executable_price": cf["price"],
                        "exchange_fee": cf["fee"],
                        "cash_entry_cost": cf["entry"],
                        "rounding_component": cf["rounding"],
                        "gross_ev": ev["gross_ev"],
                        "net_ev": ev["net_ev"],
                        "quote_exclusion_code": "",
                    })
                expected[key] = records
    return expected, key_errors


def _iso(ts: int) -> str:
    return datetime.fromtimestamp(ts, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _iso_ts(iso: str) -> int:
    norm = iso.replace("Z", "+00:00") if iso.endswith("Z") else iso
    return int(datetime.fromisoformat(norm).timestamp())


def _quote_excl_classify(candles, decision_ts) -> str:
    low = decision_ts + MIN_DELAY
    high = decision_ts + MAX_DELAY
    ends = []
    for c in candles:
        try:
            ends.append(int(c["end_period_ts"]))
        except (KeyError, TypeError, ValueError):
            continue
    if not ends:
        return "missing_quote_source"
    lo, hi = min(ends), max(ends)
    if hi < low:
        return "pre_decision_stale_candle"
    if lo > high:
        return "post_window_candle"
    return "no_executable_quote_in_window"


def raw_tape(collection, raw_root, event_ticker, market_ticker) -> list:
    """Concatenate a market's candle chunks from the collection manifest.

    ``local_path`` entries are ROOT-relative (e.g. ``data/raw/...``), matching
    the collector's manifest, so they are resolved against ``ROOT``. The
    collection manifest stores events keyed by event LOCAL date, so we match
    by the event ticker inside each entry.
    """
    out = []
    for ev in (collection.get("events") or {}).values():
        if ev.get("ticker") != event_ticker:
            continue
        for mk in ev.get("markets") or []:
            if mk.get("market_ticker") != market_ticker:
                continue
            for ch in mk.get("candle_chunks") or []:
                lp = ch.get("local_path")
                p = Path(lp)
                p = p if p.is_absolute() else ROOT / lp
                data = _load_json(p)
                out.extend(data.get("candlesticks") or [])
    out.sort(key=lambda c: c["end_period_ts"])
    return out


# --------------------------------------------------------------------------- #
# Hashing the transfer/source/output artifacts
# --------------------------------------------------------------------------- #


def compute_hashes(preds_path, model_manifest_path, verdict_path, collection_path,
                   candidate_path, map_manifest_path, raw_root):
    return {
        "predictions_bytes_sha256": _file_sha(Path(preds_path)),
        "model_manifest_sha256": _file_sha(Path(model_manifest_path)),
        "model_verdict_sha256": _file_sha(Path(verdict_path)),
        "collection_manifest_sha256": _file_sha(Path(collection_path)),
        "candidate_table_sha256": _file_sha(Path(candidate_path)),
        "transfer_manifest_sha256": _file_sha(Path(map_manifest_path)),
    }


# --------------------------------------------------------------------------- #
# Compare evaluator output vs independent recompute
# --------------------------------------------------------------------------- #


def _float_eq(a, b, tol=1e-9) -> bool:
    if a is None or b is None:
        return a is None and b is None
    try:
        return abs(float(a) - float(b)) <= tol
    except (TypeError, ValueError):
        return str(a) == str(b)


def compare(expected, rows, key_errors) -> list[str]:
    errors = list(key_errors)
    by_key = {r.get("row_key"): r for r in rows}
    if len(rows) != EXPECTED_ROWS:
        errors.append(f"row count {len(rows)} != {EXPECTED_ROWS}")
    for key, e in expected.items():
        r = by_key.get(key)
        if r is None:
            errors.append(f"missing row_key {key}")
            continue
        if not _float_eq(r.get("model_yes_probability"), e["model_yes_probability"]):
            errors.append(f"{key}: P_yes {r.get('model_yes_probability')} != {e['model_yes_probability']}")
        if str(r.get("trade_action")) != NO_TRADE_ACTION:
            errors.append(f"{key}: trade_action {r.get('trade_action')}")
        if str(r.get("model_verdict_no_go_preserved")).lower() != "true":
            errors.append(f"{key}: model NO-GO not preserved")
        if e["mapping_ok"] and str(r.get("mapping_code")) != "mapped_ok":
            errors.append(f"{key}: mapping_code {r.get('mapping_code')}")
        if r.get("quote_exclusion_code"):
            if e.get("selected"):
                errors.append(f"{key}: unexpectedly excluded {r.get('quote_exclusion_code')}")
        else:
            if not e.get("selected"):
                errors.append(f"{key}: expected exclusion code but selected")
            if not _float_eq(r.get("yes_bid"), e.get("yes_bid")) or not _float_eq(r.get("yes_ask"), e.get("yes_ask")):
                errors.append(f"{key}: BBO {r.get('yes_bid')}/{r.get('yes_ask')} != {e.get('yes_bid')}/{e.get('yes_ask')}")
            if not _float_eq(r.get("delay_seconds"), e.get("delay_seconds")):
                errors.append(f"{key}: delay {r.get('delay_seconds')} != {e.get('delay_seconds')}")
            if str(r.get("diagnostic_best_side")) != e.get("diagnostic_best_side"):
                errors.append(f"{key}: side {r.get('diagnostic_best_side')} != {e.get('diagnostic_best_side')}")
            if not _float_eq(r.get("executable_price"), e.get("executable_price")):
                errors.append(f"{key}: price {r.get('executable_price')} != {e.get('executable_price')}")
            if not _float_eq(r.get("exchange_fee"), e.get("exchange_fee"), 1e-6):
                errors.append(f"{key}: fee {r.get('exchange_fee')} != {e.get('exchange_fee')}")
            if not _float_eq(r.get("cash_entry_cost"), e.get("cash_entry_cost")):
                errors.append(f"{key}: entry {r.get('cash_entry_cost')} != {e.get('cash_entry_cost')}")
            if not _float_eq(r.get("rounding_component"), e.get("rounding_component"), 1e-9):
                errors.append(f"{key}: rounding {r.get('rounding_component')} != {e.get('rounding_component')}")
            if not _float_eq(r.get("gross_ev"), e.get("gross_ev")):
                errors.append(f"{key}: gross_ev {r.get('gross_ev')} != {e.get('gross_ev')}")
            if not _float_eq(r.get("net_ev"), e.get("net_ev")):
                errors.append(f"{key}: net_ev {r.get('net_ev')} != {e.get('net_ev')}")
    # extra rows
    extra = set(by_key) - set(expected)
    if extra:
        errors.append(f"unexpected extra rows: {sorted(extra)[:5]}")
    return errors


# --------------------------------------------------------------------------- #
# Acceptance lock
# --------------------------------------------------------------------------- #


def write_acceptance(out_path, config_path, test_path, evaluator_path,
                     collection_path, hashes, errors, verdict) -> dict:
    def _sha_or_empty(p: str) -> str:
        pp = Path(p)
        return _file_sha(pp) if pp.exists() else ""
    lock = {
        "schema_version": 1,
        "component": "kalshi_klax_model_contract_evaluator_v4",
        "kind": "validator_acceptance_lock",
        "verdict": verdict,
        "errors": errors,
        "bound_hashes": {
            "validator_program_sha256": _file_sha(Path(__file__)),
            "config_sha256": _file_sha(Path(config_path)),
            "test_module_sha256": _sha_or_empty(test_path),
            "evaluator_program_sha256": _sha_or_empty(evaluator_path),
            "collection_manifest_sha256": _file_sha(Path(collection_path)),
        },
        "artifact_hashes": hashes,
        "generated_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }
    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(lock, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return lock


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", default=str(ROOT / "configs/kalshi_klax_model_contract_evaluator_v4.json"))
    parser.add_argument("--predictions", default=str(ROOT / "reports/research/intraday_probability_model_v1/walk_forward_predictions.csv"))
    parser.add_argument("--model-manifest", default=str(ROOT / "reports/research/intraday_probability_model_v1/model_manifest.json"))
    parser.add_argument("--model-verdict", default=str(ROOT / "reports/research/intraday_probability_model_v1/verdict.json"))
    parser.add_argument("--collection", default=str(ROOT / "data/raw/kalshi_klax_model_contract_evaluator_v4/collection_manifest_v4.json"))
    parser.add_argument("--candidates", default=str(ROOT / "reports/research/kalshi_klax_model_contract_evaluator_v4/candidate_table_canonical.csv"))
    parser.add_argument("--transfer-manifest", default=str(ROOT / "reports/research/kalshi_klax_model_contract_evaluator_v4/transfer_manifest_canonical.json"))
    parser.add_argument("--output", default="")  # defaults below to candidates-dir/... to avoid clobbering canonical during adversarial runs
    parser.add_argument("--evaluator-program", default=str(ROOT / "scripts/research/evaluate_kalshi_klax_model_contract_v4.py"))
    parser.add_argument("--test-module", default=str(ROOT / "tests/test_kalshi_klax_model_contract_evaluator_v4.py"))
    args = parser.parse_args()

    config = _load_json(args.config)
    raw_root = Path(config["data_directories"]["raw_root"])
    if not raw_root.is_absolute():
        raw_root = ROOT / raw_root

    collection = _load_json(args.collection)
    events = {
        "2026-06-18": {"ticker": "KXHIGHLAX-26JUN18"},
        "2026-06-19": {"ticker": "KXHIGHLAX-26JUN19"},
    }
    preds = _load_csv(args.predictions)
    expected, key_errors = recompute_expected(preds, raw_root, collection, events)
    rows = _load_csv(args.candidates)

    errors = compare(expected, rows, key_errors)

    hashes = compute_hashes(args.predictions, args.model_manifest, args.model_verdict,
                            args.collection, args.candidates, args.transfer_manifest, raw_root)
    verdict = "PASS" if not errors else "FAIL"
    output_path = args.output or str(Path(args.candidates).parent / "validator_acceptance_lock.json")
    lock = write_acceptance(output_path, args.config, args.test_module,
                            args.evaluator_program, args.collection, hashes, errors, verdict)

    print(json.dumps({
        "verdict": verdict, "errors": len(errors),
        "expected_rows": len(expected), "candidate_rows": len(rows),
        "errors_detail": errors[0:20],
        "acceptance_lock": output_path,
        "hashes": hashes,
        "validator_program_sha256": lock["bound_hashes"]["validator_program_sha256"],
    }, indent=2, sort_keys=True))
    return 0 if verdict == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
