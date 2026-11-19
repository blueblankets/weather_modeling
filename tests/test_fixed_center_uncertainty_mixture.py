from datetime import date, timedelta

import numpy as np
from scipy.special import expit

from scripts.research import fixed_center_uncertainty_mixture as head


def test_exact_integer_contract_cuts():
    row = {
        "contract_strike_types": "less|between|between|between|between|greater",
        "contract_floor_strikes": "|65|67|69|71|72",
        "contract_cap_strikes": "65|66|68|70|72|",
    }
    assert head.cuts(row) == [65, 67, 69, 71, 73]


def test_asymmetric_mix_is_monotone_and_preserves_median():
    thresholds = np.array([[-8, -1, -0.1, 0, 0.1, 1, 8]])
    components = expit(thresholds[:, :, None] / head.SCALES)
    predictor = np.array([[1.0]])
    lower, _, _ = head.mixture(np.array([[4.0, -1.0, 0.0]]), predictor, components)
    upper, _, _ = head.mixture(np.array([[-2.0, 1.0, 4.0]]), predictor, components)
    cdf = np.where(thresholds < 0, lower, upper)
    np.testing.assert_allclose(cdf[0, 3], 0.5, rtol=0, atol=1e-15)
    masses = head.probabilities(cdf)
    assert np.all(masses > 0)
    np.testing.assert_allclose(masses.sum(axis=1), [1.0])


def test_cold_start_and_training_labels_are_strictly_earlier():
    start = date(2026, 2, 2)
    keys = [(station, start + timedelta(days=offset), "05:00")
            for offset in range(25) for station in head.STATIONS]
    relative = np.repeat([[-2.0, -1.0, 0.0, 1.0, 2.0]], len(keys), axis=0)
    predictors = np.ones((len(keys), 1))
    baseline = expit(relative)
    winners = np.repeat([0, 1, 2, 3, 4], 40)
    original, states = head.fit_forecasts(keys, predictors, relative, baseline, winners)
    assert not any(state["fitted"] for state in states[:3])
    assert states[3]["fitted"]
    np.testing.assert_array_equal(original[:168], head.probabilities(baseline)[:168])
    winners[168:] = 5
    different, _ = head.fit_forecasts(keys, predictors, relative, baseline, winners)
    np.testing.assert_array_equal(original, different)


def test_station_and_date_weights():
    today, tomorrow = date(2026, 3, 1), date(2026, 3, 2)
    keys = [("KLAX", today, "a"), ("KLAX", today, "b"),
            ("KLAX", tomorrow, "a"), ("KMSY", today, "a")]
    np.testing.assert_allclose(head.group_weights(keys), [0.125, 0.125, 0.25, 0.5])
