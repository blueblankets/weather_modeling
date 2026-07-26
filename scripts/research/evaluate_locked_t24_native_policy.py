"""Fail-closed evaluation of the locked timestamp-certified T-24 policy."""

from __future__ import annotations

import argparse
import csv
import json
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd
from sklearn.linear_model import Ridge


ROOT = Path(__file__).resolve().parent.parent.parent
POLICY_PATH = ROOT / "configs" / "locked_t24_native_policy.json"
CANDLE_PATH = ROOT / "data" / "market_candles" / "locked_t24_native" / "kalshi_exact_t24_candles.csv"
FEATURE_DIR = ROOT / "data" / "intraday_weather_model_backfill" / "locked_t24_native"
EXISTING_FEATURE_DIR = ROOT / "data" / "intraday_weather_model_backfill" / "noaa_native_core_t24"
OUT_DIR = ROOT / "reports" / "research" / "locked_t24_native_policy"
ACIS_DIR = ROOT / "data" / "external"
TIMEZONES = {
    "KLAX": "America/Los_Angeles", "KBOS": "America/New_York", "KDCA": "America/New_York",
    "KATL": "America/New_York", "KSFO": "America/Los_Angeles", "KNYC": "America/New_York",
    "KPHL": "America/New_York", "KHOU": "America/Chicago", "KPHX": "America/Phoenix",
    "KMIA": "America/New_York", "KDEN": "America/Denver", "KSEA": "America/Los_Angeles",
}


def parse_utc(series: pd.Series) -> pd.Series:
    return pd.to_datetime(series, utc=True, errors="coerce")


def load_candles(policy: dict, start: str, end: str) -> tuple[pd.DataFrame, pd.DataFrame]:
    rows = pd.read_csv(CANDLE_PATH, low_memory=False)
    rows["decision_time"] = parse_utc(rows["decision_time_utc"])
    rows["candle_time"] = parse_utc(rows["candle_ts_utc"])
    rows["market_close_time"] = parse_utc(rows["market_close_time_utc"])
    rows["candle_distance_seconds"] = pd.to_numeric(rows["candle_distance_seconds"], errors="coerce")
    rows["event_date"] = rows["event_date"].astype(str)
    valid = rows[
        rows["status"].eq("ok")
        & rows["station"].isin(policy["stations"])
        & rows["strike_type"].eq(policy["market"]["contract_type"])
        & rows["event_date"].between(start, end)
        & rows["decision_time"].notna()
        & rows["market_close_time"].notna()
        & rows["candle_time"].notna()
        & (rows["candle_time"] <= rows["decision_time"])
        & rows["candle_distance_seconds"].between(0, 3600)
    ].copy()
    rejected = rows.loc[~rows.index.isin(valid.index), ["station", "event_ticker", "bracket_ticker", "status", "error"]].copy()
    quote_key = ["station", "event_ticker", "bracket_ticker", "decision_time_utc"]
    conflict_columns = ["yes_bid", "yes_ask", "result", "floor_strike", "cap_strike"]
    conflict_keys = (
        valid.groupby(quote_key, dropna=False)[conflict_columns]
        .nunique(dropna=False)
        .gt(1)
        .any(axis=1)
    )
    if conflict_keys.any():
        conflicts = valid.merge(
            conflict_keys[conflict_keys].rename("conflict").reset_index(),
            on=quote_key,
            how="inner",
        )
        conflict_rejections = conflicts[["station", "event_ticker", "bracket_ticker", "status"]].copy()
        conflict_rejections["error"] = "conflicting_duplicate_quote"
        rejected = pd.concat([rejected, conflict_rejections], ignore_index=True)
        valid = valid.merge(
            conflict_keys[conflict_keys].rename("conflict").reset_index(),
            on=quote_key,
            how="left",
        )
        valid = valid[valid["conflict"].isna()].drop(columns="conflict")
    valid = (
        valid.sort_values("retrieved_at_utc")
        .drop_duplicates(quote_key, keep="last")
        .reset_index(drop=True)
    )
    return valid, rejected


def load_native_features(policy: dict) -> pd.DataFrame:
    frames: list[pd.DataFrame] = []
    keep = [
        "station", "model_key", "run_time_utc", "daily_target_date_local",
        "daily_max_temp_f_for_target_date", "daily_extrema_availability_time_utc", "status",
    ]
    for station in policy["stations"]:
        for directory in (EXISTING_FEATURE_DIR, FEATURE_DIR):
            path = directory / f"snapshots_{station.lower()}.csv"
            if path.exists():
                frames.append(pd.read_csv(path, usecols=keep, low_memory=False))
    if not frames:
        return pd.DataFrame(columns=keep)
    features = pd.concat(frames, ignore_index=True)
    features = features[(features["status"] == "ok") & features["model_key"].isin(policy["models"])].copy()
    features["run_time"] = parse_utc(features["run_time_utc"])
    features["availability_time"] = parse_utc(features["daily_extrema_availability_time_utc"])
    features["value"] = pd.to_numeric(features["daily_max_temp_f_for_target_date"], errors="coerce")
    features = features.dropna(subset=["run_time", "availability_time", "value", "daily_target_date_local"])
    # Every forecast-hour row repeats the same daily aggregate.  A conflict is
    # evidence corruption, so retain no arbitrary first row.
    grouped = features.groupby(["station", "model_key", "run_time_utc", "daily_target_date_local"], as_index=False).agg(
        value_min=("value", "min"), value_max=("value", "max"), availability_time=("availability_time", "max"), run_time=("run_time", "max")
    )
    grouped = grouped[np.isclose(grouped["value_min"], grouped["value_max"])].copy()
    grouped["value"] = grouped["value_max"]
    return grouped.drop(columns=["value_min", "value_max"])


def load_actuals(policy: dict, start: str, end: str) -> pd.DataFrame:
    frames: list[pd.DataFrame] = []
    for station in policy["stations"]:
        path = ACIS_DIR / f"acis_{station}_daily.csv"
        frame = pd.read_csv(path, usecols=["station", "date", "maxt"])
        frame["date"] = frame["date"].astype(str)
        frames.append(frame[frame["date"].between(start, end)])
    actuals = pd.concat(frames, ignore_index=True)
    actuals["actual_temp"] = pd.to_numeric(actuals["maxt"], errors="coerce")
    return actuals.dropna(subset=["actual_temp"])[["station", "date", "actual_temp"]]


def synthetic_decision(station: str, target_date: str) -> pd.Timestamp:
    midnight = pd.Timestamp(target_date).tz_localize(ZoneInfo(TIMEZONES[station]))
    return midnight.tz_convert("UTC") - pd.Timedelta(minutes=1)


def asof_weather_panel(
    candles: pd.DataFrame,
    features: pd.DataFrame,
    actuals: pd.DataFrame,
    models: list[str],
) -> tuple[pd.DataFrame, pd.DataFrame]:
    exact_decisions = (
        candles.groupby(["station", "event_date"], as_index=False)
        .agg(decision_time=("decision_time", "min"))
        .set_index(["station", "event_date"])["decision_time"]
        .to_dict()
    )
    selected: list[dict] = []
    drops: list[dict] = []
    for event in actuals.itertuples(index=False):
        decision_time = exact_decisions.get(
            (event.station, event.date), synthetic_decision(event.station, event.date)
        )
        values: dict[str, float] = {}
        provenance: dict[str, str] = {}
        missing: list[str] = []
        for model in models:
            matches = features[
                (features["station"] == event.station)
                & (features["model_key"] == model)
                & (features["daily_target_date_local"] == event.date)
                & (features["availability_time"] <= decision_time)
            ].sort_values(["run_time", "availability_time"], ascending=False)
            if matches.empty:
                missing.append(model)
                continue
            row = matches.iloc[0]
            values[model] = float(row.value)
            provenance[f"{model}_run_time_utc"] = row.run_time.strftime("%Y-%m-%dT%H:%M:%SZ")
            provenance[f"{model}_availability_time_utc"] = row.availability_time.strftime("%Y-%m-%dT%H:%M:%SZ")
        if missing:
            drops.append({"station": event.station, "event_date": event.date, "reason": "missing_asof_native_feature", "detail": ",".join(missing)})
            continue
        selected.append({
            "station": event.station,
            "event_date": event.date,
            "decision_time": decision_time,
            # A two-day lag is deliberately conservative for observation
            # publication and prevents the just-finished day entering the next
            # midnight's model fit.
            "outcome_available_time": decision_time + pd.Timedelta(hours=48),
            "actual_temp": float(event.actual_temp),
            **values, **provenance,
        })
    panel_columns = [
        "station", "event_date", "decision_time", "outcome_available_time", "actual_temp",
        *models,
        *[f"{model}_run_time_utc" for model in models],
        *[f"{model}_availability_time_utc" for model in models],
    ]
    drop_columns = ["station", "event_date", "reason", "detail"]
    return pd.DataFrame(selected, columns=panel_columns), pd.DataFrame(drops, columns=drop_columns)


def predicted_panel(panel: pd.DataFrame, policy: dict) -> pd.DataFrame:
    feature_columns = list(policy["models"])
    rows: list[dict] = []
    window = int(policy["ridge_window_events"])
    for station, city in panel.groupby("station", sort=True):
        city = city.sort_values("decision_time").reset_index(drop=True)
        for idx in range(len(city)):
            current = city.iloc[idx]
            observed = city.iloc[:idx]
            observed = observed[observed["outcome_available_time"] <= current.decision_time].tail(window)
            if len(observed) < window:
                continue
            model = Ridge(alpha=float(policy["ridge_alpha"])).fit(observed[feature_columns], observed["actual_temp"])
            pred = float(model.predict(current[feature_columns].to_frame().T)[0])
            rows.append({**current.to_dict(), "pred_f": pred, "residual_f": pred - float(current.actual_temp), "train_events": len(observed)})
    if rows:
        return pd.DataFrame(rows)
    return pd.DataFrame(columns=[*panel.columns, "pred_f", "residual_f", "train_events"])


def trades_from_predictions(predictions: pd.DataFrame, candles: pd.DataFrame, policy: dict) -> pd.DataFrame:
    if predictions.empty:
        return pd.DataFrame()
    merged = candles.merge(predictions, on=["station", "event_date"], how="inner", suffixes=("_market", ""))
    records: list[dict] = []
    residual_window = int(policy["residual_window_events"])
    fee = float(policy["execution"]["fee_per_contract"])
    half_increment = float(policy["market"]["settlement_temperature_increment_f"]) / 2
    for (station, event), group in merged.groupby(["station", "event_ticker"], sort=True):
        current = group.iloc[0]
        history = predictions[
            (predictions["station"] == station)
            & (predictions["decision_time"] < current.decision_time)
            & (predictions["outcome_available_time"] <= current.decision_time)
        ].tail(residual_window)
        if len(history) < residual_window:
            continue
        residuals = history["residual_f"].to_numpy()
        best: dict | None = None
        for row in group.itertuples(index=False):
            floor = float(row.floor_strike)
            cap = float(row.cap_strike)
            # Kalshi settles on whole-degree values. A bracket such as 78-79
            # therefore spans latent temperatures [77.5, 79.5), not one
            # continuous degree from 78 through 79.
            lower_residual = row.pred_f - (cap + half_increment)
            upper_residual = row.pred_f - (floor - half_increment)
            p_yes = float(np.mean((residuals >= lower_residual) & (residuals < upper_residual)))
            yes_entry = float(row.yes_ask) + fee
            no_entry = float(row.yes_bid) - fee
            yes_ev, no_ev = p_yes - yes_entry, no_entry - p_yes
            side, expected_ev, entry = ("yes", yes_ev, yes_entry) if yes_ev >= no_ev else ("no", no_ev, no_entry)
            if expected_ev < float(policy["minimum_expected_ev"]) or (best and expected_ev <= best["expected_ev"]):
                continue
            result = str(row.result).strip().lower()
            if result not in {"yes", "no"}:
                continue
            settled_yes = result == "yes"
            pnl = (1 - entry if settled_yes else -entry) if side == "yes" else (entry - 1 if settled_yes else entry)
            best = {
                "station": station, "event_date": row.event_date, "event_ticker": event, "bracket_ticker": row.bracket_ticker,
                "side": side, "p_yes": p_yes, "expected_ev": expected_ev, "entry_price": entry, "pnl": pnl,
                "pred_f": row.pred_f, "actual_temp": row.actual_temp, "decision_time_utc": row.decision_time.strftime("%Y-%m-%dT%H:%M:%SZ"),
            }
        if best:
            records.append(best)
    columns = [
        "station", "event_date", "event_ticker", "bracket_ticker", "side",
        "p_yes", "expected_ev", "entry_price", "pnl", "pred_f",
        "actual_temp", "decision_time_utc",
    ]
    return pd.DataFrame(records, columns=columns)


def stats(trades: pd.DataFrame, draws: int, seed: int) -> dict:
    if trades.empty:
        return {"n_trades": 0, "n_event_dates": 0, "total_pnl": 0.0}
    daily = trades.groupby("event_date")["pnl"].sum().to_numpy()
    rng = np.random.default_rng(seed)
    boot = np.array([rng.choice(daily, len(daily), replace=True).sum() for _ in range(draws)])
    null = (rng.choice(np.array([-1.0, 1.0]), size=(draws, len(daily))) * daily).sum(axis=1)
    return {
        "n_trades": int(len(trades)), "n_event_dates": int(len(daily)), "total_pnl": float(trades.pnl.sum()),
        "mean_pnl_per_trade": float(trades.pnl.mean()), "bootstrap_95pct_total_pnl": [float(np.quantile(boot, .025)), float(np.quantile(boot, .975))],
        "one_sided_event_date_sign_flip_p": float(((null >= daily.sum()).sum() + 1) / (draws + 1)),
    }


def main() -> int:
    global CANDLE_PATH, FEATURE_DIR, OUT_DIR

    parser = argparse.ArgumentParser()
    parser.add_argument("--warmup-start", default="2025-09-01")
    parser.add_argument("--start", default="2026-05-01")
    parser.add_argument("--end", default="2026-06-30")
    parser.add_argument("--draws", type=int, default=20000)
    parser.add_argument("--seed", type=int, default=20260723)
    parser.add_argument("--artifact-root", type=Path)
    parser.add_argument("--output-dir", type=Path)
    args = parser.parse_args()
    if args.artifact_root:
        CANDLE_PATH = args.artifact_root / "data/market_candles/locked_t24_native/kalshi_exact_t24_candles.csv"
        FEATURE_DIR = args.artifact_root / "data/intraday_weather_model_backfill/locked_t24_native"
    if args.output_dir:
        OUT_DIR = args.output_dir
    policy = json.loads(POLICY_PATH.read_text(encoding="utf-8"))
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    candles, invalid_candles = load_candles(policy, args.warmup_start, args.end)
    features = load_native_features(policy)
    actuals = load_actuals(policy, args.warmup_start, args.end)
    panel, feature_drops = asof_weather_panel(candles, features, actuals, policy["models"])
    predictions = predicted_panel(panel, policy)
    evaluation_candles = candles[candles["event_date"].between(args.start, args.end)]
    # Keep warmup predictions available to the prior-only residual calibration.
    # The evaluation candle filter still limits which events can become trades.
    trades = trades_from_predictions(predictions, evaluation_candles, policy)
    result = stats(trades, args.draws, args.seed)
    result.update({"policy": policy["name"], "warmup_start": args.warmup_start, "evaluation_start": args.start, "evaluation_end": args.end, "valid_candle_rows": int(len(candles)), "asof_feature_events": int(len(panel)), "predicted_events": int(len(predictions)), "feature_dropped_events": int(len(feature_drops)), "invalid_candle_rows": int(len(invalid_candles))})
    panel.to_csv(OUT_DIR / "causal_event_panel.csv", index=False)
    predictions.to_csv(OUT_DIR / "causal_predictions.csv", index=False)
    feature_drops.to_csv(OUT_DIR / "feature_exclusions.csv", index=False)
    invalid_candles.to_csv(OUT_DIR / "candle_exclusions.csv", index=False)
    trades.to_csv(OUT_DIR / "taker_trades.csv", index=False)
    (OUT_DIR / "summary.json").write_text(json.dumps(result, indent=2, sort_keys=True), encoding="utf-8")
    verdict = "INCONCLUSIVE: required evidence is incomplete." if result["n_trades"] == 0 else "RESULT: see summary.json; this is taker-only executable-price backtest evidence, not a fill/capacity proof."
    (OUT_DIR / "analysis_report.md").write_text("\n".join([
        "# Locked Native T-24 Policy Evaluation", "", f"**Generated**: {datetime.now(timezone.utc):%Y-%m-%d %H:%M UTC}", "", verdict, "",
        "## Leakage Gates", "", "- Candle must end no later than close-minus-24-hours and be at most one hour stale.", "- Each model's full local-day extrema must have an actual NOAA S3 availability timestamp no later than that candle.", "- Ridge training uses only prior event outcomes settled by the current decision time.", "- Residual calibration is prior-only, pooled, 90-event ECDF; at most one between bracket per station/event.", "",
        "## Summary", "", *[f"- {key}: {value}" for key, value in result.items()], "",
        "The policy is deliberately HRRR+GFS only. It cannot certify the legacy five-model result; it tests the timestamp-certified two-model policy defined in configs/locked_t24_native_policy.json.", "",
    ]), encoding="utf-8")
    print(json.dumps(result, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
