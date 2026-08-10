"""Component 4 V4 canonical evaluator CLI.

Consumes the Component 3 model's walk-forward predictions through an explicit
input contract, maps them onto the REAL captured KXHIGHLAX June 18/19 markets
and one-minute candlestick tapes (collected by
``collect_kalshi_klax_model_contract_v4.py``), converts the one-degree
daily-max distribution into per-contract YES probabilities under exact
inclusive/exclusive bounds, verifies the mapped markets partition the outcome
space, selects the first complete conflict-free BBO with event time in
[decision, decision+1800], prices taker YES/NO under the pinned one-contract
fee/cash-cost/EV convention (separating executable price, exchange fee,
cent-rounded cash entry cost, and rounding component), and emits a canonical
684-key candidate table with mapping/quote lineage, delay, archive retrieval
time, fail-closed exclusion codes, and the preserved Component 3 model NO-GO
verdict on every row.

Input-contract enforcement (fail closed before any mapping work):
- predictions CSV bytes == model_manifest.sha256_bindings.predictions_csv
- model_manifest / verdict / config program hashes bound (recorded in output)
- every required bracket column present; every probability finite and in [0,1]
- independent bracket mass sum == 1 within the pinned tolerance (1e-4), and
  consistent with model_bracket_probs_sum
- duplicate (event_local_date, station, decision_time_utc) keys fail

No orders are placed. No credentials are read or printed. The Component 3 model
MUST NOT be promoted: every row carries model_verdict_no_go_preserved=true and
trade_action=NO_TRADE_MODEL_NO_GO.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))

import kalshi_klax_model_contract_evaluator_v4_core as core  # noqa: E402

DEFAULT_CONFIG = ROOT / "configs/kalshi_klax_model_contract_evaluator_v4.json"
DEFAULT_PREDICTIONS = (
    ROOT / "reports/research/intraday_probability_model_v1/walk_forward_predictions.csv"
)
DEFAULT_MODEL_MANIFEST = (
    ROOT / "reports/research/intraday_probability_model_v1/model_manifest.json"
)
DEFAULT_MODEL_VERDICT = (
    ROOT / "reports/research/intraday_probability_model_v1/verdict.json"
)
DEFAULT_COLLECTION = (
    ROOT / "data/raw/kalshi_klax_model_contract_evaluator_v4/collection_manifest_v4.json"
)
DEFAULT_OUTPUT = ROOT / "reports/research/kalshi_klax_model_contract_evaluator_v4"

FEE_RATE = 0.07
MIN_DELAY = 0
MAX_DELAY = 1800
MODEL_NO_GO_VERDICT = "NO-GO_FOR_STATISTICAL_EVALUATION"
GO_VERDICT = "GO_FOR_COMPONENT_4_MARKET_PLUMBING_ONLY"
EXPECTED_KEYS_114 = 114
CONTRACTS_PER_DATE = 6
EXPECTED_ROWS = EXPECTED_KEYS_114 * CONTRACTS_PER_DATE  # 684


def utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def file_sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


# --------------------------------------------------------------------------- #
# Input contract
# --------------------------------------------------------------------------- #


class InputContractError(Exception):
    """Raised on any fail-closed input-contract violation."""


def check_predictions_bytes(predictions_path: Path, manifest: dict[str, Any]) -> str:
    """predictions CSV bytes must equal model_manifest.sha256_bindings.predictions_csv."""
    actual = file_sha256(predictions_path)
    expected = (manifest.get("sha256_bindings") or {}).get("predictions_csv")
    if not expected:
        raise InputContractError("model_manifest has no sha256_bindings.predictions_csv")
    if actual != expected:
        raise InputContractError(
            f"predictions CSV bytes {actual} != manifest bound {expected}"
        )
    return actual


def load_predictions(path: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    with path.open("r", encoding="utf-8", newline="") as fh:
        reader = csv.DictReader(fh)
        cols = set(reader.fieldnames or [])
        required = {"fold_id", "station", "event_local_date", "decision_time_utc",
                    "prob_bracket_lt40", "prob_bracket_ge110", "bracket_probs_sum"}
        required |= {f"prob_bracket_eq{k}" for k in range(40, 110)}
        missing = required - cols
        if missing:
            raise InputContractError(f"predictions CSV missing required columns: {sorted(missing)}")
        for row in reader:
            rows.append(dict(row))
    return rows


def check_duplicate_decision_keys(preds: list[dict[str, Any]]) -> None:
    seen: dict[tuple[str, str, str], int] = {}
    for i, row in enumerate(preds):
        key = (row["event_local_date"], row["station"], row["decision_time_utc"])
        if key in seen:
            raise InputContractError(f"duplicate decision key {key} at rows {seen[key]} and {i}")
        seen[key] = i


def check_program_hashes(config: dict[str, Any]) -> dict[str, str]:
    """Bind model_manifest.program hashes; return recorded program hashes."""
    manifest = _load_json(ROOT / config["input_contract"]["source_manifest"])
    program = {
        "config_canonical_sha256": manifest.get("config_canonical_sha256"),
        "program_raw_sha256": manifest.get("program_raw_sha256"),
    }
    if not program["config_canonical_sha256"] or not program["program_raw_sha256"]:
        raise InputContractError("model_manifest missing program/config hashes")
    return program


def _load_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def load_verdict_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


# --------------------------------------------------------------------------- #
# Raw payload loading via collection manifest
# --------------------------------------------------------------------------- #


def load_collection(collection_path: Path) -> dict[str, Any]:
    if not collection_path.exists():
        raise InputContractError(f"collection manifest not found: {collection_path}")
    return json.loads(collection_path.read_text(encoding="utf-8"))


def load_event_markets(raw_root: Path, event_ticker: str) -> list[dict[str, Any]]:
    path = raw_root / event_ticker / f"event_{event_ticker}.json"
    data = json.loads(path.read_bytes())
    return data.get("markets") or []


def load_candle_tape(raw_root: Path, event_ticker: str, market_ticker: str) -> list[dict[str, Any]]:
    """Concatenate every candle chunk for a market in end_period_ts order."""
    chunk_paths = sorted(
        (raw_root / event_ticker).glob(f"candles_{market_ticker}_chunk_*.json")
    )
    candles: list[dict[str, Any]] = []
    for cp in chunk_paths:
        data = json.loads(cp.read_bytes())
        candles.extend(data.get("candlesticks") or [])
    candles.sort(key=lambda c: c["end_period_ts"])
    return candles


def load_candle_sources(
    raw_root: Path, event_ticker: str, market_ticker: str, collection: dict[str, Any]
) -> list[tuple[str, dict[str, Any]]]:
    """Load a market's candles tagged with the retrieval_utc of the exact raw
    chunk that supplied each candle (archive-retrieval lineage).

    Returns a list of ``(retrieval_utc, candle)`` pairs, where ``retrieval_utc``
    is the 39-attempt collection-record retrieval time for the chunk that owns
    the candle. The chunk ownership is resolved from the collection manifest's
    ``events[date].markets[market_ticker].candle_chunks[].local_path`` matched
    against the underlying attempt list (which carries the authoritative
    ``retrieval_utc``). Boundary candles that occur in more than one chunk are
    kept once per owning chunk so the downstream deterministic rule (prefer the
    EARLIEST successful retrieval of identical content) can be applied.
    """
    sources: list[tuple[str, dict[str, Any]]] = []
    attempts_by_path = {}
    for att in (collection.get("attempts") or []):
        lp = (att.get("local_path") or "").replace("\\", "/")
        attempts_by_path[lp] = att
    for ev in (collection.get("events") or {}).values():
        if str(ev.get("ticker") or "") != event_ticker:
            continue
        for mk in ev.get("markets") or []:
            if str(mk.get("market_ticker") or "") != market_ticker:
                continue
            for ch in mk.get("candle_chunks") or []:
                lp = (ch.get("local_path") or "").replace("\\", "/")
                att = attempts_by_path.get(lp)
                if att is None:
                    continue
                retrieval = att.get("retrieval_utc")
                p = _resolve_transfer_path(raw_root, lp)
                if not p.exists():
                    continue
                for candle in (json.loads(p.read_bytes()).get("candlesticks") or []):
                    sources.append((retrieval, candle))
    return sources


def resolve_archive_retrieval(
    sources: list[tuple[str, dict[str, Any]]],
    selected_ts: int,
    bid: float,
    ask: float,
) -> str:
    """Deterministic archive retrieval time for a SELECTED quote.

    Returns the retrieval_utc of the exact raw chunk that supplied the selected
    BBO. When an identical boundary candle is present in more than one chunk
    (equal end_period_ts AND equal bid/ask), the rule is: prefer the EARLIEST
    successful retrieval of identical content (this is the documented,
    deterministic tie-break). Returns the retrieval_utc as an ISO UTC string, or
    ``""`` when no source chunk can be matched (should not happen for a selected
    quote).
    """
    best: str | None = None
    for retrieval, candle in sources:
        try:
            end = int(candle["end_period_ts"])
        except (KeyError, TypeError, ValueError):
            continue
        bbo = core.candle_bbo(candle)
        if bbo is None:
            continue
        cbid, cask = bbo
        if end == selected_ts and _feq(cbid, bid) and _feq(cask, ask):
            if best is None or (retrieval or "") < best:
                best = retrieval or ""
    return best or ""


def _feq(a: float, b: float, tol: float = 1e-12) -> bool:
    try:
        return abs(float(a) - float(b)) <= tol
    except (TypeError, ValueError):
        return str(a) == str(b)


def load_event_object(raw_root: Path, event_ticker: str) -> dict[str, Any]:
    path = raw_root / event_ticker / f"event_{event_ticker}.json"
    data = json.loads(path.read_bytes())
    return data.get("event") or {}


# --------------------------------------------------------------------------- #
# Mapping
# --------------------------------------------------------------------------- #


def _row_key(pred: dict[str, Any], market_ticker: str) -> str:
    return f"{pred['event_local_date']}|{pred['station']}|{pred['decision_time_utc']}|{market_ticker}"


def _event_date_for(event: dict[str, Any], market: dict[str, Any]) -> str:
    """Cross-validated event date (fail-closed on disagreement)."""
    ev_date = core.cross_validated_event_date(event, market)
    ltt_date = core.cross_validated_ltt_date(market)
    if not ev_date or not ltt_date or ev_date != ltt_date:
        raise ValueError(f"cross-validated date disagreement: event={ev_date} ltt={ltt_date}")
    return ev_date


def build_candidate_rows(
    preds: list[dict[str, Any]],
    events: dict[str, dict[str, Any]],
    raw_root: Path,
    *,
    predictions_source_sha256: str,
    model_verdict_no_go_preserved: bool,
    program_hashes: dict[str, str],
    tolerance: float,
    collection: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    seen_keys: set[str] = set()
    for pred in preds:
        evdate = pred["event_local_date"]
        event_ticker = events[evdate]["ticker"]
        event = load_event_object(raw_root, event_ticker)
        markets = load_event_markets(raw_root, event_ticker)
        # station mapping
        if pred["station"] != "KLAX" or not core.is_klax_event(event):
            raise InputContractError(f"station mismatch for {event_ticker}")
        # partition + ladder mapping
        ladder: dict[str, core.BracketSpec] = {}
        for m in markets:
            if not core.is_klax_market(m, event):
                raise ValueError(f"non-KLAX market {m.get('ticker')} in {event_ticker}")
            if not core.is_map_status(m.get("status")):
                raise ValueError(f"unmap-able status {m.get('status')} for {m.get('ticker')}")
            if _event_date_for(event, m) != evdate:
                raise ValueError(f"date mismatch for {m.get('ticker')}")
            spec = core.bracket_spec(m)
            if not core.bracket_consistent_with_text(spec):
                raise ValueError(f"bracket text mismatch for {m.get('ticker')}")
            if spec.ticker in ladder:
                raise ValueError(f"duplicate ladder contract {spec.ticker}")
            ladder[spec.ticker] = (m, spec)
        # duplicate market -> same edge detection (via condition text)
        cond_texts: dict[str, str] = {}
        for m, spec in ladder.values():
            ct = spec.yes_condition_text()
            if ct in cond_texts:
                raise ValueError(f"duplicate market edge {ct} across {cond_texts[ct]} and {spec.ticker}")
            cond_texts[ct] = spec.ticker
        # distribution input contract
        core.check_prediction_distribution(pred, tolerance=tolerance)
        dist_pred = dict(pred)
        # per-contract rows
        decision_ts = core.iso_utc_to_epoch_seconds(pred["decision_time_utc"])
        counts: dict[str, float] = {}
        for ticker in ladder:
            m, spec = ladder[ticker]
            counts[ticker] = core.contract_yes_probability(spec, dist_pred)
        partition_ok, partition_sum = core.partition_mapped_probabilities(
            counts.values(), tolerance=tolerance
        )
        uncovered = _uncovered_tail(counts, partition_sum, tolerance)
        # Fail closed (requirement 4): the mapped ladder MUST partition the
        # outcome space. A missing market, an extra/overlapping edge, or an
        # inclusive/exclusive drift is a mapping failure, not a soft row.
        if not partition_ok:
            raise ValueError(
                f"mapping fail-closed for {evdate}|{event_ticker}: mapped YES "
                f"probs sum to {partition_sum:.9f} != 1 within {tolerance} "
                f"(missing_market_in_ladder / non-exhaustive partition)"
            )
        for ticker, (m, spec) in ladder.items():
            row = _build_row(
                pred, spec, m, counts[ticker], partition_ok, partition_sum, uncovered,
                decision_ts, raw_root, event_ticker, predictions_source_sha256,
                model_verdict_no_go_preserved, collection,
            )
            if row["row_key"] in seen_keys:
                raise InputContractError(f"duplicate output key {row['row_key']}")
            seen_keys.add(row["row_key"])
            rows.append(row)
    # mapping rows count must equal 684
    if len(rows) != EXPECTED_ROWS:
        from collections import Counter
        exc = Counter(r.get("quote_exclusion_code") or "mapped" for r in rows)
        raise ValueError(f"expected {EXPECTED_ROWS} rows, got {len(rows)}; by-state: {dict(exc)}")
    return rows


def verify_raw_payload_integrity(raw_root: Path, collection: dict[str, Any]) -> None:
    """Fail closed if any raw payload the evaluator will consume no longer
    matches the raw_sha256 recorded in the collection manifest (detects raw
    payload mutation / drift), including the 39 retained live attempts."""
    bad: list[str] = []
    # 1) every attempt's referenced raw file must match its recorded bytes/hash
    attempts = collection.get("attempts") or []
    if collection.get("attempt_count") != len(attempts):
        bad.append(f"attempt_count {collection.get('attempt_count')} != len(attempts) {len(attempts)}")
    if len(attempts) != 39:
        bad.append(f"expected 39 live collection attempts, got {len(attempts)}")
    for i, att in enumerate(attempts):
        lp = att.get("local_path")
        if not lp:
            bad.append(f"attempt[{i}] missing local_path")
            continue
        p = _resolve_transfer_path(raw_root, lp)
        if not p.exists():
            bad.append(f"attempt raw missing {lp}")
            continue
        if len(p.read_bytes()) != att.get("response_bytes"):
            bad.append(f"attempt bytes mismatch {lp}")
        if att.get("raw_sha256") and file_sha256(p) != att["raw_sha256"]:
            bad.append(f"attempt hash mismatch {lp}")
    # 2) events summarization integrity
    for ev_date, ev in (collection.get("events") or {}).items():
        ev_path = raw_root / ev.get("ticker", "") / f"event_{ev.get('ticker', '')}.json"
        if ev_path.exists() and ev.get("event_raw_sha256"):
            if file_sha256(ev_path) != ev["event_raw_sha256"]:
                bad.append(f"event {ev.get('ticker')}")
        for mk in ev.get("markets") or []:
            for ch in mk.get("candle_chunks") or []:
                lp = ch.get("local_path")
                p = _resolve_transfer_path(raw_root, lp)
                if p.exists() and ch.get("raw_sha256") and file_sha256(p) != ch["raw_sha256"]:
                    bad.append(f"candle chunk {mk.get('market_ticker')} {ch.get('window_start_ts')}")
    if bad:
        raise InputContractError(f"raw payload integrity violation (vs collection manifest): {sorted(bad)}")


def _uncovered_tail(counts: dict[str, float], partition_sum: float, tolerance: float = 1e-4) -> str:
    covered = sum(counts.values())
    uncovered = 1.0 - covered
    if abs(uncovered) <= tolerance:
        return "none"
    return f"uncovered_mass={uncovered:.12f}"


def _build_row(
    pred, spec, m, p_yes, partition_ok, partition_sum, uncovered, decision_ts,
    raw_root, event_ticker, predictions_source_sha256, model_verdict_no_go_preserved,
    collection,
) -> dict[str, Any]:
    ticker = spec.ticker
    key = _row_key(pred, ticker)
    tape = load_candle_tape(raw_root, event_ticker, ticker)
    out = core.select_executable_quote(tape, decision_ts, MIN_DELAY, MAX_DELAY)
    settlement_avail = core.settlement_lineage_available(m)
    # Per-row archive retrieval lineage (req 5): for a SELECTED quote,
    # archive_retrieved_at_utc is the retrieval_utc of the exact raw chunk that
    # supplied the selected BBO. If an identical boundary candle appears in more
    # than one chunk, we deterministically prefer the earliest successful
    # retrieval. For EXCLUDED rows (no selected quote), archive_retrieved_at_utc
    # is blank unless a source chunk can be explicitly referenced (not applicable
    # for quote exclusions, which are about window/coverage, so blank).
    archive_retrieved_at = ""
    if out.quote is not None:
        sources = load_candle_sources(raw_root, event_ticker, ticker, collection or {})
        archive_retrieved_at = resolve_archive_retrieval(
            sources, out.quote.selected_quote_ts, out.quote.yes_bid, out.quote.yes_ask)
    base = {
        "row_key": key,
        "fold_id": pred["fold_id"],
        "station": pred["station"],
        "event_local_date": pred["event_local_date"],
        "decision_time_utc": pred["decision_time_utc"],
        "trade_action": core.NO_TRADE_ACTION,
        "model_verdict_no_go_preserved": model_verdict_no_go_preserved,
        "prediction_source_sha256": predictions_source_sha256,
        "event_ticker": event_ticker,
        "market_ticker": ticker,
        "strike_type": spec.strike_type,
        "floor_strike": spec.floor_strike,
        "cap_strike": spec.cap_strike,
        "contract_title": spec.title,
        "contract_sub_title": spec.yes_sub_title,
        "contract_rules_primary_sha256": core.object_sha256(spec.rules_primary),
        "market_status": str(m.get("status") or ""),
        "settlement_lineage_available": settlement_avail,
        "mapping_code": "mapped_ok" if partition_ok else "mapped_but_partition_failed",
        "mapping_exclusion_code": "" if partition_ok else "partition_not_exact",
        "contract_yes_condition": spec.yes_condition_text(),
        "model_yes_probability": p_yes,
        "partition_sum_represented": partition_sum,
        "partition_uncovered_tail": uncovered,
        "quote_event_time_utc": out.quote_event_time_iso,
        "delay_seconds": out.quote.delay_seconds if out.quote else None,
        "archive_retrieved_at_utc": archive_retrieved_at,
        "quote_exclusion_code": out.exclusion_code or "",
        "yes_bid": out.quote.yes_bid if out.quote else None,
        "yes_ask": out.quote.yes_ask if out.quote else None,
        "yes_mid": out.quote.mid if out.quote else None,
        "diagnostic_best_side": None,
        "executable_price": None,
        "exchange_fee": None,
        "cash_entry_cost": None,
        "rounding_component": None,
        "gross_ev": None,
        "net_ev": None,
        "maker_side": None,
        "maker_passive_price": None,
        "maker_note": None,
    }
    if out.quote is not None:
        q = out.quote
        yes_cf = core.executable_side(q, "yes", FEE_RATE)
        no_cf = core.executable_side(q, "no", FEE_RATE)
        yes_ev = core.ev_diagnostics(p_yes, "yes", yes_cf.cash_entry_cost)
        no_ev = core.ev_diagnostics(p_yes, "no", no_cf.cash_entry_cost)
        if no_ev["net_ev"] > yes_ev["net_ev"]:
            chosen, ev, side_name = no_cf, no_ev, "no"
        else:
            chosen, ev, side_name = yes_cf, yes_ev, "yes"
        maker_pq = core.marketable_no_price(q) if side_name == "yes" else core.marketable_yes_price(q)
        base["diagnostic_best_side"] = chosen.side
        base["executable_price"] = chosen.executable_price
        base["exchange_fee"] = chosen.exchange_fee
        base["cash_entry_cost"] = chosen.cash_entry_cost
        base["rounding_component"] = chosen.rounding_component
        base["gross_ev"] = ev["gross_ev"]
        base["net_ev"] = ev["net_ev"]
        base["maker_side"] = "no" if side_name == "yes" else "yes"
        base["maker_passive_price"] = maker_pq
        base["maker_note"] = "maker_passive_diagnostic_only;not_assumed_to_fill"
    return base


# --------------------------------------------------------------------------- #
# Output
# --------------------------------------------------------------------------- #


def write_candidate_table(rows: list[dict[str, Any]], path: Path) -> None:
    fieldnames = [
        "row_key", "fold_id", "station", "event_local_date", "decision_time_utc",
        "trade_action", "model_verdict_no_go_preserved", "prediction_source_sha256",
        "event_ticker", "market_ticker", "strike_type", "floor_strike", "cap_strike",
        "contract_title", "contract_sub_title", "contract_rules_primary_sha256",
        "market_status", "settlement_lineage_available",
        "mapping_code", "mapping_exclusion_code",
        "contract_yes_condition", "model_yes_probability",
        "partition_sum_represented", "partition_uncovered_tail",
        "quote_event_time_utc", "delay_seconds", "archive_retrieved_at_utc",
        "quote_exclusion_code", "yes_bid", "yes_ask", "yes_mid",
        "diagnostic_best_side", "executable_price", "exchange_fee",
        "cash_entry_cost", "rounding_component", "gross_ev", "net_ev",
        "maker_side", "maker_passive_price", "maker_note",
    ]
    with path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=fieldnames, lineterminator="\n")
        writer.writeheader()
        for row in rows:
            writer.writerow({k: v for k, v in row.items() if k in fieldnames})


def write_transfer_manifest(
    raw_root: Path, collection: dict[str, Any], collection_path: Path,
    predictions_source_sha256: str, program_hashes: dict[str, str], config_sha: str,
    evaluator_program_sha: str, output_path: Path, generated_utc: str,
) -> None:
    """Build the transfer manifest from the 39 live COLLECTION ATTEMPTS so every
    raw unit carries full provenance: url, http_status, request_params,
    retrieval_utc, response_bytes, raw_sha256, local_path, endpoint_side.

    Expected unit set (cutoff + 2 events + 36 candle chunks = 39) mirrors the
    live collection manifest exactly. The collection manifest hash is bound
    into the transfer manifest so the lineage is content-addressed."""
    attempts = collection.get("attempts") or []
    if collection.get("attempt_count") != len(attempts) or len(attempts) != 39:
        raise InputContractError(
            f"transfer manifest requires 39 live collection attempts, got "
            f"attempt_count={collection.get('attempt_count')} len={len(attempts)}"
        )
    # Required provenance keys every unit must carry.
    required = ("url", "http_status", "request_params", "retrieval_utc",
                "response_bytes", "raw_sha256", "local_path", "endpoint_side")
    for i, att in enumerate(attempts):
        missing = [f for f in required if f not in att]
        if missing:
            raise InputContractError(
                f"collection attempt[{i}] missing provenance fields {missing}"
            )
    units = []
    for att in attempts:
        kind = "cutoff" if att.get("kind") == "cutoff" else (
            "event" if att.get("kind") == "event" else "candles")
        unit = {
            "kind": kind,
            "url": att.get("url"),
            "http_status": att.get("http_status"),
            "request_params": att.get("request_params"),
            "retrieval_utc": att.get("retrieval_utc"),
            "local_path": att.get("local_path"),
            "raw_sha256": att.get("raw_sha256"),
            "endpoint_side": att.get("endpoint_side"),
            "resolved_settlement_side": att.get("resolved_settlement_side"),
        }
        if kind == "candles":
            unit["market_ticker"] = _market_ticker_from_url(att.get("url"))
            unit["window_start_ts"] = att.get("window_start_ts")
            unit["window_end_ts"] = att.get("window_end_ts")
            unit["period_interval"] = att.get("period_interval")
        u_path = _resolve_transfer_path(raw_root, att.get("local_path"))
        unit["bytes"] = u_path.stat().st_size if u_path.exists() else None
        units.append(unit)
    if len(units) != 39:
        raise InputContractError(f"transfer manifest unit_count {len(units)} != 39")
    manifest = {
        "schema_version": 1,
        "component": "kalshi_klax_model_contract_evaluator_v4",
        "generated_utc": generated_utc,
        "kind": "transfer_manifest",
        "predictions_source_sha256": predictions_source_sha256,
        "program_hashes_bound": program_hashes,
        "config_sha256": config_sha,
        "evaluator_program_raw_sha256": evaluator_program_sha,
        "collection_manifest_sha256": file_sha256(collection_path),
        "raw_units": units,
        "unit_count": len(units),
    }
    output_path.write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def _market_ticker_from_url(url: str) -> str:
    """Extract the market ticker from a series candlestick URL of the form
    https://api.elections.kalshi.com/trade-api/v2/series/KXHIGHLAX/markets/{ticker}/candlesticks?..."""
    prefix = "https://api.elections.kalshi.com/trade-api/v2/series/KXHIGHLAX/markets/"
    suffix = "/candlesticks"
    head, _, _ = (url or "").partition("?")
    if not head.startswith(prefix):
        return ""
    tail = head[len(prefix):]
    if not tail.endswith(suffix):
        return ""
    return tail[:-len(suffix)]


def _resolve_transfer_path(raw_root: Path, local_path: str) -> Path:
    """Resolve a manifest ROOT-relative local_path against the selected raw_root.

    When raw_root is the canonical repo raw root, ``ROOT / local_path`` is
    exact. When raw_root is a copied temp tree that mirrors the canonical
    raw-root layout (``raw_root/<event>/...``), strip the canonical
    ``data/raw/<component>/`` prefix and join under raw_root."""
    p = Path(local_path)
    if p.is_absolute():
        return p
    norm = local_path.replace("\\", "/")
    for seg in ("data/raw/", "data\\raw\\"):
        if norm.startswith(seg.replace("\\", "/")):
            rel = norm[len(seg.replace("\\", "/")):]
            first, _, rest = rel.partition("/")
            return raw_root / (rest if rest else first)
    return ROOT / local_path


# --------------------------------------------------------------------------- #
# Main
# --------------------------------------------------------------------------- #


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", default=str(DEFAULT_CONFIG))
    parser.add_argument("--predictions", default=str(DEFAULT_PREDICTIONS))
    parser.add_argument("--model-manifest", default=str(DEFAULT_MODEL_MANIFEST))
    parser.add_argument("--model-verdict", default=str(DEFAULT_MODEL_VERDICT))
    parser.add_argument("--collection", default=str(DEFAULT_COLLECTION))
    parser.add_argument("--output-dir", default=str(DEFAULT_OUTPUT))
    parser.add_argument("--tolerance", type=float, default=1e-4)
    args = parser.parse_args()

    config = json.loads(Path(args.config).read_text(encoding="utf-8"))
    if config.get("name") != "kalshi_klax_model_contract_evaluator_v4":
        raise ValueError("not the kalshi_klax_model_contract_evaluator_v4 config")
    manifest = _load_json(Path(args.model_manifest))
    verdict = load_verdict_json(Path(args.model_verdict))
    model_verdict = verdict.get("verdict") or manifest.get("verdict")
    # Defect-8 guard: Component 4 must NEVER promote Component 3. If the model
    # verdict is not the exact NO-GO, fail closed rather than emit rows for a
    # promoted model.
    if model_verdict != MODEL_NO_GO_VERDICT:
        raise InputContractError(
            f"model verdict {model_verdict!r} is not NO-GO_FOR_STATISTICAL_EVALUATION; "
            "Component 4 must not evaluate/promote a non-NO-GO model"
        )
    model_no_go_preserved = True

    # 1) predictions bytes gate
    pred_sha = check_predictions_bytes(Path(args.predictions), manifest)

    preds = load_predictions(Path(args.predictions))
    check_duplicate_decision_keys(preds)

    program_hashes = check_program_hashes(config)

    # Build event ticker map for the two Component 3 held-out dates.
    events = {
        "2026-06-18": {"ticker": "KXHIGHLAX-26JUN18"},
        "2026-06-19": {"ticker": "KXHIGHLAX-26JUN19"},
    }
    raw_root = Path(config["data_directories"]["raw_root"])
    if not raw_root.is_absolute():
        raw_root = ROOT / raw_root
    collection = load_collection(Path(args.collection))
    verify_raw_payload_integrity(raw_root, collection)

    rows = build_candidate_rows(
        preds, events, raw_root,
        predictions_source_sha256=pred_sha,
        model_verdict_no_go_preserved=model_no_go_preserved,
        program_hashes=program_hashes,
        tolerance=args.tolerance,
        collection=collection,
    )

    outdir = Path(args.output_dir)
    outdir.mkdir(parents=True, exist_ok=True)
    cand_path = outdir / "candidate_table_canonical.csv"
    write_candidate_table(rows, cand_path)

    config_sha = file_sha256(Path(args.config))
    evaluator_program_sha = file_sha256(Path(__file__))
    # Use the collection's captured generated_utc so the transfer manifest is
    # byte-identical across evaluator re-runs (deterministic content-signed
    # outer hash; the collection timestamp is the stable data-capture time).
    generated_utc = collection.get("generated_utc") or utc_now()
    tm_path = outdir / "transfer_manifest_canonical.json"
    write_transfer_manifest(raw_root, collection, Path(args.collection), pred_sha,
                            program_hashes, config_sha, evaluator_program_sha,
                            tm_path, generated_utc)

    # Summary + row-key manifest (canonical key set)
    key_path = outdir / "canonical_key_manifest.json"
    selected = sum(1 for r in rows if not r["quote_exclusion_code"] and r["diagnostic_best_side"])
    from collections import Counter
    exc_counter = Counter(r.get("quote_exclusion_code") or "none" for r in rows)
    key_manifest = {
        "schema_version": 1,
        "expected_rows": EXPECTED_ROWS,
        "rows": len(rows),
        "keys": sorted(r["row_key"] for r in rows),
        "keys_count": len(set(r["row_key"] for r in rows)),
        "selected_with_quote": selected,
        "quote_excluded": dict(exc_counter),
        "model_verdict_preserved": model_no_go_preserved,
        "trade_action": core.NO_TRADE_ACTION,
    }
    key_path.write_text(json.dumps(key_manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    print(json.dumps({
        "rows": len(rows), "expected": EXPECTED_ROWS,
        "selected_with_quote": selected, "quote_excluded": dict(exc_counter),
        "candidate_csv": str(cand_path), "transfer_manifest": str(tm_path),
        "key_manifest": str(key_path),
    }, indent=2, sort_keys=True))
    return 0 if len(rows) == EXPECTED_ROWS else 1


if __name__ == "__main__":
    raise SystemExit(main())
