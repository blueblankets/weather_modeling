from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from scripts.research.score_researcher2_gefs_spread_conditional_scale_v1 import (
    ContractArrays,
    adjusted_scale,
    bracket_probabilities,
    canonical_keys,
    choose_beta,
    create_attempt_marker,
    logistic_survival,
    ranked_probability_score,
    settlement_label_availability,
)


def _contracts(rows: int = 1) -> ContractArrays:
    kinds = np.tile(
        np.asarray([["less", "between", "between", "between", "between", "greater"]], dtype=object),
        (rows, 1),
    )
    floors = np.tile(np.asarray([[np.nan, 60, 65, 70, 75, 79]], dtype=float), (rows, 1))
    caps = np.tile(np.asarray([[60, 64, 69, 74, 79, np.nan]], dtype=float), (rows, 1))
    return ContractArrays(kinds, floors, caps)


def test_d011_integer_brackets_use_accepted_unshifted_survival_mapping() -> None:
    location = np.asarray([70.0])
    scale = np.asarray([2.0])
    probs = bracket_probabilities(location, scale, _contracts())
    survival = lambda threshold: logistic_survival(location, scale, np.asarray([threshold]))[0]
    expected = np.asarray([[
        1 - survival(60),
        survival(60) - survival(65),
        survival(65) - survival(70),
        survival(70) - survival(75),
        survival(75) - survival(80),
        survival(80),
    ]])
    np.testing.assert_allclose(probs, expected, atol=1e-12)
    assert probs.sum() == pytest.approx(1.0, abs=1e-12)


def test_rps_scores_the_ordered_winning_bracket() -> None:
    probabilities = np.asarray([[1.0, 0, 0, 0, 0, 0]])
    assert ranked_probability_score(probabilities, np.asarray([0]))[0] == pytest.approx(0.0)
    assert ranked_probability_score(probabilities, np.asarray([1]))[0] == pytest.approx(0.2)


def test_scale_adjustment_changes_width_only_and_missing_feature_is_exact_fallback() -> None:
    location = np.asarray([72.0, 73.0])
    location_before = location.copy()
    candidate = adjusted_scale(
        np.asarray([2.0, 3.0]), np.asarray([1.0, np.nan]), beta=0.25, train_mean=0.0, train_sd=1.0
    )
    assert candidate[0] == pytest.approx(2.0 * np.exp(0.25))
    assert candidate[1] == 3.0
    np.testing.assert_array_equal(location, location_before)


def test_fixed_lst_label_embargo_uses_station_standard_offset() -> None:
    rows = pd.DataFrame({
        "station": ["KATL", "KSEA"],
        "event_local_date": ["2026-01-01", "2026-01-01"],
    })
    got = settlement_label_availability(rows, {"KATL": -300, "KSEA": -480})
    assert got.iloc[0] == pd.Timestamp("2026-01-09T05:00:00Z")
    assert got.iloc[1] == pd.Timestamp("2026-01-09T08:00:00Z")


def test_canonical_key_preflight_needs_no_outcome_columns() -> None:
    rows = pd.DataFrame({
        "station": ["katl", "KATL"],
        "event_local_date": ["2026-01-01", "2026-01-01"],
        "decision_time_utc": ["2026-01-01T00:00:00Z", "2025-12-31T18:00:00-06:00"],
    })
    keys = canonical_keys(rows)
    assert "winner_index" not in keys
    assert "label_f" not in keys
    assert keys.iloc[0]["_decision_epoch_ns"] == keys.iloc[1]["_decision_epoch_ns"]
    assert keys.duplicated(["station", "event_local_date", "_decision_epoch_ns"]).sum() == 1


def test_insufficient_past_support_forces_exact_baseline_scale() -> None:
    train = pd.DataFrame({
        "station": ["KATL"] * 199,
        "event_local_date": pd.date_range("2026-01-01", periods=199).strftime("%Y-%m-%d"),
        "gefs_member_peak_time_iqr_hours": np.arange(199, dtype=float),
        "prequential_location_f": np.full(199, 70.0),
        "candidate_scale_f": np.full(199, 2.0),
        "winner_index": np.zeros(199, dtype=int),
    })
    result = choose_beta(train, _contracts(rows=199), [-0.5, 0.0, 0.5])
    assert result["fit_status"] == "INSUFFICIENT_SUPPORT_EXACT_53_FALLBACK"
    assert result["beta"] == 0.0


def test_score_attempt_marker_is_exclusive(tmp_path) -> None:
    marker = tmp_path / "SCORING_ATTEMPT.json"
    create_attempt_marker(marker, {"status": "started"})
    assert marker.exists()
    with pytest.raises(FileExistsError):
        create_attempt_marker(marker, {"status": "second attempt"})
