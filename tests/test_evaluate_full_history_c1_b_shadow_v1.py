from scripts.research import evaluate_full_history_c1_b_shadow_v1 as E
def test_equal_station_date_weighting():
 rows=[{'station':'A','event_local_date':'1','x':0},{'station':'A','event_local_date':'1','x':2},{'station':'B','event_local_date':'1','x':4}]; assert E.equal_station_date(rows,'x')==2.5
def test_bootstrap_deterministic():
 rows=[{'station':'A','event_local_date':str(i),'x':i-2} for i in range(5)]+[{'station':'B','event_local_date':str(i),'x':2-i} for i in range(5)]; assert E.bootstrap(rows,'x',20260920,100)==E.bootstrap(rows,'x',20260920,100)
def test_ledger_entry_hash_roundtrip():
 x={'sequence':0,'previous_hash':None,'entry_type':'FREEZE'}; h=E.entry_hash(x); x['entry_hash']=h; assert E.entry_hash(x)==h
