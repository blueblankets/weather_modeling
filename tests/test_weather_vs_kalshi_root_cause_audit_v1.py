import importlib.util
import math
from pathlib import Path

import numpy as np
import pytest


MODULE_PATH = (
    Path(__file__).parents[1]
    / "scripts"
    / "research"
    / "weather_vs_kalshi_root_cause_audit_v1.py"
)
SPEC = importlib.util.spec_from_file_location("weather_vs_kalshi_root_cause_audit_v1", MODULE_PATH)
audit = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(audit)


def contracts():
    return audit.ordered_contracts(
        {
            "LOW": ("less", "", "51"),
            "51-52": ("between", "51", "52"),
            "53-54": ("between", "53", "54"),
            "55-56": ("between", "55", "56"),
            "57-58": ("between", "57", "58"),
            "HIGH": ("greater", "58", ""),
        }
    )


def test_correct_partition_uses_integer_survival_semantics():
    result = audit.weather_probabilities(54.25, 1.4, contracts())
    survival = lambda threshold: 1.0 / (1.0 + math.exp(-(54.25 - threshold) / 1.4))
    expected = [
        1 - survival(51),
        survival(51) - survival(53),
        survival(53) - survival(55),
        survival(55) - survival(57),
        survival(57) - survival(59),
        survival(59),
    ]
    assert result == pytest.approx(expected)
    assert sum(result) == pytest.approx(1.0)
    assert all(value >= 0 for value in result)
    assert result != pytest.approx(audit.legacy_probabilities(54.25, 1.4, contracts()))


def test_payout_semantics_cover_lower_interior_and_upper_contracts():
    expected = {50: 0, 51: 1, 52: 1, 53: 2, 58: 4, 59: 5}
    assert {value: audit.contract_winner(float(value), contracts()) for value in expected} == expected
    with pytest.raises(audit.AuditError):
        audit.contract_winner(52.5, contracts())


def test_rps_matches_manual_ordered_cumulative_score():
    probability = [0.05, 0.15, 0.50, 0.20, 0.08, 0.02]
    expected = sum((left - right) ** 2 for left, right in zip(np.cumsum(probability)[:5], [0, 0, 1, 1, 1])) / 5
    assert audit.rps(probability, 2) == pytest.approx(expected)


def test_forward_match_timestamp_rules_accept_exact_and_15_minute_boundary():
    exact = {
        "decision_time_utc": "2026-01-01T12:00:00Z",
        "selected_quote_epochs": "1767268800|1767268800|1767268800|1767268800|1767268800|1767268800",
        "market_completion_epoch": "1767268800",
        "exact_same_minute": "1",
    }
    audit.validate_match_timestamps(exact)
    boundary = dict(exact)
    boundary["selected_quote_epochs"] = "1767268800|1767268860|1767268920|1767268980|1767269040|1767269700"
    boundary["market_completion_epoch"] = "1767269700"
    boundary["exact_same_minute"] = "0"
    audit.validate_match_timestamps(boundary)
    too_late = dict(boundary, market_completion_epoch="1767269760")
    too_late["selected_quote_epochs"] = boundary["selected_quote_epochs"].replace("1767269700", "1767269760")
    with pytest.raises(audit.AuditError):
        audit.validate_match_timestamps(too_late)


def test_weighted_empirical_residual_mapping_matches_brute_force():
    residuals = np.asarray([-4.0, -1.0, 0.0, 0.49, 0.5, 3.0, 7.0])
    weights = np.asarray([1, 2, 1, 1, 2, 1, 2], dtype=float)
    weights /= weights.sum()
    location = 54.0
    result = audit.empirical_probabilities(
        location,
        audit.empirical_distribution(residuals, weights),
        contracts(),
    )
    brute = np.zeros(6)
    for residual, weight in zip(residuals, weights, strict=True):
        rounded = audit.round_settlement(location + residual)
        brute[audit.contract_winner(float(rounded), contracts())] += weight
    assert result == pytest.approx(brute)
    assert sum(result) == pytest.approx(1.0)


def test_station_date_aggregation_averages_decisions_then_dates_then_stations(monkeypatch):
    monkeypatch.setattr(audit, "BOOTSTRAP_REPLICATES", 200)
    rows = []
    for station, date, c1 in (
        ("A", "d1", 0.1), ("A", "d1", 0.3), ("A", "d2", 0.6), ("B", "d1", 0.8)
    ):
        row = {"station": station, "event_local_date": date}
        for arm in audit.ARMS:
            row[f"{arm}_rps"] = 0.01 if arm == "market" else c1
            row[f"{arm}_probabilities"] = audit.encode([1 / 6] * 6)
            row[f"{arm}_winning_probability"] = 1 / 6
            row[f"{arm}_entropy"] = math.log(6)
        row["winner_index"] = 0
        rows.append(row)
    result = audit.summarize_group(rows)
    assert result["arms"]["c1_fixed"]["rps"] == pytest.approx(0.6)
    assert result["arms"]["market"]["rps"] == pytest.approx(0.01)
    assert result["station_dates"] == 3
    assert result["stations"] == 2
