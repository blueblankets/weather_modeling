"""Training-free audit of saved #55 outputs and their immutable B/#48 keys.

No new model fit, no calibration selection, no access to external data.
Reconstructs each original/candidate/secondary CRPS independently from
saved distribution parameters and labels and checks frozen chronology.
"""
from __future__ import annotations

import csv
import gzip
import hashlib
import json
import math
from collections import defaultdict
from datetime import date
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "reports/research/researcher6_asymmetric_logistic_v1/scored"
ORIGINAL = ROOT / "reports/research/full_history_feature_mechanisms_v1/scored/B/predictions.csv.gz"
REF48 = ROOT / "reports/research/researcher6_prequential_residual_v1/scored/predictions.csv.gz"
GRID = np.arange(40.,111.,1.)
KEYS = ("station", "fold_id", "event_local_date", "decision_time_utc")


def sha(p):
    h=hashlib.sha256()
    with p.open("rb") as file:
        for piece in iter(lambda:file.read(1<<20),b""):
            h.update(piece)
    return h.hexdigest()


def source_rows(p):
    with gzip.open(p,"rt",encoding="utf-8",newline="") as file:
        yield from csv.DictReader(file)


def score(label, location, scale, skew):
    delta=location-GRID
    effective=np.where(delta>0,scale*(1+skew),scale*(1-skew))
    survival=1/(1+np.exp(-np.clip(delta/effective,-40,40)))
    if not np.isfinite(survival).all() or np.any(np.diff(survival)>1e-12):
        raise ValueError("invalid skew probability")
    return float(np.sum((survival-(label>=GRID))**2))


def grouped(rows,field):
    groups=defaultdict(lambda:defaultdict(list))
    for row in rows:
        groups[row["station"]][row["event_local_date"]].append(float(row[field]))
    return float(np.mean([np.mean([np.mean(vals) for vals in days.values()])
                          for days in groups.values()]))


def observed_week_ci(rows,field,draws=3000):
    """Non-gating chronological seven-observed-day moving block sensitivity."""
    groups=defaultdict(lambda:defaultdict(list))
    for row in rows:
        groups[row["station"]][row["event_local_date"]].append(float(row[field]))
    if len(groups)!=8:
        raise ValueError("block CI requires all eight stations")
    random=np.random.default_rng(20261103)
    estimates=np.zeros(draws)
    for st,days in sorted(groups.items()):
        values=np.array([np.mean(days[d]) for d in sorted(days)])
        n=len(values)
        if n<14:
            raise ValueError("insufficient days for block bootstrap")
        starts=random.integers(0,n-7+1,size=(draws,math.ceil(n/7)))
        sampled=(starts[:,:,None]+np.arange(7)[None,None,:]).reshape(draws,-1)[:,:n]
        estimates+=values[sampled].mean(axis=1)/8
    return [float(x) for x in np.quantile(estimates,[.025,.975])]


def station_stats(rows,field):
    grouped=defaultdict(list)
    for row in rows:
        grouped[row["station"]].append(row)
    return {st: {"delta_crps_f":grouped_value_for_single_station(ss,field),
                 "decisions":len(ss),
                 "station_dates":len({r["event_local_date"] for r in ss})}
            for st,ss in sorted(grouped.items())}


def grouped_value_for_single_station(rows,field):
    day=defaultdict(list)
    for r in rows:
        day[r["event_local_date"]].append(float(r[field]))
    return float(np.mean([np.mean(vals) for vals in day.values()]))


def run():
    manifest=json.loads((OUT/"manifest.json").read_text())
    for name,identity in manifest["artifacts"].items():
        p=OUT/name
        if sha(p)!=identity["sha256"] or p.stat().st_size!=identity["bytes"]:
            raise ValueError("scored artifact bytes changed: "+name)
    if sha(ORIGINAL)!=manifest["original_B_SHA256"] or sha(REF48)!=manifest["secondary_48_SHA256"]:
        raise ValueError("frozen comparator files changed")
    b={tuple(r[k] for k in KEYS):r for r in source_rows(ORIGINAL)}
    parent={tuple(r[k] for k in KEYS):r for r in source_rows(REF48)}
    if len(b)!=42657 or len(parent)!=42657 or set(b)!=set(parent):
        raise ValueError("original comparator coverage mismatch")
    folds=json.loads((OUT/"coefficients.json").read_text())
    if len(folds)!=28:
        raise ValueError("missing outer fold")
    by_fold={}
    for f in folds:
        key=(f["station"],str(f["fold_id"]))
        if key in by_fold:
            raise ValueError("duplicate fold")
        if not date.fromisoformat(f["calibration_end"]) < date.fromisoformat(f["test_start"]):
            raise ValueError("calibration used test label")
        for band, state in f["bands"].items():
            if state["skew"] not in (-.45,-.30,-.15,0.,.15,.30,.45):
                raise ValueError("out-of-grid chosen skew")
            if state["calibration_date_count"]<21 and state["skew"]!=0.:
                raise ValueError("insufficient calibration-support fallback ignored")
        by_fold[key]=f
    saved=[]; count=0; maximum={"baseline":0.,"candidate":0.,"secondary":0.}
    for row in source_rows(OUT/"predictions.csv.gz"):
        key=tuple(row[k] for k in KEYS)
        if key not in b or key not in parent:
            raise ValueError("extra or duplicate #55 decision key")
        original=b.pop(key);p48=parent.pop(key)
        station,fold=key[:2]; state=by_fold[(station,fold)]
        band=row["time_band"];skew=float(row["selected_skew"])
        if band not in state["bands"] or state["bands"][band]["skew"]!=skew:
            raise ValueError("saved skew differs from frozen calibration state")
        if not state["test_start"]<=row["event_local_date"]<=state["test_end"]:
            raise ValueError("test date outside original fold")
        loc=float(row["b_location_f"]);s=float(row["b_scale_f"]);y=float(row["label_max_temp_f"])
        if (abs(loc-float(original["candidate_location_f"]))>1e-9 or
                abs(s-float(original["candidate_scale_f"]))>1e-9 or
                abs(y-float(original["label_max_temp_f"]))>1e-9 or
                abs(y-float(p48["label_max_temp_f"]))>1e-9):
            raise ValueError("published B/#48 original location, scale or label changed")
        calcB=score(y,loc,s,0.)
        calcC=score(y,loc,s,skew)
        calcS=score(y,float(row["ref48_location_f"]),s,skew)
        deviation={
            "baseline":abs(calcB-float(row["b_crps_f"])),
            "candidate":abs(calcC-float(row["candidate_crps_f"])),
            "secondary":abs(calcS-float(row["secondary_ref48_skew_crps_f"])),
        }
        for name,value in deviation.items():
            maximum[name]=max(maximum[name],value)
            if value>1e-8:
                raise ValueError(f"CRPS reconstructed mismatch {key}: {name} {value}")
        if abs(float(row["ref48_crps_f"])-float(p48["candidate_crps_f"]))>1e-9:
            raise ValueError("saved #48 original score changed")
        if abs(float(row["delta_crps_f"])-(calcC-calcB))>1e-8:
            raise ValueError("paired score delta changed")
        saved.append(row);count+=1
    if b or parent or count!=42657:
        raise ValueError("original all-decision coverage incomplete")
    metrics=json.loads((OUT/"metrics.json").read_text())
    pool=grouped(saved,"delta_crps_f")
    if abs(pool-metrics["equal_station_date_candidate_minus_b_crps_f"])>1e-9:
        raise ValueError("pooled score differs")
    secondary_by_station=station_stats(saved,"secondary_delta_48_f")
    secondary_band={
        band:grouped([r for r in saved if r["time_band"]==band],"secondary_delta_48_f")
        for band in ("morning","midday","late")
    }
    secondary_coverage=[]
    baseline_coverage=[]
    for r in saved:
        mu=float(r["ref48_location_f"]);scale=float(r["b_scale_f"])
        skew=float(r["selected_skew"]); label=float(r["label_max_temp_f"])
        secondary_coverage.append(int(
            mu-math.log(19)*scale*(1+skew) <= label <=
            mu+math.log(19)*scale*(1-skew)
        ))
        baseline_coverage.append(int(
            mu-math.log(19)*scale <= label <= mu+math.log(19)*scale
        ))
    report={
        "verdict":"SAVED_OUTPUT_ARITHMETIC_AND_CHRONOLOGY_PASS",
        "scored_predictions_sha256":sha(OUT/"predictions.csv.gz"),
        "test_keys":count,"frozen_fold_count":len(folds),
        "unique_station_dates":len({(r["station"],r["event_local_date"]) for r in saved}),
        "maximum_scoring_differences_f":maximum,
        "pooled_candidate_minus_B_crps_f":pool,
        "primary_nongating_7observed_day_block_ci_f":observed_week_ci(saved,"delta_crps_f"),
        "secondary_48_plus_skew_mean_crps_f":grouped(saved,"secondary_ref48_skew_crps_f"),
        "secondary_saved_48_mean_crps_f":grouped(saved,"ref48_crps_f"),
        "secondary_minus_saved_48_crps_f":grouped(saved,"secondary_delta_48_f"),
        "secondary_nongating_7observed_day_block_ci_f":observed_week_ci(saved,"secondary_delta_48_f"),
        "secondary_station_deltas":secondary_by_station,
        "secondary_time_band_deltas":secondary_band,
        "secondary_ref48_central_90pct_coverage":float(np.mean(baseline_coverage)),
        "secondary_ref48_plus_skew_central_90pct_coverage":float(np.mean(secondary_coverage)),
        "secondary_p99_crps_delta_f":float(np.quantile([float(r["secondary_ref48_skew_crps_f"]) for r in saved],.99)-
            np.quantile([float(r["ref48_crps_f"]) for r in saved],.99)),
        "training_refit_performed":False,
        "source_receipt_time_certified":False,
        "future_confirmation":False,
        "external_data_downloaded":False
    }
    (OUT/"SAVED_OUTPUT_AUDIT.json").write_text(json.dumps(report,indent=2,sort_keys=True)+"\n",encoding="utf-8")
    print(json.dumps(report,indent=2,sort_keys=True),flush=True)
    return report


if __name__=="__main__":
    run()
