"""Walk-forward market-prior correction for timestamp-certified KXHIGH quotes.

The model treats Kalshi's T-24 midpoint as the prior and asks whether causal
weather information supports a correction large enough to cross the spread and
fees. All weather-error features use outcomes available before the decision.
Hyperparameters and execution thresholds are selected on complete calendar
months so a later holdout can remain untouched.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import GradientBoostingClassifier
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression, Ridge
from sklearn.metrics import brier_score_loss, log_loss
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler


ROOT = Path(__file__).resolve().parent.parent.parent
DEFAULT_ARTIFACT_ROOT = (
    ROOT
    / "reports/research/locked_t24_native_policy"
    / "cloud_run_weather_training_20260725/results"
)
DEFAULT_PREDICTIONS = (
    ROOT
    / "reports/research/market_prior_correction"
    / "base_weather_predictions/causal_predictions.csv"
)
DEFAULT_OUTPUT = ROOT / "reports/research/market_prior_correction"
DEFAULT_QUOTES = DEFAULT_OUTPUT / "frozen_inputs/t24_one_minute_executable_dev.csv"

NUMERIC_FEATURES = [
    "market_logit",
    "weather_logit_gap",
    "weather_p",
    "market_mid",
    "market_spread",
    "pred_minus_market_mu",
    "model_disagreement",
    "bracket_center_minus_pred",
    "abs_bracket_center_minus_pred",
    "residual_mean",
    "residual_std",
    "residual_mae",
    "market_event_sigma",
    "month_sin",
    "month_cos",
]
CATEGORICAL_FEATURES = ["station"]
FEATURES = [*NUMERIC_FEATURES, *CATEGORICAL_FEATURES]


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def normalized_text_sha256(path: Path) -> str:
    content = path.read_text(encoding="utf-8").replace("\r\n", "\n")
    return hashlib.sha256(content.encode("utf-8")).hexdigest()


def logit(values: pd.Series | np.ndarray | float) -> np.ndarray:
    clipped = np.clip(np.asarray(values, dtype=float), 0.01, 0.99)
    return np.log(clipped / (1 - clipped))


def sigmoid(values: np.ndarray) -> np.ndarray:
    return 1 / (1 + np.exp(-np.clip(values, -30, 30)))


def load_valid_candles(path: Path, start: str, end: str) -> pd.DataFrame:
    rows = pd.read_csv(path, low_memory=False)
    if "signal_yes_bid" in rows:
        rows["event_date"] = rows["event_date"].astype(str)
        rows = rows[
            rows["event_date"].between(start, end)
            & rows["result"].astype(str).str.lower().isin(["yes", "no"])
        ].copy()
        rows["yes_bid"] = pd.to_numeric(rows["signal_yes_bid"], errors="coerce")
        rows["yes_ask"] = pd.to_numeric(rows["signal_yes_ask"], errors="coerce")
        rows["yes_mid"] = pd.to_numeric(rows["signal_yes_mid"], errors="coerce")
        rows["execution_yes_bid"] = pd.to_numeric(
            rows["execution_yes_bid"], errors="coerce"
        )
        rows["execution_yes_ask"] = pd.to_numeric(
            rows["execution_yes_ask"], errors="coerce"
        )
        rows["decision_time"] = pd.to_datetime(rows["decision_time"], utc=True)
        rows["signal_time"] = pd.to_datetime(rows["signal_time"], utc=True)
        rows["execution_time"] = pd.to_datetime(rows["execution_time"], utc=True)
        valid = (
            rows[rows["decision_time"].eq(rows["signal_time"])]
            .sort_values("execution_time")
            .drop_duplicates(["station", "event_ticker", "bracket_ticker"], keep="first")
        )
        return valid.reset_index(drop=True)
    rows["event_date"] = rows["event_date"].astype(str)
    rows["decision_time"] = pd.to_datetime(rows["decision_time_utc"], utc=True, errors="coerce")
    rows["candle_time"] = pd.to_datetime(rows["candle_ts_utc"], utc=True, errors="coerce")
    rows["distance"] = pd.to_numeric(rows["candle_distance_seconds"], errors="coerce")
    numeric = ["floor_strike", "cap_strike", "yes_bid", "yes_ask", "yes_mid"]
    rows[numeric] = rows[numeric].apply(pd.to_numeric, errors="coerce")
    valid = rows[
        rows["status"].eq("ok")
        & rows["strike_type"].eq("between")
        & rows["result"].astype(str).str.lower().isin(["yes", "no"])
        & rows["event_date"].between(start, end)
        & rows["decision_time"].notna()
        & rows["candle_time"].notna()
        & (rows["candle_time"] <= rows["decision_time"])
        & rows["distance"].between(0, 3600)
        & rows[numeric].notna().all(axis=1)
    ].copy()
    key = ["station", "event_ticker", "bracket_ticker", "decision_time_utc"]
    conflicts = (
        valid.groupby(key)[["yes_bid", "yes_ask", "result"]]
        .nunique(dropna=False)
        .gt(1)
        .any(axis=1)
    )
    if conflicts.any():
        bad = conflicts[conflicts].rename("conflict").reset_index()
        valid = valid.merge(bad, on=key, how="left")
        valid = valid[valid["conflict"].isna()].drop(columns="conflict")
    return (
        valid.sort_values("retrieved_at_utc")
        .drop_duplicates(key, keep="last")
        .reset_index(drop=True)
    )


def taker_fee(price: pd.Series | np.ndarray | float, rate: float) -> np.ndarray:
    values = np.asarray(price, dtype=float)
    raw = rate * values * (1 - values)
    return np.ceil(raw * 10_000 - 1e-12) / 10_000


def build_feature_rows(
    candles: pd.DataFrame,
    predictions: pd.DataFrame,
    residual_window: int,
    minimum_history: int,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    predictions = predictions.copy()
    predictions["event_date"] = predictions["event_date"].astype(str)
    predictions["decision_time"] = pd.to_datetime(predictions["decision_time"], utc=True)
    predictions["outcome_available_time"] = pd.to_datetime(
        predictions["outcome_available_time"], utc=True
    )
    predictions = predictions.sort_values(["station", "decision_time"]).reset_index(drop=True)
    market_groups = {
        key: group.copy()
        for key, group in candles.groupby(["station", "event_date"], sort=False)
    }
    records: list[dict] = []
    exclusions: list[dict] = []
    for current in predictions.itertuples(index=False):
        group = market_groups.get((current.station, current.event_date))
        if group is None:
            continue
        if group["event_ticker"].nunique() != 1:
            exclusions.append(
                {
                    "station": current.station,
                    "event_date": current.event_date,
                    "reason": "ambiguous_multiple_event_tickers",
                    "available": int(group["event_ticker"].nunique()),
                }
            )
            continue
        history = predictions[
            (predictions["station"] == current.station)
            & (predictions["decision_time"] < current.decision_time)
            & (predictions["outcome_available_time"] <= current.decision_time)
        ].tail(residual_window)
        if len(history) < minimum_history:
            exclusions.append(
                {
                    "station": current.station,
                    "event_date": current.event_date,
                    "reason": "insufficient_prior_weather_errors",
                    "available": len(history),
                }
            )
            continue
        residuals = history["residual_f"].to_numpy(dtype=float)
        centers = (group["floor_strike"] + group["cap_strike"]) / 2
        market_weights = group["yes_mid"].clip(lower=0.001)
        market_mu = float(np.average(centers, weights=market_weights))
        market_sigma = float(
            np.sqrt(np.average(np.square(centers - market_mu), weights=market_weights))
        )
        month = pd.Timestamp(current.event_date).month
        for row, center in zip(group.itertuples(index=False), centers, strict=True):
            lower_residual = current.pred_f - (float(row.cap_strike) + 0.5)
            upper_residual = current.pred_f - (float(row.floor_strike) - 0.5)
            weather_p = float(
                np.mean((residuals >= lower_residual) & (residuals < upper_residual))
            )
            market_mid = float(row.yes_mid)
            records.append(
                {
                    "station": current.station,
                    "event_date": current.event_date,
                    "event_ticker": row.event_ticker,
                    "bracket_ticker": row.bracket_ticker,
                    "decision_time": current.decision_time,
                    "outcome_available_time": current.outcome_available_time,
                    "result_yes": float(str(row.result).lower() == "yes"),
                    "yes_bid": float(row.yes_bid),
                    "yes_ask": float(row.yes_ask),
                    "execution_yes_bid": float(
                        getattr(row, "execution_yes_bid", row.yes_bid)
                    ),
                    "execution_yes_ask": float(
                        getattr(row, "execution_yes_ask", row.yes_ask)
                    ),
                    "market_mid": market_mid,
                    "market_spread": float(row.yes_ask - row.yes_bid),
                    "market_logit": float(logit(market_mid)),
                    "weather_p": weather_p,
                    "weather_logit_gap": float(logit(weather_p) - logit(market_mid)),
                    "pred_minus_market_mu": float(current.pred_f - market_mu),
                    "model_disagreement": float(abs(current.hrrr_conus - current.gfs_025)),
                    "bracket_center_minus_pred": float(center - current.pred_f),
                    "abs_bracket_center_minus_pred": float(abs(center - current.pred_f)),
                    "residual_mean": float(np.mean(residuals)),
                    "residual_std": float(np.std(residuals, ddof=1)),
                    "residual_mae": float(np.mean(np.abs(residuals))),
                    "market_event_sigma": market_sigma,
                    "month_sin": float(np.sin(2 * np.pi * month / 12)),
                    "month_cos": float(np.cos(2 * np.pi * month / 12)),
                    "weather_history": len(history),
                }
            )
    return pd.DataFrame(records), pd.DataFrame(exclusions)


def event_weights(frame: pd.DataFrame) -> np.ndarray:
    counts = frame.groupby(["station", "event_date"])["bracket_ticker"].transform("size")
    return (1 / counts).to_numpy(dtype=float)


def preprocessing() -> ColumnTransformer:
    numeric = Pipeline(
        [
            ("impute", SimpleImputer(strategy="median")),
            ("scale", StandardScaler()),
        ]
    )
    return ColumnTransformer(
        [
            ("numeric", numeric, NUMERIC_FEATURES),
            (
                "categorical",
                OneHotEncoder(handle_unknown="ignore", drop="first"),
                CATEGORICAL_FEATURES,
            ),
        ]
    )


@dataclass(frozen=True)
class ModelSpec:
    name: str
    kind: str
    parameter: float


MODEL_SPECS = [
    ModelSpec("market", "market", 0),
    ModelSpec("blend_010", "blend", 0.10),
    ModelSpec("blend_025", "blend", 0.25),
    ModelSpec("blend_050", "blend", 0.50),
    ModelSpec("logistic_c010", "logistic", 0.10),
    ModelSpec("logistic_c100", "logistic", 1.00),
    ModelSpec("ridge_010", "ridge", 10.0),
    ModelSpec("ridge_100", "ridge", 100.0),
    ModelSpec("gb_depth1", "boost", 1.0),
    ModelSpec("gb_depth2", "boost", 2.0),
]


def predict_model(spec: ModelSpec, train: pd.DataFrame, test: pd.DataFrame) -> np.ndarray:
    if spec.kind == "market":
        return test["market_mid"].to_numpy(dtype=float)
    if spec.kind == "blend":
        return sigmoid(
            test["market_logit"].to_numpy(dtype=float)
            + spec.parameter * test["weather_logit_gap"].to_numpy(dtype=float)
        )
    weights = event_weights(train)
    if spec.kind == "logistic":
        model = Pipeline(
            [
                ("preprocess", preprocessing()),
                (
                    "model",
                    LogisticRegression(
                        C=spec.parameter,
                        max_iter=3000,
                        class_weight=None,
                    ),
                ),
            ]
        )
        model.fit(train[FEATURES], train["result_yes"], model__sample_weight=weights)
        return model.predict_proba(test[FEATURES])[:, 1]
    if spec.kind == "ridge":
        model = Pipeline(
            [
                ("preprocess", preprocessing()),
                ("model", Ridge(alpha=spec.parameter)),
            ]
        )
        target = train["result_yes"] - train["market_mid"]
        model.fit(train[FEATURES], target, model__sample_weight=weights)
        correction = model.predict(test[FEATURES])
        return np.clip(test["market_mid"].to_numpy(dtype=float) + correction, 0.01, 0.99)
    transformed = preprocessing()
    x_train = transformed.fit_transform(train[FEATURES])
    x_test = transformed.transform(test[FEATURES])
    model = GradientBoostingClassifier(
        n_estimators=75,
        learning_rate=0.03,
        max_depth=int(spec.parameter),
        min_samples_leaf=25,
        random_state=20260726,
    )
    model.fit(x_train, train["result_yes"], sample_weight=weights)
    return model.predict_proba(x_test)[:, 1]


def monthly_walk_forward(
    features: pd.DataFrame,
    first_test_month: str,
    last_test_month: str,
    minimum_train_events: int,
) -> pd.DataFrame:
    features = features.copy()
    features["month"] = features["event_date"].str[:7]
    months = pd.period_range(first_test_month, last_test_month, freq="M").astype(str)
    outputs: list[pd.DataFrame] = []
    for month in months:
        test = features[features["month"] == month].copy()
        if test.empty:
            continue
        fold_decision = test["decision_time"].min()
        train = features[
            (features["event_date"] < f"{month}-01")
            & (features["outcome_available_time"] <= fold_decision)
        ].copy()
        train_events = train[["station", "event_ticker"]].drop_duplicates().shape[0]
        if train_events < minimum_train_events:
            continue
        for spec in MODEL_SPECS:
            scored = test.copy()
            scored["model"] = spec.name
            scored["probability"] = predict_model(spec, train, test)
            scored["train_events"] = train_events
            outputs.append(scored)
    if not outputs:
        return pd.DataFrame()
    return pd.concat(outputs, ignore_index=True)


def trades_for(scored: pd.DataFrame, threshold: float, fee_rate: float) -> pd.DataFrame:
    candidates = scored.copy()
    candidates["signal_yes_cost"] = np.ceil(
        (candidates["yes_ask"] + taker_fee(candidates["yes_ask"], fee_rate))
        * 100
        - 1e-12
    ) / 100
    signal_no_price = 1 - candidates["yes_bid"]
    candidates["signal_no_cost"] = np.ceil(
        (signal_no_price + taker_fee(signal_no_price, fee_rate)) * 100 - 1e-12
    ) / 100
    candidates["yes_ev"] = (
        candidates["probability"] - candidates["signal_yes_cost"]
    )
    candidates["no_ev"] = (
        1 - candidates["probability"] - candidates["signal_no_cost"]
    )
    candidates["side"] = np.where(candidates["yes_ev"] >= candidates["no_ev"], "yes", "no")
    candidates["expected_ev"] = candidates[["yes_ev", "no_ev"]].max(axis=1)
    execution_price = np.where(
        candidates["side"].eq("yes"),
        candidates["execution_yes_ask"],
        1 - candidates["execution_yes_bid"],
    )
    candidates["execution_price"] = execution_price
    candidates["execution_trade_fee"] = taker_fee(execution_price, fee_rate)
    candidates["execution_cost"] = np.ceil(
        (execution_price + candidates["execution_trade_fee"]) * 100 - 1e-12
    ) / 100
    candidates["execution_rounding_fee"] = (
        candidates["execution_cost"]
        - candidates["execution_price"]
        - candidates["execution_trade_fee"]
    )
    candidates["pnl"] = np.where(
        candidates["side"].eq("yes"),
        candidates["result_yes"] - candidates["execution_cost"],
        1 - candidates["result_yes"] - candidates["execution_cost"],
    )
    best = (
        candidates.sort_values(
            ["station", "event_date", "expected_ev", "bracket_ticker"],
            ascending=[True, True, False, True],
        )
        .drop_duplicates(["station", "event_date"], keep="first")
    )
    return best[best["expected_ev"] >= threshold].reset_index(drop=True)


def daily_pnl(
    trades: pd.DataFrame,
    calendar_start: str | None = None,
    calendar_end: str | None = None,
) -> np.ndarray:
    totals = trades.groupby("event_date")["pnl"].sum()
    if calendar_start is not None and calendar_end is not None:
        dates = pd.date_range(calendar_start, calendar_end, freq="D").strftime(
            "%Y-%m-%d"
        )
        totals = totals.reindex(dates, fill_value=0.0)
    return totals.to_numpy(dtype=float)


def sign_flip_p(
    trades: pd.DataFrame,
    draws: int,
    seed: int,
    calendar_start: str | None = None,
    calendar_end: str | None = None,
) -> tuple[float, list[float]]:
    if trades.empty:
        return 1.0, [0.0, 0.0]
    daily = daily_pnl(trades, calendar_start, calendar_end)
    null_rng = np.random.default_rng(seed)
    bootstrap_rng = np.random.default_rng(seed + 1)
    bootstrap = np.empty(draws, dtype=float)
    exceedances = 0
    chunk_size = min(25_000, draws)
    observed = daily.sum()
    for offset in range(0, draws, chunk_size):
        size = min(chunk_size, draws - offset)
        signs = null_rng.integers(0, 2, size=(size, len(daily))) * 2 - 1
        exceedances += int(((signs * daily).sum(axis=1) >= observed).sum())
        indices = bootstrap_rng.integers(0, len(daily), size=(size, len(daily)))
        bootstrap[offset : offset + size] = daily[indices].sum(axis=1)
    p_value = float((exceedances + 1) / (draws + 1))
    interval = [float(np.quantile(bootstrap, 0.025)), float(np.quantile(bootstrap, 0.975))]
    return p_value, interval


def moving_block_p(
    trades: pd.DataFrame,
    draws: int,
    seed: int,
    calendar_start: str,
    calendar_end: str,
    block_length: int,
) -> float:
    daily = daily_pnl(trades, calendar_start, calendar_end)
    if not np.any(daily):
        return 1.0
    centered = daily - daily.mean()
    rng = np.random.default_rng(seed)
    observed = daily.sum()
    blocks = int(np.ceil(len(daily) / block_length))
    offsets = np.arange(block_length)
    exceedances = 0
    chunk_size = min(25_000, draws)
    for position in range(0, draws, chunk_size):
        size = min(chunk_size, draws - position)
        starts = rng.integers(0, len(daily), size=(size, blocks))
        indices = (starts[:, :, None] + offsets) % len(daily)
        sampled = centered[indices].reshape(size, -1)[:, : len(daily)]
        exceedances += int((sampled.sum(axis=1) >= observed).sum())
    return float((exceedances + 1) / (draws + 1))


def candidate_summary(
    scored: pd.DataFrame, thresholds: list[float], fee_rate: float
) -> pd.DataFrame:
    records: list[dict] = []
    for model, model_rows in scored.groupby("model", sort=True):
        brier = brier_score_loss(model_rows["result_yes"], model_rows["probability"])
        cross_entropy = log_loss(
            model_rows["result_yes"], np.clip(model_rows["probability"], 0.01, 0.99)
        )
        for threshold in thresholds:
            trades = trades_for(model_rows, threshold, fee_rate)
            monthly = trades.groupby(trades["event_date"].str[:7])["pnl"].sum()
            p_value, interval = sign_flip_p(trades, 20_000, 20260726)
            records.append(
                {
                    "model": model,
                    "threshold": threshold,
                    "brier": brier,
                    "log_loss": cross_entropy,
                    "trades": len(trades),
                    "event_dates": trades["event_date"].nunique(),
                    "pnl": float(trades["pnl"].sum()),
                    "mean_pnl": float(trades["pnl"].mean()) if len(trades) else 0.0,
                    "minimum_month_pnl": float(monthly.min()) if len(monthly) else 0.0,
                    "positive_months": int((monthly > 0).sum()),
                    "tested_months": len(monthly),
                    "p_value": p_value,
                    "ci_low": interval[0],
                    "ci_high": interval[1],
                }
            )
    return pd.DataFrame(records)


def select_locked_candidate(summary: pd.DataFrame) -> pd.Series:
    eligible = summary[
        (summary["trades"] >= 50)
        & (summary["tested_months"] >= 2)
        & (summary["positive_months"] == summary["tested_months"])
    ].copy()
    if eligible.empty:
        eligible = summary[summary["trades"] >= 50].copy()
    # Stability is primary; total development PnL breaks ties. This rule is
    # fixed before the later holdout is collected.
    return eligible.sort_values(
        ["minimum_month_pnl", "pnl", "brier", "model", "threshold"],
        ascending=[False, False, True, True, True],
    ).iloc[0]


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--artifact-root", type=Path, default=DEFAULT_ARTIFACT_ROOT)
    parser.add_argument("--quotes-path", type=Path, default=DEFAULT_QUOTES)
    parser.add_argument("--predictions", type=Path, default=DEFAULT_PREDICTIONS)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--start", default="2026-01-01")
    parser.add_argument("--end", default="2026-06-30")
    parser.add_argument("--first-test-month", default="2026-04")
    parser.add_argument("--last-test-month", default="2026-06")
    parser.add_argument("--residual-window", type=int, default=90)
    parser.add_argument("--minimum-history", type=int, default=30)
    parser.add_argument("--minimum-train-events", type=int, default=150)
    parser.add_argument("--fee-rate", type=float, default=0.07)
    args = parser.parse_args()

    candle_path = args.quotes_path
    if not candle_path.exists():
        candle_path = (
            args.artifact_root
            / "data/market_candles/locked_t24_native/kalshi_exact_t24_candles.csv"
        )
    candles = load_valid_candles(candle_path, args.start, args.end)
    predictions = pd.read_csv(args.predictions, low_memory=False)
    features, exclusions = build_feature_rows(
        candles, predictions, args.residual_window, args.minimum_history
    )
    scored = monthly_walk_forward(
        features,
        args.first_test_month,
        args.last_test_month,
        args.minimum_train_events,
    )
    if scored.empty:
        raise RuntimeError("No walk-forward folds were eligible")
    thresholds = [0.01, 0.05, 0.10, 0.15, 0.20, 0.25, 0.30]
    summary = candidate_summary(scored, thresholds, args.fee_rate)
    locked = select_locked_candidate(summary)
    locked_rows = scored[scored["model"].eq(locked["model"])]
    locked_trades = trades_for(
        locked_rows, float(locked["threshold"]), args.fee_rate
    )
    args.output_dir.mkdir(parents=True, exist_ok=True)
    features.to_csv(args.output_dir / "causal_market_features.csv", index=False)
    exclusions.to_csv(args.output_dir / "feature_exclusions.csv", index=False)
    scored.to_csv(args.output_dir / "walk_forward_predictions.csv", index=False)
    summary.to_csv(args.output_dir / "candidate_summary.csv", index=False)
    locked_trades.to_csv(args.output_dir / "development_trades.csv", index=False)
    policy = {
        "name": "market_prior_weather_correction_v1",
        "locked_before_holdout": False,
        "locked_before_holdout_data_access_in_this_experiment": True,
        "holdout_class": "researcher-sealed retrospective out-of-sample",
        "development_end": args.end,
        "holdout_start": "2026-07-01",
        "holdout_end": "2026-07-25",
        "model": str(locked["model"]),
        "model_formula": (
            "sigmoid(market_logit + 0.25 * "
            "(weather_logit - market_logit))"
        ),
        "minimum_expected_ev": float(locked["threshold"]),
        "fee_formula": (
            "trade_fee=ceil_centicent(0.07*price*(1-price)); "
            "one_contract_non_direct_cost=ceil_cent(price+trade_fee)"
        ),
        "account_precision": "non-direct member, nearest $0.01 balance",
        "fee_rate": args.fee_rate,
        "signal_quotes": candle_path.relative_to(ROOT).as_posix(),
        "execution_rule": (
            "closing bid/ask of the one-minute candle ending 60 seconds after "
            "the signal decision"
        ),
        "residual_window": args.residual_window,
        "minimum_history": args.minimum_history,
        "feature_columns": FEATURES,
        "selection_rule": (
            "maximize worst complete-month PnL among candidates with >=50 trades "
            "and positive PnL in every tested month; break ties by total PnL then Brier"
        ),
        "excluded_market_series": {
            "KXHIGHCHI": (
                "market lineage uses KMDW while repository weather/lake features "
                "use KORD; excluded until station lineage is resolved"
            )
        },
        "holdout_protocol": {
            "window": "2026-07-01 through 2026-07-25 inclusive",
            "policy_count": 1,
            "primary_metric": "total net taker PnL",
            "primary_test": (
                "one-sided event-date-block sign-flip randomization test against "
                "zero PnL with 1000000 draws and seed 20260726"
            ),
            "dependence_robust_test": (
                "one-sided centered circular moving-block bootstrap with "
                "3-day blocks, 1000000 draws, and seed 20260728"
            ),
            "confidence_interval": (
                "95% event-date nonparametric bootstrap with 1000000 draws and "
                "seed 20260727"
            ),
            "alpha": 0.05,
            "required_stations": [
                "KATL",
                "KBOS",
                "KDCA",
                "KDEN",
                "KHOU",
                "KLAX",
                "KMIA",
                "KNYC",
                "KPHL",
                "KPHX",
                "KSEA",
                "KSFO",
            ],
            "minimum_prediction_events": 300,
            "minimum_exact_quote_events": 180,
            "success_rule": (
                "total net PnL > 0, both one-sided p-values < 0.05, and every "
                "leakage gate passes"
            ),
            "trade_rule": (
                "at most one between-bracket trade per station-date; choose the "
                "highest signal-time expected EV and require EV >= 0.05"
            ),
            "adaptation": (
                "rolling weather residuals may use only observations whose "
                "outcome_available_time is no later than the current decision"
            ),
            "no_optional_stopping": (
                "July 1-25 is one fixed test. Later dates may not be appended to "
                "rescue its p-value."
            ),
        },
        "source_hashes_normalized_sha256": {
            args.predictions.relative_to(ROOT).as_posix(): normalized_text_sha256(
                args.predictions
            ),
            candle_path.relative_to(ROOT).as_posix(): normalized_text_sha256(
                candle_path
            ),
        },
        "implementation_hashes_normalized_sha256": {
            Path(__file__).resolve().relative_to(ROOT).as_posix(): normalized_text_sha256(
                Path(__file__).resolve()
            ),
            (
                ROOT / "scripts/research/materialize_t24_one_minute_execution.py"
            ).relative_to(ROOT).as_posix(): normalized_text_sha256(
                ROOT / "scripts/research/materialize_t24_one_minute_execution.py"
            ),
            (
                ROOT / "scripts/research/evaluate_market_prior_holdout.py"
            ).relative_to(ROOT).as_posix(): normalized_text_sha256(
                ROOT / "scripts/research/evaluate_market_prior_holdout.py"
            ),
        },
        "development_metrics": {
            key: (
                int(value)
                if key in {"trades", "event_dates", "positive_months", "tested_months"}
                else float(value)
                if isinstance(value, (np.floating, float))
                else value
            )
            for key, value in locked.to_dict().items()
        },
    }
    (args.output_dir / "locked_policy.json").write_text(
        json.dumps(policy, indent=2, sort_keys=True), encoding="utf-8"
    )
    report = [
        "# Market-Prior Weather Correction",
        "",
        "This development run uses monthly walk-forward predictions only. July is",
        "a sealed retrospective holdout and must not be loaded before the policy",
        "in `locked_policy.json` is committed.",
        "",
        "## Locked Development Candidate",
        "",
        *[f"- {key}: {value}" for key, value in policy["development_metrics"].items()],
        "",
        "A development p-value is descriptive after model/threshold selection. Only",
        "the locked July 1-25 date-block test can supply retrospective OOS evidence.",
        "The test is one-sided with alpha 0.05; later dates cannot be appended to",
        "rescue a failed result. A separately locked prospective window is stronger.",
        "",
    ]
    (args.output_dir / "analysis_report.md").write_text(
        "\n".join(report), encoding="utf-8"
    )
    print(json.dumps(policy, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
