"""R6 task #72: chronology-frozen operator-aware near-floor center correction.

Use ONLY prior original B 29-feature station observations and its frozen
ridge fit. The original source maximum is NOT a physical bound on the
historical ACIS final proxy (#70 showed 15.51% conflicts). Train one
negative ridge bias coefficient on the earliest 20 pretest calibration
station dates; select attenuation on the later disjoint 10; predict with
original #55 skew and B scale. No new weather datasets or market data.
All original 42,657 keys, all 28 chronological source test folds.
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
import audit_researcher6_r5_clean_source_v1 as source
import score_researcher6_asymmetric_logistic_v1 as shape55
import score_researcher6_fixed_lower_tail_v1 as archived

ID="researcher6_operator_aware_center_v1"
REGISTRY=ROOT/"experiments/registry"/(ID+".json")
OUT=ROOT/"reports/research"/ID/"scored"
GRID=np.arange(40.,111.,1.)
LOG19=math.log(19)
T_DAYS=20
V_DAYS=10
RIDGE_DATES=2.
NEGATIVE_LIMIT=-2.5
GAP_F=2.
RAMP_BEGIN_H=12.
RAMP_END_H=17.
BLENDS=(0.,.5,1.)
MIN_T_ACTIVE_DATES=12
MIN_V_ACTIVE_DATES=6
MIN_V_GAIN_DAYS=6
MIN_V_MEAN_GAIN_F=.003
N=42657
REFERENCE={
    "B":(archived.B,archived.SHA["B"]),
    "55":(archived.REF55,archived.SHA["55"]),
    "48":(archived.REF48,archived.SHA["48"]),
    "60":(archived.REF60,archived.SHA["60"]),
    "61":(archived.REF61,archived.SHA["61"]),
    "65":(ROOT/"reports/research/researcher6_fixed_lower_tail_v1/scored/predictions.csv.gz",
          "3257af96c7748227bfbbabb255733ecd59d4fe9ef6ffa3969f5bd584f46ca6e4"),
    "70":(ROOT/"reports/research/researcher6_physical_max_censor_v1/scored/predictions.csv.gz",
          "489058a169eba9bb427f80657802c05babf120ea117b81fa9fc1f502f7465712")
}


def sha(p):
    h=hashlib.sha256()
    with p.open("rb") as f:
        for piece in iter(lambda:f.read(1<<20),b""):
            h.update(piece)
    return h.hexdigest()


def index(path,expected):
    if sha(path)!=expected:
        raise RuntimeError("immutable reference SHA changed: "+str(path))
    rows={}
    with gzip.open(path,"rt",encoding="utf-8",newline="") as f:
        for r in csv.DictReader(f):
            key=(r["station"],int(r["fold_id"]),r["event_local_date"],r["decision_time_utc"])
            if key in rows:
                raise RuntimeError("duplicate historical reference decision key")
            rows[key]=r
    if len(rows)!=N:
        raise RuntimeError("archival reference not full original B population")
    return rows


def pretest_split(dates):
    ds=sorted(set(dates))
    if len(ds)!=30:
        raise ValueError("original B fold must supply exactly 30 unique calibration dates")
    train=set(ds[:20]);validate=set(ds[20:])
    if (len(train)!=T_DAYS or len(validate)!=V_DAYS or
            max(train)>=min(validate) or train&validate):
        raise ValueError("calibration training/validation date leakage")
    return train,validate


def local_hour(time_utc,station_timezone):
    dt=datetime.fromisoformat(time_utc.replace("Z","+00:00"))
    if dt.tzinfo is None:
        raise ValueError("feature timestamp not timezone-bound")
    local=dt.astimezone(ZoneInfo(station_timezone))
    return float(local.hour+local.minute/60.+local.second/3600.)


def operator_feature(center,maximum,time_utc,timezone):
    mu=np.asarray(center,dtype=float)
    m=np.asarray(maximum,dtype=float)
    if (mu.ndim!=1 or m.shape!=mu.shape or len(time_utc)!=len(mu)
            or not np.isfinite(mu).all() or not np.isfinite(m).all()
            or np.any(mu+1e-8<m)):
        raise ValueError("invalid original B observed maximum/center input")
    gap=np.maximum(0.,mu-m)
    near=np.clip(1-gap/GAP_F,0.,1.)
    clock=np.array([local_hour(t,timezone) for t in time_utc])
    late=np.clip((clock-RAMP_BEGIN_H)/(RAMP_END_H-RAMP_BEGIN_H),0.,1.)
    g=near*late
    if np.any(g<0) or np.any(g>1) or np.any((clock<=RAMP_BEGIN_H)&(g!=0)):
        raise RuntimeError("post-decision or pre-noon operator activity")
    return g


def fit_beta(mu,labels,g,dates,first):
    """Station-date equal-weight, fixed two-date shrinkage, clipped negative."""
    ix=np.flatnonzero(np.array([d in first for d in dates]))
    unique_active={dates[i] for i in ix if g[i]>.25}
    if len(unique_active)<MIN_T_ACTIVE_DATES or not len(ix):
        return 0.,{"status":"FALLBACK_T_SUPPORT","active_dates":len(unique_active)}
    weights=np.array([1./sum(dates[j]==dates[i] for j in ix) for i in ix])
    numerator=float(np.sum(weights*g[ix]*(labels[ix]-mu[ix])))
    denominator=RIDGE_DATES+float(np.sum(weights*g[ix]**2))
    if denominator<=0:
        raise RuntimeError("invalid chronological operator regression penalty")
    value=float(np.clip(numerator/denominator,NEGATIVE_LIMIT,0.))
    return value,{
        "status":"FITTED_EARLIER_CALIBRATION_LABELS_ONLY",
        "active_dates":len(unique_active),"date_weighted_numerator":numerator,
        "ridge_denominator":denominator,"unclipped_beta":numerator/denominator
    }


def skew_survival(mu,scale,e):
    mu=np.asarray(mu,dtype=float)
    e=np.asarray(e,dtype=float)
    if mu.ndim!=1 or e.shape!=mu.shape or not np.isfinite(mu).all():
        raise ValueError("unmatched/nonfinite predicted source centers or signed skew")
    if not np.isfinite(scale) or scale<=0 or not np.isin(e,shape55.SKEWS).all():
        raise ValueError("frozen original #55 skew or B scale invalid")
    d=mu[:,None]-GRID[None,:]
    width=np.where(d>0,scale*(1+e[:,None]),scale*(1-e[:,None]))
    p=1/(1+np.exp(-np.clip(d/width,-40,40)))
    if not np.isfinite(p).all() or np.any(np.diff(p,axis=1)>1e-12):
        raise ValueError("invalid #55 fixed-skew logistic probabilities")
    return p


def date_mean(values,dates):
    grouped=defaultdict(list)
    for d,v in zip(dates,values,strict=True):
        grouped[str(d)].append(float(v))
    if not grouped:
        raise ValueError("cannot weight empty calibration validation dates")
    return float(np.mean([np.mean(v) for v in grouped.values()]))


def select_blend(mu,labels,g,dates,last,scale,skew,beta):
    idx=np.flatnonzero(np.array([d in last for d in dates]))
    days={dates[i] for i in idx if g[i]>.25}
    if len(days)<MIN_V_ACTIVE_DATES or not len(idx) or beta==0.:
        return 0.,{
            "status":"FALLBACK_V_SUPPORT_OR_ZERO_BETA",
            "active_validation_dates":len(days),"validation_scores":{}
        }
    val_dates=[dates[i] for i in idx]
    target=(labels[idx,None]>=GRID[None,:]).astype(float)
    scores={}
    rowloss={}
    for a in BLENDS:
        loc=mu[idx]+a*beta*g[idx]
        if np.any(~np.isfinite(loc)):
            raise RuntimeError("nonfinite val predicted location")
        crps=np.sum((skew_survival(loc,scale,skew[idx])-target)**2,axis=1)
        scores[str(a)]=date_mean(crps,val_dates)
        rowloss[a]=crps
    best=min(BLENDS,key=lambda a:(scores[str(a)],a))
    perday=defaultdict(list)
    for d,loss,prior in zip(val_dates,rowloss[best],rowloss[0.],strict=True):
        perday[d].append(float(loss-prior))
    improved=sum(np.mean(v)<-1e-10 for v in perday.values())
    improvement=scores[str(best)]-scores["0.0"]
    if (best>0 and improvement<=-MIN_V_MEAN_GAIN_F and
            improved>=MIN_V_GAIN_DAYS):
        status="VALIDATION_ACTIVATED"
    else:
        best=0.
        status="FALLBACK_NO_VALIDATION_GAIN"
    return float(best),{
        "status":status,"active_validation_dates":len(days),
        "total_validation_dates":len(perday),
        "selected_mean_delta_to_a0_f":improvement,
        "selected_improved_validation_dates":int(improved),
        "validation_scores":scores
    }


def equal_station_date_mean(rows,name):
    bystation=defaultdict(lambda:defaultdict(list))
    for r in rows:
        bystation[r["station"]][r["event_local_date"]].append(float(r[name]))
    if len(bystation)!=8:
        raise RuntimeError("not eight original B stations")
    return float(np.mean([np.mean([np.mean(z) for z in days.values()]) for days in bystation.values()]))


def per_station_date_mean(rows,name):
    perday=defaultdict(list)
    for r in rows:perday[r["event_local_date"]].append(float(r[name]))
    return float(np.mean([np.mean(z) for z in perday.values()]))


def summarize(rows,coef,r5):
    bystation=defaultdict(list)
    byfold=defaultdict(list)
    for r in rows:
        bystation[r["station"]].append(r)
        byfold[(r["station"],int(r["fold_id"]))].append(r)
    stat={}
    for st,sub in sorted(bystation.items()):
        stat[st]={
            "decisions":len(sub),"dates":len({r["event_local_date"] for r in sub}),
            "delta_B_f":per_station_date_mean(sub,"delta_B_crps_f"),
            "delta_55_f":per_station_date_mean(sub,"delta_55_crps_f"),
            "paired_date_CI_vs_B":list(map(float,r5.date_ci(sub,"delta_B_crps_f"))),
            "paired_date_CI_vs_55":list(map(float,r5.date_ci(sub,"delta_55_crps_f"))),
            "coverage_B":float(np.mean([r["B_90_covered"] for r in sub])),
            "coverage_55":float(np.mean([r["ref55_90_covered"] for r in sub])),
            "coverage_new":float(np.mean([r["new_90_covered"] for r in sub]))
        }
    folds=[{
        "station":st,"fold_id":fid,"decisions":len(sub),
        "delta_B_f":per_station_date_mean(sub,"delta_B_crps_f"),
        "delta_55_f":per_station_date_mean(sub,"delta_55_crps_f"),
        "coverage_new":float(np.mean([r["new_90_covered"] for r in sub])),
        "activated_decisions":sum(r["operator_feature_g"]>0 and r["selected_blend"]>0 for r in sub)
    }for(st,fid),sub in sorted(byfold.items())]
    bands={}
    for name,_,_ in shape55.BANDS:
        sub=[r for r in rows if r["time_band"]==name]
        bands[name]={
            "decisions":len(sub),
            "delta_to_B":equal_station_date_mean(sub,"delta_B_crps_f"),
            "delta_to_55":equal_station_date_mean(sub,"delta_55_crps_f"),
            "coverage_55":float(np.mean([r["ref55_90_covered"] for r in sub])),
            "coverage_new":float(np.mean([r["new_90_covered"] for r in sub])),
            "active_fraction":float(np.mean([r["operator_feature_g"]>0 and r["selected_blend"]>0 for r in sub]))
        }
    adverse=[f for f in folds if f["delta_B_f"]>1e-12]
    mean=lambda col:equal_station_date_mean(rows,col)
    frac=lambda col:float(np.mean([r[col] for r in rows]))
    B=mean("b_crps_f");old=mean("ref55_crps_f");new=mean("candidate_crps_f")
    deltaB=new-B;delta55=new-old
    ciB=list(map(float,r5.date_ci(rows,"delta_B_crps_f")))
    ci55=list(map(float,r5.date_ci(rows,"delta_55_crps_f")))
    improvingB=sum(v["delta_B_f"]<0 for v in stat.values())
    improving55=sum(v["delta_55_f"]<0 for v in stat.values())
    covB=frac("B_90_covered");cov55=frac("ref55_90_covered");cov=frac("new_90_covered")
    station_safety=all(v["delta_B_f"]<=.020 and v["paired_date_CI_vs_B"][0]<=0 for v in stat.values())
    coverage_station=all(v["coverage_new"]>=v["coverage_B"]-.025 for v in stat.values())
    coverage_ok=(cov>=cov55+.005 and cov>=covB-.010 and
                 frac("new_lower_miss")<=frac("ref55_lower_miss")-.008 and
                 frac("new_upper_miss")<=frac("ref55_upper_miss")+.005 and coverage_station)
    skill_ok=(delta55<=-.005 and ci55[1]<0 and deltaB<=-.028 and ciB[1]<0 and
              improvingB>=6 and improving55>=6)
    fold_ok=len(adverse)<=4 and max((f["delta_B_f"] for f in adverse),default=0)<=.07975
    babs=np.array([r["b_absolute_error_f"] for r in rows])
    newabs=np.array([r["new_absolute_error_f"] for r in rows])
    p95diff=float(np.quantile(newabs,.95)-np.quantile(babs,.95))
    large_diff=float(np.mean(newabs>=5)-np.mean(babs>=5))
    newscore=np.array([r["candidate_crps_f"] for r in rows])
    oldscore=np.array([r["b_crps_f"] for r in rows])
    p99diff=float(np.quantile(newscore,.99)-np.quantile(oldscore,.99))
    tail_ok=p99diff<=.25 and p95diff<=.25 and large_diff<=.01
    return {
        "experiment_id":ID,
        "registered_verdict":"ADVANCE_FRESH_CONFIRMATION_ONLY" if
            all((skill_ok,coverage_ok,fold_ok,station_safety,tail_ok)) else "NO_ADVANCE",
        "gate_breakdown":{
            "skill":bool(skill_ok),"coverage":bool(coverage_ok),
            "station_coverage":bool(coverage_station),"fold_safety":bool(fold_ok),
            "station_CRPS":bool(station_safety),"center_and_tail":bool(tail_ok)
        },
        "B_crps_f":B,"55_crps_f":old,"candidate_crps_f":new,
        "new_minus_B_crps_f":deltaB,"new_minus_55_crps_f":delta55,
        "date_CI_vs_B":ciB,"date_CI_vs_55":ci55,
        "coverage_B":covB,"coverage_55":cov55,"coverage_new":cov,
        "lower_miss_B":frac("B_lower_miss"),"lower_miss_55":frac("ref55_lower_miss"),
        "lower_miss_new":frac("new_lower_miss"),
        "upper_miss_B":frac("B_upper_miss"),"upper_miss_55":frac("ref55_upper_miss"),
        "upper_miss_new":frac("new_upper_miss"),
        "station_stats":stat,"fold_stats":folds,"clock_stats":bands,
        "improving_stations_vs_B":improvingB,"improving_stations_vs_55":improving55,
        "adverse_B_folds":adverse,"adverse_B_fold_count":len(adverse),
        "max_adverse_B_fold_delta_f":max((f["delta_B_f"] for f in adverse),default=0),
        "active_fold_count":sum(f["selected_multiplier"]>0 for f in coef),
        "negative_beta_fold_count":sum(f["beta_f"]<0 for f in coef),
        "active_decisions":sum(r["operator_feature_g"]>0 and r["selected_blend"]>0 for r in rows),
        "p95_abs_center_error_degradation_f":p95diff,
        "ge5F_abs_center_error_frequency_degradation":large_diff,
        "p99_per_decision_CRPS_degradation_f":p99diff,
        "comparison_48_crps_f":mean("ref48_crps_f"),
        "comparison_60_crps_f":mean("ref60_crps_f"),
        "comparison_61_crps_f":mean("ref61_crps_f"),
        "comparison_65_crps_f":mean("ref65_crps_f"),
        "comparison_70_crps_f":mean("ref70_crps_f"),
        "decisions":len(rows),"folds":len(coef),
        "station_dates":len({(r["station"],r["event_local_date"]) for r in rows}),
        "live_production_enabled":False,"source_first_receipt_certified":False,
        "exact_settlement_operator_bound":False,
        "historical_ACIS_exposed_only":True,"no_weather_source_download":True
    }


def run():
    registry=json.loads(REGISTRY.read_text(encoding="utf-8"))
    if registry["experiment_id"]!=ID or registry["search_limit"]!=1:
        raise RuntimeError("preregistered experiment changed")
    parent_refs={name:index(*v) for name,v in REFERENCE.items()}
    if any(set(parent_refs["B"])!=set(d) for d in parent_refs.values()):
        raise RuntimeError("frozen B/#55/#48/#60/#61/#65/#70 key universe differs")
    shape_coeffs,_=archived.original_coefficients()
    r5=source.load_r5_scorer()
    r5.guard_registry()
    cfg=r5.strict_source_paths(r5.family.load_config(r5.family.CFG))
    base,_,_,folds,_,rows,side,_,_,_,features=r5.family.prepare(cfg,"B")
    if (len(folds)!=28 or len(features)!=4 or
            source.source_redirects.get("B_sidecar",{}).get("actual_sha256")!=source.B_SIDECAR_SHA):
        raise RuntimeError("original B source/sidecar feature lineage changed")
    v5=base.V5
    alphas=list(map(float,cfg["model"]["ridge_alphas"]))
    s0,s1,step=map(float,cfg["model"]["scale_grid_degf"])
    scales=np.arange(s0,s1+step/2,step)
    parents,proof=r5.verify_baseline(folds,parent_refs["B"],base,rows,side,features,v5,alphas,scales)
    if proof["verdict"]!="PASS" or proof["decision_keys"]!=N:
        raise RuntimeError("original frozen C1+B parent test model is not reproduced")
    print("#72 ORIGINAL B SOURCE/RIDGE/FULL 42657 KEYS REPRODUCTION PASS",flush=True)
    zones=json.loads((ROOT/"reports/research/full_history_c1_b_shadow_v1/SHADOW_INPUT_SCHEMA.json").read_text(encoding="utf-8"))["station_timezones"]
    scored=[];fitted=[];seen=set()
    for fold in folds:
        st,fid=fold["station"],int(fold["fold_id"])
        T,V=pretest_split(fold["calibration_dates"])
        if (max(T)>=min(V) or max(V)>=min(fold["test_dates"]) or
                (datetime.fromisoformat(min(fold["test_dates"]))-
                 datetime.fromisoformat(max(fold["calibration_dates"]))).days<2):
            raise ValueError("chronological T/V/test original embargo violated")
        c=base.rows_for_dates(rows[st],fold["calibration_dates"])
        t=base.rows_for_dates(rows[st],fold["test_dates"])
        c,_=r5.family.append_family(c,side,features)
        t,_=r5.family.append_family(t,side,features)
        ca,te=v5.arrays(c),v5.arrays(t)
        ridge,s=parents[(st,fid)]
        cal_mu=v5.candidate_location(ca,v5.predict_ridge(ca["features"],ridge))
        test_mu=v5.candidate_location(te,v5.predict_ridge(te["features"],ridge))
        g=operator_feature(cal_mu,ca["maximum"],[r["time"] for r in c],zones[st])
        g_test=operator_feature(test_mu,te["maximum"],[r["time"] for r in t],zones[st])
        beta,fit_note=fit_beta(cal_mu,ca["labels"],g,ca["dates"],T)
        cband=np.array([shape55.local_band(r["time"],zones[st]) for r in c])
        tband=np.array([shape55.local_band(r["time"],zones[st]) for r in t])
        shape=shape_coeffs[(st,str(fid))]["bands"]
        es_cal=np.array([float(shape[b]["skew"]) for b in cband])
        es_test=np.array([float(shape[b]["skew"]) for b in tband])
        if shape_coeffs[(st,str(fid))]["calibration_end"]!=max(fold["calibration_dates"]):
            raise RuntimeError("original shape coefficients do not come from this pretest fold")
        blend,val_note=select_blend(cal_mu,ca["labels"],g,ca["dates"],V,s,es_cal,beta)
        final_mu=test_mu+blend*beta*g_test
        test_target=(te["labels"][:,None]>=GRID[None,:]).astype(float)
        candidate=np.sum((skew_survival(final_mu,s,es_test)-test_target)**2,axis=1)
        for i,r in enumerate(t):
            k=(st,fid,r["date"],r["time"])
            if k not in parent_refs["B"] or k in seen:
                raise RuntimeError("duplicate/missing original C1+B decision key")
            seen.add(k)
            b=parent_refs["B"][k];old=parent_refs["55"][k]
            if (abs(float(b["candidate_location_f"])-test_mu[i])>1e-8 or
                    abs(float(b["candidate_scale_f"])-s)>1e-10 or
                    abs(float(old["b_scale_f"])-s)>1e-10 or
                    abs(float(old["selected_skew"])-es_test[i])>1e-10 or
                    abs(float(b["label_max_temp_f"])-te["labels"][i])>1e-10):
                raise RuntimeError("original B or #55 test row not reproduced")
            label=float(te["labels"][i]);y=label
            lower=final_mu[i]-LOG19*s*(1+es_test[i])
            upper=final_mu[i]+LOG19*s*(1-es_test[i])
            old_lower=test_mu[i]-LOG19*s*(1+es_test[i])
            old_upper=test_mu[i]+LOG19*s*(1-es_test[i])
            b_lower=test_mu[i]-LOG19*s;b_upper=test_mu[i]+LOG19*s
            if any(abs(float(parent_refs[kind][k]["label_max_temp_f"])-label)>1e-10
                   for kind in ("48","60","61","65","70")):
                raise RuntimeError("historical comparator label mismatch")
            scored.append({
                "station":st,"fold_id":fid,"event_local_date":r["date"],
                "decision_time_utc":r["time"],"time_band":tband[i],
                "b_location_f":float(test_mu[i]),"new_location_f":float(final_mu[i]),
                "source_max_so_far_f":float(te["maximum"][i]),
                "original_B_scale_f":float(s),"original_55_skew":float(es_test[i]),
                "operator_feature_g":float(g_test[i]),
                "beta_f":float(beta),"selected_blend":float(blend),
                "label_max_temp_f":label,
                "b_crps_f":float(b["candidate_crps_degf"]),
                "ref55_crps_f":float(old["candidate_crps_f"]),
                "candidate_crps_f":float(candidate[i]),
                "delta_B_crps_f":float(candidate[i]-float(b["candidate_crps_degf"])),
                "delta_55_crps_f":float(candidate[i]-float(old["candidate_crps_f"])),
                "B_90_covered":int(b_lower<=y<=b_upper),
                "ref55_90_covered":int(old_lower<=y<=old_upper),
                "new_90_covered":int(lower<=y<=upper),
                "B_lower_miss":int(y<b_lower),"B_upper_miss":int(y>b_upper),
                "ref55_lower_miss":int(y<old_lower),"ref55_upper_miss":int(y>old_upper),
                "new_lower_miss":int(y<lower),"new_upper_miss":int(y>upper),
                "b_absolute_error_f":abs(y-test_mu[i]),
                "new_absolute_error_f":abs(y-final_mu[i]),
                "ref48_crps_f":float(parent_refs["48"][k]["candidate_crps_f"]),
                "ref60_crps_f":float(parent_refs["60"][k]["new_crps_f"]),
                "ref61_crps_f":float(parent_refs["61"][k]["candidate_crps_f"]),
                "ref65_crps_f":float(parent_refs["65"][k]["candidate_crps_f"]),
                "ref70_crps_f":float(parent_refs["70"][k]["new_crps_f"])
            })
        fitted.append({
            "station":st,"fold_id":fid,"original_B_alpha":float(ridge["alpha"]),
            "original_B_scale_f":float(s),
            "T_first20_station_dates":sorted(T),"V_last10_station_dates":sorted(V),
            "original_test_dates":sorted(fold["test_dates"]),
            "beta_f":float(beta),"selected_multiplier":float(blend),
            "training":fit_note,"validation":val_note,
            "original_55_skew_by_clock_band":{b:shape[b]["skew"] for b,_,_ in shape55.BANDS}
        })
        print("OPERATOR_BIAS",st,fid,
              round(beta,5),blend,fit_note["active_dates"],
              val_note["active_validation_dates"],flush=True)
    if len(scored)!=N or len(seen)!=N or set(seen)!=set(parent_refs["B"]):
        raise RuntimeError("new score does not retain original 42,657 test decisions")
    report=summarize(scored,fitted,r5)
    OUT.mkdir(parents=True,exist_ok=True)
    r5.write_gzip(OUT/"predictions.csv.gz",scored)
    (OUT/"coefficients.json").write_text(json.dumps(fitted,sort_keys=True,indent=2)+"\n",encoding="utf-8")
    (OUT/"metrics.json").write_text(json.dumps(report,sort_keys=True,indent=2)+"\n",encoding="utf-8")
    manifest={
        "experiment_id":ID,"preregistered_protocol_sha256":sha(REGISTRY),
        "original_B_pred_sha256":source.B_PRED_SHA,
        "original_B_sidecar_sha256":source.B_SIDECAR_SHA,
        "source_stage1_sha256":"3c9f3d456b4a90efaae1867c2446cd7310f7b8d53c162cdf5c799095885b3325",
        "reference_sources":{k:v[1] for k,v in REFERENCE.items()},
        "original_frozen_55_coefficients_sha256":archived.SHA["55coeff"],
        "exposed_historical_data_only":True,
        "first_public_receipt_ready_certified":False,
        "exact_target_operator_bound":False,
        "production_inference_enabled":False,
        "scored_artifacts":{p.name:{"sha256":sha(p),"bytes":p.stat().st_size}
                            for p in (OUT/"predictions.csv.gz",OUT/"coefficients.json",OUT/"metrics.json")}
    }
    (OUT/"manifest.json").write_text(json.dumps(manifest,sort_keys=True,indent=2)+"\n",encoding="utf-8")
    print(json.dumps({
        "verdict":report["registered_verdict"],"B":report["B_crps_f"],
        "55":report["55_crps_f"],"candidate":report["candidate_crps_f"],
        "new_minus_55":report["new_minus_55_crps_f"],
        "new_minus_B":report["new_minus_B_crps_f"],
        "coverage_B":report["coverage_B"],"coverage_55":report["coverage_55"],
        "coverage_new":report["coverage_new"],
        "active_folds":report["active_fold_count"],
        "active_decisions":report["active_decisions"],
        "adverse_B_folds":report["adverse_B_fold_count"]
    },indent=2),flush=True)
    return report


if __name__=="__main__":
    run()
