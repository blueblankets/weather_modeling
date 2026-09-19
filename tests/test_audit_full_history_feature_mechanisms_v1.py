import importlib.util
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]; P=ROOT/'scripts/research/audit_full_history_feature_mechanisms_v1.py'; S=importlib.util.spec_from_file_location('independent_feature_audit',P); M=importlib.util.module_from_spec(S); S.loader.exec_module(M)

def test_gzip_predictions_are_deterministic():
 for f in 'ABC': assert M.gzip_mtime(ROOT/f'reports/research/full_history_feature_mechanisms_v1/scored/{f}/predictions.csv.gz')==0

def test_bootstrap_is_deterministic():
 rows=[{'station':'A','event_local_date':str(i),'x':str(i-2)} for i in range(5)]+[{'station':'B','event_local_date':str(i),'x':str(2-i)} for i in range(5)]
 assert M.pooled_bootstrap(rows,'x',20260919,100,.95)==M.pooled_bootstrap(rows,'x',20260919,100,.95)

def test_full_frozen_audit_passes(tmp_path):
 r=M.run(tmp_path/'audit.json'); assert r['overall_verdict']=='PASS'; assert all(r['families'][f]['verdict']=='PASS' for f in 'ABC')
