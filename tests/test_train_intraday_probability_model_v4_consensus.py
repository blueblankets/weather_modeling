from __future__ import annotations

import importlib.util
from pathlib import Path

import numpy as np


ROOT = Path(__file__).resolve().parent.parent
PROGRAM = ROOT / "scripts/research/train_intraday_probability_model_v4_consensus.py"
SPEC = importlib.util.spec_from_file_location("consensus_v4", PROGRAM)
assert SPEC and SPEC.loader
MODEL = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODEL)


def row(day: str, band: str, label: float, consensus: float) -> dict:
    return {
        "event_local_date": day,
        "band": band,
        "label_max_temp_f": label,
        "consensus_remaining_max_f": consensus,
    }


def test_band_bias_gives_each_date_one_vote() -> None:
    rows = [
        *[row("2026-01-01", "early_05_10", 80.0, 70.0) for _ in range(20)],
        row("2026-01-02", "early_05_10", 70.0, 70.0),
        row("2026-01-01", "mid_10_15", 72.0, 70.0),
        row("2026-01-02", "mid_10_15", 70.0, 70.0),
        row("2026-01-01", "late_15_19", 69.0, 70.0),
        row("2026-01-02", "late_15_19", 71.0, 70.0),
    ]

    biases = MODEL.fit_band_bias(rows)

    assert biases == {
        "early_05_10": 5.0,
        "late_15_19": 0.0,
        "mid_10_15": 1.0,
    }


def test_scale_search_breaks_equal_score_toward_smaller_scale() -> None:
    rows = [row("2026-01-01", "early_05_10", 70.0, 70.0)]
    thresholds = np.asarray([70.0])
    candidates = np.asarray([0.75, 1.0, 1.25])

    scale, score = MODEL.choose_scale(rows, thresholds, candidates, None)

    assert scale == 0.75
    assert score == 0.25


def test_logistic_survival_is_monotone_and_softens_point_error() -> None:
    thresholds = np.arange(60.0, 81.0)
    location = np.asarray([70.0])
    target = (72.0 >= thresholds)[None, :].astype(float)
    deterministic = MODEL.deterministic_survival(location, thresholds)
    probabilistic = MODEL.logistic_survival(location, thresholds, 2.0)

    assert np.all(np.diff(probabilistic, axis=1) <= 0)
    assert MODEL.crps_rows(target, probabilistic)[0] < MODEL.crps_rows(
        target, deterministic
    )[0]
