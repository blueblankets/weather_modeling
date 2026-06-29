"""
multi_city_collector.py
=======================
Collect multi-city Kalshi weather market data.

Key optimizations vs v1:
- Skip dates with no events (check series event listing)
- Use longer delays (0.35s) to avoid 429 rate limits
- Collect ALL available historical data for each series
"""
import requests, time, csv, sys, os
from datetime import datetime, timezone, timedelta
from pathlib import Path

BASE_URL = "https://api.elections.kalshi.com/trade-api/v2"
DELAY = 0.35  # seconds, avoids 429s
OUTPUT_DIR = Path(__file__).parent.parent.parent / "data" / "raw"
MONTHS = ["JAN","FEB","MAR","APR","MAY","JUN","JUL","AUG","SEP","OCT","NOV","DEC"]
SNAPSHOT_OFFSETS = [24, 18, 12, 6]

FIELDS = [
    "event_date", "series_ticker", "event_ticker", "bracket_ticker",
    "strike_type", "floor_strike", "cap_strike",
    "yes_bid", "yes_ask", "yes_mid",
    "actual_temp", "result",
    "candle_ts_utc", "hours_from_close", "target_hours_before",
]

TARGET_SERIES = {
    "KXHIGHLAX": {"city": "los_angeles", "type": "high"},
    "KXLOWTLAX": {"city": "los_angeles", "type": "low"},
    "KXHIGHNY": {"city": "new_york", "type": "high"},
    "KXLOWTNYC": {"city": "new_york", "type": "low"},
    "KXHIGHCHI": {"city": "chicago", "type": "high"},
    "KXLOWTCHI": {"city": "chicago", "type": "low"},
    "KXHIGHTSFO": {"city": "san_francisco", "type": "high"},
    "KXLOWTSFO": {"city": "san_francisco", "type": "low"},
    "KXHIGHTPHX": {"city": "phoenix", "type": "high"},
    "KXLOWTPHX": {"city": "phoenix", "type": "low"},
    "KXHIGHTDC": {"city": "washington_dc", "type": "high"},
    "KXLOWTDC": {"city": "washington_dc", "type": "low"},
}


def iso_to_ts(s):
    if not s: return None
    try: return int(datetime.fromisoformat(s.replace("Z","+00:00")).timestamp())
    except: return None

def api_get(path, params=None, retries=5):
    for attempt in range(retries):
        try:
            r = requests.get(f"{BASE_URL}{path}", params=params, timeout=30)
            time.sleep(DELAY)
            if r.status_code == 200: return r.json()
            if r.status_code == 429:
                wait = 2 ** (attempt + 1)
                print(f"  429 rate limited, waiting {wait}s...", flush=True)
                time.sleep(wait)
                continue
            if r.status_code in (400, 404, 500): return None
        except Exception as e:
            print(f"  error: {e}", flush=True)
            time.sleep(2)
    return None


def make_ticker(series, dt):
    return f"{series}-{dt.strftime('%y')}{MONTHS[dt.month-1]}{dt.strftime('%d')}"


def collect_series(series_ticker, info):
    """Collect one series, scanning date by date."""
    output_path = OUTPUT_DIR / f"{series_ticker}_prices.csv"
    
    # Load existing dates
    existing_dates = set()
    if output_path.exists():
        with open(output_path, "r", encoding="utf-8") as f:
            reader = csv.DictReader(f)
            for row in reader:
                if row.get("event_date"):
                    existing_dates.add(row["event_date"])
        print(f"  {series_ticker}: {len(existing_dates)} dates already collected", flush=True)
    
    # Find min date from existing data in project
    start = datetime(2025, 2, 1)
    end = datetime.now()
    
    row_buffer = []
    events = 0
    dates_checked = 0
    
    cur = start
    while cur <= end:
        ticker = make_ticker(series_ticker, cur)
        date_str = cur.strftime("%Y-%m-%d")
        dates_checked += 1
        
        if date_str in existing_dates:
            cur += timedelta(days=1)
            continue
        
        # Quick check: does this event exist?
        markets_data = api_get("/markets", {"event_ticker": ticker, "limit": 10})
        if not markets_data or not markets_data.get("markets"):
            cur += timedelta(days=1)
            continue
        
        # Found an event!
        events += 1
        actual_temp = None
        close_ts = None
        for m in markets_data["markets"]:
            if m.get("expiration_value"):
                try: actual_temp = float(m["expiration_value"])
                except: pass
            if not close_ts: close_ts = iso_to_ts(m.get("close_time"))
        
        if not close_ts:
            print(f"  {ticker}: no close_time, skipping", flush=True)
            cur += timedelta(days=1)
            continue
        
        # Collect multiple snapshots
        for hours_before in SNAPSHOT_OFFSETS:
            target_ts = close_ts - hours_before * 3600
            
            for market in markets_data["markets"]:
                mt = market.get("ticker", "")
                if not mt: continue
                
                data = api_get(f"/series/{series_ticker}/markets/{mt}/candlesticks", {
                    "period_interval": 60,
                    "start_ts": target_ts - 6 * 3600,
                    "end_ts": target_ts + 6 * 3600,
                })
                
                row = {
                    "event_date": date_str,
                    "series_ticker": series_ticker,
                    "event_ticker": ticker,
                    "bracket_ticker": mt,
                    "strike_type": market.get("strike_type",""),
                    "floor_strike": str(market.get("floor_strike","") or ""),
                    "cap_strike": str(market.get("cap_strike","") or ""),
                    "actual_temp": str(actual_temp) if actual_temp else "",
                    "result": market.get("result",""),
                    "target_hours_before": str(hours_before),
                    "candle_ts_utc": "",
                    "hours_from_close": "",
                    "yes_bid": "", "yes_ask": "", "yes_mid": "",
                }
                
                if data and data.get("candlesticks"):
                    best, best_diff = None, float('inf')
                    for c in data["candlesticks"]:
                        ts = c.get("end_period_ts", 0)
                        diff = abs(ts - target_ts)
                        bd = c.get("yes_bid",{}); ad = c.get("yes_ask",{})
                        bc = bd.get("close", bd.get("close_dollars"))
                        ac = ad.get("close", ad.get("close_dollars"))
                        if bc is not None and ac is not None and diff < best_diff:
                            best, best_diff = c, diff
                    
                    if best:
                        bid = float(best["yes_bid"].get("close", best["yes_bid"].get("close_dollars", 0)))
                        ask = float(best["yes_ask"].get("close", best["yes_ask"].get("close_dollars", 0)))
                        mid = (bid + ask) / 2
                        cts = best.get("end_period_ts", 0)
                        row.update({
                            "yes_bid": f"{bid:.4f}",
                            "yes_ask": f"{ask:.4f}",
                            "yes_mid": f"{mid:.4f}",
                            "candle_ts_utc": datetime.fromtimestamp(cts, tz=timezone.utc).strftime("%Y-%m-%d %H:%M") if cts else "",
                            "hours_from_close": f"{best_diff/3600:.1f}",
                        })
                
                row_buffer.append(row)
        
        # Incremental save every 3 events
        if events % 3 == 0:
            file_exists = output_path.exists()
            with open(output_path, "a", newline="", encoding="utf-8") as f:
                w = csv.DictWriter(f, fieldnames=FIELDS)
                if not file_exists:
                    w.writeheader()
                w.writerows(row_buffer)
            print(f"  [{series_ticker}] {date_str}: event #{events}, saved {len(row_buffer)} rows", flush=True)
            row_buffer = []
        
        cur += timedelta(days=1)
    
    # Final save
    if row_buffer:
        file_exists = output_path.exists()
        with open(output_path, "a", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=FIELDS)
            if not file_exists:
                w.writeheader()
            w.writerows(row_buffer)
    
    # Count
    total = 0
    if output_path.exists():
        with open(output_path, "r", encoding="utf-8") as f:
            total = sum(1 for _ in f) - 1
    
    return total, events, dates_checked


def main():
    print("=" * 60, flush=True)
    print("MULTI-CITY KALSHI WEATHER DATA COLLECTOR", flush=True)
    print("=" * 60, flush=True)
    
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    
    grand_total = 0
    grand_events = 0
    grand_checked = 0
    
    for series_ticker, info in TARGET_SERIES.items():
        print(f"\n--- {series_ticker} ({info['city']}, {info['type']}) ---", flush=True)
        try:
            rows, events, checked = collect_series(series_ticker, info)
            speed = f"{checked/max(events,1):.0f}" if events > 0 else "N/A"
            print(f"  Done: {rows} rows, {events} events (checked {checked} dates)", flush=True)
            grand_total += rows
            grand_events += events
            grand_checked += checked
        except KeyboardInterrupt:
            print(f"\n  Interrupted, saving partial data...", flush=True)
            break
    
    print(f"\n{'=' * 60}", flush=True)
    print(f"ALL DONE: {grand_total} rows across {grand_events} events", flush=True)
    print(f"Output: {OUTPUT_DIR}/", flush=True)


if __name__ == "__main__":
    main()
