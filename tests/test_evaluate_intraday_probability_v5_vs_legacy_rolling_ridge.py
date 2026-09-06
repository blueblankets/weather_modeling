from __future__ import annotations

import importlib.util
from pathlib import Path

import numpy as np


ROOT = Path(__file__).resolve().parents[1]
PATH = ROOT / "scripts/research/evaluate_intraday_probability_v5_vs_legacy_rolling_ridge.py"
SPEC = importlib.util.spec_from_file_location("rolling_comparison", PATH)
MODULE = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(MODULE)


def test_logistic_survival_is_monotone_and_centered() -> None:
    grid = np.asarray([69.0, 70.0, 71.0])
    result = MODULE.logistic_survival(np.asarray([70.0]), grid, np.asarray([2.0]))
    assert np.all(np.diff(result[0]) < 0)
    assert result[0, 1] == 0.5


def test_scale_selection_uses_crps_and_is_deterministic() -> None:
    grid = np.arange(40.0, 111.0)
    location = np.asarray([70.0, 70.0, 70.0, 70.0])
    labels = np.asarray([69.0, 70.0, 70.0, 71.0])
    scales = np.asarray([0.5, 1.0, 2.0, 4.0])
    first = MODULE.choose_scale(location, labels, grid, scales)
    second = MODULE.choose_scale(location, labels, grid, scales)
    assert first == second
    assert first[0] in scales
    assert np.isfinite(first[1])


def test_stratified_bootstrap_is_seed_deterministic() -> None:
    values = {"KAAA": np.asarray([-1.0, 0.0, 1.0]), "KBBB": np.asarray([2.0, 3.0])}
    assert MODULE.stratified_bootstrap(values, 17, 100) == MODULE.stratified_bootstrap(values, 17, 100)


def test_legacy_validation_rejects_residual_drift() -> None:
    import pandas as pd

    frame = pd.DataFrame({
        "date": ["2026-01-01"], "station": ["KAAA"], "actual_temp_f": [70.0],
        "rolling_pred_f": [69.0], "ensemble_error": [2.0], "gfs_f": [69.0],
        "icon_f": [69.0], "gem_f": [69.0], "ecmwf_f": [69.0], "hrrr_f": [69.0],
    })
    try:
        MODULE.validate_legacy(frame)
    except MODULE.ComparisonError as exc:
        assert "residual identity" in str(exc)
    else:
        raise AssertionError("tampered legacy residual was accepted")
