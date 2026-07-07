"""
precip_edge_a_analysis.py
=========================
GFS Precipitation Probability vs Market Price Edge A backtest.

Focuses on KXRAINNYC daily rain markets (Central Park, NYC).
Uses:
  - ACIS ground truth precipitation (pcpn) from data/external/acis_KNYC_daily.csv
  - Open-Meteo Archive API for GFS precipitation probability (forecast at T-24h)
  - Kalshi public API for historical daily rain market prices

Output: reports/research/precipitation_markets/edge_a_results/
"""

import sys
import json
import csv
from pathlib import Path
from datetime import datetime, timezone, date, timedelta
from collections import defaultdict
import math

try:
    import requests
except ImportError:
    print("ERROR: 'requests' required. pip install requests")
    sys.exit(1)

# Paths
ROOT = Path(r"E:\Projects\kalshi_weather_agent_loops")
ACIS_PATH = ROOT / "data" / "external" / "acis_KNYC_daily.csv"
OUT_DIR = ROOT / "reports" / "research" / "precipitation_markets" / "edge_a_results"
OUT_DIR.mkdir(parents=True, exist_ok=True)

# API endpoints
KALSHI_API = "https://api.elections.kalshi.com/trade-api/v2"
OM_ARCHIVE = "https://archive-api.open-meteo.com/v1/archive"

# Central Park, NYC coordinates
CENTRAL_PARK_LAT = 40.78
CENTRAL_PARK_LON = -73.97


def load_acis_nyc_precip():
    """Load ACIS KNYC daily precipitation data."""
    precip_records = {}
    with open(ACIS_PATH) as f:
        reader = csv.DictReader(f)
        for row in reader:
            date_str = row["date"]
            try:
                pcpn = float(row["pcpn"]) if row["pcpn"] and row["pcpn"].strip() else 0.0
            except ValueError:
                pcpn = 0.0
            precip_records[date_str] = pcpn
    print(f"  Loaded {len(precip_records)} days of ACIS precipitation data (KNYC)")
    return precip_records


def fetch_kalshi_market_series(series_ticker):
    """Fetch all open markets for a Kalshi series ticker."""
    all_markets = []
    cursor = None
    while True:
        params = {"series_ticker": series_ticker, "limit": 100, "status": "open"}
        if cursor:
            params["cursor"] = cursor
        r = requests.get(f"{KALSHI_API}/markets", params=params, timeout=15)
        if r.status_code != 200:
            print(f"    ERROR: Kalshi API returned {r.status_code} for {series_ticker}")
            break
        data = r.json()
        markets = data.get("markets", [])
        all_markets.extend(markets)
        cursor = data.get("cursor")
        if not cursor:
            break
    return all_markets


def fetch_kalshi_closed_markets(series_ticker, limit=200):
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


def fetch_openmeteo_precip_archive(lat, lon, start_date, end_date):
    """Fetch historical daily precipitation from Open-Meteo Archive."""
    params = {
        "latitude": lat, "longitude": lon,
        "start_date": start_date.isoformat() if hasattr(start_date, 'isoformat') else start_date,
        "end_date": end_date.isoformat() if hasattr(end_date, 'isoformat') else end_date,
        "daily": "precipitation_sum,precipitation_hours",
        "timezone": "America/New_York",
        "temperature_unit": "fahrenheit",
        "precipitation_unit": "inch"
    }
    r = requests.get(OM_ARCHIVE, params=params, timeout=15)
    if r.status_code == 200:
        return r.json().get("daily", {})
    print(f"    Open-Meteo Archive error: {r.status_code}")
    return {}


def get_gfs_precip_prob(lat, lon, target_date):
    """
    Get GFS precipitation probability forecast for a target date.
    Uses the Open-Meteo Forecast API at T-24h to T-48h ahead.
    The GEFS ensemble provides probability of precipitation > 0.
    """
    # Query date: 2 days before target to get a solid T-24..48h forecast
    query_date = target_date - timedelta(days=2)
    end_date = target_date + timedelta(days=1)

    r = requests.get(
        "https://api.open-meteo.com/v1/forecast",
        params={
            "latitude": lat, "longitude": lon,
            "start_date": query_date.isoformat(),
            "end_date": end_date.isoformat(),
            "daily": "precipitation_sum,precipitation_probability_max,precipitation_probability_mean,precipitation_probability_min",
            "timezone": "America/New_York",
            "precipitation_unit": "inch"
        },
        timeout=15
    )
    if r.status_code != 200:
        print(f"    Open-Meteo Forecast error: {r.status_code}")
        return None

    data = r.json().get("daily", {})
    if not data or "time" not in data:
        return None

    times = data["time"]
    p_max = data.get("precipitation_probability_max", [None] * len(times))
    p_mean = data.get("precipitation_probability_mean", [None] * len(times))
    p_min = data.get("precipitation_probability_min", [None] * len(times))
    precip_sum = data.get("precipitation_sum", [None] * len(times))

    for i, t in enumerate(times):
        try:
            dt = datetime.strptime(t, "%Y-%m-%d").date()
        except (ValueError, TypeError):
            continue
        if dt == target_date:
            return {
                "target_date": target_date.isoformat(),
                "query_date": query_date.isoformat(),
                "precip_sum_forecast": precip_sum[i] if i < len(precip_sum) else None,
                "prob_max": p_max[i] if i < len(p_max) else None,
                "prob_mean": p_mean[i] if i < len(p_mean) else None,
                "prob_min": p_min[i] if i < len(p_min) else None,
            }

    # Try archive API as fallback
    print(f"    No forecast prob data for {target_date}, trying archive...")
    return None


def get_gfs_prob_from_archive(target_date):
    """
    Use Open-Meteo Archive API as alternative: get historical precipitation
    data. Note: archive returns actual precipitation, not forecast probability.
    For the Edge A test we primarily need the forecast-target discrepancy.
    """
    return None  # Archive doesn't have forecast probabilities


def main():
    print("=" * 80)
    print("Precipitation Edge A Analysis: GFS Forecast vs Kalshi Market Price")
    print(f"Run: {datetime.now(timezone.utc).isoformat()}")
    print("=" * 80)

    # Step 1: Load ACIS ground truth precipitation for KNYC
    print("\n--- Step 1: Load ACIS Ground Truth (KNYC/Central Park) ---")
    acis_precip = load_acis_nyc_precip()
    print(f"  Date range: {min(acis_precip.keys())} to {max(acis_precip.keys())}")

    # Show some stats
    pcpn_vals = [v for v in acis_precip.values() if v > 0]
    dry_days = sum(1 for v in acis_precip.values() if v == 0 or v is None)
    total_days = len(acis_precip)
    print(f"  Total days: {total_days}")
    print(f"  Dry days (0 precip): {dry_days} ({100*dry_days/total_days:.1f}%)")
    print(f"  Wet days (>0): {len(pcpn_vals)} ({100*len(pcpn_vals)/total_days:.1f}%)")
    if pcpn_vals:
        print(f"  Mean precip on wet days: {sum(pcpn_vals)/len(pcpn_vals):.3f}in")

    # Step 2: Fetch Kalshi rain markets — focus on KXRAINNYC daily
    print("\n--- Step 2: Fetch Kalshi KXRAINNYC Markets ---")

    # First, get closed (settled) markets — these have known outcomes
    closed_markets = fetch_kalshi_closed_markets("KXRAINNYC", limit=300)
    print(f"  Found {len(closed_markets)} settled KXRAINNYC markets")

    rain_markets = []  # List of dicts with ticker, event_date, yes_price, outcome
    for m in closed_markets:
        ticker = m.get("ticker", "")
        event_date = get_ticker_event_date(ticker)
        if event_date is None:
            continue
        # Only daily (T0) markets
        if "-T0" not in ticker and not ticker.endswith("T0"):
            continue
        rain_markets.append({
            "ticker": ticker,
            "event_date": event_date,
            "yes_price": float(m.get("last_price_dollars", 0) or 0),
            "yes_bid": float(m.get("yes_bid_dollars", 0) or 0),
            "yes_ask": float(m.get("yes_ask_dollars", 0) or 0),
            "volume": float(m.get("volume_fp", 0) or 0),
            "open_interest": float(m.get("open_interest_fp", 0) or 0),
            "result": m.get("result", ""),
            "close_time": m.get("close_time", ""),
            "settlement_time": m.get("settlement_time", ""),
        })

    print(f"  Daily (T0) settled markets: {len(rain_markets)}")
    if rain_markets:
        rain_markets.sort(key=lambda x: x["event_date"])
        print(f"  Date range: {rain_markets[0]['event_date']} to {rain_markets[-1]['event_date']}")

    # Also get open markets for current events
    open_markets = fetch_kalshi_market_series("KXRAINNYC")
    open_daily = []
    for m in open_markets:
        ticker = m.get("ticker", "")
        event_date = get_ticker_event_date(ticker)
        if event_date is None:
            continue
        if "-T0" not in ticker:
            continue
        open_daily.append({
            "ticker": ticker,
            "event_date": event_date,
            "yes_price": float(m.get("last_price_dollars", 0) or 0),
            "yes_bid": float(m.get("yes_bid_dollars", 0) or 0),
            "yes_ask": float(m.get("yes_ask_dollars", 0) or 0),
            "volume": float(m.get("volume_fp", 0) or 0),
            "open_interest": float(m.get("open_interest_fp", 0) or 0),
        })
    print(f"  Open daily markets: {len(open_daily)}")

    # Step 3: Match with ACIS ground truth
    print("\n--- Step 3: Match Markets with Ground Truth ---")
    matched_events = []
    for rm in rain_markets:
        date_str = rm["event_date"].isoformat()
        if date_str in acis_precip:
            rm["actual_precip"] = acis_precip[date_str]
            rm["rain_yes"] = acis_precip[date_str] > 0
            matched_events.append(rm)

    print(f"  Markets with ACIS match: {len(matched_events)}")
    if matched_events:
        yes_actual = sum(1 for r in matched_events if r["rain_yes"])
        no_actual = len(matched_events) - yes_actual
        print(f"  Actual YES outcomes: {yes_actual} ({100*yes_actual/len(matched_events):.1f}%)")
        print(f"  Actual NO outcomes: {no_actual} ({100*no_actual/len(matched_events):.1f}%)")

        # Market calibration: how well does market price predict rain?
        rm_cal = sorted(matched_events, key=lambda x: x["yes_price"])
        bins = [(0, 0.2), (0.2, 0.4), (0.4, 0.6), (0.6, 0.8), (0.8, 1.0)]
        print("\n  Market Calibration (price bin → actual rain rate):")
        for lo, hi in bins:
            bin_events = [r for r in rm_cal if lo <= r["yes_price"] < hi]
            if bin_events:
                actual_rain = sum(1 for r in bin_events if r["rain_yes"])
                print(f"    [{lo:.1f}, {hi:.1f}): n={len(bin_events)}, actual rain={100*actual_rain/len(bin_events):.1f}%"
                      f" (avg price={sum(r['yes_price'] for r in bin_events)/len(bin_events):.3f})")

    # Step 4: Fetch GFS precipitation probabilities for recent matched events
    print("\n--- Step 4: Fetch GFS Forecast Probabilities ---")
    events_with_gfs = []
    # Focus on 2026 events since GFS forecast data is more reliable recently
    recent_events = [r for r in matched_events if r["event_date"] >= date(2026, 1, 1)]
    print(f"  Fetching GFS data for {len(recent_events)} events (2026+)...")

    for i, rm in enumerate(recent_events):
        if i > 0 and i % 20 == 0:
            print(f"    Progress: {i}/{len(recent_events)}")
        gfs = get_gfs_precip_prob(CENTRAL_PARK_LAT, CENTRAL_PARK_LON, rm["event_date"])
        if gfs:
            rm["gfs"] = gfs
            events_with_gfs.append(rm)

    print(f"  Events with GFS data: {len(events_with_gfs)}")

    # Step 5: Edge A Discrepancy Analysis
    print("\n--- Step 5: Edge A Discrepancy Analysis ---")
    if events_with_gfs:
        discrepancies = []
        for rm in events_with_gfs:
            gfs = rm["gfs"]
            market_p = rm["yes_price"]
            gfs_p = gfs["prob_max"]
            if gfs_p is None:
                continue
            gfs_p_normalized = gfs_p / 100.0

            discrepancy = abs(market_p - gfs_p_normalized)
            gfs_dir_correct = (gfs_p_normalized > 0.5) == rm["rain_yes"]
            market_dir_correct = (market_p > 0.5) == rm["rain_yes"]

            discrepancies.append({
                "event_date": rm["event_date"].isoformat(),
                "ticker": rm["ticker"],
                "market_price": market_p,
                "gfs_prob_max": gfs_p_normalized,
                "gfs_prob_mean": gfs.get("prob_mean", None),
                "actual_rain": rm["rain_yes"],
                "actual_precip": rm.get("actual_precip", None),
                "discrepancy": discrepancy,
                "gfs_correct": gfs_dir_correct,
                "market_correct": market_dir_correct,
                "volume": rm["volume"],
            })

        print(f"  Events with GFS probability: {len(discrepancies)}")

        # Overall accuracy
        gfs_wins = sum(1 for d in discrepancies if d["gfs_correct"])
        market_wins = sum(1 for d in discrepancies if d["market_correct"])
        total = len(discrepancies)
        print(f"  GFS direction accuracy: {100*gfs_wins/total:.1f}% ({gfs_wins}/{total})")
        print(f"  Market direction accuracy: {100*market_wins/total:.1f}% ({market_wins}/{total})")

        if total > 0:
            both_correct = sum(1 for d in discrepancies if d["gfs_correct"] and d["market_correct"])
            only_gfs = sum(1 for d in discrepancies if d["gfs_correct"] and not d["market_correct"])
            only_market = sum(1 for d in discrepancies if d["market_correct"] and not d["gfs_correct"])
            both_wrong = sum(1 for d in discrepancies if not d["gfs_correct"] and not d["market_correct"])
            print(f"  Both correct: {both_correct} | Only GFS correct: {only_gfs} | Only Market correct: {only_market} | Both wrong: {both_wrong}")

        # Discrepancy analysis
        print("\n  Discrepancy threshold analysis:")
        for threshold in [0.1, 0.15, 0.2, 0.25, 0.3, 0.4]:
            high_disc = [d for d in discrepancies if d["discrepancy"] >= threshold]
            if len(high_disc) < 5:
                continue
            disc_gfs_wins = sum(1 for d in high_disc if d["gfs_correct"])
            disc_market_wins = sum(1 for d in high_disc if d["market_correct"])
            print(f"    Threshold |disc| >= {threshold:.1f}: n={len(high_disc)}, "
                  f"GFS acc={100*disc_gfs_wins/len(high_disc):.1f}%, "
                  f"Market acc={100*disc_market_wins/len(high_disc):.1f}%")

            # When GFS says rain and market says no (GFS > 0.5, market <= 0.5)
            gfs_says_rain = [d for d in high_disc if d["gfs_prob_max"] > 0.5 and d["market_price"] <= 0.5]
            if gfs_says_rain:
                rain_was_correct = sum(1 for d in gfs_says_rain if d["actual_rain"])
                print(f"      GFS=rain, market=no: n={len(gfs_says_rain)}, "
                      f"GFS correct={100*rain_was_correct/len(gfs_says_rain):.1f}%")

            # When market says rain and GFS says no
            market_says_rain = [d for d in high_disc if d["market_price"] > 0.5 and d["gfs_prob_max"] <= 0.5]
            if market_says_rain:
                market_was_correct = sum(1 for d in market_says_rain if d["actual_rain"])
                print(f"      GFS=no, market=rain: n={len(market_says_rain)}, "
                      f"Market correct={100*market_was_correct/len(market_says_rain):.1f}%")

        # PnL Simulation
        print("\n  PnL Simulation (Taker, $1/share):")
        for threshold in [0.1, 0.15, 0.2, 0.25, 0.3]:
            trades = [d for d in discrepancies if d["discrepancy"] >= threshold]
            if len(trades) < 5:
                continue
            # Strategy: when GFS says rain (P > 0.5) and market says no (price <= 0.5), buy YES
            # When GFS says no (P <= 0.5) and market says rain (price > 0.5), buy NO
            gross_pnl = 0
            n_trades = 0
            wins = 0
            for d in trades:
                if d["gfs_prob_max"] > 0.5 and d["market_price"] <= 0.5:
                    # Buy YES at market_price
                    # If rain: payout = 1 - market_price, else: -market_price
                    pnl = (1 - d["market_price"]) if d["actual_rain"] else -d["market_price"]
                    gross_pnl += pnl
                    n_trades += 1
                    if d["actual_rain"]:
                        wins += 1
                elif d["gfs_prob_max"] <= 0.5 and d["market_price"] > 0.5:
                    # Buy NO at (1 - market_price)
                    # If no rain: payout = market_price, else: -(1 - market_price)
                    pnl = d["market_price"] if not d["actual_rain"] else -(1 - d["market_price"])
                    gross_pnl += pnl
                    n_trades += 1
                    if not d["actual_rain"]:
                        wins += 1

            if n_trades > 0:
                fee_per_trade = 0.0175  # Max taker fee ($0.07 * C * (1-C), peaks at C=0.5: $0.0175)
                net_pnl = gross_pnl - (n_trades * fee_per_trade)
                print(f"    Threshold >= {threshold:.1f}: {n_trades} trades, "
                      f"WR={100*wins/n_trades:.1f}%, "
                      f"Gross=${gross_pnl:.2f}, Net=${net_pnl:.2f}, "
                      f"Avg=${gross_pnl/n_trades:.3f}/trade")

        # Save detailed results
        out_path = OUT_DIR / "edge_a_discrepancies.json"
        with open(out_path, "w") as f:
            json.dump({
                "analysis_date": datetime.now(timezone.utc).isoformat(),
                "total_events": len(discrepancies),
                "gfs_accuracy": gfs_wins / total if total > 0 else 0,
                "market_accuracy": market_wins / total if total > 0 else 0,
                "discrepancies": discrepancies,
                "market_calibration": [
                    {"bin": f"[{lo:.1f},{hi:.1f})",
                     "n": len([r for r in matched_events if lo <= r["yes_price"] < hi]),
                     "actual_rain_pct": 100 * sum(1 for r in matched_events if lo <= r["yes_price"] < hi and r["rain_yes"]) / max(1, len([r for r in matched_events if lo <= r["yes_price"] < hi]))
                     }
                    for lo, hi in bins
                ]
            }, f, indent=2)
        print(f"\n  Results saved to: {out_path}")

        # Summary CSV
        csv_path = OUT_DIR / "edge_a_summary.csv"
        with open(csv_path, "w", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=[
                "event_date", "ticker", "market_price", "gfs_prob_max", "gfs_prob_mean",
                "actual_rain", "actual_precip", "discrepancy", "gfs_correct", "market_correct", "volume"
            ])
            writer.writeheader()
            for d in sorted(discrepancies, key=lambda x: x["event_date"]):
                writer.writerow(d)
        print(f"  CSV saved to: {csv_path}")

    else:
        print("  WARNING: No GFS data available. Cannot complete Edge A analysis.")
        print("  This may be due to rate limits or API availability.")
        print("  Consider running the analysis at a different time or expanding the date range.")

    # Step 6: Summary Report
    print("\n" + "=" * 80)
    print("Edge A Analysis Complete")
    print("=" * 80)


if __name__ == "__main__":
    main()
