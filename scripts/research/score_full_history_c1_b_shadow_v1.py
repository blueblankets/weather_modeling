"""Pure no-fit prospective scorer for frozen full-history C1 and C1+B."""
from __future__ import annotations
import argparse,csv,gzip,hashlib,io,json,math,os
from pathlib import Path
import numpy as np

ROOT=Path(__file__).resolve().parents[2]
CFG=ROOT/'reports/research/full_history_c1_b_shadow_v1/config.json'
FORBIDDEN=('label','outcome','settlement','market','price','payout','result')

def sha(p:Path)->str:
 h=hashlib.sha256()
 with p.open('rb') as f:
  for b in iter(lambda:f.read(1<<20),b''):h.update(b)
 return h.hexdigest()
def resolve(p:str)->Path:
 q=Path(p); return q if q.is_absolute() else ROOT/q
def canonical(value)->bytes:return (json.dumps(value,sort_keys=True,separators=(',',':'))+'\n').encode('utf-8')
def entry_hash(value):
 x=dict(value); x.pop('entry_hash',None); return hashlib.sha256(canonical(x)).hexdigest()
def load_ledger(c,freeze_manifest):
 p=resolve(c['outputs']['ledger'])
 if not p.is_file():raise RuntimeError('missing shadow ledger')
 rows=[json.loads(x) for x in p.read_text(encoding='utf-8').splitlines() if x.strip()]
 if not rows or rows[0].get('entry_type')!='FREEZE' or rows[0].get('entry_hash')!=freeze_manifest.get('ledger_genesis_entry_hash'):raise RuntimeError('invalid shadow ledger genesis')
 previous=None
 for i,r in enumerate(rows):
  if int(r.get('sequence',-1))!=i or r.get('previous_hash')!=previous or r.get('entry_hash')!=entry_hash(r):raise RuntimeError('shadow ledger hash-chain failure')
  previous=r['entry_hash']
 return p,rows
def append_ledger(c,freeze_manifest,payload):
 p,rows=load_ledger(c,freeze_manifest); x={'sequence':len(rows),'previous_hash':rows[-1]['entry_hash'],**payload}; x['entry_hash']=entry_hash(x)
 with p.open('ab') as h:h.write(canonical(x))
 return x
def load_freeze(config_path:Path=CFG):
 c=json.loads(config_path.read_text()); mp=resolve(c['outputs']['freeze_manifest']); fp=resolve(c['outputs']['frozen_model']); m=json.loads(mp.read_text())
 schema=resolve(c['outputs']['input_schema'])
 if m.get('verdict')!='PASS' or m.get('config_sha256')!=sha(config_path) or m.get('shadow_scorer_sha256')!=sha(Path(__file__)) or fp.stat().st_size!=int(m['output']['bytes']) or sha(fp)!=m['output']['sha256'] or schema.stat().st_size!=int(m['input_schema']['bytes']) or sha(schema)!=m['input_schema']['sha256']:raise RuntimeError('frozen shadow model/scorer/schema identity mismatch')
 f=json.loads(fp.read_text());
 if f.get('status')!='FROZEN_NO_REFIT' or f.get('market_data_used') is not False:raise RuntimeError('shadow model is not frozen')
 return c,m,f
def num(r,name,allow_missing=False):
 t=r.get(name,'').strip()
 if not t and allow_missing:return float('nan')
 try:v=float(t)
 except ValueError:raise RuntimeError(f'invalid numeric field {name}')
 if not math.isfinite(v) and not allow_missing:raise RuntimeError(f'nonfinite required field {name}')
 return v
def predict(features:list[float],base:float,maximum:float,arm:dict,clip:float):
 m=arm['ridge_model']; x=np.asarray(features,dtype=float); med=np.asarray(m['medians']); mean=np.asarray(m['means']); scale=np.asarray(m['scales']); coef=np.asarray(m['coefficients'])
 if len(x)!=len(coef):raise RuntimeError('feature width differs from frozen coefficients')
 filled=np.where(np.isfinite(x),x,med); z=(filled-mean)/scale; correction=float(m['intercept'])+float(z@coef); correction=float(np.clip(correction,-clip,clip)); loc=max(maximum,base+correction); return correction,loc
def survival(loc:float,grid:np.ndarray,scale:float):
 return 1.0/(1.0+np.exp(-np.clip((loc-grid)/float(scale),-40,40)))
def enc(a): return '|'.join(f'{float(x):.10f}' for x in a)
def write_gzip(path:Path,rows:list[dict]):
 tmp=path.with_name(path.name+'.tmp'); path.parent.mkdir(parents=True,exist_ok=True)
 with tmp.open('wb') as raw:
  with gzip.GzipFile(filename='',fileobj=raw,mode='wb',mtime=0) as gz:
   with io.TextIOWrapper(gz,encoding='utf-8',newline='') as txt:
    w=csv.DictWriter(txt,fieldnames=list(rows[0]),lineterminator='\n'); w.writeheader(); w.writerows(rows)
 os.replace(tmp,path)
def score(input_path:Path,config_path:Path=CFG,output_dir:Path|None=None,register_ledger:bool=True):
 c,manifest,frozen=load_freeze(config_path); opener=gzip.open if input_path.suffix=='.gz' else open
 with opener(input_path,'rt',encoding='utf-8',newline='') as h:
  rd=csv.DictReader(h); cols=rd.fieldnames or []
  if any(any(x in z.lower() for x in FORBIDDEN) for z in cols):raise RuntimeError('prediction input contains forbidden label/market/outcome-like column')
  rows=list(rd)
 if not rows:raise RuntimeError('empty shadow input')
 first_station=next(iter(frozen['stations'])); all_features=frozen['stations'][first_station]['B']['feature_names']; required={'station','event_local_date','decision_time_utc','max_temp_so_far_f','consensus_remaining_max_f',*all_features}
 if not required.issubset(cols):raise RuntimeError('shadow input missing required model-space columns')
 grid_rule=frozen['threshold_grid_degf']; grid=np.arange(grid_rule[0],grid_rule[1]+grid_rule[2]/2,grid_rule[2],dtype=float); clip=float(frozen['residual_clip_degf']); out=[]; seen=set()
 for r in rows:
  st=r['station']; date=r['event_local_date']; key=(st,date,r['decision_time_utc'])
  if key in seen:raise RuntimeError(f'duplicate shadow decision key {key}')
  seen.add(key)
  if st not in frozen['stations']:raise RuntimeError(f'unknown station {st}')
  if date<frozen['prospective_start_event_local_date']:raise RuntimeError(f'pre-freeze shadow date prohibited: {date}')
  s=frozen['stations'][st]; maximum=num(r,'max_temp_so_far_f'); consensus=num(r,'consensus_remaining_max_f'); base=max(maximum,consensus)
  bx=[num(r,n,True) for n in s['baseline']['feature_names']]; fx=[num(r,n,True) for n in s['B']['feature_names']]
  pc,pl=predict(bx,base,maximum,s['baseline'],clip); bc,bl=predict(fx,base,maximum,s['B'],clip); pp=survival(pl,grid,s['baseline']['scale_f']); bp=survival(bl,grid,s['B']['scale_f'])
  out.append({'station':st,'event_local_date':date,'decision_time_utc':r['decision_time_utc'],'operator_base_location_f':f'{base:.10f}','max_temp_so_far_f':f'{maximum:.10f}','parent_residual_correction_f':f'{pc:.10f}','b_residual_correction_f':f'{bc:.10f}','parent_location_f':f'{pl:.10f}','b_location_f':f'{bl:.10f}','parent_scale_f':f"{s['baseline']['scale_f']:.10f}",'b_scale_f':f"{s['B']['scale_f']:.10f}",'parent_survival':enc(pp),'b_survival':enc(bp)})
 digest=sha(input_path); root=output_dir or resolve(c['outputs']['shadow_batches']); batch=root/digest[:20]; pred=batch/'predictions.csv.gz'; bmp=batch/'manifest.json'
 if bmp.exists():
  bm=json.loads(bmp.read_text());
  if bm.get('input',{}).get('sha256')!=digest or not pred.is_file() or sha(pred)!=bm.get('predictions',{}).get('sha256'):raise RuntimeError('existing shadow batch identity mismatch')
  return bm
 write_gzip(pred,out)
 station_counts={s:sum(r['station']==s for r in out) for s in sorted(frozen['stations'])}
 bm={'schema_version':1,'status':'SHADOW_NO_REFIT','input':{'path':input_path.as_posix(),'bytes':input_path.stat().st_size,'sha256':digest},'frozen_model_sha256':manifest['output']['sha256'],'scorer_sha256':sha(Path(__file__)),'rows':len(out),'unique_keys':len(seen),'station_counts':station_counts,'minimum_event_local_date':min(r['event_local_date'] for r in out),'maximum_event_local_date':max(r['event_local_date'] for r in out),'labels_or_market_data_read':False,'fit_performed':False,'model_modified':False,'predictions':{'path':pred.as_posix(),'bytes':pred.stat().st_size,'sha256':sha(pred)}}
 batch.mkdir(parents=True,exist_ok=True); bmp.write_bytes(canonical(bm))
 if register_ledger:
  entry=append_ledger(c,manifest,{'entry_type':'SHADOW_RUN','model_sha256':manifest['output']['sha256'],'scorer_sha256':sha(Path(__file__)),'input_sha256':digest,'batch_manifest_path':bmp.as_posix(),'batch_manifest_sha256':sha(bmp),'predictions_sha256':bm['predictions']['sha256'],'rows':len(out),'station_counts':station_counts,'minimum_event_local_date':bm['minimum_event_local_date'],'maximum_event_local_date':bm['maximum_event_local_date'],'fit_performed':False,'model_modified':False})
  return {**bm,'ledger_entry_hash':entry['entry_hash']}
 return bm
def scan(config_path:Path=CFG):
 c,_,_=load_freeze(config_path); inbox=resolve(c['outputs']['shadow_inbox']); inbox.mkdir(parents=True,exist_ok=True); results=[]
 for p in sorted([*inbox.glob('*.csv'),*inbox.glob('*.csv.gz')]):results.append(score(p,config_path))
 return results
def main():
 ap=argparse.ArgumentParser(); ap.add_argument('--config',type=Path,default=CFG); ap.add_argument('--input',type=Path); ap.add_argument('--scan-inbox',action='store_true'); a=ap.parse_args()
 if bool(a.input)==bool(a.scan_inbox):raise SystemExit('choose exactly one of --input or --scan-inbox')
 x=scan(a.config) if a.scan_inbox else score(a.input,a.config); print(json.dumps(x,indent=2,sort_keys=True)); return 0
if __name__=='__main__':raise SystemExit(main())
