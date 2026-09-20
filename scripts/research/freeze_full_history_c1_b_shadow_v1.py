"""Freeze one deployable C1 baseline and C1+B shadow model per station.

This script is the final and only post-screen fit. Hyperparameters come only
from each station's chronologically last already-frozen calibration-selected
fold. No market data is read.
"""
from __future__ import annotations
import hashlib, importlib.util, json, math
from pathlib import Path
from typing import Any
import numpy as np

ROOT=Path(__file__).resolve().parents[2]
CFG=ROOT/'reports/research/full_history_c1_b_shadow_v1/config.json'
SHADOW_SCORER=ROOT/'scripts/research/score_full_history_c1_b_shadow_v1.py'
SHADOW_EVALUATOR=ROOT/'scripts/research/evaluate_full_history_c1_b_shadow_v1.py'
PREDECLARATION=ROOT/'reports/research/full_history_c1_b_shadow_v1/PREDECLARATION.md'

def sha(p:Path)->str:
 h=hashlib.sha256()
 with p.open('rb') as f:
  for b in iter(lambda:f.read(1<<20),b''):h.update(b)
 return h.hexdigest()
def resolve(p:str)->Path:
 q=Path(p); return q if q.is_absolute() else ROOT/q
def verify(spec:dict[str,Any])->Path:
 p=resolve(spec['path'])
 if not p.is_file() or ('bytes' in spec and p.stat().st_size!=int(spec['bytes'])) or sha(p)!=spec['sha256']:
  raise RuntimeError(f'frozen input identity mismatch: {p}')
 return p
def module(path:Path,name:str):
 s=importlib.util.spec_from_file_location(name,path); m=importlib.util.module_from_spec(s); assert s and s.loader; s.loader.exec_module(m); return m
def json_model(v5,model): return v5.json_model(model)
def last_by_station(rows:list[dict[str,Any]])->dict[str,dict[str,Any]]:
 out={}
 for r in rows:
  s=r['station']
  if s not in out or int(r['fold_id'])>int(out[s]['fold_id']):out[s]=r
 return out
def compact_dump(path:Path,value:Any):
 path.parent.mkdir(parents=True,exist_ok=True); path.write_text(json.dumps(value,sort_keys=True,separators=(',',':'))+'\n',encoding='utf-8')
def canonical(value:Any)->bytes:return (json.dumps(value,sort_keys=True,separators=(',',':'))+'\n').encode('utf-8')
def hash_value(value:Any)->str:return hashlib.sha256(canonical(value)).hexdigest()
def key_digest(station:str,rows:list[dict[str,Any]])->str:
 h=hashlib.sha256()
 for r in rows:h.update(f"{station}\t{r['date']}\t{r['time']}\n".encode('utf-8'))
 return h.hexdigest()

def freeze(config_path:Path=CFG)->dict[str,Any]:
 c=json.loads(config_path.read_text(encoding='utf-8'))
 if c.get('status')!='PREDECLARED_BEFORE_FREEZE':raise RuntimeError('freeze config is not predeclared')
 src={k:verify(v) for k,v in c['source_contract'].items()}
 baseline_audit=json.loads(src['baseline_audit'].read_text()); feature_audit=json.loads(src['feature_audit'].read_text()); b_metrics=json.loads(src['b_metrics'].read_text())
 if baseline_audit.get('verdict')!='PASS' or feature_audit.get('overall_verdict')!='PASS':raise RuntimeError('historical independent audit is not PASS')
 if feature_audit['families']['B']['recomputed']['verdict']!='ADVANCE_FRESH_CONFIRMATION_ONLY' or b_metrics.get('verdict')!='ADVANCE_FRESH_CONFIRMATION_ONLY':raise RuntimeError('B is not the validated advance family')
 base=module(src['baseline_evaluator'],'shadow_freeze_base'); v5=base.V5; fs=module(src['feature_scorer'],'shadow_freeze_feature_scorer')
 bc=base.load_config(src['baseline_config']); accepted,_=base.accepted_contract(bc); by_station,_=base.load_stage1(bc,accepted)
 fm=json.loads(src['b_sidecar_manifest'].read_text()); b_features=list(fm['feature_columns']); side,_=fs.load_sidecar(src['b_sidecar'],b_features)
 v5_cfg=json.loads((ROOT/'configs/intraday_probability_model_v5_operator_residual.json').read_text()); baseline_features=list(v5_cfg['location_residual_model']['features'])+list(bc['model']['lav_features'])
 if len(baseline_features)!=int(c['freeze_policy']['baseline_feature_count']) or len(baseline_features)+len(b_features)!=int(c['freeze_policy']['b_feature_count']):raise RuntimeError('feature width contract drift')
 baseline_last=last_by_station(json.loads(src['baseline_folds'].read_text())); b_last=last_by_station(json.loads(src['b_folds'].read_text()))
 stations={}; cutoff=c['training_cutoff_event_local_date']
 for st in sorted(by_station):
  rows=[r for r in by_station[st] if r['date']<=cutoff]
  if not rows or max(r['date'] for r in rows)>cutoff:raise RuntimeError(f'invalid freeze rows {st}')
  b_rows=[]
  for r in rows:
   key=(st,r['date'],r['time'])
   if key not in side:raise RuntimeError(f'missing frozen B sidecar key {key}')
   x=dict(r); x['features']=list(r['features'])+list(side[key]); b_rows.append(x)
  a0=v5.arrays(rows); ab=v5.arrays(b_rows); target0=a0['labels']-a0['base']; targetb=ab['labels']-ab['base']
  lf0=baseline_last[st]; lfb=b_last[st]
  m0=v5.fit_ridge(a0['features'],target0,a0['dates'],float(lf0['full_alpha']))
  mb=v5.fit_ridge(ab['features'],targetb,ab['dates'],float(lfb['candidate_alpha']))
  if len(m0['coefficients'])!=25 or len(mb['coefficients'])!=29:raise RuntimeError('coefficient width mismatch')
  stations[st]={
   'timezone':bc['stations'][st]['timezone'],
   'training':{'row_count':len(rows),'date_count':len(set(a0['dates'])),'first_event_local_date':min(a0['dates']),'last_event_local_date':max(a0['dates']),'decision_key_sha256':key_digest(st,rows)},
   'baseline':{'feature_names':baseline_features,'hyperparameter_source_fold_id':int(lf0['fold_id']),'alpha':float(lf0['full_alpha']),'scale_f':float(lf0['full_scale_f']),'ridge_model':json_model(v5,m0)},
   'B':{'feature_names':baseline_features+b_features,'b_feature_names':b_features,'hyperparameter_source_fold_id':int(lfb['fold_id']),'alpha':float(lfb['candidate_alpha']),'scale_f':float(lfb['candidate_scale_f']),'ridge_model':json_model(v5,mb)}
  }
 frozen={
   'schema_version':1,'model_id':'full_history_c1_b_shadow_v1','status':'FROZEN_NO_REFIT','adopted_main_commit':c['adopted_main_commit'],'freeze_date_utc':c['freeze_date_utc'],
   'training_cutoff_event_local_date':cutoff,'prospective_start_event_local_date':c['prospective_start_event_local_date'],
   'threshold_grid_degf':c['freeze_policy']['threshold_grid_degf'],'residual_clip_degf':c['freeze_policy']['residual_clip_degf'],
   'missingness_policy':c['freeze_policy']['missingness'],'hyperparameter_policy':c['freeze_policy']['hyperparameters'],'coefficient_refit_policy':c['freeze_policy']['coefficient_refit'],
   'market_data_used':False,'source_sha256':{k:v['sha256'] for k,v in c['source_contract'].items()},'stations':stations
 }
 model_path=resolve(c['outputs']['frozen_model']); compact_dump(model_path,frozen)
 schema_path=resolve(c['outputs']['input_schema']); input_schema={'schema_version':1,'schema_id':'full_history_c1_b_shadow_v1_model_space_input','forbidden_column_substrings':['label','outcome','settlement','market','price','payout','result'],'required_identity_columns':['station','event_local_date','decision_time_utc'],'required_operator_columns':['max_temp_so_far_f','consensus_remaining_max_f'],'ordered_model_feature_columns':next(iter(stations.values()))['B']['feature_names'],'station_timezones':{s:v['timezone'] for s,v in stations.items()},'missing_numeric_encoding':'blank or nonfinite -> frozen training median','prospective_start_event_local_date':c['prospective_start_event_local_date']}; compact_dump(schema_path,input_schema)
 scorer_hash=sha(SHADOW_SCORER); evaluator_hash=sha(SHADOW_EVALUATOR); model_hash=sha(model_path); schema_hash=sha(schema_path)
 genesis={'sequence':0,'entry_type':'FREEZE','previous_hash':None,'freeze_date_utc':c['freeze_date_utc'],'prospective_start_event_local_date':c['prospective_start_event_local_date'],'model_sha256':model_hash,'input_schema_sha256':schema_hash,'shadow_scorer_sha256':scorer_hash,'shadow_evaluator_sha256':evaluator_hash,'fit_performed':True,'model_modified_after_freeze':False}; genesis['entry_hash']=hash_value(genesis)
 ledger_path=resolve(c['outputs']['ledger']); ledger_path.parent.mkdir(parents=True,exist_ok=True)
 if ledger_path.exists():
  lines=[json.loads(x) for x in ledger_path.read_text(encoding='utf-8').splitlines() if x.strip()]
  if not lines or lines[0]!=genesis:raise RuntimeError('shadow ledger genesis differs from current freeze')
 else:ledger_path.write_bytes(canonical(genesis))
 manifest={'schema_version':1,'freeze_id':'full_history_c1_b_shadow_v1','verdict':'PASS','config_sha256':sha(config_path),'predeclaration_sha256':sha(PREDECLARATION),'freezer_sha256':sha(Path(__file__)),'shadow_scorer_sha256':scorer_hash,'shadow_evaluator_sha256':evaluator_hash,'market_data_used':False,'output':{'path':model_path.as_posix(),'bytes':model_path.stat().st_size,'sha256':model_hash},'input_schema':{'path':schema_path.as_posix(),'bytes':schema_path.stat().st_size,'sha256':schema_hash},'ledger_genesis_entry_hash':genesis['entry_hash'],'station_count':len(stations),'prospective_start_event_local_date':c['prospective_start_event_local_date']}
 compact_dump(resolve(c['outputs']['freeze_manifest']),manifest); return manifest

if __name__=='__main__': print(json.dumps(freeze(),indent=2,sort_keys=True))
