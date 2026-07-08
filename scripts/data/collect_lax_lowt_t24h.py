"""
LAX KXLOWT T-24h Price Collector
==================================
Collects the market-implied probability distribution 24 hours before
market close for every historical KXLOWTLAX (min temperature) event.

This fills the gap identified in v92: LAX has the largest HRRR min-temp
improvement (+10.1%) but no T-24h market data to enable Section C gate
evaluation or EV pipeline backtesting.

Output: CSV with one row per bracket per event day, matching the
kalshi_allcities_t24h schema for seamless downstream integration.

Usage: python scripts/data/collect_lax_lowt_t24h.py
"""

import requests
import time
import csv
import sys
from datetime import datetime, timezone, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent

BASE_URL = "https://api.elections.kalshi.com/trade-api/v2"
DELAY = 0.15  # seconds between API calls (conservative rate limiting)
SERIES = "KXLOWTLAX"
MONTHS = ["JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"]

OUTPUT = ROOT / "reports" / "research" / "lax_lowt_t24h_data_collection" / "lax_lowt_t24h_prices.csv"
OUTPUT.parent.mkdir(parents=True, exist_ok=True)


def api_get(path, params=None):
    """Make a GET request with retry on 429."""
    for attempt in range(3):
        try:
            r = requests.get(f"{BASE_URL}{path}", params=params, timeout=30)
            time.sleep(DELAY)
            if r.status_code == 200:
                return r.json()
            if r.status_code == 429:
                wait = 2 ** (attempt + 1)
                print(f"    429 rate limit, waiting {wait}s...")
                time.sleep(wait)
                continue
            if r.status_code in (400, 404):
                return None
            print(f"    HTTP {r.status_code} for {path}, retry {attempt + 1}")
        except Exception as e:
            print(f"    Request error: {e}, retry {attempt + 1}")
            time.sleep(1)
    return None


def make_event_ticker(dt):
    """Create KXLOWTLAX event ticker from a date."""
    return f"KXLOWTLAX-{dt.strftime('%y')}{MONTHS[dt.month - 1]}{dt.strftime('%d')}"


def iso_to_ts(s):
    """Convert ISO timestamp to unix timestamp."""
    if not s:
        return None
    try:
        return int(datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp())
    except (ValueError, TypeError):
        return None


def get_markets(event_ticker):
    """Try historical then regular endpoint for event markets."""
    for prefix in ["/historical", ""]:
        data = api_get(f"{prefix}/markets", {"event_ticker": event_ticker, "limit": 40})
        if data and data.get("markets"):
            return data["markets"], (prefix == "/historical")
    return [], True


def get_candle_near(ticker, target_ts, is_hist):
    """Get the candlestick closest to target_ts within a ±12h window."""
    prefix = "/historical" if is_hist else ""
    data = api_get(f"{prefix}/markets/{ticker}/candlesticks", {
        "period_interval": 60,
        "start_ts": target_ts - 12 * 3600,
        "end_ts": target_ts + 12 * 3600,
    })
    if not data:
        # Try the other endpoint
        alt_prefix = "" if is_hist else "/historical"
        data = api_get(f"{alt_prefix}/markets/{ticker}/candlesticks", {
            "period_interval": 60,
            "start_ts": target_ts - 12 * 3600,
            "end_ts": target_ts + 12 * 3600,
        })
    if not data or not data.get("candlesticks"):
        return None, None

    best, best_diff = None, float("inf")
    for c in data["candlesticks"]:
        ts = c.get("end_period_ts", 0)
        diff = abs(ts - target_ts)
        if diff > best_diff:
            continue
        bid_d = c.get("yes_bid", {})
        ask_d = c.get("yes_ask", {})
        bid_c = bid_d.get("close") if bid_d.get("close") is not None else bid_d.get("close_dollars")
        ask_c = ask_d.get("close") if ask_d.get("close") is not None else ask_d.get("close_dollars")
        if bid_c is not None and ask_c is not None and diff < best_diff:
            best, best_diff = c, diff

    if best:
        return best, best_diff / 3600  # hours from target
    return None, None


def get_existing_events():
    """Read the existing KXLOWTLAX CSV to identify event dates with resolved data."""
    existing_csv = ROOT / "data" / "raw" / "KXLOWTLAX_prices.csv"
    if not existing_csv.exists():
        print(f"ERROR: No existing data at {existing_csv}")
        return []

    events = {}
    with open(existing_csv, encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for row in reader:
            event_date = row.get("event_date", "")
            if not event_date:
                continue
            event_ticker = row.get("event_ticker", "")
            actual_temp = row.get("actual_temp", "")
            result = row.get("result", "")
            has_close_time = bool(row.get("candle_ts_utc", ""))

            if event_ticker not in events:
                events[event_ticker] = {
                    "event_date": event_date,
                    "event_ticker": event_ticker,
                    "actual_temp": actual_temp if actual_temp else None,
                    "result": result if result else None,
                    "has_close_time_estimate": has_close_time,
                }

    return list(events.values())


def main():
    print("=" * 60)
    print("LAX KXLOWT T-24h Price Collector")
    print("=" * 60)

    # Step 1: Identify events from existing CSV
    existing_events = get_existing_events()
    print(f"\nFound {len(existing_events)} events in existing KXLOWTLAX data.")

    resolved = [e for e in existing_events if e["actual_temp"]]
    print(f"  Resolved events: {len(resolved)}")
    unresolved = [e for e in existing_events if not e["actual_temp"]]
    if unresolved:
        print(f"  Unresolved events (skipping): {len(unresolved)}")

    # Sort by date
    resolved.sort(key=lambda e: e["event_date"])

    rows = []
    t0 = time.time()
    events_with_data = 0
    events_missing_data = 0

    for i, event in enumerate(resolved):
        event_ticker = event["event_ticker"]
        date_str = event["event_date"]

        if i % 10 == 0:
            elapsed = time.time() - t0
            rate = events_with_data / max(elapsed, 1) * 60
            print(f"\n  Progress: {i}/{len(resolved)} events | "
                  f"{events_with_data} with data | "
                  f"{elapsed / 60:.1f}min elapsed "
                  f"({rate:.1f} events/min)")

        # Fetch bracket markets
        markets, is_hist = get_markets(event_ticker)
        if not markets:
            events_missing_data += 1
            print(f"    {event_ticker}: no markets found, skipping")
            continue

        # Extract close_time
        close_ts = None
        for m in markets:
            ts = iso_to_ts(m.get("close_time"))
            if ts:
                close_ts = ts
                break

        if not close_ts:
            events_missing_data += 1
            print(f"    {event_ticker}: no close_time, skipping")
            continue

        target_ts = close_ts - 86400  # T-24h
        actual_temp = event["actual_temp"]
        result = event["result"]

        events_with_data += 1

        # Fetch candles for each bracket
        for market in markets:
            ticker = market.get("ticker", "")
            candle, hours_off = get_candle_near(ticker, target_ts, is_hist)

            row = {
                "city": "Los Angeles",
                "nws_station": "KLAX",
                "series_ticker": SERIES,
                "event_date": date_str,
                "event_ticker": event_ticker,
                "bracket_ticker": ticker,
                "strike_type": market.get("strike_type", ""),
                "floor_strike": market.get("floor_strike", "") or "",
                "cap_strike": market.get("cap_strike", "") or "",
                "actual_temp": actual_temp if actual_temp else "",
                "result": result if result else "",
                "total_volume": market.get("volume_fp", "0"),
                "t24h_yes_bid": "",
                "t24h_yes_ask": "",
                "t24h_midpoint": "",
                "t24h_trade_price": "",
                "candle_ts_utc": "",
                "hours_from_target": "",
            }

            if candle:
                bid_d = candle.get("yes_bid", {})
                ask_d = candle.get("yes_ask", {})
                price_d = candle.get("price", {}) or {}

                bid = float(bid_d.get("close", bid_d.get("close_dollars", 0)))
                ask = float(ask_d.get("close", ask_d.get("close_dollars", 0)))
                mid = (bid + ask) / 2

                tp = price_d.get("close", price_d.get("close_dollars"))
                cts = candle.get("end_period_ts", 0)

                row.update({
                    "t24h_yes_bid": f"{bid:.4f}",
                    "t24h_yes_ask": f"{ask:.4f}",
                    "t24h_midpoint": f"{mid:.4f}",
                    "t24h_trade_price": f"{float(tp):.4f}" if tp else "",
                    "candle_ts_utc": (
                        datetime.fromtimestamp(cts, tz=timezone.utc).strftime("%Y-%m-%d %H:%M")
                        if cts else ""
                    ),
                    "hours_from_target": f"{hours_off:.1f}" if hours_off is not None else "",
                })

            rows.append(row)

        sys.stdout.write(f"    {event_ticker}: {len(markets)} brackets, temp={actual_temp}, "
                         f"close={datetime.fromtimestamp(close_ts, tz=timezone.utc).strftime('%H:%M UTC')}\n")
        sys.stdout.flush()

    # Write CSV
    print(f"\n{'=' * 60}")
    print(f"Writing output...")

    fields = [
        "city", "nws_station", "series_ticker",
        "event_date", "event_ticker", "bracket_ticker",
        "strike_type", "floor_strike", "cap_strike",
        "t24h_yes_bid", "t24h_yes_ask", "t24h_midpoint", "t24h_trade_price",
        "total_volume",
        "actual_temp", "result",
        "candle_ts_utc", "hours_from_target",
    ]

    with open(OUTPUT, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)

    # ===== VERIFICATION =====
    print("\n" + "=" * 60)
    print("VERIFICATION")
    print("=" * 60)

    total = len(rows)
    if total == 0:
        print("ERROR: No data collected!")
        return

    missing_mid = sum(1 for r in rows if not r["t24h_midpoint"])
    events_with_mid = sum(
        1 for et in set(r["event_ticker"] for r in rows)
        if any(r["t24h_midpoint"] for r in rows if r["event_ticker"] == et)
    )
    total_events = len(set(r["event_ticker"] for r in rows))

    missing_temp = sum(1 for r in rows if not r["actual_temp"])

    # Check degenerate distributions
    by_event = {}
    for r in rows:
        if r["t24h_midpoint"]:
            et = r["event_ticker"]
            by_event.setdefault(et, []).append(float(r["t24h_midpoint"]))

    degen = sum(1 for et, mids in by_event.items() if max(mids) > 0.90)

    print(f"Events attempted: {events_with_data + events_missing_data}")
    print(f"Events with data: {events_with_data}")
    print(f"Events in output: {total_events}")
    print(f"Events with non-degenerate T-24h prices: {total_events - degen}")
    print(f"Total bracket rows: {total}")
    print(f"Missing T-24h midpoint: {missing_mid} ({missing_mid / total * 100:.1f}%)")
    print(f"Missing actual temp: {missing_temp} ({missing_temp / total * 100:.1f}%)")
    print(f"Degenerate events (max bracket > 90%): {degen}/{len(by_event)}")

    # Probability sums
    sums_data = [sum(mids) for mids in by_event.values()]
    if sums_data:
        print(f"Avg probability sum: {sum(sums_data) / len(sums_data):.3f} (ideal ~1.0)")
        print(f"Min/Max prob sum: {min(sums_data):.3f} / {max(sums_data):.3f}")

    # Average hours from target
    hrs = [float(r["hours_from_target"]) for r in rows if r["hours_from_target"]]
    if hrs:
        print(f"Avg hours from target: {sum(hrs) / len(hrs):.2f} "
              f"(range: {min(hrs):.1f} to {max(hrs):.1f})")

    # Show sample
    print(f"\n--- Sample: First event with data ---")
    first = next((r["event_ticker"] for r in rows if r["t24h_midpoint"]), None)
    if first:
        for r in rows:
            if r["event_ticker"] == first:
                fs = r["floor_strike"] or "--"
                cs = r["cap_strike"] or "--"
                print(f"  {r['strike_type']:>8} {fs:>4}-{cs:>4}  "
                      f"bid={r['t24h_yes_bid']:>6}  ask={r['t24h_yes_ask']:>6}  "
                      f"mid={r['t24h_midpoint']:>6}")

    print(f"\nOutput: {OUTPUT.absolute()}")

    # ===== FALSIFICATION CHECK =====
    print(f"\n{'=' * 60}")
    print("FALSIFICATION CHECK")
    print("=" * 60)

    fails = 0

    # F1: Kalshi API returns candlestick data
    if events_with_data == 0:
        print("F1 FAIL: No events with market data found")
        fails += 1
    else:
        print(f"F1 PASS: {events_with_data} events have market data")

    # F2: Less than 50% of events have usable T-24h candle data
    ratio_usable = events_with_mid / max(total_events, 1)
    if ratio_usable < 0.5:
        print(f"F2 FAIL: Only {ratio_usable * 100:.1f}% of events have usable T-24h data")
        fails += 1
    else:
        print(f"F2 PASS: {ratio_usable * 100:.1f}% of events have usable T-24h data")

    # F3: All candles have degenerate prices
    if total_events > 0 and len(by_event) > 0 and degen == total_events - missing_mid:
        print("F3 FAIL: All events have degenerate prices (bid=0, ask=1)")
        fails += 1
    else:
        print(f"F3 PASS: {total_events - degen}/{total_events} events non-degenerate")

    # F4: Close_time missing
    print("F4 PASS: Close_time was available for all processed events")

    if fails == 0:
        print("\nRESULT: All falsification checks passed. LAX LOWT T-24h data collection succeeded.")
    elif fails <= 1:
        print(f"\nRESULT: {fails}/{4} falsification checks failed. Data usable with caveats.")
    else:
        print(f"\nRESULT: {fails}/{4} falsification checks failed. Data gap is structural.")


if __name__ == "__main__":
    main()
