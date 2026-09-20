"""Outcome-only evaluator for immutable prospective C1 vs B shadow batches."""
from __future__ import annotations
import argparse,csv,gzip,hashlib,json,math
from collections import defaultdict
from datetime import date
from pathlib import Path
import numpy as np

ROOT=Path(__file__).resolve().parents[2]; CFG=ROOT/'reports/research/full_history_c1_b_shadow_v1/config.json'
def sha(p:Path)->str:
 h=hashlib.sha256()
 with p.open('rb') as f:
  for b in iter(lambda:f.read(1<<20),b''):h.update(b)
 return h.hexdigest()
def resolve(p): q=Path(p); return q if q.is_absolute() else ROOT/q
def canonical(value)->bytes:return (json.dumps(value,sort_keys=True,separators=(',',':'))+'\n').encode('utf-8')
def entry_hash(value):
 x=dict(value); x.pop('entry_hash',None); return hashlib.sha256(canonical(x)).hexdigest()
def load_ledger(c,fm):
 p=resolve(c['outputs']['ledger']); rows=[json.loads(x) for x in p.read_text(encoding='utf-8').splitlines() if x.strip()]
 if not rows or rows[0].get('entry_hash')!=fm.get('ledger_genesis_entry_hash'):raise RuntimeError('invalid shadow ledger genesis')
 prev=None
 for i,r in enumerate(rows):
  if int(r.get('sequence',-1))!=i or r.get('previous_hash')!=prev or r.get('entry_hash')!=entry_hash(r):raise RuntimeError('shadow ledger chain failure')
  prev=r['entry_hash']
 return rows
def dec(s): return [float(x) for x in s.split('|')]
def crps(prob,label,grid): return float(np.sum((np.asarray(prob)-(label>=grid).astype(float))**2))
def station_date(rows,field):
 g=defaultdict(lambda:defaultdict(list))
 for r in rows:g[r['station']][r['event_local_date']].append(float(r[field]))
 return {s:{d:float(np.mean(v)) for d,v in ds.items()} for s,ds in g.items()}
def equal_station_date(rows,field):
 g=station_date(rows,field); return float(np.mean([np.mean(list(ds.values())) for ds in g.values()]))
def bootstrap(rows,field,seed,n,station=None):
 g=station_date([r for r in rows if station is None or r['station']==station],field); rng=np.random.default_rng(seed+(0 if station is None else int(hashlib.sha256(station.encode()).hexdigest()[:8],16))); arr=[np.asarray(list(g[s].values())) for s in sorted(g)]; z=np.empty(n)
 for i in range(n):z[i]=np.mean([np.mean(a[rng.integers(0,len(a),len(a))]) for a in arr])
 return [float(x) for x in np.quantile(z,[.025,.975])]
def load_predictions(c,fm):
 rows=[]; seen=set()
 ledger=load_ledger(c,fm)
 for e in ledger[1:]:
  if e.get('entry_type')!='SHADOW_RUN' or e.get('fit_performed') is not False or e.get('model_modified') is not False:raise RuntimeError('invalid shadow-run ledger entry')
  mp=Path(e['batch_manifest_path']);
  if not mp.is_file() or sha(mp)!=e['batch_manifest_sha256']:raise RuntimeError('shadow batch manifest drift')
  bm=json.loads(mp.read_text()); p=Path(bm['predictions']['path'])
  if not p.is_file() or sha(p)!=e['predictions_sha256'] or sha(p)!=bm['predictions']['sha256']:raise RuntimeError('shadow prediction drift')
  with gzip.open(p,'rt',encoding='utf-8',newline='') as f:
   for r in csv.DictReader(f):
    k=(r['station'],r['event_local_date'],r['decision_time_utc'])
    if k in seen:raise RuntimeError(f'duplicate prediction key across batches {k}')
    seen.add(k); rows.append(r)
 return rows
def load_labels(path:Path):
 opener=gzip.open if path.suffix=='.gz' else open; out={}
 with opener(path,'rt',encoding='utf-8',newline='') as f:
  rd=csv.DictReader(f)
  if set(rd.fieldnames or [])!={'station','event_local_date','label_max_temp_f'}:raise RuntimeError('labels must be exactly station,event_local_date,label_max_temp_f')
  for r in rd:
   k=(r['station'],r['event_local_date']); v=float(r['label_max_temp_f'])
   if k in out and out[k]!=v:raise RuntimeError(f'conflicting label {k}')
   out[k]=v
 return out
def evaluate(labels_path:Path,config_path:Path=CFG):
 c=json.loads(config_path.read_text()); fm=json.loads(resolve(c['outputs']['freeze_manifest']).read_text());
 if fm.get('shadow_evaluator_sha256')!=sha(Path(__file__)) or fm.get('config_sha256')!=sha(config_path):raise RuntimeError('frozen shadow evaluator identity mismatch')
 frozen_path=resolve(c['outputs']['frozen_model']);
 if frozen_path.stat().st_size!=int(fm['output']['bytes']) or sha(frozen_path)!=fm['output']['sha256']:raise RuntimeError('frozen shadow model identity mismatch')
 frozen=json.loads(frozen_path.read_text()); rows=load_predictions(c,fm); labels=load_labels(labels_path); stations=sorted(frozen['stations']); start=frozen['prospective_start_event_local_date']; target=int(c['prospective_confirmation']['target_complete_calendar_dates']); max_elapsed=int(c['prospective_confirmation']['maximum_elapsed_calendar_dates'])
 by_date=defaultdict(set)
 for r in rows:
  if r['event_local_date']>=start and (r['station'],r['event_local_date']) in labels:by_date[r['event_local_date']].add(r['station'])
 complete=[d for d in sorted(by_date) if by_date[d]==set(stations)]
 elapsed=0
 if rows:
  latest=max(r['event_local_date'] for r in rows); elapsed=(date.fromisoformat(latest)-date.fromisoformat(start)).days+1
 if len(complete)<target:
  return {'schema_version':1,'status':'INSUFFICIENT_COVERAGE' if elapsed>=max_elapsed else 'ACCUMULATING','complete_all_station_dates':len(complete),'target_complete_dates':target,'elapsed_calendar_dates':elapsed,'maximum_elapsed_calendar_dates':max_elapsed}
 chosen=set(complete[:target]); grid_rule=frozen['threshold_grid_degf']; grid=np.arange(grid_rule[0],grid_rule[1]+grid_rule[2]/2,grid_rule[2]); scored=[]
 for r in rows:
  if r['event_local_date'] not in chosen:continue
  label=labels[(r['station'],r['event_local_date'])]; pc=crps(dec(r['parent_survival']),label,grid); bc=crps(dec(r['b_survival']),label,grid); pe=abs(float(r['parent_location_f'])-label); be=abs(float(r['b_location_f'])-label)
  scored.append({'station':r['station'],'event_local_date':r['event_local_date'],'parent_crps':pc,'b_crps':bc,'delta_crps':bc-pc,'parent_abs_error':pe,'b_abs_error':be})
 rule=c['prospective_confirmation']; seed=int(rule['bootstrap_seed']); n=int(rule['bootstrap_resamples']); primary=equal_station_date(scored,'delta_crps'); ci=bootstrap(scored,'delta_crps',seed,n); station_metrics={}; station_pass=True
 for st in stations:
  z=[r for r in scored if r['station']==st]; point=equal_station_date(z,'delta_crps'); sci=bootstrap(z,'delta_crps',seed,n,st); ok=point<=float(rule['station_guardrail']['maximum_point_crps_degradation_degf']) and sci[0]<=0; station_metrics[st]={'delta_crps':point,'bootstrap_95pct_ci':sci,'pass':ok}; station_pass&=ok
 pae=np.asarray([r['parent_abs_error'] for r in scored]); bae=np.asarray([r['b_abs_error'] for r in scored]); pcr=np.asarray([r['parent_crps'] for r in scored]); bcr=np.asarray([r['b_crps'] for r in scored]); tail={'p95_abs_error_degradation_degf':float(np.quantile(bae,.95)-np.quantile(pae,.95)),'ge5f_error_rate_degradation':float(np.mean(bae>=5)-np.mean(pae>=5)),'p99_crps_degradation_degf':float(np.quantile(bcr,.99)-np.quantile(pcr,.99))}; tr=rule['tail_guardrail']; tail_pass=tail['p95_abs_error_degradation_degf']<=float(tr['maximum_p95_absolute_error_degradation_degf']) and tail['ge5f_error_rate_degradation']<=float(tr['maximum_ge5f_error_rate_degradation']) and tail['p99_crps_degradation_degf']<=float(tr['maximum_p99_crps_degradation_degf']); overall_pass=primary<0 and ci[1]<0; passed=overall_pass and station_pass and tail_pass
 return {'schema_version':1,'status':'CONFIRMED' if passed else 'NOT_CONFIRMED','selected_complete_dates':complete[:target],'decision_count':len(scored),'primary_candidate_minus_parent_crps':primary,'bootstrap_95pct_ci':ci,'overall_pass':overall_pass,'station_guardrail_pass':station_pass,'tail_guardrail_pass':tail_pass,'stations':station_metrics,'tails':tail,'verdict':'PROMOTE_B_ELIGIBLE' if passed else 'KEEP_BASELINE'}
def main():
 ap=argparse.ArgumentParser(); ap.add_argument('--labels',type=Path,required=True); ap.add_argument('--output',type=Path); a=ap.parse_args(); r=evaluate(a.labels); print(json.dumps(r,indent=2,sort_keys=True));
 if a.output:a.output.parent.mkdir(parents=True,exist_ok=True); a.output.write_text(json.dumps(r,sort_keys=True,separators=(',',':'))+'\n')
 return 0
if __name__=='__main__':raise SystemExit(main())
