"""Component 4 canonical evaluator CLI (V3).

Consumes the Component 3 model's walk-forward predictions through an explicit
input contract, maps them onto real Kalshi KLAX daily-high markets discovered
from captured payload fixtures, converts the one-degree daily-max distribution
into per-contract YES probabilities with exact inclusive/exclusive bounds,
verifies the mapped markets partition the outcome space, selects a causal
delayed executable quote in the [decision, decision + 30-minute] window, prices
taker YES/NO sides with a pinned fee schedule, and emits a canonical candidate
table with exact keys, mapping/quote lineage, delay, fail-closed exclusion
codes, and the preserved Component 3 model NO-GO verdict on every row.

Run modes:

- ``--mode canonical``: use the Component 3 walk_forward_predictions.csv as the
  input contract and the real captured KLAX coverage inventory to resolve, per
  prediction row, whether a valid captured market payload exists for its
  (station, event_local_date).  For dates with no valid captured payload (the
  Component 3 held-out dates 2026-06-18/19 are ``contract_or_settlement_invalid``
  in the captured inventory) the evaluator fails closed and emits a candidate
  row with ``mapping_exclusion_code=no_captured_market_for_date``.  This proves
  the input contract + fail-closed mapping path with the real model output and
  the real capture inventory without fabricating a market for those dates.

- ``--mode fixture`` (also ``smoke_*.py``): run the positive-path plumbing on a
  real captured KLAX market+candle fixture (e.g. klax_2026-04-01.json) with an
  explicitly documented fixture decision grid and a non-promoting synthetic
  diagnostic distribution.  Uses the same production mapping / probability /
  quote-selection / fee / EV core functions against the real captured market and
  candle bytes.

No orders are placed.  No credentials are read or printed.  No weather training
is performed.  The Component 3 model MUST NOT be promoted: every candidate row
carries ``model_verdict_no_go_preserved`` derived from the model verdict file.
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))

import kalshi_klax_model_contract_evaluator_v3_core as core  # noqa: E402

DEFAULT_CONFIG = ROOT / "configs/kalshi_klax_model_contract_evaluator_v3.json"
DEFAULT_PREDICTIONS = (
    ROOT / "reports/research/intraday_probability_model_v1/walk_forward_predictions.csv"
)
DEFAULT_MODEL_MANIFEST = (
    ROOT / "reports/research/intraday_probability_model_v1/model_manifest.json"
)
DEFAULT_MODEL_VERDICT = (
    ROOT / "reports/research/intraday_probability_model_v1/verdict.json"
)
DEFAULT_COVERAGE = (
    ROOT
    / "data/market_candles/geographic_holdout_v3/geographic_holdout_v3_coverage.csv"
)
DEFAULT_FIXTURE = (
    ROOT / "data/market_candles/geographic_holdout_v3/smoke/klax_2026-04-01.json"
)
DEFAULT_OUTPUT = ROOT / "reports/research/kalshi_klax_model_contract_evaluator_v3"

FEE_RATE = 0.07
MIN_DELAY = 0
MAX_DELAY = 1800
MODEL_NO_GO_VERDICT = "NO-GO_FOR_STATISTICAL_EVALUATION"


def utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def load_config(path: Path) -> dict[str, Any]:
    cfg = json.loads(path.read_text(encoding="utf-8"))
    if cfg.get("name") != "kalshi_klax_model_contract_evaluator_v3":
        raise ValueError("not the kalshi_klax_model_contract_evaluator_v3 config")
    if cfg.get("station") != "KLAX":
        raise ValueError("config station must be KLAX")
    return cfg


# --------------------------------------------------------------------------- #
# Prediction input contract
# --------------------------------------------------------------------------- #


def load_predictions(path: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    with path.open("r", encoding="utf-8", newline="") as fh:
        reader = csv.DictReader(fh)
        cols = set(reader.fieldnames or [])
        required = {
            "fold_id", "station", "event_local_date", "decision_time_utc",
            "prob_bracket_lt40", "prob_bracket_ge110", "bracket_probs_sum",
        }
        missing = required - cols
        if missing:
            raise ValueError(f"predictions CSV missing required columns: {sorted(missing)}")
        for row in reader:
            rows.append(dict(row))
    return rows


def load_model_verdict_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def prediction_distribution_ok(pred: dict[str, Any], tolerance: float = 1e-6) -> bool:
    total = 0.0
    for k in range(core.DIST_LOWER, core.DIST_UPPER + 1):
        v = core.numeric(pred.get(f"prob_bracket_eq{k}"))
        if v is None:
            return False
        total += v
    below = core.numeric(pred.get(core.TAIL_BELOW))
    above = core.numeric(pred.get(core.TAIL_ABOVE))
    if below is None or above is None:
        return False
    total += below + above
    return abs(total - 1.0) <= tolerance


# --------------------------------------------------------------------------- #
# Captured KLAX coverage + fixtures
# --------------------------------------------------------------------------- #


def load_klaX_coverage(path: Path) -> dict[str, str]:
    """Map (event_date) -> validation status for KLAX/KXHIGHLAX captures."""
    result: dict[str, str] = {}
    with path.open("r", encoding="utf-8", newline="") as fh:
        reader = csv.DictReader(fh)
        for row in reader:
            if row.get("station") != "KLAX" or row.get("series_ticker") != "KXHIGHLAX":
                continue
            evdate = (row.get("event_date") or "").strip()
            result[evdate] = (row.get("status") or "").strip()
    return result


def list_fixture_dates(fixtures_dir: Path) -> dict[str, Path]:
    """Discover captured KLAX fixtures keyed by event date."""
    out: dict[str, Path] = {}
    if not fixtures_dir.exists():
        return out
    for p in fixtures_dir.glob("*_*.json"):
        # filenames like klax_2026-04-01.json
        parts = p.stem.split("_")
        if len(parts) == 2 and parts[0].lower() == "klax":
            try:
                datetime.fromisoformat(parts[1])
            except ValueError:
                continue
            out[parts[1]] = p
    return out


def load_fixture(path: Path) -> dict[str, Any]:
    return json.loads(path.read_bytes())


def fixture_market_records(fixture: dict[str, Any]) -> list[dict[str, Any]]:
    markets: list[dict[str, Any]] = []
    for m in fixture.get("markets", []):
        mm = m.get("market") if isinstance(m, dict) and "market" in m else m
        markets.append(mm)
    return markets


def fixture_candle_tape(fixture: dict[str, Any], market_ticker: str) -> list[dict[str, Any]]:
    for bc in fixture.get("bracket_candles", []):
        co = bc.get("candle_outcome") or {}
        if (co.get("market_ticker") or "").upper() == market_ticker.upper():
            return [c for c in co.get("candles", []) if isinstance(c, dict)]
    return []


def fixture_candle_retrieved_at(fixture: dict[str, Any], market_ticker: str) -> str:
    for bc in fixture.get("bracket_candles", []):
        co = bc.get("candle_outcome") or {}
        if (co.get("market_ticker") or "").upper() == market_ticker.upper():
            return str(co.get("candle_retrieved_at_utc") or "")
    return ""


# --------------------------------------------------------------------------- #
# Mapping: predictions -> captured fixtures
# --------------------------------------------------------------------------- #


def concat_exclusion(prefix: str, suffix: str) -> str:
    return f"{prefix}:{suffix}" if suffix else prefix


def build_candidate_rows_from_fixture(
    preds: list[dict[str, Any]],
    fixture: dict[str, Any],
    *,
    prediction_source_sha256: str,
    model_verdict_no_go_preserved: bool,
    fixture_event_date: str,
    fee_rate: float,
    min_delay: int,
    max_delay: int,
) -> list[dict[str, Any]]:
    """Run the full mapping on prediction rows whose event_local_date matches
    the fixture event date.  Rows for other dates are fail-closed with a clear
    date-mismatch exclusion.  Returns canonical candidate-row dicts."""
    rows: list[dict[str, Any]] = []
    market_records = fixture_market_records(fixture)
    candle_tape_by_ticker: dict[str, list[dict[str, Any]]] = {}
    candle_retrieved_at: dict[str, str] = {}
    for m in market_records:
        ticker = m.get("ticker") or ""
        candle_tape_by_ticker[ticker] = fixture_candle_tape(fixture, ticker)
        candle_retrieved_at[ticker] = fixture_candle_retrieved_at(fixture, ticker)
    for pred in preds:
        if pred.get("event_local_date") != fixture_event_date:
            rows.append(_fail_closed_mapping_row(
                pred, prediction_source_sha256, model_verdict_no_go_preserved,
                "date_mismatch_with_captured_fixture",
            ))
            continue
        station = pred.get("station")
        if station != "KLAX":
            rows.append(_fail_closed_mapping_row(pred, prediction_source_sha256, model_verdict_no_go_preserved, "station_mismatch"))
            continue
        if not prediction_distribution_ok(pred):
            rows.append(_fail_closed_mapping_row(pred, prediction_source_sha256, model_verdict_no_go_preserved, "distribution_does_not_sum_to_one"))
            continue
        dist = core.model_bucket_probabilities(pred)
        decision_ts = core.iso_utc_to_epoch_seconds(pred["decision_time_utc"])
        # partition verification across the full ladder
        counts: dict[str, float] = {}
        row_meta: list[dict[str, Any]] = []
        for m in market_records:
            try:
                spec = core.bracket_spec(m)
            except ValueError as exc:
                row_meta.append({"m": m, "excl": concat_exclusion("no_bracket_edge", str(exc))})
                continue
            if not core.is_terminal_status(m.get("status")):
                row_meta.append({"m": m, "excl": "not_terminal_for_mapping_lineage"})
                continue
            try:
                p_yes, exact = core.contract_yes_probability(spec, dist)
            except ValueError as exc:
                row_meta.append({"m": m, "excl": concat_exclusion("probability_conversion_error", str(exc))})
                continue
            counts[spec.ticker] = p_yes
            row_meta.append({"m": m, "yes": p_yes, "exact": exact})
        partition_ok, partition_sum = core.partition_mapped_probabilities(counts)
        uncovered_tail = _uncovered_tail(counts, partition_sum)
        for entry in row_meta:
            m = entry["m"]
            spec = core.bracket_spec(m)
            ticker = spec.ticker
            pred_prob = entry.get("yes", None)
            if pred_prob is None:
                rows.append(_row_from_mapping_exclusion(pred, m, spec, entry["excl"], prediction_source_sha256, model_verdict_no_go_preserved, partition_sum, uncovered_tail, decision_ts, candle_retrieved_at.get(ticker, "")))
                continue
            rows.append(_row_from_market(pred, m, spec, pred_prob, partition_ok, partition_sum, uncovered_tail, candle_tape_by_ticker.get(ticker, []), decision_ts, prediction_source_sha256, model_verdict_no_go_preserved, fee_rate, min_delay, max_delay, candle_retrieved_at.get(ticker, "")))
    return rows


def _fail_closed_mapping_row(
    pred: dict[str, Any],
    prediction_source_sha256: str,
    model_verdict_no_go: bool,
    reason: str,
) -> dict[str, Any]:
    return {
        "_kind": "mapping_fail_closed",
        "pred": pred,
        "prediction_source_sha256": prediction_source_sha256,
        "model_verdict_no_go_preserved": model_verdict_no_go,
        "reason": reason,
    }


def _uncovered_tail(counts: dict[str, float], partition_sum: float) -> str:
    # The ladder in the captured fixture is exhaustive (sum ~1). Record explicit
    # uncovered tails: any probability mass not covered by the mapped markets.
    covered = sum(counts.values())
    uncovered = 1.0 - covered
    if abs(uncovered) <= 1e-9:
        return "none"
    return f"uncovered_mass={uncovered:.12f}"


def _row_from_mapping_exclusion(
    pred, m, spec, excl, prediction_source_sha256, model_verdict_no_go,
    partition_sum, uncovered_tail, decision_ts, source_availability_utc,
) -> dict[str, Any]:
    base = _candidate_base(pred, m, spec, prediction_source_sha256, model_verdict_no_go,
                           partition_sum, uncovered_tail, source_availability_utc)
    base["mapping_code"] = "mapped_market_but_excluded"
    base["mapping_exclusion_code"] = excl
    base["model_yes_probability"] = None
    base["selected_quote_time_utc"] = None
    base["delay_seconds"] = None
    base["quote_exclusion_code"] = "mapping_excluded"
    base["recommended_side"] = None
    base["executable_price"] = None
    base["trade_fee"] = None
    base["entry_cost"] = None
    base["gross_ev"] = None
    base["net_ev"] = None
    base["maker_side"] = None
    base["maker_passive_price"] = None
    base["maker_note"] = None
    return base


def _row_from_market(
    pred, m, spec, pred_prob, partition_ok, partition_sum, uncovered_tail,
    tape, decision_ts, prediction_source_sha256,
    model_verdict_no_go, fee_rate, min_delay, max_delay, source_availability_utc,
) -> dict[str, Any]:
    base = _candidate_base(pred, m, spec, prediction_source_sha256, model_verdict_no_go,
                           partition_sum, uncovered_tail, source_availability_utc)
    base["mapping_code"] = "mapped_ok" if partition_ok else "mapped_but_partition_failed"
    base["mapping_exclusion_code"] = "" if partition_ok else "partition_not_exact"
    base["model_yes_probability"] = pred_prob
    base["source_availability_utc"] = source_availability_utc
    out = core.select_executable_quote(tape, decision_ts, min_delay, max_delay)
    if out.quote is not None:
        q = out.quote
        base["selected_quote_time_utc"] = datetime.fromtimestamp(q.selected_quote_ts, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        base["delay_seconds"] = q.delay_seconds
        base["quote_exclusion_code"] = ""
        base["yes_bid"] = q.yes_bid
        base["yes_ask"] = q.yes_ask
        base["yes_mid"] = q.mid
        ref_count = int(core.numeric(pred.get("bracket_probs_sum")) or 0)
        reference_prob = pred_prob
        # Choose taker side with larger positive net EV; if neither, default YES.
        yes_side = core.executable_side(q, "yes", fee_rate)
        no_side = core.executable_side(q, "no", fee_rate)
        yes_ev = core.ev_diagnostics(reference_prob, "yes", yes_side.executable_price, yes_side.trade_fee)
        no_ev = core.ev_diagnostics(reference_prob, "no", no_side.executable_price, no_side.trade_fee)
        if no_ev["net_ev"] > yes_ev["net_ev"]:
            chosen, ev = no_side, no_ev
            side_name = "no"
        else:
            chosen, ev = yes_side, yes_ev
            side_name = "yes"
        maker_pq = core.marketable_no_price(q) if side_name == "yes" else core.marketable_yes_price(q)
        base["recommended_side"] = chosen.side
        base["executable_price"] = chosen.executable_price
        base["trade_fee"] = chosen.trade_fee
        base["entry_cost"] = chosen.entry_cost
        base["gross_ev"] = ev["gross_ev"]
        base["net_ev"] = ev["net_ev"]
        base["maker_side"] = "no" if side_name == "yes" else "yes"
        base["maker_passive_price"] = maker_pq
        base["maker_note"] = "maker_passive_diagnostic_only;not_assumed_to_fill"
        base["_ref_count"] = ref_count
    else:
        base["selected_quote_time_utc"] = None
        base["delay_seconds"] = None
        base["quote_exclusion_code"] = out.exclusion_code
        base["yes_bid"] = None
        base["yes_ask"] = None
        base["yes_mid"] = None
        base["recommended_side"] = None
        base["executable_price"] = None
        base["trade_fee"] = None
        base["entry_cost"] = None
        base["gross_ev"] = None
        base["net_ev"] = None
        base["maker_side"] = None
        base["maker_passive_price"] = None
        base["maker_note"] = None
    return base


def _candidate_base(
    pred, m, spec, prediction_source_sha256, model_verdict_no_go,
    partition_sum, uncovered_tail, source_availability_utc,
) -> dict[str, Any]:
    return {
        "fold_id": int(core.numeric(pred.get("fold_id")) or -1),
        "station": pred.get("station"),
        "event_local_date": pred.get("event_local_date"),
        "decision_time_utc": pred.get("decision_time_utc"),
        "model_verdict_no_go_preserved": model_verdict_no_go,
        "prediction_source_sha256": prediction_source_sha256,
        "event_ticker": spec.event_ticker,
        "market_ticker": spec.ticker,
        "strike_type": spec.strike_type,
        "floor_strike": spec.floor_strike,
        "cap_strike": spec.cap_strike,
        "contract_title": str(m.get("title") or ""),
        "contract_sub_title": str(m.get("yes_sub_title") or m.get("sub_title") or ""),
        "contract_rules_primary_sha256": core.object_sha256(str(m.get("rules_primary") or "")),
        "contract_close_time": str(m.get("close_time") or ""),
        "contract_yes_condition": _yes_condition_text(spec),
        "mapping_code": "",
        "mapping_exclusion_code": "",
        "model_yes_probability": None,
        "partition_sum_represented": partition_sum,
        "partition_uncovered_tail": uncovered_tail,
        "selected_quote_time_utc": None,
        "delay_seconds": None,
        "source_availability_utc": source_availability_utc,
        "quote_exclusion_code": "",
        "yes_bid": None,
        "yes_ask": None,
        "yes_mid": None,
        "recommended_side": None,
        "executable_price": None,
        "trade_fee": None,
        "entry_cost": None,
        "gross_ev": None,
        "net_ev": None,
        "maker_side": None,
        "maker_passive_price": None,
        "maker_note": None,
        "row_key": _row_key(pred, m),
    }


def _yes_condition_text(spec: core.BracketSpec) -> str:
    s = spec.strike_type.lower()
    if s == "between":
        return f"YES iff {spec.floor_strike:g} <= T <= {spec.cap_strike:g}"
    if s in {"greater", "floor"}:
        return f"YES iff T > {spec.floor_strike:g}  (integer T >= {spec.floor_strike + 1:g})"
    if s in {"less", "cap"}:
        return f"YES iff T < {spec.cap_strike:g}  (integer T <= {spec.cap_strike - 1:g})"
    if s == "range":
        return f"YES iff T >= {spec.floor_strike:g}"
    return f"strike_type={spec.strike_type}"


def _row_key(pred: dict[str, Any], m: dict[str, Any]) -> str:
    market_ticker = m.get("ticker") or m.get("market_ticker") or ""
    return f"{pred.get('event_local_date')}|{pred.get('station')}|{pred.get('decision_time_utc')}|{market_ticker}"


# --------------------------------------------------------------------------- #
# Canonical-mode evaluation over the captured coverage inventory
# --------------------------------------------------------------------------- #


def canonical_rows_for_coverage(
    preds: list[dict[str, Any]],
    coverage: dict[str, str],
    *,
    prediction_source_sha256: str,
    model_verdict_no_go_preserved: bool,
) -> list[dict[str, Any]]:
    """For each prediction row, resolve whether a valid captured KLAX market
    payload exists for its event_local_date.  Dates absent or invalid in the
    coverage inventory produce a fail-closed mapping row."""
    rows: list[dict[str, Any]] = []
    for pred in preds:
        evdate = pred.get("event_local_date")
        status = coverage.get(evdate)
        if status is None:
            rows.append(_fail_closed_mapping_row(pred, prediction_source_sha256, model_verdict_no_go_preserved, "no_captured_market_for_date"))
            continue
        if status != "complete":
            rows.append(_fail_closed_mapping_row(pred, prediction_source_sha256, model_verdict_no_go_preserved, f"no_captured_market_for_date:{status}"))
            continue
        rows.append(_fail_closed_mapping_row(pred, prediction_source_sha256, model_verdict_no_go_preserved, "valid_capture_present_but_fixture_not_bound"))
    return rows


def materialize_rows(
    raw_rows: list[dict[str, Any]],
    *,
    prediction_source_sha256: str,
    model_verdict_no_go_preserved: bool,
) -> list[dict[str, Any]]:
    """Convert internal row representations (mapping-fail-closed wrappers,
    full dicts) into canonical candidate-table dicts."""
    out: list[dict[str, Any]] = []
    for r in raw_rows:
        if r.get("_kind") == "mapping_fail_closed":
            out.append(_materialize_fail_closed(r))
            continue
        if "row_key" in r:
            rr = dict(r)
            rr["model_verdict_no_go_preserved"] = bool(model_verdict_no_go_preserved)
            rr["prediction_source_sha256"] = prediction_source_sha256
            out.append(rr)
            continue
        raise ValueError("internal row without recognizable shape")
    return out


def _materialize_fail_closed(r: dict[str, Any]) -> dict[str, Any]:
    pred = r["pred"]
    return {
        "fold_id": int(core.numeric(pred.get("fold_id")) or -1),
        "station": pred.get("station"),
        "event_local_date": pred.get("event_local_date"),
        "decision_time_utc": pred.get("decision_time_utc"),
        "model_verdict_no_go_preserved": bool(r.get("model_verdict_no_go_preserved")),
        "prediction_source_sha256": r.get("prediction_source_sha256"),
        "event_ticker": "",
        "market_ticker": "",
        "strike_type": "",
        "floor_strike": None,
        "cap_strike": None,
        "contract_title": "",
        "contract_sub_title": "",
        "contract_rules_primary_sha256": "",
        "contract_close_time": "",
        "contract_yes_condition": "",
        "mapping_code": "mapping_fail_closed",
        "mapping_exclusion_code": r.get("reason"),
        "model_yes_probability": None,
        "partition_sum_represented": None,
        "partition_uncovered_tail": "",
        "selected_quote_time_utc": None,
        "delay_seconds": None,
        "source_availability_utc": "",
        "quote_exclusion_code": "mapping_excluded",
        "yes_bid": None,
        "yes_ask": None,
        "yes_mid": None,
        "recommended_side": None,
        "executable_price": None,
        "trade_fee": None,
        "entry_cost": None,
        "gross_ev": None,
        "net_ev": None,
        "maker_side": None,
        "maker_passive_price": None,
        "maker_note": None,
        "row_key": f"{pred.get('event_local_date')}|{pred.get('station')}|{pred.get('decision_time_utc')}|(no_market)",
    }


CANDIDATE_COLUMNS = [
    "row_key", "fold_id", "station", "event_local_date", "decision_time_utc",
    "model_verdict_no_go_preserved", "prediction_source_sha256",
    "event_ticker", "market_ticker", "strike_type", "floor_strike", "cap_strike",
    "contract_title", "contract_sub_title", "contract_rules_primary_sha256", "contract_close_time",
    "contract_yes_condition", "mapping_code", "mapping_exclusion_code",
    "model_yes_probability", "partition_sum_represented", "partition_uncovered_tail",
    "selected_quote_time_utc", "delay_seconds", "source_availability_utc", "quote_exclusion_code",
    "yes_bid", "yes_ask", "yes_mid",
    "recommended_side", "executable_price", "trade_fee", "entry_cost", "gross_ev", "net_ev",
    "maker_side", "maker_passive_price", "maker_note",
]


def write_candidates(path: Path, rows: list[dict[str, Any]], columns: list[str]) -> None:
    with path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=columns, extrasaction="ignore")
        writer.writeheader()
        for r in rows:
            writer.writerow({c: r.get(c) for c in columns})


# --------------------------------------------------------------------------- #
# Manifest + report
# --------------------------------------------------------------------------- #


def summarize_rows(rows: list[dict[str, Any]]) -> dict[str, Any]:
    total = len(rows)
    selected = sum(1 for r in rows if r.get("quote_exclusion_code", "") == "" and r.get("recommended_side"))
    mapped_no_quote = sum(
        1 for r in rows
        if r.get("mapping_code", "").startswith("mapped") and (r.get("quote_exclusion_code") or "") != ""
    )
    mapping_excluded = sum(1 for r in rows if r.get("mapping_code", "") == "mapping_fail_closed")
    excl_counts: dict[str, int] = {}
    for r in rows:
        code = r.get("mapping_exclusion_code") or (r.get("quote_exclusion_code") or "")
        if r.get("mapping_code", "").startswith("mapped") and r.get("quote_exclusion_code"):
            code = "quote:" + str(r.get("quote_exclusion_code"))
        elif r.get("mapping_code", "").startswith("mapped") and not r.get("mapping_exclusion_code"):
            code = "mapped_ok"
        excl_counts[code] = excl_counts.get(code, 0) + 1
    model_promoted = sum(1 for r in rows if not bool(r.get("model_verdict_no_go_preserved")))
    return {
        "total_rows": total,
        "selected_with_quote": selected,
        "mapped_but_no_quote": mapped_no_quote,
        "mapping_fail_closed": mapping_excluded,
        "model_no_go_promoted_count": model_promoted,
        "exclusion_counts": dict(sorted(excl_counts.items())),
    }


def write_manifest(path: Path, manifest: dict[str, Any]) -> None:
    path.write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def build_coverage_transfer_manifest(coverage_path: Path) -> dict[str, Any]:
    """Requirement 7 (canonical mode): reference the real captured KLAX
    coverage inventory that drives the fail-closed date mapping."""
    raw_bytes = coverage_path.read_bytes()
    return {
        "schema_version": 1,
        "component": "kalshi_klax_model_contract_evaluator_v3",
        "transfer_source": "real_captured_api_payload_coverage_inventory",
        "coverage_path": str(coverage_path),
        "coverage_file_bytes": len(raw_bytes),
        "coverage_file_sha256": core.file_sha256(coverage_path),
        "note": ("This inventory enumerates, per KLAX/KXHIGHLAX event date, whether a valid "
                 "captured market payload exists (status 'complete') or is invalid. The "
                 "Component 3 held-out dates 2026-06-18/19 are recorded as "
                 "contract_or_settlement_invalid, so the evaluator fails closed on mapping."),
    }


def build_fixture_transfer_manifest(fixture: dict[str, Any], fixture_path: Path) -> dict[str, Any]:
    """Requirement 7: raw GCS/API transfer manifest for the captured fixture.

    Lists each source unit (market-record enumeration pages and the per-market
    candlestick tapes) with its exact source URI/request identity, retrieval
    time, immutable payload hash, event body bytes, and the local file's
    SHA-256/bytes.  No availability timestamp is ever invented: every timestamp
    comes from the captured payload itself.
    """
    source_units: list[dict[str, Any]] = []
    # Enumeration pages that produced the discovered market records.
    for p in fixture.get("enumeration_pages", []):
        if not isinstance(p, dict):
            continue
        payload = p.get("payload") or {}
        source_units.append(
            {
                "kind": "market_enumeration_page",
                "source_endpoint": str(p.get("endpoint") or ""),
                "request_params": p.get("request_params") or {},
                "retrieved_at_utc": str(p.get("retrieved_at_utc") or ""),
                "response_payload_sha256": str(p.get("payload_sha256") or ""),
                "markets_in_page": len(payload.get("markets", []) or []),
                "page_number": p.get("page_number"),
                "local_source_unit_chars": len(canon_json_bytes(payload)) if payload else 0,
            }
        )
    # Per-market candlestick tapes.
    for bc in fixture.get("bracket_candles", []):
        co = bc.get("candle_outcome") or {}
        candle_payload_sha256 = str(co.get("candle_payload_sha256") or "")
        source_units.append(
            {
                "kind": "candlestick_tape",
                "market_ticker": str(co.get("market_ticker") or ""),
                "source_endpoint": str(co.get("candle_source_endpoint") or ""),
                "request_params": co.get("request_params") or {},
                "retrieved_at_utc": str(co.get("candle_retrieved_at_utc") or ""),
                "response_payload_sha256": candle_payload_sha256,
                "num_candles": len(co.get("candles", []) or []),
            }
        )
    raw_bytes = fixture_path.read_bytes()
    return {
        "schema_version": 1,
        "component": "kalshi_klax_model_contract_evaluator_v3",
        "transfer_source": "real_captured_api_payload_fixture",
        "fixture_path": str(fixture_path),
        "fixture_file_bytes": len(raw_bytes),
        "fixture_file_sha256": core.file_sha256(fixture_path),
        "fixture_retrieved_at_utc": str(fixture.get("retrieved_at_utc") or ""),
        "station": str(fixture.get("station") or ""),
        "series_ticker": str(fixture.get("series_ticker") or ""),
        "event_day": str(fixture.get("event_day") or ""),
        "api_host": "api.elections.kalshi.com/trade-api/v2",
        "no_availability_timestamp_invented": True,
        "source_units": source_units,
    }


def canon_json_bytes(value: Any) -> bytes:
    return core.canonical_json_bytes(value)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=["canonical", "fixture"], default="canonical")
    parser.add_argument("--config", default=str(DEFAULT_CONFIG))
    parser.add_argument("--predictions", default=str(DEFAULT_PREDICTIONS))
    parser.add_argument("--model-manifest", default=str(DEFAULT_MODEL_MANIFEST))
    parser.add_argument("--model-verdict", default=str(DEFAULT_MODEL_VERDICT))
    parser.add_argument("--coverage", default=str(DEFAULT_COVERAGE))
    parser.add_argument("--fixture", default=str(DEFAULT_FIXTURE))
    parser.add_argument("--output-dir", default=str(DEFAULT_OUTPUT))
    args = parser.parse_args()

    cfg = load_config(Path(args.config))
    # Pinned from config guardrails: fee rate and window from this file.
    configured_fee = core.numeric(cfg.get("fee", {}).get("rate"))
    if configured_fee is None or abs(configured_fee - FEE_RATE) > 1e-12:
        raise ValueError("config fee rate must match the pinned FEE_RATE=0.07")
    preds = load_predictions(Path(args.predictions))
    model_manifest = json.loads(Path(args.model_manifest).read_text(encoding="utf-8"))
    verdict = load_model_verdict_json(Path(args.model_verdict))
    model_verdict_str = str(verdict.get("verdict") or model_manifest.get("verdict") or "")
    model_no_go = model_verdict_str == MODEL_NO_GO_VERDICT
    if not model_no_go:
        print("WARNING: model verdict is not the expected NO-GO string; failing closed.")
        model_no_go = False
    prediction_source_sha256 = str(model_manifest.get("sha256_bindings", {}).get("predictions_csv")
                                   or core.file_sha256(Path(args.predictions)))
    predictions_raw_sha256 = core.file_sha256(Path(args.predictions))

    if args.mode == "canonical":
        coverage = load_klaX_coverage(Path(args.coverage))
        raw = canonical_rows_for_coverage(
            preds, coverage,
            prediction_source_sha256=prediction_source_sha256,
            model_verdict_no_go_preserved=model_no_go,
        )
        rows = materialize_rows(raw, prediction_source_sha256=prediction_source_sha256,
                                model_verdict_no_go_preserved=model_no_go)
        fixture_event_date = ""
        transfer_manifest = build_coverage_transfer_manifest(Path(args.coverage))
    else:
        fixture = load_fixture(Path(args.fixture))
        fixture_event_date = str(fixture.get("event_day") or "")
        raw = build_candidate_rows_from_fixture(
            preds, fixture,
            prediction_source_sha256=prediction_source_sha256,
            model_verdict_no_go_preserved=model_no_go,
            fixture_event_date=fixture_event_date,
            fee_rate=FEE_RATE, min_delay=MIN_DELAY, max_delay=MAX_DELAY,
        )
        rows = materialize_rows(raw, prediction_source_sha256=prediction_source_sha256,
                                model_verdict_no_go_preserved=model_no_go)
        transfer_manifest = build_fixture_transfer_manifest(fixture, Path(args.fixture))

    output_dir = Path(args.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    candidates_path = output_dir / ("candidate_table_" + args.mode + ".csv")
    write_candidates(candidates_path, rows, CANDIDATE_COLUMNS)
    summary = summarize_rows(rows)
    # Deterministic artifact hashes
    candidates_sha = core.file_sha256(candidates_path)

    manifest = {
        "schema_version": 1,
        "component": "kalshi_klax_model_contract_evaluator_v3",
        "mode": args.mode,
        "generated_utc": utc_now(),
        "policy_path": str(Path(args.config)),
        "policy_sha256": core.normalized_file_sha256(Path(args.config)),
        "predictions_path": str(Path(args.predictions)),
        "predictions_raw_sha256": predictions_raw_sha256,
        "prediction_source_sha256_bound": prediction_source_sha256,
        "model_verdict": model_verdict_str,
        "model_no_go_preserved_everywhere": summary["model_no_go_promoted_count"] == 0,
        "fixture_path": str(Path(args.fixture)) if args.mode == "fixture" else "",
        "fixture_event_date": fixture_event_date,
        "fee_rate": FEE_RATE,
        "min_delay_seconds": MIN_DELAY,
        "max_delay_seconds": MAX_DELAY,
        "candidates_csv": candidates_path.name,
        "candidates_csv_sha256": candidates_sha,
        "implementer_hashes_normalized_sha256": {
            "core": core.normalized_file_sha256(Path(__file__).parent / "kalshi_klax_model_contract_evaluator_v3_core.py"),
            "cli": core.normalized_file_sha256(Path(__file__)),
        },
        "stats": summary,
        "guardrails": {
            "no_live_orders": True,
            "no_pnl": True,
            "no_profitability_claim": True,
            "model_not_promoted": summary["model_no_go_promoted_count"] == 0,
        },
    }
    manifest_path = output_dir / f"candidate_manifest_{args.mode}.json"
    write_manifest(manifest_path, manifest)
    transfer_path = None
    if transfer_manifest is not None:
        transfer_path = output_dir / f"transfer_manifest_{args.mode}.json"
        write_manifest(transfer_path, transfer_manifest)
        manifest["transfer_manifest"] = transfer_path.name
        manifest["transfer_manifest_sha256"] = core.file_sha256(transfer_path)
        write_manifest(manifest_path, manifest)
    print(json.dumps({"mode": args.mode, "fixture_event_date": fixture_event_date,
                      "stats": summary, "candidates_csv": str(candidates_path),
                      "candidates_csv_sha256": candidates_sha,
                      "transfer_manifest": str(transfer_path) if transfer_path else None},
                     indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
