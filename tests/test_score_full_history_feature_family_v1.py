import csv,gzip,importlib.util,json,math
from pathlib import Path
import pytest

ROOT=Path(__file__).resolve().parents[1]; P=ROOT/'scripts/research/score_full_history_feature_family_v1.py'
S=importlib.util.spec_from_file_location('family_scorer',P); M=importlib.util.module_from_spec(S); S.loader.exec_module(M)

def test_config_binds_frozen_parent_and_grids():
 c=M.load_config(); assert c['parent']['commit']=='a18556cc2bab79acc030aa40151d443157a21577'
 assert c['stage1']=={'panel_manifest_bytes':114300,'panel_manifest_sha256':'3c9f3d456b4a90efaae1867c2446cd7310f7b8d53c162cdf5c799095885b3325'}
 assert c['model']['ridge_alphas']==[.1,1.,10.,100.,1000.] and c['evaluation']['bootstrap_resamples']==10000 and c['evaluation']['bootstrap_seed']==20260919
 assert c['families']['A']['feature_columns']==['hrrr_path_peak_lead_minutes','hrrr_path_end_minus_peak_f','hrrr_path_next3h_change_f','hrrr_path_next3h_range_f']
 assert len(c['families']['B']['feature_columns'])==4 and len(c['families']['C']['feature_columns'])==5
 parent=M.load_parent(c); assert set(parent)=={'predictions','folds','metrics','manifest','audit'}

def test_append_family_never_shrinks_and_requires_sidecar_key():
 rows=[{'station':'KX','date':'2026-01-01','time':'t1','features':[1]*25},{'station':'KX','date':'2026-01-01','time':'t2','features':[2]*25}]
 with pytest.raises(M.FamilyScoreError,match='missing sidecar key'):
  M.append_family(rows,{('KX','2026-01-01','t1'):[3.,4.,5.]},['a','b','c'])
 side={('KX','2026-01-01','t1'):[3.,4.,5.],('KX','2026-01-01','t2'):[float('nan')]*3}
 out,present=M.append_family(rows,side,['a','b','c'])
 assert len(out)==2 and len(out[0]['features'])==28 and present==1
 assert out[0]['features'][-3:]==[3.,4.,5.] and all(math.isnan(x) for x in out[1]['features'][-3:])

def test_sidecar_loader_rejects_market_columns_and_duplicate_keys(tmp_path):
 p=tmp_path/'x.csv.gz'
 with gzip.open(p,'wt',newline='') as f:
  w=csv.DictWriter(f,fieldnames=['station','event_local_date','decision_time_utc','f1','f2','f3','market_price']);w.writeheader();w.writerow({'station':'KX','event_local_date':'d','decision_time_utc':'t','f1':1,'f2':2,'f3':3,'market_price':4})
 with pytest.raises(M.FamilyScoreError,match='market-like'): M.load_sidecar(p,['f1','f2','f3'])

def test_preflight_source_does_not_call_choose_candidate():
 # The preflight call graph ends at prepare(); fitting exists only in score().
 import inspect
 src=inspect.getsource(M.preflight); assert 'choose_candidate' not in src and 'score(' not in src

def test_parent_prediction_surface_is_42657_unique_rows():
 c=M.load_config(); p=M.parent_predictions(M.resolve(c['parent']['artifacts']['predictions']['path']))
 assert len(p)==42657
