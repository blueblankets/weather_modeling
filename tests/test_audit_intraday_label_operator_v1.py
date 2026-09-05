from __future__ import annotations

import importlib.util
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
PROGRAM = ROOT / "scripts/research/audit_intraday_label_operator_v1.py"
SPEC = importlib.util.spec_from_file_location("label_operator", PROGRAM)
assert SPEC and SPEC.loader
AUDIT = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(AUDIT)


def test_local_date_uses_civil_timezone_not_fixed_standard_offset() -> None:
    assert AUDIT.local_date("2026-06-01T04:30:00Z", "America/New_York") == "2026-06-01"
    assert AUDIT.local_date("2026-01-01T04:30:00Z", "America/New_York") == "2025-12-31"


def test_expected_civil_hours_accounts_for_spring_dst_gap() -> None:
    assert AUDIT.expected_civil_hours("2026-03-08", "America/New_York") == (
        set(range(24)) - {2}
    )
    assert AUDIT.expected_civil_hours("2026-11-01", "America/New_York") == set(range(24))


def test_summary_counts_signs_and_threshold_disagreement() -> None:
    rows = [
        {"observation_minus_acis_f": 1.0, "integer_threshold_disagreement_count": 1},
        {"observation_minus_acis_f": 0.0, "integer_threshold_disagreement_count": 0},
        {"observation_minus_acis_f": -2.0, "integer_threshold_disagreement_count": 2},
    ]

    result = AUDIT.summarize(rows)

    assert result["observation_higher_date_count"] == 1
    assert result["equal_date_count"] == 1
    assert result["observation_lower_date_count"] == 1
    assert result["dates_with_any_integer_threshold_disagreement"] == 2
    assert result["integer_threshold_disagreement_count"] == 3
