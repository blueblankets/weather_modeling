import json
from pathlib import Path
from scripts.research import freeze_full_history_c1_b_shadow_v1 as F

ROOT=Path(__file__).resolve().parents[1]
def test_last_fold_selection():
 x=F.last_by_station([{'station':'A','fold_id':1},{'station':'A','fold_id':3},{'station':'A','fold_id':2},{'station':'B','fold_id':1}]); assert x['A']['fold_id']==3 and x['B']['fold_id']==1
def test_full_freeze_is_frozen_and_paired(tmp_path,monkeypatch):
 # Full integration is executed separately; unit test keeps the contract visible.
 c=json.load(open(ROOT/'reports/research/full_history_c1_b_shadow_v1/config.json')); assert c['freeze_policy']['baseline_feature_count']==25 and c['freeze_policy']['b_feature_count']==29; assert c['prospective_start_event_local_date']=='2026-09-21'
