from scripts.research.audit_expanded_2026_integrity_v1 import (
    contract_shape_ok,
    event_ticker,
    parse_event_date,
)


def test_parse_event_date_accepts_legacy_and_modern_prefixes():
    assert parse_event_date("HIGHAUS-24OCT23") is not None
    assert parse_event_date("KXHIGHAUS-26JAN01").isoformat() == "2026-01-01"


def test_event_ticker_is_modern_2026_identity():
    assert event_ticker("KXHIGHAUS", "2026-01-01") == "KXHIGHAUS-26JAN01"


def test_contract_shape_requires_one_tail_each_and_four_between():
    contracts = [
        {"strike_type": "less"},
        {"strike_type": "between"},
        {"strike_type": "between"},
        {"strike_type": "between"},
        {"strike_type": "between"},
        {"strike_type": "greater"},
    ]
    assert contract_shape_ok(contracts)
    contracts[-1]["strike_type"] = "between"
    assert not contract_shape_ok(contracts)
