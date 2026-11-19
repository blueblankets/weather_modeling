import numpy as np

from scripts.research import fixed_center_market_shape as shape


def test_same_median_preserves_market_contract_probabilities():
    thresholds = np.array([1.0, 3.0, 5.0, 7.0, 9.0])
    cumulative = np.array([0.02, 0.1, 0.2, 0.65, 0.98])
    median = shape.market_median(thresholds, cumulative)
    np.testing.assert_allclose(shape.translated_market_cdf(thresholds, cumulative, median), cumulative)


def test_shift_preserves_new_median_for_market_tail_and_interior_cases():
    thresholds = np.array([1.0, 3.0, 5.0, 7.0, 9.0])
    for cumulative in ([0.8, 0.85, 0.9, 0.98, 0.99], [0.0, 0.08, 0.17, 0.19, 0.23], [0, 0.5, 0.5, 0.5, 1]):
        for median in (-1.0, 5.0, 11.0):
            forecast = shape.translated_market_cdf(thresholds, np.array(cumulative), median)
            assert np.all(np.diff(forecast) >= 0)
            assert np.all(forecast[thresholds < median] <= 0.5)
            assert np.all(forecast[thresholds > median] >= 0.5)
            np.testing.assert_array_equal(forecast[thresholds == median], np.full(int(median == 5), 0.5))


def test_eligibility_checks_all_quote_clocks():
    row = {"selected_quote_epochs": "95|97|98|99|100|98", "decision_epoch": "100",
           "market_completion_epoch": "100", "match_type": "exact_minute"}
    assert shape.eligible(row)
    assert not shape.eligible({**row, "selected_quote_epochs": "95|97|98|99|101|98"})
    assert not shape.eligible({**row, "match_type": "forward_positive_delay"})
