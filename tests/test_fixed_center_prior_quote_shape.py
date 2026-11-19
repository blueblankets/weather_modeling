import numpy as np

from scripts.research.fixed_center_prior_quote_shape import quote_state


def test_latest_quotes_at_or_before_decision_only():
    records = [([200, 1099, 1100, 1101], [.01, .1, .24, .92])] * 5
    records += [([200, 1101], [.6, .81])]
    quotes, epochs = quote_state(records, 1100)
    np.testing.assert_allclose(quotes, np.array([.24] * 5 + [.6]) / 1.8)
    assert epochs == [1100] * 5 + [200]


def test_exact_fallback_when_any_contract_is_too_old_or_future_only():
    recent = [([1100], [.1])] * 5
    assert quote_state(recent + [([199, 1101], [.6, .8])], 1100) == (None, None)
    assert quote_state(recent + [([1101], [.8])], 1100) == (None, None)
