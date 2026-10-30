from __future__ import annotations

import pytest

from scripts.research import ndfd_asof_decision_features_v1 as features


def source_row(
    *,
    key: str,
    receipt: str | None,
    issue: str,
    temperature_f: float,
    last_modified: str = "2026-10-29T08:00:00Z",
) -> dict:
    return {
        "station": "KATL",
        "event_date_if_unambiguous": "2026-10-29",
        "availability_basis": "successful_get_response_receipt" if receipt else "unknown_no_local_receipt",
        "successful_get_receipt_utc": receipt,
        "archive_last_modified_utc": last_modified,
        "source_object_key": key,
        "source_object_sha256": key[-64:].ljust(64, "0"),
        "wmo_issue_time_utc": issue,
        "forecast_reference_time_utc": "2026-10-29T09:00:00Z",
        "band": 1,
        "max_temperature_f": temperature_f,
        "max_temperature_c": (temperature_f - 32.0) * 5.0 / 9.0,
        "forecast_seconds": 10800,
        "interval_start_utc": "2026-10-29T12:00:00Z",
        "interval_end_utc": "2026-10-30T00:00:00Z",
        "interval_duration_seconds": 43200,
    }


def test_selects_latest_local_receipt_strictly_before_decision() -> None:
    rows = [
        source_row(
            key="old-" + "a" * 64,
            receipt="2026-10-29T09:00:00Z",
            issue="2026-10-29T08:00:00Z",
            temperature_f=73.0,
        ),
        source_row(
            key="new-" + "b" * 64,
            receipt="2026-10-29T10:00:00Z",
            issue="2026-10-29T09:00:00Z",
            temperature_f=75.0,
        ),
        source_row(
            key="simultaneous-" + "c" * 64,
            receipt="2026-10-29T11:00:00Z",
            issue="2026-10-29T10:00:00Z",
            temperature_f=80.0,
            last_modified="2026-10-29T08:30:00Z",
        ),
    ]

    selected = features.select_latest_available(
        rows,
        station="KATL",
        event_date="2026-10-29",
        decision_time_utc="2026-10-29T11:00:00Z",
    )

    assert selected is not None
    assert selected["source_object_key"].startswith("new-")
    assert selected["max_temperature_f"] == 75.0


def test_archive_last_modified_cannot_substitute_for_local_receipt() -> None:
    row = source_row(
        key="archive-only-" + "d" * 64,
        receipt=None,
        issue="2026-10-29T08:00:00Z",
        temperature_f=78.0,
        last_modified="2026-10-29T08:00:00Z",
    )

    assert features.select_latest_available(
        [row],
        station="KATL",
        event_date="2026-10-29",
        decision_time_utc="2026-10-29T12:00:00Z",
    ) is None


def test_ambiguous_equal_latest_receipts_fail_closed() -> None:
    rows = [
        source_row(
            key="first-" + "e" * 64,
            receipt="2026-10-29T10:00:00Z",
            issue="2026-10-29T09:00:00Z",
            temperature_f=75.0,
        ),
        source_row(
            key="second-" + "f" * 64,
            receipt="2026-10-29T10:00:00Z",
            issue="2026-10-29T09:30:00Z",
            temperature_f=77.0,
        ),
    ]

    with pytest.raises(ValueError, match="ambiguous latest local receipt"):
        features.select_latest_available(
            rows,
            station="KATL",
            event_date="2026-10-29",
            decision_time_utc="2026-10-29T11:00:00Z",
        )


def test_grid_has_57_civil_local_decisions_across_fall_transition() -> None:
    grid = features.decision_grid("2026-11-01", "America/New_York")

    assert len(grid) == 57
    assert grid[0] == ("2026-11-01T05:00:00-05:00", "2026-11-01T10:00:00.000Z")
    assert grid[-1] == ("2026-11-01T19:00:00-05:00", "2026-11-02T00:00:00.000Z")


def test_decisions_after_capture_cutoff_are_not_materialized_as_available() -> None:
    row = source_row(
        key="prior-" + "g" * 64,
        receipt="2026-10-29T10:00:00Z",
        issue="2026-10-29T09:00:00Z",
        temperature_f=75.0,
    )

    result = features.feature_row(
        [row],
        station="KATL",
        event_date="2026-10-29",
        decision_local="2026-10-29T12:00:00-04:00",
        decision_utc="2026-10-29T16:00:00Z",
        capture_cutoff_utc="2026-10-30T03:30:59.504Z",
    )

    assert result["source_status"] == "selected_latest_local_receipt"
    assert result["source_available_at_decision"] is True
    assert result["feature_semantics"] == "NDFD MaxT over its encoded GRIB interval; not a full fixed-LST daily maximum"

    future = features.feature_row(
        [row],
        station="KATL",
        event_date="2026-10-29",
        decision_local="2026-10-31T12:00:00-04:00",
        decision_utc="2026-10-31T16:00:00Z",
        capture_cutoff_utc="2026-10-30T03:30:59.504Z",
    )

    assert future["source_status"] == "decision_after_capture_cutoff"
    assert future["source_available_at_decision"] is False
    assert "source_object_key" not in future
