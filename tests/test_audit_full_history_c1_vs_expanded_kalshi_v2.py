import importlib.util
from pathlib import Path
import numpy as np, pandas as pd

P=Path(__file__).parents[1]/"scripts/research/audit_full_history_c1_vs_expanded_kalshi_v2.py"
S=importlib.util.spec_from_file_location("independent_audit",P); M=importlib.util.module_from_spec(S); S.loader.exec_module(M)

def test_probability_vector_validation():
    assert np.allclose(M.vec("0.1|0.2|0.1|0.2|0.1|0.3"),[.1,.2,.1,.2,.1,.3])
    for bad in ("0.1|0.2","0.1|0.2|0.1|0.2|0.1|0.2","nan|0|0|0|0|1"):
        try: M.vec(bad)
        except ValueError: continue
        raise AssertionError("bad vector accepted")

def test_metric_recompute_known_perfect():
    r,b,l,w=M.calc(np.array([0,0,1,0,0,0.]),2)
    assert (r,b,l,w)==(0.,0.,0.,1.)

def test_equal_station_date_weighting():
    d=pd.DataFrame([("A","d1",0.),("A","d1",1.),("A","d2",1.),("B","d1",0.)],columns=["station","event_local_date","x"])
    assert M.wm(d,"x")==0.375
