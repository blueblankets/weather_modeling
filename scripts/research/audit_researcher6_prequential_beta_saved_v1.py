"""Independent, no-refit saved-score audit of #94 original #55 beta-CDF mapping.

Verifies exact frozen B/#55 input rows, original 28 pretest coefficient
chronology, station time bands, weekly seven-calendar-day training cutoff,
recorded fit support and every original 42,657 B/#55/new continuous CDF,
grid CRPS and 90% tail indicator. Never fits the 25 beta options, never
collects weather or market outcomes and does not certify original receipt.
"""
from __future__ import annotations
import csv
import gzip
import hashlib
import json
import math
from collections import defaultdict
from datetime import date,datetime,timedelta
from pathlib import Path
from zoneinfo import ZoneInfo
import numpy as np
from scipy.special import betainc,betaincinv,expit,logit

ROOT=Path(__file__).resolve().parents[2]
ID="researcher6_prequential_beta_cdf_v1"
OUT=ROOT/"reports/research"/ID/"scored"
REGISTRY=ROOT/"experiments/registry"/(ID+".json")
REFB=ROOT/"reports/research/full_history_feature_mechanisms_v1/scored/B/predictions.csv.gz"
REF55=ROOT/"reports/research/researcher6_asymmetric_logistic_v1/scored/predictions.csv.gz"
COEF=ROOT/"reports/research/researcher6_asymmetric_logistic_v1/scored/coefficients.json"
FOLDS=ROOT/"reports/research/full_history_c1_baseline_v1/scored/folds.json"
SCHEMA=ROOT/"reports/research/full_history_c1_b_shadow_v1/SHADOW_INPUT_SCHEMA.json"
GRID=np.arange(40.,111.,1.)
LOG19=math.log(19)
ALLOWED={.7,.85,1.,1.15,1.3}
KEYS=("station","fold_id","event_local_date","decision_time_utc")


def sha(p):
    h=hashlib.sha256()
    with p.open("rb") as f:
        for v in iter(lambda:f.read(1<<20),b""):
            h.update(v)
    return h.hexdigest()


def original(path):
    d={}
    with gzip.open(path,"rt",encoding="utf8",newline="") as f:
        for r in csv.DictReader(f):
            k=tuple(r[x] for x in KEYS)
            if k in d:raise ValueError("duplicate original key")
            d[k]=r
    if len(d)!=42657:raise ValueError("missing original B/#55 keys")
    return d


def mean(rows,col):
    station=defaultdict(lambda:defaultdict(list))
    for r in rows:station[r["station"]][r["event_local_date"]].append(float(r[col]))
    if len(station)!=8:raise ValueError("not eight original stations")
    return float(np.mean([np.mean([np.mean(v) for v in d.values()])
                          for d in station.values()]))


def week_ci(rows,col,draws=3000):
    station=defaultdict(lambda:defaultdict(list))
    for r in rows:station[r["station"]][r["event_local_date"]].append(float(r[col]))
    rng=np.random.default_rng(20261103)
    vals=np.zeros(draws)
    for st,days in sorted(station.items()):
        a=np.array([np.mean(days[d]) for d in sorted(days)])
        n=len(a);start=rng.integers(0,n-6,size=(draws,math.ceil(n/7)))
        idx=(start[:,:,None]+np.arange(7)[None,None,:]).reshape(draws,-1)[:,:n]
        vals+=np.mean(a[idx],axis=1)/8
    return [float(v) for v in np.quantile(vals,[.025,.975])]


def run():
    manifest=json.loads((OUT/"manifest.json").read_text(encoding="utf8"))
    saved=json.loads((OUT/"metrics.json").read_text(encoding="utf8"))
    if sha(REGISTRY)!=manifest["registered_sha256"]:raise ValueError("preregistered SHA changed")
    for name,item in manifest["artifacts"].items():
        p=OUT/name
        if sha(p)!=item["sha256"] or p.stat().st_size!=item["bytes"]:
            raise ValueError("scored byte identity changed: "+name)
    if sha(REFB)!=manifest["original_B_predictions_sha256"] or sha(REF55)!=manifest["original_55_predictions_sha256"] or sha(COEF)!=manifest["original_55_coefficients_sha256"]:
        raise ValueError("source original B/#55 identity differs")
    b=original(REFB);prior=original(REF55)
    folds={(x["station"],str(x["fold_id"])):x for x in json.loads(FOLDS.read_text(encoding="utf8"))}
    coeff={(x["station"],str(x["fold_id"])):x for x in json.loads(COEF.read_text(encoding="utf8"))}
    if len(folds)!=28 or len(coeff)!=28 or set(folds)!=set(coeff):
        raise ValueError("not original B 28-fold state")
    tz=json.loads(SCHEMA.read_text(encoding="utf8"))["station_timezones"]
    notes=json.loads((OUT/"weekly_parameters.json").read_text(encoding="utf8"))
    state={(x["week_monday"],x["band"]):x for x in notes}
    if len(state)!=len(notes) or not notes:raise ValueError("duplicate/missing weekly beta state")
    original_days=defaultdict(set)
    for r in prior.values():original_days[(r["time_band"],r["station"])].add(r["event_local_date"])
    for key,x in state.items():
        monday=date.fromisoformat(x["week_monday"])
        cutoff=date.fromisoformat(x["last_eligible_event_date"])
        if monday.weekday()!=0 or cutoff!=monday-timedelta(days=7):
            raise RuntimeError("beta historical 7-day training embargo changed")
        expected={st:sum(date.fromisoformat(d)<=cutoff for d in ds)
                  for (band,st),ds in original_days.items() if band==x["band"]}
        expected={st:n for st,n in expected.items() if n}
        if (sum(expected.values())!=x["past_station_dates"] or
                len(expected)!=x["past_stations"] or
                min(expected.values(),default=0)!=x["smallest_station_date_support"]):
            raise RuntimeError("saved weekly training cutoff used a future/out-of-window station-date")
        if x["selected_alpha"] not in ALLOWED or x["selected_beta"] not in ALLOWED:
            raise RuntimeError("weekly beta shape not in prereg grid")
        if x["state"].startswith("ACTIVATED"):
            if not (x["past_station_dates"]>=60 and x["past_stations"]>=6
                    and x["smallest_station_date_support"]>=7 and
                    x["prior_mean_CRPS_gain_f"]<=-.004 and
                    x["prior_improving_stations"]>=5 and
                    x["prior_coverage_gain"]>=.003 and
                    x["prior_upper_miss_change"]<=.005):
                raise RuntimeError("nonidentical beta weekly training support or pre-score gate violated")
        elif (x["selected_alpha"],x["selected_beta"])!=(1.,1.):
            raise RuntimeError("frozen identity fallback changed")
    rows=[]
    with gzip.open(OUT/"predictions.csv.gz","rt",encoding="utf8",newline="") as f:
        for r in csv.DictReader(f):
            k=tuple(r[x] for x in KEYS)
            if k not in b or k not in prior:raise RuntimeError("extra/double original decision")
            old=b.pop(k);ref=prior.pop(k)
            st,fid,day,t=k
            fold=folds[(st,fid)]
            if (day not in fold["test_dates"] or
                    max(fold["calibration_dates"])>=min(fold["test_dates"]) or
                    (date.fromisoformat(min(fold["test_dates"]))-
                     date.fromisoformat(max(fold["calibration_dates"]))).days<2):
                raise RuntimeError("original B/#55 prior calendar/embargo broken")
            dt=datetime.fromisoformat(t.replace("Z","+00:00"))
            if dt.tzinfo is None:raise RuntimeError("source timestamp naive")
            local=dt.astimezone(ZoneInfo(tz[st]))
            clock=local.hour+local.minute/60.
            band=next((x for x,lo,hi in (("morning",5,9),("midday",9,14),("late",14,19.001)) if lo<=clock<hi),None)
            if (band!=r["time_band"] or band!=ref["time_band"] or
                    float(r["original_55_skew"])!=float(ref["selected_skew"]) or
                    float(coeff[(st,fid)]["bands"][band]["skew"])!=float(r["original_55_skew"])):
                raise RuntimeError("original clock/skew source time identity broken")
            week=date.fromisoformat(day)-timedelta(days=date.fromisoformat(day).weekday())
            note=state[(week.isoformat(),band)]
            if (r["training_week_monday"]!=week.isoformat() or
                    float(r["alpha"])!=note["selected_alpha"] or
                    float(r["beta"])!=note["selected_beta"]):
                raise RuntimeError("test row beta chosen after/preweek source leakage")
            for key1,value in (
                ("b_location_f",old["candidate_location_f"]),
                ("b_scale_f",old["candidate_scale_f"]),
                ("label_max_temp_f",old["label_max_temp_f"]),
                ("ref55_crps_f",ref["candidate_crps_f"]),
                ("b_crps_f",old["candidate_crps_degf"])
            ):
                if abs(float(r[key1])-float(value))>1e-8:
                    raise RuntimeError("original B/#55 source/label changed: "+key1)
            rows.append(r)
    if len(rows)!=42657 or b or prior:
        raise ValueError("original all-key output missing/extra")
    v=lambda k:np.array([float(x[k]) for x in rows])
    y=v("label_max_temp_f");mu=v("b_location_f");s=v("b_scale_f")
    e=v("original_55_skew");alpha=v("alpha");beta=v("beta")
    d=mu[:,None]-GRID[None,:]
    width=np.where(d>0,s[:,None]*(1+e[:,None]),s[:,None]*(1-e[:,None]))
    p55=expit(np.clip(d/width,-40,40))
    pB=expit(np.clip(d/s[:,None],-40,40))
    new=np.empty_like(p55)
    for a,bb in sorted(set(zip(alpha,beta))):
        indices=np.flatnonzero((alpha==a)&(beta==bb))
        new[indices]=p55[indices] if (a,bb)==(1.,1.) else 1-betainc(a,bb,1-p55[indices])
    if np.any(np.diff(new,axis=1)>1e-10) or not np.isfinite(new).all():
        raise RuntimeError("beta-CDF invalid target probability")
    target=(y[:,None]>=GRID[None,:]).astype(float)
    crps={
        "B":np.sum((pB-target)**2,axis=1),
        "55":np.sum((p55-target)**2,axis=1),
        "new":np.sum((new-target)**2,axis=1)
    }
    errors={key:float(np.max(abs(value-v({"B":"b_crps_f","55":"ref55_crps_f","new":"candidate_crps_f"}[key]))))
            for key,value in crps.items()}
    if any(z>1e-8 for z in errors.values()):
        raise RuntimeError("independent CRPS of full beta CDF differs "+str(errors))
    qlow=np.empty(len(rows));qhi=np.empty(len(rows));qmed=np.empty(len(rows))
    for a,bb in sorted(set(zip(alpha,beta))):
        idx=np.flatnonzero((alpha==a)&(beta==bb))
        for q,out in ((.05,qlow),(.95,qhi),(.5,qmed)):
            p=float(np.clip(betaincinv(a,bb,q),1e-12,1-1e-12))
            out[idx]=mu[idx]+np.where(p<.5,s[idx]*(1+e[idx]),s[idx]*(1-e[idx]))*logit(p)
    if np.any(qlow>qhi):
        raise RuntimeError("beta quantiles inconsistent")
    for field,actual in (
        ("candidate_90_covered",((y>=qlow)&(y<=qhi)).astype(int)),
        ("candidate_lower_miss",(y<qlow).astype(int)),
        ("candidate_upper_miss",(y>qhi).astype(int))
    ):
        if np.max(abs(actual-v(field)))>0:
            raise RuntimeError("beta interval status mismatch "+field)
    if np.max(abs(qmed-v("candidate_median_f")))>1e-8:
        raise RuntimeError("new beta-calibrated median changed")
    if abs(mean(rows,"delta_55_f")-saved["new_minus_55_f"])>1e-9 or abs(mean(rows,"delta_B_f")-saved["new_minus_B_f"])>1e-9:
        raise RuntimeError("station/date pooled CRPS mismatch")
    result={
        "experiment_id":ID,"verdict":"SAVED_BETA_WEEKLY_B55_DATE_AND_CDF_ARITHMETIC_PASS",
        "original_B_55_new_max_crps_errors":errors,
        "original_decisions":len(rows),"original_station_dates":len({(r["station"],r["event_local_date"]) for r in rows}),
        "original_folds":len(folds),"prior_lag_days":7,
        "number_week_band_states":len(state),
        "number_nonidentity_states":sum(x["state"].startswith("ACTIVATED") for x in notes),
        "new_minus_55_crps_f":mean(rows,"delta_55_f"),
        "new_minus_B_crps_f":mean(rows,"delta_B_f"),
        "non_gating_7observed_day_CI_55":week_ci(rows,"delta_55_f"),
        "non_gating_7observed_day_CI_B":week_ci(rows,"delta_B_f"),
        "saved_prediction_sha256":sha(OUT/"predictions.csv.gz"),
        "saved_training_state_sha256":sha(OUT/"weekly_parameters.json"),
        "saved_metric_sha256":sha(OUT/"metrics.json"),
        "no_new_fit_in_audit":True,"no_weather_data_download":True,
        "original_source_asof_receipts_proven":False,
        "true_proxy_label_plus7_day_availability_proven":False,
        "settlement_operator_bound":False,"fresh_confirmation":False
    }
    (OUT/"SAVED_OUTPUT_AUDIT.json").write_text(json.dumps(result,sort_keys=True,indent=2)+"\n",encoding="utf8")
    print(json.dumps(result,sort_keys=True,indent=2),flush=True)
    return result


if __name__=="__main__":run()
