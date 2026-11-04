"""Training-free verification of registered #60 saved rows and 7-day sensitivity.

Performs independent numpy logistic calculations, exact B/#55/#48 frozen
key joins, true 30 -> 20+10 date chronology, saved coefficient integrity,
proper-score and empirical one-sided tail reconstruction. Does NOT retrain,
download weather, or claim any new unseen chronological confirmation.
"""
from __future__ import annotations
import csv
import gzip
import hashlib
import json
import math
from collections import defaultdict
from datetime import date,datetime
from pathlib import Path
from zoneinfo import ZoneInfo
import numpy as np

ROOT=Path(__file__).resolve().parents[2]
EXPERIMENT="researcher6_split_tail_coverage_v1"
OUT=ROOT/"reports/research"/EXPERIMENT/"scored"
REGISTRY=ROOT/"experiments/registry"/(EXPERIMENT+".json")
B=ROOT/"reports/research/full_history_feature_mechanisms_v1/scored/B/predictions.csv.gz"
REF55=ROOT/"reports/research/researcher6_asymmetric_logistic_v1/scored/predictions.csv.gz"
REF48=ROOT/"reports/research/researcher6_prequential_residual_v1/scored/predictions.csv.gz"
FOLDS=ROOT/"reports/research/full_history_c1_baseline_v1/scored/folds.json"
SCHEMA=ROOT/"reports/research/full_history_c1_b_shadow_v1/SHADOW_INPUT_SCHEMA.json"
GRID=np.arange(40.,111.,1.)
KEYS=("station","fold_id","event_local_date","decision_time_utc")
LOG19=math.log(19)


def sha(p):
    h=hashlib.sha256()
    with p.open("rb") as file:
        for chunk in iter(lambda:file.read(1<<20),b""):
            h.update(chunk)
    return h.hexdigest()


def csv_rows(path):
    with gzip.open(path,"rt",encoding="utf-8",newline="") as f:
        yield from csv.DictReader(f)


def indexed(path):
    d={}
    for r in csv_rows(path):
        key=tuple(r[k] for k in KEYS)
        if key in d:
            raise ValueError("duplicate immutable comparator row")
        d[key]=r
    return d


def crps_vec(label,mu,scale,skew,lower,upper):
    """Self-contained vectorized temperature-grid CRPS; not trainer routine."""
    diff=mu[:,None]-GRID[None,:]
    lower_denom=scale*(1+skew)*lower
    upper_denom=scale*(1-skew)*upper
    effective=np.where(diff>0,lower_denom[:,None],upper_denom[:,None])
    p=1/(1+np.exp(-np.clip(diff/effective,-40.,40.)))
    if not np.isfinite(p).all() or np.any(np.diff(p,axis=1)>1e-12):
        raise ValueError("invalid survival")
    target=(label[:,None]>=GRID[None,:]).astype(float)
    return np.sum((p-target)**2,axis=1)


def weekly_ci(rows,field,draws=3000):
    groups=defaultdict(lambda:defaultdict(list))
    for r in rows:
        groups[r["station"]][r["event_local_date"]].append(float(r[field]))
    if len(groups)!=8:
        raise ValueError("non-eight-station calendar bootstrap")
    random=np.random.default_rng(20261103)
    estimates=np.zeros(draws)
    for st,dated in sorted(groups.items()):
        values=np.array([np.mean(dated[d]) for d in sorted(dated)],dtype=float)
        n=len(values)
        if n<14:
            raise ValueError("under 14 station dates")
        starts=random.integers(0,n-6,size=(draws,math.ceil(n/7)))
        idx=(starts[:,:,None]+np.arange(7)[None,None,:]).reshape(draws,-1)[:,:n]
        estimates+=values[idx].mean(axis=1)/8
    return [float(x) for x in np.quantile(estimates,[.025,.975])]


def pooled(rows,field):
    groups=defaultdict(lambda:defaultdict(list))
    for r in rows:
        groups[r["station"]][r["event_local_date"]].append(float(r[field]))
    if len(groups)!=8:
        raise ValueError("non-eight-station date mean")
    return float(np.mean([np.mean([np.mean(v) for v in dates.values()])
                          for dates in groups.values()]))


def run():
    manifest=json.loads((OUT/"manifest.json").read_text(encoding="utf-8"))
    metrics=json.loads((OUT/"metrics.json").read_text(encoding="utf-8"))
    if sha(REGISTRY)!=manifest["frozen_registry_sha256"]:
        raise ValueError("candidate registry differs from score freeze")
    for name,meta in manifest["artifacts"].items():
        path=OUT/name
        if sha(path)!=meta["sha256"] or path.stat().st_size!=meta["bytes"]:
            raise ValueError("candidate scored output no longer immutable: "+name)
    for path,key in [(B,"frozen_B_sha256"),(REF55,"ref55_sha256"),(REF48,"ref48_sha256")]:
        if sha(path)!=manifest[key]:
            raise ValueError("frozen comparator bytes changed: "+str(path))
    immutable_B=indexed(B);immutable_55=indexed(REF55);immutable_48=indexed(REF48)
    coeffs=json.loads((OUT/"coefficients.json").read_text(encoding="utf-8"))
    orig_folds={(r["station"],str(r["fold_id"])):r
                for r in json.loads(FOLDS.read_text(encoding="utf-8"))}
    if len(orig_folds)!=28 or len(coeffs)!=28:
        raise ValueError("source fold count mismatch")
    state={}
    for f in coeffs:
        key=(f["station"],str(f["fold_id"]))
        if key not in orig_folds or key in state:
            raise ValueError("unknown/duplicate frozen fold")
        expected=sorted(orig_folds[key]["calibration_dates"])
        if (expected!=f["calibration_dates"] or
                sorted(f["shape_first_20_cal_dates"])!=expected[:20] or
                sorted(f["tail_last_10_cal_dates"])!=expected[20:] or
                set(f["shape_first_20_cal_dates"])&set(f["tail_last_10_cal_dates"])):
            raise ValueError("chronological split does not exactly match source fold")
        if max(expected)>=min(f["test_dates"]) or sorted(f["test_dates"])!=sorted(orig_folds[key]["test_dates"]):
            raise ValueError("calibration/test fold leaked or altered")
        for band,params in f["bands"].items():
            if params["skew"] not in (-.45,-.30,-.15,0.,.15,.30,.45):
                raise ValueError("skew not selected from frozen grid")
            if (params["lower_factor"] not in (1.,1.1,1.2,1.35,1.5,1.75,2.) or
                    params["upper_factor"] not in (1.,1.1,1.2,1.35,1.5,1.75,2.)):
                raise ValueError("width not selected from frozen grid")
            if params["shape_first_dates"]>20 or params["tail_second_dates"]>10:
                raise ValueError("calibration support exceeds registered dates")
            if params["shape_first_dates"]<15 or params["tail_second_dates"]<7:
                if not (params["skew"]==0. and params["lower_factor"]==params["upper_factor"]==1.):
                    raise ValueError("minimum date support fallback violated")
            if params["tail_fitted_date_range"] is not None and not (
                min(expected[20:])<=params["tail_fitted_date_range"][0]<=
                params["tail_fitted_date_range"][1]<=max(expected[20:])
            ):
                raise ValueError("tail fit dates outside later ten source dates")
        state[key]=f
    schema=json.loads(SCHEMA.read_text(encoding="utf-8"))
    zones=schema["station_timezones"]
    rows=list(csv_rows(OUT/"predictions.csv.gz"))
    if len(rows)!=42657 or len(immutable_B)!=42657 or len(immutable_55)!=42657 or len(immutable_48)!=42657:
        raise ValueError("test decision count changed")
    original55_skews=[]
    for r in rows:
        key=tuple(r[k] for k in KEYS)
        if key not in immutable_B or key not in immutable_55 or key not in immutable_48:
            raise ValueError("extra/duplicate/unknown test decision")
        b=immutable_B.pop(key);p55=immutable_55.pop(key);p48=immutable_48.pop(key)
        if (abs(float(r["b_location_f"])-float(b["candidate_location_f"]))>1e-9 or
                abs(float(r["b_scale_f"])-float(b["candidate_scale_f"]))>1e-9 or
                abs(float(r["label_max_temp_f"])-float(b["label_max_temp_f"]))>1e-9 or
                abs(float(r["label_max_temp_f"])-float(p55["label_max_temp_f"]))>1e-9 or
                abs(float(r["label_max_temp_f"])-float(p48["label_max_temp_f"]))>1e-9 or
                abs(float(r["ref55_crps_f"])-float(p55["candidate_crps_f"]))>1e-9 or
                abs(float(r["ref48_location_f"])-float(p48["candidate_location_f"]))>1e-9):
            raise ValueError("B/#55/#48 source identity differs")
        original55_skews.append(float(p55["selected_skew"]))
        fold=state[key[:2]]
        if r["event_local_date"] not in fold["test_dates"]:
            raise ValueError("test date outside original fold")
        instant=datetime.fromisoformat(r["decision_time_utc"].replace("Z","+00:00"))
        if instant.tzinfo is None:
            raise ValueError("naive test decision time")
        clock=instant.astimezone(ZoneInfo(zones[r["station"]])).strftime("%H:%M")
        possible=[band for band,start,end in (("morning","05:00","09:00"),
                    ("midday","09:00","14:00"),("late","14:00","19:01")) if start<=clock<end]
        if len(possible)!=1 or possible[0]!=r["time_band"]:
            raise ValueError("original civil-local band not preserved")
        par=fold["bands"][r["time_band"]]
        if (float(r["selected_skew"])!=par["skew"] or
                float(r["lower_factor"])!=par["lower_factor"] or
                float(r["upper_factor"])!=par["upper_factor"]):
            raise ValueError("candidate test-time coefficient differs from calibration state")
    if immutable_B or immutable_55 or immutable_48:
        raise ValueError("not exactly original full frozen test key universe")
    get=lambda name:np.asarray([float(r[name]) for r in rows],dtype=float)
    y=get("label_max_temp_f");mu=get("b_location_f");s=get("b_scale_f")
    e=get("selected_skew");low=get("lower_factor");up=get("upper_factor")
    calcB=crps_vec(y,mu,s,np.zeros(len(y)),np.ones(len(y)),np.ones(len(y)))
    calcNew=crps_vec(y,mu,s,e,low,up)
    calc48=crps_vec(y,get("ref48_location_f"),s,e,low,up)
    errors={
        "B":float(np.max(abs(calcB-get("b_crps_f")))),
        "new":float(np.max(abs(calcNew-get("new_crps_f")))),
        "secondary_48":float(np.max(abs(calc48-get("ref48_plus_new_shape_crps_f"))))
    }
    if any(v>1e-8 for v in errors.values()):
        raise ValueError("independent CRPS reconstruction changed: "+str(errors))
    lo=mu-LOG19*s*(1+e)*low;hi=mu+LOG19*s*(1-e)*up
    B_lo=mu-LOG19*s;B_hi=mu+LOG19*s
    old_e=np.asarray(original55_skews,dtype=float)
    old_lo=mu-LOG19*s*(1+old_e);old_hi=mu+LOG19*s*(1-old_e)
    for stem,L,U in (("new",lo,hi),("B",B_lo,B_hi),("ref55",old_lo,old_hi)):
        lowmiss=(y<L).astype(int)
        upmiss=(y>U).astype(int)
        covered=((y>=L)&(y<=U)).astype(int)
        for k,vals in ((f"{stem}_lower_miss",lowmiss),(f"{stem}_upper_miss",upmiss),
                       (f"{stem}_90_covered",covered)):
            if np.max(abs(vals-get(k)))>0:
                raise ValueError("saved empirical tail coverage mismatch: "+k)
    if np.max(abs(hi-lo-get("new_90_width_f")))>1e-9:
        raise ValueError("saved 90% interval width mismatch")
    for row in rows:
        if int(row["ref55_90_covered"]) != 1-int(row["ref55_lower_miss"])-int(row["ref55_upper_miss"]):
            raise ValueError("#55 saved interval indicators inconsistent")
        if abs(float(row["delta_to_B_crps_f"])-(float(row["new_crps_f"])-float(row["b_crps_f"])))>1e-8:
            raise ValueError("row paired B CRPS delta inconsistent")
    paired=pooled(rows,"delta_to_B_crps_f")
    prior=pooled(rows,"delta_to_55_crps_f")
    if (abs(paired-metrics["delta_vs_B_crps_f"])>1e-8 or
            abs(prior-metrics["delta_vs_55_crps_f"])>1e-8):
        raise ValueError("station/date pooled score mismatch")
    report={
        "verdict":"SAVED_OUTPUT_ARITHMETIC_CHRONOLOGY_COVERAGE_PASS",
        "experiment_id":EXPERIMENT,"training_refit":False,
        "scored_prediction_sha256":sha(OUT/"predictions.csv.gz"),
        "scored_metrics_sha256":sha(OUT/"metrics.json"),
        "original_B_sha256":manifest["frozen_B_sha256"],
        "source_certified":False,"authentic_future_confirmation":False,
        "external_weather_data_downloaded":False,
        "keys":len(rows),"folds":len(state),
        "station_dates":len({(r["station"],r["event_local_date"]) for r in rows}),
        "CRPS_max_row_absolute_deviation":errors,
        "primary_paired_CRPS_delta_f":paired,
        "prior55_paired_CRPS_delta_f":prior,
        "primary_non_gating_7observed_day_block_CI":weekly_ci(rows,"delta_to_B_crps_f"),
        "prior55_non_gating_7observed_day_block_CI":weekly_ci(rows,"delta_to_55_crps_f"),
        "central90_B":float(np.mean(get("B_90_covered"))),
        "central90_55":float(np.mean(get("ref55_90_covered"))),
        "central90_candidate":float(np.mean(get("new_90_covered")))
    }
    (OUT/"SAVED_OUTPUT_AUDIT.json").write_text(json.dumps(report,sort_keys=True,indent=2)+"\n",encoding="utf-8")
    print(json.dumps(report,sort_keys=True,indent=2),flush=True)
    return report


if __name__=="__main__":
    run()
