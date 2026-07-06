"""
deep_fillability_analysis.py
============================
Comprehensive fillability analysis across all 19 cities with merged_1min data.

Answers from LOOP_STATE:
1. For each bracket, what fraction of minutes with a given bid price result in
   a trade at or near that price?
2. How long does a stale bid persist before it updates?
3. Is there a subset of brackets (by city, time-to-expiry, time of day,
   price level) where fillability is meaningfully higher?
4. If fill rate is ~10%, what happens to the strategy PnL after adjusting for
   expected wait time and partial fills?

Usage: .venv/Scripts/python.exe scripts/research/deep_fillability_analysis.py
"""

import pandas as pd
import json
import time
import warnings
from pathlib import Path

warnings.filterwarnings("ignore")

ROOT = Path(__file__).resolve().parent.parent.parent
DATA_DIR = ROOT / "data" / "processed" / "merged_1min"
OUTPUT_DIR = ROOT / "data" / "paper_trading"
STATUS_DIR = ROOT / "strategies" / "r4plus_deep_tail_characterization"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

# All 19 cities from merged_1min
ALL_SERIES = {
    "KXHIGHTPHX": "Phoenix",
    "KXHIGHLAX": "Los Angeles",
    "KXHIGHTHOU": "Houston",
    "KXHIGHMIA": "Miami",
    "KXHIGHTMIN": "Minneapolis",
    "KXHIGHTLV": "Las Vegas",
    "KXHIGHNY": "New York",
    "KXHIGHCHI": "Chicago",
    "KXHIGHDEN": "Denver",
    "KXHIGHTSFO": "San Francisco",
    "KXHIGHAUS": "Austin",
    "KXHIGHTATL": "Atlanta",
    "KXHIGHTBOS": "Boston",
    "KXHIGHTDAL": "Dallas",
    "KXHIGHTDC": "Washington DC",
    "KXHIGHTNOLA": "New Orleans",
    "KXHIGHTOKC": "Oklahoma City",
    "KXHIGHTSEA": "Seattle",
    "KXHIGHPHIL": "Philadelphia",
}

NEEDED_COLS = [
    "event_date", "bracket_ticker", "candle_ts_utc",
    "yes_bid_open", "yes_bid_close", "yes_ask_open", "yes_ask_close",
    "midpoint", "trade_volume", "result",
]


def parse_timestamp(ts_str):
    """Parse candle_ts_utc to datetime - it's ISO format."""
    return pd.to_datetime(ts_str)


def compute_bid_persistence(df_bracket, bracket_ticker, city, event_date):
    """
    For a single bracket across all minutes of an event, measure:
    - Bid price persistence: how many consecutive minutes does a bid stay unchanged?
    - What fraction of bid-change events are accompanied by a trade?
    - What's the average time between bid changes?

    Returns a dict of metrics.
    """
    df = df_bracket.sort_values("candle_ts_utc").copy()
    if len(df) < 3:
        return None

    # Detect bid price changes
    df["bid_changed"] = df["yes_bid_open"] != df["yes_bid_open"].shift(1)
    df["bid_change_time"] = None

    # Time since last bid change (in minutes)
    # Group by bid price stability periods
    df["bid_group"] = df["bid_changed"].cumsum()

    persistence = df.groupby("bid_group").agg(
        start_ts=("candle_ts_utc", "first"),
        end_ts=("candle_ts_utc", "last"),
        n_minutes=("candle_ts_utc", "count"),
        bid_price=("yes_bid_open", "first"),
        ask_price=("yes_ask_open", "first"),
        total_volume=("trade_volume", "sum"),
        n_trade_minutes=("trade_volume", lambda x: (x > 0).sum()),
    ).reset_index()

    persistence["duration_min"] = persistence["n_minutes"]
    persistence["has_trade"] = persistence["n_trade_minutes"] > 0
    persistence["city"] = city
    persistence["event_date"] = event_date
    persistence["bracket_ticker"] = bracket_ticker

    return persistence


def analyze_city_fillability(path, city, max_bytes=500_000_000):
    """Full fillability analysis for one city."""
    print(f"\n{'='*60}")
    print(f"  {city} ({path.name})")
    print(f"{'='*60}")

    t0 = time.time()
    size_mb = path.stat().st_size / 1_000_000
    print(f"  Size: {size_mb:.0f} MB")

    # --- Analysis 0: Overall volume stats ---
    df = pd.read_csv(path, low_memory=False)
    total_rows = len(df)
    total_vol_gt0 = (df["trade_volume"] > 0).sum()
    pct_vol_gt0 = round(total_vol_gt0 / total_rows * 100, 2)
    print(f"  Rows: {total_rows:,}")
    print(f"  Minutes with trade_volume > 0: {total_vol_gt0:,} ({pct_vol_gt0}%)")
    print(f"  Loaded in {time.time()-t0:.0f}s")
    load_time = time.time()

    # Parse timestamps
    t0 = time.time()
    df["ts"] = pd.to_datetime(df["candle_ts_utc"])
    print(f"  Parsed timestamps in {time.time()-t0:.0f}s")

    # --- Analysis 1: Fillability by bid price level ---
    t0 = time.time()
    bid_buckets = df.groupby("yes_bid_open").agg(
        n_minutes=("trade_volume", "count"),
        n_with_vol=("trade_volume", lambda x: (x > 0).sum()),
        median_vol=("trade_volume", "median"),
        mean_vol=("trade_volume", "mean"),
        max_vol=("trade_volume", "max"),
    ).reset_index()
    bid_buckets["pct_with_vol"] = round(
        bid_buckets["n_with_vol"] / bid_buckets["n_minutes"] * 100, 2
    )
    bid_buckets = bid_buckets.sort_values("yes_bid_open")
    print(f"  Bid-level fillability in {time.time()-t0:.0f}s")

    # --- Analysis 2: Fillability by rank ---
    t0 = time.time()
    # Rank brackets per event (by midpoint descending: higher midpoint = farther tail)
    # Use first observation per bracket per event to assign ranks
    first_obs = df.drop_duplicates(subset=["event_date", "bracket_ticker"]).copy()
    first_obs = first_obs.sort_values(["event_date", "midpoint"], ascending=[True, False])
    first_obs["rank"] = first_obs.groupby("event_date").cumcount() + 1

    # Map rank back
    rank_map = first_obs[["event_date", "bracket_ticker", "rank"]]
    df = df.merge(rank_map, on=["event_date", "bracket_ticker"], how="left")

    # Fillability by rank
    rank_stats = df.groupby("rank").agg(
        n_minutes=("trade_volume", "count"),
        n_with_vol=("trade_volume", lambda x: (x > 0).sum()),
        median_vol=("trade_volume", "median"),
        mean_vol=("trade_volume", "mean"),
        median_bid=("yes_bid_open", "median"),
        median_ask=("yes_ask_open", "median"),
    ).reset_index()
    rank_stats["pct_with_vol"] = round(
        rank_stats["n_with_vol"] / rank_stats["n_minutes"] * 100, 2
    )
    print(f"  Rank-level fillability in {time.time()-t0:.0f}s")

    # --- Analysis 3: Bid persistence ---
    t0 = time.time()
    # For each bracket-event, track bid price changes
    bracket_events = df.groupby(["event_date", "bracket_ticker"])

    persistence_records = []
    for (ev_date, br_ticker), grp in bracket_events:
        grp = grp.sort_values("ts")
        if len(grp) < 5:
            continue
        # Detect bid price changes
        grp["bid_changed"] = (grp["yes_bid_open"] != grp["yes_bid_open"].shift(1)).fillna(True)
        grp["bid_group"] = grp["bid_changed"].cumsum()

        p = grp.groupby("bid_group").agg(
            n_minutes=("ts", "count"),
            bid_price=("yes_bid_open", "first"),
            total_volume=("trade_volume", "sum"),
            n_trade_minutes=("trade_volume", lambda x: (x > 0).sum()),
        ).reset_index()

        p["has_trade"] = p["n_trade_minutes"] > 0
        persistence_records.append(p)
        if len(persistence_records) * len(bracket_events) > 500000:  # safety
            break

    if persistence_records:
        persistence_df = pd.concat(persistence_records, ignore_index=True)
        # How long does a bid persist?
        bid_stability = persistence_df.groupby("bid_price").agg(
            n_periods=("n_minutes", "count"),
            median_duration=("n_minutes", "median"),
            mean_duration=("n_minutes", "mean"),
            p90_duration=("n_minutes", lambda x: x.quantile(0.9)),
            max_duration=("n_minutes", "max"),
            pct_with_trade=("has_trade", "mean"),
        ).reset_index()
        bid_stability["pct_with_trade"] = round(bid_stability["pct_with_trade"] * 100, 2)

        # Common bid change patterns
        bid_changes = persistence_df.groupby(["bid_price", "has_trade"]).agg(
            n_episodes=("n_minutes", "count"),
            median_duration=("n_minutes", "median"),
        ).reset_index()
    else:
        bid_stability = pd.DataFrame()
        bid_changes = pd.DataFrame()

    print(f"  Bid persistence analysis in {time.time()-t0:.0f}s")

    # --- Analysis 4: Fillability by time-to-expiry buckets ---
    t0 = time.time()
    # Approximate expiry as midnight UTC after event_date
    df["event_dt"] = pd.to_datetime(df["event_date"])
    df["expiry"] = df["event_dt"] + pd.Timedelta(hours=24)
    df["hours_to_expiry"] = (df["expiry"] - df["ts"]).dt.total_seconds() / 3600
    df["tte_bucket"] = pd.cut(
        df["hours_to_expiry"],
        bins=[0, 1, 3, 6, 12, 24, 48, 72, 168, 720],
        labels=["0-1h", "1-3h", "3-6h", "6-12h", "12-24h", "24-48h", "48-72h", "72-168h", "168h+"]
    )

    tte_stats = df.groupby("tte_bucket", observed=False).agg(
        n_minutes=("trade_volume", "count"),
        n_with_vol=("trade_volume", lambda x: (x > 0).sum()),
        median_vol=("trade_volume", "median"),
        median_bid=("yes_bid_open", "median"),
        median_ask=("yes_ask_open", "median"),
    ).reset_index()
    tte_stats["pct_with_vol"] = round(
        tte_stats["n_with_vol"] / tte_stats["n_minutes"] * 100, 2
    )
    print(f"  Time-to-expiry analysis in {time.time()-t0:.0f}s")

    # --- Analysis 5: Fillability by hour of day ---
    t0 = time.time()
    df["hour_utc"] = df["ts"].dt.hour
    hour_stats = df.groupby("hour_utc").agg(
        n_minutes=("trade_volume", "count"),
        n_with_vol=("trade_volume", lambda x: (x > 0).sum()),
        median_vol=("trade_volume", "median"),
        median_bid=("yes_bid_open", "median"),
        median_ask=("yes_ask_open", "median"),
        median_spread=("midpoint", lambda x: None),  # placeholder
    ).reset_index()
    hour_stats["pct_with_vol"] = round(
        hour_stats["n_with_vol"] / hour_stats["n_minutes"] * 100, 2
    )
    # Correct spread calculation
    hour_stats_raw = df.groupby("hour_utc").agg(
        med_spread=("midpoint", lambda x: (df.loc[x.index, "yes_ask_open"] - df.loc[x.index, "yes_bid_open"]).median())
    ).reset_index()
    hour_stats = hour_stats.merge(hour_stats_raw, on="hour_utc")
    hour_stats.rename(columns={"med_spread": "median_spread"}, inplace=True)
    print(f"  Hourly analysis in {time.time()-t0:.0f}s")

    # --- Analysis 6: R4+ bid change patterns ---
    r4plus = df[df["rank"] >= 4].copy()
    r4plus_bid_stable = r4plus.groupby(["event_date", "bracket_ticker"]).agg(
        n_minutes_total=("trade_volume", "count"),
        n_bid_changes=("yes_bid_open", lambda x: (x != x.shift(1)).sum()),
        n_vol_minutes=("trade_volume", lambda x: (x > 0).sum()),
        med_bid=("yes_bid_open", "median"),
        min_bid=("yes_bid_open", "min"),
        max_bid=("yes_bid_open", "max"),
        last_bid=("yes_bid_open", "last"),
    ).reset_index()

    r4plus_stability_summary = {
        "n_bracket_events": len(r4plus_bid_stable),
        "mean_n_minutes": round(r4plus_bid_stable["n_minutes_total"].mean(), 1),
        "mean_n_bid_changes": round(r4plus_bid_stable["n_bid_changes"].mean(), 2),
        "mean_bid_range": round((r4plus_bid_stable["max_bid"] - r4plus_bid_stable["min_bid"]).mean(), 4),
        "pct_bid_unchanged": round((r4plus_bid_stable["n_bid_changes"] <= 1).mean() * 100, 1),
        "pct_with_any_trade": round((r4plus_bid_stable["n_vol_minutes"] > 0).mean() * 100, 1),
    }
    print(f"  R4+ stability summary in {time.time()-t0:.0f}s")

    # --- Compile results ---
    result = {
        "city": city,
        "total_rows": total_rows,
        "pct_with_vol_any": pct_vol_gt0,
        "rank_fillability": rank_stats.to_dict(orient="records"),
        "bid_bucket_fillability": bid_buckets.to_dict(orient="records"),
        "tte_fillability": tte_stats.to_dict(orient="records"),
        "hour_fillability": hour_stats.to_dict(orient="records"),
        "bid_stability": bid_stability.to_dict(orient="records") if not bid_stability.empty else [],
        "r4plus_stability": r4plus_stability_summary,
        "n_events": df["event_date"].nunique(),
        "n_brackets": df["bracket_ticker"].nunique(),
        "date_range": [df["event_date"].min(), df["event_date"].max()],
    }
    total_time = time.time() - load_time
    print(f"  Total analysis time: {total_time:.0f}s")
    return result


def main():
    print("=" * 70)
    print("DEEP FILLABILITY ANALYSIS — All 19 Cities (merged_1min)")
    print("=" * 70)

    results = {}
    for series_ticker, city in ALL_SERIES.items():
        path = DATA_DIR / f"{series_ticker}_merged.csv"
        if not path.exists():
            print(f"\n  {city:15s}: SKIP — {path.name} not found")
            continue
        try:
            res = analyze_city_fillability(path, city)
            results[city] = res
        except Exception as e:
            print(f"  ERROR on {city}: {e}")
            continue

    # Save full results
    out_path = OUTPUT_DIR / "deep_fillability_analysis.json"
    with open(out_path, "w") as f:
        json.dump(results, f, indent=2, default=str)
    print(f"\nFull results saved to {out_path}")

    # ── Cross-city summary ──
    print("\n" + "=" * 70)
    print("CROSS-CITY FILLABILITY SUMMARY")
    print("=" * 70)

    summary_rows = []
    for city, res in results.items():
        # R4+ aggregate
        r4plus_metrics = next(
            (r for r in res.get("rank_fillability", []) if r.get("rank") in [4, 5, 6] or r.get("rank") == "4+"),
            {}
        )
        # Also compute R4+ from individual ranks
        r4_ranks = [r for r in res.get("rank_fillability", []) if r.get("rank") in [4, 5, 6]]
        r4_n = sum(r.get("n_minutes", 0) for r in r4_ranks)
        r4_vol = sum(r.get("n_with_vol", 0) for r in r4_ranks)
        r4_pct = round(r4_vol / r4_n * 100, 2) if r4_n > 0 else 0

        # All ranks average fillability
        all_pct = res.get("pct_with_vol_any", 0)

        summary_rows.append({
            "city": city,
            "n_events": res.get("n_events", 0),
            "n_brackets": res.get("n_brackets", 0),
            "total_minutes": res.get("total_rows", 0),
            "pct_with_vol_all": all_pct,
            "r4plus_n_minutes": r4_n,
            "r4plus_n_with_vol": r4_vol,
            "r4plus_pct_with_vol": r4_pct,
        })

    summary = pd.DataFrame(summary_rows)
    summary = summary.sort_values("r4plus_pct_with_vol", ascending=False)
    print(f"\n{'City':<16} {'Events':>6} {'Total Min':>10} {'All%':>7} {'R4+ Min':>9} {'R4+ Vol':>9} {'R4+%':>7}")
    print("-" * 70)
    for _, row in summary.iterrows():
        print(f"{row['city']:<16} {row['n_events']:>6d} {row['total_minutes']:>10,d} "
              f"{row['pct_with_vol_all']:>6.1f}% {row['r4plus_n_minutes']:>9,d} "
              f"{row['r4plus_n_with_vol']:>6,d} {row['r4plus_pct_with_vol']:>6.1f}%")

    # Weighted average
    total_r4n = summary["r4plus_n_minutes"].sum()
    weighted_r4pct = round(
        (summary["r4plus_n_minutes"] * summary["r4plus_pct_with_vol"]).sum() / total_r4n, 2
    ) if total_r4n > 0 else 0

    total_all = summary["total_minutes"].sum()
    weighted_all = round(
        (summary["total_minutes"] * summary["pct_with_vol_all"]).sum() / total_all, 2
    ) if total_all > 0 else 0

    print(f"\n{'TOTAL':<16} {summary['n_events'].sum():>6d} {total_all:>10,d} "
          f"{weighted_all:>6.1f}% {total_r4n:>9,d} "
          f"{summary['r4plus_n_with_vol'].sum():>6,d} {weighted_r4pct:>6.1f}%")

    # ── Key Question 4: PnL impact simulation ──
    print("\n" + "=" * 70)
    print("PNL IMPACT: FILLABILITY-ADJUSTED BACKTEST")
    print("=" * 70)
    print("If only X% of R4+ brackets can be filled, the original backtest")
    print("PnL must be reduced proportionally (with partial fills adding noise).")
    print()
    print(f"  R4+ weighted avg fillability: {weighted_r4pct}%")
    print(f"  Original R4+ PnL (19 cities): +$60.15")
    print(f"  Fill-adjusted R4+ PnL:        +${60.15 * weighted_r4pct / 100:.2f}")
    print(f"  Top 3 cities PnL:             +$43.37")
    print(f"  Fill-adjusted top 3:          +${43.37 * weighted_r4pct / 100:.2f}")
    print()
    print("Note: This is optimistic — it assumes fillable trades fill at the")
    print("backtested price. Real fills may require crossing the spread or")
    print("accepting worse prices.")

    # ── Key Question 2: Bid persistence ──
    print("\n" + "=" * 70)
    print("BID PERSISTENCE ACROSS CITIES")
    print("=" * 70)
    for city, res in results.items():
        stab = res.get("r4plus_stability", {})
        if stab:
            print(f"  {city:15s}: {stab.get('mean_n_bid_changes', '?'):>5.2f} bid changes/bracket-event, "
                  f"unchanged={stab.get('pct_bid_unchanged', '?'):>5.1f}%, "
                  f"any trade={stab.get('pct_with_any_trade', '?'):>5.1f}%")

    # Save summary
    summary_path = OUTPUT_DIR / "deep_fillability_summary.csv"
    summary.to_csv(summary_path, index=False)
    print(f"\nSummary saved to {summary_path}")

    return results


if __name__ == "__main__":
    results = main()
