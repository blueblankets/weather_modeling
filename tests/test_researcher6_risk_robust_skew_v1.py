"""Frozen #61 worst-calendar-block risk/coverage calibration safeguards."""
from __future__ import annotations
import importlib.util
import json
from pathlib import Path
import numpy as np
import pytest

SCRIPT=Path(__file__).resolve().parents[1]/"scripts/research/score_researcher6_risk_robust_skew_v1.py"
SPEC=importlib.util.spec_from_file_location("r6_robust",SCRIPT)
assert SPEC and SPEC.loader
robust=importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(robust)


def dates30():
    return [f"2026-01-{x:02d}" for x in range(1,31)]


def test_exact_three_10date_chronological_blocks():
    ds=dates30()
    blocks=robust.original_blocks(ds)
    assert [len(x) for x in blocks]==[10,10,10]
    assert len(set.union(*blocks))==30
    assert max(blocks[0])<min(blocks[1])<max(blocks[1])<min(blocks[2])
    assert robust.original_blocks(ds[::-1])==blocks
    with pytest.raises(ValueError):
        robust.original_blocks(ds[:-1])


def test_weighted_calendar_crps_and_original_B_reference():
    loc=np.array([70.,71.])
    label=np.array([72.,69.])
    score=robust.score_grid(loc,label,1.25,0.)
    survival=1/(1+np.exp(-np.clip((loc[:,None]-robust.GRID[None,:])/1.25,-40,40)))
    expected=np.sum((survival-(label[:,None]>=robust.GRID[None,:]))**2,axis=1)
    assert np.array_equal(score,expected)
    assert np.isclose(robust.date_mean(np.array([1.,1.,1.,9.]),["a","a","a","b"]),5.)
    assert robust.coverage_grid(np.array([70.]),np.array([70.]),1.,0.)[0]


def test_30day_robust_selector_never_breaks_calibration_coverage_guard():
    days=dates30()
    loc=np.ones(30)*70.
    labels=np.array([71.]*10+[70.]*10+[69.]*10)
    e,meta=robust.select_risk_skew(loc,labels,days,robust.original_blocks(days),1.25)
    assert e in robust.SKEWS
    assert meta["status"]=="CHRONOLOGICAL_WORST_BLOCK_CALIBRATED"
    assert meta["dates_per_block"]==[10,10,10]
    assert 0. in meta["eligible_skews"]
    assert meta["selected_calibration_coverage"]>=meta["selected_calibration_B_coverage"]-.005-1e-12
    vals=meta["scores_by_skew"][str(e)]
    assert np.isclose(vals["worst_block_CRPS_f"],max(vals["three_block_CRPS_f"]))
    assert vals["passes_B_coverage_guard"]


def test_insufficient_independent_calendar_block_fallback():
    days=dates30()
    # 3 + 10 + 10 dates, too few in the first block despite >21 overall.
    support=days[7:]
    e,meta=robust.select_risk_skew(np.ones(len(support))*70.,
                                  np.ones(len(support))*69.,support,
                                  robust.original_blocks(days),1.)
    assert e==0.
    assert meta["status"]=="B_FALLBACK_INSUFFICIENT_INDEPENDENT_DATE_SUPPORT"
    assert meta["dates_per_block"]==[3,10,10]


def test_signed_logistic_preserves_median_and_central90_interval_width():
    loc=70.
    scale=1.2
    for e in robust.SKEWS:
        survival=robust.old.skewed_survival(np.array([loc]),scale,e)
        assert survival[0,30]==.5
        assert np.all(np.diff(survival,axis=1)<=0)
        width=2*robust.LOG19*scale
        lo=loc-robust.LOG19*scale*(1+e)
        hi=loc+robust.LOG19*scale*(1-e)
        assert np.isclose(hi-lo,width)
    assert np.isclose(robust.old.skewed_survival(np.array([loc]),scale,0.)[0,30],.5)


def test_registry_frozen_seven_choices_and_coverage_objective():
    reg=json.loads(robust.REGISTRY.read_text(encoding="utf-8"))
    assert reg["method"]["skew_grid"]==list(robust.SKEWS)
    assert reg["search_limit"]==1
    assert robust.CRPS_MEAN_W==.60 and robust.CRPS_WORST_BLOCK_W==.40
    assert robust.COVERAGE_PENALTY==.75 and robust.COVERAGE_GUARD==.005
