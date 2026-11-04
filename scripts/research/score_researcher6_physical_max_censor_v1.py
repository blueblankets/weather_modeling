"""#70 physical-support daily maximum = max(observed so far, future maximum).

Registered BEFORE scoring: one deterministic nonparametric censor of saved
frozen #55 skew-logistic survival at the original B source max_temp_so_far_f.
No new fitted shape/center/scale or any weather downloads. The raw maximum
comes from the SHA-pinned original V5 as-of panel, NOT final-day targets.
Historical ACIS operator/source mismatch is counted and can veto advancement.
"""
from __future__ import annotations
import csv
import gzip
import hashlib
import json
import math
import sys
from collections import defaultdict
from pathlib import Path
from zoneinfo import ZoneInfo
from datetime import datetime
import numpy as np

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/"scripts/research"))
import audit_researcher6_r5_clean_source_v1 as source
import score_researcher6_asymmetric_logistic_v1 as previous
import score_researcher6_fixed_lower_tail_v1 as prior65

ID="researcher6_physical_max_censor_v1"
REGISTRY=ROOT/"experiments/registry"/(ID+".json")
OUT=ROOT/"reports/research"/ID/"scored"
GRID=np.arange(40.,111.,1.)
LOG19=math.log(19)
N=42657
STATIONS=8
NFOLDS=28

REFERENCE={
    "B":(prior65.B,prior65.SHA["B"]),
    "55":(prior65.REF55,prior65.SHA["55"]),
    "48":(prior65.REF48,prior65.SHA["48"]),
    "60":(prior65.REF60,prior65.SHA["60"]),
    "61":(prior65.REF61,prior65.SHA["61"]),
    "65":(ROOT/"reports/research/researcher6_fixed_lower_tail_v1/scored/predictions.csv.gz",
          "3257af96c7748227bfbbabb255733ecd59d4fe9ef6ffa3969f5bd584f46ca6e4")
}


def sha(path):
    h=hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda:f.read(1<<20),b""):
            h.update(block)
    return h.hexdigest()


def indexed(path,expected):
    if sha(path)!=expected:
        raise ValueError("original comparator SHA changed: "+str(path))
    rows={}
    with gzip.open(path,"rt",encoding="utf-8",newline="") as f:
        for r in csv.DictReader(f):
            key=(r["station"],int(r["fold_id"]),r["event_local_date"],r["decision_time_utc"])
            if key in rows:
                raise ValueError("duplicate original source decision key")
            rows[key]=r
    if len(rows)!=N:
        raise ValueError("not the full original 42,657 decision population")
    return rows


def censored_survival(mu,scale,skew,maximum,grid=GRID):
    """Survival of Y=max(m, X), where X is original two-piece #55 logistic.

    Threshold inclusion for Y>=t is t<=m; changes can only occur where
    integer t<= already-observed m, never at thresholds above m.
    """
    mu=np.asarray(mu,dtype=float)
    scale=np.asarray(scale,dtype=float)
    skew=np.asarray(skew,dtype=float)
    maximum=np.asarray(maximum,dtype=float)
    if not (mu.ndim==1 and mu.shape==scale.shape==skew.shape==maximum.shape):
        raise ValueError("unaligned source parameter shapes")
    if (not np.isfinite(mu).all() or not np.isfinite(maximum).all() or
            not np.isfinite(scale).all() or np.any(scale<=0) or
            not np.isin(skew,[-.45,-.30,-.15,0.,.15,.30,.45]).all() or
            np.any(mu+1e-8<maximum)):
        raise ValueError("invalid source floor, frozen B center, scale or skew")
    diff=mu[:,None]-grid[None,:]
    eff=np.where(diff>0,scale[:,None]*(1+skew[:,None]),
                 scale[:,None]*(1-skew[:,None]))
    parent=1/(1+np.exp(-np.clip(diff/eff,-40.,40.)))
    p=np.where(grid[None,:]<=maximum[:,None],1.,parent)
    if (not np.isfinite(p).all() or np.any(np.diff(p,axis=1)>1e-12) or
            np.any((p<0)|(p>1))):
        raise ValueError("censor created nonmonotone invalid survival")
    if np.any(p[grid[None,:]>maximum[:,None]] != parent[grid[None,:]>maximum[:,None]]):
        raise ValueError("future-max probabilities above observed floor changed")
    return p


def support_quantiles(mu,scale,skew,maximum,labels):
    """Exact continuous 5th/95th quantiles of max(m, X)."""
    original_lower=mu-LOG19*scale*(1+skew)
    original_upper=mu+LOG19*scale*(1-skew)
    lower=np.maximum(maximum,original_lower)
    upper=np.maximum(maximum,original_upper)
    if np.any(lower>upper):
        raise ValueError("invalid censored predictive quantiles")
    return lower,upper,(labels<lower),(labels>upper),((labels>=lower)&(labels<=upper))


def source_maxima(r5):
    """Recover original as-of V5 max input without refitting B/R5 models.

    The original feature panel is SHA-bound. Never inspect the unhanded
    dirty upstream builder or use any later observed final maximum.
    """
    r5.guard_registry()
    cfg=r5.strict_source_paths(r5.family.load_config(r5.family.CFG))
    base,_,_,folds,_,rows,_side,_,_,_,features=r5.family.prepare(cfg,"B")
    if (len(folds)!=NFOLDS or len(features)!=4 or
            source.source_redirects.get("B_sidecar",{}).get("actual_sha256")!=source.B_SIDECAR_SHA):
        raise RuntimeError("canonical original B panel source identity failed")
    floors={}
    source_labels={}
    source_bases={}
    station_dates=set()
    for fold in folds:
        st,fid=fold["station"],int(fold["fold_id"])
        if (len(set(fold["calibration_dates"]))!=30 or
                max(fold["calibration_dates"])>=min(fold["test_dates"]) or
                (datetime.fromisoformat(min(fold["test_dates"]))-
                 datetime.fromisoformat(max(fold["calibration_dates"]))).days<2):
            raise ValueError("original calibration/test chronological embargo violated")
        test=base.rows_for_dates(rows[st],fold["test_dates"])
        for row in test:
            k=(st,fid,row["date"],row["time"])
            if k in floors:
                raise ValueError("duplicated original B source row")
            maximum=float(row["maximum"])
            if not np.isfinite(maximum):
                raise ValueError("nonfinite original observed daily maximum")
            floors[k]=maximum
            source_labels[k]=float(row["label"])
            source_bases[k]=float(row["base"])
            station_dates.add((st,row["date"]))
    if len(floors)!=N or len(station_dates)!=814:
        raise RuntimeError("incomplete exact raw source maximum coverage")
    return floors,source_labels,source_bases,folds


def date_mean(rows,field):
    grouped=defaultdict(lambda:defaultdict(list))
    for r in rows:
        grouped[r["station"]][r["event_local_date"]].append(float(r[field]))
    if len(grouped)!=8:
        raise RuntimeError("not eight original stations")
    return float(np.mean([np.mean([np.mean(v) for v in dates.values()])
                          for dates in grouped.values()]))


def one_station_date_mean(rows,field):
    byday=defaultdict(list)
    for r in rows:
        byday[r["event_local_date"]].append(float(r[field]))
    return float(np.mean([np.mean(v) for v in byday.values()]))


def metrics(rows,r5):
    mean=lambda field:date_mean(rows,field)
    frac=lambda field:float(np.mean([r[field] for r in rows]))
    b=mean("b_crps_f");p55=mean("ref55_crps_f");candidate=mean("new_crps_f")
    delta55=candidate-p55;deltaB=candidate-b
    ci55=list(map(float,r5.date_ci(rows,"delta_to_55_crps_f")))
    ciB=list(map(float,r5.date_ci(rows,"delta_to_B_crps_f")))
    groups=defaultdict(list)
    for r in rows: groups[r["station"]].append(r)
    stations={}
    for st,x in sorted(groups.items()):
        stations[st]={
            "decisions":len(x),"station_dates":len({z["event_local_date"] for z in x}),
            "candidate_minus_B_crps_f":one_station_date_mean(x,"delta_to_B_crps_f"),
            "candidate_minus_55_crps_f":one_station_date_mean(x,"delta_to_55_crps_f"),
            "paired_date_CI_vs_B":list(map(float,r5.date_ci(x,"delta_to_B_crps_f"))),
            "paired_date_CI_vs_55":list(map(float,r5.date_ci(x,"delta_to_55_crps_f"))),
            "coverage_B":float(np.mean([z["B_90_covered"] for z in x])),
            "coverage_55":float(np.mean([z["ref55_90_covered"] for z in x])),
            "coverage_new":float(np.mean([z["new_90_covered"] for z in x])),
            "proxy_label_below_running_max_fraction":float(np.mean([z["label_below_observed_max"] for z in x])),
            "grid_floor_contradiction_fraction":float(np.mean([z["threshold_floor_contradiction"] for z in x]))
        }
    foldgroup=defaultdict(list)
    for r in rows:foldgroup[(r["station"],int(r["fold_id"]))].append(r)
    folds=[{
        "station":st,"fold_id":fid,"decisions":len(x),
        "delta_B_crps_f":one_station_date_mean(x,"delta_to_B_crps_f"),
        "delta_55_crps_f":one_station_date_mean(x,"delta_to_55_crps_f"),
        "operator_mismatch_fraction":float(np.mean([z["label_below_observed_max"] for z in x])),
        "coverage_B":float(np.mean([z["B_90_covered"] for z in x])),
        "coverage_new":float(np.mean([z["new_90_covered"] for z in x]))
    } for (st,fid),x in sorted(foldgroup.items())]
    adverse=[x for x in folds if x["delta_B_crps_f"]>1e-12]
    bands={}
    for band,_,_ in previous.BANDS:
        x=[r for r in rows if r["time_band"]==band]
        bands[band]={
            "decisions":len(x),"delta_55_crps_f":date_mean(x,"delta_to_55_crps_f"),
            "delta_B_crps_f":date_mean(x,"delta_to_B_crps_f"),
            "coverage_B":float(np.mean([z["B_90_covered"] for z in x])),
            "coverage_55":float(np.mean([z["ref55_90_covered"] for z in x])),
            "coverage_new":float(np.mean([z["new_90_covered"] for z in x])),
            "modified_row_fraction":float(np.mean([z["modified_threshold_cells"]>0 for z in x])),
            "source_operator_mismatch_fraction":float(np.mean([z["label_below_observed_max"] for z in x]))
        }
    impB=sum(z["candidate_minus_B_crps_f"]<0 for z in stations.values())
    imp55=sum(z["candidate_minus_55_crps_f"]<0 for z in stations.values())
    y=np.array([r["new_crps_f"] for r in rows]);yb=np.array([r["b_crps_f"] for r in rows])
    p99diff=float(np.quantile(y,.99)-np.quantile(yb,.99))
    mismatch=frac("label_below_observed_max")
    threshold_mismatch=frac("threshold_floor_contradiction")
    operator_ok=mismatch<=.01 and threshold_mismatch<=.005
    skill_ok=(delta55<=-.008 and ci55[1]<0 and deltaB<=-.020 and ciB[1]<0
              and impB>=6 and imp55>=6)
    covB=frac("B_90_covered");cov55=frac("ref55_90_covered");cov=frac("new_90_covered")
    cov_station=all(z["coverage_new"]>=z["coverage_B"]-.025 for z in stations.values())
    cov_ok=(cov>=cov55-.005 and cov>=covB-.015 and
            frac("new_lower_miss")<=frac("ref55_lower_miss")+.002 and
            frac("new_upper_miss")<=frac("ref55_upper_miss")+.005 and cov_station)
    fold_ok=len(adverse)<=4 and max((z["delta_B_crps_f"] for z in adverse),default=0)<=.07975
    station_ok=all(z["candidate_minus_B_crps_f"]<=.020 and
                   z["paired_date_CI_vs_B"][0]<=0 for z in stations.values())
    tail_ok=p99diff<=.25
    verdict="ADVANCE_FRESH_CONFIRMATION_ONLY" if all((
        operator_ok,skill_ok,cov_ok,fold_ok,station_ok,tail_ok)) else (
        "SOURCE_OPERATOR_INCONSISTENT_NO_ADVANCE" if not operator_ok else "NO_ADVANCE")
    return {
        "experiment_id":ID,"verdict":verdict,
        "gate_breakdown":{"source_operator_consistent":bool(operator_ok),
            "skill":bool(skill_ok),"coverage":bool(cov_ok),
            "station_coverage":bool(cov_station),"fold_safety":bool(fold_ok),
            "station_CRPS_safety":bool(station_ok),"tail":bool(tail_ok)},
        "B_crps_f":b,"55_crps_f":p55,"candidate_crps_f":candidate,
        "new_minus_55_crps_f":delta55,"new_minus_B_crps_f":deltaB,
        "paired_date_CI_vs_55":ci55,"paired_date_CI_vs_B":ciB,
        "coverage_B":covB,"coverage_55":cov55,"coverage_new":cov,
        "lower_miss_B":frac("B_lower_miss"),"lower_miss_55":frac("ref55_lower_miss"),
        "lower_miss_new":frac("new_lower_miss"),
        "upper_miss_B":frac("B_upper_miss"),"upper_miss_55":frac("ref55_upper_miss"),
        "upper_miss_new":frac("new_upper_miss"),
        "proxy_label_below_running_max_fraction":mismatch,
        "threshold_floor_contradiction_fraction":threshold_mismatch,
        "decisions_modified":sum(z["modified_threshold_cells"]>0 for z in rows),
        "threshold_cells_modified":sum(z["modified_threshold_cells"] for z in rows),
        "max_source_observed_f":max(z["source_max_so_far_f"] for z in rows),
        "original_B_center_floor_margin_min_f":min(z["b_location_f"]-z["source_max_so_far_f"] for z in rows),
        "improved_stations_vs_B":impB,"improved_stations_vs_55":imp55,
        "station_metrics":stations,"fold_metrics":folds,"clock_metrics":bands,
        "adverse_B_fold_count":len(adverse),"adverse_B_folds":adverse,
        "max_adverse_B_fold_crps_f":max((z["delta_B_crps_f"] for z in adverse),default=0),
        "p99_candidate_crps_minus_B_f":p99diff,
        "center_p95_absolute_error_change_f":0.,"center_large5_error_rate_change":0.,
        "frozen48_crps_f":mean("ref48_crps_f"),
        "secondary48_plus_censor_crps_f":mean("secondary48_plus_censor_crps_f"),
        "archived_60_crps_f":mean("ref60_crps_f"),
        "archived_61_crps_f":mean("ref61_crps_f"),
        "archived_65_crps_f":mean("ref65_crps_f"),
        "station_dates":len({(r["station"],r["event_local_date"]) for r in rows}),
        "decisions":len(rows),"folds":len(folds),
        "source_receipt_proven":False,"operator_and_settlement_exact_bound":False,
        "historically_exposed_proxy_only":True,"production_enabled":False
    }


def run():
    spec=json.loads(REGISTRY.read_text(encoding="utf-8"))
    if spec["experiment_id"]!=ID or spec["search_limit"]!=1:
        raise RuntimeError("frozen registration identity changed")
    r5=source.load_r5_scorer()
    floor,raw_labels,raw_base,origfolds=source_maxima(r5)
    refs={name:indexed(*pair) for name,pair in REFERENCE.items()}
    if any(set(floor)!=set(rows) for rows in refs.values()):
        raise ValueError("max/frozen B/#55/#48/#60/#61/#65 key universe differs")
    frozen_55_coeffs,_=prior65.original_coefficients()
    cfg=json.loads((ROOT/"reports/research/full_history_c1_b_shadow_v1/SHADOW_INPUT_SCHEMA.json").read_text(encoding="utf-8"))
    tz=cfg["station_timezones"]
    keys=list(refs["55"])
    e=np.array([float(refs["55"][k]["selected_skew"]) for k in keys])
    mu=np.array([float(refs["B"][k]["candidate_location_f"]) for k in keys])
    s=np.array([float(refs["B"][k]["candidate_scale_f"]) for k in keys])
    m=np.array([floor[k] for k in keys])
    label=np.array([float(refs["B"][k]["label_max_temp_f"]) for k in keys])
    old55=np.array([float(refs["55"][k]["candidate_crps_f"]) for k in keys])
    oldB=np.array([float(refs["B"][k]["candidate_crps_degf"]) for k in keys])
    other48=np.array([float(refs["48"][k]["candidate_location_f"]) for k in keys])
    cdf=censored_survival(mu,s,e,m)
    truth=(label[:,None]>=GRID[None,:]).astype(float)
    diff=mu[:,None]-GRID[None,:]
    scale_55=np.where(diff>0,s[:,None]*(1+e[:,None]),s[:,None]*(1-e[:,None]))
    uncensored_55=1/(1+np.exp(-np.clip(diff/scale_55,-40.,40.)))
    original_55_reconstructed=np.sum((uncensored_55-truth)**2,axis=1)
    if np.max(np.abs(original_55_reconstructed-old55))>1e-8:
        raise RuntimeError("original full #55 historical proper score not reproduced")
    modified_counts=np.sum(cdf!=uncensored_55,axis=1)
    crps=np.sum((cdf-truth)**2,axis=1)
    cdf48=censored_survival(other48,s,e,m) if np.all(other48+1e-8>=m) else None
    # #48 center uses the same source m and same floor as B, and must preserve it.
    if cdf48 is None:
        raise RuntimeError("prior #48 source B physical maximum was not preserved")
    crps48=np.sum((cdf48-truth)**2,axis=1)
    lo,hi,lowmiss,upmiss,covered=support_quantiles(mu,s,e,m,label)
    origlo=mu-LOG19*s*(1+e);orighi=mu+LOG19*s*(1-e)
    Blo=mu-LOG19*s;Bhi=mu+LOG19*s
    mismatch=label+1e-12<m
    contradictory=np.any((GRID[None,:]<=m[:,None])&(label[:,None]<GRID[None,:]),axis=1)
    if np.any(cdf[GRID[None,:]>m[:,None]]!=uncensored_55[GRID[None,:]>m[:,None]]):
        raise RuntimeError("censor changed original #55 upper conditional survival")
    rows=[]
    for i,key in enumerate(keys):
        st,fid,day,utc=key
        b=refs["B"][key];v55=refs["55"][key]
        if (abs(label[i]-raw_labels[key])>1e-10 or
                abs(float(v55["b_location_f"])-mu[i])>1e-9 or
                abs(float(v55["b_scale_f"])-s[i])>1e-10 or
                abs(float(v55["label_max_temp_f"])-label[i])>1e-10 or
                abs(float(b["candidate_location_f"])-mu[i])>1e-10 or
                abs(float(refs["48"][key]["b_scale_f"])-s[i])>1e-10):
            raise ValueError("original B/#55 source/label/scale parity mismatch")
        if any(abs(float(refs[v][key]["label_max_temp_f"])-label[i])>1e-10 for v in ("48","60","61","65")):
            raise ValueError("archived comparator label mismatch")
        # raw V5 base=max(consensus_remaining_peak, already observed max);
        # B parent_location_f is its separately *fitted* ridge prediction,
        # not the raw operator base. They must NOT be compared for equality.
        if not np.isfinite(raw_base[key]) or raw_base[key]+1e-8<m[i]:
            raise ValueError("original raw operator base below its observed maximum")
        band=previous.local_band(utc,tz[st])
        if band!=v55["time_band"]:
            raise ValueError("original local clock band shifted")
        if float(frozen_55_coeffs[(st,str(fid))]["bands"][band]["skew"])!=e[i]:
            raise ValueError("source #55 skew not the original earlier pre-test selected coefficient")
        previous_b_covered=int(Blo[i]<=label[i]<=Bhi[i])
        previous_55_covered=int(origlo[i]<=label[i]<=orighi[i])
        if (previous_b_covered!=int(v55["baseline_90pct_coverage"]) or
                previous_55_covered!=int(v55["candidate_90pct_coverage"])):
            raise ValueError("original B/#55 interval status mismatch")
        modifications=int(modified_counts[i])
        rows.append({
            "station":st,"fold_id":fid,"event_local_date":day,"decision_time_utc":utc,
            "civil_time_band":band,"time_band":band,
            "source_max_so_far_f":float(m[i]),"b_location_f":float(mu[i]),
            "b_scale_f":float(s[i]),"original_55_skew":float(e[i]),
            "label_max_temp_f":float(label[i]),
            "b_crps_f":float(oldB[i]),"ref55_crps_f":float(old55[i]),
            "new_crps_f":float(crps[i]),
            "delta_to_B_crps_f":float(crps[i]-oldB[i]),
            "delta_to_55_crps_f":float(crps[i]-old55[i]),
            "ref48_crps_f":float(refs["48"][key]["candidate_crps_f"]),
            "secondary48_plus_censor_crps_f":float(crps48[i]),
            "ref60_crps_f":float(refs["60"][key]["new_crps_f"]),
            "ref61_crps_f":float(refs["61"][key]["candidate_crps_f"]),
            "ref65_crps_f":float(refs["65"][key]["candidate_crps_f"]),
            "modified_threshold_cells":modifications,
            "label_below_observed_max":int(mismatch[i]),
            "threshold_floor_contradiction":int(contradictory[i]),
            "B_90_covered":previous_b_covered,"ref55_90_covered":previous_55_covered,
            "new_90_covered":int(covered[i]),
            "B_lower_miss":int(label[i]<Blo[i]),"B_upper_miss":int(label[i]>Bhi[i]),
            "ref55_lower_miss":int(label[i]<origlo[i]),"ref55_upper_miss":int(label[i]>orighi[i]),
            "new_lower_miss":int(lowmiss[i]),"new_upper_miss":int(upmiss[i]),
            "new_90_width_f":float(hi[i]-lo[i]),
            "old_55_90_width_f":float(orighi[i]-origlo[i]),
            "original_B_center_absolute_error_f":abs(label[i]-mu[i])
        })
    result=metrics(rows,r5)
    OUT.mkdir(parents=True,exist_ok=True)
    r5.write_gzip(OUT/"predictions.csv.gz",rows)
    (OUT/"metrics.json").write_text(json.dumps(result,indent=2,sort_keys=True)+"\n",encoding="utf-8")
    manifest={
        "experiment_id":ID,"registered_protocol_sha256":sha(REGISTRY),
        "source_B_panel_sidecar_sha256":source.B_SIDECAR_SHA,
        "canonical_stage1_manifest_sha256":"3c9f3d456b4a90efaae1867c2446cd7310f7b8d53c162cdf5c799095885b3325",
        "original_B_pred_sha256":source.B_PRED_SHA,
        "original_55_sha256":REFERENCE["55"][1],
        "archived_references":{name:val[1] for name,val in REFERENCE.items()},
        "source_first_received_verified":False,
        "source_operator_matches_ACIS_and_Kalshi":False,
        "future_accepted_event_count":0,
        "live_candidate_enabled":False,
        "historical_development_only":True,
        "artifacts":{p.name:{"sha256":sha(p),"bytes":p.stat().st_size}
                     for p in (OUT/"predictions.csv.gz",OUT/"metrics.json")}
    }
    (OUT/"manifest.json").write_text(json.dumps(manifest,indent=2,sort_keys=True)+"\n",encoding="utf-8")
    print(json.dumps({
        "verdict":result["verdict"],"B":result["B_crps_f"],"55":result["55_crps_f"],
        "candidate":result["candidate_crps_f"],"delta_55":result["new_minus_55_crps_f"],
        "delta_B":result["new_minus_B_crps_f"],"coverage":result["coverage_new"],
        "source_label_below_observed_fraction":result["proxy_label_below_running_max_fraction"],
        "integer_contradiction_fraction":result["threshold_floor_contradiction_fraction"],
        "adverse_B_folds":result["adverse_B_fold_count"]
    },indent=2),flush=True)
    return result


if __name__=="__main__":
    run()
