"""Frozen A/B/C feature-family scorer on the full-history C1 parent arm.

Preflight performs no fitting. Scoring is deliberately a separate explicit mode.
"""
from __future__ import annotations
import argparse,csv,gzip,hashlib,importlib.util,io,json,math,os
from collections import Counter,defaultdict
from pathlib import Path
from typing import Any
import numpy as np

ROOT=Path(__file__).resolve().parents[2]
CFG=ROOT/"reports/research/full_history_feature_mechanisms_v1/config.json"
BASE_SCRIPT=ROOT/"scripts/research/evaluate_full_history_c1_baseline_v1.py"
V5_SCRIPT=ROOT/"scripts/research/train_intraday_probability_model_v5_operator_residual.py"

class FamilyScoreError(RuntimeError): pass
def sha(p:Path)->str:
 h=hashlib.sha256()
 with p.open('rb') as f:
  for b in iter(lambda:f.read(1<<20),b''):h.update(b)
 return h.hexdigest()
def verify(p:Path,spec:dict[str,Any]):
 if not p.is_file() or p.stat().st_size!=int(spec['bytes']) or sha(p)!=spec['sha256']: raise FamilyScoreError(f'frozen identity mismatch: {p}')
def load_module(path:Path,name:str):
 s=importlib.util.spec_from_file_location(name,path); m=importlib.util.module_from_spec(s); assert s.loader; s.loader.exec_module(m); return m
def resolve(p:str)->Path:
 q=Path(p); return q if q.is_absolute() else (ROOT/q).resolve()

def load_config(path:Path=CFG):
 c=json.loads(path.read_text());
 if c.get('status')!='PREDECLARED_NO_CANDIDATE_SCORING': raise FamilyScoreError('config not frozen predeclaration')
 if c.get('scorer_sha256')!=sha(Path(__file__)): raise FamilyScoreError('frozen scorer identity mismatch')
 bcp=resolve(c['parent']['baseline_config_path'])
 if sha(bcp)!=c['parent']['baseline_config_sha256']: raise FamilyScoreError('frozen baseline config changed')
 bc=json.loads(bcp.read_text())
 if bc['stage1']['panel_manifest_sha256']!=c['stage1']['panel_manifest_sha256'] or int(bc['stage1']['panel_manifest_bytes'])!=int(c['stage1']['panel_manifest_bytes']): raise FamilyScoreError('Stage1 binding differs from frozen parent')
 if c['model']['ridge_alphas']!=bc['model']['ridge_alphas'] or c['model']['threshold_grid_degf']!=bc['model']['threshold_grid_degf'] or c['model']['scale_grid_degf']!=bc['model']['scale_grid_degf']: raise FamilyScoreError('model grids differ from frozen parent')
 return c
def load_parent(c):
 p=c['parent']; out={}
 for n,s in p['artifacts'].items():
  q=resolve(s['path']); verify(q,s); out[n]=q
 if json.loads(out['audit'].read_text()).get('verdict')!='PASS': raise FamilyScoreError('parent independent audit not PASS')
 return out

def sidecar_contract(c,family):
 spec=c['families'][family]; mp=resolve(spec['manifest_path'])
 if not mp.is_file(): raise FamilyScoreError(f'missing sidecar manifest: {mp}')
 m=json.loads(mp.read_text())
 if m.get('verdict')!='PASS' or m.get('family')!=family: raise FamilyScoreError('sidecar manifest family/verdict mismatch')
 if m.get('model_scoring_performed') is not False or m.get('market_or_outcome_data_read') is not False or m.get('labels_or_outcomes_read') is not False: raise FamilyScoreError('sidecar manifest safety contract mismatch')
 if m.get('stage1_panel_manifest',{}).get('sha256')!=c['stage1']['panel_manifest_sha256']: raise FamilyScoreError('sidecar Stage1 binding mismatch')
 if m.get('materializer_sha256')!=c['sidecar_materializer_sha256']: raise FamilyScoreError('sidecar materializer identity mismatch')
 if list(m.get('key_columns',[]))!=['station','event_local_date','decision_time_utc']: raise FamilyScoreError('sidecar key contract mismatch')
 declared=list(spec['feature_columns'])
 if not 3<=len(declared)<=6 or len(declared)!=len(set(declared)): raise FamilyScoreError('sidecar feature vector must contain 3-6 unique predeclared fields')
 if list(m.get('feature_columns',[]))!=declared: raise FamilyScoreError('sidecar feature vector mismatch')
 o=m.get('output',{})
 expected_fields=['station','event_local_date','decision_time_utc',*declared,'forecast_source_sha256','observation_source_sha256','stage1_panel_manifest_sha256','missing_reason']
 if list(o.get('fields',[]))!=expected_fields: raise FamilyScoreError('sidecar artifact field contract mismatch')
 if int(o.get('rows',-1))!=int(m.get('physical_decision_keys',-2)): raise FamilyScoreError('sidecar physical row-count parity mismatch')
 dp=resolve(o['path']); verify(dp,o)
 forbidden=('market','price','payout','outcome')
 if any(any(x in z.lower() for x in forbidden) for z in declared): raise FamilyScoreError('market-like feature prohibited')
 return m,dp,declared

def load_sidecar(path,features):
 opener=gzip.open if path.suffix=='.gz' else open; rows={}; coverage=Counter()
 with opener(path,'rt',encoding='utf-8',newline='') as f:
  r=csv.DictReader(f); required={'station','event_local_date','decision_time_utc',*features}
  if not required.issubset(r.fieldnames or []): raise FamilyScoreError('sidecar schema missing required columns')
  if any(any(x in z.lower() for x in ('market','price','payout','outcome')) for z in (r.fieldnames or [])): raise FamilyScoreError('market-like sidecar column prohibited')
  for x in r:
   k=(x['station'],x['event_local_date'],x['decision_time_utc'])
   if k in rows: raise FamilyScoreError(f'duplicate sidecar key {k}')
   vals=[]
   for z in features:
    try:v=float(x[z]) if x[z].strip() else float('nan')
    except ValueError:v=float('nan')
    vals.append(v if math.isfinite(v) else float('nan'))
   rows[k]=vals; coverage['rows']+=1
 return rows,dict(coverage)

def append_family(rows,side,features):
 out=[]; present=0
 for r in rows:
  k=(r['station'],r['date'],r['time'])
  if k not in side: raise FamilyScoreError(f'missing sidecar key {k}')
  x=dict(r); vals=side[k]; present+=int(any(math.isfinite(v) for v in vals)); x['features']=list(r['features'])+vals; out.append(x)
 return out,present

def parent_predictions(path):
 with gzip.open(path,'rt',encoding='utf-8',newline='') as f: rows=list(csv.DictReader(f))
 d={}
 for r in rows:
  k=(r['station'],int(r['fold_id']),r['event_local_date'],r['decision_time_utc'])
  if k in d: raise FamilyScoreError('duplicate parent prediction key')
  d[k]=r
 return d

def prepare(c,family):
 parent=load_parent(c); base=load_module(BASE_SCRIPT,'frozen_c1_parent'); bc=base.load_config(resolve(c['parent']['baseline_config_path']))
 if sha(BASE_SCRIPT)!=c['parent']['baseline_evaluator_sha256']: raise FamilyScoreError('baseline evaluator changed')
 accepted_keys,_=base.accepted_contract(bc); by_station,eligibility=base.load_stage1(bc,accepted_keys)
 folds=json.loads(parent['folds'].read_text()); pp=parent_predictions(parent['predictions']); manifest,sp,features=sidecar_contract(c,family); side,_=load_sidecar(sp,features)
 if len(side)!=int(manifest['physical_decision_keys']): raise FamilyScoreError('sidecar unique key count differs from physical key contract')
 counts=[]; test_keys=set()
 for f in folds:
  station=f['station']; rows=by_station[station]; cal=base.rows_for_dates(rows,f['calibration_dates']); test=base.rows_for_dates(rows,f['test_dates']); full=[r for r in rows if r['date']<min(f['calibration_dates'])]
  expected={'full_training_rows':len(full),'full_training_dates':len({r['date'] for r in full}),'calibration_rows':len(cal),'test_rows':len(test)}
  for n,v in expected.items():
   if int(f[n])!=v: raise FamilyScoreError(f'parent fold count drift {station} fold {f["fold_id"]} {n}')
  fk={(station,int(f['fold_id']),r['date'],r['time']) for r in test}; test_keys|=fk
  if any(len(r['features'])!=int(c['model']['parent_feature_count']) for r in full+cal+test): raise FamilyScoreError('parent C1 feature width changed')
  cov={}
  for part,rr in (('full',full),('calibration',cal),('test',test)):
   keys=[(station,r['date'],r['time']) for r in rr]
   missing=[k for k in keys if k not in side]
   if missing: raise FamilyScoreError(f'missing sidecar keys in {part}: {missing[:3]}')
   vals=[side[k] for k in keys]
   cov[f'sidecar_{part}_rows_any_finite']=sum(any(math.isfinite(v) for v in x) for x in vals)
   cov[f'sidecar_{part}_finite_by_feature']={z:sum(math.isfinite(x[i]) for x in vals) for i,z in enumerate(features)}
  counts.append({'station':station,'fold_id':int(f['fold_id']),**expected,**cov})
 if test_keys!=set(pp): raise FamilyScoreError('test keys differ from frozen parent predictions')
 return base,bc,parent,folds,pp,by_station,side,eligibility,counts,manifest,features

def preflight(config_path,family):
 c=load_config(config_path); *_,eligibility,counts,manifest,features=prepare(c,family)
 result={'schema_version':1,'status':'PREFLIGHT_ONLY_NO_MODEL_FIT','family':family,'scoring_performed':False,'parent_commit':c['parent']['commit'],'config_sha256':sha(config_path),'scorer_sha256':sha(Path(__file__)),'parent_test_rows':sum(x['test_rows'] for x in counts),'fold_count':len(counts),'fold_counts':counts,'stage1_eligibility':eligibility,'feature_columns':features,'sidecar_manifest_sha256':sha(resolve(c['families'][family]['manifest_path'])),'sidecar_manifest_id':manifest.get('sidecar_id')}
 path=resolve(c['outputs']['preflight_root'])/(family+'.json'); path.parent.mkdir(parents=True,exist_ok=True); path.write_text(json.dumps(result,sort_keys=True,separators=(',',':'))+'\n',encoding='utf-8')
 return result

def station_date(rows,field):
 g=defaultdict(lambda:defaultdict(list))
 for r in rows:g[r['station']][r['event_local_date']].append(float(r[field]))
 return {s:{d:float(np.mean(v)) for d,v in ds.items()} for s,ds in g.items()}
def equal_station_date(rows,field):
 g=station_date(rows,field); return float(np.mean([np.mean(list(ds.values())) for ds in g.values()]))
def bootstrap(rows,field,seed,n,confidence=.95):
 g=station_date(rows,field); a=[np.asarray(list(g[s].values())) for s in sorted(g)]; rng=np.random.default_rng(seed); z=np.empty(n)
 for i in range(n):z[i]=np.mean([np.mean(x[rng.integers(0,len(x),len(x))]) for x in a])
 alpha=1.0-float(confidence); return [float(v) for v in np.quantile(z,[alpha/2,1-alpha/2])]
def station_bootstrap(rows,field,station,seed,n):
 ds=station_date([r for r in rows if r['station']==station],field)[station]; a=np.asarray(list(ds.values())); rng=np.random.default_rng(seed+int(hashlib.sha256(station.encode()).hexdigest()[:8],16)); idx=rng.integers(0,len(a),size=(n,len(a))); return [float(v) for v in np.quantile(np.mean(a[idx],axis=1),[.025,.975])]
def write_gzip(path,rows):
 fields=list(rows[0]); tmp=path.with_name(path.name+'.tmp')
 with tmp.open('wb') as raw:
  with gzip.GzipFile(filename='',fileobj=raw,mode='wb',mtime=0) as gz:
   with io.TextIOWrapper(gz,encoding='utf-8',newline='') as text:
    w=csv.DictWriter(text,fieldnames=fields,lineterminator='\n'); w.writeheader(); w.writerows(rows)
 os.replace(tmp,path)

def score(config_path,family):
 c=load_config(config_path); base,bc,parent,folds,pp,by_station,side,_,counts,_,features=prepare(c,family); v5=base.V5
 g0,g1,gs=map(float,c['model']['threshold_grid_degf']); grid=np.arange(g0,g1+gs/2,gs); s0,s1,ss=map(float,c['model']['scale_grid_degf']); scales=np.arange(s0,s1+ss/2,ss); alphas=list(map(float,c['model']['ridge_alphas'])); output=[]; fout=[]
 for f in folds:
  station=f['station']; rows=by_station[station]; full=[r for r in rows if r['date']<min(f['calibration_dates'])]; cal=base.rows_for_dates(rows,f['calibration_dates']); test=base.rows_for_dates(rows,f['test_dates']); full,_=append_family(full,side,features); cal,_=append_family(cal,side,features); test,_=append_family(test,side,features)
  model,scale,cscore=v5.choose_candidate(v5.arrays(full),v5.arrays(cal),grid,scales,alphas); ta=v5.arrays(test); loc=v5.candidate_location(ta,v5.predict_ridge(ta['features'],model)); prob=v5.logistic(loc,grid,scale); target=v5.target_survival(ta['labels'],grid); crps=v5.crps_rows(target,prob)
  for i,r in enumerate(test):
   p=pp[(station,int(f['fold_id']),r['date'],r['time'])]; label=float(r['label']); output.append({'station':station,'fold_id':int(f['fold_id']),'event_local_date':r['date'],'decision_time_utc':r['time'],'local_time':p['local_time'],'label_max_temp_f':label,'parent_location_f':float(p['full_location_f']),'candidate_location_f':float(loc[i]),'parent_scale_f':float(p['full_scale_f']),'candidate_scale_f':scale,'parent_crps_degf':float(p['full_crps_degf']),'candidate_crps_degf':float(crps[i]),'candidate_minus_parent_crps_degf':float(crps[i])-float(p['full_crps_degf']),'parent_abs_error_degf':abs(float(p['full_location_f'])-label),'candidate_abs_error_degf':abs(float(loc[i])-label),'parent_survival_bias':float(p['full_survival_bias']),'candidate_survival_bias':float(np.mean(prob[i]-target[i]))})
  fout.append({'station':station,'fold_id':int(f['fold_id']),'full_training_rows':len(full),'calibration_rows':len(cal),'test_rows':len(test),'candidate_alpha':float(model['alpha']),'candidate_scale_f':scale,'candidate_calibration_crps_degf':cscore})
 diff='candidate_minus_parent_crps_degf'; seed=int(c['evaluation']['bootstrap_seed']); nboot=int(c['evaluation']['bootstrap_resamples']); primary=equal_station_date(output,diff); ci95=bootstrap(output,diff,seed,nboot); familywise=bootstrap(output,diff,seed,nboot,float(c['evaluation']['familywise_diagnostic_ci_level'])); metrics={'decisions':len(output),'parent_equal_station_mean_date_crps_degf':equal_station_date(output,'parent_crps_degf'),'candidate_equal_station_mean_date_crps_degf':equal_station_date(output,'candidate_crps_degf'),'candidate_minus_parent_equal_station_mean_date_crps_degf':primary,'station_stratified_date_bootstrap_95pct_ci':ci95,'familywise_diagnostic_bootstrap_ci':familywise,'familywise_diagnostic_ci_level':c['evaluation']['familywise_diagnostic_ci_level'],'coverage':counts,'stations':{},'by_local_time':{}}
 for st in sorted({r['station'] for r in output}):
  z=[r for r in output if r['station']==st]; metrics['stations'][st]={'decisions':len(z),'station_date_mean_crps_difference_degf':equal_station_date(z,diff),'date_bootstrap_95pct_ci':station_bootstrap(output,diff,st,seed,nboot),'mae_parent_degf':float(np.mean([r['parent_abs_error_degf'] for r in z])),'mae_candidate_degf':float(np.mean([r['candidate_abs_error_degf'] for r in z])),'mean_survival_bias_parent':float(np.mean([r['parent_survival_bias'] for r in z])),'mean_survival_bias_candidate':float(np.mean([r['candidate_survival_bias'] for r in z]))}
 for lt in sorted({r['local_time'] for r in output}):
  z=[r for r in output if r['local_time']==lt]; metrics['by_local_time'][lt]={'decisions':len(z),'mean_candidate_minus_parent_crps_degf':float(np.mean([r[diff] for r in z])),'mean_candidate_minus_parent_abs_error_degf':float(np.mean([r['candidate_abs_error_degf']-r['parent_abs_error_degf'] for r in z]))}
 gate=c['evaluation']['advance_gate']; station_improvements=sum(v['station_date_mean_crps_difference_degf']<0 for v in metrics['stations'].values()); no_clear_degrade=all(v['date_bootstrap_95pct_ci'][0]<=0 for v in metrics['stations'].values()); passes=primary<=float(gate['practical_difference_at_or_below_degf']) and ci95[1]<0 and station_improvements>=int(gate['minimum_station_point_improvements']) and no_clear_degrade; metrics['advance_gate']={'station_point_improvements':station_improvements,'no_station_95pct_ci_entirely_above_zero':no_clear_degrade,'practical_difference_pass':primary<=float(gate['practical_difference_at_or_below_degf']),'pooled_95pct_ci_pass':ci95[1]<0,'all_pass':passes}; metrics['verdict']='ADVANCE_FRESH_CONFIRMATION_ONLY' if passes else 'NO_ADVANCE'
 out=resolve(c['outputs']['root'])/family; out.mkdir(parents=True,exist_ok=True); pred=out/'predictions.csv.gz'; folds_path=out/'folds.json'; metrics_path=out/'metrics.json'
 write_gzip(pred,output); folds_path.write_text(json.dumps(fout,sort_keys=True,separators=(',',':'))+'\n'); metrics_path.write_text(json.dumps(metrics,sort_keys=True,separators=(',',':'))+'\n')
 side_manifest=resolve(c['families'][family]['manifest_path']); manifest={'schema_version':1,'experiment_id':c['experiment_id'],'family':family,'status':'SCORED_FROZEN_COMPARISON','verdict':metrics['verdict'],'config_sha256':sha(config_path),'scorer_sha256':sha(Path(__file__)),'sidecar_manifest_sha256':sha(side_manifest),'parent_commit':c['parent']['commit'],'parent_artifact_sha256':{k:v['sha256'] for k,v in c['parent']['artifacts'].items()},'market_prices_or_payouts_used':False,'artifacts':{'predictions':{'path':pred.as_posix(),'rows':len(output),'bytes':pred.stat().st_size,'sha256':sha(pred)},'folds':{'path':folds_path.as_posix(),'bytes':folds_path.stat().st_size,'sha256':sha(folds_path)},'metrics':{'path':metrics_path.as_posix(),'bytes':metrics_path.stat().st_size,'sha256':sha(metrics_path)}}}; (out/'manifest.json').write_text(json.dumps(manifest,sort_keys=True,separators=(',',':'))+'\n'); return metrics

def main():
 ap=argparse.ArgumentParser();ap.add_argument('--config',type=Path,default=CFG);ap.add_argument('--family',choices=['A','B','C'],required=True);ap.add_argument('--preflight-only',action='store_true');a=ap.parse_args()
 if a.preflight_only: print(json.dumps(preflight(a.config,a.family),sort_keys=True,indent=2)); return 0
 score(a.config,a.family); return 0
if __name__=='__main__':raise SystemExit(main())
