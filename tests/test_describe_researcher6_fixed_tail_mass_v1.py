"""Label-free mass diagnostics must obey all-temperature bucket mass laws."""
from __future__ import annotations
import importlib.util
from pathlib import Path
import numpy as np

SRC=Path(__file__).resolve().parents[1]/"scripts/research/describe_researcher6_fixed_tail_mass_v1.py"
SPEC=importlib.util.spec_from_file_location("mass65",SRC)
assert SPEC and SPEC.loader
M=importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(M)


def test_integer_grid_brackets_are_normalized():
    mu=np.array([65.,70.])
    s=np.array([1.,1.5]);e=np.array([-.45,.3])
    p=M.survival(mu,s,e,np.array([1.,1.]))
    mass=M.integer_temperature_buckets(p)
    assert mass.shape==(2,72)
    assert np.allclose(mass.sum(axis=1),1.,rtol=0,atol=1e-12)
    assert (mass>=0).all()


def test_positive_skew_and_unselected_band_are_exactly_unchanged():
    mu=np.array([65.,70.,75.]);s=np.array([1.,1.,1.])
    e=np.array([-.45,0.,.3])
    old=M.survival(mu,s,e,np.ones(3))
    new=M.survival(mu,s,e,np.array([1.2,1.,1.]))
    assert np.array_equal(new[1:],old[1:])
    assert not np.array_equal(new[0],old[0])
    assert np.allclose(M.integer_temperature_buckets(new).sum(axis=1),1.)
