from __future__ import annotations

import importlib.util
from pathlib import Path

import numpy as np
import pytest


ROOT = Path(__file__).resolve().parent.parent
PROGRAM = ROOT / "scripts/research/evaluate_intraday_probability_model_v5_payout_sensitivity.py"
SPEC = importlib.util.spec_from_file_location("v5_payout_sensitivity", PROGRAM)
assert SPEC and SPEC.loader
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


def test_score_uses_the_requested_label_not_the_proxy() -> None:
    grid = np.asarray([60.0, 61.0, 62.0, 63.0])
    probability = np.asarray([0.9, 0.8, 0.3, 0.1])
    proxy_score = MODULE.score(probability, 62.0, grid)
    payout_score = MODULE.score(probability, 63.0, grid)
    assert proxy_score != payout_score
    assert proxy_score == pytest.approx(0.55)
    assert payout_score == pytest.approx(1.35)


@pytest.mark.parametrize(
    "value",
    ["0.0|0.5|0.0", "1.0|nan|0.0", "1.1|0.5|0.0", "1.0|0.5"],
)
def test_decode_rejects_invalid_frozen_probabilities(value: str) -> None:
    with pytest.raises(MODULE.PayoutSensitivityError):
        MODULE.decode(value, 3, "fixture")


def test_stratified_bootstrap_is_deterministic() -> None:
    values = {"KAAA": [-1.0, -2.0], "KBBB": [-0.5, 0.5, 1.0]}
    assert MODULE.stratified_bootstrap(values, 17, 100) == MODULE.stratified_bootstrap(values, 17, 100)
