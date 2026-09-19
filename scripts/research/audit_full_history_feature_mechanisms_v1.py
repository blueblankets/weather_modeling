"""Independent, non-model audit of frozen A/B/C feature-mechanism scores."""
from __future__ import annotations
import csv,gzip,hashlib,json,math,struct
from collections import defaultdict
from pathlib import Path
import numpy as np

ROOT=Path(__file__).resolve().parents[2]
CFG=ROOT/'reports/research/full_history_feature_mechanisms_v1/config.json'
SCORER=ROOT/'scripts/research/score_full_history_feature_family_v1.py'
OUT=ROOT/'reports/research/full_history_feature_mechanisms_v1/scored/INDEPENDENT_AUDIT.json'
FAMILIES=('A','B','C')
FORBIDDEN=('market','price','payout')

def sha(p):
 h=hashlib.sha256()
 with Path(p).open('rb') as f:
  for b in iter(lambda:f.read(1<<20),b''):h.update(b)
 return h.hexdigest()
def resolve(p):
 q=Path(p); return q if q.is_absolute() else ROOT/q
def close(a,b,tol=1e-12): return math.isclose(float(a),float(b),rel_tol=tol,abs_tol=tol)
def gzip_mtime(p):
 with Path(p).open('rb') as f:
  h=f.read(10)
 if len(h)!=10 or h[:2]!=b'\x1f\x8b': return None
 return struct.unpack('<I',h[4:8])[0]
def read_csv_gz(p):
 with gzip.open(p,'rt',encoding='utf-8',newline='') as f:return list(csv.DictReader(f))
def date_means(rows,field,station=None):
 g=defaultdict(list)
 for r in rows:
  if station is None or r['station']==station:g[(r['station'],r['event_local_date'])].append(float(r[field]))
 return defaultdict(list,{s:[np.mean(v) for (ss,_),v in g.items() if ss==s] for s in sorted({k[0] for k in g})})
def equal_station_date(rows,field):
 g=date_means(rows,field); return float(np.mean([np.mean(v) for v in g.values()]))
def pooled_bootstrap(rows,field,seed,n,confidence):
 g=date_means(rows,field); a=[np.asarray(g[s]) for s in sorted(g)]; rng=np.random.default_rng(seed); z=np.empty(n)
 for i in range(n):z[i]=np.mean([np.mean(x[rng.integers(0,len(x),len(x))]) for x in a])
 alpha=1-confidence; return [float(x) for x in np.quantile(z,[alpha/2,1-alpha/2])]
def station_bootstrap(rows,field,station,seed,n):
 a=np.asarray(date_means(rows,field,station)[station]); rng=np.random.default_rng(seed+int(hashlib.sha256(station.encode()).hexdigest()[:8],16)); idx=rng.integers(0,len(a),size=(n,len(a))); return [float(x) for x in np.quantile(np.mean(a[idx],axis=1),[.025,.975])]
def artifact_ok(p,spec): return Path(p).is_file() and Path(p).stat().st_size==int(spec['bytes']) and sha(p)==spec['sha256']

def audit_family(f,c,parent_rows,parent_keys):
 d=resolve(c['outputs']['root'])/f; manifest=json.loads((d/'manifest.json').read_text()); metrics=json.loads((d/'metrics.json').read_text()); folds=json.loads((d/'folds.json').read_text()); rows=read_csv_gz(d/'predictions.csv.gz'); checks={}
 config_hash=sha(CFG); scorer_hash=sha(SCORER); side_path=resolve(c['families'][f]['manifest_path']); side_hash=sha(side_path)
 checks['manifest_config_hash']=manifest.get('config_sha256')==config_hash
 checks['manifest_scorer_hash']=manifest.get('scorer_sha256')==scorer_hash==c.get('scorer_sha256')
 checks['manifest_sidecar_hash']=manifest.get('sidecar_manifest_sha256')==side_hash
 checks['manifest_parent_hashes']=manifest.get('parent_artifact_sha256')=={k:v['sha256'] for k,v in c['parent']['artifacts'].items()}
 checks['manifest_market_guardrail_false']=manifest.get('market_prices_or_payouts_used') is False
 checks['artifact_hashes_bytes']=all(artifact_ok(d/n,s) for n,s in [('predictions.csv.gz',manifest['artifacts']['predictions']),('folds.json',manifest['artifacts']['folds']),('metrics.json',manifest['artifacts']['metrics'])])
 checks['deterministic_prediction_gzip_mtime_zero']=gzip_mtime(d/'predictions.csv.gz')==0
 cols=list(rows[0]) if rows else []; checks['no_market_price_payout_columns']=not any(any(x in z.lower() for x in FORBIDDEN) for z in cols)
 key=lambda r:(r['station'],int(r['fold_id']),r['event_local_date'],r['decision_time_utc']); got={key(r):r for r in rows}; checks['prediction_rows_42657_unique_exact_parent_keys']=len(rows)==42657==len(got) and set(got)==parent_keys
 exact_fields=['label_max_temp_f','parent_location_f','parent_scale_f','parent_crps_degf','parent_survival_bias']; parent_map={'label_max_temp_f':'label_max_temp_f','parent_location_f':'full_location_f','parent_scale_f':'full_scale_f','parent_crps_degf':'full_crps_degf','parent_survival_bias':'full_survival_bias'}
 checks['parent_fields_exact']=all(r[x]==parent_rows[k][parent_map[x]] for k,r in got.items() for x in exact_fields)
 checks['difference_arithmetic']=all(close(r['candidate_minus_parent_crps_degf'],float(r['candidate_crps_degf'])-float(r['parent_crps_degf'])) for r in rows)
 seed=int(c['evaluation']['bootstrap_seed']); n=int(c['evaluation']['bootstrap_resamples']); diff='candidate_minus_parent_crps_degf'; primary=equal_station_date(rows,diff); ci95=pooled_bootstrap(rows,diff,seed,n,.95); diag_level=float(c['evaluation']['familywise_diagnostic_ci_level']); diag=pooled_bootstrap(rows,diff,seed,n,diag_level)
 checks['primary_matches_metrics']=close(primary,metrics['candidate_minus_parent_equal_station_mean_date_crps_degf'])
 checks['bootstrap_95_matches_metrics']=all(close(a,b) for a,b in zip(ci95,metrics['station_stratified_date_bootstrap_95pct_ci']))
 checks['diagnostic_98_3333_matches_metrics']=close(diag_level,0.9833333333333333) and all(close(a,b) for a,b in zip(diag,metrics['familywise_diagnostic_bootstrap_ci']))
 stations={}; station_improve=0; no_degrade=True
 for st in sorted({r['station'] for r in rows}):
  point=equal_station_date([r for r in rows if r['station']==st],diff); ci=station_bootstrap(rows,diff,st,seed,n); mm=metrics['stations'][st]; ok=close(point,mm['station_date_mean_crps_difference_degf']) and all(close(a,b) for a,b in zip(ci,mm['date_bootstrap_95pct_ci'])); stations[st]={'point_delta':point,'bootstrap_95pct_ci':ci,'matches_metrics':ok}; station_improve+=point<0; no_degrade &= ci[0]<=0
 checks['station_deltas_and_95_bootstrap_match_metrics']=all(x['matches_metrics'] for x in stations.values())
 gate=c['evaluation']['advance_gate']; recomputed={'station_point_improvements':station_improve,'no_station_95pct_ci_entirely_above_zero':bool(no_degrade),'practical_difference_pass':primary<=float(gate['practical_difference_at_or_below_degf']),'pooled_95pct_ci_pass':ci95[1]<0}; recomputed['all_pass']=recomputed['practical_difference_pass'] and recomputed['pooled_95pct_ci_pass'] and station_improve>=int(gate['minimum_station_point_improvements']) and no_degrade; verdict='ADVANCE_FRESH_CONFIRMATION_ONLY' if recomputed['all_pass'] else 'NO_ADVANCE'
 checks['advance_gate_matches_metrics']=recomputed==metrics['advance_gate']; checks['verdict_matches_metrics_and_manifest']=verdict==metrics['verdict']==manifest['verdict']
 parent_fold=json.loads(resolve(c['parent']['artifacts']['folds']['path']).read_text()); pf={(x['station'],int(x['fold_id'])):x for x in parent_fold}; checks['fold_count_and_rows_match_parent']=len(folds)==len(pf) and all((x['station'],int(x['fold_id'])) in pf and all(int(x[z])==int(pf[(x['station'],int(x['fold_id']))][z]) for z in ('full_training_rows','calibration_rows','test_rows')) for x in folds)
 return {'verdict':'PASS' if all(checks.values()) else 'FAIL','checks':checks,'recomputed':{'primary_candidate_minus_parent_crps_degf':primary,'bootstrap_95pct_ci':ci95,'diagnostic_98_3333pct_ci':diag,'advance_gate':recomputed,'verdict':verdict,'stations':stations},'artifact_hashes':{n:sha(d/n) for n in ('predictions.csv.gz','folds.json','metrics.json','manifest.json')}}

def run(output=OUT):
 c=json.loads(CFG.read_text()); checks={}; parent={}
 for n,s in c['parent']['artifacts'].items():
  p=resolve(s['path']); checks['parent_'+n+'_identity']=artifact_ok(p,s); parent[n]=p
 checks['parent_audit_pass']=json.loads(parent['audit'].read_text()).get('verdict')=='PASS'; checks['config_scorer_binding']=sha(SCORER)==c.get('scorer_sha256')
 pr=read_csv_gz(parent['predictions']); pk=lambda r:(r['station'],int(r['fold_id']),r['event_local_date'],r['decision_time_utc']); pm={pk(r):r for r in pr}; fam={f:audit_family(f,c,pm,set(pm)) for f in FAMILIES}; overall=all(checks.values()) and all(x['verdict']=='PASS' for x in fam.values()); result={'schema_version':1,'audit_id':'full_history_feature_mechanisms_v1_independent_audit_v1','model_fit_or_rescore_performed':False,'overall_verdict':'PASS' if overall else 'FAIL','global_checks':checks,'families':fam}; output.parent.mkdir(parents=True,exist_ok=True); output.write_text(json.dumps(result,sort_keys=True,separators=(',',':'))+'\n'); return result
if __name__=='__main__': print(run()['overall_verdict'])
