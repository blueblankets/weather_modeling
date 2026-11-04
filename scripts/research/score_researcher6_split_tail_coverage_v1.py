"""Registered #60: chronological split-calibrated asymmetric logistic tails.

No new data and no model/center fit. Reconstruct the original frozen B parent,
select signed asymmetry on first 20 original calibration days and separate
lower/upper empirical tail multipliers on the remaining 10, then score all
42,657 original B heldout decisions once. Source receipts are only historically
assumed, not certified as first-public; all outputs remain development-only.
"""
from __future__ import annotations

import csv
import gzip
import hashlib
import json
import math
import sys
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path
import numpy as np

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/"scripts/research"))
import audit_researcher6_r5_clean_source_v1 as source
import score_researcher6_asymmetric_logistic_v1 as old

ID="researcher6_split_tail_coverage_v1"
REGISTRY=ROOT/"experiments/registry"/(ID+".json")
OUT=ROOT/"reports/research"/ID/"scored"
REF55=ROOT/"reports/research/researcher6_asymmetric_logistic_v1/scored/predictions.csv.gz"
REF55_SHA="88450c3bb59007c3967d83483cd8d678f809133a5cbaa3c817446e7cf532bb46"
REF48=ROOT/"reports/research/researcher6_prequential_residual_v1/scored/predictions.csv.gz"
REF48_SHA="2fa334b0cf33e144cf4cc07f088850c1677751efb8eec8ca24f3074f6258feb0"
GRID=np.arange(40.,111.,1.)
LOG19=math.log(19)
SKEWS=(-.45,-.30,-.15,0.,.15,.30,.45)
FACTORS=(1.,1.10,1.20,1.35,1.50,1.75,2.00)
BANDS=old.BANDS
E_PENALTY=.015
MIN_SHAPE_DAYS=15
MIN_TAIL_DAYS=7
TAIL_TARGET=.050
BASE_TAIL_TOLERANCE=.005
SEED=20261103
NKEYS=42657
NFOLDS=28


def sha(p:Path)->str:
    h=hashlib.sha256()
    with p.open("rb") as f:
        for chunk in iter(lambda:f.read(1024*1024),b""):
            h.update(chunk)
    return h.hexdigest()


def read_fixed(path:Path,expected:str):
    if sha(path)!=expected:
        raise ValueError("immutable comparator hash mismatch: "+str(path))
    rows={}
    with gzip.open(path,"rt",encoding="utf-8",newline="") as f:
        for row in csv.DictReader(f):
            key=(row["station"],int(row["fold_id"]),row["event_local_date"],row["decision_time_utc"])
            if key in rows:
                raise ValueError("duplicate comparator key")
            rows[key]=row
    if len(rows)!=NKEYS:
        raise ValueError("incomplete immutable comparator")
    return rows


def chrono_split(calibration_dates:list[str]):
    ds=sorted(set(calibration_dates))
    if len(ds)!=30 or ds!=sorted(calibration_dates):
        raise ValueError("not exactly 30 original chronological calibration dates")
    first=ds[:20]; second=ds[20:]
    if not (len(first)==20 and len(second)==10 and max(first)<min(second)):
        raise ValueError("overlapping shape/tail calibration dates")
    return set(first),set(second)


def date_mean(values,days):
    grouped=defaultdict(list)
    for y,d in zip(values,days,strict=True):
        grouped[str(d)].append(float(y))
    if not grouped:
        raise ValueError("cannot calibrate on empty date group")
    return float(np.mean([np.mean(v) for v in grouped.values()]))


def survival(loc,scale,skew,lower,upper,grid=GRID):
    if (not np.isfinite(loc).all() or not np.isfinite(scale) or scale<=0
            or skew not in SKEWS or lower not in FACTORS or upper not in FACTORS):
        raise ValueError("invalid two-piece distribution parameter")
    diff=loc[:,None]-grid[None,:]
    effective=np.where(diff>0,scale*(1+skew)*lower,scale*(1-skew)*upper)
    prob=1/(1+np.exp(-np.clip(diff/effective,-40,40)))
    if (not np.isfinite(prob).all() or np.any(np.diff(prob,axis=1)>1e-12)
            or np.any((prob<0)|(prob>1))):
        raise ValueError("invalid temperature survival distribution")
    return prob


def coverage_components(loc,scale,skew,lower,upper,y):
    lo=loc-LOG19*scale*(1+skew)*lower
    hi=loc+LOG19*scale*(1-skew)*upper
    miss_lower=y<lo
    miss_upper=y>hi
    return miss_lower,miss_upper,lo,hi


def fit_shape(loc,labels,dates,scale):
    n=len(set(dates))
    if n<MIN_SHAPE_DAYS or not len(loc):
        return 0.,{str(x):None for x in SKEWS},n,True
    target=(labels[:,None]>=GRID[None,:]).astype(float)
    scores={}
    for e in SKEWS:
        score=np.sum((survival(loc,scale,e,1.,1.)-target)**2,axis=1)
        scores[str(e)]=date_mean(score,dates)
    best=min(SKEWS,key=lambda e:(scores[str(e)]+E_PENALTY*e*e,abs(e),e))
    return float(best),scores,n,False


def fit_tail(loc,labels,dates,scale,skew):
    """Choose minimum per-side inflation targeting date-equal empirical misses.

    Both side selectors use only LATER calibration outcomes, disjoint from
    first-stage skew-fitting days. No formal time-series conformal guarantee.
    """
    days=len(set(dates))
    if days<MIN_TAIL_DAYS or not len(loc):
        return 1.,1.,{
            "fallback":"LESS_THAN_SEVEN_SECOND_STAGE_DATES","dates":days,
            "lower_target_met":None,"upper_target_met":None,
        }
    b_lo,b_hi,_,_=coverage_components(loc,scale,0.,1.,1.,labels)
    base_lower=date_mean(b_lo,dates)
    base_upper=date_mean(b_hi,dates)
    target_lower=min(TAIL_TARGET,base_lower+BASE_TAIL_TOLERANCE)
    target_upper=min(TAIL_TARGET,base_upper+BASE_TAIL_TOLERANCE)
    def select(side,target):
        miss_by_factor={}
        best=FACTORS[-1]
        feasible=False
        for m in FACTORS:
            low,high,_,_=coverage_components(
                loc,scale,skew,m if side=="lower" else 1.,
                m if side=="upper" else 1.,labels
            )
            miss=date_mean(low if side=="lower" else high,dates)
            miss_by_factor[str(m)]=miss
            if miss<=target+1e-12 and not feasible:
                best=m;feasible=True
        return best,feasible,miss_by_factor
    lower,ok_lower,low_grid=select("lower",target_lower)
    upper,ok_upper,up_grid=select("upper",target_upper)
    return lower,upper,{
        "dates":days,"fallback":None,
        "original_B_lower_miss":base_lower,"original_B_upper_miss":base_upper,
        "lower_target_miss":target_lower,"upper_target_miss":target_upper,
        "lower_target_met":ok_lower,"upper_target_met":ok_upper,
        "lower_miss_by_factor":low_grid,"upper_miss_by_factor":up_grid,
        "chosen_lower_miss":low_grid[str(lower)],
        "chosen_upper_miss":up_grid[str(upper)]
    }


def station_day_mean(rows,field):
    groups=defaultdict(lambda:defaultdict(list))
    for r in rows:
        groups[r["station"]][r["event_local_date"]].append(float(r[field]))
    if not groups:
        raise ValueError("empty grouping")
    return float(np.mean([np.mean([np.mean(values) for values in dates.values()])
                          for dates in groups.values()]))


def group_station(rows,field):
    groups=defaultdict(list)
    for r in rows:
        groups[r["station"]].append(r)
    return {st:station_day_mean(subset,field) for st,subset in sorted(groups.items())}


def fold_differences(rows):
    groups=defaultdict(list)
    for r in rows:
        groups[(r["station"],int(r["fold_id"]))].append(r)
    return [{
        "station":st,"fold_id":fid,"decisions":len(rr),
        "station_dates":len({x["event_local_date"] for x in rr}),
        "delta_to_B_crps_f":station_day_mean(rr,"delta_to_B_crps_f"),
        "delta_to_55_crps_f":station_day_mean(rr,"delta_to_55_crps_f"),
        "coverage_new_fraction":float(np.mean([int(x["new_90_covered"]) for x in rr])),
        "coverage_B_fraction":float(np.mean([int(x["B_90_covered"]) for x in rr])),
        "coverage_55_fraction":float(np.mean([int(x["ref55_90_covered"]) for x in rr])),
    } for (st,fid),rr in sorted(groups.items())]


def event_ci(rows,field,r5):
    return [float(x) for x in r5.date_ci(rows,field)]


def check_key_coverage(rows,orig):
    ks={(r["station"],int(r["fold_id"]),r["event_local_date"],r["decision_time_utc"]) for r in rows}
    if len(ks)!=NKEYS or ks!=set(orig):
        raise ValueError("full original C1+B keyed test population not preserved")


def run():
    spec=json.loads(REGISTRY.read_text(encoding="utf-8"))
    if spec["experiment_id"]!=ID or spec["search_limit"]!=1:
        raise RuntimeError("frozen registered experiment mismatch")
    ref55=read_fixed(REF55,REF55_SHA)
    ref48=read_fixed(REF48,REF48_SHA)
    r5=source.load_r5_scorer()
    r5.guard_registry()
    original=r5.read_original()
    if set(original)!=set(ref55) or set(original)!=set(ref48):
        raise ValueError("B/#55/#48 exact reference key universe differs")
    cfg=r5.strict_source_paths(r5.family.load_config(r5.family.CFG))
    base,_,_,folds,_,rows,side,_,_,_,features=r5.family.prepare(cfg,"B")
    if (len(folds)!=NFOLDS or len(original)!=NKEYS or len(features)!=4 or
            source.source_redirects.get("B_sidecar",{}).get("actual_sha256")!=source.B_SIDECAR_SHA):
        raise RuntimeError("frozen source/feature identities failed")
    v5=base.V5
    alphas=list(map(float,cfg["model"]["ridge_alphas"]))
    s0,s1,step=map(float,cfg["model"]["scale_grid_degf"])
    scales=np.arange(s0,s1+step/2,step)
    parents,proof=r5.verify_baseline(folds,original,base,rows,side,features,v5,alphas,scales)
    if proof["verdict"]!="PASS" or proof["decision_keys"]!=NKEYS:
        raise RuntimeError("original B reproduction failed")
    print("EXACT FROZEN B PARENT REPRODUCTION PASS ON 28 FOLDS",flush=True)
    tz=json.loads((ROOT/"reports/research/full_history_c1_b_shadow_v1/SHADOW_INPUT_SCHEMA.json").read_text(encoding="utf-8"))["station_timezones"]
    allrows=[];coefs=[];used=set()
    for fold in folds:
        st,fid=fold["station"],int(fold["fold_id"])
        early,late=chrono_split(fold["calibration_dates"])
        if not (max(early)<min(late) and max(late)<min(fold["test_dates"])):
            raise ValueError("inner shape/tail/test label chronology violated")
        cal=base.rows_for_dates(rows[st],fold["calibration_dates"])
        test=base.rows_for_dates(rows[st],fold["test_dates"])
        cal,_=r5.family.append_family(cal,side,features)
        test,_=r5.family.append_family(test,side,features)
        ca,te=v5.arrays(cal),v5.arrays(test)
        ridge,scale=parents[(st,fid)]
        cal_center=v5.candidate_location(ca,v5.predict_ridge(ca["features"],ridge))
        test_center=v5.candidate_location(te,v5.predict_ridge(te["features"],ridge))
        cal_band=np.array([old.local_band(r["time"],tz[st]) for r in cal])
        test_band=np.array([old.local_band(r["time"],tz[st]) for r in test])
        state={}
        for band,_,_ in BANDS:
            fi=np.flatnonzero((cal_band==band)&np.isin(ca["dates"],list(early)))
            si=np.flatnonzero((cal_band==band)&np.isin(ca["dates"],list(late)))
            fdays=[ca["dates"][i] for i in fi]; sdays=[ca["dates"][i] for i in si]
            if set(fdays)&set(sdays):
                raise RuntimeError("chronological calibration reuse")
            e,scores,nf,weak=fit_shape(cal_center[fi],ca["labels"][fi],fdays,scale)
            if weak or len(set(sdays))<MIN_TAIL_DAYS:
                e=0.;lower=upper=1.
                note={"fallback":"INSUFFICIENT_SPLIT_DATE_SUPPORT","dates":len(set(sdays)),
                      "lower_target_met":None,"upper_target_met":None}
            else:
                lower,upper,note=fit_tail(cal_center[si],ca["labels"][si],sdays,scale,e)
            state[band]={
                "skew":e,"lower_factor":lower,"upper_factor":upper,
                "shape_first_dates":nf,"tail_second_dates":len(set(sdays)),
                "shape_fitted_date_range":[min(fdays),max(fdays)] if fdays else None,
                "tail_fitted_date_range":[min(sdays),max(sdays)] if sdays else None,
                "shape_calibration_CRPS_by_skew":scores,"coverage_control":note
            }
        y=te["labels"]
        target=(y[:,None]>=GRID[None,:]).astype(float)
        probability=np.empty((len(test),len(GRID)),dtype=float)
        for band,_,_ in BANDS:
            idx=np.flatnonzero(test_band==band)
            if len(idx):
                s=state[band]
                probability[idx]=survival(test_center[idx],scale,s["skew"],s["lower_factor"],s["upper_factor"])
        if not np.isfinite(probability).all():
            raise ValueError("missing scores or uncovered band")
        candidate_scores=np.sum((probability-target)**2,axis=1)
        for i,r in enumerate(test):
            key=(st,fid,r["date"],r["time"])
            if key not in original or key in used:
                raise ValueError("duplicate/unknown original B key")
            used.add(key)
            b=original[key]
            v55=ref55.pop(key)
            v48=ref48.pop(key)
            mu=float(b["candidate_location_f"])
            if (abs(mu-test_center[i])>1e-8 or
                    abs(scale-float(b["candidate_scale_f"]))>1e-10 or
                    abs(float(b["label_max_temp_f"])-y[i])>1e-10 or
                    abs(float(v55["label_max_temp_f"])-y[i])>1e-10 or
                    abs(float(v48["label_max_temp_f"])-y[i])>1e-10):
                raise ValueError("original B or #55/#48 center/label changed")
            band=test_band[i]; coeff=state[band]
            e=coeff["skew"];low=coeff["lower_factor"];up=coeff["upper_factor"]
            b_low,b_upper,_,_=coverage_components(np.array([mu]),scale,0.,1.,1.,np.array([y[i]]))
            n_low,n_upper,nlo,nhi=coverage_components(np.array([mu]),scale,e,low,up,np.array([y[i]]))
            e55=float(v55["selected_skew"])
            o_low,o_upper,_,_=coverage_components(np.array([mu]),scale,e55,1.,1.,np.array([y[i]]))
            mu48=float(v48["candidate_location_f"])
            s48=float(v48["b_scale_f"])
            if abs(s48-scale)>1e-10:
                raise ValueError("#48 frozen scale changed")
            p48=survival(np.array([mu48]),scale,e,low,up)[0]
            c48=float(np.sum((p48-target[i])**2))
            new_score=float(candidate_scores[i]);b_score=float(b["candidate_crps_degf"])
            crps55=float(v55["candidate_crps_f"])
            allrows.append({
                "station":st,"fold_id":fid,"event_local_date":r["date"],
                "decision_time_utc":r["time"],"local_time":b["local_time"],
                "time_band":band,"label_max_temp_f":float(y[i]),
                "b_location_f":mu,"b_scale_f":float(scale),
                "selected_skew":e,"lower_factor":low,"upper_factor":up,
                "B_features_complete":int(np.isfinite(te["features"][i,-4:]).all()),
                "b_crps_f":b_score,"ref55_crps_f":crps55,
                "new_crps_f":new_score,
                "delta_to_B_crps_f":new_score-b_score,
                "delta_to_55_crps_f":new_score-crps55,
                "B_90_covered":int(not b_low[0] and not b_upper[0]),
                "ref55_90_covered":int(not o_low[0] and not o_upper[0]),
                "new_90_covered":int(not n_low[0] and not n_upper[0]),
                "B_lower_miss":int(b_low[0]),"B_upper_miss":int(b_upper[0]),
                "ref55_lower_miss":int(o_low[0]),"ref55_upper_miss":int(o_upper[0]),
                "new_lower_miss":int(n_low[0]),"new_upper_miss":int(n_upper[0]),
                "new_90_width_f":float(nhi[0]-nlo[0]),
                "b_absolute_error_f":abs(float(y[i])-mu),
                "new_absolute_error_f":abs(float(y[i])-mu),
                "ref48_location_f":mu48,
                "ref48_crps_f":float(v48["candidate_crps_f"]),
                "ref48_plus_new_shape_crps_f":c48,
                "ref48_plus_new_shape_delta_f":c48-float(v48["candidate_crps_f"]),
                "ref55_plus_ref48_crps_f":float(v55["secondary_ref48_skew_crps_f"])
            })
        coefs.append({
            "station":st,"fold_id":fid,"calibration_dates":sorted(fold["calibration_dates"]),
            "shape_first_20_cal_dates":sorted(early),
            "tail_last_10_cal_dates":sorted(late),
            "test_dates":sorted(fold["test_dates"]),
            "original_B_alpha":float(ridge["alpha"]),
            "original_B_scale_f":float(scale),
            "bands":state
        })
        print("SPLIT_TAIL",st,fid,{b:(state[b]["skew"],state[b]["lower_factor"],state[b]["upper_factor"]) for b,_,_ in BANDS},flush=True)
    check_key_coverage(allrows,original)
    if ref55 or ref48:
        raise RuntimeError("incomplete frozen comparator key join")
    r5summary_rows=[{
        "station":r["station"],"fold_id":r["fold_id"],
        "event_local_date":r["event_local_date"],"decision_time_utc":r["decision_time_utc"],
        "b_crps_f":r["b_crps_f"],"candidate_crps_f":r["new_crps_f"],
        "delta_crps_f":r["delta_to_B_crps_f"],
        "b_absolute_error_f":r["b_absolute_error_f"],
        "candidate_absolute_error_f":r["new_absolute_error_f"]
    } for r in allrows]
    summary=r5.summarize(r5summary_rows,coefs)
    metrics=assemble_metrics(allrows,coefs,summary,r5)
    OUT.mkdir(parents=True,exist_ok=True)
    r5.write_gzip(OUT/"predictions.csv.gz",allrows)
    (OUT/"coefficients.json").write_text(json.dumps(coefs,sort_keys=True,indent=2)+"\n",encoding="utf-8")
    (OUT/"metrics.json").write_text(json.dumps(metrics,sort_keys=True,indent=2)+"\n",encoding="utf-8")
    manifest={
        "experiment_id":ID,"frozen_registry_sha256":sha(REGISTRY),
        "frozen_B_sha256":source.B_PRED_SHA,"clean_B_sidecar_sha256":source.B_SIDECAR_SHA,
        "ref55_sha256":REF55_SHA,"ref48_sha256":REF48_SHA,
        "stage1_manifest_sha256":"3c9f3d456b4a90efaae1867c2446cd7310f7b8d53c162cdf5c799095885b3325",
        "source_receipts_certified":False,"exact_exchange_outcomes_bound":False,
        "evidence":"EXPOSED_HISTORICAL_DEVELOPMENT_ONLY","live_candidate_enabled":False,
        "artifacts":{p.name:{"sha256":sha(p),"bytes":p.stat().st_size}
                     for p in (OUT/"predictions.csv.gz",OUT/"coefficients.json",OUT/"metrics.json")}
    }
    (OUT/"manifest.json").write_text(json.dumps(manifest,sort_keys=True,indent=2)+"\n",encoding="utf-8")
    print(json.dumps({
        "verdict":metrics["registered_gate_verdict"],
        "B_crps":metrics["mean_B_crps_f"],"ref55_crps":metrics["mean_55_crps_f"],
        "candidate_crps":metrics["mean_candidate_crps_f"],
        "candidate_minus_B":metrics["delta_vs_B_crps_f"],
        "candidate_minus_55":metrics["delta_vs_55_crps_f"],
        "coverage_B":metrics["coverage_B"],"coverage_55":metrics["coverage_55"],
        "coverage_candidate":metrics["coverage_candidate"],
        "CI":metrics["station_date_bootstrap_95pct_ci_vs_B"],
        "station_count_improved":metrics["station_point_improvement_count"],
        "adverse_folds":metrics["adverse_fold_count"]
    },sort_keys=True,indent=2),flush=True)
    return metrics


def assemble_metrics(rows,folds,s,r5):
    station_crps=group_station(rows,"delta_to_B_crps_f")
    station_55=group_station(rows,"delta_to_55_crps_f")
    stations={}
    for st in sorted(station_crps):
        subset=[r for r in rows if r["station"]==st]
        stations[st]={
            "decisions":len(subset),
            "dates":len({r["event_local_date"] for r in subset}),
            "new_minus_B_crps_f":station_crps[st],
            "new_minus_55_crps_f":station_55[st],
            "paired_date_CI_to_B":event_ci(subset,"delta_to_B_crps_f",r5),
            "coverage_B":float(np.mean([r["B_90_covered"] for r in subset])),
            "coverage_55":float(np.mean([r["ref55_90_covered"] for r in subset])),
            "coverage_new":float(np.mean([r["new_90_covered"] for r in subset])),
            "lower_miss_B":float(np.mean([r["B_lower_miss"] for r in subset])),
            "lower_miss_55":float(np.mean([r["ref55_lower_miss"] for r in subset])),
            "lower_miss_new":float(np.mean([r["new_lower_miss"] for r in subset])),
            "upper_miss_B":float(np.mean([r["B_upper_miss"] for r in subset])),
            "upper_miss_55":float(np.mean([r["ref55_upper_miss"] for r in subset])),
            "upper_miss_new":float(np.mean([r["new_upper_miss"] for r in subset]))
        }
    foldstats=fold_differences(rows)
    adverse=[f for f in foldstats if f["delta_to_B_crps_f"]>1e-12]
    timebands={}
    for band,_,_ in BANDS:
        subset=[r for r in rows if r["time_band"]==band]
        timebands[band]={
            "decisions":len(subset),
            "delta_vs_B":station_day_mean(subset,"delta_to_B_crps_f"),
            "delta_vs_55":station_day_mean(subset,"delta_to_55_crps_f"),
            "coverage_B":float(np.mean([r["B_90_covered"] for r in subset])),
            "coverage_55":float(np.mean([r["ref55_90_covered"] for r in subset])),
            "coverage_new":float(np.mean([r["new_90_covered"] for r in subset])),
            "lower_miss_new":float(np.mean([r["new_lower_miss"] for r in subset])),
            "upper_miss_new":float(np.mean([r["new_upper_miss"] for r in subset]))
        }
    coverage=lambda f:float(np.mean([r[f] for r in rows]))
    B=station_day_mean(rows,"b_crps_f")
    older=station_day_mean(rows,"ref55_crps_f")
    current=station_day_mean(rows,"new_crps_f")
    delta=current-B
    ci=event_ci(rows,"delta_to_B_crps_f",r5)
    versus_55=current-older
    B90=coverage("B_90_covered")
    old90=coverage("ref55_90_covered")
    new90=coverage("new_90_covered")
    low_new=coverage("new_lower_miss")
    high_new=coverage("new_upper_miss")
    low_old=coverage("ref55_lower_miss")
    high_old=coverage("ref55_upper_miss")
    tail=s["tails"]
    station_pass=all(v["new_minus_B_crps_f"]<=.02 and v["paired_date_CI_to_B"][0]<=0 for v in stations.values())
    coverage_station_pass=all(v["coverage_new"]>=v["coverage_B"]-.025 for v in stations.values())
    improvement=sum(v["new_minus_B_crps_f"]<0 for v in stations.values())
    pooled_pass=(delta<=-.015 and ci[1]<0 and versus_55<=+.010 and improvement>=6)
    coverage_pass=(new90>=old90+.0075 and new90>=B90-.002 and
                   coverage_station_pass and low_new<=low_old+.010 and
                   high_new<=high_old+.010)
    fold_pass=len(adverse)<=4 and max((f["delta_to_B_crps_f"] for f in adverse),default=0.)<=.07975
    tail_pass=(tail["p99_crps_degradation_f"]<=.25 and
               tail["p95_absolute_error_degradation_f"]<=.25 and
               tail["ge5f_error_frequency_degradation"]<=.01)
    support_unsat=sum((state["coverage_control"].get("lower_target_met") is False or
                       state["coverage_control"].get("upper_target_met") is False)
                      for fold in folds for state in fold["bands"].values())
    fallback=sum(state["coverage_control"].get("fallback") is not None
                 for fold in folds for state in fold["bands"].values())
    return {
        "experiment_id":ID,
        "registered_gate_verdict":"ADVANCE_FRESH_CONFIRMATION_ONLY" if
            pooled_pass and coverage_pass and station_pass and fold_pass and tail_pass
            else "NO_ADVANCE",
        "gate_breakdown":{
            "pooled_CRPS_skill":bool(pooled_pass),
            "coverage_restoration":bool(coverage_pass),
            "station_safety":bool(station_pass),
            "coverage_by_station_safety":bool(coverage_station_pass),
            "fold_safety":bool(fold_pass),
            "tail_safety":bool(tail_pass)
        },
        "mean_B_crps_f":B,"mean_55_crps_f":older,"mean_candidate_crps_f":current,
        "delta_vs_B_crps_f":delta,"delta_vs_55_crps_f":versus_55,
        "station_date_bootstrap_95pct_ci_vs_B":ci,
        "station_date_bootstrap_95pct_ci_vs_55":event_ci(rows,"delta_to_55_crps_f",r5),
        "station_point_improvement_count":improvement,
        "coverage_B":B90,"coverage_55":old90,"coverage_candidate":new90,
        "lower_miss_B":coverage("B_lower_miss"),"lower_miss_55":low_old,
        "lower_miss_candidate":low_new,
        "upper_miss_B":coverage("B_upper_miss"),"upper_miss_55":high_old,
        "upper_miss_candidate":high_new,
        "mean_interval_width_candidate_f":coverage("new_90_width_f"),
        "tails":tail,"adverse_fold_count":len(adverse),
        "maximum_adverse_fold_delta_f":max([v["delta_to_B_crps_f"] for v in adverse],default=0.),
        "adverse_folds":adverse,
        "date_calibration_bands_unsatisfied":support_unsat,
        "date_calibration_bands_B_fallback":fallback,
        "station_stats":stations,"fold_stats":foldstats,"time_band_stats":timebands,
        "secondary_48_original_crps_f":station_day_mean(rows,"ref48_crps_f"),
        "secondary_48_new_shape_crps_f":station_day_mean(rows,"ref48_plus_new_shape_crps_f"),
        "secondary_48_55_shape_crps_f":station_day_mean(rows,"ref55_plus_ref48_crps_f"),
        "secondary_48_new_shape_delta_crps_f":station_day_mean(rows,"ref48_plus_new_shape_delta_f"),
        "frozen_B_parent_parity":s.get("baseline_parent_parity",{}),
        "test_keys":len(rows),"folds":len(folds),
        "station_dates":len({(r["station"],r["event_local_date"]) for r in rows}),
        "registered_protocol_sha256":sha(REGISTRY),
        "no_external_data_downloads":True,
        "not_genuine_chronological_confirmation":True,
        "source_receipt_availability_verified":False,
        "exchange_settlement_exact_bound":False,
        "production_candidate_enabled":False
    }


if __name__=="__main__":
    run()
