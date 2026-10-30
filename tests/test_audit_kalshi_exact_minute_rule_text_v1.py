from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest


MODULE_PATH = (
    Path(__file__).resolve().parents[1]
    / "scripts"
    / "research"
    / "audit_kalshi_exact_minute_rule_text_v1.py"
)
SPEC = importlib.util.spec_from_file_location("audit_kalshi_exact_minute_rule_text_v1", MODULE_PATH)
assert SPEC and SPEC.loader
audit = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = audit
SPEC.loader.exec_module(audit)


@pytest.mark.parametrize(
    ("rule", "expected_site", "expected_date"),
    [
        (
            "If the highest temperature recorded in Austin Bergstrom for June 04, 2026 as reported by the National Weather Service's Climatological Report (Daily), then Yes.",
            "Austin Bergstrom",
            "2026-06-04",
        ),
        (
            "If the maximum temperature recorded at Seattle for Apr 1, 2026, is greater than 50 degrees.",
            "Seattle",
            "2026-04-01",
        ),
        ("A contract without a station or climate date.", None, None),
    ],
)
def test_parse_primary_site_and_date(rule, expected_site, expected_date):
    assert audit.parse_primary_site_date(rule) == (expected_site, expected_date)


def test_event_binding_reports_complete_current_cli_and_latest_version_text():
    rule_primary = (
        "If the maximum temperature recorded at Seattle for Apr 1, 2026, is greater than 53 degrees."
    )
    rule_secondary = (
        "Data for CLISEA can be found at https://www.weather.gov/wrh/climate?wfo=sew. "
        "Please use the latest version of the data for the desired date."
    )
    records = [
        {"rules_primary": rule_primary, "rules_secondary": rule_secondary}
        for _ in range(6)
    ]
    result = audit.event_binding_row("KXHIGHTSEA-26APR01", "KSEA", "2026-04-01", records)
    assert result["primary_rule_date_match_count"] == 6
    assert result["market_rules_with_station_cli_code"] == 6
    assert result["market_rules_with_latest_version_instruction"] == 6
    assert result["market_rules_with_weather_gov_url"] == 6
    assert result["secondary_rule_text_consistent_across_ladder"] is True


def test_event_binding_keeps_generic_source_text_partial_and_detects_date_mismatch():
    records = [
        {
            "rules_primary": "If the highest temperature recorded in Austin Bergstrom for June 03, 2026, is greater than 80.",
            "rules_secondary": "The official value is the NWS Climatological Report (Daily).",
        }
        for _ in range(6)
    ]
    result = audit.event_binding_row("KXHIGHAUS-26JUN04", "KAUS", "2026-06-04", records)
    assert result["primary_rule_date_match_count"] == 0
    assert result["market_rules_with_station_cli_code"] == 0
    assert result["market_rules_with_latest_version_instruction"] == 0
    assert result["secondary_rule_text_consistent_across_ladder"] is True


def test_event_binding_rejects_incomplete_ladder():
    with pytest.raises(audit.RuleAuditError, match="expected six"):
        audit.event_binding_row("KXHIGHTSEA-26APR01", "KSEA", "2026-04-01", [])
