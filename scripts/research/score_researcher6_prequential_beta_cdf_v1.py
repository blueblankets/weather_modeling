"""#94 single-shot weekly prequential beta-CDF calibration of frozen #55.

25 fixed alpha/beta probability-shape pairs; only prior OOF #55 forecasts
with ACIS proxy date <= target Monday-7 enter each weekly/clock-band fit.
Every original 42,657 test row remains in the score; no raw weather download,
no candidate refit to the same/current week's outcomes, no live inference.
"""
from __future__ import annotations
import csv
import gzip
import hashlib
import json
import math
import sys
from collections import defaultdict
from datetime import date,datetime,timedelta
from pathlib import Path
from zoneinfo import ZoneInfo
import numpy as np
from scipy.special import betainc,betaincinv,expit,logit

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/"scripts/research"))
import audit_researcher6_r5_clean_source_v1 as source
import audit_researcher6_physical_max_saved_v1 as independent

ID="researcher6_prequential_beta_cdf_v1"
REGISTRY=ROOT/"experiments/registry"/(ID+".json")
OUT=ROOT/"reports/research"/ID/"scored"
REF55=ROOT/"reports/research/researcher6_asymmetric_logistic_v1/scored/predictions.csv.gz"
REFB=ROOT/"reports/research/full_history_feature_mechanisms_v1/scored/B/predictions.csv.gz"
COEF55=ROOT/"reports/research/researcher6_asymmetric_logistic_v1/scored/coefficients.json"
FOLDS=ROOT/"reports/research/full_history_c1_baseline_v1/scored/folds.json"
SCHEMA=ROOT/"reports/research/full_history_c1_b_shadow_v1/SHADOW_INPUT_SCHEMA.json"
SHA55="88450c3bb59007c3967d83483cd8d678f809133a5cbaa3c817446e7cf532bb46"
SHAB="1f1cb3b930ff6312bb1ac38926b5b65fd0b7c9def9a52e6d0e9b3c1c7cc7660c"
SHACOEF="922f939dada8597474579a8fa3e00801fc63c152b75e367379f5459c1de1ed9b"
GRID=np.arange(40.,111.,1.)
SHAPES=(.70,.85,1.,1.15,1.30)
PAIRS=tuple((a,b) for a in SHAPES for b in SHAPES)
I0=PAIRS.index((1.,1.))
N=42657
BANDS=("morning","midday","late")
KEYS=("station","fold_id","event_local_date","decision_time_utc")
HORIZON_DAYS=7
PENALTY=.003
REQUIRED_GAIN=.004
REQUIRED_COVERAGE_GAIN=.003
MAX_UPPER_MISS_INCREASE=.005
MIN_STATIONS=6
MIN_STATION_DATES=60
MIN_DATES_PER_STATION=7
MIN_IMPROVED_STATIONS=5
LOG19=math.log(19)


def sha(path):
    h=hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda:f.read(1<<20),b""):
            h.update(chunk)
    return h.hexdigest()


def index(path,expected):
    if sha(path)!=expected:
        raise RuntimeError("original input source SHA changed: "+str(path))
    seen={}
    with gzip.open(path,"rt",encoding="utf8",newline="") as f:
        for r in csv.DictReader(f):
            key=tuple(r[k] for k in KEYS)
            if key in seen:raise RuntimeError("duplicate original decision key")
            seen[key]=r
    if len(seen)!=N:raise RuntimeError("original complete population is not 42657")
    return seen


def monday(d):
    return d-timedelta(days=d.weekday())


def original_survival(mu,scale,skew):
    d=mu[:,None]-GRID[None,:]
    s=np.where(d>0,scale[:,None]*(1+skew[:,None]),
               scale[:,None]*(1-skew[:,None]))
    p=expit(np.clip(d/s,-40,40))
    if not np.isfinite(p).all() or np.any(np.diff(p,axis=1)>1e-12):
        raise RuntimeError("original #55 non-monotone source")
    return p


def probabilities_and_training_arrays(mu,scale,skew,labels):
    orig=original_survival(mu,scale,skew)
    truth=(labels[:,None]>=GRID[None,:]).astype(float)
    n=len(mu);k=len(PAIRS)
    crps=np.empty((n,k),dtype=np.float64)
    coverage=np.empty((n,k),dtype=np.uint8)
    upper_miss=np.empty((n,k),dtype=np.uint8)
    lower_miss=np.empty((n,k),dtype=np.uint8)
    # PIT of original continuous two-piece logistic at original real-valued label.
    diff=labels-mu
    denom=np.where(diff<0,scale*(1+skew),scale*(1-skew))
    pit=expit(np.clip(diff/denom,-40,40))
    for i,(a,b) in enumerate(PAIRS):
        if i==I0:
            p=orig
            prob=pit
        else:
            p=1-betainc(a,b,1-orig)
            prob=betainc(a,b,pit)
        if np.any(np.diff(p,axis=1)>1e-10) or not np.isfinite(p).all():
            raise RuntimeError("beta CDF generated nonmonotone/NaN probability")
        crps[:,i]=np.sum((p-truth)**2,axis=1)
        lower_miss[:,i]=(prob<.05)
        upper_miss[:,i]=(prob>.95)
        coverage[:,i]=((prob>=.05)&(prob<=.95))
    return crps,coverage,lower_miss,upper_miss


def station_day_training_stats(rows,loss,cover,upper):
    by_group=defaultdict(list)
    for i,row in enumerate(rows):
        by_group[(row["station"],row["event_local_date"],row["time_band"])].append(i)
    groups=[]
    for (station,day,band),idx in sorted(by_group.items()):
        groups.append({
            "station":station,"event_day":day,"band":band,
            "loss":np.mean(loss[idx],axis=0),
            "coverage":np.mean(cover[idx],axis=0),
            "upper_miss":np.mean(upper[idx],axis=0)
        })
    return groups


def by_station_equal_days(groups,field):
    stations=defaultdict(list)
    for g in groups:stations[g["station"]].append(g[field])
    means={s:np.mean(vals,axis=0) for s,vals in stations.items()}
    return np.mean(list(means.values()),axis=0),means


def fit_week(band,monday_start,groups):
    cutoff=monday_start-timedelta(days=HORIZON_DAYS)
    past=[g for g in groups if g["band"]==band and
          date.fromisoformat(g["event_day"])<=cutoff]
    station_days=defaultdict(set)
    for g in past:station_days[g["station"]].add(g["event_day"])
    note={
        "band":band,"week_monday":monday_start.isoformat(),
        "last_eligible_event_date":cutoff.isoformat(),
        "past_station_dates":len(past),
        "past_stations":len(station_days),
        "smallest_station_date_support":min(map(len,station_days.values()),default=0),
        "candidate_pairs":len(PAIRS),"selected_alpha":1.,"selected_beta":1.,
        "state":"IDENTITY_INSUFFICIENT_PRIOR_SOURCE",
        "prior_mean_CRPS_gain_f":0.,
        "prior_coverage_gain":0.,
        "prior_upper_miss_change":0.,
        "prior_improving_stations":0
    }
    if (len(past)<MIN_STATION_DATES or len(station_days)<MIN_STATIONS or
            any(len(dates)<MIN_DATES_PER_STATION for dates in station_days.values())):
        return (1.,1.),note
    score,stations=by_station_equal_days(past,"loss")
    cover,_=by_station_equal_days(past,"coverage")
    upper,_=by_station_equal_days(past,"upper_miss")
    penalized=score+np.array([PENALTY*((a-1)**2+(b-1)**2) for a,b in PAIRS])
    choice=min(range(len(PAIRS)),key=lambda i:(
        float(penalized[i]), i!=I0,
        (PAIRS[i][0]-1)**2+(PAIRS[i][1]-1)**2,PAIRS[i]))
    improvement=float(score[choice]-score[I0])
    improving=sum(float(v[choice]-v[I0])<-1e-10 for v in stations.values())
    covgain=float(cover[choice]-cover[I0])
    uppergain=float(upper[choice]-upper[I0])
    note.update({
        "prior_mean_CRPS_gain_f":improvement,
        "prior_coverage_gain":covgain,
        "prior_upper_miss_change":uppergain,
        "prior_improving_stations":improving,
        "prior_reference_CRPS_f":float(score[I0]),
        "prior_selected_CRPS_f":float(score[choice])
    })
    if (choice!=I0 and improvement<=-REQUIRED_GAIN and
            improving>=MIN_IMPROVED_STATIONS and
            covgain>=REQUIRED_COVERAGE_GAIN and
            uppergain<=MAX_UPPER_MISS_INCREASE):
        note.update({
            "selected_alpha":PAIRS[choice][0],
            "selected_beta":PAIRS[choice][1],
            "state":"ACTIVATED_PAST_ONLY_PROPER_SCORE_AND_COVERAGE"
        })
        return PAIRS[choice],note
    note["state"]="IDENTITY_PAST_CALIBRATION_OR_SHARPNESS_GATE"
    return (1.,1.),note


def quantile(mu,s,e,alpha,beta,q):
    parent_p=float(betaincinv(alpha,beta,q))
    parent_p=np.clip(parent_p,1e-12,1-1e-12)
    width=np.where(parent_p<.5,s*(1+e),s*(1-e))
    return mu+width*logit(parent_p)


def pooled(rows,col):
    s=defaultdict(lambda:defaultdict(list))
    for r in rows:s[r["station"]][r["event_local_date"]].append(float(r[col]))
    if len(s)!=8:raise RuntimeError("original eight-station cohort missing")
    return float(np.mean([np.mean([np.mean(v) for v in dates.values()])
                          for dates in s.values()]))


def perstation(rows,col):
    byday=defaultdict(list)
    for r in rows:byday[r["event_local_date"]].append(float(r[col]))
    return float(np.mean([np.mean(v) for v in byday.values()]))


def summarize(rows,notes):
    r5=source.load_r5_scorer()
    mean=lambda col:pooled(rows,col)
    frac=lambda col:float(np.mean([r[col] for r in rows]))
    B=mean("b_crps_f");old=mean("ref55_crps_f");new=mean("candidate_crps_f")
    dB=new-B;d55=new-old
    ciB=list(map(float,r5.date_ci(rows,"delta_B_f")))
    ci55=list(map(float,r5.date_ci(rows,"delta_55_f")))
    groups=defaultdict(list);folds=defaultdict(list)
    for r in rows:
        groups[r["station"]].append(r)
        folds[(r["station"],int(r["fold_id"]))].append(r)
    station={}
    for st,rr in sorted(groups.items()):
        station[st]={
            "decisions":len(rr),"dates":len({r["event_local_date"] for r in rr}),
            "delta_B_f":perstation(rr,"delta_B_f"),
            "delta_55_f":perstation(rr,"delta_55_f"),
            "B_CI":list(map(float,r5.date_ci(rr,"delta_B_f"))),
            "coverage_B":float(np.mean([r["B_90_covered"] for r in rr])),
            "coverage_55":float(np.mean([r["ref55_90_covered"] for r in rr])),
            "coverage_new":float(np.mean([r["candidate_90_covered"] for r in rr]))
        }
    foldstats=[{
        "station":st,"fold_id":fid,"decisions":len(rr),
        "delta_B_f":perstation(rr,"delta_B_f"),
        "delta_55_f":perstation(rr,"delta_55_f"),
        "coverage_new":float(np.mean([r["candidate_90_covered"] for r in rr]))
    }for(st,fid),rr in sorted(folds.items())]
    adverse=[f for f in foldstats if f["delta_B_f"]>1e-12]
    bandstats={}
    for band in BANDS:
        subset=[r for r in rows if r["time_band"]==band]
        bandstats[band]={
            "decisions":len(subset),
            "delta_B_f":pooled(subset,"delta_B_f"),
            "delta_55_f":pooled(subset,"delta_55_f"),
            "coverage_B":float(np.mean([r["B_90_covered"] for r in subset])),
            "coverage_55":float(np.mean([r["ref55_90_covered"] for r in subset])),
            "coverage_new":float(np.mean([r["candidate_90_covered"] for r in subset]))
        }
    cB=frac("B_90_covered");c55=frac("ref55_90_covered");cn=frac("candidate_90_covered")
    improved_B=sum(v["delta_B_f"]<0 for v in station.values())
    improved_55=sum(v["delta_55_f"]<0 for v in station.values())
    station_coverage=all(v["coverage_new"]>=v["coverage_B"]-.025 for v in station.values())
    station_risk=all(v["delta_B_f"]<=.020 and v["B_CI"][0]<=0 for v in station.values())
    fold_risk=len(adverse)<=4 and max((x["delta_B_f"] for x in adverse),default=0)<=.079750
    score_risk=(d55<=-.005 and ci55[1]<0 and dB<=-.028 and ciB[1]<0
                and improved_55>=6 and improved_B>=6)
    coverage_risk=(cn>=c55+.005 and cn>=cB-.010 and
                   frac("candidate_lower_miss")<=frac("ref55_lower_miss")-.008
                   and frac("candidate_upper_miss")<=frac("ref55_upper_miss")+.005 and station_coverage)
    y=np.array([r["candidate_crps_f"] for r in rows])
    yb=np.array([r["b_crps_f"] for r in rows])
    err=np.array([r["candidate_median_absolute_error_f"] for r in rows])
    errb=np.array([r["B_median_absolute_error_f"] for r in rows])
    p99=float(np.quantile(y,.99)-np.quantile(yb,.99))
    e95=float(np.quantile(err,.95)-np.quantile(errb,.95))
    e5=float(np.mean(err>=5)-np.mean(errb>=5))
    tails=p99<=.25 and e95<=0 and e5<=0
    return {
        "experiment_id":ID,
        "registered_verdict":"ADVANCE_FRESH_CONFIRMATION_ONLY" if all((
            score_risk,coverage_risk,station_risk,fold_risk,tails)) else "NO_ADVANCE",
        "gates":{"CRPS_and_station_breadth":bool(score_risk),
                 "coverage_tail":bool(coverage_risk),
                 "station_CI_safety":bool(station_risk),"B_fold_safety":bool(fold_risk),
                 "p99_and_median_error":bool(tails),"station_coverage":bool(station_coverage)},
        "B_CRPS_f":B,"55_CRPS_f":old,"new_CRPS_f":new,
        "new_minus_B_f":dB,"new_minus_55_f":d55,
        "paired_date_CI_to_B":ciB,"paired_date_CI_to_55":ci55,
        "B_coverage":cB,"55_coverage":c55,"new_coverage":cn,
        "B_lower_miss":frac("B_lower_miss"),"55_lower_miss":frac("ref55_lower_miss"),
        "new_lower_miss":frac("candidate_lower_miss"),
        "B_upper_miss":frac("B_upper_miss"),"55_upper_miss":frac("ref55_upper_miss"),
        "new_upper_miss":frac("candidate_upper_miss"),
        "station_statistics":station,"fold_statistics":foldstats,"clock_statistics":bandstats,
        "improved_stations_vs_B":improved_B,"improved_stations_vs_55":improved_55,
        "adverse_B_folds":adverse,"adverse_B_fold_count":len(adverse),
        "max_adverse_B_fold_delta_f":max((x["delta_B_f"] for x in adverse),default=0),
        "p99_CRPS_delta_B":p99,"median_p95_absolute_error_delta_B":e95,
        "median_ge5f_error_frequency_delta_B":e5,
        "activated_weeks_bands":sum(x["state"].startswith("ACTIVATED") for x in notes),
        "total_week_band_states":len(notes),
        "modified_decisions":sum(r["alpha"]!=1 or r["beta"]!=1 for r in rows),
        "decisions":len(rows),"folds":len(folds),
        "station_dates":len({(r["station"],r["event_local_date"]) for r in rows}),
        "source_receipt_certified":False,"settlement_operator_bound":False,
        "live_shadow_enabled":False,"historically_exposed_ACIS_only":True,
        "no_weather_data_download":True
    }


def run():
    reg=json.loads(REGISTRY.read_text(encoding="utf8"))
    if reg["experiment_id"]!=ID or reg["search_limit"]!=1:
        raise RuntimeError("prescore registration drift")
    b=index(REFB,SHAB);old=index(REF55,SHA55)
    if set(b)!=set(old):raise RuntimeError("B/#55 original test keys differ")
    if sha(COEF55)!=SHACOEF:raise RuntimeError("original #55 fitted coefficients changed")
    fold_data=json.loads(FOLDS.read_text(encoding="utf8"))
    coeff={(x["station"],str(x["fold_id"])):x for x in
           json.loads(COEF55.read_text(encoding="utf8"))}
    if len(fold_data)!=28 or len(coeff)!=28:
        raise RuntimeError("original B 28 station folds incomplete")
    fdict={(x["station"],str(x["fold_id"])):x for x in fold_data}
    zones=json.loads(SCHEMA.read_text(encoding="utf8"))["station_timezones"]
    rows=list(old.values())
    for r in rows:
        key=tuple(r[k] for k in KEYS);f=(r["station"],r["fold_id"])
        parent=b[key]
        if (r["event_local_date"] not in fdict[f]["test_dates"] or
                max(fdict[f]["calibration_dates"])>=min(fdict[f]["test_dates"]) or
                (date.fromisoformat(min(fdict[f]["test_dates"]))-
                 date.fromisoformat(max(fdict[f]["calibration_dates"]))).days<2 or
                abs(float(r["b_location_f"])-float(parent["candidate_location_f"]))>1e-9 or
                abs(float(r["b_scale_f"])-float(parent["candidate_scale_f"]))>1e-9 or
                abs(float(r["label_max_temp_f"])-float(parent["label_max_temp_f"]))>1e-9):
            raise RuntimeError("original chronology/B source/model/target drift")
        utc=datetime.fromisoformat(r["decision_time_utc"].replace("Z","+00:00"))
        if utc.tzinfo is None:raise RuntimeError("naive source decision UTC")
        civil=utc.astimezone(ZoneInfo(zones[r["station"]]))
        hh=civil.hour+civil.minute/60.
        band=next((name for name,left,right in
                   (("morning",5,9),("midday",9,14),("late",14,19.001))
                   if left<=hh<right),None)
        if band!=r["time_band"] or float(coeff[f]["bands"][band]["skew"])!=float(r["selected_skew"]):
            raise RuntimeError("original #55 signed skew not from earlier frozen band")
    mu=np.array([float(r["b_location_f"]) for r in rows])
    s=np.array([float(r["b_scale_f"]) for r in rows])
    e=np.array([float(r["selected_skew"]) for r in rows])
    y=np.array([float(r["label_max_temp_f"]) for r in rows])
    orig=original_survival(mu,s,e)
    original_truth=(y[:,None]>=GRID[None,:]).astype(float)
    original_crps=np.sum((orig-original_truth)**2,axis=1)
    if np.max(abs(original_crps-np.array([float(r["candidate_crps_f"]) for r in rows])))>1e-8:
        raise RuntimeError("original all-key #55 historical proper score changed")
    loss,cover,lower,upper=probabilities_and_training_arrays(mu,s,e,y)
    if np.max(abs(loss[:,I0]-original_crps))>1e-8:
        raise RuntimeError("beta identity does not reconstruct exact #55")
    print("PRESCORE #94 EXACT ORIGINAL B/#55/FOLD/42657 ROW REPRODUCTION PASS",flush=True)
    groups=station_day_training_stats(rows,loss,cover,upper)
    weeks=sorted({monday(date.fromisoformat(r["event_local_date"])) for r in rows})
    state={};notes=[]
    for week in weeks:
        for band in BANDS:
            pair,note=fit_week(band,week,groups)
            state[(week.isoformat(),band)]=pair
            notes.append(note)
        print("WEEK_PAST_ONLY",week.isoformat(),
              {b:state[(week.isoformat(),b)] for b in BANDS},flush=True)
    selected=np.array([PAIRS.index(state[(monday(date.fromisoformat(r["event_local_date"])).isoformat(),
                                     r["time_band"])]) for r in rows],dtype=int)
    chosen=loss[np.arange(len(rows)),selected]
    chosen_cover=cover[np.arange(len(rows)),selected]
    chosen_lower=lower[np.arange(len(rows)),selected]
    chosen_upper=upper[np.arange(len(rows)),selected]
    medians=np.empty(len(rows))
    for idx,(a,bb) in enumerate(PAIRS):
        indices=np.flatnonzero(selected==idx)
        if len(indices):
            medians[indices]=quantile(mu[indices],s[indices],e[indices],a,bb,.5)
    scored=[]
    for i,r in enumerate(rows):
        key=tuple(r[k] for k in KEYS)
        prior=b[key]
        a,bb=PAIRS[selected[i]]
        lowB=mu[i]-LOG19*s[i];hiB=mu[i]+LOG19*s[i]
        low55=mu[i]-LOG19*s[i]*(1+e[i]);hi55=mu[i]+LOG19*s[i]*(1-e[i])
        if (int(r["candidate_90pct_coverage"])!=int(low55<=y[i]<=hi55) or
                int(r["baseline_90pct_coverage"])!=int(lowB<=y[i]<=hiB)):
            raise RuntimeError("original #55/B continuous original quantile coverage changed")
        scored.append({
            "station":r["station"],"fold_id":int(r["fold_id"]),
            "event_local_date":r["event_local_date"],
            "decision_time_utc":r["decision_time_utc"],"time_band":r["time_band"],
            "training_week_monday":monday(date.fromisoformat(r["event_local_date"])).isoformat(),
            "alpha":float(a),"beta":float(bb),
            "b_location_f":float(mu[i]),"b_scale_f":float(s[i]),"original_55_skew":float(e[i]),
            "label_max_temp_f":float(y[i]),
            "b_crps_f":float(prior["candidate_crps_degf"]),
            "ref55_crps_f":float(original_crps[i]),
            "candidate_crps_f":float(chosen[i]),
            "delta_B_f":float(chosen[i]-float(prior["candidate_crps_degf"])),
            "delta_55_f":float(chosen[i]-original_crps[i]),
            "B_90_covered":int(lowB<=y[i]<=hiB),
            "ref55_90_covered":int(low55<=y[i]<=hi55),
            "candidate_90_covered":int(chosen_cover[i]),
            "B_lower_miss":int(y[i]<lowB),"B_upper_miss":int(y[i]>hiB),
            "ref55_lower_miss":int(y[i]<low55),"ref55_upper_miss":int(y[i]>hi55),
            "candidate_lower_miss":int(chosen_lower[i]),
            "candidate_upper_miss":int(chosen_upper[i]),
            "candidate_median_f":float(medians[i]),
            "candidate_median_absolute_error_f":float(abs(medians[i]-y[i])),
            "B_median_absolute_error_f":float(abs(mu[i]-y[i]))
        })
    metrics=summarize(scored,notes)
    OUT.mkdir(parents=True,exist_ok=True)
    with gzip.open(OUT/"predictions.csv.gz","wt",encoding="utf8",newline="") as file:
        writer=csv.DictWriter(file,fieldnames=list(scored[0]))
        writer.writeheader();writer.writerows(scored)
    (OUT/"weekly_parameters.json").write_text(json.dumps(notes,indent=2,sort_keys=True)+"\n",encoding="utf8")
    (OUT/"metrics.json").write_text(json.dumps(metrics,indent=2,sort_keys=True)+"\n",encoding="utf8")
    manifest={
        "experiment_id":ID,"registered_sha256":sha(REGISTRY),
        "original_55_predictions_sha256":SHA55,"original_B_predictions_sha256":SHAB,
        "original_55_coefficients_sha256":SHACOEF,
        "canonical_stage1_manifest_sha256":"3c9f3d456b4a90efaae1867c2446cd7310f7b8d53c162cdf5c799095885b3325",
        "source_issuance_and_receipt_certified":False,
        "proxy_label_lag_seven_days_proven_by_source":False,
        "exact_exchange_settlement_operator_bound":False,
        "prospective_inference_enabled":False,"exposed_historical_data":True,
        "artifacts":{p.name:{"sha256":sha(p),"bytes":p.stat().st_size}
                     for p in (OUT/"predictions.csv.gz",OUT/"weekly_parameters.json",OUT/"metrics.json")}
    }
    (OUT/"manifest.json").write_text(json.dumps(manifest,indent=2,sort_keys=True)+"\n",encoding="utf8")
    print(json.dumps({
        "verdict":metrics["registered_verdict"],
        "B":metrics["B_CRPS_f"],"55":metrics["55_CRPS_f"],
        "new":metrics["new_CRPS_f"],"delta55":metrics["new_minus_55_f"],
        "dateCI55":metrics["paired_date_CI_to_55"],
        "coverage":metrics["new_coverage"],
        "activated_week_bands":metrics["activated_weeks_bands"],
        "modified_decisions":metrics["modified_decisions"],
        "station_improved55":metrics["improved_stations_vs_55"]
    },indent=2),flush=True)
    return metrics


if __name__=="__main__":run()
