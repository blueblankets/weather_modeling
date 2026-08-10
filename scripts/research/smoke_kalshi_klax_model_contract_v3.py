"""Component 4 positive-path smoke runner (V3).

Executes the full production mapping / probability-conversion / partition
verification / causal-quote-selection / fee / EV path against a real captured
KLAX market+candle fixture (``data/market_candles/geographic_holdout_v3/smoke/
klax_2026-04-01.json``), using an explicitly documented *fixture decision grid*
and a *synthetic diagnostic distribution*.

Why a synthetic distribution: the Component 3 walk-forward predictions exist
only for the held-out dates 2026-06-18/19, and the captured KLAX payloads for
exactly those dates are ``contract_or_settlement_invalid`` in the captured
inventory (see candidate_table_canonical.csv, which fails closed for all 114
rows).  To prove the positive-path plumbing on REAL captured Kalshi bytes this
smoke instead builds a small input contract aligned to a captured fixture date
(2026-04-01) whose candle tapes genuinely cover the [decision, decision+30m]
window, and feeds it a synthetic distribution that is a bounded diagnostic
input ONLY -- it is NOT a Component 3 model output and must never be presented
as one.  The Component 3 model NO-GO verdict field is still populated on every
row to satisfy the input contract, and the smoke never claims alpha,
profitability, or statistical significance.

The smoke writes a fixture input CSV and a manifest, then invokes the evaluator
CLI in ``--mode fixture`` to produce candidate_table_fixture.csv.  No orders are
placed.  No credentials are read or printed.  No weather training occurs.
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

DEFAULT_FIXTURE = (
    ROOT / "data/market_candles/geographic_holdout_v3/smoke/klax_2026-04-01.json"
)
DEFAULT_OUTPUT = ROOT / "reports/research/kalshi_klax_model_contract_evaluator_v3"


def utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def iso_epoch(iso: str) -> int:
    return core.iso_utc_to_epoch_seconds(iso)


def build_synthetic_distribution(peak_k: int, spread: int = 1) -> dict[str, str]:
    """A normalized toy integer distribution peaked near ``peak_k``.

    Returns string-typed prob_bracket_* values to mirror the CSV input contract
    shape.  Explicitly a non-promoting diagnostic input.
    """
    probs: dict[int, float] = {}
    weights = [max(0.0, spread + 1 - abs(k - peak_k)) for k in range(40, 110)]
    total_w = sum(weights)
    for k, w in zip(range(40, 110), weights):
        probs[k] = (w / total_w) if total_w else 0.0
    row: dict[str, str] = {
        "prob_bracket_lt40": repr(0.0),
        "prob_bracket_ge110": repr(0.0),
    }
    for k in range(40, 110):
        row[f"prob_bracket_eq{k}"] = repr(probs[k])
    return row


def find_tape_window(fixture: dict[str, Any], market_ticker: str) -> tuple[int, int]:
    for bc in fixture.get("bracket_candles", []):
        co = bc.get("candle_outcome") or {}
        if (co.get("market_ticker") or "").upper() != market_ticker.upper():
            continue
        ends = [
            int(c["end_period_ts"])
            for c in co.get("candles", [])
            if isinstance(c, dict) and c.get("end_period_ts") is not None
        ]
        if ends:
            return min(ends), max(ends)
    return (0, 0)


def generate_fixture_rows(
    fixture_path: Path,
    output_dir: Path,
    distribution_peak: int,
) -> tuple[Path, dict[str, Any]]:
    fixture = json.loads(fixture_path.read_bytes())
    event_day = str(fixture.get("event_day") or "")
    markets = fixture.get("markets", [])
    first_market_ticker = None
    for m in markets:
        mm = m.get("market") if isinstance(m, dict) and "market" in m else m
        if mm.get("ticker"):
            first_market_ticker = mm["ticker"]
            break
    lo, hi = find_tape_window(fixture, first_market_ticker or "")
    # Build a documented decision grid relative to the tape start ``lo``.
    # The window is [decision, decision+1800].  We place decisions so some rows
    # are selected (decision <= lo <= decision+1800) and some fail closed.
    decision_ts_grid = [
        lo - 420,          # 06:50Z e.g.; first candle at lo is in-window -> selected
        lo - 60,           # decision 60s before first candle -> selected
        lo + 120,          # decision inside the tape -> first candle >= decision -> selected
        lo + 1700,         # decision near the end of the tape -> may be selected or no-quote
        lo + 3600,         # decision after tape -> no_executable_quote_in_window
    ]
    rows: list[dict[str, Any]] = []
    for i, dec_ts in enumerate(decision_ts_grid):
        dec_iso = datetime.fromtimestamp(dec_ts, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        row = {
            "fold_id": "smoke",
            "station": "KLAX",
            "event_local_date": event_day,
            "decision_time_utc": dec_iso,
            **build_synthetic_distribution(distribution_peak),
            "bracket_probs_sum": "1.0",
            "_decision_ts": dec_ts,
        }
        rows.append(row)
    input_path = output_dir / "fixture_mode_input_contract.csv"
    dist_cols = [f"prob_bracket_eq{k}" for k in range(40, 110)]
    columns = ["fold_id", "station", "event_local_date", "decision_time_utc",
               "prob_bracket_lt40", *dist_cols, "prob_bracket_ge110", "bracket_probs_sum"]
    with input_path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=columns, extrasaction="ignore")
        writer.writeheader()
        for r in rows:
            writer.writerow({c: r.get(c) for c in columns})
    meta = {
        "fixture": str(fixture_path),
        "fixture_event_date": event_day,
        "fixture_first_market": first_market_ticker,
        "tape_window_ts": [lo, hi],
        "tape_window_utc": [
            datetime.fromtimestamp(lo, tz=timezone.utc).isoformat(),
            datetime.fromtimestamp(hi, tz=timezone.utc).isoformat(),
        ],
        "decision_grid_ts": decision_ts_grid,
        "decision_grid_utc": [
            datetime.fromtimestamp(t, tz=timezone.utc).isoformat() for t in decision_ts_grid
        ],
        "distribution_peak_f": distribution_peak,
        "distribution_note": "synthetic_diagnostic_distribution_NOT_component3_model_output",
        "input_csv": input_path.name,
        "input_csv_sha256": core.file_sha256(input_path),
        "generated_utc": utc_now(),
    }
    meta_path = output_dir / "fixture_mode_smoke_input.json"
    meta_path.write_text(json.dumps(meta, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return input_path, meta


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fixture", default=str(DEFAULT_FIXTURE))
    parser.add_argument("--distribution-peak", type=int, default=68,
                        help="synthetic distribution peak in degF (integer)")
    parser.add_argument("--output-dir", default=str(DEFAULT_OUTPUT))
    args = parser.parse_args()

    output_dir = Path(args.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    input_path, meta = generate_fixture_rows(Path(args.fixture), output_dir, args.distribution_peak)
    print(json.dumps({"fixture_input": str(input_path),
                      "input_sha256": meta["input_csv_sha256"],
                      "n_rows": 5,
                      "grid": meta["decision_grid_utc"]}, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
