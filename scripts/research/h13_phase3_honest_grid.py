"""
H13 Phase 3b: Honest results — JUST the 2 key configs across 19 cities.
"""
import pandas as pd, numpy as np, os, json, time
from scipy import stats

OUTPUT_DIR = "reports/research/h13_fair_value_gated_passive_execution"
TAKER_FEE = 0.007
DATA_DIR = "data/processed/merged_1min"

CITIES = [
    "KXHIGHAUS", "KXHIGHCHI", "KXHIGHDEN", "KXHIGHLAX", "KXHIGHMIA",
    "KXHIGHNY", "KXHIGHPHIL", "KXHIGHTATL", "KXHIGHTBOS", "KXHIGHTDAL",
    "KXHIGHTDC", "KXHIGHTHOU", "KXHIGHTLV", "KXHIGHTMIN", "KXHIGHTNOLA",
    "KXHIGHTOKC", "KXHIGHTSEA", "KXHIGHTSFO", "KXHIGHTPHX",
]

def run_city(city, fp, direction="BUY", hold=5, perc=0.05):
    t0 = time.time()
    df = pd.read_csv(fp, usecols=["bracket_ticker","candle_ts_utc","event_date",
        "yes_bid_open","yes_ask_open","midpoint"],
        parse_dates=["candle_ts_utc","event_date"], low_memory=False)
    df = df[(df["yes_bid_open"]>0)&(df["yes_ask_open"]>0)&(df["midpoint"]>0)
        &(df["yes_ask_open"]>df["yes_bid_open"])]
    df = df.sort_values(["bracket_ticker","candle_ts_utc"]).reset_index(drop=True)
    
    out = pd.DataFrame(index=df.index)
    out["event_date"] = df["event_date"]
    out["bracket_ticker"] = df["bracket_ticker"]
    out["bid"] = df["yes_bid_open"]; out["ask"] = df["yes_ask_open"]
    out["spread"] = out["ask"] - out["bid"]
    gb = out.groupby("bracket_ticker")
    out["spread_change"] = gb["spread"].diff()
    
    train = out[out["event_date"] <= "2026-02-14"]
    test = out[out["event_date"] > "2026-02-14"]
    
    tr = train.dropna(subset=["spread_change", "spread"])
    thr = tr["spread_change"].quantile(perc)
    ethr = tr["spread_change"].quantile(1-perc)
    
    test_v = test.dropna(subset=["spread_change", "spread", "bid", "ask"])
    test_v = test_v.reset_index(drop=True)
    
    if direction == "BUY":
        idxs = test_v.index[test_v["spread_change"] <= thr].tolist()
    else:
        idxs = test_v.index[test_v["spread_change"] >= ethr].tolist()
    
    pnls = []
    for idx in idxs:
        ex = idx + hold
        if ex >= len(test_v): continue
        e = test_v.iloc[ex]
        entry = test_v.iloc[idx]
        if e["bracket_ticker"] != entry["bracket_ticker"] or e["event_date"] != entry["event_date"]:
            continue
        if direction == "BUY":
            pnls.append((e["bid"] - entry["bid"]) - TAKER_FEE)
        else:
            pnls.append((entry["ask"] - e["ask"]) - TAKER_FEE)
    
    arr = np.array(pnls)
    return {
        "trades": len(arr), "total": float(arr.sum()) if len(arr) else 0,
        "mean": float(arr.mean()) if len(arr) else 0,
        "wr": float((arr>0).mean()) if len(arr) else 0,
        "elapsed": round(time.time()-t0, 1),
    }

# Run BUY and SELL, h=5, p=0.05 — 2 configs x 19 cities = 38 runs
for direction in ["BUY", "SELL"]:
    label = f"maker_{direction.lower()}_h5_p05"
    print(f"\n=== {label} ===")
    results = {}
    for city in CITIES:
        fp = os.path.join(DATA_DIR, f"{city}_merged.csv")
        if not os.path.exists(fp): continue
        r = run_city(city, fp, direction=direction, hold=5, perc=0.05)
        results[city] = r
        if r["trades"]:
            print(f"  {city:<15} trades={r['trades']:<8} PnL=${r['total']:<+9.2f}  per=${r['mean']:<+6.4f}  wr={r['wr']:.2%}  {r['elapsed']}s")
    
    # Agg
    active = {c: r for c, r in results.items() if r and r["trades"] > 0}
    tp = sum(r["total"] for r in active.values())
    tt = sum(r["trades"] for r in active.values())
    np_c = sum(1 for r in active.values() if r["total"] > 0)
    nc = len(active)
    print(f"\n  AGGREGATE ({nc} cities): trades={tt}, PnL=${tp:+.2f}, per=${tp/tt:.4f}, pos_cities={np_c}/{nc}")
    
    out_p = os.path.join(OUTPUT_DIR, f"h13_{label}.json")
    with open(out_p, "w") as f:
        json.dump(results, f, indent=2)
    print(f"  Saved to {out_p}")

print("\nDone.")
