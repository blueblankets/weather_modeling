"""
model_specific_assimilation_analysis.py (v1)
=============================================
Decompose the confirmed forecast-assimilation signal into per-model
(GFS, ICON, GEM) contributions and test whether GFS has a stronger
market impact than ICON or GEM across all 10 gate-passing cities.

Usage:
  .venv/Scripts/python.exe scripts/research/model_specific_assimilation_analysis.py

Output:
  reports/research/model_specific_assimilation/analysis_report.md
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
REPORT_DIR = ROOT / "reports" / "research" / "model_specific_assimilation"
OUT_DIR = REPORT_DIR / "data"
OUT_DIR.mkdir(parents=True, exist_ok=True)

LOOKAHEAD_WINDOWS = [5, 15, 30, 60]
MODELS = ["gfs", "icon", "gem"]
MODEL_TEMP_COLS = {
    "gfs": "temp_gfs_seamless_f",
    "icon": "temp_icon_global_f",
    "gem": "temp_gem_global_f",
}

ALL_CITIES = {
    "KLAX": "KXHIGHLAX_merged.csv", "KNYC": "KXHIGHNY_merged.csv",
    "KATL": "KXHIGHTATL_merged.csv", "KBOS": "KXHIGHTBOS_merged.csv",
    "KMIA": "KXHIGHMIA_merged.csv", "KHOU": "KXHIGHTHOU_merged.csv",
    "KDCA": "KXHIGHTDC_merged.csv", "KPHX": "KXHIGHTPHX_merged.csv",
    "KSFO": "KXHIGHTSFO_merged.csv", "KSEA": "KXHIGHTSEA_merged.csv",
}

TEMPERATURE_CHANGE_THRESHOLD = 0.1  # °F — same as Phase 3


def load_data(csv_path: Path):
    """Load merged CSV with needed columns."""
    cols = [
        "event_date", "datetime", "bracket_ticker",
        "yes_bid_close", "yes_ask_close",
    ] + list(MODEL_TEMP_COLS.values())
    df = pd.read_csv(csv_path, usecols=cols, low_memory=False)
    df["datetime"] = pd.to_datetime(df["datetime"])
    df["event_date"] = df["event_date"].astype(str)
    return df


def detect_events_per_model(df):
    """
    Detect model temperature change events SEPARATELY for each model.
    Returns:
      events: dict model_key -> dict event_date -> list of {event_time, old_temp, new_temp, abs_delta}
      event_times_by_date: set of all event datetimes (for null construction)
    """
    uniq = df[["event_date", "datetime"] + list(MODEL_TEMP_COLS.values())].drop_duplicates()
    uniq = uniq.sort_values("datetime").reset_index(drop=True)

    events_per_model = {}
    all_event_times = defaultdict(set)

    for model_key, col in MODEL_TEMP_COLS.items():
        vals = uniq[col].values
        diffs = np.abs(np.diff(vals, prepend=np.nan))
        change_idx = np.where(~np.isnan(vals) & (diffs >= TEMPERATURE_CHANGE_THRESHOLD))[0]

        by_date = defaultdict(list)
        for idx in change_idx:
            if idx > 0 and idx < len(uniq):
                ed = uniq.iloc[idx]["event_date"]
                dt = uniq.iloc[idx]["datetime"]
                by_date[ed].append({
                    "event_time": dt,
                    "model": model_key,
                    "old_temp": float(vals[idx - 1]),
                    "new_temp": float(vals[idx]),
                    "abs_delta": float(abs(vals[idx] - vals[idx - 1])),
                })
                all_event_times[ed].add(dt)

        events_per_model[model_key] = dict(by_date)

    return events_per_model, all_event_times


def classify_event_type(events_per_model, date, evt_time):
    """
    Classify which models changed at (date, evt_time).
    Returns e.g. {'gfs', 'icon'} or {'gfs'} or {'gfs', 'icon', 'gem'}
    """
    active = set()
    for model_key, by_date in events_per_model.items():
        for e in by_date.get(date, []):
            if e["event_time"] == evt_time:
                active.add(model_key)
    return active


def extract_windows_per_model(df, events_per_model):
    """
    Extract 70-min windows around each event, per model.
    Returns a DataFrame with event metadata.
    """
    date_groups = dict(list(df.groupby("event_date")))
    all_rows = []

    for model_key, by_date in events_per_model.items():
        for date, date_events in by_date.items():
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
                    sub["event_model"] = model_key
                    sub["abs_delta"] = evt["abs_delta"]
                    all_rows.append(sub)

    if all_rows:
        return pd.concat(all_rows, ignore_index=True)
    return pd.DataFrame()


def measure_price_changes(windows_df):
    """Measure midpoint changes for each (event_time, bracket, event_model) across lookaheads."""
    records = []
    for (evt_time, bracket, evt_model), bdf in windows_df.groupby(["event_time", "bracket_ticker", "event_model"]):
        bdf = bdf.sort_values("datetime")
        baseline = bdf.iloc[0]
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
                "event_model": evt_model,
                "abs_delta": abs_delta,
                "lookahead_min": la_min,
                "midpoint_change": target_mid - base_mid,
                "spread_baseline": ask_b - bid_b,
            })

    return pd.DataFrame(records)


def build_null_distribution(windows_df, event_times_by_date, n_per_day=30):
    """Build null from per-day random windows far from any event."""
    nulls = []
    date_groups = dict(list(windows_df.groupby("event_date")))

    for date, evt_times in event_times_by_date.items():
        grp = date_groups.get(date)
        if grp is None or len(grp) == 0:
            continue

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


def per_model_statistical_tests(changes_df, null_df):
    """
    For each model × lookahead, compute event vs null comparison.
    Also compute pairwise model comparisons via bootstrap.
    """
    from scipy.stats import ks_2samp, mannwhitneyu

    # Per-model per-lookahead tests
    model_results = {}
    for model_key in MODELS:
        model_results[model_key] = {}
        mdf = changes_df[changes_df["event_model"] == model_key]
        for la_min in LOOKAHEAD_WINDOWS:
            evt = mdf[mdf["lookahead_min"] == la_min]["midpoint_change"].dropna().values
            nul = null_df[null_df["lookahead_min"] == la_min]["midpoint_change"].dropna().values

            if len(evt) < 10 or len(nul) < 100:
                model_results[model_key][la_min] = {
                    "n_events": len(evt), "n_null": len(nul), "note": "insufficient data"
                }
                continue

            # Bootstrap CI on mean |change| difference (event - null)
            n_boot = 1000
            evt_abs = np.abs(evt)
            nul_abs = np.abs(nul)
            diffs = [
                np.mean(np.random.choice(evt_abs, len(evt_abs), replace=True)) -
                np.mean(np.random.choice(nul_abs, len(nul_abs), replace=True))
                for _ in range(n_boot)
            ]
            ci_low, ci_high = np.percentile(diffs, [2.5, 97.5])

            ks_stat, ks_p = ks_2samp(evt_abs, nul_abs, alternative="greater")
            _, mw_p = mannwhitneyu(evt_abs, nul_abs, alternative="greater")

            model_results[model_key][la_min] = {
                "n_events": len(evt),
                "n_null": len(nul),
                "event_mean_abs": float(np.mean(evt_abs)),
                "null_mean_abs": float(np.mean(nul_abs)),
                "event_median_abs": float(np.median(evt_abs)),
                "null_median_abs": float(np.median(nul_abs)),
                "ratio": float(np.mean(evt_abs) / max(np.mean(nul_abs), 1e-10)),
                "ks_p": float(ks_p),
                "mw_p": float(mw_p),
                "boot_ci_low": float(ci_low),
                "boot_ci_high": float(ci_high),
                "significant_boot": bool(ci_low > 0),
                "significant_mw": bool(mw_p < 0.05),
            }

    # Pairwise model comparisons via bootstrap on the difference GFS - ICON, GFS - GEM
    pairwise = {}
    for la_min in LOOKAHEAD_WINDOWS:
        pairwise[la_min] = {}
        for m2 in ["icon", "gem"]:
            gfs_abs = np.abs(
                changes_df[(changes_df["event_model"] == "gfs") & (changes_df["lookahead_min"] == la_min)]["midpoint_change"].dropna().values
            )
            m2_abs = np.abs(
                changes_df[(changes_df["event_model"] == m2) & (changes_df["lookahead_min"] == la_min)]["midpoint_change"].dropna().values
            )
            if len(gfs_abs) < 50 or len(m2_abs) < 20:
                pairwise[la_min][m2] = {
                    "n_gfs": len(gfs_abs), "n_m2": len(m2_abs),
                    "note": "insufficient data"
                }
                continue

            n_boot = 1000
            diffs = [
                np.mean(np.random.choice(gfs_abs, len(gfs_abs), replace=True)) -
                np.mean(np.random.choice(m2_abs, len(m2_abs), replace=True))
                for _ in range(n_boot)
            ]
            ci_low, ci_high = np.percentile(diffs, [2.5, 97.5])
            pairwise[la_min][m2] = {
                "n_gfs": len(gfs_abs),
                "n_m2": len(m2_abs),
                "gfs_mean_abs": float(np.mean(gfs_abs)),
                "m2_mean_abs": float(np.mean(m2_abs)),
                "diff_mean": float(np.mean(gfs_abs) - np.mean(m2_abs)),
                "boot_ci_low": float(ci_low),
                "boot_ci_high": float(ci_high),
                "gfs_stronger": bool(ci_low > 0),
                "m2_stronger": bool(ci_high < 0),
            }

    return model_results, pairwise


def _compute_change_stats(events_per_model):
    """Compute per-model temperature change magnitude stats."""
    stats = {}
    for model_key, by_date in events_per_model.items():
        deltas = [e["abs_delta"] for evts in by_date.values() for e in evts]
        if deltas:
            stats[model_key] = {
                "n_events": len(deltas),
                "mean_delta": float(np.mean(deltas)),
                "median_delta": float(np.median(deltas)),
                "pct_gt_1f": float(np.mean(np.array(deltas) > 1.0) * 100),
                "pct_gt_3f": float(np.mean(np.array(deltas) > 3.0) * 100),
                "pct_gt_5f": float(np.mean(np.array(deltas) > 5.0) * 100),
                "max_delta": float(np.max(deltas)),
            }
        else:
            stats[model_key] = {"n_events": 0}
    return stats


def _count_single_model_events(events_per_model, city_name):
    """
    Count events where only ONE model changed at that exact datetime.
    """
    # Build a map of (date, dt) -> set of models
    # Use a set of (date, dt_string) because event_time is a Timestamp
    combo = defaultdict(set)
    for model_key, by_date in events_per_model.items():
        for date, evts in by_date.items():
            for e in evts:
                key = (date, e["event_time"])
                combo[key].add(model_key)

    single = {m: 0 for m in MODELS}
    multi = 0
    for key, models in combo.items():
        if len(models) == 1:
            m = list(models)[0]
            single[m] += 1
        else:
            multi += 1

    single["multi_model"] = multi
    single["_total_unique_event_times"] = len(combo)
    return single


def generate_report(city_results):
    """Generate the full analysis report markdown."""
    lines = [
        "# Model-Specific Market Assimilation Analysis",
        "",
        f"**Date**: {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}",
        "**Mode**: New Direction — Per-model (GFS/ICON/GEM) decomposition of forecast assimilation signal",
        "",
        "---",
        "",
        "## Executive Summary",
        "",
        "### Primary Research Question",
        "Does the Kalshi KXHIGH market react differently to temperature forecast updates",
        "from different weather models (GFS vs ICON vs GEM)?",
        "",
        "### Secondary Question",
        "If per-model differences exist, is GFS (the dominant CONUS skill model) the primary driver",
        "of market price changes, or does the market distribute attention evenly across models?",
        "",
        "---",
        "",
        "## City-by-City Results",
        "",
    ]

    for city_code in sorted(city_results):
        res = city_results[city_code]
        if res.get("error"):
            lines.append(f"### {city_code}")
            lines.append(f"**Error**: {res['error']}")
            lines.append("")
            continue

        lines.append(f"### {city_code}")
        lines.append("")

        # Per-model event counts + magnitude
        cs = res.get("change_stats", {})
        single_counts = res.get("single_model_events", {})
        lines.append("**Model Temperature Change Events (magnitude)**")
        header = "| Model | N events | Mean |Δ| | Median |Δ| | >1°F | >3°F | >5°F | Max |Δ| |"
        sep = "|-------|----------|---------|----------|------|------|------|------|"
        lines.append(header)
        lines.append(sep)
        for mk in MODELS:
            s = cs.get(mk, {})
            n = s.get("n_events", 0)
            if n > 0:
                lines.append(
                    f"| {mk.upper()} | {n} | {s['mean_delta']:.2f}F | {s['median_delta']:.2f}F | "
                    f"{s['pct_gt_1f']:.0f}% | {s['pct_gt_3f']:.0f}% | {s['pct_gt_5f']:.0f}% | {s['max_delta']:.1f}F |"
                )
            else:
                lines.append(f"| {mk.upper()} | 0 | — | — | — | — | — | — |")
        lines.append("")

        # Single vs multi-model event timing
        lines.append(f"**Event Timing Overlap**")
        total_ts = single_counts.get("_total_unique_event_times", 0)
        single_total = sum(single_counts.get(m, 0) for m in MODELS)
        multi = single_counts.get("multi_model", 0)
        lines.append(f"- Total unique event timestamps: {total_ts}")
        lines.append(f"- Single-model events: {single_total} ({single_total/max(total_ts,1)*100:.0f}%)")
        for mk in MODELS:
            lines.append(f"  - {mk.upper()}-only: {single_counts.get(mk, 0)}")
        lines.append(f"- Multi-model events (≥2 models change in same minute): {multi} ({multi/max(total_ts,1)*100:.0f}%)")
        lines.append("")

        # Per-model price impact table
        mres = res.get("model_results", {})
        lines.append("**Price Impact: Event Mean |Midpoint Change| vs Null**")
        lines.append(
            "| Model | Window | N_events | Event mean | Null mean | Ratio | "
            "Event median | Boot CI (event-null) | Sig (MW) |"
        )
        lines.append(
            "|-------|--------|----------|------------|-----------|-------|"
            "-------------|------------------------|----------|"
        )
        for mk in MODELS:
            for la in LOOKAHEAD_WINDOWS:
                t = mres.get(mk, {}).get(la, {})
                if t.get("note"):
                    lines.append(
                        f"| {mk.upper()} | {la}m | {t.get('n_events', '?')} | — | — | — | — | — | {t['note']} |"
                    )
                else:
                    sig = "**YES** " if t.get("significant_mw") else "no"
                    lines.append(
                        f"| {mk.upper()} | {la}m | {t['n_events']} | "
                        f"${t['event_mean_abs']:.4f} | ${t['null_mean_abs']:.4f} | "
                        f"{t['ratio']:.2f}x | ${t['event_median_abs']:.4f} | "
                        f"[${t['boot_ci_low']:.4f}, ${t['boot_ci_high']:.4f}] | {sig} |"
                    )
        lines.append("")

        # Pairwise GFS vs ICON/GEM
        pw = res.get("pairwise", {})
        lines.append("**Pairwise Model Comparison: GFS Mean |Change| minus Alternative**")
        lines.append("| Window | vs | N GFS | N alt | GFS mean | Alt mean | Diff | Boot CI | GFS stronger? |")
        lines.append("|--------|----|-------|-------|----------|----------|------|----------|---------------|")
        for la in LOOKAHEAD_WINDOWS:
            for m2 in ["icon", "gem"]:
                p = pw.get(la, {}).get(m2, {})
                if p.get("note"):
                    lines.append(
                        f"| {la}m | {m2.upper()} | {p.get('n_gfs', '?')} | {p.get('n_m2', '?')} "
                        f"| — | — | — | — | {p['note']} |"
                    )
                else:
                    stronger = "**YES**" if p.get("gfs_stronger") else ("ALT" if p.get("m2_stronger") else "no")
                    lines.append(
                        f"| {la}m | {m2.upper()} | {p['n_gfs']} | {p['n_m2']} | "
                        f"${p['gfs_mean_abs']:.4f} | ${p['m2_mean_abs']:.4f} | "
                        f"${p['diff_mean']:+.4f} | [${p['boot_ci_low']:.4f}, ${p['boot_ci_high']:.4f}] | {stronger} |"
                    )
        lines.append("")

        # Interpretation
        interp = res.get("interpretation", "")
        if interp:
            lines.append(f"**Interpretation**: {interp}")
            lines.append("")

    # Cross-city summary
    lines.append("---")
    lines.append("## Cross-City Summary")
    lines.append("")

    # GFS advantage count
    gfs_wins_icon = 0
    gfs_wins_gem = 0
    gem_wins_gfs = 0
    icon_wins_gfs = 0
    for city_code in sorted(city_results):
        pw = city_results[city_code].get("pairwise", {})
        for la in LOOKAHEAD_WINDOWS:
            p_icon = pw.get(la, {}).get("icon", {})
            p_gem = pw.get(la, {}).get("gem", {})
            if p_icon.get("gfs_stronger"):
                gfs_wins_icon += 1
            if p_icon.get("m2_stronger"):
                icon_wins_gfs += 1
            if p_gem.get("gfs_stronger"):
                gfs_wins_gem += 1
            if p_gem.get("m2_stronger"):
                gem_wins_gfs += 1

    lines.append(f"**GFS > ICON** (any lookahead window, significant boot CI): {gfs_wins_icon} evidence points")
    lines.append(f"**ICON > GFS** (any lookahead window, significant boot CI): {icon_wins_gfs} evidence points")
    lines.append(f"**GFS > GEM** (any lookahead window, significant boot CI): {gfs_wins_gem} evidence points")
    lines.append(f"**GEM > GFS** (any lookahead window, significant boot CI): {gem_wins_gfs} evidence points")
    lines.append("")

    # Count cities where each model is significant at 60m
    sig_counts = {m: 0 for m in MODELS}
    for city_code in sorted(city_results):
        mres = city_results[city_code].get("model_results", {})
        for mk in MODELS:
            t = mres.get(mk, {}).get(60, {})
            if t.get("significant_mw"):
                sig_counts[mk] += 1
    lines.append("**Significant at 60min (MW test, per model)**")
    for mk in MODELS:
        lines.append(f"- {mk.upper()}: {sig_counts[mk]}/10 cities")
    lines.append("")

    lines.append("## Conclusion")
    lines.append("")
    lines.append("*To be filled after analysis.*")
    lines.append("")
    lines.append("## Next Steps")
    lines.append("")
    lines.append("1. Re-analyze with single-model-only events (exclude multi-model overlap)")
    lines.append("2. Time-of-day stratification to isolate liquidity confounds")
    lines.append("3. GFS vs market disagreement signal overlay")
    lines.append("4. HRRR blend verification (is GFS column pure GFS or blended?)")
    lines.append("")

    return "\n".join(lines)


def run():
    from scipy.stats import ks_2samp, mannwhitneyu  # noqa: F401 — imported here for availability

    print("=" * 60)
    print("Model-Specific Assimilation Analysis")
    print(f"Data: merged_1min for {len(ALL_CITIES)} cities")
    print(f"Models: {', '.join(m.upper() for m in MODELS)}")
    print(f"Lookahead windows: {LOOKAHEAD_WINDOWS} min")
    print("=" * 60)

    city_results = {}

    for city_code, filename in ALL_CITIES.items():
        csv_path = DATA_DIR / filename
        if not csv_path.exists():
            print(f"\n  {city_code}: FILE NOT FOUND", file=sys.stderr)
            continue

        print(f"\n{'-'*60}", file=sys.stderr)
        print(f"{city_code}: loading {filename}...", file=sys.stderr)
        df = load_data(csv_path)
        print(f"  {len(df):,} rows", file=sys.stderr)

        print(f"  Detecting per-model events...", file=sys.stderr)
        events_per_model, event_times_by_date = detect_events_per_model(df)

        # Print per-model event counts
        for mk in MODELS:
            n = sum(len(v) for v in events_per_model[mk].values())
            print(f"    {mk.upper()}: {n} events", file=sys.stderr)

        total = sum(sum(len(v) for v in events_per_model[mk].values()) for mk in MODELS)
        if total == 0:
            city_results[city_code] = {"error": "no events for any model"}
            continue

        # Change magnitude stats per model
        change_stats = _compute_change_stats(events_per_model)

        # Single vs multi-model event overlap
        single_stats = _count_single_model_events(events_per_model, city_code)
        print(f"  Single-model events: {sum(single_stats.get(m,0) for m in MODELS)}, "
              f"multi-model: {single_stats.get('multi_model', 0)}", file=sys.stderr)

        print(f"  Extracting windows...", file=sys.stderr)
        windows = extract_windows_per_model(df, events_per_model)
        print(f"  {len(windows):,} window rows", file=sys.stderr)

        if len(windows) == 0:
            city_results[city_code] = {
                "error": "no windows extracted",
                "change_stats": change_stats,
                "single_model_events": single_stats,
            }
            continue

        print(f"  Measuring price changes...", file=sys.stderr)
        changes = measure_price_changes(windows)
        print(f"  {len(changes):,} observations", file=sys.stderr)

        if len(changes) < 10:
            city_results[city_code] = {
                "error": "too few observations",
                "change_stats": change_stats,
                "single_model_events": single_stats,
            }
            continue

        print(f"  Building null distribution...", file=sys.stderr)
        nulls = build_null_distribution(windows, event_times_by_date, n_per_day=30)
        print(f"  {len(nulls):,} null observations", file=sys.stderr)

        if len(nulls) < 100:
            city_results[city_code] = {
                "error": "too few null observations",
                "change_stats": change_stats,
                "single_model_events": single_stats,
            }
            continue

        print(f"  Statistical tests...", file=sys.stderr)
        model_results, pairwise = per_model_statistical_tests(changes, nulls)

        # Build interpretation
        interp_parts = []
        for la in LOOKAHEAD_WINDOWS:
            sig_models = [mk.upper() for mk in MODELS
                          if isinstance(model_results.get(mk, {}).get(la), dict)
                          and model_results[mk][la].get("significant_mw")]
            if sig_models:
                interp_parts.append(f"{la}m: {', '.join(sig_models)} significant")
            else:
                interp_parts.append(f"{la}m: none significant")
        interpretation = "; ".join(interp_parts)

        # GFS advantage summary
        gfs_edges = []
        for la in LOOKAHEAD_WINDOWS:
            for m2 in ["icon", "gem"]:
                p = pairwise.get(la, {}).get(m2, {})
                if p.get("gfs_stronger"):
                    gfs_edges.append(f"GFS>{m2.upper()}@{la}m")
                elif p.get("m2_stronger"):
                    gfs_edges.append(f"{m2.upper()}>GFS@{la}m")
        if gfs_edges:
            interpretation += f". Pairwise: {', '.join(gfs_edges)}"

        city_results[city_code] = {
            "change_stats": change_stats,
            "single_model_events": single_stats,
            "model_results": model_results,
            "pairwise": pairwise,
            "interpretation": interpretation,
        }
        print(f"  Done: {interpretation}", file=sys.stderr)

        # Save intermediate CSV
        out_csv = OUT_DIR / f"{city_code}_per_model_changes.csv"
        if len(changes) > 0:
            changes.to_csv(out_csv, index=False)
            print(f"  Saved {out_csv}", file=sys.stderr)

    # Generate report
    print(f"\nGenerating report...", file=sys.stderr)
    report = generate_report(city_results)

    report_path = REPORT_DIR / "analysis_report.md"
    report_path.write_text(report)
    print(f"Report saved: {report_path}", file=sys.stderr)

    # CLI summary
    print(f"\n{'='*60}")
    print("SUMMARY")
    print("=" * 60)
    for city, r in sorted(city_results.items()):
        if r.get("error"):
            print(f"{city}: ERROR - {r['error']}")
            continue
        print(f"\n{city}:")
        cs = r.get("change_stats", {})
        for mk in MODELS:
            s = cs.get(mk, {})
            if s.get("n_events", 0) > 0:
                print(f"  {mk.upper()}: {s['n_events']} events, mean |delta|={s['mean_delta']:.2f}F")
        print(f"  Single-model: {sum(r['single_model_events'].get(m,0) for m in MODELS)} / "
              f"Multi: {r['single_model_events'].get('multi_model',0)}")

        mres = r.get("model_results", {})
        print(f"  Price impact (60m |midpoint change|):")
        for mk in MODELS:
            t = mres.get(mk, {}).get(60, {})
            if t.get("note"):
                print(f"    {mk.upper()}: {t['note']}")
            else:
                sig = "SIG" if t.get("significant_mw") else "ns"
                print(f"    {mk.upper()}: ${t['event_mean_abs']:.4f} vs ${t['null_mean_abs']:.4f} "
                      f"({t['ratio']:.2f}x) {sig}")

        pw = r.get("pairwise", {})
        print(f"  GFS vs ICON (60m): ", end="")
        p = pw.get(60, {}).get("icon", {})
        if p.get("note"):
            print(f"{p['note']}")
        else:
            print(f"GFS ${p['gfs_mean_abs']:.4f} vs ICON ${p['m2_mean_abs']:.4f}, "
                  f"diff ${p['diff_mean']:+.4f} CI=[${p['boot_ci_low']:.4f},${p['boot_ci_high']:.4f}] "
                  f"{'GFS>' if p.get('gfs_stronger') else 'ALT>' if p.get('m2_stronger') else 'NS'}")

        print(f"  GFS vs GEM (60m): ", end="")
        p = pw.get(60, {}).get("gem", {})
        if p.get("note"):
            print(f"{p['note']}")
        else:
            print(f"GFS ${p['gfs_mean_abs']:.4f} vs GEM ${p['m2_mean_abs']:.4f}, "
                  f"diff ${p['diff_mean']:+.4f} CI=[${p['boot_ci_low']:.4f},${p['boot_ci_high']:.4f}] "
                  f"{'GFS>' if p.get('gfs_stronger') else 'ALT>' if p.get('m2_stronger') else 'NS'}")

    print(f"\nDone.")
