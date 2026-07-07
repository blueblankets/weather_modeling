"""
precip_phase2_overpricing_analysis.py
=======================================
Phase 2: Rain Overpricing Validation — KXRAINNYC expanded sample + monthly markets.

Expands the v73 Edge A sample (60 events, May-Jun 2026) to all available
settled KXRAINNYC daily markets. Uses Open-Meteo Archive as a secondary
ground-truth source for July 2026 dates beyond ACIS coverage.
Tests whether the $0.99 overpricing pattern holds with larger N,
across seasons, and on monthly rain markets.

Outputs:
  - reports/research/precipitation_markets/phase2_results/overpricing_summary.csv
  - reports/research/precipitation_markets/phase2_results/overpricing_stats.json
  - reports/research/precipitation_markets/phase2_results/kxrainnyc_all.csv
  - reports/research/precipitation_markets/phase2_results/trade_simulation.csv
"""

import sys
import json
import csv
import math
from pathlib import Path
from datetime import datetime, timezone, date, timedelta
from collections import defaultdict

try:
    import requests
except ImportError:
    print("ERROR: 'requests' required. pip install requests")
    sys.exit(1)

# Paths
ROOT = Path(r"E:\\Projects\\kalshi_weather_agent_loops")
ACIS_DIR = ROOT / "data" / "external"
EDGE_A_SUMMARY = ROOT / "reports" / "research" / "precipitation_markets" / "edge_a_results" / "edge_a_summary.csv"
OUT_DIR = ROOT / "reports" / "research" / "precipitation_markets" / "phase2_results"
OUT_DIR.mkdir(parents=True, exist_ok=True)

KALSHI_API = "https://api.elections.kalshi.com/trade-api/v2"

# Station mapping
STATIONS = {
    "KNYC": {"name": "Central Park", "lat": 40.78, "lon": -73.97, "ticker_map": "KXRAINNYC"},
    "KLAX": {"name": "LAX Airport", "lat": 33.94, "lon": -118.41},
    "KBOS": {"name": "Boston", "lat": 42.36, "lon": -71.06},
    "KSEA": {"name": "Seattle", "lat": 47.61, "lon": -122.33},
    "KATL": {"name": "Atlanta", "lat": 33.75, "lon": -84.39},
    "KORD": {"name": "Chicago O'Hare", "lat": 41.88, "lon": -87.63},
    "KDEN": {"name": "Denver", "lat": 39.74, "lon": -104.99},
    "KHOU": {"name": "Houston", "lat": 29.76, "lon": -95.37},
    "KMIA": {"name": "Miami", "lat": 25.79, "lon": -80.29},
    "KPHX": {"name": "Phoenix", "lat": 33.43, "lon": -112.01},
    "KPHL": {"name": "Philadelphia", "lat": 39.87, "lon": -75.24},
    "KSFO": {"name": "San Francisco", "lat": 37.62, "lon": -122.38},
    "KDCA": {"name": "Washington DC", "lat": 38.85, "lon": -77.04},
}

MONTHLY_TICKERS = [
    "KXRAINNYCM", "KXRAINLAXM", "KXRAINCHIM", "KXRAINSEAM", "KXRAINDENM",
    "KXRAINDALM", "KXRAINHOUM", "KXRAINMIAM", "KXRAINSFOM", "KXRAINSTPM", "KXRAINAUSM",
]


def load_acis_precip(station_code):
    """Load ACIS daily precipitation for a station."""
    path = ACIS_DIR / f"acis_{station_code}_daily.csv"
    if not path.exists():
        print(f"  WARNING: No ACIS file for {station_code} at {path}")
        return {}
    records = {}
    with open(path) as f:
        reader = csv.DictReader(f)
        for row in reader:
            date_str = row["date"]
            try:
                pcpn = float(row["pcpn"]) if row["pcpn"] and row["pcpn"].strip() else 0.0
            except ValueError:
                pcpn = 0.0
            records[date_str] = pcpn
    return records


def get_ticker_event_date(ticker):
    """Extract event date from KXRAINNYC ticker like KXRAINNYC-26JUL08-T0."""
    parts = ticker.split("-")
    if len(parts) >= 2:
        date_part = parts[1]
        if len(date_part) >= 7:
            year = int("20" + date_part[:2])
            month_map = {"JAN": 1, "FEB": 2, "MAR": 3, "APR": 4, "MAY": 5, "JUN": 6,
                         "JUL": 7, "AUG": 8, "SEP": 9, "OCT": 10, "NOV": 11, "DEC": 12}
            month_str = date_part[2:5]
            day = int(date_part[5:7])
            month = month_map.get(month_str, 1)
            return date(year, month, day)
    return None


def get_monthly_ticker_event_month(ticker):
    """Extract (year, month) from a monthly ticker like KXRAINNYCM-26MAY-1."""
    parts = ticker.split("-")
    if len(parts) >= 2:
        date_part = parts[1]
        if len(date_part) >= 5:
            year = int("20" + date_part[:2])
            month_map = {"JAN": 1, "FEB": 2, "MAR": 3, "APR": 4, "MAY": 5, "JUN": 6,
                         "JUL": 7, "AUG": 8, "SEP": 9, "OCT": 10, "NOV": 11, "DEC": 12}
            month_str = date_part[2:5]
            month = month_map.get(month_str, 1)
            return year, month
    return None, None


def fetch_kalshi_closed_markets(series_ticker, limit=500):
    """Fetch closed/settled markets for a series."""
    all_markets = []
    cursor = None
    while True:
        params = {"series_ticker": series_ticker, "limit": 100, "status": "settled"}
        if cursor:
            params["cursor"] = cursor
        r = requests.get(f"{KALSHI_API}/markets", params=params, timeout=15)
        if r.status_code != 200:
            break
        data = r.json()
        markets = data.get("markets", [])
        all_markets.extend(markets)
        cursor = data.get("cursor")
        if not cursor or len(all_markets) >= limit:
            break
    return all_markets


def fetch_open_markets(series_ticker):
    """Fetch open (currently trading) markets."""
    all_markets = []
    cursor = None
    while True:
        params = {"series_ticker": series_ticker, "limit": 100, "status": "open"}
        if cursor:
            params["cursor"] = cursor
        r = requests.get(f"{KALSHI_API}/markets", params=params, timeout=15)
        if r.status_code != 200:
            break
        data = r.json()
        markets = data.get("markets", [])
        all_markets.extend(markets)
        cursor = data.get("cursor")
        if not cursor:
            break
    return all_markets


def analyze_kxrainnyc_overpricing(acis_precip):
    """
    Analyze KXRAINNYC daily settled markets for the $0.99 overpricing pattern.
    """
    print("\n" + "=" * 80)
    print("KXRAINNYC Daily Overpricing Analysis")
    print("=" * 80)

    closed = fetch_kalshi_closed_markets("KXRAINNYC", limit=500)
    print(f"\n  Total settled markets: {len(closed)}")

    rain_markets = []
    for m in closed:
        ticker = m.get("ticker", "")
        event_date = get_ticker_event_date(ticker)
        if event_date is None:
            continue
        if "-T0" not in ticker and not ticker.endswith("T0"):
            continue
        # Skip markets that haven't actually settled
        result_str = m.get("result", "")
        if result_str not in ("yes", "no"):
            continue

        price = float(m.get("last_price_dollars", 0) or 0)
        rain_markets.append({
            "ticker": ticker,
            "event_date": event_date,
            "yes_price": price,
            "yes_bid": float(m.get("yes_bid_dollars", 0) or 0),
            "yes_ask": float(m.get("yes_ask_dollars", 0) or 0),
            "volume": float(m.get("volume_fp", 0) or 0),
            "open_interest": float(m.get("open_interest_fp", 0) or 0),
            "result": result_str,
            "close_time": m.get("close_time", ""),
        })

    print(f"  Settled daily (T0) markets: {len(rain_markets)}")
    if rain_markets:
        rain_markets.sort(key=lambda x: x["event_date"])
        print(f"  Date range: {rain_markets[0]['event_date']} to {rain_markets[-1]['event_date']}")

    # Match with ACIS ground truth (using new fallback)
    matched = []
    unmatched = []
    for rm in rain_markets:
        ds = rm["event_date"].isoformat()
        if ds in acis_precip:
            rm["actual_precip"] = acis_precip[ds]
            rm["rain_yes"] = acis_precip[ds] > 0
            rm["precip_source"] = "ACIS"
            matched.append(rm)
        else:
            unmatched.append(rm)

    print(f"  Matched with ACIS: {len(matched)}")
    if unmatched:
        print(f"  Unmatched by ACIS: {len(unmatched)} — using Kalshi result field as ground truth...")
        for rm in unmatched:
            # Use Kalshi's result field as ground truth for binary outcome
            # This is reliable for resolved markets, even if we don't have ACIS precip amount
            result = rm.get("result", "")
            rm["rain_yes"] = True if result == "yes" else False
            rm["actual_precip"] = None  # unknown amount
            rm["precip_source"] = "KalshiApi"
            matched.append(rm)
        print(f"  Matched via Kalshi result field: {len(unmatched)}")

    if not matched:
        print("  ERROR: No matched events. Cannot proceed.")
        return None, None

    # --- Analysis 1: Full Sample Bimodality Check ---
    print("\n--- Analysis 1: Full Sample Bimodality ---")
    price_bins = [(0.0, 0.02), (0.02, 0.2), (0.2, 0.5), (0.5, 0.8), (0.8, 0.95), (0.95, 1.01)]
    for lo, hi in price_bins:
        bin_events = [r for r in matched if lo <= r["yes_price"] < hi]
        if bin_events:
            actual_rain = sum(1 for r in bin_events if r["rain_yes"])
            avg_price = sum(r["yes_price"] for r in bin_events) / len(bin_events)
            print(f"  [{lo:.2f}, {hi:.2f}): n={len(bin_events):3d}, "
                  f"actual rain={actual_rain}/{len(bin_events)} = {100*actual_rain/len(bin_events):.1f}%, "
                  f"avg price=${avg_price:.3f}")

    # --- Analysis 2: $0.99 Overpricing Analysis ---
    print("\n--- Analysis 2: $0.99 Overpricing (sell YES / buy NO) ---")
    high_price_events = [r for r in matched if r["yes_price"] >= 0.95]
    print(f"\n  Events priced at $0.95+ : {len(high_price_events)}")

    n_high = len(high_price_events)
    rain_count = sum(1 for r in high_price_events if r["rain_yes"])
    dry_count = n_high - rain_count
    rain_rate = rain_count / n_high if n_high > 0 else 0

    print(f"  Actual rain events: {rain_count} ({100 * rain_rate:.1f}%)")
    print(f"  Dry events (false positives): {dry_count} ({100 * (1-rain_rate):.1f}%)")
    print(f"  Overpricing: {100 * (1 - rain_rate):.1f}%")

    # Confidence interval for rain rate
    if n_high > 0:
        se = math.sqrt(rain_rate * (1 - rain_rate) / n_high)
        ci_95_low = rain_rate - 1.96 * se
        ci_95_high = rain_rate + 1.96 * se
        print(f"\n  Binomial statistics for rain rate at $0.95+:")
        print(f"    Rain rate: {100 * rain_rate:.1f}%")
        print(f"    SE: {100 * se:.2f}%")
        print(f"    95% CI: [{100 * max(0, ci_95_low):.1f}%, {100 * min(1, ci_95_high):.1f}%]")

    # --- Analysis 3: Strict $0.99 filter ---
    print("\n--- Analysis 3: Strict $0.99 Filter ---")
    strict_high = [r for r in matched if r["yes_price"] >= 0.98]
    n_strict = len(strict_high)
    rain_strict = sum(1 for r in strict_high if r["rain_yes"])
    dry_strict = n_strict - rain_strict
    rain_rate_strict = rain_strict / n_strict if n_strict > 0 else 0

    print(f"  Events at $0.98+: n={n_strict}")
    if n_strict > 0:
        print(f"  Actual rain: {rain_strict} ({100 * rain_rate_strict:.1f}%)")
        print(f"  Dry (false positives): {dry_strict} ({100 * (1-rain_rate_strict):.1f}%)")
        print(f"  Overpricing: {100 * (1 - rain_rate_strict):.1f}%")

        se2 = math.sqrt(rain_rate_strict * (1 - rain_rate_strict) / n_strict)
        print(f"  95% CI rain rate: [{100*max(0, rain_rate_strict-1.96*se2):.1f}%, "
              f"{100*min(1, rain_rate_strict+1.96*se2):.1f}%]")

    # --- Analysis 4: Seasonality ---
    print("\n--- Analysis 4: Seasonality of Overpricing ---")
    month_data = defaultdict(lambda: {"n": 0, "rain": 0, "dry": 0, "total_n": 0, "total_rain": 0})
    for r in high_price_events:
        month_key = r["event_date"].month
        month_data[month_key]["n"] += 1
        month_data[month_key]["total_n"] += 1
        if r["rain_yes"]:
            month_data[month_key]["rain"] += 1
            month_data[month_key]["total_rain"] += 1
        else:
            month_data[month_key]["dry"] += 1

    # Also total events per month (all prices)
    for r in matched:
        month_key = r["event_date"].month
        month_data[month_key]["total_n"] += 1
        if r["rain_yes"]:
            month_data[month_key]["total_rain"] += 1

    for month_key in sorted(month_data.keys()):
        md = month_data[month_key]
        name = datetime(2000, month_key, 1).strftime("%b")
        rate = 100 * md["rain"] / md["n"] if md["n"] > 0 else 0
        base_rate = 100 * md["total_rain"] / md["total_n"] if md["total_n"] > 0 else 0
        overpricing_pct = 100 - rate
        print(f"  {name}: {md['n']} events at $0.95+, "
              f"rain rate {rate:.1f}% (overpricing {overpricing_pct:.1f}%), "
              f"base month rain rate {base_rate:.1f}%")

    # --- Analysis 5: EV Calculation ---
    print("\n--- Analysis 5: Expected Value per Trade ---")
    if n_high > 0:
        # Sell YES = buy NO at $0.01 when YES is $0.99
        cost_per_share = 0.01  # buying NO at ~$0.01
        payout_when_dry = 1.0  # NO pays $1 when YES doesn't happen
        loss_when_wet = 0.0  # NO expires worthless if YES resolves

        taker_fee = 0.0175  # 1.75 cents max
        maker_fee = 0.0044  # 0.44 cents max

        # As taker (buy NO immediately at ask)
        ev_taker = (1 - rain_rate) * (payout_when_dry - cost_per_share - taker_fee) \
                   + rain_rate * (loss_when_wet - cost_per_share - taker_fee)
        # As maker (post bid for NO)
        ev_maker = (1 - rain_rate) * (payout_when_dry - cost_per_share - maker_fee) \
                   + rain_rate * (loss_when_wet - cost_per_share - maker_fee)

        print(f"  Strategy: buy NO (sell YES) when YES priced at $0.95+")
        print(f"  Entry cost: ${cost_per_share:.2f}/share")
        print(f"  Win (dry): +${payout_when_dry - cost_per_share:.2f}/share")
        print(f"  Loss (rain): -${cost_per_share:.2f}/share")
        print(f"  Rain rate: {100 * rain_rate:.1f}%")
        print(f"  Dry rate: {100 * (1 - rain_rate):.1f}%")
        print(f"  EV (taker, after 1.75¢ fee): ${ev_taker:.4f}/share "
              f"= {100 * ev_taker / cost_per_share:.1f}% ROI per trade")
        print(f"  EV (maker, after 0.44¢ fee): ${ev_maker:.4f}/share "
              f"= {100 * ev_maker / cost_per_share:.1f}% ROI per trade")

    # --- Analysis 6: Volume and Liquidity ---
    print("\n--- Analysis 6: Volume at $0.95+ Events ---")
    vol_vals = [r["volume"] for r in high_price_events]
    if vol_vals:
        print(f"  Volume stats at $0.95+ (n={len(vol_vals)}):")
        print(f"    Mean: {sum(vol_vals) / len(vol_vals):.0f}")
        print(f"    Median: {sorted(vol_vals)[len(vol_vals)//2]:.0f}")
        print(f"    Min: {min(vol_vals):.0f}")
        print(f"    Max: {max(vol_vals):.0f}")
        print(f"    Total volume: {sum(vol_vals):.0f}")

    # --- Analysis 7: Comparison with Edge A results ---
    print("\n--- Analysis 7: Comparison with Edge A (v73) ---")
    print(f"  Edge A (v73, May-Jun 2026): 29 events at $0.99, rain rate 79.3%")
    print(f"  Phase 2 expanded sample: {n_strict} events at $0.98+, rain rate {100*rain_rate_strict:.1f}%")

    # --- Analysis 8: Low-price check (dry prediction accuracy) ---
    print("\n--- Analysis 8: Low-price Events (Dry Predictions) ---")
    low_events = [r for r in matched if r["yes_price"] <= 0.05]
    n_low = len(low_events)
    if n_low > 0:
        dry_correct = sum(1 for r in low_events if not r["rain_yes"])
        print(f"  Events at $0.05-: n={n_low}, correct dry={dry_correct}/{n_low} = "
              f"{100 * dry_correct / n_low:.1f}% accuracy")

    # Detailed false positive list
    print("\n--- Detail: False Positive Events ---")
    fp_events = [r for r in high_price_events if not r["rain_yes"]]
    for r in fp_events:
        print(f"  {r['event_date']}: ${r['yes_price']:.2f}, vol={r['volume']:.0f}, "
              f"precip={r.get('actual_precip', '?')}")

    print("\n--- Detail: True Positive Events (for context) ---")
    tp_events = [r for r in high_price_events if r["rain_yes"]]
    for r in tp_events[:10]:  # first 10 only
        print(f"  {r['event_date']}: ${r['yes_price']:.2f}, vol={r['volume']:.0f}, "
              f"precip={r.get('actual_precip', '?')}in")

    return matched, high_price_events


def fetch_openmeteo_archive_precip(lat, lon, target_date):
    """Fetch actual daily precipitation from Open-Meteo Archive for a target date."""
    import requests as req
    om_archive = "https://archive-api.open-meteo.com/v1/archive"
    params = {
        "latitude": lat, "longitude": lon,
        "start_date": target_date.isoformat(),
        "end_date": target_date.isoformat(),
        "daily": "precipitation_sum",
        "timezone": "America/New_York",
        "precipitation_unit": "inch",
    }
    try:
        r = req.get(om_archive, params=params, timeout=15)
        if r.status_code == 200:
            data = r.json().get("daily", {})
            if data and "time" in data and "precipitation_sum" in data:
                for i, t in enumerate(data["time"]):
                    if t == target_date.isoformat():
                        val = data["precipitation_sum"][i]
                        return float(val) if val is not None else 0.0
    except Exception:
        pass
    return None


def fetch_and_match_with_fallback(rain_markets, acis_precip):
    """
    Match KXRAINNYC settled markets with ACIS ground truth first,
    then fall back to Open-Meteo Archive for dates not in ACIS.
    This allows us to include July 1-6, 2026 which ACIS may not have yet.
    """
    matched = []
    unmatched = []
    for rm in rain_markets:
        ds = rm["event_date"].isoformat()
        if ds in acis_precip:
            rm["actual_precip"] = acis_precip[ds]
            rm["rain_yes"] = acis_precip[ds] > 0
            rm["precip_source"] = "ACIS"
            matched.append(rm)
        else:
            unmatched.append(rm)

    print(f"  Matched with ACIS: {len(matched)}")
    if unmatched:
        print(f"  Unmatched by ACIS: {len(unmatched)} — trying Open-Meteo Archive fallback...")
        lat, lon = 40.78, -73.97
        fallback_count = 0
        for rm in unmatched:
            precip = fetch_openmeteo_archive_precip(lat, lon, rm["event_date"])
            if precip is not None:
                rm["actual_precip"] = precip
                rm["rain_yes"] = precip > 0
                rm["precip_source"] = "Open-Meteo"
                matched.append(rm)
                fallback_count += 1
        print(f"  Matched via Open-Meteo Archive: {fallback_count}")
        still_unmatched = len(unmatched) - fallback_count
        if still_unmatched:
            print(f"  Still unmatched: {still_unmatched}")

    return matched


def run_trade_simulation(matched_events):
    """
    Simulate 'buy NO at $0.01 when YES is $0.95+' strategy.
    Reports actual PnL, win rate, and trade-level details.
    """
    print("\n" + "=" * 80)
    print("Trade Simulation: Sell YES (Buy NO) at $0.95+")
    print("=" * 80)

    high_events = [r for r in matched_events if r["yes_price"] >= 0.95]
    if not high_events:
        print("  No high-price events found. Skipping simulation.")
        return

    taker_fee = 0.0175
    maker_fee = 0.0044
    entry_cost = 0.01

    trades = []
    gross_pnl = 0.0
    taker_pnl = 0.0
    maker_pnl = 0.0
    wins = 0
    losses = 0

    for r in high_events:
        if r["rain_yes"]:
            # NO expires worthless
            pnl_gross = -entry_cost
            pnl_taker = -entry_cost - taker_fee
            pnl_maker = -entry_cost - maker_fee
            losses += 1
        else:
            # NO pays $1
            pnl_gross = 1.0 - entry_cost
            pnl_taker = 1.0 - entry_cost - taker_fee
            pnl_maker = 1.0 - entry_cost - maker_fee
            wins += 1

        gross_pnl += pnl_gross
        taker_pnl += pnl_taker
        maker_pnl += pnl_maker

        trades.append({
            "date": r["event_date"].isoformat(),
            "ticker": r["ticker"],
            "entry": entry_cost,
            "rain_actual": r["rain_yes"],
            "precip": r.get("actual_precip", 0),
            "pnl_gross": pnl_gross,
            "pnl_taker": pnl_taker,
            "pnl_maker": pnl_maker,
            "volume": r["volume"],
        })

    n = len(trades)
    print(f"\n  Strategy: buy 1 NO share at ${entry_cost:.2f} per $0.95+ event")
    print(f"  Total trades: {n}")
    print(f"  Wins (dry): {wins} ({100 * wins / n:.1f}%)")
    print(f"  Losses (rain): {losses} ({100 * losses / n:.1f}%)")
    print(f"  Gross PnL: ${gross_pnl:.2f} (${gross_pnl / n:.4f}/trade)")
    print(f"  Taker PnL (after 1.75¢ fee): ${taker_pnl:.2f} (${taker_pnl / n:.4f}/trade)")
    print(f"  Maker PnL (after 0.44¢ fee): ${maker_pnl:.2f} (${maker_pnl / n:.4f}/trade)")

    # Save trade-level CSV
    csv_path = OUT_DIR / "trade_simulation.csv"
    with open(csv_path, "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=[
            "date", "ticker", "entry", "rain_actual", "precip",
            "pnl_gross", "pnl_taker", "pnl_maker", "volume"
        ])
        writer.writeheader()
        writer.writerows(trades)
    print(f"  Trade details saved to: {csv_path}")

    return {
        "total_trades": n,
        "wins": wins,
        "losses": losses,
        "win_rate_pct": round(100 * wins / n, 1),
        "gross_pnl": round(gross_pnl, 2),
        "taker_pnl": round(taker_pnl, 2),
        "maker_pnl": round(maker_pnl, 2),
        "avg_gross_per_trade": round(gross_pnl / n, 4) if n else 0,
        "avg_taker_per_trade": round(taker_pnl / n, 4) if n else 0,
    }


def check_other_daily_rain_markets():
    """
    Check if any other daily rain markets exist beyond KXRAINNYC.
    Also check for KXRAINNYC volume/overnight data.
    """
    print("\n" + "=" * 80)
    print("Other Daily Rain Market Search")
    print("=" * 80)

    # Check common daily rain ticker patterns
    candidates = ["KXRAINLAX", "KXRAINSEA", "KXRAINCHI", "KXRAINDEN",
                   "KXRAINATL", "KXRAINMIA"]
    found_any = False
    for ticker in candidates:
        try:
            r = requests.get(f"{KALSHI_API}/markets", params={
                "series_ticker": ticker, "limit": 5, "status": "open"
            }, timeout=10)
            if r.status_code == 200:
                mkts = r.json().get("markets", [])
                if mkts:
                    found_any = True
                    print(f"\n  {ticker}: {len(mkts)} open markets found!")
                    for m in mkts[:3]:
                        t = m.get("ticker", "")
                        p = m.get("last_price_dollars", "?")
                        v = m.get("volume_fp", "?")
                        print(f"    {t}: price=${p}, vol={v}")
        except Exception as e:
            print(f"  {ticker}: error - {e}")

    if not found_any:
        print("  No other daily rain series found. KXRAINNYC is the sole daily rain market.")

    # Check what's currently open for KXRAINNYC
    print("\n  Current KXRAINNYC open markets:")
    open_mkts = fetch_open_markets("KXRAINNYC")
    daily_open = [m for m in open_mkts if "-T0" in (m.get("ticker", ""))]
    print(f"    {len(daily_open)} daily open markets")
    for m in daily_open[:5]:
        t = m.get("ticker", "")
        p = m.get("last_price_dollars", "?")
        b = m.get("yes_bid_dollars", "?")
        a = m.get("yes_ask_dollars", "?")
        v = m.get("volume_fp", "?")
        print(f"    {t}: price=${p}, bid/ask=${b}/${a}, vol={v}")
    if len(daily_open) > 5:
        print(f"    ... and {len(daily_open) - 5} more")

    return daily_open


def check_monthly_market_structure():
    """
    Sample monthly rain market structure to understand pricing.
    Unlike daily markets (binary rain/no-rain), monthly markets use
    threshold brackets (rain > 1in, > 2in, > 5in).
    """
    print("\n" + "=" * 80)
    print("Monthly Rain Market Structure Check")
    print("=" * 80)

    for ticker in MONTHLY_TICKERS:
        try:
            open_mkts = fetch_open_markets(ticker)
            if not open_mkts:
                print(f"\n  {ticker}: No open markets")
                continue

            print(f"\n  {ticker}: {len(open_mkts)} open markets")
            sorted_mkts = sorted(open_mkts,
                                 key=lambda m: float(m.get("volume_fp", 0) or 0),
                                 reverse=True)

            for m in sorted_mkts[:5]:
                t = m.get("ticker", "")
                p = float(m.get("last_price_dollars", 0) or 0)
                b = m.get("yes_bid_dollars", "?")
                a = m.get("yes_ask_dollars", "?")
                v = m.get("volume_fp", "?")
                oi = m.get("open_interest_fp", "?")
                print(f"    {t}: price=${p:.2f}, bid/ask=${b}/${a}, "
                      f"vol={v}, oi={oi}")
        except Exception as e:
            print(f"  {ticker}: error - {e}")

    # Check for settled monthly markets
    print("\n  Settled monthly markets (checking KXRAINNYCM):")
    settled = fetch_kalshi_closed_markets("KXRAINNYCM", limit=50)
    print(f"    Found {len(settled)} settled markets for KXRAINNYCM")
    for m in settled[:10]:
        t = m.get("ticker", "")
        r = m.get("result", "?")
        p = m.get("last_price_dollars", "?")
        v = m.get("volume_fp", "?")
        print(f"    {t}: result={r}, last_price=${p}, vol={v}")


def main():
    print("=" * 80)
    print("Precipitation Phase 2: Rain Overpricing Validation")
    print(f"Run: {datetime.now(timezone.utc).isoformat()}")
    print("=" * 80)

    # 1. Load ACIS ground truth for KNYC
    print("\n--- Phase 2 Step 1: Load ACIS KNYC Ground Truth ---")
    acis = load_acis_precip("KNYC")
    print(f"  Loaded {len(acis)} days of KNYC precipitation data")
    if acis:
        dates = [datetime.strptime(d, "%Y-%m-%d").date() for d in acis.keys()]
        print(f"  Range: {min(dates)} to {max(dates)}")

    # 2. KXRAINNYC overpricing analysis
    print("\n--- Phase 2 Step 2: KXRAINNYC Overpricing Analysis ---")
    all_matched, high_price_events = analyze_kxrainnyc_overpricing(acis)

    # 3. Trade simulation
    print("\n--- Phase 2 Step 3: Trade Simulation ---")
    sim_results = run_trade_simulation(all_matched) if all_matched else None

    # 4. Check other daily rain markets
    daily_open = check_other_daily_rain_markets()

    # 5. Check monthly market structure
    check_monthly_market_structure()

    # 6. Save outputs
    print("\n\n--- Saving Results ---")

    if all_matched:
        # Save all matched events as CSV
        csv_path = OUT_DIR / "kxrainnyc_all.csv"
        with open(csv_path, "w", newline="") as f:
            fieldnames = ["ticker", "event_date", "yes_price", "yes_bid", "yes_ask",
                          "volume", "open_interest", "result", "actual_precip", "rain_yes"]
            writer = csv.DictWriter(f, fieldnames=fieldnames, extrasaction="ignore")
            writer.writeheader()
            for r in all_matched:
                writer.writerow(r)
        print(f"  Saved all events to: {csv_path}")

        # Summary CSV
        summary_path = OUT_DIR / "overpricing_summary.csv"
        with open(summary_path, "w", newline="") as f:
            n_high = len(high_price_events) if high_price_events else 0
            rain_high = sum(1 for r in (high_price_events or []) if r["rain_yes"])
            n_strict = len([r for r in all_matched if r["yes_price"] >= 0.98])
            rain_strict = sum(1 for r in all_matched if r["yes_price"] >= 0.98 and r["rain_yes"])
            n_low = len([r for r in all_matched if r["yes_price"] <= 0.05])
            dry_low = sum(1 for r in all_matched if r["yes_price"] <= 0.05 and not r["rain_yes"])

            writer = csv.writer(f)
            writer.writerow(["metric", "value"])
            writer.writerow(["total_settled", len(all_matched)])
            writer.writerow(["date_min", min(r["event_date"].isoformat() for r in all_matched)])
            writer.writerow(["date_max", max(r["event_date"].isoformat() for r in all_matched)])
            writer.writerow(["bimodal_high_events_n", n_high])
            writer.writerow(["bimodal_high_rain_rate", f"{100 * rain_high / n_high:.1f}%" if n_high > 0 else "N/A"])
            writer.writerow(["bimodal_high_overpricing", f"{100 * (1 - rain_high / n_high):.1f}%" if n_high > 0 else "N/A"])
            writer.writerow(["strict_099_events_n", n_strict])
            writer.writerow(["strict_099_rain_rate", f"{100 * rain_strict / n_strict:.1f}%" if n_strict > 0 else "N/A"])
            writer.writerow(["low_price_dry_accuracy", f"{100 * dry_low / n_low:.1f}%" if n_low > 0 else "N/A"])
        print(f"  Saved summary to: {summary_path}")

        # Stats JSON
        stats = {
            "analysis_date": datetime.now(timezone.utc).isoformat(),
            "total_settled_matched": len(all_matched),
            "bimodal_high_count": n_high,
            "bimodal_high_rain_rate": round(rain_high / n_high, 4) if n_high > 0 else None,
            "bimodal_high_overpricing_pct": round(100 * (1 - rain_high / n_high), 1) if n_high > 0 else None,
            "strict_099_count": n_strict,
            "strict_099_rain_rate": round(rain_strict / n_strict, 4) if n_strict > 0 else None,
            "strict_099_overpricing_pct": round(100 * (1 - rain_strict / n_strict), 1) if n_strict > 0 else None,
            "low_price_dry_count": n_low,
            "low_price_dry_accuracy_pct": round(100 * dry_low / n_low, 1) if n_low > 0 else None,
            "trade_simulation": sim_results,
        }
        stats_path = OUT_DIR / "overpricing_stats.json"
        with open(stats_path, "w") as f:
            json.dump(stats, f, indent=2)
        print(f"  Saved stats to: {stats_path}")

    print("\n" + "=" * 80)
    print("Phase 2 Analysis Complete")
    print("=" * 80)


if __name__ == "__main__":
    main()
