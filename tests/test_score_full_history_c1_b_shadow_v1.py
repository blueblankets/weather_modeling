import numpy as np
from scripts.research import score_full_history_c1_b_shadow_v1 as S
def test_predict_uses_frozen_imputation_and_clip():
 arm={'ridge_model':{'medians':[2.,3.],'means':[2.,3.],'scales':[1.,2.],'coefficients':[10.,10.],'intercept':0.},'scale_f':1.0}; c,l=S.predict([float('nan'),5.],50.,49.,arm,8.); assert c==8. and l==58.
def test_survival_monotone():
 p=S.survival(70.,np.arange(65.,76.),1.); assert np.all(np.diff(p)<=0)
def test_ledger_entry_hash_ignores_hash_field():
 x={'sequence':1,'previous_hash':'a','entry_type':'SHADOW_RUN'}; h=S.entry_hash(x); x['entry_hash']=h; assert S.entry_hash(x)==h
