"""Independent, no-refit full-key audit of R6 #65's one-sided tail correction.

Reconstruct all candidate and B/#55/#48 grid CRPS independently from the
saved numeric parameters; check frozen inputs, 28 parent calibration folds,
source-defined test-day chronology, all civil-time bands, exactly unchanged
upper tail, e>=0 original predictions, empirical one-sided miss diagnostics.
No external weather, model training, or forecast collection.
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
import audit_researcher6_risk_robust_saved_v1 as old_audit

ID="researcher6_fixed_lower_tail_v1"
OUT=ROOT/"reports/research"/ID/"scored"
REGISTRY=ROOT/"experiments/registry"/(ID+".json")
B=ROOT/"reports/research/full_history_feature_mechanisms_v1/scored/B/predictions.csv.gz"
R55=ROOT/"reports/research/researcher6_asymmetric_logistic_v1/scored/predictions.csv.gz"
R55COEF=ROOT/"reports/research/researcher6_asymmetric_logistic_v1/scored/coefficients.json"
R48=ROOT/"reports/research/researcher6_prequential_residual_v1/scored/predictions.csv.gz"
R60=ROOT/"reports/research/researcher6_split_tail_coverage_v1/scored/predictions.csv.gz"
R61=ROOT/"reports/research/researcher6_risk_robust_skew_v1/scored/predictions.csv.gz"
FOLDS=ROOT/"reports/research/full_history_c1_baseline_v1/scored/folds.json"
SCHEMA=ROOT/"reports/research/full_history_c1_b_shadow_v1/SHADOW_INPUT_SCHEMA.json"
GRID=np.arange(40.,111.,1.)
KEYS=("station","fold_id","event_local_date","decision_time_utc")
LOG19=math.log(19)


def sha(p):
    h=hashlib.sha256()
    with p.open("rb") as file:
        for part in iter(lambda:file.read(1<<20),b""):
            h.update(part)
    return h.hexdigest()


def read(path):
    with gzip.open(path,"rt",newline="",encoding="utf-8") as f:
        return {tuple(r[k] for k in KEYS):r for r in csv.DictReader(f)}


def independent_crps(y,mu,s,e,lower):
    diff=mu[:,None]-GRID[None,:]
    div=np.where(diff>0,s[:,None]*(1+e[:,None])*lower[:,None],
                 s[:,None]*(1-e[:,None]))
    p=1/(1+np.exp(-np.clip(diff/div,-40,40)))
    if not np.isfinite(p).all() or np.any(np.diff(p,axis=1)>1e-12):
        raise RuntimeError("candidate temperature distribution invalid")
    return np.sum((p-(y[:,None]>=GRID[None,:]).astype(float))**2,axis=1)


def run():
    manifest=json.loads((OUT/"manifest.json").read_text(encoding="utf-8"))
    scored=json.loads((OUT/"metrics.json").read_text(encoding="utf-8"))
    if sha(REGISTRY)!=manifest["registration_sha256"]:
        raise RuntimeError("registered #65 protocol hash changed")
    paths={"B":B,"55":R55,"55coeff":R55COEF,"48":R48,"60":R60,"61":R61}
    for name,path in paths.items():
        if sha(path)!=manifest["frozen_comparators_sha256"][name]:
            raise RuntimeError("immutable source/comparator hash changed "+name)
    for filename,state in manifest["artifacts"].items():
        path=OUT/filename
        if sha(path)!=state["sha256"] or path.stat().st_size!=state["bytes"]:
            raise RuntimeError("scored output corrupted: "+filename)
    original={name:read(path) for name,path in paths.items() if name!="55coeff"}
    if any(len(x)!=42657 for x in original.values()) or len({frozenset(x) for x in original.values()})!=1:
        raise RuntimeError("frozen key universe mismatch (duplicates/missing)")
    parent={ (f["station"],str(f["fold_id"])):f for f in json.loads(FOLDS.read_text(encoding="utf-8")) }
    coeff={ (f["station"],str(f["fold_id"])):f for f in json.loads(R55COEF.read_text(encoding="utf-8")) }
    if len(parent)!=28 or len(coeff)!=28 or set(parent)!=set(coeff):
        raise RuntimeError("invalid original 28-fold support")
    timezone=json.loads(SCHEMA.read_text(encoding="utf-8"))["station_timezones"]
    rows=[]
    with gzip.open(OUT/"predictions.csv.gz","rt",newline="",encoding="utf-8") as f:
        for r in csv.DictReader(f):
            k=tuple(r[c] for c in KEYS)
            if k not in original["B"] or k not in original["55"]:
                raise RuntimeError("new prediction outside original B/#55 keys")
            b=original["B"].pop(k);v55=original["55"].pop(k)
            v48=original["48"].pop(k);v60=original["60"].pop(k);v61=original["61"].pop(k)
            st,fid,day,t=k
            f0=parent[(st,fid)];fit=coeff[(st,fid)]
            if not (day in f0["test_dates"] and max(f0["calibration_dates"])<min(f0["test_dates"])
                    and fit["calibration_start"]==min(f0["calibration_dates"])
                    and fit["calibration_end"]==max(f0["calibration_dates"])):
                raise RuntimeError("original #55 calibration/test embargo or fold mismatched")
            instant=datetime.fromisoformat(t.replace("Z","+00:00"))
            if instant.tzinfo is None:
                raise RuntimeError("non-timezone decision time")
            civil=instant.astimezone(ZoneInfo(timezone[st])).strftime("%H:%M")
            bands=[name for name,start,end in (
                ("morning","05:00","09:00"),("midday","09:00","14:00"),("late","14:00","19:01")
            ) if start<=civil<end]
            if len(bands)!=1 or r["time_band"]!=bands[0] or r["selected_skew"]!=v55["selected_skew"]:
                raise RuntimeError("test clock or frozen #55 skew changed")
            e=float(v55["selected_skew"])
            if float(fit["bands"][bands[0]]["skew"])!=e:
                raise RuntimeError("#55 selected skew not from earlier original calibration")
            if float(r["lower_multiplier"])!=(1.20 if e<0 else 1.):
                raise RuntimeError("new candidate lower multiplier not frozen")
            for newval,priorval in (
                ("b_location_f",b["candidate_location_f"]),
                ("b_scale_f",b["candidate_scale_f"]),
                ("label_max_temp_f",b["label_max_temp_f"]),
                ("ref55_crps_f",v55["candidate_crps_f"]),
                ("ref48_center_f",v48["candidate_location_f"]),
                ("ref48_crps_f",v48["candidate_crps_f"]),
                ("ref60_crps_f",v60["new_crps_f"]),
                ("ref61_crps_f",v61["candidate_crps_f"])
            ):
                if abs(float(r[newval])-float(priorval))>1e-9:
                    raise RuntimeError("original comparator row changed: "+newval)
            rows.append(r)
    if len(rows)!=42657 or any(original.values()):
        raise RuntimeError("exact all-key original population not preserved")
    v=lambda n:np.array([float(r[n]) for r in rows])
    y=v("label_max_temp_f");mu=v("b_location_f");s=v("b_scale_f")
    e=v("selected_skew");m=v("lower_multiplier")
    reconstructed={
        "B":independent_crps(y,mu,s,np.zeros(len(rows)),np.ones(len(rows))),
        "55":independent_crps(y,mu,s,e,np.ones(len(rows))),
        "candidate":independent_crps(y,mu,s,e,m),
        "secondary48":independent_crps(y,v("ref48_center_f"),s,e,m)
    }
    max_deviation={
        "B":float(np.max(abs(reconstructed["B"]-v("b_crps_f")))),
        "55":float(np.max(abs(reconstructed["55"]-v("ref55_crps_f")))),
        "candidate":float(np.max(abs(reconstructed["candidate"]-v("candidate_crps_f")))),
        "secondary48":float(np.max(abs(reconstructed["secondary48"]-v("ref48_plus_fixed_lower_crps_f"))))
    }
    if any(val>1e-8 for val in max_deviation.values()):
        raise RuntimeError("independent CRPS reconstruction mismatch "+str(max_deviation))
    for prefix,skew,mult in (
        ("B",np.zeros(len(rows)),np.ones(len(rows))),
        ("ref55",e,np.ones(len(rows))),
        ("candidate",e,m)
    ):
        lo=mu-LOG19*s*(1+skew)*mult
        hi=mu+LOG19*s*(1-skew)
        for col,result in (
            (prefix+"_lower_miss",(y<lo).astype(int)),
            (prefix+"_upper_miss",(y>hi).astype(int)),
            (prefix+"_90_covered",((y>=lo)&(y<=hi)).astype(int))
        ):
            if np.max(abs(v(col)-result))>0:
                raise RuntimeError("independent interval-tail miss mismatch: "+col)
    if (np.any(v("candidate_upper_miss")!=v("ref55_upper_miss")) or
            np.any((e>=0)&(abs(v("candidate_crps_f")-v("ref55_crps_f"))>1e-10))):
        raise RuntimeError("fixed correction altered upper tail or nonnegative-skew B/#55 baseline")
    primary=saved_mean(rows,"delta_to_B_crps_f")
    prior=saved_mean(rows,"delta_to_55_crps_f")
    if (abs(primary-scored["delta_vs_B_crps_f"])>1e-9 or
            abs(prior-scored["delta_vs_55_crps_f"])>1e-9):
        raise RuntimeError("station/day score aggregation changed")
    result={
        "experiment_id":ID,
        "verdict":"HASH_B_55_48_60_61_AND_SAVED_ONE_SIDED_CRPS_COVERAGE_PASS",
        "all_42657_decisions":len(rows),
        "original_folds":len(parent),
        "station_dates":len({(r["station"],r["event_local_date"]) for r in rows}),
        "max_independent_crps_reconstruction_deviation_f":max_deviation,
        "new_minus_B_crps_f":primary,"new_minus_55_crps_f":prior,
        "new_minus_B_non_gating_week_CI":old_audit.stationary_week_ci(rows,"delta_to_B_crps_f"),
        "new_minus_55_non_gating_week_CI":old_audit.stationary_week_ci(rows,"delta_to_55_crps_f"),
        "coverage_B":float(np.mean(v("B_90_covered"))),
        "coverage_55":float(np.mean(v("ref55_90_covered"))),
        "coverage_candidate":float(np.mean(v("candidate_90_covered"))),
        "changed_negative_e_rows":int(np.sum(e<0)),
        "upper_tail_identical_to_55":True,
        "unmodified_nonnegative_e_rows":int(np.sum(e>=0)),
        "score_sha256":sha(OUT/"predictions.csv.gz"),
        "no_weather_download":True,"no_fitted_candidate_parameter":True,
        "genuinely_future_outcome_confirmation":False,
        "source_receipt_timing_certified":False
    }
    (OUT/"SAVED_OUTPUT_AUDIT.json").write_text(json.dumps(result,sort_keys=True,indent=2)+"\n",encoding="utf-8")
    print(json.dumps(result,sort_keys=True,indent=2),flush=True)
    return result


def saved_mean(rows,name):
    g=defaultdict(lambda:defaultdict(list))
    for r in rows:
        g[r["station"]][r["event_local_date"]].append(float(r[name]))
    return float(np.mean([np.mean([np.mean(a) for a in d.values()]) for d in g.values()]))


if __name__=="__main__":
    run()
