"""Read-only existing-data coverage check; never opens labels or scores."""
from __future__ import annotations

import csv
import gzip
import json
from collections import defaultdict
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
FOLDS = ROOT / "reports/research/full_history_c1_baseline_v1/scored/folds.json"
B_SIDECAR = ROOT / "reports/research/full_history_feature_mechanisms_v1/sidecars/B.csv.gz"

def run():
    # Source feature availability only; no outcome/label values are accessed.
    dates = defaultdict(set)
    full_dates = defaultdict(set)
    with gzip.open(B_SIDECAR, "rt", newline="", encoding="utf-8") as file:
        for row in csv.DictReader(file):
            d = row["event_local_date"]
            if d < "2025-09-01" or d > "2026-06-30":
                continue
            full_dates[row["station"]].add(d)
            if all(row[k].strip() for k in (
                "hrrr_obs_residual_f",
                "hrrr_obs_residual_innovation_f",
                "gfs_obs_residual_f",
                "gfs_obs_residual_innovation_f",
            )):
                dates[row["station"]].add(d)
    folds = json.loads(FOLDS.read_text(encoding="utf-8"))
    out = []
    for fold in folds:
        st = fold["station"]
        cal = date.fromisoformat(min(fold["calibration_dates"]))
        windows = []
        for offset in reversed(range(4)):
            start = cal - timedelta(days=7 + (offset + 1) * 21)
            end = start + timedelta(days=21)
            all_days = [d for d in full_dates[st] if start.isoformat() <= d < end.isoformat()]
            avail = [d for d in dates[st] if start.isoformat() <= d < end.isoformat()]
            windows.append({
                "start": start.isoformat(), "end_exclusive": end.isoformat(),
                "available_b_station_dates": len(avail),
                "total_station_dates": len(all_days),
                "max_ridge_training_date": (start - timedelta(days=7)).isoformat(),
            })
        out.append({
            "station": st, "fold_id": fold["fold_id"], "calibration_start": cal.isoformat(),
            "windows": windows,
            "B_available_station_dates": sum(w["available_b_station_dates"] for w in windows),
            "B_station_date_coverage": sum(w["available_b_station_dates"] for w in windows) /
            max(1, sum(w["total_station_dates"] for w in windows)),
        })
    result = {
        "preflight": "FEATURE_COVERAGE_ONLY_NO_LABELS",
        "folds": len(out),
        "min_b_available_station_dates_per_fold": min(x["B_available_station_dates"] for x in out),
        "minimum_coverage": min(x["B_station_date_coverage"] for x in out),
        "maximum_coverage": max(x["B_station_date_coverage"] for x in out),
        "station_folds": out,
    }
    print(json.dumps(result, indent=2))
    return result

if __name__ == "__main__":
    run()
