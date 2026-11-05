"""No-fit identity/chronology and full CDF score audit for R6 #95.

Reads only frozen original B/#55/#70 and #95 saved outputs, original 28
fold dates and #55 skew, and the weekly lambda state. Independently
reconstructs all 42,657 B/#55/two-mode grid scores and 90% intervals,
verifies as-of observed maximum and 7-day prior training availability,
without refitting lambdas or claiming exact ACIS settlement/operator.
"""
from __future__ import annotations
import csv
import gzip
import json
import math
from collections import defaultdict
from datetime import date,datetime,timedelta
from pathlib import Path
from zoneinfo import ZoneInfo
import numpy as np
from scipy.special import expit

ROOT=Path(__file__).resolve().parents[2]
import sys
sys.path.insert(0,str(ROOT/"scripts/research"))
import audit_researcher6_prequential_beta_saved_v1 as previous

ID="researcher6_latent_operator_mixture_v1"
REGISTRY=ROOT/"experiments/registry"/(ID+".json")
OUT=ROOT/"reports/research"/ID/"scored"
REFB=previous.REFB
REF55=previous.REF55
REF70=ROOT/"reports/research/researcher6_physical_max_censor_v1/scored/predictions.csv.gz"
COEF55=previous.COEF
FOLDS=previous.FOLDS
SCHEMA=previous.SCHEMA
KEYS=("station","fold_id","event_local_date","decision_time_utc")
GRID=np.arange(40.,111.,1.)
GRID_WEIGHTS={0.,.1,.2,.3,.4}
COOL=-2.0
LOG19=math.log(19)


def index(path):
    d={}
    with gzip.open(path,"rt",encoding="utf8",newline="") as f:
        for row in csv.DictReader(f):
            key=tuple(row[x] for x in KEYS)
            if key in d:raise RuntimeError("duplicate original decision key")
            d[key]=row
    if len(d)!=42657:raise RuntimeError("not original 42,657 decisions")
    return d


def survive(x,mu,s,e):
    d=mu-x
    width=np.where(d>0,s*(1+e),s*(1-e))
    return expit(np.clip(d/width,-40.,40.))


def mixed_quantile(mu,s,e,w,q):
    left=mu+COOL-25*s-5
    right=mu+25*s+5
    for _ in range(42):
        mid=(left+right)/2
        cdf=1-(1-w)*survive(mid,mu,s,e)-w*survive(mid,mu+COOL,s,e)
        lower=cdf<q
        left=np.where(lower,mid,left);right=np.where(lower,right,mid)
    exact_width=np.where(q<.5,s*(1+e),s*(1-e))
    exact_mu=mu+exact_width*math.log(q/(1-q))
    return np.where(w==0,exact_mu,(left+right)/2)


def run():
    manifest=json.loads((OUT/"manifest.json").read_text(encoding="utf8"))
    score=json.loads((OUT/"metrics.json").read_text(encoding="utf8"))
    if previous.sha(REGISTRY)!=manifest["registry_sha256"]:
        raise RuntimeError("original registered #95 protocol hash changed")
    for name,info in manifest["artifacts"].items():
        p=OUT/name
        if previous.sha(p)!=info["sha256"] or p.stat().st_size!=info["bytes"]:
            raise RuntimeError("registered single score artifact modified: "+name)
    if any(previous.sha(path)!=manifest[name] for path,name in (
            (REFB,"original_B_sha256"),(REF55,"original_55_sha256"),
            (REF70,"original_asof_source_max_sha256"),
            (COEF55,"original_55_coefficients_sha256"))):
        raise RuntimeError("original source B/#55/source m SHA drift")
    b=index(REFB);shape=index(REF55);src=index(REF70)
    original_folds={(r["station"],str(r["fold_id"])):r for r in json.loads(FOLDS.read_text(encoding="utf8"))}
    coeff={(r["station"],str(r["fold_id"])):r for r in json.loads(COEF55.read_text(encoding="utf8"))}
    if len(original_folds)!=28 or set(original_folds)!=set(coeff):
        raise RuntimeError("original 28 source fold chronology missing")
    timezone=json.loads(SCHEMA.read_text(encoding="utf8"))["station_timezones"]
    notes=json.loads((OUT/"weekly_parameters.json").read_text(encoding="utf8"))
    weekly={(r["week_monday"],r["band"]):r for r in notes}
    if len(weekly)!=len(notes) or not notes:raise RuntimeError("duplicate/missing original weekly state")
    original_dates=defaultdict(set)
    for r in shape.values():
        original_dates[(r["time_band"],r["station"])].add(r["event_local_date"])
    for key,note in weekly.items():
        start=date.fromisoformat(note["week_monday"])
        cutoff=date.fromisoformat(note["last_eligible_day"])
        if start.weekday()!=0 or cutoff!=start-timedelta(days=7):
            raise RuntimeError("new weekly source cutoff used current/future labels")
        prior_dates={
            st:sum(date.fromisoformat(d)<=cutoff for d in dates)
            for (band,st),dates in original_dates.items() if band==note["band"]
        }
        prior_dates={st:n for st,n in prior_dates.items() if n}
        if (note["prior_station_days"]!=sum(prior_dates.values()) or
                note["prior_stations"]!=len(prior_dates) or
                note["minimum_dates_in_a_station"]!=min(prior_dates.values(),default=0)):
            raise RuntimeError("prior historical station-date counts inconsistent")
        lam=float(note["selected_lambda"])
        if lam not in GRID_WEIGHTS:raise RuntimeError("nonpreregistered mixture weight")
        if note["state"].startswith("ACTIVATED"):
            if not (note["prior_station_days"]>=60 and note["prior_stations"]>=6
                    and note["minimum_dates_in_a_station"]>=7 and
                    note["prior_CPRS_gain_f"]<=-.004 and
                    note["prior_station_improvements"]>=5 and
                    note["prior_coverage_change"]>=-.002 and
                    note["prior_lower_miss_change"]<=-.003 and
                    note["prior_upper_miss_change"]<=.005 and lam>0):
                raise RuntimeError("mixture activated without registered past-only gates")
        elif lam!=0:
            raise RuntimeError("past-only fallback not exact original #55")
    rows=[]
    with gzip.open(OUT/"predictions.csv.gz","rt",encoding="utf8",newline="") as f:
        for r in csv.DictReader(f):
            key=tuple(r[x] for x in KEYS)
            if key not in b or key not in shape or key not in src:
                raise RuntimeError("score row outside original 42,657 decision source universe")
            original=b.pop(key);reference=shape.pop(key);raw=src.pop(key)
            st,fid,day,utc=key
            fold=original_folds[(st,fid)]
            if (day not in fold["test_dates"] or
                    max(fold["calibration_dates"])>=min(fold["test_dates"]) or
                    (date.fromisoformat(min(fold["test_dates"]))-
                     date.fromisoformat(max(fold["calibration_dates"]))).days<2):
                raise RuntimeError("original B/#55 pretest chronology violated")
            ts=datetime.fromisoformat(utc.replace("Z","+00:00"))
            if ts.tzinfo is None:raise RuntimeError("source decision timestamp naive")
            local=ts.astimezone(ZoneInfo(timezone[st]))
            hour=local.hour+local.minute/60.+local.second/3600.
            band=next((x for x,a,z in (("morning",5,9),("midday",9,14),("late",14,19.001)) if a<=hour<z),None)
            if (band!=r["time_band"] or band!=reference["time_band"] or
                    float(coeff[(st,fid)]["bands"][band]["skew"])!=float(r["original_55_skew"])):
                raise RuntimeError("original source #55 signed skew or clock mismatch")
            monday=date.fromisoformat(day)-timedelta(days=date.fromisoformat(day).weekday())
            lam=weekly[(monday.isoformat(),band)]["selected_lambda"]
            if float(r["lambda"])!=lam or r["training_week_monday"]!=monday.isoformat():
                raise RuntimeError("test decision changed weekly lambda using future target")
            mu=float(r["B_location_f"]);m=float(r["source_max_so_far_f"])
            near=np.clip(1-max(mu-m,0)/2,0,1)
            late=np.clip((hour-12)/5,0,1)
            h=.25+.75*near*late
            w=lam*h
            if (mu+1e-8<m or abs(float(r["regime_feature_h"])-h)>1e-12 or
                    abs(float(r["cool_mode_weight"])-w)>1e-12 or
                    float(r["cool_offset_f"])!=COOL):
                raise RuntimeError("as-of sensor feature/mixture geometry changed")
            for field,val in (
                ("source_max_so_far_f",raw["source_max_so_far_f"]),
                ("B_location_f",reference["b_location_f"]),
                ("B_scale_f",reference["b_scale_f"]),
                ("original_55_skew",reference["selected_skew"]),
                ("label_max_temp_f",reference["label_max_temp_f"]),
                ("ref55_crps_f",reference["candidate_crps_f"]),
                ("b_crps_f",original["candidate_crps_degf"])
            ):
                if abs(float(r[field])-float(val))>1e-8:
                    raise RuntimeError("immutable original source changed: "+field)
            rows.append(r)
    if len(rows)!=42657 or b or shape or src:
        raise RuntimeError("not exact original all-key test population")
    val=lambda k:np.array([float(r[k]) for r in rows])
    y=val("label_max_temp_f");mu=val("B_location_f");s=val("B_scale_f")
    e=val("original_55_skew");w=val("cool_mode_weight")
    target=(y[:,None]>=GRID[None,:]).astype(float)
    warm=survive(GRID[None,:],mu[:,None],s[:,None],e[:,None])
    cold=survive(GRID[None,:],(mu+COOL)[:,None],s[:,None],e[:,None])
    new=warm+w[:,None]*(cold-warm)
    bscore=survive(GRID[None,:],mu[:,None],s[:,None],np.zeros((len(rows),1)))
    if np.any(np.diff(new,axis=1)>1e-10) or not np.isfinite(new).all():
        raise RuntimeError("invalid convex-mixed source probability curve")
    scores={
        "B":np.sum((bscore-target)**2,axis=1),
        "55":np.sum((warm-target)**2,axis=1),
        "new":np.sum((new-target)**2,axis=1)
    }
    errors={key:float(np.max(abs(values-val({"B":"b_crps_f","55":"ref55_crps_f","new":"new_crps_f"}[key]))))
            for key,values in scores.items()}
    if any(v>1e-8 for v in errors.values()):
        raise RuntimeError("full saved original B/#55/new 40..110 CRPS mismatch "+str(errors))
    qlo=mixed_quantile(mu,s,e,w,.05);qhi=mixed_quantile(mu,s,e,w,.95)
    qmed=mixed_quantile(mu,s,e,w,.5)
    if np.any(qlo>qhi) or np.max(abs(qmed-val("new_median_f")))>1e-8:
        raise RuntimeError("original saved mixture continuous quantiles changed")
    for field,calc in (
        ("new_90_covered",((y>=qlo)&(y<=qhi)).astype(int)),
        ("new_lower_miss",(y<qlo).astype(int)),
        ("new_upper_miss",(y>qhi).astype(int))
    ):
        if np.max(abs(val(field)-calc))>0:
            raise RuntimeError("original two-operator interval status changed: "+field)
    if abs(previous.mean(rows,"delta_to_55_f")-score["new_minus_55_f"])>1e-9:
        raise RuntimeError("station-date mean proper CRPS drift")
    result={
        "experiment_id":ID,
        "verdict":"SAVED_TWO_MODE_B55_SOURCE_CHRONO_AND_CDF_ARITHMETIC_PASS",
        "recomputed_CRPS_max_errors":errors,
        "original_decisions":len(rows),
        "original_station_dates":len({(r["station"],r["event_local_date"]) for r in rows}),
        "original_folds":len(original_folds),
        "week_band_states":len(weekly),
        "activated_week_band_states":sum(x["state"].startswith("ACTIVATED") for x in notes),
        "new_minus_55_CRPS_f":previous.mean(rows,"delta_to_55_f"),
        "new_minus_B_CRPS_f":previous.mean(rows,"delta_to_B_f"),
        "non_gating_seven_observed_day_CI_vs_55":previous.week_ci(rows,"delta_to_55_f"),
        "non_gating_seven_observed_day_CI_vs_B":previous.week_ci(rows,"delta_to_B_f"),
        "saved_prediction_sha256":previous.sha(OUT/"predictions.csv.gz"),
        "saved_weekly_state_sha256":previous.sha(OUT/"weekly_parameters.json"),
        "no_new_fit_in_audit":True,"no_new_external_data":True,
        "source_first_receipt_certified":False,"original_ACIS_label_7day_publication_certified":False,
        "authoritative_market_settlement_bound":False,
        "fresh_chronological_confirmation":False
    }
    (OUT/"SAVED_OUTPUT_AUDIT.json").write_text(json.dumps(result,indent=2,sort_keys=True)+"\n",encoding="utf8")
    print(json.dumps(result,indent=2,sort_keys=True),flush=True)
    return result


if __name__=="__main__":run()
