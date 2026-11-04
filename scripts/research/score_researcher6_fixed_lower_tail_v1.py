"""Task #65 one-shot fixed asymmetric lower-tail distribution intervention.

This has *no* new fitted parameters: all original B centers/scales and #55
signed skew coefficients are read from SHA-pinned committed local artifacts.
Apply exactly +20% lower-side spread iff signed e<0; preserve upper tail,
all e>=0 cases and e=0 B fallbacks. Validate chronology of frozen #55
calibration and all original B keys. No collection, new weather data or trades.
"""
from __future__ import annotations

import csv
import gzip
import hashlib
import json
import math
import sys
from collections import Counter, defaultdict
from pathlib import Path
import numpy as np

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/"scripts/research"))
import score_researcher6_asymmetric_logistic_v1 as r55
import score_researcher6_split_tail_coverage_v1 as r60
import audit_researcher6_risk_robust_saved_v1 as saved_audit
import audit_researcher6_r5_clean_source_v1 as source

ID="researcher6_fixed_lower_tail_v1"
REGISTRY=ROOT/"experiments/registry"/(ID+".json")
OUT=ROOT/"reports/research"/ID/"scored"
B=ROOT/"reports/research/full_history_feature_mechanisms_v1/scored/B/predictions.csv.gz"
SIDE=ROOT/"reports/research/full_history_feature_mechanisms_v1/sidecars/B.csv.gz"
REF55=r60.REF55
COEF55=ROOT/"reports/research/researcher6_asymmetric_logistic_v1/scored/coefficients.json"
REF48=r60.REF48
REF60=ROOT/"reports/research/researcher6_split_tail_coverage_v1/scored/predictions.csv.gz"
REF61=ROOT/"reports/research/researcher6_risk_robust_skew_v1/scored/predictions.csv.gz"
FOLDS=ROOT/"reports/research/full_history_c1_baseline_v1/scored/folds.json"
SCHEMA=ROOT/"reports/research/full_history_c1_b_shadow_v1/SHADOW_INPUT_SCHEMA.json"
FREEZE=ROOT/"reports/research/full_history_c1_b_shadow_v1/FREEZE_MANIFEST.json"
SHA={
    "B":"1f1cb3b930ff6312bb1ac38926b5b65fd0b7c9def9a52e6d0e9b3c1c7cc7660c",
    "side":"4c6cb42ab2a35b5b0a6863c32034444065c2555e94626e17397bf2f75ae88375",
    "55":"88450c3bb59007c3967d83483cd8d678f809133a5cbaa3c817446e7cf532bb46",
    "55coeff":"922f939dada8597474579a8fa3e00801fc63c152b75e367379f5459c1de1ed9b",
    "48":"2fa334b0cf33e144cf4cc07f088850c1677751efb8eec8ca24f3074f6258feb0",
    "60":"27709d38602094541c3c5eb1cd755a5790562dd3c3cc2f7754c59de2e4636f0c",
    "61":"0669323f325758b5845be4885a747b4f60649776ef5a1211b495131bf46dbc2f"
}
GRID=np.arange(40.,111.,1.)
LOG19=math.log(19)
M_LOWER=1.20
N=42657
KEYS=("station","fold_id","event_local_date","decision_time_utc")


def sha(p:Path):
    h=hashlib.sha256()
    with p.open("rb") as f:
        for piece in iter(lambda:f.read(1024*1024),b""):
            h.update(piece)
    return h.hexdigest()


def indexed(path:Path,expected:str):
    if sha(path)!=expected:
        raise RuntimeError("frozen comparator changed: "+str(path))
    index={}
    with gzip.open(path,"rt",newline="",encoding="utf-8") as f:
        for r in csv.DictReader(f):
            k=tuple(r[x] for x in KEYS)
            if k in index:
                raise ValueError("duplicate original decision key")
            index[k]=r
    if len(index)!=N:
        raise ValueError("incomplete original frozen decision universe")
    return index


def survival(loc,scale,skew,grid=GRID):
    """Valid median-preserving CDF; lower +20% only when #55 e is negative."""
    loc=np.asarray(loc,dtype=float)
    scale=np.asarray(scale,dtype=float)
    skew=np.asarray(skew,dtype=float)
    if (loc.ndim!=1 or loc.shape!=scale.shape or loc.shape!=skew.shape or
            not np.isfinite(loc).all() or not np.isfinite(scale).all() or
            not np.isfinite(skew).all() or np.any(scale<=0) or
            not np.isin(skew,[-.45,-.30,-.15,0.,.15,.30,.45]).all()):
        raise ValueError("invalid source dimensions, scale, center or signed skew")
    lower=np.where(skew<0,M_LOWER,1.)
    diff=loc[:,None]-grid[None,:]
    divisor=np.where(diff>0,scale[:,None]*(1+skew[:,None])*lower[:,None],
                     scale[:,None]*(1-skew[:,None]))
    p=1/(1+np.exp(-np.clip(diff/divisor,-40.,40.)))
    if (not np.isfinite(p).all() or np.any(np.diff(p,axis=1)>1e-12)
            or np.any((p<0)|(p>1))):
        raise ValueError("nonmonotone/out-of-range distribution")
    return p


def intervals(mu,scale,e,labels):
    lo=mu-LOG19*scale*(1+e)*np.where(e<0,M_LOWER,1.)
    hi=mu+LOG19*scale*(1-e)
    return lo,hi,(labels<lo).astype(int),(labels>hi).astype(int),((labels>=lo)&(labels<=hi)).astype(int)


def original_coefficients():
    if sha(COEF55)!=SHA["55coeff"]:
        raise RuntimeError("original #55 calibration coefficients altered")
    data=json.loads(COEF55.read_text(encoding="utf-8"))
    folds={(r["station"],str(r["fold_id"])):r for r in json.loads(FOLDS.read_text(encoding="utf-8"))}
    state={}
    for x in data:
        k=(x["station"],str(x["fold_id"]))
        f=folds[k]
        if (k in state or x["calibration_start"]!=min(f["calibration_dates"]) or
                x["calibration_end"]!=max(f["calibration_dates"]) or
                x["test_start"]!=min(f["test_dates"]) or
                x["test_end"]!=max(f["test_dates"]) or
                max(f["calibration_dates"])>=min(f["test_dates"])):
            raise ValueError("original #55/B chronology or fold changed")
        for band,z in x["bands"].items():
            if z["skew"] not in (-.45,-.30,-.15,0.,.15,.30,.45):
                raise ValueError("#55 original signed skew no longer on grid")
            if z["calibration_date_count"]<21 and z["skew"]!=0.:
                raise ValueError("original #55 support fallback violated")
        state[k]=x
    if len(state)!=28 or len(folds)!=28:
        raise ValueError("original 28-fold state no longer complete")
    return state,folds


def group(rows,name):
    day=defaultdict(lambda:defaultdict(list))
    for r in rows:
        day[r["station"]][r["event_local_date"]].append(float(r[name]))
    if len(day)!=8:
        raise RuntimeError("not original 8 weather stations")
    return float(np.mean([np.mean([np.mean(vals) for vals in dates.values()])
                          for dates in day.values()]))


def bootstrap(rows,name):
    # Same frozen 3000 station/date bootstrap as original R5/#55 family.
    r5=source.load_r5_scorer()
    return list(map(float,r5.date_ci(rows,name)))


def run():
    reg=json.loads(REGISTRY.read_text(encoding="utf-8"))
    if (reg["experiment_id"]!=ID or reg["search_limit"]!=1 or
            reg["method"]["fixed_lower_side_multiplier_if_negative_e"]!=M_LOWER):
        raise ValueError("frozen protocol changed")
    if sha(SIDE)!=SHA["side"]:
        raise RuntimeError("original B local source sidecar changed")
    freeze=json.loads(FREEZE.read_text(encoding="utf-8"))
    if freeze["verdict"]!="PASS":
        raise RuntimeError("original C1+B shadow freeze no longer accepted")
    coeff,folds=original_coefficients()
    b=indexed(B,SHA["B"]);v55=indexed(REF55,SHA["55"])
    v48=indexed(REF48,SHA["48"])
    v60=indexed(REF60,SHA["60"]);v61=indexed(REF61,SHA["61"])
    if set(b)!=set(v55) or set(b)!=set(v48) or set(b)!=set(v60) or set(b)!=set(v61):
        raise RuntimeError("original comparator keys differ")
    schema=json.loads(SCHEMA.read_text(encoding="utf-8"))
    from zoneinfo import ZoneInfo
    from datetime import datetime
    ordered=[]
    # Preserve original published #55 decision order, never select rows.
    with gzip.open(REF55,"rt",encoding="utf-8",newline="") as f:
        for r in csv.DictReader(f):
            key=tuple(r[x] for x in KEYS)
            org=b[key];other=v48[key];prior60=v60[key];prior61=v61[key]
            st,fid,day,t=key
            state=coeff[(st,fid)]
            if day not in folds[(st,fid)]["test_dates"]:
                raise ValueError("test date not in frozen B fold")
            utc=datetime.fromisoformat(t.replace("Z","+00:00"))
            if utc.tzinfo is None:
                raise ValueError("unbound historical decision time")
            civil=utc.astimezone(ZoneInfo(schema["station_timezones"][st])).strftime("%H:%M")
            bands=[name for name,start,end in r55.BANDS if start<=civil<end]
            if len(bands)!=1 or bands[0]!=r["time_band"]:
                raise ValueError("#55 original civil local clock band changed")
            e=float(r["selected_skew"])
            if e!=float(state["bands"][bands[0]]["skew"]):
                raise ValueError("#55 output skew differs from frozen chronological pretest calibration")
            mu=float(org["candidate_location_f"]);scale=float(org["candidate_scale_f"])
            label=float(org["label_max_temp_f"])
            if any(abs(x)>1e-9 for x in [
                mu-float(r["b_location_f"]),scale-float(r["b_scale_f"]),
                label-float(r["label_max_temp_f"]),
                label-float(other["label_max_temp_f"]),
                label-float(prior60["label_max_temp_f"]),
                label-float(prior61["label_max_temp_f"])
            ]):
                raise ValueError("frozen B/#55/#48/#60/#61 scale/label/key mismatch")
            ordered.append((key,e,mu,scale,label,float(org["candidate_crps_degf"]),
                            float(r["candidate_crps_f"]),float(other["candidate_location_f"]),
                            float(other["candidate_crps_f"]),float(prior60["new_crps_f"]),
                            float(prior61["candidate_crps_f"])))
    if len(ordered)!=N or len({x[0] for x in ordered})!=N:
        raise RuntimeError("not exact frozen original 42657 decision keys")
    key,e,mu,s,y,bscore,c55,mu48,c48,c60,c61=(
        [x[k] for x in ordered] for k in range(11))
    e=np.array(e);mu=np.array(mu);s=np.array(s);y=np.array(y)
    bscore=np.array(bscore);c55=np.array(c55);mu48=np.array(mu48);c48=np.array(c48)
    c60=np.array(c60);c61=np.array(c61)
    lower_factor=np.where(e<0,M_LOWER,1.)
    p=survival(mu,s,e)
    q=survival(mu48,s,e)
    truth=(y[:,None]>=GRID[None,:]).astype(float)
    crps=np.sum((p-truth)**2,axis=1)
    secondary=np.sum((q-truth)**2,axis=1)
    blo,bhi,bl,bup,bcov=intervals(mu,s,np.zeros(N),y)
    olo,ohi,ol,oup,ocov=(
        mu-LOG19*s*(1+e),mu+LOG19*s*(1-e),
        (y<mu-LOG19*s*(1+e)).astype(int),
        (y>mu+LOG19*s*(1-e)).astype(int),
        ((y>=mu-LOG19*s*(1+e))&(y<=mu+LOG19*s*(1-e))).astype(int))
    nlo,nhi,nl,nu,ncov=intervals(mu,s,e,y)
    rows=[]
    for i,(k,_,_,_,_,_,_,_,_,_,_) in enumerate(ordered):
        st,fid,day,t=k
        rows.append({
            "station":st,"fold_id":int(fid),"event_local_date":day,
            "decision_time_utc":t,
            "time_band":r55.local_band(t,schema["station_timezones"][st]),
            "selected_skew":float(e[i]),"lower_multiplier":float(lower_factor[i]),
            "label_max_temp_f":float(y[i]),"b_location_f":float(mu[i]),
            "b_scale_f":float(s[i]),"b_crps_f":float(bscore[i]),
            "ref55_crps_f":float(c55[i]),"ref60_crps_f":float(c60[i]),
            "ref61_crps_f":float(c61[i]),"candidate_crps_f":float(crps[i]),
            "delta_to_B_crps_f":float(crps[i]-bscore[i]),
            "delta_to_55_crps_f":float(crps[i]-c55[i]),
            "B_90_covered":int(bcov[i]),"ref55_90_covered":int(ocov[i]),
            "candidate_90_covered":int(ncov[i]),
            "B_lower_miss":int(bl[i]),"B_upper_miss":int(bup[i]),
            "ref55_lower_miss":int(ol[i]),"ref55_upper_miss":int(oup[i]),
            "candidate_lower_miss":int(nl[i]),"candidate_upper_miss":int(nu[i]),
            "ref55_90_width_f":float(ohi[i]-olo[i]),
            "candidate_90_width_f":float(nhi[i]-nlo[i]),
            "center_absolute_error_f":float(abs(y[i]-mu[i])),
            "ref48_center_f":float(mu48[i]),"ref48_crps_f":float(c48[i]),
            "ref48_plus_fixed_lower_crps_f":float(secondary[i])
        })
    summary=metrics(rows,coeff)
    OUT.mkdir(parents=True,exist_ok=True)
    # Reuse exact CSV gzip writer from original #55 publishing pipeline.
    r5=source.load_r5_scorer()
    r5.write_gzip(OUT/"predictions.csv.gz",rows)
    (OUT/"metrics.json").write_text(json.dumps(summary,sort_keys=True,indent=2)+"\n",encoding="utf-8")
    state={
        "experiment_id":ID,"frozen55_coefficient_sha256":SHA["55coeff"],
        "fixed_lower_multiplier_if_e_negative":M_LOWER,
        "fitted_new_parameters":0,
        "original_calibration_folds":len(coeff),
        "original_calibration_uses_pretest_dates_only":True,
        "original_B_first_receipt_certified":False,
        "original_exchange_settlement_exact":False,
        "unapproved_live_inference":True
    }
    (OUT/"fixed_state.json").write_text(json.dumps(state,sort_keys=True,indent=2)+"\n",encoding="utf-8")
    manifest={
        "experiment_id":ID,"registration_sha256":sha(REGISTRY),
        "frozen_comparators_sha256":SHA,"stage1_manifest_sha256":"3c9f3d456b4a90efaae1867c2446cd7310f7b8d53c162cdf5c799095885b3325",
        "evidence":"EXPOSED_DEVELOPMENT_ONLY_NOT_MARKET_OUTCOME",
        "live_model_enabled":False,
        "artifacts":{p.name:{"sha256":sha(p),"bytes":p.stat().st_size}
                     for p in (OUT/"predictions.csv.gz",OUT/"metrics.json",OUT/"fixed_state.json")}
    }
    (OUT/"manifest.json").write_text(json.dumps(manifest,sort_keys=True,indent=2)+"\n",encoding="utf-8")
    print(json.dumps({
        "verdict":summary["verdict"],"B":summary["mean_B_crps_f"],
        "ref55":summary["mean_55_crps_f"],
        "candidate":summary["mean_candidate_crps_f"],
        "candidate_minus_55":summary["delta_vs_55_crps_f"],
        "candidate_minus_B":summary["delta_vs_B_crps_f"],
        "coverage":summary["coverage_candidate"],
        "CI_55":summary["paired_CI_to_55"],
        "station_gains_B":summary["improving_station_count_B"],
        "adverse_folds":summary["adverse_fold_count"]
    },indent=2),flush=True)
    return summary


def metrics(rows,calibration):
    g=lambda name:group(rows,name)
    avg=lambda name:float(np.mean([r[name] for r in rows]))
    station={}
    for st in sorted({r["station"] for r in rows}):
        r=[x for x in rows if x["station"]==st]
        station[st]={
            "decisions":len(r),"dates":len({x["event_local_date"] for x in r}),
            "delta_to_B_crps_f":group(r,"delta_to_B_crps_f") if len({x["station"] for x in r})==8 else
                date_only_mean(r,"delta_to_B_crps_f"),
            "delta_to_55_crps_f":date_only_mean(r,"delta_to_55_crps_f"),
            "date_CI_to_B":bootstrap(r,"delta_to_B_crps_f"),
            "coverage_B":float(np.mean([x["B_90_covered"] for x in r])),
            "coverage_55":float(np.mean([x["ref55_90_covered"] for x in r])),
            "coverage_new":float(np.mean([x["candidate_90_covered"] for x in r])),
            "lower_miss_new":float(np.mean([x["candidate_lower_miss"] for x in r])),
            "upper_miss_new":float(np.mean([x["candidate_upper_miss"] for x in r]))
        }
    folds=defaultdict(list)
    for r in rows:
        folds[(r["station"],r["fold_id"])].append(r)
    fd=[{
        "station":st,"fold_id":fid,"decisions":len(rr),
        "station_dates":len({x["event_local_date"] for x in rr}),
        "delta_to_B_crps_f":date_only_mean(rr,"delta_to_B_crps_f"),
        "delta_to_55_crps_f":date_only_mean(rr,"delta_to_55_crps_f"),
        "coverage_B":float(np.mean([x["B_90_covered"] for x in rr])),
        "coverage_new":float(np.mean([x["candidate_90_covered"] for x in rr]))
    } for (st,fid),rr in sorted(folds.items())]
    adverse=[x for x in fd if x["delta_to_B_crps_f"]>1e-12]
    bands={}
    for band,_,_ in r55.BANDS:
        sub=[x for x in rows if x["time_band"]==band]
        bands[band]={
            "decisions":len(sub),
            "delta_to_B_crps_f":group(sub,"delta_to_B_crps_f"),
            "delta_to_55_crps_f":group(sub,"delta_to_55_crps_f"),
            "coverage_B":float(np.mean([x["B_90_covered"] for x in sub])),
            "coverage_55":float(np.mean([x["ref55_90_covered"] for x in sub])),
            "coverage_new":float(np.mean([x["candidate_90_covered"] for x in sub])),
            "lower_miss_new":float(np.mean([x["candidate_lower_miss"] for x in sub])),
            "upper_miss_new":float(np.mean([x["candidate_upper_miss"] for x in sub]))
        }
    b=g("b_crps_f");old=g("ref55_crps_f");new=g("candidate_crps_f")
    db=new-b;d55=new-old
    ciB=bootstrap(rows,"delta_to_B_crps_f")
    ci55=bootstrap(rows,"delta_to_55_crps_f")
    improving=sum(v["delta_to_B_crps_f"]<0 for v in station.values())
    coverage=avg("candidate_90_covered")
    coverage_B=avg("B_90_covered");coverage_55=avg("ref55_90_covered")
    lower_new=avg("candidate_lower_miss");upper_new=avg("candidate_upper_miss")
    lower_55=avg("ref55_lower_miss");upper_55=avg("ref55_upper_miss")
    coverage_station=all(v["coverage_new"]>=v["coverage_B"]-.025 for v in station.values())
    station_gate=all(v["delta_to_B_crps_f"]<=.02 and v["date_CI_to_B"][0]<=0 for v in station.values())
    fold_gate=len(adverse)<=4 and max((v["delta_to_B_crps_f"] for v in adverse),default=0)<=.07975
    skill_gate=(d55<=-.002 and ci55[1]<0 and db<=-.015 and ciB[1]<0 and improving>=6)
    coverage_gate=(coverage>=coverage_B-.005 and coverage>=coverage_55+.0075 and
                   lower_new<=lower_55-.012 and upper_new<=upper_55+.002 and coverage_station)
    vals=np.array([r["candidate_crps_f"] for r in rows]);base=np.array([r["b_crps_f"] for r in rows])
    p99_change=float(np.quantile(vals,.99)-np.quantile(base,.99))
    tail_gate=p99_change<=.25
    baseline_unaffected=sum(r["selected_skew"]>=0 for r in rows)
    return {
        "experiment_id":ID,"verdict":"ADVANCE_FRESH_CONFIRMATION_ONLY" if
            skill_gate and coverage_gate and station_gate and fold_gate and tail_gate else "NO_ADVANCE",
        "gates":{"skill":bool(skill_gate),"coverage":bool(coverage_gate),
                 "station":bool(station_gate),"station_coverage":bool(coverage_station),
                 "fold":bool(fold_gate),"tail":bool(tail_gate)},
        "mean_B_crps_f":b,"mean_55_crps_f":old,"mean_candidate_crps_f":new,
        "delta_vs_B_crps_f":db,"delta_vs_55_crps_f":d55,
        "paired_CI_to_B":ciB,"paired_CI_to_55":ci55,
        "coverage_B":coverage_B,"coverage_55":coverage_55,"coverage_candidate":coverage,
        "lower_miss_B":avg("B_lower_miss"),"lower_miss_55":lower_55,
        "lower_miss_candidate":lower_new,
        "upper_miss_B":avg("B_upper_miss"),"upper_miss_55":upper_55,
        "upper_miss_candidate":upper_new,
        "changed_negative_skew_rows":len(rows)-baseline_unaffected,
        "unchanged_positive_or_zero_skew_rows":baseline_unaffected,
        "station_stats":station,"fold_stats":fd,"time_bands":bands,
        "adverse_fold_count":len(adverse),"adverse_folds":adverse,
        "max_adverse_fold_delta_f":max((v["delta_to_B_crps_f"] for v in adverse),default=0),
        "improving_station_count_B":improving,
        "p99_candidate_CRPS_minus_B_f":p99_change,
        "p95_center_absolute_error_change_f":0.0,"ge5f_center_error_rate_change":0.0,
        "secondary_48_crps_original_f":g("ref48_crps_f"),
        "secondary_48_fixed_lower_crps_f":g("ref48_plus_fixed_lower_crps_f"),
        "comparison_60_crps_f":g("ref60_crps_f"),
        "comparison_61_crps_f":g("ref61_crps_f"),
        "registration_sha256":sha(REGISTRY),
        "all_42657_original_test_keys":len(rows)==N,
        "original_28_folds":len(calibration),
        "station_dates":len({(r["station"],r["event_local_date"]) for r in rows}),
        "no_new_weather_source":True,"test_population_historically_exposed":True,
        "source_first_receipt_ready_certified":False,
        "authoritative_settlement_operator_bound":False,
        "live_inference_enabled":False
    }


def date_only_mean(rows,name):
    groups=defaultdict(list)
    for r in rows:
        groups[r["event_local_date"]].append(float(r[name]))
    return float(np.mean([np.mean(v) for v in groups.values()]))


if __name__=="__main__":
    run()
