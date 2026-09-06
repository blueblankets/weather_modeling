from __future__ import annotations

import importlib.util
from pathlib import Path

import numpy as np
import pytest


ROOT = Path(__file__).resolve().parent.parent
PROGRAM = ROOT / "scripts/research/validate_intraday_probability_model_v5_operator_residual.py"
SPEC = importlib.util.spec_from_file_location("validate_operator_residual_v5", PROGRAM)
assert SPEC and SPEC.loader
VALIDATOR = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(VALIDATOR)


def test_decode_accepts_valid_survival_vector() -> None:
    result = VALIDATOR.decode("1.0|0.5|0.0", 3, "fixture")
    assert np.allclose(result, [1.0, 0.5, 0.0])


@pytest.mark.parametrize(
    "value",
    ["0.0|0.5|0.0", "1.0|nan|0.0", "1.1|0.5|0.0", "1.0|0.5"],
)
def test_decode_rejects_invalid_survival_vector(value: str) -> None:
    with pytest.raises(VALIDATOR.OperatorResidualV5ValidationError):
        VALIDATOR.decode(value, 3, "fixture")


def test_bootstrap_is_seed_deterministic() -> None:
    first = VALIDATOR.bootstrap([1.0, 2.0, 3.0], 7, 100)
    second = VALIDATOR.bootstrap([1.0, 2.0, 3.0], 7, 100)
    assert first == second


def test_close_rejects_material_difference() -> None:
    with pytest.raises(VALIDATOR.OperatorResidualV5ValidationError, match="fixture"):
        VALIDATOR.close(1.0, 2.0, "fixture")
