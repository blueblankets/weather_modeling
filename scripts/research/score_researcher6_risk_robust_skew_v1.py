"""Registered #61 fixed B-asymmetric-shape, block-risk/coverage selection.

Immutable original C1+B ridge/scale/test folds and 42,657 decisions.
Fit no new B source model and download no weather data. Seven signed skews
are chosen on original pretest calibration date blocks with explicit
worst-block CRPS and empirical central-90% coverage safeguards. Every
retrospective score is exposed development, NEVER live confirmation.
"""
from __future__ import annotations
import csv
import gzip
import hashlib
import json
import math
import sys
from collections import defaultdict
from datetime import date
from pathlib import Path
import numpy as np

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/"scripts/research"))
import audit_researcher6_r5_clean_source_v1 as source
import score_researcher6_asymmetric_logistic_v1 as old
import score_researcher6_split_tail_coverage_v1 as helper

EXPERIMENT="researcher6_risk_robust_skew_v1"
REGISTRY=ROOT/"experiments/registry"/(EXPERIMENT+".json")
OUTPUT=ROOT/"reports/research"/EXPERIMENT/"scored"
GRID=old.GRID
SKEWS=(-.45,-.30,-.15,0.,.15,.30,.45)
BANDS=old.BANDS
LOG19=math.log(19)
MIN_DAYS=21
MIN_BLOCK_DAYS=7
CRPS_MEAN_W=.60
CRPS_WORST_BLOCK_W=.40
SKEW_PENALTY=.015
COVERAGE_PENALTY=.75
COVERAGE_GUARD=.005
REF55=helper.REF55
REF55_SHA=helper.REF55_SHA
REF48=helper.REF48
REF48_SHA=helper.REF48_SHA
NKEYS=42657
NFOLDS=28


def original_blocks(cal_dates:list[str]):
    dates=sorted(set(cal_dates))
    if len(dates)!=30:
        raise ValueError("source fold does not have 30 calibration dates")
    blocks=[set(dates[i:i+10]) for i in (0,10,20)]
    if any(len(b)!=10 for b in blocks) or set.union(*blocks)!=set(dates):
        raise ValueError("chronological ten-day blocks overlap or are incomplete")
    if not max(blocks[0])<min(blocks[1]) or not max(blocks[1])<min(blocks[2]):
        raise ValueError("chronological order reversed")
    return blocks


def date_mean(values,days):
    return helper.date_mean(values,days)


def score_grid(loc,labels,scale,skew):
    target=(labels[:,None]>=GRID[None,:]).astype(float)
    prob=old.skewed_survival(loc,scale,skew)
    return np.sum((prob-target)**2,axis=1)


def coverage_grid(loc,labels,scale,skew):
    lo=loc-LOG19*scale*(1+skew)
    hi=loc+LOG19*scale*(1-skew)
    return (labels>=lo)&(labels<=hi)


def select_risk_skew(loc,labels,dates,calibration_blocks,scale):
    """Exactly frozen worst-three-block risk and B coverage guard.

    'dates' are this band only, while 10-date blocks originate from the
    ORIGINAL outer calibration date set, never future test labels. Equal
    calendar-day weights prevent 15min pseudo-replication in fitting.
    """
    if len(loc)!=len(labels) or len(loc)!=len(dates):
        raise ValueError("calibration label/center/date rows unaligned")
    days=set(dates)
    support=[len(days & b) for b in calibration_blocks]
    if len(days)<MIN_DAYS or any(v<MIN_BLOCK_DAYS for v in support):
        return 0.,{
            "status":"B_FALLBACK_INSUFFICIENT_INDEPENDENT_DATE_SUPPORT",
            "band_dates":len(days),"dates_per_block":support,
            "selected_skew":0.,"eligible_skews":[0.],
            "scores_by_skew":{}
        }
    if not np.isfinite(labels).all() or not np.isfinite(loc).all():
        raise ValueError("calibration has nonfinite label/location")
    b_cov=date_mean(coverage_grid(loc,labels,scale,0.),dates)
    by_skew={}
    eligible=[]
    for e in SKEWS:
        loss=score_grid(loc,labels,scale,e)
        mean=date_mean(loss,dates)
        risk=[]
        for original in calibration_blocks:
            ix=np.array([i for i,d in enumerate(dates) if d in original],dtype=int)
            if len(set(dates[i] for i in ix))<MIN_BLOCK_DAYS:
                raise RuntimeError("block support changed mid-calibration")
            risk.append(date_mean(loss[ix],[dates[i] for i in ix]))
        worst=max(risk)
        cov=date_mean(coverage_grid(loc,labels,scale,e),dates)
        eligible_cov=cov>=b_cov-COVERAGE_GUARD-1e-12
        objective=(CRPS_MEAN_W*mean+CRPS_WORST_BLOCK_W*worst+
                   SKEW_PENALTY*e*e+COVERAGE_PENALTY*max(0.,.90-cov))
        by_skew[str(e)]={
            "mean_CRPS_f":mean,"three_block_CRPS_f":risk,
            "worst_block_CRPS_f":worst,
            "central90_calibration_coverage":cov,
            "original_B_calibration_coverage":b_cov,
            "passes_B_coverage_guard":bool(eligible_cov),
            "objective_f":objective
        }
        if eligible_cov:
            eligible.append(e)
    if 0. not in eligible:
        raise RuntimeError("original B e=0 baseline violated exact guard")
    selected=min(eligible,key=lambda e:(by_skew[str(e)]["objective_f"],abs(e),e))
    return float(selected),{
        "status":"CHRONOLOGICAL_WORST_BLOCK_CALIBRATED",
        "band_dates":len(days),"dates_per_block":support,
        "selected_skew":float(selected),"eligible_skews":list(eligible),
        "scores_by_skew":by_skew,
        "selected_calibration_B_coverage":b_cov,
        "selected_calibration_coverage":by_skew[str(selected)]["central90_calibration_coverage"]
    }


def run():
    registry=json.loads(REGISTRY.read_text(encoding="utf-8"))
    if registry["experiment_id"]!=EXPERIMENT or registry["search_limit"]!=1:
        raise RuntimeError("original frozen #61 registered configuration changed")
    ref55=helper.read_fixed(REF55,REF55_SHA)
    ref48=helper.read_fixed(REF48,REF48_SHA)
    r5=source.load_r5_scorer()
    r5.guard_registry()
    original=r5.read_original()
    cfg=r5.strict_source_paths(r5.family.load_config(r5.family.CFG))
    base,_,_,folds,_,rows,side,_,_,_,features=r5.family.prepare(cfg,"B")
    if (len(folds)!=NFOLDS or len(original)!=NKEYS or set(original)!=set(ref55) or
            set(original)!=set(ref48) or len(features)!=4 or
            source.source_redirects.get("B_sidecar",{}).get("actual_sha256")!=source.B_SIDECAR_SHA):
        raise RuntimeError("frozen original B/source/comparator identity changed")
    v5=base.V5
    alphas=list(map(float,cfg["model"]["ridge_alphas"]))
    s0,s1,step=map(float,cfg["model"]["scale_grid_degf"])
    scales=np.arange(s0,s1+step/2,step)
    model_B,parity=r5.verify_baseline(folds,original,base,rows,side,features,v5,alphas,scales)
    if parity["verdict"]!="PASS" or parity["decision_keys"]!=NKEYS:
        raise RuntimeError("original frozen B source model reproduction failed")
    print("#61 ORIGINAL C1+B REPRODUCED EXACTLY ON 28 FOLDS",flush=True)
    zones=json.loads((ROOT/"reports/research/full_history_c1_b_shadow_v1/SHADOW_INPUT_SCHEMA.json").read_text(encoding="utf-8"))["station_timezones"]
    scored=[];coeffs=[];used=set()
    for fold in folds:
        st,fid=fold["station"],int(fold["fold_id"])
        blocks=original_blocks(fold["calibration_dates"])
        if max(blocks[2])>=min(fold["test_dates"]):
            raise ValueError("calibration event date reaches heldout test")
        cal=base.rows_for_dates(rows[st],fold["calibration_dates"])
        test=base.rows_for_dates(rows[st],fold["test_dates"])
        cal,_=r5.family.append_family(cal,side,features)
        test,_=r5.family.append_family(test,side,features)
        ca,te=v5.arrays(cal),v5.arrays(test)
        ridge,scale=model_B[(st,fid)]
        calcenter=v5.candidate_location(ca,v5.predict_ridge(ca["features"],ridge))
        testcenter=v5.candidate_location(te,v5.predict_ridge(te["features"],ridge))
        cband=np.array([old.local_band(r["time"],zones[st]) for r in cal])
        tband=np.array([old.local_band(r["time"],zones[st]) for r in test])
        state={}
        for band,_,_ in BANDS:
            ix=np.flatnonzero(cband==band)
            selected,info=select_risk_skew(
                calcenter[ix],ca["labels"][ix],[ca["dates"][i] for i in ix],blocks,scale
            )
            state[band]={"skew":selected,"calibration":info}
        target=(te["labels"][:,None]>=GRID[None,:]).astype(float)
        candidate=np.empty((len(test),len(GRID)))
        for band,_,_ in BANDS:
            ix=np.flatnonzero(tband==band)
            if len(ix):
                candidate[ix]=old.skewed_survival(testcenter[ix],scale,state[band]["skew"])
        if not np.isfinite(candidate).all() or np.any(np.diff(candidate,axis=1)>1e-12):
            raise ValueError("invalid candidate temperature survival probabilities")
        candidatecrps=np.sum((candidate-target)**2,axis=1)
        for i,r in enumerate(test):
            key=(st,fid,r["date"],r["time"])
            if key in used or key not in original or key not in ref55 or key not in ref48:
                raise ValueError("duplicate/missing heldout test key")
            used.add(key)
            baseline=original[key];old55=ref55.pop(key);old48=ref48.pop(key)
            mu=float(baseline["candidate_location_f"]);label=float(te["labels"][i])
            if (abs(mu-testcenter[i])>1e-8 or
                    abs(scale-float(baseline["candidate_scale_f"]))>1e-10 or
                    abs(label-float(baseline["label_max_temp_f"]))>1e-10 or
                    abs(label-float(old55["label_max_temp_f"]))>1e-10 or
                    abs(label-float(old48["label_max_temp_f"]))>1e-10):
                raise ValueError("original B and saved reference location/scale/labels not equal")
            skew=state[tband[i]]["skew"]
            low=mu-LOG19*scale*(1+skew)
            high=mu+LOG19*scale*(1-skew)
            blo=mu-LOG19*scale;bhi=mu+LOG19*scale
            oldskew=float(old55["selected_skew"])
            o_lo=mu-LOG19*scale*(1+oldskew)
            o_hi=mu+LOG19*scale*(1-oldskew)
            other_center=float(old48["candidate_location_f"])
            if abs(float(old48["b_scale_f"])-scale)>1e-10:
                raise ValueError("#48 original saved logistic scale changed")
            otherprob=old.skewed_survival(np.array([other_center]),scale,skew)[0]
            othercrps=float(np.sum((otherprob-target[i])**2))
            bcrps=float(baseline["candidate_crps_degf"])
            xcrps=float(candidatecrps[i])
            ref55crps=float(old55["candidate_crps_f"])
            scored.append({
                "station":st,"fold_id":fid,"event_local_date":r["date"],
                "decision_time_utc":r["time"],"local_time":baseline["local_time"],
                "time_band":tband[i],"selected_skew":skew,
                "label_max_temp_f":label,"b_location_f":mu,"b_scale_f":float(scale),
                "B_features_complete":int(np.isfinite(te["features"][i,-4:]).all()),
                "b_crps_f":bcrps,"candidate_crps_f":xcrps,
                "ref55_crps_f":ref55crps,
                "delta_crps_f":xcrps-bcrps,"delta_vs_55_crps_f":xcrps-ref55crps,
                "B_90_covered":int(blo<=label<=bhi),
                "ref55_90_covered":int(o_lo<=label<=o_hi),
                "candidate_90_covered":int(low<=label<=high),
                "B_lower_miss":int(label<blo),"B_upper_miss":int(label>bhi),
                "ref55_lower_miss":int(label<o_lo),"ref55_upper_miss":int(label>o_hi),
                "candidate_lower_miss":int(label<low),"candidate_upper_miss":int(label>high),
                "B_90_interval_width_f":float(bhi-blo),
                "candidate_90_interval_width_f":float(high-low),
                "b_absolute_error_f":abs(label-mu),
                "candidate_absolute_error_f":abs(label-mu),
                "ref48_center_f":other_center,
                "ref48_crps_f":float(old48["candidate_crps_f"]),
                "ref48_plus_robust_shape_crps_f":othercrps,
                "ref55_plus_ref48_shape_crps_f":float(old55["secondary_ref48_skew_crps_f"])
            })
        coeffs.append({
            "station":st,"fold_id":fid,"original_B_alpha":float(ridge["alpha"]),
            "original_B_scale_f":float(scale),
            "calibration_dates":sorted(fold["calibration_dates"]),
            "calibration_three_10date_blocks":[sorted(x) for x in blocks],
            "test_dates":sorted(fold["test_dates"]),"bands":state
        })
        print("RISK_SKEW",st,fid,{band:state[band]["skew"] for band,_,_ in BANDS},flush=True)
    if len(used)!=NKEYS or set(original)!=used or ref55 or ref48:
        raise RuntimeError("full original 42657-key reference set not preserved")
    score_summary=r5.summarize(scored,coeffs)
    metrics=make_metrics(scored,coeffs,score_summary,r5)
    OUTPUT.mkdir(parents=True,exist_ok=True)
    r5.write_gzip(OUTPUT/"predictions.csv.gz",scored)
    (OUTPUT/"coefficients.json").write_text(json.dumps(coeffs,sort_keys=True,indent=2)+"\n",encoding="utf-8")
    (OUTPUT/"metrics.json").write_text(json.dumps(metrics,sort_keys=True,indent=2)+"\n",encoding="utf-8")
    manifest={
        "experiment_id":EXPERIMENT,"registration_sha256":helper.sha(REGISTRY),
        "frozen_B_sha256":source.B_PRED_SHA,
        "clean_B_sidecar_sha256":source.B_SIDECAR_SHA,
        "ref55_sha256":REF55_SHA,"ref48_sha256":REF48_SHA,
        "canonical_stage1_sha256":"3c9f3d456b4a90efaae1867c2446cd7310f7b8d53c162cdf5c799095885b3325",
        "live_candidate_enabled":False,"exact_settlement_outcome_bound":False,
        "evidence":"EXPOSED_DEVELOPMENT_ONLY",
        "artifacts":{p.name:{"sha256":helper.sha(p),"bytes":p.stat().st_size}
                     for p in (OUTPUT/"predictions.csv.gz",OUTPUT/"coefficients.json",OUTPUT/"metrics.json")}
    }
    (OUTPUT/"manifest.json").write_text(json.dumps(manifest,sort_keys=True,indent=2)+"\n",encoding="utf-8")
    print(json.dumps({
        "verdict":metrics["registered_gate_verdict"],
        "B_crps":metrics["mean_B_crps_f"],
        "new_crps":metrics["mean_candidate_crps_f"],
        "ref55_crps":metrics["mean_55_crps_f"],
        "new_minus_B":metrics["delta_vs_B_crps_f"],
        "new_minus_55":metrics["delta_vs_55_crps_f"],
        "coverage_B":metrics["coverage_B"],
        "coverage_55":metrics["coverage_55"],
        "coverage_new":metrics["coverage_candidate"],
        "CI":metrics["paired_date_CI_to_B"],
        "improving_stations":metrics["improving_station_count"],
        "adverse_folds":metrics["adverse_fold_count"]
    },indent=2),flush=True)
    return metrics


def make_metrics(rows,coeffs,summary,r5):
    g=lambda field:helper.station_day_mean(rows,field)
    v=lambda field:float(np.mean([r[field] for r in rows]))
    station_summary={}
    for st in sorted({r["station"] for r in rows}):
        sub=[r for r in rows if r["station"]==st]
        station_summary[st]={
            "decisions":len(sub),
            "dates":len({r["event_local_date"] for r in sub}),
            "candidate_minus_B_crps_f":helper.station_day_mean(sub,"delta_crps_f"),
            "candidate_minus_55_crps_f":helper.station_day_mean(sub,"delta_vs_55_crps_f"),
            "paired_date_CI_to_B":list(map(float,r5.date_ci(sub,"delta_crps_f"))),
            "coverage_B":float(np.mean([r["B_90_covered"] for r in sub])),
            "coverage_55":float(np.mean([r["ref55_90_covered"] for r in sub])),
            "coverage_new":float(np.mean([r["candidate_90_covered"] for r in sub])),
            "lower_miss_new":float(np.mean([r["candidate_lower_miss"] for r in sub])),
            "upper_miss_new":float(np.mean([r["candidate_upper_miss"] for r in sub]))
        }
    foldgroups=defaultdict(list)
    for r in rows:
        foldgroups[(r["station"],int(r["fold_id"]))].append(r)
    foldsummary=[{
        "station":st,"fold_id":fid,"decisions":len(rr),
        "station_dates":len({r["event_local_date"] for r in rr}),
        "candidate_minus_B_crps_f":helper.station_day_mean(rr,"delta_crps_f"),
        "candidate_minus_55_crps_f":helper.station_day_mean(rr,"delta_vs_55_crps_f"),
        "coverage_B":float(np.mean([r["B_90_covered"] for r in rr])),
        "coverage_new":float(np.mean([r["candidate_90_covered"] for r in rr]))
    } for (st,fid),rr in sorted(foldgroups.items())]
    adverse=[x for x in foldsummary if x["candidate_minus_B_crps_f"]>1e-12]
    per_time={}
    for band,_,_ in BANDS:
        sub=[r for r in rows if r["time_band"]==band]
        per_time[band]={
            "decisions":len(sub),"crps_delta_to_B":helper.station_day_mean(sub,"delta_crps_f"),
            "crps_delta_to_55":helper.station_day_mean(sub,"delta_vs_55_crps_f"),
            "coverage_B":float(np.mean([r["B_90_covered"] for r in sub])),
            "coverage_55":float(np.mean([r["ref55_90_covered"] for r in sub])),
            "coverage_new":float(np.mean([r["candidate_90_covered"] for r in sub])),
            "lower_miss_new":float(np.mean([r["candidate_lower_miss"] for r in sub])),
            "upper_miss_new":float(np.mean([r["candidate_upper_miss"] for r in sub]))
        }
    improved=sum(x["candidate_minus_B_crps_f"]<0 for x in station_summary.values())
    B=g("b_crps_f");old55=g("ref55_crps_f");new=g("candidate_crps_f")
    delt=new-B;d55=new-old55
    ci=list(map(float,r5.date_ci(rows,"delta_crps_f")))
    coverage_B=v("B_90_covered");coverage_55=v("ref55_90_covered")
    coverage_new=v("candidate_90_covered")
    lower_new=v("candidate_lower_miss");upper_new=v("candidate_upper_miss")
    lower_55=v("ref55_lower_miss");upper_55=v("ref55_upper_miss")
    fold_pass=len(adverse)<=4 and max([x["candidate_minus_B_crps_f"] for x in adverse],default=0.)<=.07975
    station_pass=all(x["candidate_minus_B_crps_f"]<=.02 and x["paired_date_CI_to_B"][0]<=0 for x in station_summary.values())
    coverage_station_pass=all(x["coverage_new"]>=x["coverage_B"]-.025 for x in station_summary.values())
    skill_pass=(delt<=-.010 and ci[1]<0 and d55<=.008 and improved>=6)
    coverage_pass=(coverage_new>=coverage_55+.005 and coverage_new>=coverage_B-.005
                   and coverage_station_pass and lower_new<=lower_55+.010
                   and upper_new<=upper_55+.010)
    tail=summary["tails"]
    tail_pass=(tail["p95_absolute_error_degradation_f"]<=.25 and
               tail["ge5f_error_frequency_degradation"]<=.01 and
               tail["p99_crps_degradation_f"]<=.25)
    fallbacks=sum(v["calibration"]["status"].startswith("B_FALLBACK")
                  for f in coeffs for v in f["bands"].values())
    band_hard_guard_exclusions=sum(len(SKEWS)-len(v["calibration"]["eligible_skews"])
                  for f in coeffs for v in f["bands"].values()
                  if v["calibration"]["status"]!="B_FALLBACK_INSUFFICIENT_INDEPENDENT_DATE_SUPPORT")
    return {
        "experiment_id":EXPERIMENT,
        "registered_gate_verdict":"ADVANCE_FRESH_CONFIRMATION_ONLY" if
        skill_pass and coverage_pass and station_pass and fold_pass and tail_pass
        else "NO_ADVANCE",
        "gate_breakdown":{
            "skill_pass":bool(skill_pass),
            "coverage_pass":bool(coverage_pass),
            "station_safety_pass":bool(station_pass),
            "coverage_station_safety_pass":bool(coverage_station_pass),
            "fold_safety_pass":bool(fold_pass),
            "tail_safety_pass":bool(tail_pass)
        },
        "mean_B_crps_f":B,"mean_55_crps_f":old55,"mean_candidate_crps_f":new,
        "delta_vs_B_crps_f":delt,"delta_vs_55_crps_f":d55,
        "paired_date_CI_to_B":ci,
        "paired_date_CI_to_55":list(map(float,r5.date_ci(rows,"delta_vs_55_crps_f"))),
        "coverage_B":coverage_B,"coverage_55":coverage_55,
        "coverage_candidate":coverage_new,
        "lower_tail_miss_B":v("B_lower_miss"),"lower_tail_miss_55":lower_55,
        "lower_tail_miss_candidate":lower_new,
        "upper_tail_miss_B":v("B_upper_miss"),"upper_tail_miss_55":upper_55,
        "upper_tail_miss_candidate":upper_new,
        "interval_width_max_difference_B_f":float(max(
            abs(r["candidate_90_interval_width_f"]-r["B_90_interval_width_f"]) for r in rows)),
        "station_stats":station_summary,"fold_stats":foldsummary,"time_bands":per_time,
        "adverse_fold_count":len(adverse),
        "maximum_adverse_fold_crps_f":max([x["candidate_minus_B_crps_f"] for x in adverse],default=0.),
        "adverse_folds":adverse,
        "improving_station_count":improved,
        "B_fallback_band_count":fallbacks,"calibration_rejected_coverage_skews":band_hard_guard_exclusions,
        "tails":tail,"test_keys":len(rows),
        "station_dates":len({(r["station"],r["event_local_date"]) for r in rows}),
        "folds":len(coeffs),
        "secondary_saved48_original_crps":g("ref48_crps_f"),
        "secondary_saved48_plus_robust_skew_crps":g("ref48_plus_robust_shape_crps_f"),
        "secondary_saved48_plus_old55_skew_crps":g("ref55_plus_ref48_shape_crps_f"),
        "frozen_B_model_reproduction":summary.get("baseline_parent_parity",{}),
        "frozen_registration_sha256":helper.sha(REGISTRY),
        "historically_exposed_test_only":True,
        "source_first_ready_certified":False,
        "exact_Kalshi_settlement_bound":False,
        "production_enabled":False,"new_weather_data_downloaded":False
    }


if __name__=="__main__":
    run()
