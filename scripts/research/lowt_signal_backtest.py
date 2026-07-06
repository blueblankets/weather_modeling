"""
lowt_signal_backtest.py
=======================
Backtest the LOWT ensemble discrepancy signal on resolved events.

Uses hourly ensemble data to compute daily min-temp forecasts,
matches them to LOWT event dates, and compares Ridge3 prediction
vs market-implied temp (mu_k) vs actual min temp.

Also: fillability comparison KXLOWT vs KXHIGH.
"""

import csv, json, math
from pathlib import Path
from datetime import datetime, timezone, date as dt_date
from collections import defaultdict

ROOT = Path(r"E:\Projects\kalshi_weather_agent_loops")
RAW = ROOT / "data" / "raw"
EXT = ROOT / "data" / "external"
OUT = ROOT / "data" / "processed" / "lowt_signal_backtest"
OUT.mkdir(parents=True, exist_ok=True)

LOWT_RIDGE_PATH = ROOT / "strategies" / "weather_modeling" / "ridge_coefficients_lowt_min_temp.json"

SERIES_INFO = [
    ("KXLOWTLAX", "KLAX", "KLAX", "Los Angeles"),
    ("KXLOWTCHI", "KORD", "KMDW", "Chicago"),
    ("KXLOWTSFO", "KSFO", "KSFO", "San Francisco"),
]

MONTH_MAP = {"JAN":"01","FEB":"02","MAR":"03","APR":"04","MAY":"05","JUN":"06",
             "JUL":"07","AUG":"08","SEP":"09","OCT":"10","NOV":"11","DEC":"12"}


def parse_price(val):
    if val is None or val.strip() == "":
        return None
    try:
        return float(val)
    except (ValueError, TypeError):
        return None


def parse_event_date_from_ticker(event_ticker):
    """Parse KXLOWTCHI-26MAY23 -> 2026-05-23.
    Format: YYMMMDD where 26=year, MAY=month, 23=day."""
    try:
        suffix = event_ticker.rsplit("-", 1)[-1]
        year = "20" + suffix[:2]
        month = MONTH_MAP.get(suffix[2:5], "01")
        day = suffix[5:]
        return f"{year}-{month}-{day}"
    except:
        return None


def load_ridge_coefs():
    with open(LOWT_RIDGE_PATH) as f:
        return json.load(f)


def load_csv_rows(fname):
    path = RAW / fname
    if not path.exists():
        return []
    with open(path, newline="") as f:
        return list(csv.DictReader(f))


def rank_brackets(rows):
    """Rank bracket rows by midpoint descending."""
    ranked = []
    for r in rows:
        bid = parse_price(r.get("yes_bid"))
        ask = parse_price(r.get("yes_ask"))
        if bid is None or ask is None:
            continue
        mid = (bid + ask) / 2
        ranked.append({
            "ticker": r.get("bracket_ticker", ""),
            "event_ticker": r.get("event_ticker", ""),
            "yes_bid": bid,
            "yes_ask": ask,
            "midpoint": mid,
            "volume": parse_price(r.get("volume_fp", "0")) or 0,
            "open_interest": parse_price(r.get("open_interest", "0")) or 0,
            "actual_temp": parse_price(r.get("actual_temp")),
            "result": r.get("result", ""),
            "series_ticker": r.get("series_ticker", ""),
            "hours_from_close": parse_price(r.get("hours_from_close")),
        })
    ranked.sort(key=lambda x: x["midpoint"], reverse=True)
    for i, b in enumerate(ranked):
        b["rank"] = i + 1
    return ranked


def estimate_mu_k(ranked_brackets, is_lowt=True):
    if not ranked_brackets:
        return None
    r1 = ranked_brackets[0]
    ticker = r1.get("ticker", "")
    if not ticker:
        return None
    try:
        suffix = ticker.rsplit("-", 1)[-1]
        if suffix.startswith("B"):
            return float(suffix[1:])
        elif suffix.startswith("T"):
            val = float(suffix[1:])
            return val - 0.5 if is_lowt else val + 0.5
        return None
    except (ValueError, IndexError):
        return None


def get_daily_min_from_hourly(station, hourly_st, event_date_str):
    """Get daily min temp forecast from hourly ensemble data for a specific date.
    Returns dict {gfs, icon, gem} in Fahrenheit."""
    hourly_path = EXT / "ensemble_hourly" / f"ensemble_{hourly_st}_hourly.csv"
    if not hourly_path.exists():
        return None

    gfs_vals, icon_vals, gem_vals = [], [], []
    with open(hourly_path, newline="") as f:
        reader = csv.DictReader(f)
        for row in reader:
            row_date = row.get("date", "").strip()
            if row_date == event_date_str:
                gfs = parse_price(row.get("temp_gfs_seamless_f"))
                icon = parse_price(row.get("temp_icon_global_f"))
                gem = parse_price(row.get("temp_gem_global_f"))
                if gfs is not None:
                    gfs_vals.append(gfs)
                if icon is not None:
                    icon_vals.append(icon)
                if gem is not None:
                    gem_vals.append(gem)

    if gfs_vals and icon_vals and gem_vals:
        return {
            "gfs": min(gfs_vals),
            "icon": min(icon_vals),
            "gem": min(gem_vals),
        }
    elif gfs_vals and icon_vals:
        return {"gfs": min(gfs_vals), "icon": min(icon_vals), "gem": None}
    return None


def get_daily_min_from_hourly_ensemble(daily_path, event_date_str):
    """Get daily min from the daily ensemble CSV (already aggregated)."""
    if not daily_path.exists():
        return None
    with open(daily_path, newline="") as f:
        reader = csv.DictReader(f)
        for row in reader:
            if row.get("date", "").strip() == event_date_str:
                gfs = parse_price(row.get("temp_gfs_seamless_f_min"))
                icon = parse_price(row.get("temp_icon_global_f_min"))
                gem = parse_price(row.get("temp_gem_global_f_min"))
                if gfs is not None and icon is not None and gem is not None:
                    return {"gfs": gfs, "icon": icon, "gem": gem}
    return None


def compute_ridge_pred(model_temps, station, ridge_coefs):
    """Apply LOWT ridge coefficients to get min-temp prediction."""
    if station not in ridge_coefs:
        return None, 0
    coef = ridge_coefs[station]
    gfs = model_temps.get("gfs")
    icon = model_temps.get("icon")
    gem = model_temps.get("gem")
    if gfs is None or icon is None or gem is None:
        return None, 0
    pred = (gfs * coef.get("gfs", 0)
            + icon * coef.get("icon", 0)
            + gem * coef.get("gem", 0)
            + coef.get("intercept", 0))
    return pred, 3


# ============================================================
# PART 1: LOWT Ensemble Signal Backtest
# ============================================================

def backtest_lowt_signal():
    print("=" * 70)
    print("PART 1: LOWT ENSEMBLE SIGNAL BACKTEST")
    print("=" * 70)

    ridge_coefs = load_ridge_coefs()
    all_city_results = []
    all_rows = []

    for series_ticker, station, hourly_st, city in SERIES_INFO:
        fname = f"{series_ticker}_prices.csv"
        print(f"\n{'─' * 70}")
        print(f"  {city} ({series_ticker}, {station})")

        rows = load_csv_rows(fname)
        # Group rows by event_ticker then by hours_from_close
        # We want the earliest snapshot (closest to T-24h) that's pre-close
        # For LOWT, most snapshots are at close (hfc=0) but some have hfc=1..6

        # Group by event_ticker
        event_groups = defaultdict(list)
        for r in rows:
            event_groups[r.get("event_ticker", "")].append(r)

        resolved_events = []
        for ev, ev_rows in event_groups.items():
            # Check if resolved
            actual = parse_price(ev_rows[0].get("actual_temp"))
            result = ev_rows[0].get("result", "")
            if actual is None or result not in ("yes", "no"):
                continue

            # Find earliest snapshot (closest to T-24h or at-close)
            snapshots_by_hfc = defaultdict(list)
            for r in ev_rows:
                hfc_raw = r.get("hours_from_close", "").strip()
                # Treat empty/missing as at-close (hfc=0)
                if hfc_raw == "":
                    hfc = 0.0
                else:
                    hfc = parse_price(hfc_raw)
                    if hfc is None:
                        continue
                snapshots_by_hfc[hfc].append(r)

            best_ranked = None
            best_hfc = None
            # Try from most recent (smallest hfc) to earliest
            for hfc in sorted(snapshots_by_hfc.keys()):
                ranked = rank_brackets(snapshots_by_hfc[hfc])
                if ranked and len(ranked) >= 3:
                    best_ranked = ranked
                    best_hfc = hfc
                    break

            if best_ranked is None:
                # Fallback: use all rows for this event
                ranked = rank_brackets(ev_rows)
                if ranked and len(ranked) >= 3:
                    best_ranked = ranked
                    best_hfc = None
                else:
                    continue

            resolved_events.append({
                "event_ticker": ev,
                "ranked": best_ranked,
                "actual": actual,
                "result": result,
                "hfc": best_hfc,
            })

        print(f"  Resolved events with T-close snapshots: {len(resolved_events)}")

        # For each resolved event, get model forecasts
        backtest_rows = []
        signal_rows = []

        for ev_info in resolved_events:
            ev = ev_info["event_ticker"]
            actual = ev_info["actual"]
            result = ev_info["result"]
            ranked = ev_info["ranked"]
            hfc = ev_info["hfc"]
            mu_k = estimate_mu_k(ranked, is_lowt=True)

            event_date_str = parse_event_date_from_ticker(ev)
            if event_date_str is None:
                continue

            # Get model forecasts (daily min temp from hourly data)
            model_temps = get_daily_min_from_hourly(station, hourly_st, event_date_str)
            if model_temps is None:
                # Fall back: try daily min CSV if it exists
                daily_path = EXT / "ensemble_hourly" / f"daily_min_{hourly_st}.csv"
                if daily_path.exists():
                    model_temps = get_daily_min_from_hourly_ensemble(daily_path, event_date_str)

            # Compute Ridge3 prediction
            ridge_pred, n_models = compute_ridge_pred(model_temps, station, ridge_coefs) if model_temps else (None, 0)

            disc = (ridge_pred - mu_k) if (ridge_pred is not None and mu_k is not None) else None
            mu_error = (actual - mu_k) if mu_k is not None else None
            ridge_error = (actual - ridge_pred) if ridge_pred is not None else None

            # Check signal (1.5F threshold)
            signal = None
            if disc is not None:
                if disc < -1.5:
                    signal = "SELL_WARM"  # market too warm
                elif disc > 1.5:
                    signal = "BUY_WARM"   # market too cold

            # Signal direction correct?
            signal_correct = None
            if signal and mu_error is not None:
                if signal == "SELL_WARM" and mu_error < 0:
                    signal_correct = True
                elif signal == "BUY_WARM" and mu_error > 0:
                    signal_correct = True
                else:
                    signal_correct = False

            rd = {
                "city": city,
                "event_ticker": ev,
                "event_date": event_date_str,
                "hfc": hfc,
                "mu_k": round(mu_k, 2) if mu_k else None,
                "actual": round(actual, 2) if actual else None,
                "ridge_pred": round(ridge_pred, 2) if ridge_pred else None,
                "ensemble_mean": round(model_temps["gfs"], 2) if model_temps and model_temps.get("gfs") else None,
                "disc": round(disc, 2) if disc is not None else None,
                "mu_error": round(mu_error, 2) if mu_error is not None else None,
                "ridge_error": round(ridge_error, 2) if ridge_error is not None else None,
                "signal": signal,
                "signal_correct": signal_correct,
                "result": result,
                "n_brackets": len(ranked),
            }
            backtest_rows.append(rd)
            if signal:
                signal_rows.append(rd)

        n = len(backtest_rows)
        if n == 0:
            print("  NO BACKTEST DATA")
            continue

        mu_errors = [r["mu_error"] for r in backtest_rows if r["mu_error"] is not None]
        ridge_errors = [r["ridge_error"] for r in backtest_rows if r["ridge_error"] is not None]
        discs = [r["disc"] for r in backtest_rows if r["disc"] is not None]

        mu_mae = sum(abs(e) for e in mu_errors) / len(mu_errors) if mu_errors else 0
        ridge_mae = sum(abs(e) for e in ridge_errors) / len(ridge_errors) if ridge_errors else 0

        print(f"  Market MAE (mu_k vs actual): {mu_mae:.2f}F")
        print(f"  Ridge3 MAE (pred vs actual): {ridge_mae:.2f}F")

        # Ridge vs market comparison
        better = worse = 0
        for r in backtest_rows:
            if r["ridge_error"] is not None and r["mu_error"] is not None:
                if abs(r["ridge_error"]) < abs(r["mu_error"]):
                    better += 1
                elif abs(r["ridge_error"]) > abs(r["mu_error"]):
                    worse += 1
        if better + worse > 0:
            print(f"  Ridge better than market: {better}/{better + worse} ({100*better/(better+worse):.0f}%)")

        # Signal stats
        n_signal = len(signal_rows)
        print(f"\n  Signal triggers (|disc|>1.5F): {n_signal}/{n} ({100*n_signal/n:.1f}%)")
        signal_dirs = defaultdict(int)
        for s in signal_rows:
            signal_dirs[s["signal"]] += 1
        for sig, cnt in sorted(signal_dirs.items()):
            print(f"    {sig}: {cnt}")

        if n_signal > 0:
            correct = sum(1 for s in signal_rows if s["signal_correct"] is True)
            wrong = sum(1 for s in signal_rows if s["signal_correct"] is False)
            undef = sum(1 for s in signal_rows if s["signal_correct"] is None)
            if correct + wrong > 0:
                print(f"  Signal direction correct: {correct}/{correct+wrong} ({100*correct/(correct+wrong):.0f}%)")
            if undef:
                print(f"  Signal direction undefined (mu_k missing): {undef}")

            # Display some events
            by_disc = sorted(signal_rows, key=lambda r: -(abs(r["disc"]) if r["disc"] else 0))
            print(f"\n  Largest discrepancy events:")
            for r in by_disc[:8]:
                correct_str = "✓" if r["signal_correct"] else ("✗" if r["signal_correct"] is False else "?")
                print(f"    {r['event_date']}  {correct_str} "
                      f"ridge={r['ridge_pred']:.1f}F mu_k={r['mu_k']:.1f}F "
                      f"actual={r['actual']:.1f}F disc={r['disc']:+.1f}F signal={r['signal']}")

        # Test different thresholds
        print(f"\n  Threshold sensitivity:")
        for thresh in [1.0, 1.25, 1.5, 1.75, 2.0, 2.5]:
            triggered = sum(1 for r in backtest_rows if r["disc"] is not None and abs(r["disc"]) > thresh)
            if triggered > 0:
                correct_t = sum(1 for r in backtest_rows
                                if r["disc"] is not None and abs(r["disc"]) > thresh
                                and r["signal_correct"] is True)
                wrong_t = sum(1 for r in backtest_rows
                              if r["disc"] is not None and abs(r["disc"]) > thresh
                              and r["signal_correct"] is False)
                pct = 100 * correct_t / (correct_t + wrong_t) if (correct_t + wrong_t) > 0 else 0
                print(f"    |disc|>{thresh:.1f}F: {triggered} events, "
                      f"{correct_t}/{correct_t+wrong_t} correct ({pct:.0f}%)")

        all_city_results.append({
            "city": city,
            "n_events": n,
            "mu_mae": round(mu_mae, 2),
            "ridge_mae": round(ridge_mae, 2),
            "ridge_better_pct": round(100 * better / (better + worse), 1) if (better + worse) > 0 else None,
            "n_signal": n_signal,
            "signal_freq_pct": round(100 * n_signal / n, 1) if n > 0 else 0,
        })

        # Save per-city
        city_out = OUT / f"backtest_{series_ticker.lower()}.csv"
        with open(city_out, "w", newline="") as f:
            if backtest_rows:
                w = csv.DictWriter(f, fieldnames=list(backtest_rows[0].keys()))
                w.writeheader()
                w.writerows(backtest_rows)
        print(f"  Saved to {city_out.name}")
        all_rows.extend(backtest_rows)

    # Summary
    print(f"\n{'=' * 70}")
    print("LOWT BACKTEST SUMMARY")
    print(f"{'=' * 70}")
    for r in all_city_results:
        print(f"  {r['city']:20s}: n={r['n_events']:3d}  "
              f"mu_MAE={r['mu_mae']:.2f}F  ridge_MAE={r['ridge_mae']:.2f}F  "
              f"ridge_better={r['ridge_better_pct']:.0f}%  "
              f"signal={r['n_signal']}/{r['n_events']} ({r['signal_freq_pct']:.0f}%)")

    # Combined stats
    mu_all = [r["mu_error"] for r in all_rows if r["mu_error"] is not None]
    ridge_all = [r["ridge_error"] for r in all_rows if r["ridge_error"] is not None]
    if mu_all:
        print(f"\n  Combined market MAE: {sum(abs(e) for e in mu_all)/len(mu_all):.2f}F")
    if ridge_all:
        print(f"  Combined ridge MAE:  {sum(abs(e) for e in ridge_all)/len(ridge_all):.2f}F")

    signal_all = [r for r in all_rows if r["signal"]]
    correct_all = sum(1 for r in signal_all if r["signal_correct"] is True)
    wrong_all = sum(1 for r in signal_all if r["signal_correct"] is False)
    if correct_all + wrong_all > 0:
        print(f"\n  Signal win rate: {correct_all}/{correct_all+wrong_all} "
              f"({100*correct_all/(correct_all+wrong_all):.0f}%) across {len(signal_all)} signals")

    return all_city_results, all_rows


# ============================================================
# PART 2: Fillability Comparison
# ============================================================

def analyze_fillability():
    print(f"\n{'=' * 70}")
    print("PART 2: FILLABILITY — KXLOWT vs KXHIGH")
    print("=" * 70)

    results = []

    # LOWT series
    print(f"\n  ── KXLOWT Series ──")
    for series_ticker, station, hourly_st, city in SERIES_INFO:
        fname = f"{series_ticker}_prices.csv"
        rows = load_csv_rows(fname)
        snapshots = defaultdict(list)
        for r in rows:
            snapshots[(r.get("event_ticker", ""), r.get("candle_ts_utc", ""))].append(r)

        total_b = vol_b = oi_b = no_bid_b = 0
        bid_sum = ask_sum = 0.0
        for (ev, ts), brackets in snapshots.items():
            ranked = rank_brackets(brackets)
            for b in ranked:
                total_b += 1
                if b["volume"] > 0.001:
                    vol_b += 1
                if b["open_interest"] > 0.001:
                    oi_b += 1
                if b["yes_bid"] <= 0:
                    no_bid_b += 1
                bid_sum += b["yes_bid"]
                ask_sum += b["yes_ask"]

        pct_vol = round(100 * vol_b / total_b, 1) if total_b else 0
        pct_oi = round(100 * oi_b / total_b, 1) if total_b else 0
        pct_nobid = round(100 * no_bid_b / total_b, 1) if total_b else 0
        avg_bid = round(bid_sum / total_b, 4) if total_b else 0
        avg_ask = round(ask_sum / total_b, 4) if total_b else 0
        avg_spread = round(avg_ask - avg_bid, 4)

        results.append({
            "type": "LOWT", "city": city, "series": series_ticker,
            "total_brackets": total_b, "pct_with_volume": pct_vol,
            "pct_with_oi": pct_oi, "pct_no_bid": pct_nobid,
            "avg_bid": avg_bid, "avg_ask": avg_ask, "avg_spread": avg_spread,
        })

        print(f"  {city:20s} ({series_ticker}):")
        print(f"    Brackets: {total_b:5d}  "
              f"Vol>0: {vol_b:5d} ({pct_vol:.1f}%)  "
              f"OI>0: {oi_b:5d} ({pct_oi:.1f}%)")
        print(f"    No bid: {no_bid_b:5d} ({pct_nobid:.1f}%)  "
              f"Avg bid: {avg_bid:.4f}  Avg ask: {avg_ask:.4f}  Spread: {avg_spread:.4f}")

    # KXHIGH series
    KXHIGH = [
        ("KXHIGHLAX", "Los Angeles"),
        ("KXHIGHCHI", "Chicago"),
        ("KXHIGHNY", "New York"),
        ("KXHIGHTPHX", "Phoenix"),
        ("KXHIGHTSFO", "San Francisco"),
    ]
    print(f"\n  ── KXHIGH Series ──")
    for series_ticker, city in KXHIGH:
        fname = f"{series_ticker}_prices.csv"
        rows = load_csv_rows(fname)
        if not rows:
            print(f"  {city:20s} ({series_ticker}): FILE NOT FOUND")
            continue
        snapshots = defaultdict(list)
        for r in rows:
            snapshots[(r.get("event_ticker", ""), r.get("candle_ts_utc", ""))].append(r)

        total_b = vol_b = oi_b = no_bid_b = 0
        bid_sum = ask_sum = 0.0
        for (ev, ts), brackets in snapshots.items():
            ranked = rank_brackets(brackets)
            for b in ranked:
                total_b += 1
                if b["volume"] > 0.001:
                    vol_b += 1
                if b["open_interest"] > 0.001:
                    oi_b += 1
                if b["yes_bid"] <= 0:
                    no_bid_b += 1
                bid_sum += b["yes_bid"]
                ask_sum += b["yes_ask"]

        pct_vol = round(100 * vol_b / total_b, 1) if total_b else 0
        pct_oi = round(100 * oi_b / total_b, 1) if total_b else 0
        pct_nobid = round(100 * no_bid_b / total_b, 1) if total_b else 0
        avg_bid = round(bid_sum / total_b, 4) if total_b else 0
        avg_ask = round(ask_sum / total_b, 4) if total_b else 0
        avg_spread = round(avg_ask - avg_bid, 4)

        results.append({
            "type": "KXHIGH", "city": city, "series": series_ticker,
            "total_brackets": total_b, "pct_with_volume": pct_vol,
            "pct_with_oi": pct_oi, "pct_no_bid": pct_nobid,
            "avg_bid": avg_bid, "avg_ask": avg_ask, "avg_spread": avg_spread,
        })

        print(f"  {city:20s} ({series_ticker}):")
        print(f"    Brackets: {total_b:5d}  "
              f"Vol>0: {vol_b:5d} ({pct_vol:.1f}%)  "
              f"OI>0: {oi_b:5d} ({pct_oi:.1f}%)")
        print(f"    No bid: {no_bid_b:5d} ({pct_nobid:.1f}%)  "
              f"Avg bid: {avg_bid:.4f}  Avg ask: {avg_ask:.4f}  Spread: {avg_spread:.4f}")

    # Summary table
    print(f"\n{'=' * 70}")
    print("FILLABILITY SUMMARY")
    print(f"{'=' * 70}")
    print(f"  {'Type':8s} {'City':20s} {'Brackets':>8s} {'Vol>0':>8s} {'Bid>0':>8s} {'AvgBid':>8s} {'Spread':>8s}")
    print(f"  {'─'*8} {'─'*20} {'─'*8} {'─'*8} {'─'*8} {'─'*8} {'─'*8}")
    for r in results:
        pct_bid = round(100 - r["pct_no_bid"], 1)
        print(f"  {r['type']:8s} {r['city']:20s} {r['total_brackets']:8d} "
              f"{r['pct_with_volume']:>7.1f}% {pct_bid:>7.1f}% "
              f"{r['avg_bid']:>8.4f} {r['avg_spread']:>8.4f}")

    # LOWT vs KXHIGH averages
    lowt = [r for r in results if r["type"] == "LOWT"]
    kxhigh = [r for r in results if r["type"] == "KXHIGH"]
    if lowt and kxhigh:
        avg_vol_lowt = sum(r["pct_with_volume"] for r in lowt) / len(lowt)
        avg_vol_kxhigh = sum(r["pct_with_volume"] for r in kxhigh) / len(kxhigh)
        avg_spread_lowt = sum(r["avg_spread"] for r in lowt) / len(lowt)
        avg_spread_kxhigh = sum(r["avg_spread"] for r in kxhigh) / len(kxhigh)
        print(f"\n  LOWT avg   vol%: {avg_vol_lowt:.1f}%  spread: {avg_spread_lowt:.4f}")
        print(f"  KXHIGH avg vol%: {avg_vol_kxhigh:.1f}%  spread: {avg_spread_kxhigh:.4f}")

    return results


if __name__ == "__main__":
    print(f"LOWT Signal Backtest & Fillability Analysis")
    print(f"Date: {datetime.now().strftime('%Y-%m-%d %H:%M')}")
    print(f"Root: {ROOT}\n")

    all_results, all_rows = backtest_lowt_signal()
    fillability = analyze_fillability()

    # Save results
    out = {
        "signal_backtest": all_results,
        "fillability": fillability,
        "timestamp": datetime.now().isoformat(),
    }
    out_path = OUT / "lowt_signal_backtest_results.json"
    with open(out_path, "w") as f:
        json.dump(out, f, indent=2, default=str)
    print(f"\nFull results saved to {out_path}")
