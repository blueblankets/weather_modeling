"""Mechanism diagnostics for the sealed recovered-candle benchmark V2."""

from __future__ import annotations

import argparse
import csv
import gzip
import json
import math
from collections import defaultdict
from pathlib import Path
from statistics import mean
from typing import Any

import benchmark_lav_vs_kalshi_v2 as base


def grouped(rows: list[dict[str, str]], field: str) -> dict[str, list[dict[str, str]]]:
    output: dict[str, list[dict[str, str]]] = defaultdict(list)
    for row in rows:
        output[row[field]].append(row)
    return dict(output)


def error_band(value: float) -> str:
    value = abs(value)
    if value <= 0.5:
        return "abs_le_0.5F"
    if value <= 1.0:
        return "abs_gt_0.5_to_1F"
    if value <= 2.0:
        return "abs_gt_1_to_2F"
    return "abs_gt_2F"


def ceiling(scale: float, tail: bool) -> float:
    if tail:
        return 1.0
    return base.stable_sigmoid(1.0 / scale) - base.stable_sigmoid(-1.0 / scale)


def summarize(rows: list[dict[str, str]]) -> dict[str, Any]:
    c1_rps = base.equal_station_event_mean(rows, "c1_rps")
    market_rps = base.equal_station_event_mean(rows, "market_rps")
    c0_rps = base.equal_station_event_mean(rows, "c0_rps")
    event_differences: dict[tuple[str, str], dict[str, list[float]]] = defaultdict(
        lambda: {"c1_market": [], "c1_c0": []}
    )
    for row in rows:
        key = (row["station"], row["event_local_date"])
        event_differences[key]["c1_market"].append(float(row["c1_minus_market_rps"]))
        event_differences[key]["c1_c0"].append(float(row["c1_minus_c0_rps"]))
    return {
        "rows": len(rows),
        "station_dates": len({(row["station"], row["event_local_date"]) for row in rows}),
        "c0_rps": c0_rps,
        "c1_rps": c1_rps,
        "market_rps": market_rps,
        "market_rps_reduction_vs_c1_fraction": (c1_rps - market_rps) / c1_rps,
        "c1_minus_c0_rps": base.equal_station_event_mean(rows, "c1_minus_c0_rps"),
        "c1_minus_market_rps": base.equal_station_event_mean(rows, "c1_minus_market_rps"),
        "market_better_rps_row_fraction": mean(float(row["c1_minus_market_rps"]) > 0 for row in rows),
        "market_better_rps_station_date_fraction": mean(
            mean(values["c1_market"]) > 0 for values in event_differences.values()
        ),
        "c1_better_c0_rps_row_fraction": mean(float(row["c1_minus_c0_rps"]) < 0 for row in rows),
        "c1_better_c0_rps_station_date_fraction": mean(
            mean(values["c1_c0"]) < 0 for values in event_differences.values()
        ),
        "c1_winning_probability": base.equal_station_event_mean(rows, "c1_winning_probability"),
        "market_winning_probability": base.equal_station_event_mean(rows, "market_winning_probability"),
        "c1_correct_bracket": base.equal_station_event_mean(rows, "c1_correct_bracket"),
        "market_correct_bracket": base.equal_station_event_mean(rows, "market_correct_bracket"),
        "c1_entropy": base.equal_station_event_mean(rows, "c1_entropy"),
        "market_entropy": base.equal_station_event_mean(rows, "market_entropy"),
        "c1_center_mae_f": base.equal_station_event_mean(rows, "c1_center_abs_error_f"),
        "c1_center_bias_f": base.equal_station_event_mean(rows, "c1_center_error_f"),
        "c1_scale_f": base.equal_station_event_mean(rows, "c1_scale_f"),
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--repo", type=Path, default=Path.cwd())
    args = parser.parse_args()
    repo = args.repo.resolve()
    report = repo / base.REPORT_DIR
    coverage = json.loads((report / "COVERAGE.json").read_text(encoding="utf-8"))
    paired = report / "paired_scores_v2.csv.gz"
    base.require_hash(paired, coverage["paired_scores"]["sha256"])
    with gzip.open(paired, "rt", encoding="utf-8", newline="") as handle:
        all_rows = list(csv.DictReader(handle))
    rows = [
        row for row in all_rows
        if row["availability_lag_minutes"] == "30" and row["primary_15m_eligible"] == "1"
    ]
    if len(rows) != coverage["modes"]["primary_forward_complete_15m"]["30"]["eligible_decisions"]:
        raise base.BenchmarkError("primary row count mismatch")
    for row in rows:
        row["c1_center_abs_error_f"] = str(abs(float(row["c1_center_error_f"])))
        row["center_error_band"] = error_band(float(row["c1_center_error_f"]))
        cap = ceiling(float(row["c1_scale_f"]), row["winner_is_tail"] == "1")
        row["c1_winner_probability_ceiling"] = str(cap)
        row["market_exceeds_c1_ceiling"] = str(int(float(row["market_winning_probability"]) > cap))

    interior = [row for row in rows if row["winner_is_tail"] == "0"]
    late = [row for row in rows if row["decision_local_time_bin"] == "14_or_later"]
    late_interior = [row for row in late if row["winner_is_tail"] == "0"]
    by_time = {name: summarize(values) for name, values in sorted(grouped(rows, "decision_local_time_bin").items())}
    by_station = {name: summarize(values) for name, values in sorted(grouped(rows, "station").items())}
    by_error = {name: summarize(values) for name, values in sorted(grouped(rows, "center_error_band").items())}
    diagnostics = {
        "schema_version": 1,
        "audit_id": base.AUDIT_ID,
        "scope": "primary forward-complete <=15m, LAV +30m assumption",
        "primary": summarize(rows),
        "by_local_decision_time": by_time,
        "by_station": by_station,
        "by_c1_center_absolute_error": by_error,
        "dispersion_ceiling": {
            "explanation": "For an interior two-degree bucket, a logistic forecast with scale s cannot assign more than sigmoid(1/s)-sigmoid(-1/s), even with a perfectly centered location.",
            "interior_rows": len(interior),
            "interior_fraction": len(interior) / len(rows),
            "mean_c1_interior_winner_probability_ceiling": mean(float(row["c1_winner_probability_ceiling"]) for row in interior),
            "market_winner_probability_exceeds_c1_ceiling_fraction_interior": mean(float(row["market_exceeds_c1_ceiling"]) for row in interior),
            "late_market_winner_probability_exceeds_c1_ceiling_fraction_interior": mean(float(row["market_exceeds_c1_ceiling"]) for row in late_interior),
            "late_interior_rows": len(late_interior),
        },
        "matching_artifact_checks": {
            "exact_same_minute_rows_lag30": coverage["modes"]["exact_same_minute_reference"]["30"]["eligible_decisions"],
            "primary_rows_lag30": len(rows),
            "primary_quote_spread_median_minutes": float(json.loads((report / "METRICS.json").read_text(encoding="utf-8"))["modes"]["primary_forward_complete_15m"]["30"]["quote_timing"]["quote_timestamp_spread_minutes"]["median"]),
            "primary_quote_spread_p75_minutes": float(json.loads((report / "METRICS.json").read_text(encoding="utf-8"))["modes"]["primary_forward_complete_15m"]["30"]["quote_timing"]["quote_timestamp_spread_minutes"]["p75"]),
            "outcome_label_mismatch_rows": sum(int(row["label_winner_mismatch"]) for row in rows),
        },
        "interpretive_limits": [
            "The post-t market observation intentionally advantages Kalshi and is not a trading backtest.",
            "Delay-bin performance is selected and time-of-day confounded; it is not a causal effect of waiting.",
            "Candle BBOs do not establish fills, depth, or source-reaction timing.",
        ],
    }
    target = report / "DIAGNOSTICS.json"
    target.write_text(json.dumps(diagnostics, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({
        "rows": len(rows),
        "early_gap": by_time["before_08"]["c1_minus_market_rps"],
        "late_gap": by_time["14_or_later"]["c1_minus_market_rps"],
        "interior_market_exceeds_ceiling": diagnostics["dispersion_ceiling"]["market_winner_probability_exceeds_c1_ceiling_fraction_interior"],
    }, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
