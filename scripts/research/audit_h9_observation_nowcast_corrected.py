"""Forensic correction of the legacy H9 observation-nowcast backtest.

This audit freezes the published H9 parameters and repairs arithmetic only:
deduplication, executable YES asks, the current Kalshi taker-fee formula, and
date-level inference including zero-trade days. It deliberately evaluates the
published mixed signal separately from an observation-only signal because the
former uses stitched Open-Meteo historical forecasts without run lineage.
"""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd


ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))
from market_prior_weather_correction import (  # noqa: E402
    moving_block_p,
    sign_flip_p,
    taker_fee,
)


INPUT_DATASET = (
    ROOT / "reports/research/h9_observation_nowcast/h9_nowcast_dataset.csv"
)
LEGACY_TRADES = ROOT / "reports/research/h9_observation_nowcast/h9_trades.csv"
OUTPUT_DIR = ROOT / "reports/research/h9_observation_nowcast/corrected_forensic_audit"
TEST_START = "2026-04-01"
TEST_END = "2026-06-30"
MARGIN_F = 3.0
MIN_MIDPOINT = 0.20
MAX_MIDPOINT = 0.80
FEE_RATE = 0.07
DRAWS = 1_000_000
SEED = 20260727
STATION_MISMATCH_CITIES = {"Chicago", "Houston"}


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def candidate_mask(rows: pd.DataFrame, signal: pd.Series) -> pd.Series:
    strike = rows["strike_type"].astype(str).str.strip()
    greater = (
        strike.eq("greater")
        & rows["floor_strike"].notna()
        & signal.gt(rows["floor_strike"] + MARGIN_F)
    )
    less = (
        strike.eq("less")
        & rows["cap_strike"].notna()
        & signal.lt(rows["cap_strike"] - MARGIN_F)
    )
    between = (
        strike.eq("between")
        & rows["floor_strike"].notna()
        & rows["cap_strike"].notna()
        & signal.ge(rows["floor_strike"] + MARGIN_F)
        & signal.le(rows["cap_strike"] - MARGIN_F)
    )
    return (
        (greater | less | between)
        & rows["market_midpoint"].between(MIN_MIDPOINT, MAX_MIDPOINT)
        & rows["market_ask"].notna()
    )


def corrected_trades(
    rows: pd.DataFrame,
    signal_column: str,
    *,
    exclude_station_mismatches: bool,
) -> pd.DataFrame:
    candidates = rows[candidate_mask(rows, rows[signal_column])].copy()
    if exclude_station_mismatches:
        candidates = candidates[
            ~candidates["city"].isin(STATION_MISMATCH_CITIES)
        ].copy()
    key = ["city", "event_date", "checkpoint", "bracket_ticker"]
    candidates = (
        candidates.sort_values(key)
        .drop_duplicates(key, keep="first")
        .reset_index(drop=True)
    )
    candidates["signal_column"] = signal_column
    candidates["execution_price"] = candidates["market_ask"]
    candidates["execution_trade_fee"] = taker_fee(
        candidates["execution_price"], FEE_RATE
    )
    candidates["execution_cost"] = (
        np.ceil(
            (
                candidates["execution_price"]
                + candidates["execution_trade_fee"]
            )
            * 100
            - 1e-12
        )
        / 100
    )
    candidates["execution_rounding_fee"] = (
        candidates["execution_cost"]
        - candidates["execution_price"]
        - candidates["execution_trade_fee"]
    )
    candidates["pnl"] = (
        candidates["actual_won"].astype(float) - candidates["execution_cost"]
    )
    candidates["forecast_component_active"] = candidates[
        "nowcast_max"
    ].gt(candidates["observed_max_sofar"] + 1e-12)
    return candidates


def summarize(trades: pd.DataFrame) -> dict[str, object]:
    sign_p, interval = sign_flip_p(
        trades,
        DRAWS,
        SEED,
        TEST_START,
        TEST_END,
    )
    block3 = moving_block_p(
        trades,
        DRAWS,
        SEED + 2,
        TEST_START,
        TEST_END,
        3,
    )
    block7 = moving_block_p(
        trades,
        DRAWS,
        SEED + 3,
        TEST_START,
        TEST_END,
        7,
    )
    by_city = trades.groupby("city")["pnl"].agg(["count", "sum", "mean"])
    by_checkpoint = trades.groupby("checkpoint")["pnl"].agg(
        ["count", "sum", "mean"]
    )
    return {
        "trades": int(len(trades)),
        "station_date_checkpoints": int(
            trades[["city", "event_date", "checkpoint"]]
            .drop_duplicates()
            .shape[0]
        ),
        "trade_dates": int(trades["event_date"].nunique()),
        "pnl_dollars": float(trades["pnl"].sum()),
        "mean_pnl_dollars": float(trades["pnl"].mean()),
        "win_rate": float(trades["actual_won"].mean()),
        "sign_flip_p": sign_p,
        "date_bootstrap_95ci_dollars": interval,
        "centered_moving_block_p_3day": block3,
        "centered_moving_block_p_7day": block7,
        "positive_cities": int(by_city["sum"].gt(0).sum()),
        "cities_tested": int(len(by_city)),
        "forecast_component_active_trades": int(
            trades["forecast_component_active"].sum()
        ),
        "by_city": by_city.to_dict(orient="index"),
        "by_checkpoint": by_checkpoint.to_dict(orient="index"),
    }


def legacy_corruption_audit() -> dict[str, object]:
    legacy = pd.read_csv(LEGACY_TRADES)
    expected_fee = taker_fee(legacy["entry_ask"], FEE_RATE)
    expected_cost = (
        np.ceil((legacy["entry_ask"] + expected_fee) * 100 - 1e-12) / 100
    )
    expected_pnl = legacy["actual_won"].astype(float) - expected_cost
    mismatched = ~np.isclose(
        legacy["pnl_taker"].to_numpy(dtype=float),
        expected_pnl.to_numpy(dtype=float),
    )
    duplicate_key = ["city", "event_date", "checkpoint", "bracket_ticker"]
    return {
        "legacy_rows": int(len(legacy)),
        "duplicate_trade_rows": int(legacy.duplicated(duplicate_key).sum()),
        "rows_whose_saved_pnl_does_not_match_its_own_trade": int(
            mismatched.sum()
        ),
        "cause": (
            "np.random.shuffle(test_trades['pnl_taker'].values) mutates the "
            "DataFrame column because .values is a view"
        ),
    }


def main() -> int:
    rows = pd.read_csv(INPUT_DATASET, low_memory=False)
    rows["event_date"] = rows["event_date"].astype(str).str[:10]
    rows = rows[
        rows["event_date"].between(TEST_START, TEST_END)
    ].copy()

    variants = {
        "published_mixed_signal": corrected_trades(
            rows, "nowcast_max", exclude_station_mismatches=False
        ),
        "published_mixed_signal_excluding_station_mismatches": (
            corrected_trades(
                rows, "nowcast_max", exclude_station_mismatches=True
            )
        ),
        "observation_only": corrected_trades(
            rows, "observed_max_sofar", exclude_station_mismatches=False
        ),
        "observation_only_excluding_station_mismatches": corrected_trades(
            rows,
            "observed_max_sofar",
            exclude_station_mismatches=True,
        ),
    }
    summaries = {name: summarize(frame) for name, frame in variants.items()}

    khou_path = (
        ROOT
        / "reports/research/h2_asos_observation_lag/asos_1min_data"
        / "KHOU_asos_1min.csv"
    )
    iah_path = khou_path.with_name("IAH_asos_1min.csv")
    summary = {
        "audit": "H9 observation nowcast corrected forensic audit",
        "test_period": [TEST_START, TEST_END],
        "frozen_parameters": {
            "margin_f": MARGIN_F,
            "minimum_midpoint": MIN_MIDPOINT,
            "maximum_midpoint": MAX_MIDPOINT,
            "fee_rate": FEE_RATE,
            "draws": DRAWS,
            "no_parameter_retuning": True,
        },
        "input_sha256": {
            str(INPUT_DATASET.relative_to(ROOT)): sha256(INPUT_DATASET),
            str(LEGACY_TRADES.relative_to(ROOT)): sha256(LEGACY_TRADES),
            str(khou_path.relative_to(ROOT)): sha256(khou_path),
            str(iah_path.relative_to(ROOT)): sha256(iah_path),
        },
        "legacy_trade_corruption": legacy_corruption_audit(),
        "station_lineage": {
            "Chicago": (
                "H9 uses KORD/ORD observations, while KXHIGHCHI is mapped to "
                "KMDW in the current canonical series mapping."
            ),
            "Houston": (
                "H9 reads KHOU_asos_1min.csv, but that file is byte-identical "
                "to IAH_asos_1min.csv and therefore is not KHOU evidence."
            ),
            "khou_file_equals_iah_file": sha256(khou_path) == sha256(iah_path),
        },
        "forecast_lineage": {
            "published_mixed_signal": (
                "max(observed_max_sofar, ensemble_mean_f), where "
                "ensemble_mean_f came from Open-Meteo Historical Forecast "
                "best-match hourly data merged by valid hour. It has no "
                "model-cycle or publication timestamp in this dataset."
            ),
            "observation_only": (
                "Removes the uncertified forecast component but still uses "
                "IEM observation timestamps, not preserved receipt timestamps."
            ),
        },
        "variants": summaries,
        "verdict": {
            "published_h9_verified": False,
            "reason": (
                "The corrected mixed signal is statistically positive, but "
                "the signal depends on forecast data without causal run "
                "lineage and contains two settlement-station mismatches. The "
                "observation-only replacement is not significant."
            ),
            "next_required_test": (
                "Replace ensemble_mean_f with NOAA-native forecast slices "
                "certified available before each signal, use the correct "
                "settlement station and local-day observation window, execute "
                "at a later exact ask, then test an untouched geography."
            ),
        },
    }

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    for name, frame in variants.items():
        frame.to_csv(OUTPUT_DIR / f"{name}_trades.csv", index=False)
    (OUTPUT_DIR / "summary.json").write_text(
        json.dumps(summary, indent=2, sort_keys=True),
        encoding="utf-8",
    )
    print(json.dumps(summary["verdict"], indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
