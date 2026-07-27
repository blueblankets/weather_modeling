"""Evaluate the frozen market-prior correction policy on one untouched holdout.

This script is intentionally narrow. It evaluates only the model and threshold
recorded in locked_policy.json and fails closed on source, timestamp, execution,
or holdout-window violations.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

from market_prior_weather_correction import (
    ROOT,
    build_feature_rows,
    file_sha256,
    load_valid_candles,
    moving_block_p,
    normalized_text_sha256,
    predict_model,
    sign_flip_p,
    trades_for,
    ModelSpec,
)


DEFAULT_POLICY = (
    ROOT / "reports/research/market_prior_correction/locked_policy.json"
)
DEFAULT_DEV_PREDICTIONS = (
    ROOT
    / "reports/research/market_prior_correction"
    / "base_weather_predictions/causal_predictions.csv"
)
DEFAULT_OUTPUT = (
    ROOT / "reports/research/market_prior_correction/holdout_2026_07_01_25"
)


def verify_policy_contract(policy: dict) -> None:
    required = {
        "name": "market_prior_weather_correction_v1",
        "locked_before_holdout_data_access_in_this_experiment": True,
        "holdout_class": "researcher-sealed retrospective out-of-sample",
        "model": "blend_025",
        "model_formula": (
            "sigmoid(market_logit + 0.25 * "
            "(weather_logit - market_logit))"
        ),
        "minimum_expected_ev": 0.05,
        "fee_rate": 0.07,
        "account_precision": "non-direct member, nearest $0.01 balance",
        "residual_window": 90,
        "minimum_history": 30,
    }
    failures = [
        f"{key}: expected={expected!r} observed={policy.get(key)!r}"
        for key, expected in required.items()
        if policy.get(key) != expected
    ]
    protocol = policy.get("holdout_protocol", {})
    if protocol.get("policy_count") != 1:
        failures.append("holdout_protocol.policy_count must equal 1")
    if protocol.get("alpha") != 0.05:
        failures.append("holdout_protocol.alpha must equal 0.05")
    if len(protocol.get("required_stations", [])) != 12:
        failures.append("holdout_protocol.required_stations must contain 12 stations")
    if "KXHIGHCHI" not in policy.get("excluded_market_series", {}):
        failures.append("KXHIGHCHI exclusion is missing")
    if failures:
        raise RuntimeError("Locked policy contract failed: " + "; ".join(failures))


def verify_frozen_sources(policy: dict) -> None:
    failures: list[str] = []
    for relative, expected in policy["source_hashes_normalized_sha256"].items():
        path = ROOT / relative
        if not path.exists():
            failures.append(f"missing frozen source: {relative}")
            continue
        observed = normalized_text_sha256(path)
        if observed != expected:
            failures.append(
                f"source hash mismatch: {relative} expected={expected} observed={observed}"
            )
    if failures:
        raise RuntimeError("; ".join(failures))
    implementation_failures: list[str] = []
    for relative, expected in policy[
        "implementation_hashes_normalized_sha256"
    ].items():
        path = ROOT / relative
        observed = normalized_text_sha256(path) if path.exists() else "missing"
        if observed != expected:
            implementation_failures.append(
                f"implementation hash mismatch: {relative} "
                f"expected={expected} observed={observed}"
            )
    if implementation_failures:
        raise RuntimeError("; ".join(implementation_failures))


def timestamp_gates(
    features: pd.DataFrame,
    holdout_quotes: pd.DataFrame,
    holdout_predictions: pd.DataFrame,
    start: str,
    end: str,
    protocol: dict,
    coverage: pd.DataFrame,
) -> dict[str, int | bool]:
    duplicate_quotes = int(
        holdout_quotes.duplicated(
            ["station", "event_ticker", "bracket_ticker"], keep=False
        ).sum()
    )
    prediction_duplicates = int(
        holdout_predictions.duplicated(["station", "event_date"], keep=False).sum()
    )
    outcome_before_decision = int(
        (features["outcome_available_time"] <= features["decision_time"]).sum()
    )
    signal_mismatches = int(
        (holdout_quotes["signal_time"] != holdout_quotes["decision_time"]).sum()
    )
    execution_mismatches = int(
        (
            holdout_quotes["execution_time"]
            != holdout_quotes["decision_time"] + pd.Timedelta(minutes=1)
        ).sum()
    )
    outside_window = int(
        (~features["event_date"].astype(str).between(start, end)).sum()
    )
    availability_violations = 0
    for column in [
        "hrrr_conus_availability_time_utc",
        "gfs_025_availability_time_utc",
    ]:
        if column not in holdout_predictions:
            availability_violations += len(holdout_predictions)
            continue
        available = pd.to_datetime(holdout_predictions[column], utc=True, errors="coerce")
        decision = pd.to_datetime(
            holdout_predictions["decision_time"], utc=True, errors="coerce"
        )
        availability_violations += int(available.isna().sum())
        availability_violations += int((available > decision).sum())
    prediction_events = int(
        holdout_predictions[["station", "event_date"]].drop_duplicates().shape[0]
    )
    quote_events = int(
        holdout_quotes[["station", "event_date"]].drop_duplicates().shape[0]
    )
    required_stations = set(protocol["required_stations"])
    prediction_stations = set(holdout_predictions["station"].astype(str))
    quote_stations = set(holdout_quotes["station"].astype(str))
    expected = pd.MultiIndex.from_product(
        [
            sorted(required_stations),
            pd.date_range(start, end, freq="D").strftime("%Y-%m-%d"),
        ],
        names=["station", "event_date"],
    )
    prediction_index = pd.MultiIndex.from_frame(
        holdout_predictions[["station", "event_date"]].drop_duplicates()
    )
    coverage_index = pd.MultiIndex.from_frame(
        coverage[["station", "event_date"]].drop_duplicates()
    )
    quoted_index = pd.MultiIndex.from_frame(
        holdout_quotes[["station", "event_date"]].drop_duplicates()
    )
    coverage_positive_index = pd.MultiIndex.from_frame(
        coverage.loc[
            coverage["status"].eq("exact_signal_and_lagged_execution"),
            ["station", "event_date"],
        ].drop_duplicates()
    )
    coverage_counts = coverage.groupby(["station", "event_date"])[
        "bracket_rows"
    ].sum()
    quote_counts = holdout_quotes.groupby(["station", "event_date"]).size()
    aligned_counts = coverage_counts.to_frame("coverage").join(
        quote_counts.rename("quotes"), how="outer"
    ).fillna(0)
    gates = {
        "duplicate_quote_rows": duplicate_quotes,
        "duplicate_prediction_rows": prediction_duplicates,
        "outcome_available_at_or_before_own_decision": outcome_before_decision,
        "signal_timestamp_mismatches": signal_mismatches,
        "execution_timestamp_mismatches": execution_mismatches,
        "rows_outside_locked_window": outside_window,
        "forecast_availability_violations": availability_violations,
        "missing_prediction_events": max(
            0, int(protocol["minimum_prediction_events"]) - prediction_events
        ),
        "missing_exact_quote_events": max(
            0, int(protocol["minimum_exact_quote_events"]) - quote_events
        ),
        "missing_prediction_stations": len(required_stations - prediction_stations),
        "missing_quote_stations": len(required_stations - quote_stations),
        "missing_expected_prediction_keys": len(expected.difference(prediction_index)),
        "unexpected_prediction_keys": len(prediction_index.difference(expected)),
        "missing_expected_coverage_keys": len(expected.difference(coverage_index)),
        "unexpected_coverage_keys": len(coverage_index.difference(expected)),
        "coverage_quote_key_mismatches": len(
            coverage_positive_index.symmetric_difference(quoted_index)
        ),
        "coverage_duplicate_keys": int(
            coverage.duplicated(["station", "event_date"], keep=False).sum()
        ),
        "coverage_quote_count_mismatches": int(
            (aligned_counts["coverage"] != aligned_counts["quotes"]).sum()
        ),
    }
    gates["all_passed"] = all(value == 0 for value in gates.values())
    return gates


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--policy", type=Path, default=DEFAULT_POLICY)
    parser.add_argument("--dev-predictions", type=Path, default=DEFAULT_DEV_PREDICTIONS)
    parser.add_argument("--holdout-predictions", type=Path, required=True)
    parser.add_argument("--holdout-quotes", type=Path, required=True)
    parser.add_argument("--holdout-coverage", type=Path, required=True)
    parser.add_argument("--holdout-lineage", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()

    policy = json.loads(args.policy.read_text(encoding="utf-8"))
    verify_policy_contract(policy)
    verify_frozen_sources(policy)
    frozen_prediction_path, frozen_prediction_hash = next(
        (ROOT / relative, digest)
        for relative, digest in policy["source_hashes_normalized_sha256"].items()
        if relative.endswith("base_weather_predictions/causal_predictions.csv")
    )
    if normalized_text_sha256(args.dev_predictions) != frozen_prediction_hash:
        raise RuntimeError(
            f"--dev-predictions does not match frozen source {frozen_prediction_path}"
        )
    start = policy["holdout_start"]
    end = policy["holdout_end"]

    dev_predictions = pd.read_csv(args.dev_predictions, low_memory=False)
    holdout_predictions = pd.read_csv(args.holdout_predictions, low_memory=False)
    holdout_predictions["event_date"] = holdout_predictions["event_date"].astype(str)
    holdout_predictions = holdout_predictions[
        holdout_predictions["event_date"].between(start, end)
    ].copy()
    if holdout_predictions.empty:
        raise RuntimeError("No holdout predictions in the locked date window")
    all_predictions = (
        pd.concat([dev_predictions, holdout_predictions], ignore_index=True)
        .sort_values(["station", "event_date"])
        .drop_duplicates(["station", "event_date"], keep="last")
    )

    quotes = load_valid_candles(args.holdout_quotes, start, end)
    if quotes.empty:
        raise RuntimeError("No exact one-minute quotes in the locked date window")
    features, exclusions = build_feature_rows(
        quotes,
        all_predictions,
        int(policy["residual_window"]),
        int(policy["minimum_history"]),
    )
    features = features[features["event_date"].between(start, end)].copy()
    coverage = pd.read_csv(args.holdout_coverage, dtype={"event_date": str})
    lineage = json.loads(args.holdout_lineage.read_text(encoding="utf-8"))
    lineage_failures = {
        "prediction_hash_mismatch": int(
            lineage.get("prediction_sha256") != file_sha256(args.holdout_predictions)
        ),
        "quote_hash_mismatch": int(
            lineage.get("quote_sha256") != file_sha256(args.holdout_quotes)
        ),
        "coverage_hash_mismatch": int(
            lineage.get("coverage_sha256") != file_sha256(args.holdout_coverage)
        ),
        "native_timestamp_violations": int(
            lineage.get("native_timestamp_violations", -1)
        ),
        "market_api_enumeration_incomplete": int(
            not lineage.get("market_api_enumeration_complete", False)
        ),
    }
    if any(lineage_failures.values()):
        raise RuntimeError(
            f"Holdout lineage failed: {json.dumps(lineage_failures, sort_keys=True)}"
        )
    gates = timestamp_gates(
        features,
        quotes,
        holdout_predictions,
        start,
        end,
        policy["holdout_protocol"],
        coverage,
    )
    if not gates["all_passed"]:
        raise RuntimeError(f"Leakage gates failed: {json.dumps(gates, sort_keys=True)}")

    if policy["model"] != "blend_025":
        raise RuntimeError(f"Unsupported locked model: {policy['model']}")
    spec = ModelSpec("blend_025", "blend", 0.25)
    scored = features.copy()
    scored["model"] = policy["model"]
    scored["probability"] = predict_model(spec, features, features)
    trades = trades_for(
        scored, float(policy["minimum_expected_ev"]), float(policy["fee_rate"])
    )
    p_value, interval = sign_flip_p(
        trades, 1_000_000, 20260726, start, end
    )
    block_p_value = moving_block_p(
        trades,
        1_000_000,
        20260728,
        start,
        end,
        3,
    )
    pnl = float(trades["pnl"].sum())
    alpha = float(policy["holdout_protocol"]["alpha"])
    success = bool(
        pnl > 0
        and p_value < alpha
        and block_p_value < alpha
        and gates["all_passed"]
    )

    result = {
        "policy": policy["name"],
        "holdout_start": start,
        "holdout_end": end,
        "available_prediction_events": int(
            holdout_predictions[["station", "event_date"]].drop_duplicates().shape[0]
        ),
        "events_with_exact_quotes": int(
            quotes[["station", "event_date"]].drop_duplicates().shape[0]
        ),
        "feature_events": int(
            features[["station", "event_date"]].drop_duplicates().shape[0]
        ),
        "trades": int(len(trades)),
        "event_dates_traded": int(trades["event_date"].nunique()),
        "total_net_pnl": pnl,
        "mean_pnl_per_trade": (
            float(trades["pnl"].mean()) if len(trades) else 0.0
        ),
        "date_block_bootstrap_95pct_total_pnl": interval,
        "one_sided_date_block_sign_flip_p": p_value,
        "one_sided_three_day_moving_block_p": block_p_value,
        "alpha": alpha,
        "leakage_gates": gates,
        "verified": success,
        "input_hashes_sha256": {
            str(args.holdout_predictions): file_sha256(args.holdout_predictions),
            str(args.holdout_quotes): file_sha256(args.holdout_quotes),
        },
    }
    args.output_dir.mkdir(parents=True, exist_ok=True)
    features.to_csv(args.output_dir / "holdout_features.csv", index=False)
    exclusions.to_csv(args.output_dir / "holdout_feature_exclusions.csv", index=False)
    scored.to_csv(args.output_dir / "holdout_scores.csv", index=False)
    trades.to_csv(args.output_dir / "holdout_trades.csv", index=False)
    (args.output_dir / "holdout_result.json").write_text(
        json.dumps(result, indent=2, sort_keys=True), encoding="utf-8"
    )
    report = [
        "# Market-Prior Correction Holdout",
        "",
        *[f"- {key}: {value}" for key, value in result.items() if key != "leakage_gates"],
        "",
        "## Leakage Gates",
        "",
        *[f"- {key}: {value}" for key, value in gates.items()],
        "",
    ]
    (args.output_dir / "analysis_report.md").write_text(
        "\n".join(report), encoding="utf-8"
    )
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0 if success else 2


if __name__ == "__main__":
    raise SystemExit(main())
