"""
collect_kxrain_monthly.py
===========================
Collect KXRAIN monthly precipitation market data from the Kalshi API.
Analyze pricing bias vs ACIS ground truth for settled markets.

KXRAIN monthly ticker format:
  Ticker: KXRAINLAXM-26JUL-3  (LAX, Jul 2026, >3 inches threshold)
  Event_ticker: KXRAINLAXM-26JUL
  Date part: YYMMM (e.g., "26JUL") — 5 chars, monthly contracts

Key challenge for monthly precipitation markets:
1. Settlement uses CLI climate station data (not airport ICAO)
2. Monthly cumulative is hard to predict with T-24h ensemble skill
3. Only 2 months of settled markets available (May+Jun 2026)

This script collects all settled markets, matches against ACIS airport
data (with caveat about CLI vs ICAO difference), and measures pricing
bias / edge.
"""
import requests, csv, json, sys, time, math
from pathlib import Path
from datetime import datetime, timezone
from collections import defaultdict

ROOT = Path(__file__).parent.parent.parent
OUTPUT_DIR = ROOT / "data" / "precipitation"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

KALSHI_API = "https://api.elections.kalshi.com/trade-api/v2"
DELAY = 0.25

MONTHLY_SERIES = [
    "KXRAINAUSM", "KXRAINCHIM", "KXRAINDALM", "KXRAINDENM",
    "KXRAINHOUM", "KXRAINLAXM", "KXRAINMIAM", "KXRAINNYCM",
    "KXRAINSEAM", "KXRAINSFOM", "KXRAINSTPM",
]

SERIES_ICAO = {
    "KXRAINAUSM": "KAUS", "KXRAINCHIM": "KORD", "KXRAINDALM": "KDFW",
    "KXRAINDENM": "KDEN", "KXRAINHOUM": "KHOU", "KXRAINLAXM": "KLAX",
    "KXRAINMIAM": "KMIA", "KXRAINNYCM": "KNYC", "KXRAINSEAM": "KSEA",
    "KXRAINSFOM": "KSFO", "KXRAINSTPM": "KSPG",
}

MONTH_MAP = {"JAN": 1, "FEB": 2, "MAR": 3, "APR": 4, "MAY": 5, "JUN": 6,
             "JUL": 7, "AUG": 8, "SEP": 9, "OCT": 10, "NOV": 11, "DEC": 12}


def fetch_markets(series_ticker, status="settled", limit=5000):
    all_markets = []
    cursor = None
    while True:
        params = {"series_ticker": series_ticker, "limit": 100, "status": status}
        if cursor:
            params["cursor"] = cursor
        try:
            r = requests.get(f"{KALSHI_API}/markets", params=params, timeout=15)
            if r.status_code != 200:
                break
            data = r.json()
            markets = data.get("markets", [])
            all_markets.extend(markets)
            cursor = data.get("cursor")
            if not cursor or len(all_markets) >= limit:
                break
            time.sleep(DELAY)
        except Exception:
            break
    return all_markets


def parse_monthly_ticker(ticker):
    """
    Parse KXRAINLAXM-26JUL-3 → {series, year, month, threshold}.

    Monthly date codes are YYMMM (5 chars): "26JUL"
    """
    parts = ticker.split("-")
    if len(parts) < 3:
        return None

    series = parts[0]
    date_code = parts[1]  # "26JUL" (monthly = 5 chars)

    if len(date_code) < 5:
        return None

    yr_str = date_code[:2]
    year = int("20" + yr_str) if yr_str < "50" else int("19" + yr_str)
    month_str = date_code[2:5]
    month = MONTH_MAP.get(month_str, 0)

    try:
        threshold_str = parts[2]
        # Handle formats: "3" or "3.0"
        threshold = float(threshold_str)
    except ValueError:
        threshold = None

    return {"series": series, "year": year, "month": month, "threshold": threshold}


def load_acis_monthly():
    """Load ACIS monthly precipitation totals from daily pcpn."""
    city_monthly = {}
    acis_dir = ROOT / "data" / "external"
    for f in sorted(acis_dir.glob("acis_*_daily.csv")):
        code = f.stem.replace("acis_", "").replace("_daily", "")
        with open(f) as fh:
            rows = list(csv.DictReader(fh))
        monthly = defaultdict(list)
        for r in rows:
            if r["pcpn"].strip():
                try:
                    monthly[r["date"][:7]].append(float(r["pcpn"]))
                except ValueError:
                    pass
        city_monthly[code] = {m: sum(vals) for m, vals in monthly.items()}
    return city_monthly


def compute_ev(ticker, row_data, acis_monthly):
    """Compute edge statistics for a settled market."""
    parsed = parse_monthly_ticker(ticker)
    if not parsed or parsed["year"] is None or parsed["month"] is None or parsed["threshold"] is None:
        return None

    series = parsed["series"]
    icao = SERIES_ICAO.get(series, "")
    year = parsed["year"]
    month = parsed["month"]
    threshold = parsed["threshold"]
    month_key = f"{year}-{month:02d}"

    actual = None
    if icao and icao in acis_monthly and month_key in acis_monthly[icao]:
        actual = acis_monthly[icao][month_key]
    else:
        # No ACIS data — can't verify
        return None

    yes_bid = float(row_data.get("yes_bid_dollars", 0) or 0)
    yes_ask = float(row_data.get("yes_ask_dollars", 0) or 0)
    no_bid = float(row_data.get("no_bid_dollars", 0) or 0)
    no_ask = float(row_data.get("no_ask_dollars", 0) or 0)
    yes_mid = (yes_bid + yes_ask) / 2
    no_mid = (no_bid + no_ask) / 2
    last_price = float(row_data.get("last_price_dollars", 0) or 0)
    volume = float(row_data.get("volume_fp", 0) or 0)
    oi = float(row_data.get("open_interest_fp", 0) or 0)
    result = row_data.get("result", "")

    if result not in ("yes", "no"):
        return None

    settled_yes = (result == "yes")

    # For "greater than" markets: YES pays $1 if monthly total > threshold
    actual_exceeded = actual > threshold if actual is not None else None

    # Market correctness
    market_correct = (yes_mid > 0.5 and settled_yes) or (yes_mid <= 0.5 and not settled_yes)

    # PnL calculations (gross, no fees)
    buy_yes_pnl = (1 - yes_mid) if settled_yes else (-yes_mid)
    sell_yes_pnl = yes_mid if not settled_yes else (-(1 - yes_mid))

    # Selling YES at bid (maker fill — conservative)
    sell_at_bid = yes_bid if not settled_yes else (-(1 - yes_bid))

    # Pricing bias: market mid minus correct probability (1 for YES, 0 for NO)
    pricing_bias = yes_mid - (1.0 if settled_yes else 0.0)

    return {
        "icao": icao, "series": series,
        "year": year, "month": month, "month_key": month_key,
        "ticker": ticker, "threshold": threshold,
        "yes_bid": yes_bid, "yes_ask": yes_ask, "yes_mid": yes_mid,
        "no_bid": no_bid, "no_ask": no_ask, "no_mid": no_mid,
        "last_price": last_price, "volume": volume, "open_interest": oi,
        "result": result, "settled_yes": settled_yes,
        "actual_monthly": actual, "actual_exceeded": actual_exceeded,
        "market_correct": market_correct,
        "buy_yes_pnl": buy_yes_pnl,
        "sell_yes_pnl": sell_yes_pnl,
        "sell_at_bid": sell_at_bid,
        "pricing_bias": pricing_bias,
    }


def main():
    print("=" * 70)
    print("KXRAIN MONTHLY MARKET COLLECTOR")
    print("=" * 70)

    # Step 1: ACIS
    print("\n--- Step 1: ACIS monthly totals ---")
    acis_monthly = load_acis_monthly()
    print(f"  {len(acis_monthly)} cities loaded")

    # Step 2: Collect settled markets
    print("\n--- Step 2: Collecting settled markets ---")
    all_markets = []
    for series in MONTHLY_SERIES:
        markets = fetch_markets(series, status="settled")
        if markets:
            print(f"  {series}: {len(markets)} settled markets")
            all_markets.extend(markets)
        time.sleep(DELAY)

    print(f"\n  Total: {len(all_markets)} settled markets")
    if not all_markets:
        print("  No settled markets found. Exiting.")
        return

    # Save raw
    csv_path = OUTPUT_DIR / "kxrain_monthly_all.csv"
    fieldnames = [
        "ticker", "series_ticker", "event_ticker", "strike_type",
        "yes_bid_dollars", "yes_ask_dollars", "no_bid_dollars", "no_ask_dollars",
        "last_price_dollars", "result", "status", "close_time",
        "volume_fp", "open_interest_fp", "expiration_value",
        "floor_strike", "cap_strike",
    ]
    with open(csv_path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fieldnames, extrasaction="ignore")
        w.writeheader()
        w.writerows(all_markets)
    print(f"  Raw data: {csv_path}")

    # Step 3: Analyze
    print("\n--- Step 3: Matching with ACIS ---")
    analysis = []
    matched = 0
    no_acis = 0
    for m in all_markets:
        ticker = m.get("ticker", "")
        ev = compute_ev(ticker, m, acis_monthly)
        if ev is None:
            no_acis += 1
        else:
            matched += 1
            analysis.append(ev)

    print(f"  Matched with ACIS: {matched}")
    print(f"  No ACIS match: {no_acis}")

    if not analysis:
        print("  No matched data. Cannot continue.")
        return

    # Overall
    n = len(analysis)
    correct = sum(1 for r in analysis if r["market_correct"])
    buy_pnl = sum(r["buy_yes_pnl"] for r in analysis)
    sell_pnl = sum(r["sell_yes_pnl"] for r in analysis)
    sell_bid = sum(r["sell_at_bid"] for r in analysis)
    total_vol = sum(r["volume"] for r in analysis)

    print(f"\n=== OVERALL ({n} markets, ${total_vol:.0f} total volume) ===")
    print(f"  Correct: {correct}/{n} = {100*correct/n:.1f}%")
    print(f"  Buy YES PnL (gross): ${buy_pnl:+.2f}")
    print(f"  Sell YES PnL (gross): ${sell_pnl:+.2f}")
    print(f"  Sell YES at bid (maker): ${sell_bid:+.2f}")
    if sell_pnl > 0:
        print(f"  ~Edge per market: ${sell_pnl/n:+.4f}")

    # By city
    print(f"\n=== BY CITY ===")
    city_groups = defaultdict(list)
    for r in analysis:
        city_groups[r["icao"]].append(r)
    print(f"{'City':6s} {'N':4s} {'Corr':>4s} {'Acc':>5s} {'BuyPnL':>9s} {'SellPnL':>9s} {'BidSell':>9s} {'Vol':>8s}")
    for city in sorted(city_groups.keys()):
        grp = city_groups[city]
        c = sum(1 for r in grp if r["market_correct"])
        bp = sum(r["buy_yes_pnl"] for r in grp)
        sp = sum(r["sell_yes_pnl"] for r in grp)
        sb = sum(r["sell_at_bid"] for r in grp)
        v = sum(r["volume"] for r in grp)
        acc = 100 * c / len(grp)
        print(f"{city:6s} {len(grp):4d} {c:4d} {acc:5.1f}% {bp:9.2f} {sp:9.2f} {sb:9.2f} {v:8.0f}")

    # By threshold
    print(f"\n=== BY THRESHOLD ===")
    thresh_groups = defaultdict(list)
    for r in analysis:
        thresh_groups[int(r["threshold"])].append(r)
    print(f"{'>in':5s} {'N':4s} {'YesR':>5s} {'Corr':>4s} {'Acc':>5s} {'Sell':>9s} {'Vol':>8s}")
    for t in sorted(thresh_groups.keys()):
        grp = thresh_groups[t]
        yes = sum(1 for r in grp if r["settled_yes"])
        c = sum(1 for r in grp if r["market_correct"])
        sp = sum(r["sell_yes_pnl"] for r in grp)
        v = sum(r["volume"] for r in grp)
        print(f"> {t:2.0f}in {len(grp):4d} {100*yes/len(grp):5.1f}% {c:4d} {100*c/len(grp):5.1f}% {sp:9.2f} {v:8.0f}")

    # By month
    print(f"\n=== BY MONTH ===")
    month_groups = defaultdict(list)
    for r in analysis:
        month_groups[r["month_key"]].append(r)
    for mk in sorted(month_groups.keys()):
        grp = month_groups[mk]
        c = sum(1 for r in grp if r["market_correct"])
        sp = sum(r["sell_yes_pnl"] for r in grp)
        print(f"  {mk}: {len(grp)} mkts, {c} correct ({100*c/len(grp):.0f}%), sellPnL=${sp:+.2f}")

    # Sell YES edge at high prices
    print(f"\n=== SELL YES EDGE (high mid) ===")
    for cut in [0.90, 0.80, 0.70, 0.60]:
        high = [r for r in analysis if r["yes_mid"] >= cut]
        if high:
            n_h = len(high)
            no_settle = sum(1 for r in high if not r["settled_yes"])
            sp_h = sum(r["sell_yes_pnl"] for r in high)
            sb_h = sum(r["sell_at_bid"] for r in high)
            maker_adj = sp_h - n_h * 0.002
            print(f"  mid>={cut:.2f}: n={n_h:3d}, settled_NO={no_settle:3d} ({100*no_settle/n_h:.0f}%), "
                  f"sell=${sp_h:+.2f}, maker_adj=${maker_adj:+.2f}, bid_sell=${sb_h:+.2f}")

    # Buy YES edge at low prices
    print(f"\n=== BUY YES EDGE (low mid) ===")
    for cut in [0.15, 0.10, 0.05, 0.02]:
        low = [r for r in analysis if r["yes_mid"] <= cut]
        if low:
            n_l = len(low)
            yes_settle = sum(1 for r in low if r["settled_yes"])
            bp_l = sum(r["buy_yes_pnl"] for r in low)
            taker_adj = bp_l - n_l * 0.0175
            print(f"  mid<={cut:.2f}: n={n_l:3d}, settled_YES={yes_settle:3d} ({100*yes_settle/n_l:.0f}%), "
                  f"buy=${bp_l:+.2f}, taker_adj=${taker_adj:+.2f}")

    # Save detailed analysis
    csv_a = OUTPUT_DIR / "kxrain_monthly_analysis.csv"
    fields = ["icao", "series", "year", "month", "month_key", "ticker", "threshold",
              "yes_mid", "last_price", "volume", "result", "settled_yes",
              "actual_monthly", "actual_exceeded", "market_correct",
              "buy_yes_pnl", "sell_yes_pnl", "sell_at_bid", "pricing_bias"]
    with open(csv_a, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        w.writerows(analysis)
    print(f"\n  Details: {csv_a}")

    # Summary JSON
    sm = {
        "total_collected": len(all_markets),
        "matched_acis": matched,
        "overall_accuracy_pct": round(100*correct/n, 1),
        "overall_buy_yes_pnl": round(buy_pnl, 2),
        "overall_sell_yes_pnl": round(sell_pnl, 2),
        "overall_sell_at_bid_pnl": round(sell_bid, 2),
        "settled_months": sorted(set(r["month_key"] for r in analysis)),
        "by_city": {c: {"n": len(g), "accuracy_pct": round(100*sum(1 for r in g if r["market_correct"])/len(g), 1),
                         "sell_pnl": round(sum(r["sell_yes_pnl"] for r in g), 2)}
                    for c, g in city_groups.items()},
        "by_threshold": {f">{t}in": {"n": len(g), "sell_pnl": round(sum(r["sell_yes_pnl"] for r in g), 2)}
                         for t, g in thresh_groups.items()},
    }
    with open(OUTPUT_DIR / "kxrain_monthly_summary.json", "w") as f:
        json.dump(sm, f, indent=2)
    print(f"  Summary: {OUTPUT_DIR / 'kxrain_monthly_summary.json'}")

    print(f"\n{'='*70}")
    print("Collection complete. See reports for analysis.")
    print("=" * 70)


if __name__ == "__main__":
    main()
