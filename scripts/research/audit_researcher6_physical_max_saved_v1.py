"""Independent arithmetic/chronology/source-operator audit of saved #70 score.

Never retrains R5, B, #55 or #48 and never replays any scored candidate.
Independently rebuilds the CDF for max(as-of observed high, latent #55)
from the archived row parameters, checks exactly every original B/#55 key,
source floor validity, full 40..110F CRPS, two-sided empirical intervals,
per-station/date mean, original #55 chronological fit coefficient and
non-gating serial 7-observed-day bootstrap. The raw source itself was
SHA-validated from clean Stage1/B panel in the prescore scorer.
"""
from __future__ import annotations
import csv
import gzip
import hashlib
import json
import math
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo
import numpy as np

ROOT=Path(__file__).resolve().parents[2]
ID="researcher6_physical_max_censor_v1"
OUT=ROOT/"reports/research"/ID/"scored"
REGISTRY=ROOT/"experiments/registry"/(ID+".json")
REF_B=ROOT/"reports/research/full_history_feature_mechanisms_v1/scored/B/predictions.csv.gz"
REF55=ROOT/"reports/research/researcher6_asymmetric_logistic_v1/scored/predictions.csv.gz"
COEF55=ROOT/"reports/research/researcher6_asymmetric_logistic_v1/scored/coefficients.json"
FOLDS=ROOT/"reports/research/full_history_c1_baseline_v1/scored/folds.json"
SCHEMA=ROOT/"reports/research/full_history_c1_b_shadow_v1/SHADOW_INPUT_SCHEMA.json"
GRID=np.arange(40.,111.,1.)
LOG19=math.log(19)
KEYS=("station","fold_id","event_local_date","decision_time_utc")


def sha(path):
    h=hashlib.sha256()
    with path.open("rb") as f:
        for part in iter(lambda:f.read(1<<20),b""):
            h.update(part)
    return h.hexdigest()


def index(path):
    d={}
    with gzip.open(path,"rt",encoding="utf-8",newline="") as f:
        for r in csv.DictReader(f):
            key=tuple(r[x] for x in KEYS)
            if key in d:
                raise ValueError("duplicate frozen prediction")
            d[key]=r
    if len(d)!=42657:
        raise ValueError("wrong original B/#55 saved row count")
    return d


def survival(label,mu,s,e,m):
    diff=mu[:,None]-GRID[None,:]
    denom=np.where(diff>0,s[:,None]*(1+e[:,None]),s[:,None]*(1-e[:,None]))
    prior=1/(1+np.exp(-np.clip(diff/denom,-40,40)))
    candidate=np.maximum(prior,(GRID[None,:]<=m[:,None]).astype(float))
    target=(label[:,None]>=GRID[None,:]).astype(float)
    if np.any(np.diff(candidate,axis=1)>1e-12):
        raise ValueError("nonmonotone censored distribution")
    return prior,candidate,target


def mean(rows,field):
    grouped=defaultdict(lambda:defaultdict(list))
    for r in rows:
        grouped[r["station"]][r["event_local_date"]].append(float(r[field]))
    if len(grouped)!=8:
        raise ValueError("original station count not eight")
    return float(np.mean([np.mean([np.mean(v) for v in days.values()]) for days in grouped.values()]))


def week_ci(rows,field,draws=3000):
    dated=defaultdict(lambda:defaultdict(list))
    for r in rows:
        dated[r["station"]][r["event_local_date"]].append(float(r[field]))
    rng=np.random.default_rng(20261103)
    result=np.zeros(draws)
    for st,days in sorted(dated.items()):
        values=np.array([np.mean(days[k]) for k in sorted(days)])
        n=len(values)
        if n<14: raise RuntimeError("less than two weekly blocks")
        starts=rng.integers(0,n-6,size=(draws,math.ceil(n/7)))
        idx=(starts[:,:,None]+np.arange(7)[None,None,:]).reshape(draws,-1)[:,:n]
        result+=np.mean(values[idx],axis=1)/8
    return [float(x) for x in np.quantile(result,[.025,.975])]


def run():
    manifest=json.loads((OUT/"manifest.json").read_text(encoding="utf-8"))
    metrics=json.loads((OUT/"metrics.json").read_text(encoding="utf-8"))
    if sha(REGISTRY)!=manifest["registered_protocol_sha256"]:
        raise RuntimeError("prescore registry source bytes changed")
    for name,meta in manifest["artifacts"].items():
        p=OUT/name
        if sha(p)!=meta["sha256"] or p.stat().st_size!=meta["bytes"]:
            raise RuntimeError("one-shot candidate score artifact altered")
    if sha(REF_B)!=manifest["original_B_pred_sha256"] or sha(REF55)!=manifest["original_55_sha256"]:
        raise RuntimeError("immutable B/#55 source reference byte mismatch")
    source_b=index(REF_B);source55=index(REF55)
    original_folds={(r["station"],str(r["fold_id"])):r
                    for r in json.loads(FOLDS.read_text(encoding="utf-8"))}
    shape={(r["station"],str(r["fold_id"])):r
           for r in json.loads(COEF55.read_text(encoding="utf-8"))}
    if len(original_folds)!=len(shape) or len(original_folds)!=28:
        raise RuntimeError("original #55 28-fold state differs from source")
    timezone=json.loads(SCHEMA.read_text(encoding="utf-8"))["station_timezones"]
    rows=[]
    with gzip.open(OUT/"predictions.csv.gz","rt",encoding="utf-8",newline="") as f:
        for r in csv.DictReader(f):
            key=tuple(r[x] for x in KEYS)
            if key not in source_b or key not in source55:
                raise RuntimeError("new score has an unknown original key")
            b=source_b.pop(key);p55=source55.pop(key)
            st,fid,day,t=key
            fold=original_folds[(st,fid)];fit=shape[(st,fid)]
            if (day not in fold["test_dates"] or
                    max(fold["calibration_dates"])>=min(fold["test_dates"]) or
                    (datetime.fromisoformat(min(fold["test_dates"]))-
                     datetime.fromisoformat(max(fold["calibration_dates"]))).days<2):
                raise RuntimeError("test label preceded original #55 calibration or embargo")
            instant=datetime.fromisoformat(t.replace("Z","+00:00"))
            if instant.tzinfo is None:
                raise RuntimeError("source event time not timezone bound")
            civil=instant.astimezone(ZoneInfo(timezone[st])).strftime("%H:%M")
            band=next((b for b,lo,hi in (("morning","05:00","09:00"),("midday","09:00","14:00"),
                         ("late","14:00","19:01")) if lo<=civil<hi),None)
            if (band is None or band!=r["time_band"] or
                    band!=p55["time_band"] or
                    float(fit["bands"][band]["skew"])!=float(r["original_55_skew"])):
                raise RuntimeError("local time band or earlier fitted #55 skew changed")
            if any(abs(float(r[field])-float(value))>1e-9 for field,value in (
                ("b_location_f",b["candidate_location_f"]),
                ("b_scale_f",b["candidate_scale_f"]),
                ("label_max_temp_f",b["label_max_temp_f"]),
                ("original_55_skew",p55["selected_skew"]),
                ("ref55_crps_f",p55["candidate_crps_f"]),
                ("b_crps_f",b["candidate_crps_degf"])
            )):
                raise RuntimeError("original B/#55 location/label/scale/proper-score altered")
            if float(r["b_location_f"])+1e-8<float(r["source_max_so_far_f"]):
                raise RuntimeError("observed source physical maximum exceeds B clipped center")
            rows.append(r)
    if len(rows)!=42657 or source_b or source55:
        raise RuntimeError("not original 42,657-key population")
    vec=lambda col:np.array([float(r[col]) for r in rows])
    y=vec("label_max_temp_f");mu=vec("b_location_f");s=vec("b_scale_f")
    e=vec("original_55_skew");m=vec("source_max_so_far_f")
    prior,new,target=survival(y,mu,s,e,m)
    c55=np.sum((prior-target)**2,axis=1)
    cb=np.sum(((1/(1+np.exp(-np.clip((mu[:,None]-GRID[None,:])/s[:,None],-40,40))))-target)**2,axis=1)
    cnew=np.sum((new-target)**2,axis=1)
    error={
        "B":float(np.max(abs(cb-vec("b_crps_f")))),
        "55":float(np.max(abs(c55-vec("ref55_crps_f")))),
        "candidate":float(np.max(abs(cnew-vec("new_crps_f"))))
    }
    if any(x>1e-8 for x in error.values()):
        raise RuntimeError("independent source model scoring mismatch: "+str(error))
    modified=np.sum(new!=prior,axis=1)
    physical=(GRID[None,:]<=m[:,None])
    threshold_contradiction=np.any(physical&(y[:,None]<GRID[None,:]),axis=1)
    low=np.maximum(m,mu-LOG19*s*(1+e));high=np.maximum(m,mu+LOG19*s*(1-e))
    for col,calculated in (
        ("modified_threshold_cells",modified),
        ("label_below_observed_max",(y+1e-12<m).astype(int)),
        ("threshold_floor_contradiction",threshold_contradiction.astype(int)),
        ("new_lower_miss",(y<low).astype(int)),
        ("new_upper_miss",(y>high).astype(int)),
        ("new_90_covered",((y>=low)&(y<=high)).astype(int))
    ):
        if np.max(abs(vec(col)-calculated))>0:
            raise RuntimeError("physical support/coverage audit mismatch "+col)
    if np.max(abs(high-low-vec("new_90_width_f")))>1e-9:
        raise RuntimeError("physical distribution interval widths changed")
    if abs(mean(rows,"delta_to_B_crps_f")-metrics["new_minus_B_crps_f"])>1e-9:
        raise RuntimeError("saved station/date B CRPS aggregation changed")
    if abs(mean(rows,"delta_to_55_crps_f")-metrics["new_minus_55_crps_f"])>1e-9:
        raise RuntimeError("saved station/date #55 CRPS aggregation changed")
    report={
        "experiment_id":ID,"verdict":"SAVED_CENSORED_B55_SOURCE_CHRONO_COVERAGE_ARITHMETIC_PASS",
        "score_sha256":sha(OUT/"predictions.csv.gz"),
        "metric_sha256":sha(OUT/"metrics.json"),
        "source_55_coefficients_sha256":sha(COEF55),
        "original_folds":len(shape),"original_decisions":len(rows),
        "station_dates":len({(r["station"],r["event_local_date"]) for r in rows}),
        "max_saved_score_error_f":error,
        "new_minus_B_crps_f":mean(rows,"delta_to_B_crps_f"),
        "new_minus_55_crps_f":mean(rows,"delta_to_55_crps_f"),
        "non_gating_seven_observed_date_CI_vs_B":week_ci(rows,"delta_to_B_crps_f"),
        "non_gating_seven_observed_date_CI_vs_55":week_ci(rows,"delta_to_55_crps_f"),
        "source_ACIS_label_below_max_fraction":float(np.mean(y<m)),
        "integer_grid_floor_contradiction_fraction":float(np.mean(threshold_contradiction)),
        "physical_threshold_cells_modified":int(np.sum(modified)),
        "no_model_refit":True,"no_weather_data_download":True,
        "source_first_public_receipts_certified":False,
        "exact_settlement_operator_bound":False,
        "fresh_chronological_confirmation":False
    }
    (OUT/"SAVED_OUTPUT_AUDIT.json").write_text(json.dumps(report,indent=2,sort_keys=True)+"\n",encoding="utf-8")
    print(json.dumps(report,indent=2,sort_keys=True),flush=True)
    return report


if __name__=="__main__":
    run()
