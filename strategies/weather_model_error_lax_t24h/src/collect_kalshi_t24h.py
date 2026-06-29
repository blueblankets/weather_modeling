"""
Kalshi LAX Temperature T-24h Price Collector
=============================================
Collects the market-implied probability distribution 24 hours before
market close for every historical KXHIGHLAX event.

Output: CSV with one row per bracket per event day.
"""

import requests, time, csv, sys
from datetime import datetime, timezone, timedelta
from pathlib import Path

BASE_URL = "https://api.elections.kalshi.com/trade-api/v2"
DELAY = 0.15  # seconds between API calls
OUTPUT = Path(__file__).parent.parent / "data" / "raw" / "kalshi_lax_t24h_prices_2026.csv"
MONTHS = ["JAN","FEB","MAR","APR","MAY","JUN","JUL","AUG","SEP","OCT","NOV","DEC"]

def api_get(path, params=None):
    for attempt in range(3):
        try:
            r = requests.get(f"{BASE_URL}{path}", params=params, timeout=30)
            time.sleep(DELAY)
            if r.status_code == 200:
                return r.json()
            if r.status_code == 429:
                time.sleep(2 ** (attempt + 1))
                continue
            if r.status_code in (400, 404):
                return None
        except Exception as e:
            time.sleep(1)
    return None

def make_ticker(dt):
    return f"KXHIGHLAX-{dt.strftime('%y')}{MONTHS[dt.month-1]}{dt.strftime('%d')}"

def iso_to_ts(s):
    if not s: return None
    try: return int(datetime.fromisoformat(s.replace("Z","+00:00")).timestamp())
    except: return None

def get_markets(event_ticker):
    """Try historical then regular endpoint."""
    for prefix in ["/historical", ""]:
        data = api_get(f"{prefix}/markets", {"event_ticker": event_ticker, "limit": 40})
        if data and data.get("markets"):
            return data["markets"], prefix == "/historical"
    return [], True

def get_candle_near(ticker, target_ts, is_hist):
    """Get the candlestick closest to target_ts."""
    prefix = "/historical" if is_hist else "/series/KXHIGHLAX"
    data = api_get(f"{prefix}/markets/{ticker}/candlesticks", {
        "period_interval": 60,
        "start_ts": target_ts - 12*3600,
        "end_ts": target_ts + 12*3600,
    })
    if not data:
        # try other endpoint
        alt = "/series/KXHIGHLAX" if is_hist else "/historical"
        data = api_get(f"{alt}/markets/{ticker}/candlesticks", {
            "period_interval": 60,
            "start_ts": target_ts - 12*3600,
            "end_ts": target_ts + 12*3600,
        })
    if not data or not data.get("candlesticks"):
        return None, None

    best, best_diff = None, float('inf')
    for c in data["candlesticks"]:
        ts = c.get("end_period_ts", 0)
        diff = abs(ts - target_ts)
        bid_d, ask_d = c.get("yes_bid",{}), c.get("yes_ask",{})
        bid_c = bid_d.get("close") if bid_d.get("close") is not None else bid_d.get("close_dollars")
        ask_c = ask_d.get("close") if ask_d.get("close") is not None else ask_d.get("close_dollars")
        if bid_c is not None and ask_c is not None and diff < best_diff:
            best, best_diff = c, diff
    return best, best_diff / 3600 if best else (None, None)

def main():
    print("="*60)
    print("Kalshi LAX Temperature T-24h Price Collector")
    print("="*60)

    # Generate all dates from Feb 1 2025 to today
    start = datetime(2026, 1, 1)
    end = datetime.now()
    dates = []
    cur = start
    while cur <= end:
        dates.append(cur)
        cur += timedelta(days=1)

    print(f"Checking {len(dates)} dates for events...\n")

    rows = []
    t0 = time.time()
    events_found = 0
    events_no_data = 0

    for i, dt in enumerate(dates):
        event_ticker = make_ticker(dt)
        date_str = dt.strftime("%Y-%m-%d")

        # Progress every 30 days
        if i % 30 == 0:
            elapsed = time.time() - t0 if 'rate' not in dir() else time.time() - t0
            rate = events_found / max(elapsed, 1) * 60
            print(f"  Progress: {i}/{len(dates)} dates | {events_found} events | {elapsed/60:.1f}min elapsed")

        # Get bracket markets
        markets, is_hist = get_markets(event_ticker)
        if not markets:
            continue

        events_found += 1

        # Extract actual temp and close_time
        actual_temp = None
        close_ts = None
        for m in markets:
            if m.get("expiration_value"):
                try: actual_temp = float(m["expiration_value"])
                except: pass
            if not close_ts:
                close_ts = iso_to_ts(m.get("close_time"))

        if not close_ts:
            events_no_data += 1
            print(f"    {event_ticker}: no close_time, skipping")
            continue

        target_ts = close_ts - 86400  # T-24h

        # Fetch candles for each bracket
        for market in markets:
            ticker = market.get("ticker", "")
            candle, hours_off = get_candle_near(ticker, target_ts, is_hist)

            row = {
                "event_date": date_str,
                "event_ticker": event_ticker,
                "bracket_ticker": ticker,
                "strike_type": market.get("strike_type", ""),
                "floor_strike": market.get("floor_strike", ""),
                "cap_strike": market.get("cap_strike", ""),
                "actual_temp": actual_temp if actual_temp else "",
                "result": market.get("result", ""),
                "total_volume": market.get("volume_fp", "0"),
            }

            if candle:
                bid = float(candle["yes_bid"].get("close", candle["yes_bid"].get("close_dollars", 0)))
                ask = float(candle["yes_ask"].get("close", candle["yes_ask"].get("close_dollars", 0)))
                mid = (bid + ask) / 2
                price_d = candle.get("price", {}) or {}
                tp = price_d.get("close", price_d.get("close_dollars"))
                cts = candle.get("end_period_ts", 0)

                row.update({
                    "t24h_yes_bid": f"{bid:.4f}",
                    "t24h_yes_ask": f"{ask:.4f}",
                    "t24h_midpoint": f"{mid:.4f}",
                    "t24h_trade_price": f"{float(tp):.4f}" if tp else "",
                    "candle_ts_utc": datetime.fromtimestamp(cts, tz=timezone.utc).strftime("%Y-%m-%d %H:%M") if cts else "",
                    "hours_from_target": f"{hours_off:.1f}" if hours_off is not None else "",
                })
            else:
                row.update({
                    "t24h_yes_bid": "", "t24h_yes_ask": "", "t24h_midpoint": "",
                    "t24h_trade_price": "", "candle_ts_utc": "", "hours_from_target": "",
                })

            rows.append(row)

        sys.stdout.write(f"    {event_ticker}: {len(markets)} brackets, temp={actual_temp}\n")
        sys.stdout.flush()

    # Write CSV
    fields = ["event_date","event_ticker","bracket_ticker","strike_type",
              "floor_strike","cap_strike","t24h_yes_bid","t24h_yes_ask",
              "t24h_midpoint","t24h_trade_price","total_volume",
              "actual_temp","result","candle_ts_utc","hours_from_target"]

    with open(OUTPUT, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)

    # ===== VERIFICATION =====
    print("\n" + "="*60)
    print("VERIFICATION")
    print("="*60)

    total = len(rows)
    if total == 0:
        print("ERROR: No data collected!")
        return

    missing_mid = sum(1 for r in rows if not r["t24h_midpoint"])
    missing_temp = sum(1 for r in rows if not r["actual_temp"])

    print(f"Events found: {events_found}")
    print(f"Total bracket rows: {total}")
    print(f"Missing T-24h midpoint: {missing_mid} ({missing_mid/total*100:.1f}%)")
    print(f"Missing actual temp: {missing_temp} ({missing_temp/total*100:.1f}%)")

    # Check degenerate distributions
    by_event = {}
    for r in rows:
        if r["t24h_midpoint"]:
            et = r["event_ticker"]
            by_event.setdefault(et, []).append(float(r["t24h_midpoint"]))

    degen = 0
    for et, mids in by_event.items():
        if max(mids) > 0.90:
            degen += 1
    print(f"Degenerate events (max bracket > 90%): {degen}/{len(by_event)}")

    # Probability sums
    sums = [sum(m) for m in by_event.values()]
    if sums:
        print(f"Avg probability sum: {sum(sums)/len(sums):.3f} (ideal ~1.0)")
        print(f"Min/Max prob sum: {min(sums):.3f} / {max(sums):.3f}")

    # Show sample
    print("\n--- Sample: First event with data ---")
    first = next((r["event_ticker"] for r in rows if r["t24h_midpoint"]), None)
    if first:
        for r in rows:
            if r["event_ticker"] == first:
                fs = r['floor_strike'] or '--'
                cs = r['cap_strike'] or '--'
                print(f"  {r['strike_type']:>8} {fs:>4}-{cs:>4}  "
                      f"bid={r['t24h_yes_bid']:>6}  ask={r['t24h_yes_ask']:>6}  "
                      f"mid={r['t24h_midpoint']:>6}")

    print(f"\nOutput: {OUTPUT.absolute()}")

if __name__ == "__main__":
    main()


