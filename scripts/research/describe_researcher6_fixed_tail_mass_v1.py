"""Postscore, label-free #65 CDF/bracket-mass diagnostics; NOT model selection.

Reads ONLY immutable committed #65 forecast parameters (never labels) and
reports per station/local clock how many signed-negative skew cases activate
the frozen lower-only 1.20x correction and the amount of integer-temperature
grid probability mass moved relative to the unmodified #55 shape.
Original #65 predictions, score, registry and advancement gates are untouched.
The generic 40..110F lattice is NOT an authoritative Kalshi market mapping.
"""
from __future__ import annotations
import csv
import gzip
import hashlib
import json
from collections import defaultdict
from pathlib import Path
import numpy as np

ROOT=Path(__file__).resolve().parents[2]
ID="researcher6_fixed_lower_tail_v1"
OUT=ROOT/"reports/research"/ID/"scored"
PRED=OUT/"predictions.csv.gz"
OUTPUT=ROOT/"reports/research"/ID/"SHAPE_MASS_DIAGNOSTICS.json"
GRID=np.arange(40.,111.,1.)


def sha(path):
    h=hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda:f.read(1024*1024),b""):
            h.update(chunk)
    return h.hexdigest()


def survival(loc,s,e,lower_factor):
    diff=loc[:,None]-GRID[None,:]
    denom=np.where(diff>0,s[:,None]*(1+e[:,None])*lower_factor[:,None],
                   s[:,None]*(1-e[:,None]))
    return 1/(1+np.exp(-np.clip(diff/denom,-40,40)))


def integer_temperature_buckets(p):
    """P(<40), P([40,41)) ... P([109,110)), P(>=110): 72 buckets."""
    mass=np.concatenate([1-p[:,:1],p[:,:-1]-p[:,1:],p[:,-1:]],axis=1)
    if (mass.shape[1]!=72 or not np.isfinite(mass).all() or
            np.any(mass < -1e-12) or np.max(abs(mass.sum(axis=1)-1.))>1e-12):
        raise RuntimeError("integer lattice survival fails total probability")
    return mass


def calculate():
    manifest=json.loads((OUT/"manifest.json").read_text(encoding="utf-8"))
    expected=manifest["artifacts"]["predictions.csv.gz"]["sha256"]
    if sha(PRED)!=expected:
        raise RuntimeError("saved scored #65 parameter population no longer frozen")
    # Deliberately read ONLY source forecast parameter and location fields.
    # No 'label', 'CRPS', 'coverage', or 'outcome' access is allowed here.
    station=[];band=[];loc=[];scale=[];skew=[];mult=[]
    with gzip.open(PRED,"rt",newline="",encoding="utf-8") as f:
        for r in csv.DictReader(f):
            station.append(r["station"]);band.append(r["time_band"])
            loc.append(float(r["b_location_f"]));scale.append(float(r["b_scale_f"]))
            skew.append(float(r["selected_skew"]))
            mult.append(float(r["lower_multiplier"]))
    n=len(station)
    if n!=42657 or len({s for s in station})!=8:
        raise RuntimeError("not the original 42,657/8 source population")
    mu=np.array(loc);s=np.array(scale);e=np.array(skew);m=np.array(mult)
    active=e<0
    if np.any(np.where(active,1.20,1.)!=m):
        raise RuntimeError("postscore fixed multiplier differs from frozen policy")
    old=survival(mu,s,e,np.ones(n))
    new=survival(mu,s,e,m)
    baseline=survival(mu,s,np.zeros(n),np.ones(n))
    if not np.array_equal(new[~active],old[~active]):
        raise RuntimeError("nonnegative-skew row CDF unexpectedly changed")
    candidate_mass=integer_temperature_buckets(new)
    tv=.5*np.sum(abs(candidate_mass-integer_temperature_buckets(old)),axis=1)
    tv_B=.5*np.sum(abs(candidate_mass-integer_temperature_buckets(baseline)),axis=1)
    mean_threshold_change=np.mean(abs(new-old),axis=1)
    maximum_threshold_change=np.max(abs(new-old),axis=1)
    threshold_change_B=np.mean(abs(new-baseline),axis=1)
    if np.any((tv<0)|(tv>1)) or np.any(tv[~active]!=0):
        raise RuntimeError("impossible probability movement for unchanged rows")
    groups=defaultdict(list)
    station_groups=defaultdict(list)
    for i,(st,b) in enumerate(zip(station,band,strict=True)):
        groups[(st,b)].append(i)
        station_groups[st].append(i)
    def summarize(indices):
        idx=np.array(indices,dtype=int)
        return {
            "decisions":len(idx),
            "negative_skew_activated_decisions":int(np.sum(active[idx])),
            "activated_fraction":float(np.mean(active[idx])),
            "avg_lattice_total_variation_55_to_65":float(np.mean(tv[idx])),
            "max_lattice_total_variation_55_to_65":float(np.max(tv[idx])),
            "avg_lattice_total_variation_B_to_65":float(np.mean(tv_B[idx])),
            "max_lattice_total_variation_B_to_65":float(np.max(tv_B[idx])),
            "mean_absolute_40_to_110_threshold_survival_change":float(np.mean(mean_threshold_change[idx])),
            "max_threshold_survival_change":float(np.max(maximum_threshold_change[idx])),
            "mean_absolute_40_to_110_threshold_survival_change_B_to_65":float(np.mean(threshold_change_B[idx])),
            "forecast_median_absolute_change_f":0.0,
            "forecast_original_B_location_change_f":0.0
        }
    record={
        "experiment_id":ID,
        "analysis_status":"POSTSCORE_LABEL_FREE_DESCRIPTIVE_ONLY_NO_MODEL_SEARCH",
        "primary_frozen_prediction_sha256":expected,
        "score_file_changed_or_recomputed":False,
        "response_label_read":False,
        "uses_market_prices":False,
        "frozen_55_signed_skew_reselected":False,
        "lattice_not_exchange_settlement_mapping":True,
        "integer_temperature_buckets_definition":"Y<40, [40,41),..., [109,110), Y>=110; 72 bins; no Kalshi contract rule inferred",
        "all_decisions":summarize(range(n)),
        "per_station":{st:summarize(ix) for st,ix in sorted(station_groups.items())},
        "per_station_and_civil_band":{f"{st}/{b}":summarize(ix)
            for (st,b),ix in sorted(groups.items())}
    }
    OUTPUT.write_text(json.dumps(record,sort_keys=True,indent=2)+"\n",encoding="utf-8")
    print(json.dumps({"status":record["analysis_status"],"overall":record["all_decisions"],
                      "output":str(OUTPUT.relative_to(ROOT))},indent=2),flush=True)
    return record


if __name__=="__main__":
    calculate()
