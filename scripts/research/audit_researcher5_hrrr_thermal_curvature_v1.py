"""Independent NO-FIT arithmetic/source-id audit for newly scored #71 rows.

Never trains candidate or treats reused exposed folds as fresh confirmation.
Does not access other agents' worktrees or fetch external sources.
"""
from __future__ import annotations

import csv
import gzip
import hashlib
import json
import math
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np

from recover_researcher5_frozen_source_v1 import ROOT
from audit_researcher5_hrrr_path_gate_v1 import moving_block_ci


EXPERIMENT = "researcher5_hrrr_thermal_curvature_v1"
SCORED = ROOT / "reports/research" / EXPERIMENT / "scored"
B = ROOT / "reports/research/full_history_feature_mechanisms_v1/scored/B/predictions.csv.gz"
PRIOR = ROOT / "reports/research/researcher5_hrrr_path_gate_v1/scored/scored_rows.csv.gz"
REGISTRY = ROOT / "experiments/registry/researcher5_hrrr_thermal_curvature_v1.json"
SCORER = ROOT / "scripts/research/score_researcher5_hrrr_thermal_curvature_v1.py"
EXPECTED_REGISTRY_SHA = "9285f02c1afa2725acf35f86d5f9679cb808f4a9a706dd22b26aefc85b4eb273"
EXPECTED_B = "1f1cb3b930ff6312bb1ac38926b5b65fd0b7c9def9a52e6d0e9b3c1c7cc7660c"
GRID = np.arange(40.,111.)


def sha(path: Path):
    h=hashlib.sha256()
    with path.open('rb') as source:
        for chunk in iter(lambda:source.read(1<<20), b''):
            h.update(chunk)
    return h.hexdigest()


def rows(path: Path):
    with gzip.open(path,'rt',encoding='utf-8',newline='') as stream:
        yield from csv.DictReader(stream)


def key(r):
    return (r['station'],int(r['fold_id']),r['event_local_date'],r['decision_time_utc'])


def independent_crps(location:float, scale:float, truth:float):
    survival=1/(1+np.exp(-np.clip((location-GRID)/scale,-40.,40.)))
    return float(np.sum((survival-(truth>=GRID).astype(float))**2))


def audit():
    manifest=json.loads((SCORED/'manifest.json').read_text())
    metrics=json.loads((SCORED/'metrics.json').read_text())
    if (sha(REGISTRY)!=EXPECTED_REGISTRY_SHA or manifest['registration_sha256']!=EXPECTED_REGISTRY_SHA
        or sha(SCORER)!=manifest['scorer_sha256']
        or sha(SCORED/'metrics.json')!=manifest['metrics_sha256']
        or sha(SCORED/'scored_rows.csv.gz')!=manifest['predictions_sha256']
        or sha(B)!=EXPECTED_B):
        raise RuntimeError('registered scorer/baseline/output identity changed')
    parent={}
    for r in rows(B):
        k=key(r)
        if k in parent:raise RuntimeError('original B duplicates')
        parent[k]=r
    if len(parent)!=42657:raise RuntimeError('original B population changed')
    saved={}
    by_station_date=defaultdict(lambda:defaultdict(list))
    max_diff=defaultdict(float)
    fallback=0
    active=0
    for r in rows(SCORED/'scored_rows.csv.gz'):
        k=key(r)
        if k in saved or k not in parent:raise RuntimeError('key mismatch/duplicate')
        saved[k]=r
        ref=parent[k]
        truth=float(r['label_max_temp_f'])
        base=float(r['b_location_f'])
        new=float(r['candidate_location_f'])
        scale=float(r['candidate_scale_f'])
        if scale<=0 or not math.isfinite(scale):raise RuntimeError('bad frozen width')
        if float(r['b_scale_f'])!=scale:raise RuntimeError('nonfrozen candidate scale')
        d={
            'B center parity':abs(base-float(ref['candidate_location_f'])),
            'B CRPS parity':abs(float(r['b_crps_f'])-float(ref['candidate_crps_degf'])),
            'label parity':abs(truth-float(ref['label_max_temp_f'])),
            'candidate CRPS parity':abs(float(r['candidate_crps_f'])-independent_crps(new,scale,truth)),
            'delta arithmetic':abs(float(r['delta_crps_f'])-(float(r['candidate_crps_f'])-float(r['b_crps_f']))),
        }
        for name,val in d.items():
            max_diff[name]=max(max_diff[name],val)
            if val>1e-7:raise RuntimeError(f'candidate output arithmetic mismatch {name} {k}: {val}')
        gated=r['gate_active']=='1'
        if r['gate_active'] not in ('0','1'):
            raise RuntimeError('bad physical/hourly forecast head state')
        if not gated:
            fallback+=1
            if new!=base or float(r['A_correction_f'])!=0 or float(r['candidate_crps_f'])!=float(r['b_crps_f']):
                raise RuntimeError('inactive row failed exact B fallback')
        else:
            active+=1
            if abs(float(r['A_correction_f']))>1+1e-9:raise RuntimeError('head exceeds ±1F clip')
        probs=np.asarray([float(v) for v in r['candidate_survival_40_to_110_f'].split('|')])
        if len(probs)!=len(GRID) or not np.all((0<=probs)&(probs<=1)) or not np.all(np.diff(probs)<=1e-8):
            raise RuntimeError('invalid forecast CDF')
        serialized=float(np.sum((probs-(truth>=GRID).astype(float))**2))
        if abs(serialized-float(r['candidate_crps_f']))>1e-6:
            raise RuntimeError('saved probabilities not candidate CRPS')
        by_station_date[k[0]][k[2]].append(float(r['delta_crps_f']))
    if len(saved)!=42657 or set(saved)!=set(parent):raise RuntimeError('incomplete original C1+B decision keys')
    by_dates={s:{d:float(np.mean(vals)) for d,vals in series.items()} for s,series in by_station_date.items()}
    pooled=float(np.mean([np.mean(list(v.values())) for v in by_dates.values()]))
    if abs(pooled-metrics['equal_station_date_candidate_minus_b_crps_f'])>1e-10:
        raise RuntimeError('equal-station/date reconstructed score mismatch')
    blocks=moving_block_ci(by_dates)
    if any(abs(blocks['pooled_95pct_ci'][i]-metrics['secondary_seven_observed_date_bootstrap']['pooled_95pct_ci'][i])>1e-10 for i in (0,1)):
        raise RuntimeError('seven-day block bootstrap drift')
    folds=metrics['blend_by_fold']
    if len(folds)!=28 or len({(f['station'],int(f['fold_id'])) for f in folds})!=28:
        raise RuntimeError('complete frozen original B station/fold schedule missing')
    if sum(f['gate_count'] for f in folds)!=active:
        raise RuntimeError('per-fold hourly heating physical gate count not conserved')
    prior_rows={key(r):r for r in rows(PRIOR)}
    if set(prior_rows)!=set(saved):raise RuntimeError('original #51 comparison missing keys')
    old_by_day=defaultdict(lambda:defaultdict(list))
    for k,r in saved.items():
        prior_r=prior_rows[k]
        old_by_day[k[0]][k[2]].append(float(r['candidate_crps_f'])-float(prior_r['candidate_crps_f']))
    old_delta=float(np.mean([np.mean([np.mean(v) for v in dates.values()]) for dates in old_by_day.values()]))
    return {
        'status':'NO_FIT_OUTPUT_AND_SOURCE_ID_AUDIT_PASS_NOT_INDEPENDENT_TRAINING',
        'experiment_id':EXPERIMENT,
        'registry_SHA256':sha(REGISTRY),
        'score_script_SHA256':sha(SCORER),
        'B_parent_SHA256':sha(B),
        'decision_count':len(saved),
        'station_date_count':sum(len(d) for d in by_dates.values()),
        'head_activated_decisions':active,
        'exact_B_fallback_decisions':fallback,
        'head_activated_folds':sum(f['gate_count']>0 for f in folds),
        'max_reconstructed_differences':dict(max_diff),
        'paired_candidate_minus_B_CRPS':pooled,
        'candidate_minus_original_51_CRPS_same_exposed_dates_exploratory':old_delta,
        'seven_observed_date_block_bootstrap':blocks,
        'historical_same_cycle_label_free_source_proof_sha256':manifest['source_receipts']['original_A_B_source_only_proof']['signed_A_and_B_model_offset_lineage_sha256'],
        'historical_hourly_HRRR_label_free_source_sha256':manifest['source_receipts']['supplement_csv_sha256'],
        'actual_receipts_certified':False,
        'market_settlement_operator_certified':False,
        'future_confirmation_date_count':0,
        'original_frozen_B_model_changed':False,
    }


if __name__=='__main__':
    data=audit()
    (SCORED/'NO_FIT_OUTPUT_AUDIT.json').write_bytes((json.dumps(data,sort_keys=True,indent=2)+'\n').encode('utf-8'))
    print(json.dumps(data,indent=2))
