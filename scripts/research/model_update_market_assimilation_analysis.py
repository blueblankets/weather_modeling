"""
model_update_market_assimilation_analysis.py (v4 — optimized date-grouped)
==============================================================

Optimization: group data by event_date, iterate per-date, extract windows with
sorted masks. Much faster than per-event boolean masks on the full DataFrame.

Usage:
  .venv/Scripts/python.exe scripts/research/model_update_market_assimilation_analysis.py --cities KLAX

Output:
  reports/research/forecast_assimilation_timing/model_update_analysis_report.md
"""

import sys
import warnings
from pathlib import Path
from datetime import datetime, timezone
from collections import defaultdict

import pandas as pd
import numpy as np

warnings.filterwarnings("ignore")

ROOT = Path(__file__).resolve().parent.parent.parent
DATA_DIR = ROOT / "data" / "processed" / "merged_1min"
REPORT_DIR = ROOT / "reports" / "research" / "forecast_assimilation_timing"
OUT_DIR = REPORT_DIR / "data"
OUT_DIR.mkdir(parents=True, exist_ok=True)

LOOKAHEAD_WINDOWS = [5, 15, 30, 60]
MODEL_TEMP_COLS = ["temp_gfs_seamless_f", "temp_icon_global_f", "temp_gem_global_f"]

ALL_CITIES = {
    "KLAX": "KXHIGHLAX_merged.csv", "KNYC": "KXHIGHNY_merged.csv",
    "KATL": "KXHIGHTATL_merged.csv", "KBOS": "KXHIGHTBOS_merged.csv",
    "KMIA": "KXHIGHMIA_merged.csv", "KHOU": "KXHIGHTHOU_merged.csv",
    "KDCA": "KXHIGHTDC_merged.csv", "KPHX": "KXHIGHTPHX_merged.csv",
    "KSFO": "KXHIGHTSFO_merged.csv", "KSEA": "KXHIGHTSEA_merged.csv",
}
DEFAULT_CITIES = ["KLAX", "KNYC", "KATL"]


def load_data(csv_path):
    """Load merged CSV with all needed columns."""
    cols = [
        "event_date", "datetime", "bracket_ticker",
        "yes_bid_close", "yes_ask_close",
    ] + MODEL_TEMP_COLS
    df = pd.read_csv(csv_path, usecols=cols, low_memory=False)
    df["datetime"] = pd.to_datetime(df["datetime"])
    df["event_date"] = df["event_date"].astype(str)
    return df


def detect_events(df):
    """
    Find model temperature change events from deduplicated city-minute data.
    Returns dict: event_date -> list of {event_time, model, old_temp, new_temp, abs_delta}
    """
    uniq = df[["event_date", "datetime"] + MODEL_TEMP_COLS].drop_duplicates()
    uniq = uniq.sort_values("datetime").reset_index(drop=True)

    events_by_date = defaultdict(list)
    for col in MODEL_TEMP_COLS:
        vals = uniq[col].values
        diffs = np.abs(np.diff(vals, prepend=np.nan))
        change_idx = np.where(~np.isnan(vals) & (diffs >= 0.1))[0]
        for idx in change_idx:
            if idx > 0 and idx < len(uniq):
                ed = uniq.iloc[idx]["event_date"]
                events_by_date[ed].append({
                    "event_time": uniq.iloc[idx]["datetime"],
                    "model": col,
                    "old_temp": float(vals[idx - 1]),
                    "new_temp": float(vals[idx]),
                    "abs_delta": float(abs(vals[idx] - vals[idx - 1])),
                })
    return events_by_date, uniq


def extract_windows(df, events_by_date):
    """Extract 70-min windows around each event, grouped by date."""
    date_groups = dict(list(df.groupby("event_date")))
    all_rows = []

    for date, date_events in events_by_date.items():
        grp = date_groups.get(date)
        if grp is None or len(grp) == 0:
            continue
        grp = grp.sort_values("datetime")

        for evt in date_events:
            et = evt["event_time"]
            w_start = et - pd.Timedelta(minutes=5)
            w_end = et + pd.Timedelta(minutes=65)
            mask = (grp["datetime"] >= w_start) & (grp["datetime"] <= w_end)
            sub = grp[mask].copy()
            if len(sub) > 0:
                sub["event_time"] = et
                sub["model"] = evt["model"]
                sub["abs_delta"] = evt["abs_delta"]
                all_rows.append(sub)

    if all_rows:
        return pd.concat(all_rows, ignore_index=True)
    return pd.DataFrame()


def measure_price_changes(windows_df):
    """Measure midpoint changes for each (event_time, bracket) across lookahead windows."""
    records = []
    for (evt_time, bracket), bdf in windows_df.groupby(["event_time", "bracket_ticker"]):
        bdf = bdf.sort_values("datetime")
        baseline = bdf.iloc[0]
        model = baseline.get("model", "")
        abs_delta = baseline.get("abs_delta", 0)
        event_date = baseline.get("event_date", "")

        for la_min in LOOKAHEAD_WINDOWS:
            target_time = evt_time + pd.Timedelta(minutes=la_min)
            target_rows = bdf[bdf["datetime"] <= target_time]
            if len(target_rows) < 2:
                continue
            target = target_rows.iloc[-1]
            bid_b, ask_b = baseline["yes_bid_close"], baseline["yes_ask_close"]
            bid_t, ask_t = target["yes_bid_close"], target["yes_ask_close"]
            if any(pd.isna(x) for x in [bid_b, ask_b, bid_t, ask_t]):
                continue

            base_mid = (bid_b + ask_b) / 2
            target_mid = (bid_t + ask_t) / 2

            records.append({
                "event_date": event_date,
                "event_time": evt_time,
                "bracket": bracket,
                "model": model,
                "abs_delta": abs_delta,
                "lookahead_min": la_min,
                "midpoint_change": target_mid - base_mid,
                "spread_baseline": ask_b - bid_b,
            })

    return pd.DataFrame(records)


def build_null_distribution(windows_df, events_by_date, n_per_day=30):
    """Build null distribution from per-day random windows far from any event."""
    nulls = []
    date_groups = dict(list(windows_df.groupby("event_date")))

    for date, date_events in events_by_date.items():
        grp = date_groups.get(date)
        if grp is None or len(grp) == 0:
            continue

        evt_times = {e["event_time"] for e in date_events}
        all_times = sorted(grp["datetime"].unique())

        if len(all_times) < 20:
            continue

        for _ in range(n_per_day):
            for attempt in range(30):
                null_ts = np.random.choice(all_times)
                too_close = any(abs((null_ts - et).total_seconds()) < 1800 for et in evt_times)
                if not too_close:
                    break
            if too_close:
                continue

            for bracket, bdf in grp[grp["datetime"] >= null_ts - pd.Timedelta(minutes=1)].groupby("bracket_ticker"):
                bdf = bdf.sort_values("datetime")
                if len(bdf) < 2:
                    continue
                baseline = bdf.iloc[0]
                for la_min in LOOKAHEAD_WINDOWS:
                    target_time = null_ts + pd.Timedelta(minutes=la_min)
                    target_rows = bdf[bdf["datetime"] <= target_time]
                    if len(target_rows) < 2:
                        continue
                    target = target_rows.iloc[-1]
                    bid_b, ask_b = baseline["yes_bid_close"], baseline["yes_ask_close"]
                    bid_t, ask_t = target["yes_bid_close"], target["yes_ask_close"]
                    if any(pd.isna(x) for x in [bid_b, ask_b, bid_t, ask_t]):
                        continue
                    nulls.append({
                        "null_time": null_ts,
                        "lookahead_min": la_min,
                        "midpoint_change": (bid_t + ask_t) / 2 - (bid_b + ask_b) / 2,
                    })
    return pd.DataFrame(nulls)


def statistical_tests(changes_df, null_df):
    """Compare event vs null distributions."""
    from scipy.stats import ks_2samp, mannwhitneyu

    results = {}
    for la_min in LOOKAHEAD_WINDOWS:
        evt = changes_df[changes_df["lookahead_min"] == la_min]["midpoint_change"].dropna().values
        nul = null_df[null_df["lookahead_min"] == la_min]["midpoint_change"].dropna().values

        if len(evt) < 10 or len(nul) < 100:
            results[la_min] = {"n_events": len(evt), "n_null": len(nul), "note": "insufficient data"}
            continue

        ks_stat, ks_p = ks_2samp(evt, nul)
        _, mw_p = mannwhitneyu(np.abs(evt), np.abs(nul), alternative="greater")

        n_boot = 1000
        diffs = [np.mean(np.abs(np.random.choice(evt, len(evt), replace=True))) -
                 np.mean(np.abs(np.random.choice(nul, len(nul), replace=True))) for _ in range(n_boot)]
        ci_low, ci_high = np.percentile(diffs, [2.5, 97.5])

        results[la_min] = {
            "n_events": len(evt), "n_null": len(nul),
            "event_mean_abs": float(np.mean(np.abs(evt))),
            "null_mean_abs": float(np.mean(np.abs(nul))),
            "event_median_abs": float(np.median(np.abs(evt))),
            "null_median_abs": float(np.median(np.abs(nul))),
            "ks_p": float(ks_p), "mw_p": float(mw_p),
            "boot_ci_low": float(ci_low), "boot_ci_high": float(ci_high),
            "significant_ks": bool(ks_p < 0.05),
            "significant_mw": bool(mw_p < 0.05),
            "significant_boot": bool(ci_low > 0),
        }
    return results


def generate_report(city_results):
    lines = [
        "# Model Update Market Assimilation Analysis (Phase 3)",
        "",
        f"**Date**: {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}",
        "**Mode**: New Direction",
        "",
        "## Hypothesis",
        "",
        "When a weather model (GFS, ICON, GEM) temperature forecast changes in the",
        "merged 1-minute KXHIGH data, Kalshi market prices should show a statistically",
        "significant change within 60 minutes, compared to random windows.",
        "",
        "## Summary",
        "",
        "| City | Updates | Bracket-events | 60m event | 60m null | Boot CI | KS | MW | Boot sig |",
        "|------|---------|----------------|-----------|----------|---------|----|----|----------|",
    ]
    for city in sorted(city_results):
        r = city_results[city]
        t60 = r.get("tests", {}).get(60, {})
        if t60 and not t60.get("note"):
            ci = f"[{t60['boot_ci_low']:.4f}, {t60['boot_ci_high']:.4f}]"
            lines.append(
                f"| {city} | {r.get('n_updates', 0)} | {r.get('n_obs', 0)} | "
                f"${t60['event_mean_abs']:.4f} | ${t60['null_mean_abs']:.4f} | {ci} | "
                f"{'Y' if t60['significant_ks'] else '.'} | "
                f"{'Y' if t60['significant_mw'] else '.'} | "
                f"{'Y' if t60['significant_boot'] else '.'} |"
            )
        else:
            lines.append(
                f"| {city} | {r.get('n_updates', 0)} | {r.get('n_obs', 0)} | "
                f"— | — | — | — | — | — |"
            )

    for city in sorted(city_results):
        r = city_results[city]
        if r.get("error"):
            lines.append(f"\n### {city}\n**Error**: {r['error']}\n")
            continue
        lines.append(f"\n### {city}")
        lines.append(f"- Updates: {r.get('n_updates', 'N/A')}")
        lines.append(f"- Observations: {r.get('n_obs', 'N/A')}")
        mag = r.get("magnitude", {})
        if mag:
            lines.append(f"- Mean |delta|: {mag.get('mean', 0):.2f}°F, "
                         f"{mag.get('pct_gt_1f', 0):.0f}% >1°F, "
                         f"{mag.get('pct_gt_3f', 0):.0f}% >3°F")
        lines.append("")
        lines.append(f"**Interpretation**: {r.get('interpretation', '')}")

    sig = sum(1 for r in city_results.values()
              if any(isinstance(t, dict) and t.get("significant_boot")
                     for t in r.get("tests", {}).values()))
    lines.append("\n## Conclusion")
    if sig:
        lines.append(f"\n**{sig}/{len(city_results)} cities** show significant price changes after model updates.")
    else:
        lines.append("\n**No significant price changes detected.**")
    lines.append("\n## Next Steps")
    lines.append("\n1. Live collector running (cron: `forecast-assimilation-collector`, every 60m)")
    lines.append("2. Re-analyze after 14+ days of collection")
    lines.append("3. LOWT analysis if data available")

    return "\n".join(lines)


def run():
    args = sys.argv[1:]
    selected = DEFAULT_CITIES
    if "--cities" in args:
        selected = args[args.index("--cities") + 1].split(",")

    cities = {k: ALL_CITIES[k] for k in selected if k in ALL_CITIES}
    print(f"Cities: {', '.join(cities.keys())}", file=sys.stderr)

    city_results = {}

    for city_code, filename in cities.items():
        csv_path = DATA_DIR / filename
        if not csv_path.exists():
            print(f"  {city_code}: not found", file=sys.stderr)
            continue

        print(f"\n{'='*60}", file=sys.stderr)
        print(f"{city_code}: loading...", file=sys.stderr)
        df = load_data(csv_path)
        print(f"  {len(df)} rows", file=sys.stderr)

        print(f"  Detecting events...", file=sys.stderr)
        events_by_date, uniq = detect_events(df)
        n_events = sum(len(v) for v in events_by_date.values())
        print(f"  {n_events} events across {len(events_by_date)} dates", file=sys.stderr)

        if n_events == 0:
            city_results[city_code] = {"error": "no events"}
            continue

        # Magnitude
        all_deltas = [e["abs_delta"] for evts in events_by_date.values() for e in evts]
        mag = {"mean": float(np.mean(all_deltas)), "median": float(np.median(all_deltas)),
               "pct_gt_1f": float(np.mean(np.array(all_deltas) > 1.0) * 100),
               "pct_gt_3f": float(np.mean(np.array(all_deltas) > 3.0) * 100)}

        print(f"  Extracting windows...", file=sys.stderr)
        windows = extract_windows(df, events_by_date)
        print(f"  {len(windows)} window rows", file=sys.stderr)

        if len(windows) == 0:
            city_results[city_code] = {"n_updates": n_events, "magnitude": mag, "error": "no windows"}
            continue

        print(f"  Measuring changes...", file=sys.stderr)
        changes = measure_price_changes(windows)
        n_obs = len(changes)
        print(f"  {n_obs} observations", file=sys.stderr)

        if n_obs < 10:
            city_results[city_code] = {"n_updates": n_events, "magnitude": mag, "n_obs": n_obs, "error": "too few"}
            continue

        print(f"  Null distribution...", file=sys.stderr)
        nulls = build_null_distribution(windows, events_by_date, n_per_day=30)
        print(f"  {len(nulls)} null observations", file=sys.stderr)

        print(f"  Tests...", file=sys.stderr)
        tests = statistical_tests(changes, nulls)

        sig = sum(1 for t in tests.values() if isinstance(t, dict) and t.get("significant_boot"))
        interp = (
            f"Significant at {sig}/4 windows." if sig >= 2
            else f"Weak: 1/4 windows." if sig == 1
            else "Not significant."
        )
        city_results[city_code] = {
            "n_updates": n_events, "magnitude": mag,
            "n_obs": n_obs, "tests": tests, "interpretation": interp,
        }
        print(f"  {interp}", file=sys.stderr)

    print(f"\nGenerating report...", file=sys.stderr)
    report = generate_report(city_results)
    (REPORT_DIR / "model_update_analysis_report.md").write_text(report)
    print(f"Report saved.", file=sys.stderr)

    # Quick CLI summary
    print(f"\n=== SUMMARY ===")
    for city, r in city_results.items():
        print(f"{city}: {r.get('n_updates', 0)} updates, {r.get('n_obs', 0)} obs | ", end="")
        for la in LOOKAHEAD_WINDOWS:
            t = r.get("tests", {}).get(la, {})
            if isinstance(t, dict) and t.get("note") is None:
                sig = "SIG" if t["significant_boot"] else "ns"
                ex = f"${t['event_mean_abs']:.4f}"
                nx = f"${t['null_mean_abs']:.4f}"
                ci = f"[{t['boot_ci_low']:.3f},{t['boot_ci_high']:.3f}]"
                print(f"{la}m: {ex}v{nx} {ci} {sig} | ", end="")
        print()

    print("Done.")


if __name__ == "__main__":
    run()
