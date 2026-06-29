"""Collect Kalshi data - market level only (no candlesticks). Fast and reliable."""
import requests, csv, time, sys
from datetime import datetime, timezone, timedelta
from pathlib import Path

BASE_URL = "https://api.elections.kalshi.com/trade-api/v2"
OUTPUT = Path("data/raw")
OUTPUT.mkdir(parents=True, exist_ok=True)
MONTHS = ["JAN","FEB","MAR","APR","MAY","JUN","JUL","AUG","SEP","OCT","NOV","DEC"]
DELAY = 0.5

FIELDS = [
    "event_date","series_ticker","event_ticker","bracket_ticker",
    "strike_type","floor_strike","cap_strike",
    "yes_bid","yes_ask","yes_mid","no_bid","no_ask",
    "actual_temp","result","close_time",
    "open_interest","volume_fp",
]

def make_ticker(series, dt):
    return f"{series}-{dt.strftime('%y')}{MONTHS[dt.month-1]}{dt.strftime('%d')}"

def api_get(path, params=None):
    for attempt in range(5):
        try:
            r = requests.get(f"{BASE_URL}{path}", params=params, timeout=30)
            time.sleep(DELAY)
            if r.status_code == 200: return r.json()
            if r.status_code == 429:
                wait = 3 * (attempt + 1)
                time.sleep(wait)
                continue
            if r.status_code in (400, 404, 500): return None
        except:
            time.sleep(2)
    return None

SERIES_LIST = [
    "KXHIGHLAX", "KXLOWTLAX",
    "KXHIGHNY", "KXLOWTNYC",
    "KXHIGHCHI", "KXLOWTCHI",
    "KXHIGHTSFO", "KXLOWTSFO",
    "KXHIGHTPHX", "KXLOWTPHX",
    "KXHIGHTDC", "KXLOWTDC",
]

start = datetime(2025, 2, 1)
end = datetime.now()

for series in SERIES_LIST:
    output_path = OUTPUT / f"{series}_prices.csv"
    existing = set()
    if output_path.exists():
        with open(output_path, "r", encoding="utf-8") as f:
            reader = csv.DictReader(f)
            for row in reader:
                if row.get("event_date"):
                    existing.add(row["event_date"])
        print(f"{series}: {len(existing)} dates already collected", flush=True)
    
    total_rows = 0
    events = 0
    cur = start
    
    while cur <= end:
        date_str = cur.strftime("%Y-%m-%d")
        if date_str in existing:
            cur += timedelta(days=1)
            continue
        
        ticker = make_ticker(series, cur)
        
        markets_data = api_get("/markets", {"event_ticker": ticker, "limit": 50})
        if not markets_data or not markets_data.get("markets"):
            cur += timedelta(days=1)
            continue
        
        events += 1
        actual_temp = None
        close_time_str = ""
        for m in markets_data["markets"]:
            if m.get("expiration_value"):
                try: actual_temp = float(m["expiration_value"])
                except: pass
            if not close_time_str:
                close_time_str = m.get("close_time", "")
        
        rows = []
        for m in markets_data["markets"]:
            bid_d = m.get("yes_bid_dollars")
            ask_d = m.get("yes_ask_dollars")
            no_bid = m.get("no_bid_dollars")
            no_ask = m.get("no_ask_dollars")
            
            mid = (float(bid_d) + float(ask_d)) / 2 if bid_d is not None and ask_d is not None else ""
            
            rows.append({
                "event_date": date_str,
                "series_ticker": series,
                "event_ticker": ticker,
                "bracket_ticker": m.get("ticker", ""),
                "strike_type": m.get("strike_type", ""),
                "floor_strike": str(m.get("floor_strike", "") or ""),
                "cap_strike": str(m.get("cap_strike", "") or ""),
                "yes_bid": f"{bid_d:.4f}" if bid_d is not None else "",
                "yes_ask": f"{ask_d:.4f}" if ask_d is not None else "",
                "yes_mid": f"{mid:.4f}" if mid != "" else "",
                "no_bid": f"{no_bid:.4f}" if no_bid is not None else "",
                "no_ask": f"{no_ask:.4f}" if no_ask is not None else "",
                "actual_temp": str(actual_temp) if actual_temp else "",
                "result": m.get("result", ""),
                "close_time": close_time_str,
                "open_interest": str(m.get("open_interest_fp", "")),
                "volume_fp": str(m.get("volume_fp", "")),
            })
        
        total_rows += len(rows)
        
        file_exists = output_path.exists()
        with open(output_path, "a", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=FIELDS)
            if not file_exists: w.writeheader()
            w.writerows(rows)
        
        if events % 5 == 0:
            print(f"  {series} {date_str}: event #{events}, {len(rows)} brackets (total {total_rows} rows)", flush=True)
        
        cur += timedelta(days=1)
    
    print(f"  {series} DONE: {events} events, {total_rows} rows", flush=True)
