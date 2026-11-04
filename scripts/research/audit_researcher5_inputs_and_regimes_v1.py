"""Independent, non-fitting audit of source lineage, exposed score regimes and labels.

Pure diagnostics only. Read the immutable model outputs and historical source
artifacts; do not refit, retune, replace folds, or treat any score as new.
"""
from __future__ import annotations

import csv
import gzip
import hashlib
import json
import math
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta, time, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np

from recover_researcher5_frozen_source_v1 import ROOT, recover


OUT = ROOT / "reports/research/researcher5_nonlinear_c1b_v1"
SCORED = OUT / "scored/scored_rows.csv.gz"
PARENT = ROOT / "reports/research/full_history_feature_mechanisms_v1/scored/B/predictions.csv.gz"
SIDE = ROOT / "reports/research/full_history_feature_mechanisms_v1/sidecars/B.csv.gz"
BASE_CONFIG = ROOT / "reports/research/full_history_c1_baseline_v1/config.json"
SOURCE_CONFIG = ROOT / "reports/research/full_history_feature_mechanisms_v1/config.json"
FREEZE = ROOT / "reports/research/full_history_c1_b_shadow_v1/FREEZE_MANIFEST.json"


def sha(path: Path):
    h = hashlib.sha256()
    with path.open("rb") as src:
        for chunk in iter(lambda: src.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def read_gz(path):
    with gzip.open(path, "rt", encoding="utf-8", newline="") as src:
        yield from csv.DictReader(src)


def date_group_mean(items, key):
    grouped = defaultdict(list)
    for row in items:
        grouped[(row["station"], row["event_local_date"])].append(float(row[key]))
    per_station = defaultdict(list)
    for (st, _), vals in grouped.items():
        per_station[st].append(float(np.mean(vals)))
    return float(np.mean([np.mean(x) for x in per_station.values()])) if per_station else None


def boot_ci(items, key, samples=1000):
    by_station = defaultdict(lambda: defaultdict(list))
    for row in items:
        by_station[row["station"]][row["event_local_date"]].append(float(row[key]))
    if not by_station:
        return None
    rng = np.random.default_rng(20261103)
    z = []
    for st, dates in sorted(by_station.items()):
        values = np.asarray([np.mean(v) for _, v in sorted(dates.items())])
        draw = rng.integers(0, len(values), size=(samples, len(values)))
        z.append(values[draw].mean(axis=1))
    return [float(x) for x in np.quantile(np.mean(z, axis=0), [.025, .975])]


def summarize(rows):
    return {
        "decisions": len(rows),
        "station_dates": len({(r["station"], r["event_local_date"]) for r in rows}),
        "stations": sorted({r["station"] for r in rows}),
        "station_date_equal_delta_crps_f": date_group_mean(rows, "delta_crps_f"),
        "exploratory_station_date_bootstrap_95pct_ci": boot_ci(rows, "delta_crps_f"),
    }


def source_and_training_boundary():
    bc = json.loads(BASE_CONFIG.read_text())
    feature = json.loads(SOURCE_CONFIG.read_text())
    frozen_evidence = json.loads(FREEZE.read_text())
    if sha(SIDE) != "4c6cb42ab2a35b5b0a6863c32034444065c2555e94626e17397bf2f75ae88375":
        raise RuntimeError("B residual source sidecar changed")
    parent_folds, receipt = recover("reports/research/full_history_c1_baseline_v1/scored/folds.json",
                                    bc_sha(feature, "folds"), 94847)
    folds = json.loads(parent_folds.read_text())
    if len(folds) != 28:
        raise RuntimeError("original fold population was changed")
    # The same next-civil-midnight + 24h publication policy is declared in the
    # frozen Stage1 outcome normalization, but cannot be assumed certified.
    label_delay_hours = 24
    at_risk = []
    for f in folds:
        st = f["station"]
        cal = f["calibration_dates"]
        start = min(cal)
        last_training_date = date.fromisoformat(start) - timedelta(days=1)
        tz = ZoneInfo(bc["stations"][st]["timezone"])
        earliest_cal_decision = datetime.combine(date.fromisoformat(start), time(5, 0), tzinfo=tz)
        pub = datetime.combine(last_training_date + timedelta(days=1), time(0, 0), tzinfo=tz) + timedelta(hours=label_delay_hours)
        if pub > earliest_cal_decision:
            at_risk.append({
                "station": st, "fold_id": int(f["fold_id"]),
                "latest_possible_training_label_date": last_training_date.isoformat(),
                "first_calibration_date": start,
                "assumed_label_first_available_utc": pub.astimezone(timezone.utc).isoformat(),
                "first_calibration_decision_utc": earliest_cal_decision.astimezone(timezone.utc).isoformat(),
                "comment": "Model fit available at test time, but not at first calibration decision under the assumed label-release rule",
            })
    canonical = (ROOT / bc["stage1"]["root"]).resolve()
    if sha(canonical / "PANEL_MANIFEST.json") != bc["stage1"]["panel_manifest_sha256"]:
        raise RuntimeError("canonical Stage1 panel identity changed")
    stages = canonical / "partitions/station=KATL"
    months = sorted(p.name.split("=")[1] for p in stages.glob("month=*") if p.is_dir())
    if len(months) != 96:
        raise RuntimeError("canonical 96-month station history unavailable")
    return {
        "source_bindings": {
            "stage1_canonical_months": 96, "last_station_month": months[-1],
            "first_station_month": months[0],
            "frozen_b_training_last_event_date": "2026-06-29",
            "frozen_b_start_for_existing_prospective_shadow": "2026-09-21",
            "existing_original_shadow_ledger_entries": len((ROOT / "reports/research/full_history_c1_b_shadow_v1/shadow/LEDGER.jsonl").read_text().splitlines()),
            "b_source_sha256": sha(SIDE),
            "frozen_C1B_model_sha256": frozen_evidence["output"]["sha256"],
            "original_C1B_shadow_scorer_sha256": frozen_evidence["shadow_scorer_sha256"],
        },
        "lineage": {
            "v5_stage1_features": 21, "accepted_lav_c1_features": len(bc["model"]["lav_features"]),
            "b_observation_forecast_residual_features": len(feature["families"]["B"]["feature_columns"]),
            "historical_forecast_receipt_certified": False,
            "historical_observation_received_time_certified": False,
            "historical_lav_publication_certified": False,
            "historical_asof_filter_enforced_under_assumed_delay": True,
            "proxy_weather_max_authoritative_for_Kalshi": False,
            "raw_observation_max_proven_as_hard_settlement_floor": False,
        },
        "first_calibration_day_label_availability": {
            "assumed_hours_after_day_end": label_delay_hours,
            "folds_with_previous_training_day_label_unavailable_at_first_calibration_decision": len(at_risk),
            "folds_checked": len(folds),
            "details": at_risk,
            "meaning": "A pre-calibration-time ridge fit would be infeasible. By test time these labels may already be known; not direct test-label leakage. Refit-on-actual-fit-timestamp is required for causal deployment equivalence.",
        },
    }


def bc_sha(cfg, kind):
    return cfg["parent"]["artifacts"][kind]["sha256"]


def regime_audit():
    original = {}
    for x in read_gz(PARENT):
        key = (x["station"], x["event_local_date"], x["decision_time_utc"])
        if key in original:
            raise RuntimeError("parent B duplicate decision key")
        original[key] = x
    if len(original) != 42657:
        raise RuntimeError("B frozen original key population changed")
    scored = []
    for x in read_gz(SCORED):
        key = (x["station"], x["event_local_date"], x["decision_time_utc"])
        p = original.get(key)
        if p is None:
            raise RuntimeError("scored row not in frozen B")
        local = p["local_time"]
        hour = int(local.split(":")[0])
        part = "05-09" if hour < 10 else "10-13" if hour < 14 else "14-19"
        x["time_band"] = part
        x["local_time"] = local
        x["b_location_shift_f"] = float(x["candidate_location_f"]) - float(x["b_location_f"])
        scored.append(x)
    needed = {(x["station"], x["event_local_date"], x["decision_time_utc"]) for x in scored}
    residuals = {}
    for x in read_gz(SIDE):
        key = (x["station"], x["event_local_date"], x["decision_time_utc"])
        if key in needed:
            residuals[key] = x
    if len(residuals) != len(needed):
        raise RuntimeError("not every result has the exact frozen B sidecar key")
    for x in scored:
        key = (x["station"], x["event_local_date"], x["decision_time_utc"])
        source = residuals[key]
        for family in ("hrrr", "gfs"):
            n = family + "_obs_residual_innovation_f"
            val = source.get(n, "")
            try:
                value = float(val)
                finite = math.isfinite(value)
            except (ValueError, TypeError):
                finite = False
            x[family + "_innovation_band"] = "missing" if not finite else (
                "<=-2F" if value <= -2 else "(-2,0]F" if value <= 0 else "(0,2]F" if value <= 2 else ">2F"
            )
    bands = {"by_time_band": {}, "by_hrrr_innovation_band": {}, "by_gfs_innovation_band": {}}
    for group_name, key in (("by_time_band", "time_band"),
                            ("by_hrrr_innovation_band", "hrrr_innovation_band"),
                            ("by_gfs_innovation_band", "gfs_innovation_band")):
        for name in sorted({r[key] for r in scored}):
            subset = [r for r in scored if r[key] == name]
            bands[group_name][name] = summarize(subset)
    adverse = []
    for st, fid in (("KAUS", 1), ("KDEN", 4), ("KSEA", 1)):
        rows = [r for r in scored if r["station"] == st and int(r["fold_id"]) == fid]
        daily = defaultdict(list)
        for r in rows:
            daily[r["event_local_date"]].append(r)
        daily_report = []
        for day, rr in sorted(daily.items()):
            daily_report.append({
                "event_date": day, "crps_delta_f": float(np.mean([float(z["delta_crps_f"]) for z in rr])),
                "mean_location_shift_f": float(np.mean([z["b_location_shift_f"] for z in rr])),
                "count": len(rr),
            })
        adverse.append({
            "station": st, "fold_id": fid, **summarize(rows),
            "days_with_regression": sum(r["crps_delta_f"] > 1e-9 for r in daily_report),
            "mean_location_shift_f": float(np.mean([r["b_location_shift_f"] for r in rows])),
            "five_worst_dates": sorted(daily_report, key=lambda d: d["crps_delta_f"], reverse=True)[:5],
            "time_bands": {band: summarize([r for r in rows if r["time_band"] == band]) for band in ("05-09", "10-13", "14-19")},
        })
    # Weather-temperature threshold Brier/mean probability diagnostics. These
    # are descriptive development diagnostics, not an adaptive scale fit.
    calibration = {}
    for threshold in (65, 75, 85, 95):
        j = threshold - 40
        out = {"brier_b": [], "brier_candidate": [], "calibration_candidate": [], "calibration_b": [], "observed": []}
        for r in scored:
            label = float(r["label_max_temp_f"])
            b_loc = float(r["b_location_f"])
            cstr = r["candidate_survival_40_to_110_f"].split("|")
            cp = float(cstr[j])
            bp = 1 / (1 + math.exp(-max(-40, min(40, (b_loc - threshold) / float(r["b_scale_f"])))))
            target = float(label >= threshold)
            out["brier_b"].append((bp - target) ** 2)
            out["brier_candidate"].append((cp - target) ** 2)
            out["calibration_candidate"].append(cp)
            out["calibration_b"].append(bp)
            out["observed"].append(target)
        calibration[str(threshold)] = {k: float(np.mean(vals)) for k, vals in out.items()}
    return {"population": summarize(scored), "exploratory_regimes": bands,
            "regressing_folds": adverse,
            "selected_threshold_brier_and_probability": calibration,
            "diagnostics_are_postscore_hypotheses_not_new_candidate_selection": True}


if __name__ == "__main__":
    result = {"status": "INDEPENDENT_INPUT_AND_REGIME_AUDIT",
              "reused_original_exposed_scores_only": True,
              "source_and_fit_timing": source_and_training_boundary(),
              "score_regimes": regime_audit()}
    output = OUT / "INPUT_LINEAGE_AND_REGIMES.json"
    output.write_bytes((json.dumps(result, sort_keys=True, indent=2) + "\n").encode("utf-8"))
    brief = {
        "status": result["status"],
        "source": result["source_and_fit_timing"]["source_bindings"],
        "label_boundary_folds": result["source_and_fit_timing"]["first_calibration_day_label_availability"]["folds_with_previous_training_day_label_unavailable_at_first_calibration_decision"],
        "adverse_folds": [{"station": x["station"], "fold": x["fold_id"], "delta": x["station_date_equal_delta_crps_f"]} for x in result["score_regimes"]["regressing_folds"]],
    }
    print(json.dumps(brief, indent=2))
