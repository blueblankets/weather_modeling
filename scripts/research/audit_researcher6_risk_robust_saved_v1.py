"""Training-free immutable #61 shape result, chronology and probability audit.

Independently recomputes B/#61/#48 proper scores using the separate
training-free #60 score verifier, then checks #55 frozen reference, 30-day
three-block calibration, chosen objective/coverage guard, decision band,
central-90% lower/upper misses and saved metric identities. No refit.
"""
from __future__ import annotations
import csv
import gzip
import hashlib
import json
import math
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo
import numpy as np

ROOT=Path(__file__).resolve().parents[2]
ID="researcher6_risk_robust_skew_v1"
OUT=ROOT/"reports/research"/ID/"scored"
REGISTRY=ROOT/"experiments/registry"/(ID+".json")
BASE=ROOT/"reports/research/full_history_feature_mechanisms_v1/scored/B/predictions.csv.gz"
REF55=ROOT/"reports/research/researcher6_asymmetric_logistic_v1/scored/predictions.csv.gz"
REF48=ROOT/"reports/research/researcher6_prequential_residual_v1/scored/predictions.csv.gz"
FOLDS=ROOT/"reports/research/full_history_c1_baseline_v1/scored/folds.json"
SCHEMA=ROOT/"reports/research/full_history_c1_b_shadow_v1/SHADOW_INPUT_SCHEMA.json"
KEYS=("station","fold_id","event_local_date","decision_time_utc")
GRID=np.arange(40.,111.,1.)
LOG19=math.log(19)


def sha(path):
    h=hashlib.sha256()
    with path.open("rb") as f:
        for x in iter(lambda:f.read(1<<20),b""):
            h.update(x)
    return h.hexdigest()


def source_index(path):
    with gzip.open(path,"rt",encoding="utf-8",newline="") as f:
        rows=list(csv.DictReader(f))
    result={}
    for r in rows:
        key=tuple(r[k] for k in KEYS)
        if key in result:
            raise ValueError("duplicate original test decision")
        result[key]=r
    return result


def grid_crps(y,mu,scale,e):
    diff=mu[:,None]-GRID[None,:]
    div=np.where(diff>0,scale[:,None]*(1+e[:,None]),scale[:,None]*(1-e[:,None]))
    p=1/(1+np.exp(-np.clip(diff/div,-40,40)))
    if not np.isfinite(p).all() or np.any(np.diff(p,axis=1)>1e-12):
        raise ValueError("invalid candidate survival probabilities")
    return np.sum((p-(y[:,None]>=GRID[None,:]))**2,axis=1)


def stationary_week_ci(rows,field,draws=3000):
    groups={}
    for row in rows:
        groups.setdefault(row["station"],{}).setdefault(row["event_local_date"],[]).append(float(row[field]))
    if len(groups)!=8:
        raise ValueError("not complete eight-station universe")
    random=np.random.default_rng(20261103)
    estimates=np.zeros(draws)
    for st,dated in sorted(groups.items()):
        vals=np.asarray([np.mean(dated[date]) for date in sorted(dated)],dtype=float)
        n=len(vals)
        if n<14:
            raise ValueError("no chronological calendar support")
        starts=random.integers(0,n-6,size=(draws,math.ceil(n/7)))
        idx=(starts[:,:,None]+np.arange(7)[None,None,:]).reshape(draws,-1)[:,:n]
        estimates+=np.mean(vals[idx],axis=1)/8
    return [float(x) for x in np.quantile(estimates,[.025,.975])]


def grouped_mean(rows,field):
    groups={}
    for r in rows:
        groups.setdefault(r["station"],{}).setdefault(r["event_local_date"],[]).append(float(r[field]))
    return float(np.mean([np.mean([np.mean(v) for v in dates.values()])
                          for dates in groups.values()]))


def run():
    manifest=json.loads((OUT/"manifest.json").read_text(encoding="utf-8"))
    metrics=json.loads((OUT/"metrics.json").read_text(encoding="utf-8"))
    if sha(REGISTRY)!=manifest["registration_sha256"]:
        raise ValueError("registered experiment hash changed")
    for name,meta in manifest["artifacts"].items():
        p=OUT/name
        if sha(p)!=meta["sha256"] or p.stat().st_size!=meta["bytes"]:
            raise ValueError("scored model artifact altered after prediction: "+name)
    for p,key in ((BASE,"frozen_B_sha256"),(REF55,"ref55_sha256"),(REF48,"ref48_sha256")):
        if sha(p)!=manifest[key]:
            raise ValueError("frozen comparator SHA changed")
    original=source_index(BASE)
    ref55=source_index(REF55)
    ref48=source_index(REF48)
    original_folds={
        (r["station"],str(r["fold_id"])):r
        for r in json.loads(FOLDS.read_text(encoding="utf-8"))
    }
    coeffs=json.loads((OUT/"coefficients.json").read_text(encoding="utf-8"))
    if len(coeffs)!=28 or len(original_folds)!=28:
        raise ValueError("not 28 frozen folds")
    by_fold={}
    for x in coeffs:
        key=(x["station"],str(x["fold_id"]))
        if key in by_fold or key not in original_folds:
            raise ValueError("unexpected/duplicate calibration fold")
        expected=sorted(original_folds[key]["calibration_dates"])
        blocks=x["calibration_three_10date_blocks"]
        if (x["calibration_dates"]!=expected or
                blocks!=[expected[0:10],expected[10:20],expected[20:30]] or
                x["test_dates"]!=sorted(original_folds[key]["test_dates"]) or
                max(expected)>=min(x["test_dates"])):
            raise ValueError("source-defined calendar partition/chronology altered")
        for band,v in x["bands"].items():
            e=v["skew"];cal=v["calibration"]
            if e not in (-.45,-.30,-.15,0.,.15,.30,.45):
                raise ValueError("new skew outside frozen grid")
            if cal["status"].startswith("B_FALLBACK"):
                if e!=0. or (cal["band_dates"]>=21 and min(cal["dates_per_block"])>=7):
                    raise ValueError("incorrect B fallback")
            else:
                if cal["band_dates"]<21 or min(cal["dates_per_block"])<7:
                    raise ValueError("unmet independent-date minimum")
                bcoverage=cal["selected_calibration_B_coverage"]
                values=cal["scores_by_skew"]
                eligible=[p for p in (-.45,-.30,-.15,0.,.15,.30,.45)
                          if values[str(p)]["central90_calibration_coverage"]>=bcoverage-.005-1e-12]
                if not 0. in eligible or cal["eligible_skews"]!=eligible:
                    raise ValueError("wrong eligible coverage guard membership")
                if e!=min(eligible,key=lambda p:(values[str(p)]["objective_f"],abs(p),p)):
                    raise ValueError("score-selected skew not minimum preregistered objective")
                if cal["selected_calibration_coverage"]<bcoverage-.005-1e-12:
                    raise ValueError("new skew failed calibration coverage guard")
        by_fold[key]=x
    rows=list(source_index(OUT/"predictions.csv.gz").values())
    if len(rows)!=42657 or len(original)!=42657 or len(ref55)!=42657 or len(ref48)!=42657:
        raise ValueError("missing full 42,657 score universe")
    tz=json.loads(SCHEMA.read_text(encoding="utf-8"))["station_timezones"]
    historical55_e=[]
    for r in rows:
        key=tuple(r[k] for k in KEYS)
        if key not in original or key not in ref55 or key not in ref48:
            raise ValueError("unknown or duplicate B/#55/#48 key")
        b=original.pop(key);v55=ref55.pop(key);v48=ref48.pop(key)
        if (abs(float(r["b_location_f"])-float(b["candidate_location_f"]))>1e-9 or
                abs(float(r["b_scale_f"])-float(b["candidate_scale_f"]))>1e-9 or
                abs(float(r["label_max_temp_f"])-float(b["label_max_temp_f"]))>1e-9 or
                abs(float(r["label_max_temp_f"])-float(v55["label_max_temp_f"]))>1e-9 or
                abs(float(r["label_max_temp_f"])-float(v48["label_max_temp_f"]))>1e-9 or
                abs(float(r["ref55_crps_f"])-float(v55["candidate_crps_f"]))>1e-9 or
                abs(float(r["ref48_center_f"])-float(v48["candidate_location_f"]))>1e-9):
            raise ValueError("frozen reference row identity mismatch")
        historical55_e.append(float(v55["selected_skew"]))
        original_state=by_fold[key[:2]]
        if r["event_local_date"] not in original_state["test_dates"]:
            raise ValueError("heldout date violates original frozen fold")
        instant=datetime.fromisoformat(r["decision_time_utc"].replace("Z","+00:00"))
        if instant.tzinfo is None:
            raise ValueError("decision lacks timezone")
        civil=instant.astimezone(ZoneInfo(tz[r["station"]])).strftime("%H:%M")
        expected_band=next((name for name,lo,hi in
                           (("morning","05:00","09:00"),("midday","09:00","14:00"),
                            ("late","14:00","19:01")) if lo<=civil<hi),None)
        if expected_band!=r["time_band"] or (
            original_state["bands"][r["time_band"]]["skew"]!=float(r["selected_skew"])
        ):
            raise ValueError("frozen station/clock skew altered at test time")
    if original or ref55 or ref48:
        raise ValueError("frozen original comparator keys not exhausted")
    val=lambda field:np.asarray([float(r[field]) for r in rows],dtype=float)
    y=val("label_max_temp_f");mu=val("b_location_f");scale=val("b_scale_f")
    e=val("selected_skew")
    computed_B=grid_crps(y,mu,scale,np.zeros(len(rows)))
    computed_C=grid_crps(y,mu,scale,e)
    computed48=grid_crps(y,val("ref48_center_f"),scale,e)
    maximum={
        "B":float(np.max(abs(computed_B-val("b_crps_f")))),
        "candidate":float(np.max(abs(computed_C-val("candidate_crps_f")))),
        "secondary_48":float(np.max(abs(computed48-val("ref48_plus_robust_shape_crps_f"))))
    }
    if any(x>1e-8 for x in maximum.values()):
        raise ValueError("independent proper-score reconstruction mismatched: "+str(maximum))
    for name,shape in (("B",np.zeros(len(rows))), ("ref55",np.array(historical55_e)), ("candidate",e)):
        lower=mu-LOG19*scale*(1+shape)
        upper=mu+LOG19*scale*(1-shape)
        for field,expected in (
            (f"{name}_lower_miss",(y<lower).astype(float)),
            (f"{name}_upper_miss",(y>upper).astype(float)),
            (f"{name}_90_covered",((y>=lower)&(y<=upper)).astype(float))
        ):
            if np.max(abs(val(field)-expected))>0:
                raise ValueError("frozen one-sided miss indicator incorrect: "+field)
    width_deviation=float(np.max(abs(val("candidate_90_interval_width_f")-val("B_90_interval_width_f"))))
    if width_deviation>1e-9:
        raise ValueError("B interval width not preserved")
    if abs(grouped_mean(rows,"delta_crps_f")-metrics["delta_vs_B_crps_f"])>1e-9:
        raise ValueError("pooled original B score delta inconsistent")
    report={
        "experiment_id":ID,"verdict":"ORIGINAL_B_55_48_AND_RISK_SHAPE_SAVED_AUDIT_PASS",
        "test_decisions":len(rows),"station_dates":len({(r["station"],r["event_local_date"]) for r in rows}),
        "original_folds":len(by_fold),"score_max_differences_f":maximum,
        "central90_interval_width_max_difference_B_f":width_deviation,
        "new_minus_B_crps_f":grouped_mean(rows,"delta_crps_f"),
        "new_minus_55_crps_f":grouped_mean(rows,"delta_vs_55_crps_f"),
        "new_minus_B_nongating_7observed_day_block_CI_f":stationary_week_ci(rows,"delta_crps_f"),
        "new_minus_55_nongating_7observed_day_block_CI_f":stationary_week_ci(rows,"delta_vs_55_crps_f"),
        "coverage_B":float(np.mean(val("B_90_covered"))),
        "coverage_55":float(np.mean(val("ref55_90_covered"))),
        "coverage_candidate":float(np.mean(val("candidate_90_covered"))),
        "candidate_prediction_sha256":sha(OUT/"predictions.csv.gz"),
        "model_refit":False,"new_weather_data_downloaded":False,
        "real_source_timing_certified":False,"genuinely_future_confirmation":False
    }
    (OUT/"SAVED_OUTPUT_AUDIT.json").write_text(json.dumps(report,sort_keys=True,indent=2)+"\n",encoding="utf-8")
    print(json.dumps(report,sort_keys=True,indent=2),flush=True)
    return report


if __name__=="__main__":
    run()
