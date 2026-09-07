from __future__ import annotations

import importlib.util
from datetime import datetime, timezone
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts/research/audit_intraday_settlement_running_lower_bound_v1.py"
SPEC = importlib.util.spec_from_file_location("running_bound_audit", SCRIPT)
assert SPEC and SPEC.loader
audit = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(audit)


def obs(
    utc: str,
    value: float,
    local_standard: str,
    source: str = "page2",
) -> dict[str, object]:
    observed = audit.parse_utc(utc)
    return {
        "station": "KTEST",
        "observation_time_utc": utc,
        "assumed_available_at_utc": utc,
        "local_standard_time": local_standard,
        "source_product": source,
        "source_quality_flag": "unflagged",
        "_observed": observed,
        "_available": observed,
        "_value": value,
        "_civil_date": observed.astimezone(audit.ZoneInfo("America/New_York")).date().isoformat(),
        "_lst_date": local_standard[:10],
    }


def test_quality_filter_matches_frozen_isolated_spike_rule() -> None:
    policy = {
        "policy_id": "causal_isolated_spike_confirmation_v1",
        "lookback_minutes": 10,
        "confirmation_window_minutes": 5,
        "minimum_prior_observations": 3,
        "deviation_from_prior_median_f": 5,
        "confirmation_tolerance_f": 2,
    }
    rows = [
        obs("2026-06-01T14:00:00Z", 70, "2026-06-01T09:00:00"),
        obs("2026-06-01T14:01:00Z", 70, "2026-06-01T09:01:00"),
        obs("2026-06-01T14:02:00Z", 71, "2026-06-01T09:02:00"),
        obs("2026-06-01T14:03:00Z", 90, "2026-06-01T09:03:00"),
        obs("2026-06-01T14:04:00Z", 71, "2026-06-01T09:04:00"),
    ]
    accepted, rejected = audit._quality_filter(rows, policy)
    assert [row["_value"] for row in accepted] == [70, 70, 71, 71]
    assert [row["_value"] for row in rejected] == [90]


def test_local_standard_day_excludes_dst_midnight_civil_observation() -> None:
    # 04:30Z is 00:30 EDT but 23:30 local-standard-time on the prior ASOS day.
    rows = [
        obs("2026-06-01T04:30:00Z", 81, "2026-05-31T23:30:00"),
        obs("2026-06-01T05:30:00Z", 79, "2026-06-01T00:30:00"),
    ]
    config = {"timezone": "America/New_York"}
    civil, civil_record, _ = audit.reconstruct_decision_max(
        rows, config, "2026-06-01", "2026-06-01T06:00:00Z", day_basis="civil"
    )
    lst, lst_record, _ = audit.reconstruct_decision_max(
        rows,
        config,
        "2026-06-01",
        "2026-06-01T06:00:00Z",
        day_basis="local_standard",
    )
    assert civil == 81
    assert civil_record and civil_record["_lst_date"] == "2026-05-31"
    assert lst == 79
    assert lst_record and lst_record["_lst_date"] == "2026-06-01"


def test_naive_absorbing_floor_can_create_certain_false_threshold() -> None:
    probabilities = [0.5] * len(audit.GRID)
    bound = 71.0
    label = 70.0
    target = audit.target_survival(label)
    floored = audit.apply_naive_absorbing_floor(probabilities, bound)
    index_71 = audit.GRID.index(71)
    assert target[index_71] == 0.0
    assert floored[index_71] == 1.0
    # The forced 71F survival term alone contributes a full unit of squared error.
    assert (floored[index_71] - target[index_71]) ** 2 == 1.0


def test_strict_integer_below_raw_candidate_is_not_an_identity_floor() -> None:
    assert audit.candidate_value("strict_integer_below_raw", 80.0, None) == 79.0
    assert audit.candidate_value("strict_integer_below_raw", 80.6, None) == 80.0


def test_equal_station_date_aggregation_matches_v5_weighting() -> None:
    rows = [
        {"station": "A", "event_local_date": "2026-01-01", "x": 1.0},
        {"station": "A", "event_local_date": "2026-01-01", "x": 3.0},
        {"station": "A", "event_local_date": "2026-01-02", "x": 6.0},
        {"station": "B", "event_local_date": "2026-01-01", "x": 10.0},
    ]
    # A: date means 2 and 6 -> 4. B: 10. Equal station mean -> 7.
    assert audit.aggregate_equal_station_date(rows, "x") == 7.0


def test_page2_rolling5_uses_asos_midpoint_up_rounding() -> None:
    rows = [
        obs("2026-06-01T14:00:00Z", 100, "2026-06-01T09:00:00"),
        obs("2026-06-01T14:01:00Z", 101, "2026-06-01T09:01:00"),
        obs("2026-06-01T14:02:00Z", 101, "2026-06-01T09:02:00"),
        obs("2026-06-01T14:03:00Z", 100, "2026-06-01T09:03:00"),
        # Four-value average is 100.5, which ASOS rounds upward to 101 F.
    ]
    assert (
        audit.reconstruct_page2_rolling5_lst_max(
            rows, "2026-06-01", "2026-06-01T14:05:00Z"
        )
        == 101.0
    )


def test_page2_rolling5_can_apply_frozen_causal_qc_before_averaging() -> None:
    policy = {
        "policy_id": "causal_isolated_spike_confirmation_v1",
        "lookback_minutes": 10,
        "confirmation_window_minutes": 5,
        "minimum_prior_observations": 3,
        "deviation_from_prior_median_f": 5,
        "confirmation_tolerance_f": 2,
    }
    rows = [
        obs("2026-06-01T14:00:00Z", 70, "2026-06-01T09:00:00"),
        obs("2026-06-01T14:01:00Z", 70, "2026-06-01T09:01:00"),
        obs("2026-06-01T14:02:00Z", 70, "2026-06-01T09:02:00"),
        obs("2026-06-01T14:03:00Z", 90, "2026-06-01T09:03:00"),
        obs("2026-06-01T14:04:00Z", 70, "2026-06-01T09:04:00"),
        obs("2026-06-01T14:05:00Z", 70, "2026-06-01T09:05:00"),
    ]
    unfiltered = audit.reconstruct_page2_rolling5_lst_max(
        rows, "2026-06-01", "2026-06-01T14:06:00Z"
    )
    filtered = audit.reconstruct_page2_rolling5_lst_max(
        rows,
        "2026-06-01",
        "2026-06-01T14:06:00Z",
        quality_policy=policy,
    )
    assert unfiltered and unfiltered > 70
    assert filtered == 70
