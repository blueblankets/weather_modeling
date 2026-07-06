"""
fillability_backtest.py
========================
Efficient historical fillability analysis using existing merged_1min data.
Determines what % of R4+ bracket observations have trade_volume > 0.

Usage: python scripts/execution/fillability_backtest.py
"""

import pandas as pd
import json
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
DATA_DIR = ROOT / "data" / "processed" / "merged_1min"
OUTPUT_DIR = ROOT / "data" / "paper_trading"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

series_to_city = {
    "KXHIGHTPHX": "Phoenix",
    "KXHIGHLAX": "Los Angeles",
    "KXHIGHTHOU": "Houston",
    "KXHIGHMIA": "Miami",
    "KXHIGHTMIN": "Minneapolis",
    "KXHIGHTLV": "Las Vegas",
}

NEEDED_COLS = ["event_date", "bracket_ticker", "trade_volume",
               "yes_bid_open", "midpoint", "result"]


def compute_city_fillability(path, city, max_bracket_events=200000):
    """Compute fillability per rank for one city."""
    print(f"  {city:15s}: loading {path.name}...", end=" ", flush=True)
    t0 = time.time()

    chunks = []
    total_rows = 0
    for chunk in pd.read_csv(path, usecols=NEEDED_COLS, chunksize=500000,
                             low_memory=False):
        # Deduplicate within chunk: keep first obs per (event_date, bracket_ticker)
        chunk = chunk.drop_duplicates(subset=["event_date", "bracket_ticker"])
        chunks.append(chunk)
        total_rows += len(chunk)
        if sum(len(c) for c in chunks) >= max_bracket_events:
            break

    df = pd.concat(chunks, ignore_index=True)
    # Final global dedup
    df = df.drop_duplicates(subset=["event_date", "bracket_ticker"])
    print(f"{len(df):,} bracket-events ({time.time()-t0:.0f}s)")

    # Rank brackets per event
    df = df.sort_values(["event_date", "midpoint"], ascending=[True, False])
    df["rank"] = df.groupby("event_date").cumcount() + 1

    city_res = {}
    for rank_val in [3, 4, 5, 6]:
        sub = df[df["rank"] == rank_val]
        if len(sub) < 5:
            continue
        n = len(sub)
        has_vol = (sub["trade_volume"] > 0).sum()
        pct = round(has_vol / n * 100, 1)
        med_vol = int(sub["trade_volume"].median())
        med_bid = round(float(sub["yes_bid_open"].median()), 4)
        city_res[f"R{rank_val}"] = {
            "n": n, "n_with_volume": int(has_vol),
            "pct_with_volume": pct,
            "median_volume": med_vol,
            "median_yes_bid_open": med_bid,
        }

    # R4+ aggregate
    r4plus = df[df["rank"] >= 4]
    n_r4 = len(r4plus)
    has_vol_r4 = (r4plus["trade_volume"] > 0).sum()
    city_res["R4plus"] = {
        "n": n_r4,
        "n_with_volume": int(has_vol_r4),
        "pct_with_volume": round(has_vol_r4 / n_r4 * 100, 1) if n_r4 > 0 else 0,
        "median_volume": int(r4plus["trade_volume"].median()),
        "median_yes_bid_open": round(float(r4plus["yes_bid_open"].median()), 4),
    }

    for k, v in city_res.items():
        print(f"    {k:8s}: N={v['n']:>8,d}  with_vol={v['n_with_volume']:>6,d}  "
              f"pct={v['pct_with_volume']:5.1f}%  med_vol={v['median_volume']:>4d}  "
              f"med_bid={v['median_yes_bid_open']:.4f}")

    return city_res


def main():
    print("=" * 70)
    print("HISTORICAL FILLABILITY ANALYSIS (merged_1min data)")
    print("=" * 70)

    results = {}
    for series_ticker, city in series_to_city.items():
        path = DATA_DIR / f"{series_ticker}_merged.csv"
        if not path.exists():
            print(f"  {city:15s}: SKIP — {path.name} not found")
            continue
        city_res = compute_city_fillability(path, city)
        results[city] = city_res

    # Save
    out_path = OUTPUT_DIR / "historical_fillability.json"
    with open(out_path, "w") as f:
        json.dump(results, f, indent=2)
    print(f"\nSaved to {out_path}")

    # Cross-city summary
    print("\n" + "=" * 70)
    print("CROSS-CITY FILLABILITY SUMMARY")
    print("=" * 70)
    summary_rows = []
    for city, res in results.items():
        r4p = res.get("R4plus", {})
        summary_rows.append({
            "city": city,
            "n_r4plus": r4p.get("n", 0),
            "pct_vol": r4p.get("pct_with_volume", 0),
            "med_bid": r4p.get("median_yes_bid_open", 0),
        })
    summary = pd.DataFrame(summary_rows)
    summary = summary.sort_values("pct_vol", ascending=False)
    for _, row in summary.iterrows():
        print(f"  {row['city']:15s}: R4+ N={row['n_r4plus']:>6,d}  "
              f"fillable={row['pct_vol']:5.1f}%  med_bid=${row['med_bid']:.4f}")

    print("\n  ALL 6 CITIES:")
    total_n = summary["n_r4plus"].sum()
    weighted_pct = round(
        (summary["n_r4plus"] * summary["pct_vol"]).sum() / total_n, 1
    ) if total_n > 0 else 0
    print(f"    Total R4+ bracket-events: {total_n:,d}")
    print(f"    Weighted avg fillable:    {weighted_pct}%")

    return results


if __name__ == "__main__":
    main()
