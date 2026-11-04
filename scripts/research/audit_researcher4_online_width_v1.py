"""Standalone integrity/chronology/score audit of Researcher 4 width output.

Verifies immutable B, output hashes, exact decision keys, label cutoff and
independently re-evaluates all 42,657 B/candidate logistic probabilities.
"""
from __future__ import annotations

import csv
import gzip
import hashlib
import json
import math
from collections import defaultdict
from datetime import date, timedelta
from pathlib import Path

import numpy as np

BASE = Path(__file__).resolve().parents[2]
NAME = "researcher4_online_width_v1"
DATA = BASE / "reports/research" / NAME / "scored"
PARENT = BASE / "reports/research/full_history_feature_mechanisms_v1/scored/B/predictions.csv.gz"
REGISTRY = BASE / "experiments/registry" / f"{NAME}.json"


def sha(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f,"sha256").hexdigest()


def read(path):
    with gzip.open(path,"rt",encoding="utf-8",newline="") as f:
        return list(csv.DictReader(f))


def metric(labels,loc,scale):
    thresholds = np.arange(40,111,dtype=float)
    logits = np.clip((loc[:,None]-thresholds[None,:])/scale[:,None],-40,40)
    forecast = 1/(1+np.exp(-logits))
    return np.sum((forecast-(labels[:,None]>=thresholds))**2,axis=1)


def shared_date_bootstrap(rows, n=4000, seed=20261105):
    """Resample event dates jointly across stations to retain shared weather shocks."""
    g=defaultdict(list)
    for r in rows:
        g[(r["station"],r["event_local_date"])].append(float(r["delta_crps_f"]))
    stations=sorted({s for s,d in g}); dates=sorted({d for s,d in g}); index={d:i for i,d in enumerate(dates)}
    values=np.full((len(stations),len(dates)),np.nan,dtype=float)
    for j,s in enumerate(stations):
        for (ss,d),v in g.items():
            if ss==s: values[j,index[d]]=np.mean(v)
    rng=np.random.default_rng(seed)
    draws=[]
    for _ in range(n):
        sample=rng.integers(0,len(dates),size=len(dates))
        with np.errstate(invalid="ignore"):
            mean=np.nanmean(values[:,sample],axis=1)
        if np.all(np.isfinite(mean)):
            draws.append(float(np.mean(mean)))
    return {"calendar_dates":len(dates),"valid_draws":len(draws),
            "shared_date_bootstrap_95pct_ci_f":[float(x) for x in np.quantile(draws,[.025,.975])]}


def seven_day_block_bootstrap(rows, n=4000, seed=20261106):
    """Diagnostic circular-week blocks preserve within-week temporal dependence."""
    byday=defaultdict(list)
    for r in rows:
        byday[(r["station"],r["event_local_date"])].append(float(r["delta_crps_f"]))
    stations=sorted({s for s,d in byday})
    days=sorted({d for s,d in byday})
    idx={d:i for i,d in enumerate(days)}
    values=np.full((len(stations),len(days)),np.nan)
    for i,station in enumerate(stations):
        for (s,day),v in byday.items():
            if s==station:values[i,idx[day]]=np.mean(v)
    rng=np.random.default_rng(seed)
    samples=[]
    for _ in range(n):
        blocks=[]
        while len(blocks)<len(days):
            start=int(rng.integers(0,len(days)))
            blocks.extend((start+j)%len(days) for j in range(7))
        with np.errstate(invalid="ignore"):
            means=np.nanmean(values[:,blocks[:len(days)]],axis=1)
        if np.all(np.isfinite(means)):
            samples.append(float(np.mean(means)))
    return {"block_length_days":7,"sampled_calendar_days":len(days),
            "valid_draws":len(samples),
            "circular_seven_day_block_bootstrap_95pct_ci_f":[float(x) for x in np.quantile(samples,[.025,.975])]}


def independently_check_training_factors(source_rows, folds, policy):
    """Recompute every multiplier from *eligible earlier* OOF station-days."""
    factors=np.asarray(policy["scale_multipliers"],dtype=float)
    stats=defaultdict(lambda:[np.zeros(len(factors),dtype=float),0])
    for start in range(0,len(source_rows),500):
        part=source_rows[start:start+500]
        y=np.asarray([float(r["label_max_temp_f"]) for r in part]); loc=np.asarray([float(r["candidate_location_f"]) for r in part]); width=np.asarray([float(r["candidate_scale_f"]) for r in part]);
        grid=np.arange(40,111,dtype=float)
        probs=1/(1+np.exp(-np.clip((loc[:,None,None]-grid[None,None,:])/(width[:,None,None]*factors[None,:,None]),-40,40)))
        scores=np.square(probs-(y[:,None,None]>=grid[None,None,:])).sum(axis=2)
        for r,values in zip(part,scores):
            time=int(r["local_time"].split(":")[0]); band=0 if time<10 else 1 if time<15 else 2
            entry=stats[(r["station"],r["event_local_date"],band)]
            entry[0][:]+=values; entry[1]+=1
    byband=defaultdict(list)
    for (station,dt,band),(values,n) in stats.items():
        byband[band].append((station,dt,values/n))
    audited=0
    for fold in folds:
        cutoff=fold["training_date_exclusive_upper_bound"]
        for band in (0,1,2):
            usable=[(s,dt,v) for s,dt,v in byband[band] if dt<cutoff]
            assert all(dt<cutoff for _,dt,_ in usable)
            expected=1.0
            station_days=defaultdict(list)
            for s,dt,v in usable:station_days[s].append(v)
            eligible={s:np.mean(v,axis=0) for s,v in station_days.items()
                      if len(v)>=policy["min_station_dates_in_global_pool"]}
            if (len(usable)>=policy["min_global_station_dates"] and
                sum(len(station_days[s]) for s in eligible)>=policy["min_global_station_dates"]):
                global_scores=np.mean(list(eligible.values()),axis=0)
                local=station_days.get(fold["station"],[])
                w=len(local)/(len(local)+policy["station_shrinkage_pseudo_dates"]) if len(local)>=policy["min_station_dates_for_local"] else 0.
                local_scores=np.mean(local,axis=0) if w else global_scores
                objective=(1-w)*global_scores+w*local_scores+policy["log_multiplier_quadratic_penalty_f"]*np.log(factors)**2
                best=min(range(len(factors)),key=lambda i:(float(objective[i]),abs(math.log(factors[i])),abs(factors[i]-1)))
                expected=float(factors[best])
            observed=float(fold["band_decisions"][str(band)]["multiplier"])
            assert abs(observed-expected)<1e-12, (fold["station"],fold["fold_id"],band,expected,observed)
            audited+=1
    assert audited==84
    return audited


def run():
    reg=json.loads(REGISTRY.read_text(encoding="utf-8"))
    manifest=json.loads((DATA/"manifest.json").read_text(encoding="utf-8"))
    assert sha(REGISTRY)==manifest["registry_sha256"]
    assert sha(BASE/"scripts/research/score_researcher4_online_width_v1.py")==manifest["program_sha256"]
    assert sha(PARENT)==reg["parent_predictions_sha256"]==manifest["parent_predictions_sha256"]
    for name,contract in manifest["artifacts"].items():
        path=DATA/name
        assert path.is_file() and path.stat().st_size==contract["bytes"] and sha(path)==contract["sha256"]
    original=read(PARENT); result=read(DATA/"predictions.csv.gz")
    assert len(original)==len(result)==42657
    def key(r):return (r["station"],r["fold_id"],r["event_local_date"],r["decision_time_utc"])
    old={key(r):r for r in original}
    new={key(r):r for r in result}
    assert len(old)==len(new)==42657 and set(old)==set(new)
    folds=json.loads((DATA/"folds.json").read_text(encoding="utf-8"))
    assert len(folds)==28
    causal_factors_audited=independently_check_training_factors(original,folds,reg["model"])
    allowed={float(x) for x in reg["model"]["scale_multipliers"]}
    mapping={}
    for f in folds:
        base=(f["station"],str(f["fold_id"]))
        cutoff=(date.fromisoformat(f["test_start"])-timedelta(days=7)).isoformat()
        assert cutoff==f["training_date_exclusive_upper_bound"]
        assert base not in mapping
        mapping[base]=f
    max_b_error=0.;max_candidate_error=0.
    labels=[];centers=[];baseline_scales=[];candidate_scales=[];parents=[];candidates=[]
    for k,r in new.items():
        source=old[k]
        f=mapping[k[:2]]
        assert r["event_local_date"]>=f["test_start"]
        assert r["training_date_exclusive_upper_bound"]==f["training_date_exclusive_upper_bound"]
        assert f["training_date_exclusive_upper_bound"] < f["test_start"]
        assert r["local_time"]==source["local_time"]
        assert r["band"] in ("0","1","2")
        band=int(r["band"])
        selected=float(f["band_decisions"][str(band)]["multiplier"])
        assert selected in allowed and math.isclose(selected,float(r["scale_multiplier"]),abs_tol=1e-14)
        hour=int(r["local_time"].split(":")[0])
        assert band==(0 if hour<10 else 1 if hour<15 else 2)
        assert math.isclose(float(r["location_f"]),float(source["candidate_location_f"]),abs_tol=1e-12)
        assert math.isclose(float(r["label_f"]),float(source["label_max_temp_f"]),abs_tol=1e-12)
        assert math.isclose(float(r["bscale_f"]),float(source["candidate_scale_f"]),abs_tol=1e-12)
        assert math.isclose(float(r["candidate_scale_f"]),float(r["bscale_f"])*selected,abs_tol=1e-12)
        assert float(r["candidate_scale_f"])>0
        labels.append(float(r["label_f"])); centers.append(float(r["location_f"]))
        baseline_scales.append(float(r["bscale_f"]));candidate_scales.append(float(r["candidate_scale_f"]))
        parents.append(float(r["b_crps_f"]));candidates.append(float(r["candidate_crps_f"]))
        assert abs(float(source["candidate_crps_degf"])-float(r["b_crps_f"]))<1e-11
    labels=np.asarray(labels);centers=np.asarray(centers);baseline_scales=np.asarray(baseline_scales)
    candidate_scales=np.asarray(candidate_scales); parents=np.asarray(parents);candidates=np.asarray(candidates)
    for i in range(0,len(result),1024):
        baseline=metric(labels[i:i+1024],centers[i:i+1024],baseline_scales[i:i+1024]);candidate=metric(labels[i:i+1024],centers[i:i+1024],candidate_scales[i:i+1024])
        max_b_error=max(max_b_error,float(np.max(abs(baseline-parents[i:i+1024]))))
        max_candidate_error=max(max_candidate_error,float(np.max(abs(candidate-candidates[i:i+1024]))))
    assert max_b_error<1e-9 and max_candidate_error<1e-9
    metrics=json.loads((DATA/"metrics.json").read_text(encoding="utf-8"))
    per_station=defaultdict(lambda:defaultdict(list))
    for k,r in new.items():per_station[r["station"]][r["event_local_date"]].append(float(r["candidate_crps_f"])-float(r["b_crps_f"]))
    station_deltas={s:float(np.mean([np.mean(v) for v in ds.values()])) for s,ds in per_station.items()}
    mean=float(np.mean(list(station_deltas.values())))
    assert abs(mean-metrics["candidate_minus_b_equal_station_date_crps_f"])<1e-11
    assert all(abs(v-metrics["stations"][s]["delta_crps_f"])<1e-11 for s,v in station_deltas.items())
    # A central 90% interval is the 5th--95th percentile logistic interval.
    # Verify the safety metric independently to catch 80%-vs-90% confusion.
    for station in per_station:
        z=[r for r in result if r["station"]==station]
        baseline=np.mean([abs(float(r["label_f"])-float(r["location_f"])) <=
                          math.log(19)*float(r["bscale_f"]) for r in z])
        candidate=np.mean([abs(float(r["label_f"])-float(r["location_f"])) <=
                           math.log(19)*float(r["candidate_scale_f"]) for r in z])
        assert abs(float(baseline)-metrics["stations"][station]["b_90pct_coverage"])<1e-12
        assert abs(float(candidate)-metrics["stations"][station]["candidate_90pct_coverage"])<1e-12
    by_fold=[]
    for f in folds:
        subset=[float(new[k]["delta_crps_f"]) for k in new if k[0]==f["station"] and k[1]==str(f["fold_id"])]
        by_fold.append({"station":f["station"],"fold":f["fold_id"],"decisions":len(subset),"mean_delta_crps_f":float(np.mean(subset))})
    robustness=shared_date_bootstrap(result)
    weekly_robustness=seven_day_block_bootstrap(result)
    loo={s:float(np.mean([v for name,v in station_deltas.items() if name!=s])) for s in station_deltas}
    return {"verdict":"PASS", "frozen_parent_rows":len(original),"candidate_rows":len(result),"folds":len(folds),
            "chronological_training_factors_recomputed":causal_factors_audited,
            "max_parent_reconstruction_error_f":max_b_error,"max_candidate_reconstruction_error_f":max_candidate_error,
            "primary_delta_crps_f":mean,"shared_date_robustness":robustness,
            "seven_day_temporal_robustness":weekly_robustness,
            "leave_one_station_out_delta_f":loo,"fold_diagnostics":by_fold,
            "station_support":{s:len(days) for s,days in per_station.items()},
            "central_ninety_percent_coverage_verified_for_all_stations":True,
            "cross_station_lookahead":False,"source_downloads":False}


if __name__=="__main__":
    result=run()
    (DATA/"INDEPENDENT_OUTPUT_AUDIT.json").write_text(json.dumps(result,sort_keys=True,indent=2)+"\n",encoding="utf-8")
    print(json.dumps({k:result[k] for k in ("verdict","frozen_parent_rows","folds","primary_delta_crps_f","shared_date_robustness","max_candidate_reconstruction_error_f")},indent=2))
