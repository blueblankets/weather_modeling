"""No-label-leakage, asymmetric distribution, target-coverage, and fallback tests."""
from __future__ import annotations

import importlib.util
from pathlib import Path
import numpy as np
import pytest

SCRIPT=Path(__file__).resolve().parents[1]/"scripts/research/score_researcher6_split_tail_coverage_v1.py"
SPEC=importlib.util.spec_from_file_location("r6_split",SCRIPT)
assert SPEC and SPEC.loader
model=importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(model)


def test_calendar_split_is_strict_20_10_and_does_not_look_ahead():
    dates=[f"2026-01-{d:02d}" for d in range(1,31)]
    first,second=model.chrono_split(dates)
    assert len(first)==20 and len(second)==10
    assert max(first)<min(second)
    assert set(first).isdisjoint(second)
    assert min(second)=="2026-01-21"
    with pytest.raises(ValueError,match="30 original"):
        model.chrono_split(dates[:-1])
    # Original fold metadata order is not itself the time ordering; the
    # frozen protocol explicitly sorts unique local calendar dates.
    assert model.chrono_split(dates[::-1]) == (first,second)
    with pytest.raises(ValueError,match="30 original"):
        model.chrono_split(dates[:29]+dates[:1])


def test_neutral_params_exact_original_B_and_median_preserved():
    mu=np.array([64.1,72.0,78.9])
    scale=1.25
    ref=1/(1+np.exp(-np.clip((mu[:,None]-model.GRID[None,:])/scale,-40,40)))
    assert np.array_equal(model.survival(mu,scale,0.,1.,1.),ref)
    for skew in model.SKEWS:
        for f in model.FACTORS:
            arr=model.survival(mu,scale,skew,f,f)
            assert np.isfinite(arr).all()
            assert np.all(np.diff(arr,axis=1)<=0)
            assert np.all((arr>=0)&(arr<=1))
        p=model.survival(np.array([70.]),1.,skew,1.2,1.75)
        assert p[0,30]==.5
        low=1-p[0,20];middle=p[0,20]-p[0,26];high=p[0,26]
        assert all(0<=x<=1 for x in (low,middle,high))
        assert np.isclose(low+middle+high,1.)


def test_shape_selection_uses_earlier_days_only_and_respects_min_support():
    first=[f"2026-01-{d:02d}" for d in range(1,21)]
    loc=np.full(20,68.)
    y=np.full(20,69.)
    chosen,scores,n,failed=model.fit_shape(loc,y,first,1.)
    assert chosen in model.SKEWS and n==20 and not failed
    assert all(v>=0 for v in scores.values())
    chosen,scores,n,failed=model.fit_shape(loc[:5],y[:5],first[:5],1.)
    assert failed and chosen==0 and all(v is None for v in scores.values())


def test_tail_selector_fits_only_second_stage_and_never_shrinks():
    # Extreme low outcomes force lower-tail expansion while other side remains 1.
    dates=[f"2026-01-{d:02d}" for d in range(21,31)]
    loc=np.full(10,70.)
    labels=np.array([66.,68.,68.,68.,68.,68.,68.,68.,68.,68.])
    lower,upper,info=model.fit_tail(loc,labels,dates,1.,0.)
    assert lower>=1. and upper>=1.
    assert lower in model.FACTORS and upper in model.FACTORS
    assert info["dates"]==10
    assert info["chosen_lower_miss"]<=info["original_B_lower_miss"]+1e-12
    assert info["chosen_upper_miss"]<=info["original_B_upper_miss"]+1e-12
    assert info["lower_target_miss"]<=.05


def test_unsatisfied_tail_target_is_logged_and_max_grid_used():
    days=[f"2026-01-{d:02d}" for d in range(21,31)]
    centers=np.full(10,70.)
    labels=np.full(10,-200.)
    low,high,info=model.fit_tail(centers,labels,days,1.,.0)
    assert low==model.FACTORS[-1]
    assert info["lower_target_met"] is False
    assert info["chosen_lower_miss"]==1.
    assert high==1.


def test_sparse_second_stage_forces_fallback_without_loss_of_rows():
    dates=["2026-01-21","2026-01-22","2026-01-23"]
    low,up,info=model.fit_tail(np.ones(3)*70,np.ones(3)*70,dates,1.,0.)
    assert (low,up)==(1.,1.)
    assert info["fallback"]=="LESS_THAN_SEVEN_SECOND_STAGE_DATES"


def test_date_mean_weights_dates_not_repeated_15min_updates():
    assert np.isclose(model.date_mean(np.array([1.,1.,1.,1.,9.]),
           ["a","a","a","a","b"]),5.)
    with pytest.raises(ValueError):
        model.date_mean([],[])


def test_source_sha_pins_are_registered_before_any_score():
    import json
    registry=json.loads(model.REGISTRY.read_text(encoding="utf-8"))
    assert registry["method"]["calibration_split"].startswith("sort ORIGINAL 30 distinct")
    assert registry["method"]["tail_multiplier_grid"]==list(model.FACTORS)
    assert registry["method"]["shape_skew_values"]==list(model.SKEWS)
    assert model.REF55_SHA == "88450c3bb59007c3967d83483cd8d678f809133a5cbaa3c817446e7cf532bb46"
