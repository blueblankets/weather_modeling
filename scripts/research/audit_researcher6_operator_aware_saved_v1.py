"""Independent no-training saved-score, source-time, chronology audit of #72.

Rebuild every B/#55/candidate 40..110F CDF and CRPS using separate
array arithmetic, verify exact source/fold/calendar identities,
the predecision station/civil-hour near-floor feature and saved
negative beta/multiplier arithmetic. It verifies coefficients and
T/V source chronology but does NOT independently refit beta or
certify first-source receipt or exact settlement operator.
"""
from __future__ import annotations
import csv
import gzip
import hashlib
import json
import math
import sys
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo
import numpy as np

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/"scripts/research"))
import audit_researcher6_physical_max_saved_v1 as prior70

ID="researcher6_operator_aware_center_v1"
OUT=ROOT/"reports/research"/ID/"scored"
REGISTRY=ROOT/"experiments/registry"/(ID+".json")
REFERENCE_B=ROOT/"reports/research/full_history_feature_mechanisms_v1/scored/B/predictions.csv.gz"
REFERENCE55=ROOT/"reports/research/researcher6_asymmetric_logistic_v1/scored/predictions.csv.gz"
SOURCE_FOLDS=ROOT/"reports/research/full_history_c1_baseline_v1/scored/folds.json"
SHADOW_SCHEMA=ROOT/"reports/research/full_history_c1_b_shadow_v1/SHADOW_INPUT_SCHEMA.json"
GRID=np.arange(40.,111.,1.)
LOG19=math.log(19)
KEYS=("station","fold_id","event_local_date","decision_time_utc")


def sha(path):
    h=hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda:f.read(1<<20),b""):
            h.update(chunk)
    return h.hexdigest()


def indexed(path):
    result={}
    with gzip.open(path,"rt",newline="",encoding="utf-8") as f:
        for r in csv.DictReader(f):
            key=tuple(r[x] for x in KEYS)
            if key in result:
                raise ValueError("duplicate original B/#55 decision")
            result[key]=r
    if len(result)!=42657:
        raise ValueError("original comparator population incomplete")
    return result


def independent_survival(loc,s,e):
    difference=loc[:,None]-GRID[None,:]
    effective=np.where(difference>0,s[:,None]*(1+e[:,None]),
                       s[:,None]*(1-e[:,None]))
    p=1/(1+np.exp(-np.clip(difference/effective,-40.,40.)))
    if not np.isfinite(p).all() or np.any(np.diff(p,axis=1)>1e-12):
        raise ValueError("CDF not monotone and finite")
    return p


def pooled(rows,col):
    d=defaultdict(lambda:defaultdict(list))
    for r in rows:
        d[r["station"]][r["event_local_date"]].append(float(r[col]))
    if len(d)!=8:
        raise ValueError("not eight stations")
    return float(np.mean([np.mean([np.mean(x) for x in y.values()]) for y in d.values()]))


def run():
    manifest=json.loads((OUT/"manifest.json").read_text(encoding="utf-8"))
    metrics=json.loads((OUT/"metrics.json").read_text(encoding="utf-8"))
    if sha(REGISTRY)!=manifest["preregistered_protocol_sha256"]:
        raise ValueError("prescore #72 registry changed")
    for name,meta in manifest["scored_artifacts"].items():
        p=OUT/name
        if sha(p)!=meta["sha256"] or p.stat().st_size!=meta["bytes"]:
            raise ValueError("one-shot #72 saved artifact changed: "+name)
    if (sha(REFERENCE_B)!=manifest["original_B_pred_sha256"] or
            sha(REFERENCE55)!=manifest["reference_sources"]["55"]):
        raise ValueError("frozen original B or #55 output changed")
    original_b=indexed(REFERENCE_B);original55=indexed(REFERENCE55)
    orig_folds={(x["station"],str(x["fold_id"])):x
                for x in json.loads(SOURCE_FOLDS.read_text(encoding="utf-8"))}
    coefficients=json.loads((OUT/"coefficients.json").read_text(encoding="utf-8"))
    coeff={(x["station"],str(x["fold_id"])):x for x in coefficients}
    if len(coeff)!=28 or len(orig_folds)!=28:
        raise ValueError("not 28 original B station-folds")
    if set(coeff)!=set(orig_folds):
        raise ValueError("source original 28-fold identities differ")
    for key,c in coeff.items():
        original=orig_folds[key]
        dates=sorted(set(original["calibration_dates"]))
        if (len(dates)!=30 or c["T_first20_station_dates"]!=dates[:20] or
                c["V_last10_station_dates"]!=dates[20:] or
                c["original_test_dates"]!=sorted(original["test_dates"]) or
                max(dates)>=min(original["test_dates"]) or
                (datetime.fromisoformat(min(original["test_dates"]))-
                 datetime.fromisoformat(max(dates))).days<2):
            raise RuntimeError("B source original train/validation/test calendar violated")
        if c["selected_multiplier"] not in (0.,.5,1.) or not -2.5<=c["beta_f"]<=0.:
            raise RuntimeError("frozen beta/multiplier outside preregistered range")
        if (c["training"]["active_dates"]<12 or c["validation"]["active_validation_dates"]<6
                or c["validation"]["status"]!="VALIDATION_ACTIVATED"):
            if c["selected_multiplier"]!=0.:
                raise RuntimeError("insufficient support or original validation fallback violated")
        if c["selected_multiplier"]>0 and (
            c["validation"]["selected_mean_delta_to_a0_f"]>-.003 or
            c["validation"]["selected_improved_validation_dates"]<6
        ):
            raise RuntimeError("frozen validation gain gate violated")
    tz=json.loads(SHADOW_SCHEMA.read_text(encoding="utf-8"))["station_timezones"]
    rows=[]
    with gzip.open(OUT/"predictions.csv.gz","rt",newline="",encoding="utf-8") as f:
        for r in csv.DictReader(f):
            key=tuple(r[x] for x in KEYS)
            if key not in original_b or key not in original55:
                raise RuntimeError("extra or duplicated #72 original decision")
            b=original_b.pop(key);p55=original55.pop(key)
            st,fid,day,t=key;fold=coeff[(st,fid)]
            if day not in fold["original_test_dates"]:
                raise RuntimeError("#72 test row outside source-defined original fold")
            timestamp=datetime.fromisoformat(t.replace("Z","+00:00"))
            if timestamp.tzinfo is None:
                raise RuntimeError("source time lacks UTC timezone")
            local=timestamp.astimezone(ZoneInfo(tz[st]))
            hour=local.hour+local.minute/60.+local.second/3600.
            band=next((name for name,start,end in (
                ("morning",5.,9.),("midday",9.,14.),("late",14.,19.000001)
            ) if start<=hour<end),None)
            if (band!=r["time_band"] or band!=p55["time_band"] or
                    float(r["original_55_skew"])!=float(p55["selected_skew"])):
                raise RuntimeError("station civil-clock band or original #55 signed skew shifted")
            for field,original_val in (
                ("b_location_f",b["candidate_location_f"]),
                ("original_B_scale_f",b["candidate_scale_f"]),
                ("ref55_crps_f",p55["candidate_crps_f"]),
                ("label_max_temp_f",b["label_max_temp_f"])
            ):
                if abs(float(r[field])-float(original_val))>1e-9:
                    raise ValueError("frozen original B/#55 row differs: "+field)
            center=float(r["b_location_f"]);m=float(r["source_max_so_far_f"])
            near=float(np.clip(1-max(0.,center-m)/2.,0.,1.))
            late=float(np.clip((hour-12.)/5.,0.,1.))
            g=near*late
            if (center+1e-8<m or
                    abs(g-float(r["operator_feature_g"]))>1e-12 or
                    abs(float(r["beta_f"])-fold["beta_f"])>1e-12 or
                    abs(float(r["selected_blend"])-fold["selected_multiplier"])>1e-12 or
                    abs(float(r["new_location_f"])-(center+fold["beta_f"]*fold["selected_multiplier"]*g))>1e-9):
                raise RuntimeError("#72 causal as-of operator g and center transformation mismatch")
            rows.append(r)
    if len(rows)!=42657 or original_b or original55:
        raise RuntimeError("not 42,657 exactly original B/#55 decision keys")
    vec=lambda f:np.array([float(r[f]) for r in rows])
    y=vec("label_max_temp_f");mu=vec("b_location_f")
    new_mu=vec("new_location_f");s=vec("original_B_scale_f")
    e=vec("original_55_skew")
    target=(y[:,None]>=GRID[None,:]).astype(float)
    cB=np.sum((independent_survival(mu,s,np.zeros(len(rows)))-target)**2,axis=1)
    c55=np.sum((independent_survival(mu,s,e)-target)**2,axis=1)
    cnew=np.sum((independent_survival(new_mu,s,e)-target)**2,axis=1)
    maximum_err={
        "original_B":float(np.max(abs(cB-vec("b_crps_f")))),
        "original_55":float(np.max(abs(c55-vec("ref55_crps_f")))),
        "new_candidate":float(np.max(abs(cnew-vec("candidate_crps_f"))))
    }
    if any(z>1e-8 for z in maximum_err.values()):
        raise RuntimeError("saved #72 model CRPS was not independently reproducible")
    for model,loc,skew in (("B",mu,np.zeros(len(rows))),("ref55",mu,e),("new",new_mu,e)):
        lower=loc-LOG19*s*(1+skew)
        upper=loc+LOG19*s*(1-skew)
        for col,expected in (
            (model+"_lower_miss",(y<lower).astype(int)),
            (model+"_upper_miss",(y>upper).astype(int)),
            (model+"_90_covered",((y>=lower)&(y<=upper)).astype(int))
        ):
            if np.max(abs(vec(col)-expected))>0:
                raise RuntimeError("saved #72 interval arithmetic mismatch: "+col)
    if (abs(pooled(rows,"delta_B_crps_f")-metrics["new_minus_B_crps_f"])>1e-9 or
            abs(pooled(rows,"delta_55_crps_f")-metrics["new_minus_55_crps_f"])>1e-9):
        raise RuntimeError("original station/date proper-score aggregation mismatch")
    result={
        "experiment_id":ID,
        "verdict":"SAVED_72_ORIGINAL_B_55_CHRONO_OPERATOR_ARITHMETIC_PASS",
        "saved_prediction_sha256":sha(OUT/"predictions.csv.gz"),
        "saved_coefficients_sha256":sha(OUT/"coefficients.json"),
        "registered_protocol_sha256":sha(REGISTRY),
        "max_proper_score_reconstruction_errors_f":maximum_err,
        "original_decisions":len(rows),"original_folds":len(coeff),
        "original_station_dates":len({(r["station"],r["event_local_date"]) for r in rows}),
        "new_minus_B_crps_f":pooled(rows,"delta_B_crps_f"),
        "new_minus_55_crps_f":pooled(rows,"delta_55_crps_f"),
        "non_gating_7observed_date_CI_vs_B":prior70.week_ci(rows,"delta_B_crps_f"),
        "non_gating_7observed_date_CI_vs_55":prior70.week_ci(rows,"delta_55_crps_f"),
        "coverage_B":float(np.mean(vec("B_90_covered"))),
        "coverage_55":float(np.mean(vec("ref55_90_covered"))),
        "coverage_new":float(np.mean(vec("new_90_covered"))),
        "no_training_replay":True,
        "no_external_weather_download":True,
        "original_source_issuance_received_certified":False,
        "exact_settlement_operator_bound":False,
        "independent_chronological_confirmation":False,
        "model_live_inference_enabled":False
    }
    (OUT/"SAVED_OUTPUT_AUDIT.json").write_text(json.dumps(result,sort_keys=True,indent=2)+"\n",encoding="utf-8")
    print(json.dumps(result,sort_keys=True,indent=2),flush=True)
    return result


if __name__=="__main__":
    run()
