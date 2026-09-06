from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parent.parent
PROGRAM = ROOT / "scripts/research/audit_intraday_kalshi_settlement_rules_v1.py"
SPEC = importlib.util.spec_from_file_location("settlement_rule_audit", PROGRAM)
assert SPEC and SPEC.loader
AUDIT = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(AUDIT)


@pytest.mark.parametrize(
    ("record", "value", "expected"),
    [
        ({"strike_type": "less", "cap_strike": 61}, 61.0, False),
        ({"strike_type": "between", "floor_strike": 61, "cap_strike": 62}, 62.0, True),
        ({"strike_type": "greater", "floor_strike": 68}, 68.0, False),
        ({"strike_type": "greater", "floor_strike": 68}, 69.0, True),
    ],
)
def test_integer_boundary_semantics(record: dict[str, object], value: float, expected: bool) -> None:
    assert AUDIT.market_wins(record, value) is expected


@pytest.mark.parametrize(
    ("rule", "expected"),
    [
        (
            "If the highest temperature recorded in Los Angeles Airport, CA for "
            "January 04, 2026 as reported by the National Weather Service's "
            "Climatological Report (Daily), is between 62-63°, then the market resolves to Yes.",
            "Los Angeles Airport, CA",
        ),
        (
            "If the highest temperature recorded at Boston (Logan Airport), MA for "
            "February 05, 2026 as reported by the National Weather Service's "
            "Climatological Report (Daily), is greater than 40°, then the market resolves to Yes.",
            "Boston (Logan Airport), MA",
        ),
        (
            "If the maximum temperature recorded at Atlanta for Feb 4, 2026, is "
            "between 51-52 degrees fahrenheit according to the National Weather "
            "Service's Climatological Report (Daily), then the market resolves to Yes.",
            "Atlanta",
        ),
    ],
)
def test_primary_location(rule: str, expected: str) -> None:
    assert AUDIT.primary_location(rule) == expected


def test_primary_location_rejects_unrecognized_text() -> None:
    assert AUDIT.primary_location("unrelated rule") is None
