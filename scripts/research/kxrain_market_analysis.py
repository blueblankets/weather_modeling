"""kxrain_market_analysis.py
Comprehensive KXRAIN Monthly Precipitation Market Analysis

Data sources:
- ACIS daily pcpn for 20 cities (2024-01-01 to 2026-07-11)
- KXRAIN market survey snapshot (2026-07-07)

Goals:
1. Compute monthly precipitation climatology by city
2. Compare market-implied vs historical probabilities for July 2026
3. Identify systematically mispriced thresholds
4. Estimate potential edge from simple climatological strategy
"""
import csv, json, sys
from pathlib import Path
from collections import defaultdict

ROOT = Path(__file__).resolve().parent.parent.parent
ACIS_DIR = ROOT / "data" / "external"
SURVEY_FILE = ROOT / "data" / "precipitation" / "precip_market_survey_20260707_153332.json"
OUT_DIR = ROOT / "reports" / "research" / "kxrain_monthly_precipitation"

# Map KXRAIN series -> ICAO code
SERIES_ICAO = {
    "KXRAINAUSM": "KAUS", "KXRAINCHIM": "KORD", "KXRAINDALM": "KDFW",
    "KXRAINDENM": "KDEN", "KXRAINHOUM": "KHOU", "KXRAINLAXM": "KLAX",
    "KXRAINMIAM": "KMIA", "KXRAINNYC": "KNYC", "KXRAINNYCM": "KNYC",
    "KXRAINSEAM": "KSEA", "KXRAINSFOM": "KSFO", "KXRAINSTPM": "KSPG",
}


def load_acis_monthly():
    """Load ACIS monthly precipitation totals for all cities."""
    city_monthly = {}
    for f in sorted(ACIS_DIR.glob("acis_*_daily.csv")):
        code = f.stem.replace("acis_", "").replace("_daily", "")
        with open(f) as fh:
            rows = list(csv.DictReader(fh))
        monthly = defaultdict(list)
        for r in rows:
            if r["pcpn"].strip():
                monthly[r["date"][:7]].append(float(r["pcpn"]))
        city_monthly[code] = {m: sum(vals) for m, vals in monthly.items()}
    return city_monthly


def load_survey():
    with open(SURVEY_FILE) as f:
        return json.load(f)


def main():
    city_monthly = load_acis_monthly()
    survey = load_survey()

    out = []
    out.append("=" * 80)
    out.append("KXRAIN MONTHLY PRECIPITATION MARKET ANALYSIS")
    out.append("=" * 80)

    out.append(f"\n{'Series':15s} {'ICAO':6s} {'Months':>6s} {'July Avg':>9s} {'July Min':>9s} {'July Max':>9s}")
    out.append("-" * 54)

    for s in survey["scan"]:
        series = s["series"]
        icao = SERIES_ICAO.get(series, "?")
        monthly = city_monthly.get(icao, {})
        if not monthly:
            continue
        julys = {m: v for m, v in monthly.items() if m.endswith("-07")}
        if not julys:
            continue
        july_vals = list(julys.values())
        avg = sum(july_vals) / len(july_vals)
        mn = min(july_vals)
        mx = max(july_vals)
        out.append(f"{series:15s} {icao:6s} {len(july_vals):6d} {avg:9.3f} {mn:9.3f} {mx:9.3f}")

    out.append("\n")
    out.append("=" * 80)
    out.append("MARKET PRICING vs HISTORICAL PROBABILITY (July 2026)")
    out.append("=" * 80)

    opportunities = []

    for s in survey["scan"]:
        series = s["series"]
        icao = SERIES_ICAO.get(series, "?")
        monthly = city_monthly.get(icao, {})

        july_vals = [v for m, v in monthly.items() if m.endswith("-07") and m != "2026-07"]
        if len(july_vals) < 2:
            continue

        out.append(f"\n--- {series} ({s['name']}) ---")

        for mkt in s["top_markets"]:
            yes_bid = float(mkt["yes_bid"])
            yes_ask = float(mkt["yes_ask"])
            mid = (yes_bid + yes_ask) / 2
            ticker = mkt["ticker"]

            parts = ticker.rsplit("-", 1)
            threshold_str = parts[-1].replace("T", "") if len(parts) > 1 else "?"
            try:
                threshold = float(threshold_str)
            except ValueError:
                continue

            exceed = sum(1 for v in july_vals if v > threshold)
            hist_prob = exceed / len(july_vals)
            diff = hist_prob - mid
            edge_buy_yes = hist_prob - yes_ask
            edge_sell_yes = yes_bid - hist_prob

            out.append(f"  >{threshold:4.0f}in: mkt_mid={mid:.3f} hist_p={hist_prob:.3f} "
                       f"diff={diff:+.3f}  buy_edge={edge_buy_yes:+.4f} sell_edge={edge_sell_yes:+.4f} "
                       f"vol={float(mkt['volume']):>8.0f}")

            if hist_prob - yes_ask > 0.05:
                opportunities.append({
                    "series": series, "name": s["name"], "threshold": threshold,
                    "mid": mid, "hist_prob": hist_prob, "edge": hist_prob - yes_ask,
                    "direction": "BUY YES", "volume": float(mkt["volume"])
                })
            elif yes_bid - hist_prob > 0.05:
                opportunities.append({
                    "series": series, "name": s["name"], "threshold": threshold,
                    "mid": mid, "hist_prob": hist_prob, "edge": yes_bid - hist_prob,
                    "direction": "SELL YES", "volume": float(mkt["volume"])
                })

    out.append(f"\n{'='*80}")
    out.append("OPPORTUNITIES WITH EDGE > 5 CENTS")
    out.append(f"{'='*80}")
    if opportunities:
        op_sorted = sorted(opportunities, key=lambda x: -x["edge"])
        out.append(f"{'Series':15s} {'Market':20s} {'Thresh':>6s} {'Mid':>5s} {'Hist':>5s} {'Edge':>8s} {'Dir':12s} {'Vol':>8s}")
        out.append("-" * 79)
        for op in op_sorted:
            out.append(f"{op['series']:15s} {op['name']:20s} {op['threshold']:6.0f} {op['mid']:5.3f} "
                       f"{op['hist_prob']:5.3f} {op['edge']:+8.4f} {op['direction']:12s} {op['volume']:8.0f}")
        out.append(f"\nTotal opportunities: {len(op_sorted)}")
    else:
        out.append("\nNone found with edge > 5 cents")

    out.append(f"\n{'='*80}")
    out.append("ALL-CITY MONTHLY PRECIPITATION SUMMARY FROM ACIS (all months)")
    out.append(f"{'='*80}")
    
    # Full monthly climatology
    for code in sorted(city_monthly.keys()):
        monthly = city_monthly[code]
        out.append(f"\n{code}: {len(monthly)} months ({min(monthly.keys())} to {max(monthly.keys())})")
        totals = list(monthly.values())
        out.append(f"  Mean monthly: {sum(totals)/len(totals):.3f}in  Min: {min(totals):.3f}in  Max: {max(totals):.3f}in")
        # Monthly breakdown (Jan-Dec across all years)
        by_month = defaultdict(list)
        for m, v in monthly.items():
            month_num = int(m.split("-")[1])
            by_month[month_num].append(v)
        out.append("  Monthly means: " + " ".join(f"{month_num:02d}={sum(vals)/len(vals):.3f}" for month_num, vals in sorted(by_month.items())))

    # Write results
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    report_path = OUT_DIR / "analysis_report.md"
    with open(report_path, "w") as f:
        f.write("\n".join(out))
    print(f"Report written to {report_path}")
    print("\n".join(out[-40:]))


if __name__ == "__main__":
    main()
