"""#95: one registered causal latent cool-operator two-mode temperature mixture.

At each decision, mix original #55 and the same #55 shifted exactly 2F
cooler by weight lambda*(.25+.75*late*near) where near uses as-of Stage1
source maximum recorded in frozen #70. Weekly/band lambda is trained on
only prior original #55 OOF outcomes at least 7 event-days old.
Never create/download new data or treat the source maximum as the final
ACIS/settlement operator. All original 42,657 keys are retained.
"""
from __future__ import annotations
import csv
import gzip
import json
import math
import sys
from collections import defaultdict
from datetime import date,datetime,timedelta
from pathlib import Path
from zoneinfo import ZoneInfo
import numpy as np
from scipy.special import expit

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/"scripts/research"))
import score_researcher6_prequential_beta_cdf_v1 as prior
import audit_researcher6_physical_max_saved_v1 as independent
import audit_researcher6_r5_clean_source_v1 as source

ID="researcher6_latent_operator_mixture_v1"
REGISTRY=ROOT/"experiments/registry"/(ID+".json")
OUT=ROOT/"reports/research"/ID/"scored"
REF70=ROOT/"reports/research/researcher6_physical_max_censor_v1/scored/predictions.csv.gz"
SHA70="489058a169eba9bb427f80657802c05babf120ea117b81fa9fc1f502f7465712"
COOL_OFFSET=-2.
LAMBDA=(0.,.10,.20,.30,.40)
MIN_PAST_STATION_DATES=60
MIN_PAST_STATIONS=6
MIN_DATES_EACH=7
PENALTY=.005
MIN_PAST_GAIN=.004
MIN_IMPROVED_STATIONS=5
MAX_PAST_COVERAGE_LOSS=.002
MIN_LOWER_MISS_IMPROVEMENT=.003
MAX_UPPER_MISS_INCREASE=.005
N=42657
LOG19=math.log(19)


def shape_survival(x,mu,s,e):
    mu=np.asarray(mu,dtype=float)
    diff=mu-x
    scale=np.where(diff>0,s*(1+e),s*(1-e))
    if np.any(scale<=0):raise ValueError("invalid original #55 logistic component scale")
    return expit(np.clip(diff/scale,-40.,40.))


def regime_feature(mu,source_max,event_utc,timezone):
    mu=np.asarray(mu,dtype=float);maximum=np.asarray(source_max,dtype=float)
    if (mu.shape!=maximum.shape or not np.isfinite(mu).all() or
            not np.isfinite(maximum).all() or np.any(mu+1e-8<maximum)):
        raise ValueError("invalid original as-of observed maximum/center guard")
    clock=[]
    for t in event_utc:
        instant=datetime.fromisoformat(str(t).replace("Z","+00:00"))
        if instant.tzinfo is None:raise ValueError("naive predecision source timestamp")
        local=instant.astimezone(ZoneInfo(timezone))
        clock.append(local.hour+local.minute/60.+local.second/3600.)
    hour=np.array(clock)
    near=np.clip(1-np.maximum(mu-maximum,0)/2,0,1)
    late=np.clip((hour-12)/5,0,1)
    h=.25+.75*late*near
    if np.any(h<.25) or np.any(h>1.00000001):
        raise ValueError("source-only mixture activation out of range")
    return h


def mix_survival(x,mu,s,e,weight):
    a=shape_survival(x,mu,s,e)
    b=shape_survival(x,mu+COOL_OFFSET,s,e)
    return a+weight*(b-a)


def mixture_quantile(mu,s,e,weight,q):
    mu=np.asarray(mu,dtype=float)
    lo=mu+COOL_OFFSET-25*s-5
    hi=mu+25*s+5
    for _ in range(42):
        mid=(lo+hi)/2
        f=1-mix_survival(mid,mu,s,e,weight)
        low=f<q
        lo=np.where(low,mid,lo)
        hi=np.where(low,hi,mid)
    result=(hi+lo)/2
    # Exact original #55 fallback: no numerical median/tail degradation
    # merely from bisection roundoff when frozen lambda is zero.
    parent=mu+np.where(q<.5,s*(1+e),s*(1-e))*math.log(q/(1-q))
    return np.where(np.asarray(weight)==0,parent,result)


def full_loss_arrays(rows,mu,s,e,y,h):
    n=len(rows);k=len(LAMBDA)
    scores=np.empty((n,k),dtype=float)
    cover=np.empty((n,k),dtype=np.uint8)
    lower=np.empty((n,k),dtype=np.uint8)
    upper=np.empty((n,k),dtype=np.uint8)
    old=prior.original_survival(mu,s,e)
    cool=prior.original_survival(mu+COOL_OFFSET,s,e)
    truth=(y[:,None]>=prior.GRID[None,:]).astype(float)
    old_y=shape_survival(y,mu,s,e)
    cool_y=shape_survival(y,mu+COOL_OFFSET,s,e)
    for j,lam in enumerate(LAMBDA):
        w=lam*h
        p=old+w[:,None]*(cool-old)
        if (np.any(np.diff(p,axis=1)>1e-10) or
                np.any((p<0)|(p>1)) or not np.isfinite(p).all()):
            raise RuntimeError("invalid latent 2-component probability distribution")
        scores[:,j]=np.sum((p-truth)**2,axis=1)
        pit=1-(old_y+w*(cool_y-old_y))
        lower[:,j]=pit<.05
        upper[:,j]=pit>.95
        cover[:,j]=(pit>=.05)&(pit<=.95)
    if np.max(abs(scores[:,0]-np.sum((old-truth)**2,axis=1)))>1e-8:
        raise RuntimeError("lambda0 is not original #55")
    return scores,cover,lower,upper


def prior_group_stats(rows,loss,cov,low,up):
    bins=defaultdict(list)
    for i,r in enumerate(rows):
        bins[(r["station"],r["event_local_date"],r["time_band"])].append(i)
    return [
        {"station":st,"day":day,"band":band,
         "loss":np.mean(loss[ix],axis=0),
         "coverage":np.mean(cov[ix],axis=0),
         "lower":np.mean(low[ix],axis=0),
         "upper":np.mean(up[ix],axis=0)}
        for (st,day,band),ix in sorted(bins.items())
    ]


def station_balanced(groups,key):
    vals=defaultdict(list)
    for x in groups:vals[x["station"]].append(x[key])
    per={s:np.mean(a,axis=0) for s,a in vals.items()}
    return np.mean(list(per.values()),axis=0),per


def fit_week(week,band,groups):
    cutoff=week-timedelta(days=7)
    selected=[g for g in groups if g["band"]==band and date.fromisoformat(g["day"])<=cutoff]
    days=defaultdict(set)
    for g in selected:days[g["station"]].add(g["day"])
    note={
        "week_monday":week.isoformat(),"band":band,
        "last_eligible_day":cutoff.isoformat(),
        "prior_station_days":len(selected),"prior_stations":len(days),
        "minimum_dates_in_a_station":min(map(len,days.values()),default=0),
        "selected_lambda":0.,"state":"FALLBACK_PRIOR_SUPPORT",
        "prior_CPRS_gain_f":0.,"prior_coverage_change":0.,
        "prior_lower_miss_change":0.,"prior_upper_miss_change":0.,
        "prior_station_improvements":0
    }
    if (len(selected)<MIN_PAST_STATION_DATES or len(days)<MIN_PAST_STATIONS or
            any(len(a)<MIN_DATES_EACH for a in days.values())):
        return 0.,note
    score,station=station_balanced(selected,"loss")
    coverage,_=station_balanced(selected,"coverage")
    lower,_=station_balanced(selected,"lower")
    upper,_=station_balanced(selected,"upper")
    best=min(range(len(LAMBDA)),key=lambda i:(float(score[i]+PENALTY*LAMBDA[i]**2),LAMBDA[i]))
    gain=float(score[best]-score[0])
    nbetter=sum(float(a[best]-a[0])<-1e-10 for a in station.values())
    covgain=float(coverage[best]-coverage[0])
    lowdiff=float(lower[best]-lower[0])
    updiff=float(upper[best]-upper[0])
    note.update({
        "prior_CPRS_gain_f":gain,"prior_coverage_change":covgain,
        "prior_lower_miss_change":lowdiff,"prior_upper_miss_change":updiff,
        "prior_station_improvements":nbetter,
        "prior_reference_CRPS_f":float(score[0]),
        "prior_selected_CRPS_f":float(score[best])
    })
    if (best>0 and gain<=-MIN_PAST_GAIN and
            nbetter>=MIN_IMPROVED_STATIONS and
            covgain>=-MAX_PAST_COVERAGE_LOSS and
            lowdiff<=-MIN_LOWER_MISS_IMPROVEMENT and
            updiff<=MAX_UPPER_MISS_INCREASE):
        note["selected_lambda"]=LAMBDA[best]
        note["state"]="ACTIVATED_PAST_ONLY_TWO_MODE_GAIN"
        return LAMBDA[best],note
    note["state"]="FALLBACK_PRIOR_SCORE_OR_COVERAGE"
    return 0.,note


def average(rows,key):
    bystation=defaultdict(lambda:defaultdict(list))
    for r in rows:bystation[r["station"]][r["event_local_date"]].append(float(r[key]))
    if len(bystation)!=8:raise RuntimeError("missing original eight stations")
    return float(np.mean([np.mean([np.mean(a) for a in v.values()])for v in bystation.values()]))


def station_days(rows,key):
    days=defaultdict(list)
    for r in rows:days[r["event_local_date"]].append(float(r[key]))
    return float(np.mean([np.mean(v) for v in days.values()]))


def summarize(rows,notes):
    r5=source.load_r5_scorer()
    mean=lambda k:average(rows,k)
    frac=lambda k:float(np.mean([r[k] for r in rows]))
    B=mean("b_crps_f");old=mean("ref55_crps_f");new=mean("new_crps_f")
    dB=new-B;d55=new-old
    ci55=list(map(float,r5.date_ci(rows,"delta_to_55_f")))
    ciB=list(map(float,r5.date_ci(rows,"delta_to_B_f")))
    stations=defaultdict(list);folds=defaultdict(list)
    for r in rows:
        stations[r["station"]].append(r)
        folds[(r["station"],int(r["fold_id"]))].append(r)
    st={}
    for name,a in sorted(stations.items()):
        st[name]={
            "decisions":len(a),"dates":len({x["event_local_date"] for x in a}),
            "delta_to_55_f":station_days(a,"delta_to_55_f"),
            "delta_to_B_f":station_days(a,"delta_to_B_f"),
            "CI_to_B":list(map(float,r5.date_ci(a,"delta_to_B_f"))),
            "coverage_B":float(np.mean([x["B_90_covered"] for x in a])),
            "coverage_55":float(np.mean([x["ref55_90_covered"] for x in a])),
            "coverage_new":float(np.mean([x["new_90_covered"] for x in a]))
        }
    fl=[{
        "station":name,"fold_id":fid,"decisions":len(a),
        "delta_to_B_f":station_days(a,"delta_to_B_f"),
        "delta_to_55_f":station_days(a,"delta_to_55_f")
    }for(name,fid),a in sorted(folds.items())]
    adverse=[x for x in fl if x["delta_to_B_f"]>1e-12]
    band_metrics={}
    for band in prior.BANDS:
        a=[r for r in rows if r["time_band"]==band]
        band_metrics[band]={
            "decisions":len(a),"delta_to_55_f":average(a,"delta_to_55_f"),
            "coverage_55":float(np.mean([x["ref55_90_covered"] for x in a])),
            "coverage_new":float(np.mean([x["new_90_covered"] for x in a])),
            "mixture_active_fraction":float(np.mean([x["lambda"]>0 for x in a]))
        }
    cB=frac("B_90_covered");c55=frac("ref55_90_covered");cn=frac("new_90_covered")
    impB=sum(a["delta_to_B_f"]<0 for a in st.values())
    imp55=sum(a["delta_to_55_f"]<0 for a in st.values())
    score_gate=(d55<=-.005 and ci55[1]<0 and dB<=-.028 and ciB[1]<0 and impB>=6 and imp55>=6)
    coverage_station=all(v["coverage_new"]>=v["coverage_B"]-.025 for v in st.values())
    coverage_gate=(cn>=c55+.005 and cn>=cB-.01 and
                   frac("new_lower_miss")<=frac("ref55_lower_miss")-.008 and
                   frac("new_upper_miss")<=frac("ref55_upper_miss")+.005 and coverage_station)
    fold_gate=(len(adverse)<=4 and max((x["delta_to_B_f"] for x in adverse),default=0)<=.079750)
    station_gate=all(v["delta_to_B_f"]<=.02 and v["CI_to_B"][0]<=0 for v in st.values())
    c=np.array([x["new_crps_f"] for x in rows]);b=np.array([x["b_crps_f"] for x in rows])
    abs_new=np.array([x["new_median_absolute_error_f"] for x in rows])
    abs_B=np.array([x["B_median_absolute_error_f"] for x in rows])
    p99=float(np.quantile(c,.99)-np.quantile(b,.99))
    p95=float(np.quantile(abs_new,.95)-np.quantile(abs_B,.95))
    ge5=float(np.mean(abs_new>=5)-np.mean(abs_B>=5))
    tail_gate=(p99<=.25 and p95<=0 and ge5<=0)
    return {
        "experiment_id":ID,
        "registered_verdict":"ADVANCE_FRESH_CONFIRMATION_ONLY" if all((
            score_gate,coverage_gate,fold_gate,station_gate,tail_gate)) else "NO_ADVANCE",
        "gates":{"CRPS_and_station_breadth":bool(score_gate),"coverage_tail":bool(coverage_gate),
                 "B_fold_safety":bool(fold_gate),"B_station_CI":bool(station_gate),
                 "p99_and_median_tail":bool(tail_gate),"station_coverage":bool(coverage_station)},
        "B_CRPS_f":B,"55_CRPS_f":old,"new_CRPS_f":new,
        "new_minus_55_f":d55,"new_minus_B_f":dB,
        "paired_date_CI_55":ci55,"paired_date_CI_B":ciB,
        "coverage_B":cB,"coverage_55":c55,"coverage_new":cn,
        "lower_miss_B":frac("B_lower_miss"),"lower_miss_55":frac("ref55_lower_miss"),
        "lower_miss_new":frac("new_lower_miss"),
        "upper_miss_B":frac("B_upper_miss"),"upper_miss_55":frac("ref55_upper_miss"),
        "upper_miss_new":frac("new_upper_miss"),
        "station_stats":st,"fold_stats":fl,"band_stats":band_metrics,
        "improved_stations_vs_55":imp55,"improved_stations_vs_B":impB,
        "B_adverse_folds":adverse,"B_adverse_fold_count":len(adverse),
        "max_B_adverse_fold_delta_f":max((x["delta_to_B_f"] for x in adverse),default=0),
        "p99_decision_CRPS_minus_B_f":p99,"p95_median_absolute_error_minus_B_f":p95,
        "ge5_median_error_frequency_minus_B":ge5,
        "active_band_weeks":sum(x["state"].startswith("ACTIVATED") for x in notes),
        "band_week_states":len(notes),
        "active_decisions":sum(x["lambda"]>0 for x in rows),
        "decisions":len(rows),"folds":len(folds),
        "station_dates":len({(r["station"],r["event_local_date"]) for r in rows}),
        "source_first_receive_ready_proven":False,
        "ACIS_label_seven_day_publication_certified":False,
        "exact_exchange_settlement_operator_bound":False,
        "unseen_confirmation":False,"production_model_enabled":False,
        "no_external_data_download":True
    }


def run():
    registry=json.loads(REGISTRY.read_text(encoding="utf8"))
    if registry["experiment_id"]!=ID or registry["search_limit"]!=1:
        raise RuntimeError("immutable registry drift")
    base=prior.index(prior.REFB,prior.SHAB)
    old=prior.index(prior.REF55,prior.SHA55)
    src=prior.index(REF70,SHA70)
    if set(base)!=set(old) or set(base)!=set(src):
        raise RuntimeError("original as-of source, B and #55 complete key universe differs")
    if prior.sha(prior.COEF55)!=prior.SHACOEF:
        raise RuntimeError("original #55 earlier fit coefficient SHA drift")
    folds={(x["station"],str(x["fold_id"])):x
           for x in json.loads(prior.FOLDS.read_text(encoding="utf8"))}
    coeff={(x["station"],str(x["fold_id"])):x
           for x in json.loads(prior.COEF55.read_text(encoding="utf8"))}
    if len(folds)!=len(coeff) or len(folds)!=28:
        raise RuntimeError("not original 28 fold chronology")
    zones=json.loads(prior.SCHEMA.read_text(encoding="utf8"))["station_timezones"]
    records=list(old.values())
    mu=np.array([float(r["b_location_f"]) for r in records])
    s=np.array([float(r["b_scale_f"]) for r in records])
    e=np.array([float(r["selected_skew"]) for r in records])
    y=np.array([float(r["label_max_temp_f"]) for r in records])
    m=[]
    for r in records:
        key=tuple(r[k] for k in prior.KEYS)
        b=base[key];row=src[key]
        station,fid,day,utc=key
        original_fold=folds[(station,fid)]
        if (day not in original_fold["test_dates"] or
                max(original_fold["calibration_dates"])>=min(original_fold["test_dates"]) or
                (date.fromisoformat(min(original_fold["test_dates"]))-
                 date.fromisoformat(max(original_fold["calibration_dates"]))).days<2):
            raise RuntimeError("original B/#55 chronology failed")
        for rkey,bvalue in (
            ("b_location_f",b["candidate_location_f"]),
            ("b_scale_f",b["candidate_scale_f"]),
            ("label_max_temp_f",b["label_max_temp_f"])
        ):
            if abs(float(r[rkey])-float(bvalue))>1e-9:
                raise RuntimeError("frozen original B refit/location/label drift")
        if (abs(float(row["label_max_temp_f"])-float(r["label_max_temp_f"]))>1e-9 or
                abs(float(row["b_location_f"])-float(r["b_location_f"]))>1e-9):
            raise RuntimeError("original #70 as-of source or target identity differs")
        instant=datetime.fromisoformat(utc.replace("Z","+00:00"))
        if instant.tzinfo is None:raise RuntimeError("source UTC timestamp naive")
        local=instant.astimezone(ZoneInfo(zones[station]))
        hour=local.hour+local.minute/60.
        band=next((b for b,l,u in (("morning",5,9),("midday",9,14),("late",14,19.001)) if l<=hour<u),None)
        if (band!=r["time_band"] or band!=row["time_band"] or
                float(coeff[(station,fid)]["bands"][band]["skew"])!=float(r["selected_skew"])):
            raise RuntimeError("original civil clock or selected #55 skew drift")
        m.append(float(row["source_max_so_far_f"]))
    m=np.array(m)
    h=np.empty(len(records))
    for station,zone in zones.items():
        ix=np.array([i for i,r in enumerate(records) if r["station"]==station])
        h[ix]=regime_feature(mu[ix],m[ix],
            [records[i]["decision_time_utc"] for i in ix],zone)
    loss,coverage,lower,upper=full_loss_arrays(records,mu,s,e,y,h)
    if np.max(abs(loss[:,0]-np.array([float(r["candidate_crps_f"])for r in records])))>1e-8:
        raise RuntimeError("original #55 all 42657 original CRPS not reconstructed")
    print("#95 FULL ORIGINAL B/#55/#70 SOURCE AND 42657 SCORE REPRODUCTION PASS",flush=True)
    prior_groups=prior_group_stats(records,loss,coverage,lower,upper)
    notes=[];states={}
    for monday_date in sorted({prior.monday(date.fromisoformat(r["event_local_date"])) for r in records}):
        for band in prior.BANDS:
            lam,note=fit_week(monday_date,band,prior_groups)
            states[(monday_date.isoformat(),band)]=lam
            notes.append(note)
        print("WEEK_LATENT_SOURCE_OPERATOR",monday_date.isoformat(),
              {band:states[(monday_date.isoformat(),band)] for band in prior.BANDS},flush=True)
    selected=np.array([LAMBDA.index(states[(
        prior.monday(date.fromisoformat(r["event_local_date"])).isoformat(),r["time_band"])])
        for r in records],dtype=int)
    lam=np.array([LAMBDA[j] for j in selected])
    w=lam*h
    score=loss[np.arange(N),selected]
    covered=coverage[np.arange(N),selected]
    low=lower[np.arange(N),selected]
    up=upper[np.arange(N),selected]
    med=mixture_quantile(mu,s,e,w,.5)
    lowq=mixture_quantile(mu,s,e,w,.05)
    hiq=mixture_quantile(mu,s,e,w,.95)
    if np.any(lowq>hiq) or np.any(covered!=((y>=lowq)&(y<=hiq))):
        raise RuntimeError("two-mode exact continuous interval quantiles do not match PIT")
    output=[]
    for i,r in enumerate(records):
        key=tuple(r[k] for k in prior.KEYS)
        b=base[key]
        B_low=mu[i]-LOG19*s[i];B_high=mu[i]+LOG19*s[i]
        S_low=mu[i]-LOG19*s[i]*(1+e[i]);S_high=mu[i]+LOG19*s[i]*(1-e[i])
        if (int(r["candidate_90pct_coverage"])!=int(S_low<=y[i]<=S_high) or
                int(r["baseline_90pct_coverage"])!=int(B_low<=y[i]<=B_high)):
            raise RuntimeError("original B/#55 coverage not reproducible")
        output.append({
            "station":r["station"],"fold_id":int(r["fold_id"]),
            "event_local_date":r["event_local_date"],
            "decision_time_utc":r["decision_time_utc"],"time_band":r["time_band"],
            "training_week_monday":prior.monday(date.fromisoformat(r["event_local_date"])).isoformat(),
            "source_max_so_far_f":float(m[i]),"B_location_f":float(mu[i]),
            "B_scale_f":float(s[i]),"original_55_skew":float(e[i]),
            "regime_feature_h":float(h[i]),"lambda":float(lam[i]),
            "cool_mode_weight":float(w[i]),"cool_offset_f":COOL_OFFSET,
            "label_max_temp_f":float(y[i]),
            "b_crps_f":float(b["candidate_crps_degf"]),
            "ref55_crps_f":float(loss[i,0]),
            "new_crps_f":float(score[i]),
            "delta_to_B_f":float(score[i]-float(b["candidate_crps_degf"])),
            "delta_to_55_f":float(score[i]-loss[i,0]),
            "B_90_covered":int(B_low<=y[i]<=B_high),
            "ref55_90_covered":int(S_low<=y[i]<=S_high),
            "new_90_covered":int(covered[i]),
            "B_lower_miss":int(y[i]<B_low),"B_upper_miss":int(y[i]>B_high),
            "ref55_lower_miss":int(y[i]<S_low),"ref55_upper_miss":int(y[i]>S_high),
            "new_lower_miss":int(low[i]),"new_upper_miss":int(up[i]),
            "new_median_f":float(med[i]),"new_median_absolute_error_f":float(abs(med[i]-y[i])),
            "B_median_absolute_error_f":float(abs(mu[i]-y[i])),
            "new_90_width_f":float(hiq[i]-lowq[i])
        })
    metrics=summarize(output,notes)
    OUT.mkdir(parents=True,exist_ok=True)
    with gzip.open(OUT/"predictions.csv.gz","wt",encoding="utf8",newline="") as file:
        writer=csv.DictWriter(file,fieldnames=list(output[0]))
        writer.writeheader();writer.writerows(output)
    (OUT/"weekly_parameters.json").write_text(json.dumps(notes,indent=2,sort_keys=True)+"\n",encoding="utf8")
    (OUT/"metrics.json").write_text(json.dumps(metrics,indent=2,sort_keys=True)+"\n",encoding="utf8")
    manifest={
        "experiment_id":ID,"registry_sha256":prior.sha(REGISTRY),
        "original_B_sha256":prior.SHAB,"original_55_sha256":prior.SHA55,
        "original_55_coefficients_sha256":prior.SHACOEF,
        "original_asof_source_max_sha256":SHA70,
        "original_stage1_manifest_sha256":"3c9f3d456b4a90efaae1867c2446cd7310f7b8d53c162cdf5c799095885b3325",
        "source_first_received_parser_ready_certified":False,
        "ACIS_proxy_label_plus7_day_publication_certified":False,
        "exact_exchange_operator_and_quotes_bound":False,
        "prospective_live_enabled":False,"historically_exposed_only":True,
        "artifacts":{p.name:{"sha256":prior.sha(p),"bytes":p.stat().st_size}
                     for p in (OUT/"predictions.csv.gz",OUT/"weekly_parameters.json",OUT/"metrics.json")}
    }
    (OUT/"manifest.json").write_text(json.dumps(manifest,indent=2,sort_keys=True)+"\n",encoding="utf8")
    print(json.dumps({
        "verdict":metrics["registered_verdict"],
        "B":metrics["B_CRPS_f"],"55":metrics["55_CRPS_f"],
        "new":metrics["new_CRPS_f"],
        "delta_55":metrics["new_minus_55_f"],
        "CI_55":metrics["paired_date_CI_55"],
        "coverage":metrics["coverage_new"],
        "active_weeks":metrics["active_band_weeks"],
        "active_rows":metrics["active_decisions"],
        "improved_station55":metrics["improved_stations_vs_55"]
    },indent=2),flush=True)
    return metrics


if __name__=="__main__":run()
