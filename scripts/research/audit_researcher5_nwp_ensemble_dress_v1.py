"""No-refit output audit of immutable #63 development score.

This is limited to saved-output arithmetic, source/key consistency, and a
deterministic 1/87 sample of the fixed NWP mixture formula. It is not a
second full model evaluation or fresh chronological confirmation.
"""
from __future__ import annotations

import csv
import gzip
import hashlib
import json
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np

from score_researcher5_nwp_ensemble_dress_v1 import (ROOT,EXP,REG,REG_SHA,OUT,SOURCE,SOURCE_SHA,
    SOURCE_MANIFEST,SOURCE_MANIFEST_SHA,MODEL_SHA,GRID,sha,baseline_survival,
    candidate_survival,FORECAST_KEYS,row_crps)
from audit_researcher5_hrrr_signed_geometry_v1 import moving_block_ci


def read(path):
    with gzip.open(path,"rt",encoding="utf-8",newline="") as f:
        yield from csv.DictReader(f)


def audit():
    m=json.loads((OUT/"manifest.json").read_text(encoding="utf-8"))
    metrics=json.loads((OUT/"metrics.json").read_text(encoding="utf-8"))
    scorer=ROOT/"scripts/research/score_researcher5_nwp_ensemble_dress_v1.py"
    if (sha(REG)!=REG_SHA or m["preregistration_sha256"]!=REG_SHA
        or sha(scorer)!=m["scorer_sha256"]
        or m["verdict"]!="NO_ADVANCE"
        or sha(OUT/"scored_rows.csv.gz")!=m["scored_rows_sha256"]
        or sha(OUT/"metrics.json")!=m["metrics_sha256"]
        or sha(SOURCE)!=SOURCE_SHA or sha(SOURCE_MANIFEST)!=SOURCE_MANIFEST_SHA
        or m["original_B_sha256"]!=MODEL_SHA):
        raise RuntimeError("frozen preregistration/code/model/score/source was modified")
    originals={}
    b_path=ROOT/"reports/research/full_history_feature_mechanisms_v1/scored/B/predictions.csv.gz"
    if sha(b_path)!=MODEL_SHA:
        raise RuntimeError("original B comparator mutated")
    for x in read(b_path):
        key=(x["station"],int(x["fold_id"]),x["event_local_date"],x["decision_time_utc"])
        if key in originals: raise RuntimeError("duplicate original B key")
        originals[key]=x
    if len(originals)!=42657: raise RuntimeError("original B population changed")
    rows={}
    groups=defaultdict(lambda:defaultdict(list))
    modes=Counter()
    candidate_survival_max_crps_difference=0.
    max_b_baseline_error=0.
    for x in read(OUT/"scored_rows.csv.gz"):
        key=(x["station"],int(x["fold_id"]),x["event_local_date"],x["decision_time_utc"])
        if key in rows or key not in originals:
            raise RuntimeError("saved candidate key mismatch or duplicate")
        o=originals[key]
        b_loc=float(o["candidate_location_f"])
        b_scale=float(o["candidate_scale_f"])
        label=float(o["label_max_temp_f"])
        if (float(x["b_location_f"])!=b_loc or float(x["candidate_location_f"])!=b_loc
            or float(x["candidate_scale_f"])!=b_scale or float(x["b_scale_f"])!=b_scale
            or float(x["label_max_temp_f"])!=label):
            raise RuntimeError("frozen B center/scale/label not preserved")
        b=baseline_survival(b_loc,b_scale)
        b_err=abs(float(x["b_crps_f"])-row_crps(b,label))
        max_b_baseline_error=max(max_b_baseline_error,b_err)
        if b_err>1e-7:raise RuntimeError("original B CRPS did not reproduce")
        c=np.asarray([float(y) for y in x["candidate_survival_40_to_110_f"].split("|")])
        if (c.shape!=GRID.shape or not np.all(np.isfinite(c)) or np.any(np.diff(c)>1e-8)
            or min(c)<0 or max(c)>1):
            raise RuntimeError("saved mixture is not a proper monotone survival distribution")
        reconstructed=row_crps(c,label)
        err=abs(reconstructed-float(x["candidate_crps_f"]))
        candidate_survival_max_crps_difference=max(candidate_survival_max_crps_difference,err)
        if err>1e-6:raise RuntimeError("saved mixture CRPS not numerically reproducible")
        if abs(float(x["delta_crps_f"])-(float(x["candidate_crps_f"])-float(x["b_crps_f"])))>1e-9:
            raise RuntimeError("saved difference not paired correctly")
        if x["candidate_mode"]!="ENSEMBLE_GEOMETRY_MIXTURE" and not np.array_equal(c,np.asarray([float(f'{v:.9f}') for v in b])):
            raise RuntimeError("non-mixture candidate did not exactly fall back to original B")
        modes[x["candidate_mode"]]+=1
        groups[x["station"]][x["event_local_date"]].append(float(x["delta_crps_f"]))
        rows[key]=x
    if set(rows)!=set(originals):raise RuntimeError("not all original B decision keys used")
    station_day={st:{day:float(np.mean(v)) for day,v in days.items()} for st,days in groups.items()}
    serial=moving_block_ci(station_day)
    if abs(serial["point_estimate_f"]-metrics["equal_station_date_candidate_minus_b_crps_f"])>1e-10:
        raise RuntimeError("station-balanced primary score changed")
    # Source-linked formula check uses a bounded fixed sample (one out of 87
    # sorted keys) instead of re-running all 42657 candidate constructions.
    chosen=set(list(sorted(rows))[::87])
    sample_source_keys={(st,day,dt) for st,_,day,dt in chosen}
    source_samples={}
    for x in read(SOURCE):
        key=(x["station"],x["event_local_date"],x["decision_time_utc"])
        if key in sample_source_keys:
            if key in source_samples: raise RuntimeError("duplicate sample raw-source proof")
            source_samples[key]=[float(x[n]) if x[n] else None for n in FORECAST_KEYS]
    if set(source_samples)!=sample_source_keys:raise RuntimeError("sampled signed-source lineage is incomplete")
    largest_formula_deviation=0.
    for key in chosen:
        x=rows[key]
        c,n,mode,_=candidate_survival(float(x["b_location_f"]),float(x["b_scale_f"]),
                                      source_samples[(key[0],key[2],key[3])])
        saved=np.asarray([float(y) for y in x["candidate_survival_40_to_110_f"].split("|")])
        largest_formula_deviation=max(largest_formula_deviation,float(np.max(np.abs(saved-c))))
        if mode!=x["candidate_mode"] or n!=int(x["available_member_count"]) or np.max(np.abs(saved-c))>5.1e-10:
            raise RuntimeError("sampled frozen source-to-forecast mixture formula mismatch")
    return {"status":"PASS_SAVED_ARITHMETIC_AND_FIXED_SAMPLED_MIXTURE_FORMULA_NO_FIT",
            "experiment_id":EXP,"registered_SHA256":REG_SHA,"scorer_SHA256":sha(scorer),
            "saved_output_manifest_SHA256":sha(OUT/"manifest.json"),
            "original_B_SHA256":MODEL_SHA,"source_SHA256":SOURCE_SHA,
            "all_42657_frozen_B_keys_reconciled":True,"station_date_count":sum(len(v) for v in station_day.values()),
            "candidate_mode_counts":dict(modes),
            "maximum_saved_CRPS_reconstruction_error_f":candidate_survival_max_crps_difference,
            "maximum_original_B_CRPS_error_f":max_b_baseline_error,
            "sampled_raw_source_model_rows":len(chosen),
            "sampled_maximum_source_to_mixture_survival_deviation":largest_formula_deviation,
            "secondary_seven_observed_date_block_bootstrap":serial,
            "actual_source_receipt_times_certified":False,
            "authoritative_settlement_outcome_certified":False,
            "new_chronological_confirmation":False,
            "independent_training_reproduced":False,
            "original_frozen_B_unchanged":True}


if __name__=="__main__":
    result=audit()
    outfile=OUT/"NO_FIT_OUTPUT_AUDIT.json"
    outfile.write_bytes((json.dumps(result,sort_keys=True,indent=2)+"\n").encode("utf-8"))
    print(json.dumps(result,indent=2))
