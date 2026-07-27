"""Evaluate one locked rich NOAA-native policy on unseen KXHIGH cities.

The weather model may use causally available prior temperatures from every
station. The market-correction model is trained only on the original core
cities, so no holdout-city market outcome can influence its probabilities.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd


ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))

import rich_native_market_development as rich  # noqa: E402
from market_prior_weather_correction import (  # noqa: E402
    ModelSpec,
    file_sha256,
    load_valid_candles,
    moving_block_p,
    normalized_text_sha256,
    predict_model,
    sign_flip_p,
    trades_for,
)


DEFAULT_POLICY = ROOT / "configs/geographic_rich_native_transfer_v1.json"
DEFAULT_OUTPUT = (
    ROOT / "reports/research/geographic_rich_native_transfer_v1"
)


def first_day_two_months_later(values: pd.Series) -> pd.Series:
    return (
        pd.to_datetime(values)
        .dt.to_period("M")
        .add(2)
        .dt.start_time
        .dt.tz_localize("UTC")
    )


def synthetic_decision(
    station: str, event_date: str, stations: dict[str, dict]
) -> pd.Timestamp:
    # One minute before local midnight is earlier than the common Kalshi
    # decision and is used only where no exact market decision is available.
    return (
        pd.Timestamp(event_date)
        .tz_localize(ZoneInfo(stations[station]["timezone"]))
        .tz_convert("UTC")
        - pd.Timedelta(minutes=1)
    )


def load_actuals(
    policy: dict, candles: pd.DataFrame
) -> tuple[pd.DataFrame, pd.DataFrame]:
    station_config = policy["stations"]
    start = policy["data_start"]
    end = policy["holdout_end"]
    frames: list[pd.DataFrame] = []
    for station in station_config:
        path = ROOT / "data/external" / f"acis_{station}_daily.csv"
        if not path.exists():
            raise RuntimeError(f"Missing weather labels: {path}")
        frame = pd.read_csv(path, usecols=["station", "date", "maxt"])
        frame["date"] = frame["date"].astype(str)
        frames.append(
            frame[
                frame["date"].between(start, end)
                & frame["station"].eq(station)
            ]
        )
    actuals = pd.concat(frames, ignore_index=True)
    actuals["actual_temp"] = pd.to_numeric(actuals["maxt"], errors="coerce")
    actuals = actuals.dropna(subset=["actual_temp"]).copy()

    exact = candles.copy()
    exact["actual_temp"] = pd.to_numeric(
        exact["actual_temp"], errors="coerce"
    )
    exact["settlement_ts"] = pd.to_datetime(
        exact["settlement_ts"], utc=True, errors="coerce"
    )
    exact["event_date"] = exact["event_date"].astype(str)
    conflicts = (
        exact.groupby(["station", "event_date"], dropna=False)[
            "actual_temp"
        ]
        .nunique(dropna=False)
        .gt(1)
    )
    conflict_rows = conflicts[conflicts].rename("conflict").reset_index()
    if not conflict_rows.empty:
        raise RuntimeError(
            "Conflicting settlement labels: "
            + conflict_rows.to_dict("records").__repr__()
        )
    settlements = (
        exact.dropna(subset=["actual_temp", "settlement_ts"])
        .groupby(["station", "event_date"], as_index=False)
        .agg(
            kalshi_actual_temp=("actual_temp", "first"),
            settlement_ts=("settlement_ts", "max"),
        )
    )
    merged = actuals.merge(
        settlements,
        left_on=["station", "date"],
        right_on=["station", "event_date"],
        how="left",
    )
    mismatch = merged[
        merged["kalshi_actual_temp"].notna()
        & ~np.isclose(merged["actual_temp"], merged["kalshi_actual_temp"])
    ][
        ["station", "date", "actual_temp", "kalshi_actual_temp"]
    ].copy()
    merged["actual_temp"] = merged["kalshi_actual_temp"].fillna(
        merged["actual_temp"]
    )
    merged["outcome_available_time"] = merged["settlement_ts"]
    missing_settlement = merged["outcome_available_time"].isna()
    merged.loc[missing_settlement, "outcome_available_time"] = (
        first_day_two_months_later(merged.loc[missing_settlement, "date"])
        .to_numpy()
    )
    return (
        merged[
            [
                "station",
                "date",
                "actual_temp",
                "outcome_available_time",
            ]
        ],
        mismatch,
    )


def build_panel(
    policy: dict, candles: pd.DataFrame
) -> tuple[pd.DataFrame, pd.DataFrame]:
    actuals, mismatches = load_actuals(policy, candles)
    exact_decisions = (
        candles.groupby(["station", "event_date"], as_index=False)
        .agg(decision_time=("decision_time", "min"))
        .set_index(["station", "event_date"])["decision_time"]
        .to_dict()
    )
    records: list[dict] = []
    for row in actuals.itertuples(index=False):
        decision = exact_decisions.get(
            (row.station, row.date),
            synthetic_decision(row.station, row.date, policy["stations"]),
        )
        records.append(
            {
                "station": row.station,
                "event_date": row.date,
                "decision_time": decision,
                "outcome_available_time": row.outcome_available_time,
                "actual_temp": float(row.actual_temp),
            }
        )
    return pd.DataFrame(records), mismatches


def weather_predictions(
    trajectory: pd.DataFrame, policy: dict
) -> pd.DataFrame:
    excluded = {
        "station",
        "event_date",
        "decision_time",
        "outcome_available_time",
        "actual_temp",
        "month",
    }
    numeric = [
        column
        for column in trajectory
        if column not in excluded
        and pd.api.types.is_numeric_dtype(trajectory[column])
    ]
    categorical = ["station", "month"]
    model = rich.weather_model_specs(numeric, categorical)[
        policy["weather_model"]
    ]
    records: list[pd.DataFrame] = []
    months = pd.period_range(
        policy["weather_first_prediction_month"],
        policy["holdout_end"][:7],
        freq="M",
    ).astype(str)
    for month in months:
        test = trajectory[
            trajectory["event_date"].str[:7].eq(month)
        ].copy()
        if test.empty:
            continue
        fold_decision = test["decision_time"].min()
        train = trajectory[
            trajectory["event_date"].lt(f"{month}-01")
            & trajectory["outcome_available_time"].le(fold_decision)
        ].copy()
        if len(train) < int(policy["minimum_weather_train_events"]):
            continue
        model.fit(train[numeric + categorical], train["actual_temp"])
        scored = test[
            [
                "station",
                "event_date",
                "decision_time",
                "outcome_available_time",
                "actual_temp",
                "hrrr_conus_traj_max",
                "gfs_025_traj_max",
            ]
        ].rename(
            columns={
                "hrrr_conus_traj_max": "hrrr_conus",
                "gfs_025_traj_max": "gfs_025",
            }
        )
        scored["weather_model"] = policy["weather_model"]
        scored["pred_f"] = model.predict(test[numeric + categorical])
        scored["residual_f"] = (
            scored["pred_f"] - scored["actual_temp"]
        )
        scored["train_events"] = len(train)
        records.append(scored)
    if not records:
        raise RuntimeError("No weather predictions were generated")
    return pd.concat(records, ignore_index=True)


def score_holdout(
    policy: dict,
    predictions: pd.DataFrame,
    candles: pd.DataFrame,
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    feature_rows = rich.monthly_frozen_residual_features(
        candles,
        predictions,
        list(
            pd.period_range(
                policy["market_feature_start"][:7],
                policy["holdout_end"][:7],
                freq="M",
            ).astype(str)
        ),
    )
    feature_rows["month"] = feature_rows["event_date"].str[:7]
    core = set(policy["core_market_training_stations"])
    holdout = set(policy["holdout_stations"])
    outputs: list[pd.DataFrame] = []
    training_audit: list[dict] = []
    spec = ModelSpec(
        policy["market_model"],
        "ridge",
        float(policy["market_model_alpha"]),
    )
    for month in pd.period_range(
        policy["holdout_start"][:7],
        policy["holdout_end"][:7],
        freq="M",
    ).astype(str):
        test = feature_rows[
            feature_rows["month"].eq(month)
            & feature_rows["station"].isin(holdout)
            & feature_rows["event_date"].between(
                policy["holdout_start"], policy["holdout_end"]
            )
        ].copy()
        if test.empty:
            continue
        fold_decision = test["decision_time"].min()
        train = feature_rows[
            feature_rows["station"].isin(core)
            & feature_rows["event_date"].lt(f"{month}-01")
            & feature_rows["outcome_available_time"].le(fold_decision)
        ].copy()
        train_events = train[
            ["station", "event_ticker"]
        ].drop_duplicates().shape[0]
        if train_events < int(policy["minimum_market_train_events"]):
            raise RuntimeError(
                f"{month} has only {train_events} market training events"
            )
        scored = test.copy()
        scored["model"] = policy["market_model"]
        scored["probability"] = predict_model(spec, train, test)
        scored["market_train_events"] = train_events
        outputs.append(scored)
        training_audit.append(
            {
                "month": month,
                "fold_decision": fold_decision,
                "train_events": train_events,
                "train_rows": len(train),
                "holdout_station_rows_in_train": int(
                    train["station"].isin(holdout).sum()
                ),
                "latest_training_outcome_available_time": (
                    train["outcome_available_time"].max()
                ),
            }
        )
    if not outputs:
        raise RuntimeError("No holdout events were scored")
    scored = pd.concat(outputs, ignore_index=True)
    trades = trades_for(
        scored,
        float(policy["minimum_expected_ev"]),
        float(policy["fee_rate"]),
    )
    return feature_rows, scored, pd.DataFrame(training_audit), trades


def leakage_gates(
    policy: dict,
    trajectory: pd.DataFrame,
    predictions: pd.DataFrame,
    candles: pd.DataFrame,
    scored: pd.DataFrame,
    training_audit: pd.DataFrame,
    manifest: dict,
) -> dict[str, int | bool]:
    holdout = set(policy["holdout_stations"])
    expected = pd.MultiIndex.from_product(
        [
            sorted(holdout),
            pd.date_range(
                policy["holdout_start"], policy["holdout_end"], freq="D"
            ).strftime("%Y-%m-%d"),
        ],
        names=["station", "event_date"],
    )
    test_candles = candles[
        candles["station"].isin(holdout)
        & candles["event_date"].between(
            policy["holdout_start"], policy["holdout_end"]
        )
    ]
    quoted = pd.MultiIndex.from_frame(
        test_candles[["station", "event_date"]].drop_duplicates()
    )
    predicted = pd.MultiIndex.from_frame(
        predictions[
            predictions["station"].isin(holdout)
            & predictions["event_date"].between(
                policy["holdout_start"], policy["holdout_end"]
            )
        ][["station", "event_date"]].drop_duplicates()
    )
    selected = trajectory[
        trajectory["station"].isin(holdout)
        & trajectory["event_date"].between(
            policy["holdout_start"], policy["holdout_end"]
        )
    ]
    availability_violations = 0
    for model in ["hrrr_conus", "gfs_025"]:
        age = pd.to_numeric(
            selected[f"{model}_availability_age_hours"], errors="coerce"
        )
        availability_violations += int(
            age.isna().sum()
            + age.lt(float(policy["noaa_safety_margin_minutes"]) / 60).sum()
        )
    per_station_quotes = (
        test_candles[["station", "event_date"]]
        .drop_duplicates()
        .groupby("station")
        .size()
        .reindex(sorted(holdout), fill_value=0)
    )
    gates: dict[str, int | bool] = {
        "policy_hash_mismatch": int(
            manifest.get("policy_normalized_sha256")
            != normalized_text_sha256(DEFAULT_POLICY)
        ),
        "collector_dataset_incomplete": int(
            not manifest.get("dataset_complete", False)
        ),
        "market_enumeration_incomplete": int(
            not manifest.get("enumeration_complete", False)
        ),
        "duplicate_quote_rows": int(
            test_candles.duplicated(
                ["station", "event_ticker", "bracket_ticker"], keep=False
            ).sum()
        ),
        "signal_timestamp_mismatches": int(
            test_candles["signal_time"].ne(
                test_candles["decision_time"]
            ).sum()
        ),
        "execution_timestamp_mismatches": int(
            test_candles["execution_time"].ne(
                test_candles["decision_time"] + pd.Timedelta(minutes=1)
            ).sum()
        ),
        "noaa_availability_violations": availability_violations,
        "missing_weather_predictions": len(expected.difference(predicted)),
        "unexpected_weather_predictions": len(predicted.difference(expected)),
        "exact_quote_station_dates_below_minimum": max(
            0, int(policy["minimum_exact_quote_station_dates"]) - len(quoted)
        ),
        "stations_below_minimum_quote_dates": int(
            per_station_quotes.lt(
                int(policy["minimum_exact_quote_dates_per_station"])
            ).sum()
        ),
        "holdout_rows_in_market_training": int(
            training_audit["holdout_station_rows_in_train"].sum()
        ),
        "scored_non_holdout_rows": int(
            (~scored["station"].isin(holdout)).sum()
        ),
        "scored_rows_outside_window": int(
            (~scored["event_date"].between(
                policy["holdout_start"], policy["holdout_end"]
            )).sum()
        ),
    }
    gates["all_passed"] = all(value == 0 for value in gates.values())
    return gates


def robustness(policy: dict, trades: pd.DataFrame) -> dict:
    stations = list(policy["holdout_stations"])
    by_station = (
        trades.groupby("station")["pnl"].sum().reindex(stations, fill_value=0)
    )
    total = float(by_station.sum())
    leave_one_out = {
        station: float(total - pnl) for station, pnl in by_station.items()
    }
    max_share = (
        float(by_station.clip(lower=0).max() / total)
        if total > 0
        else float("inf")
    )
    return {
        "station_pnl": by_station.to_dict(),
        "positive_stations": int(by_station.gt(0).sum()),
        "leave_one_station_out_pnl": leave_one_out,
        "all_leave_one_station_out_positive": bool(
            all(value > 0 for value in leave_one_out.values())
        ),
        "maximum_positive_station_share": max_share,
        "passed": bool(
            by_station.gt(0).sum()
            >= int(policy["minimum_positive_holdout_stations"])
            and all(value > 0 for value in leave_one_out.values())
            and max_share <= float(policy["maximum_station_pnl_share"])
        ),
    }


def verify_policy(policy: dict, policy_path: Path) -> None:
    if policy_path.resolve() != DEFAULT_POLICY.resolve():
        raise RuntimeError("This evaluator accepts only the locked default policy")
    required = {
        "name": "geographic_rich_native_transfer_v1",
        "policy_count": 1,
        "weather_model": "rich_ridge_100",
        "market_model": "ridge_010",
        "market_model_alpha": 10.0,
        "minimum_expected_ev": 0.03,
        "fee_rate": 0.07,
        "holdout_start": "2026-04-01",
        "holdout_end": "2026-06-30",
        "noaa_safety_margin_minutes": 15,
        "block_length_days": 7,
        "alpha": 0.05,
    }
    failures = [
        f"{key}: expected={value!r}, observed={policy.get(key)!r}"
        for key, value in required.items()
        if policy.get(key) != value
    ]
    if set(policy["core_market_training_stations"]) & set(
        policy["holdout_stations"]
    ):
        failures.append("core and holdout stations overlap")
    if len(policy["holdout_stations"]) != 8:
        failures.append("exactly eight holdout stations are required")
    for relative, expected in policy[
        "source_hashes_normalized_sha256"
    ].items():
        path = ROOT / relative
        observed = (
            normalized_text_sha256(path) if path.exists() else "missing"
        )
        if observed != expected:
            failures.append(
                f"source hash mismatch {relative}: {observed}"
            )
    for relative, expected in policy[
        "implementation_hashes_normalized_sha256"
    ].items():
        path = ROOT / relative
        observed = (
            normalized_text_sha256(path) if path.exists() else "missing"
        )
        if observed != expected:
            failures.append(
                f"implementation hash mismatch {relative}: {observed}"
            )
    if failures:
        raise RuntimeError("Locked policy verification failed: " + "; ".join(failures))


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--policy", type=Path, default=DEFAULT_POLICY)
    parser.add_argument("--quotes", type=Path, required=True)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--native-dir", action="append", type=Path)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()

    policy = json.loads(args.policy.read_text(encoding="utf-8"))
    verify_policy(policy, args.policy)
    manifest = json.loads(args.manifest.read_text(encoding="utf-8"))
    if manifest.get("quote_sha256") != file_sha256(args.quotes):
        raise RuntimeError("Quote file hash does not match collector manifest")

    station_config = policy["stations"]
    rich.TIMEZONES = {
        station: details["timezone"]
        for station, details in station_config.items()
    }
    rich.NATIVE_DIRS = args.native_dir or [
        ROOT / relative for relative in policy["native_directories"]
    ]
    candles = load_valid_candles(
        args.quotes, policy["market_feature_start"], policy["holdout_end"]
    )
    required_columns = {"actual_temp", "settlement_ts", "updated_time"}
    missing = required_columns - set(candles)
    if missing:
        raise RuntimeError(f"Quote data missing columns: {sorted(missing)}")
    panel, label_mismatches = build_panel(policy, candles)
    trajectory = rich.selected_trajectory_features(
        panel, int(policy["noaa_safety_margin_minutes"])
    )
    predictions = weather_predictions(trajectory, policy)
    feature_rows, scored, training_audit, trades = score_holdout(
        policy, predictions, candles
    )
    gates = leakage_gates(
        policy,
        trajectory,
        predictions,
        candles,
        scored,
        training_audit,
        manifest,
    )
    sign_p, interval = sign_flip_p(
        trades,
        int(policy["inference_draws"]),
        int(policy["sign_flip_seed"]),
        policy["holdout_start"],
        policy["holdout_end"],
    )
    block_p = moving_block_p(
        trades,
        int(policy["inference_draws"]),
        int(policy["block_bootstrap_seed"]),
        policy["holdout_start"],
        policy["holdout_end"],
        int(policy["block_length_days"]),
    )
    robustness_result = robustness(policy, trades)
    pnl = float(trades["pnl"].sum())
    verified = bool(
        pnl > 0
        and sign_p < float(policy["alpha"])
        and block_p < float(policy["alpha"])
        and gates["all_passed"]
        and robustness_result["passed"]
    )
    result = {
        "policy": policy["name"],
        "holdout_class": policy["holdout_class"],
        "holdout_start": policy["holdout_start"],
        "holdout_end": policy["holdout_end"],
        "trades": len(trades),
        "event_dates_traded": int(trades["event_date"].nunique()),
        "total_net_pnl": pnl,
        "mean_pnl_per_trade": (
            float(trades["pnl"].mean()) if len(trades) else 0.0
        ),
        "date_bootstrap_95pct_total_pnl": interval,
        "one_sided_date_sign_flip_p": sign_p,
        "one_sided_seven_day_moving_block_p": block_p,
        "alpha": policy["alpha"],
        "label_mismatches": len(label_mismatches),
        "leakage_gates": gates,
        "robustness": robustness_result,
        "verified": verified,
        "input_hashes_sha256": {
            str(args.quotes): file_sha256(args.quotes),
            str(args.manifest): file_sha256(args.manifest),
        },
    }
    args.output_dir.mkdir(parents=True, exist_ok=True)
    trajectory.to_csv(args.output_dir / "trajectory_features.csv", index=False)
    predictions.to_csv(
        args.output_dir / "weather_predictions.csv", index=False
    )
    feature_rows.to_csv(
        args.output_dir / "market_feature_rows.csv", index=False
    )
    scored.to_csv(args.output_dir / "holdout_scores.csv", index=False)
    trades.to_csv(args.output_dir / "holdout_trades.csv", index=False)
    training_audit.to_csv(
        args.output_dir / "market_training_audit.csv", index=False
    )
    label_mismatches.to_csv(
        args.output_dir / "label_mismatches.csv", index=False
    )
    (args.output_dir / "holdout_result.json").write_text(
        json.dumps(result, indent=2, sort_keys=True), encoding="utf-8"
    )
    report = [
        "# Geographic Rich NOAA-Native Holdout",
        "",
        f"- Verified: **{verified}**",
        f"- Net PnL: **${pnl:.2f}**",
        f"- Trades: {len(trades)}",
        f"- Date sign-flip p: {sign_p:.6f}",
        f"- Seven-day moving-block p: {block_p:.6f}",
        f"- Leakage gates passed: {gates['all_passed']}",
        f"- Robustness gates passed: {robustness_result['passed']}",
        "",
        "```json",
        json.dumps(result, indent=2, sort_keys=True),
        "```",
        "",
    ]
    (args.output_dir / "analysis_report.md").write_text(
        "\n".join(report), encoding="utf-8"
    )
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0 if verified else 2


if __name__ == "__main__":
    raise SystemExit(main())
