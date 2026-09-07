from __future__ import annotations

import pandas as pd

from scripts.research.audit_legacy_openmeteo_validity_v2 import daily_global_frame, peak_timing_rows


def test_daily_global_frame_reconstructs_fahrenheit_and_ecmwf_fallback() -> None:
    payload = {
        "daily": {
            "time": ["2026-02-12", "2026-02-13"],
            "temperature_2m_max_gfs_seamless": [17.3, 16.6],
            "temperature_2m_max_icon_global": [16.0, 15.1],
            "temperature_2m_max_gem_global": [14.9, 15.4],
            "temperature_2m_max_ecmwf_ifs04": [None, 15.0],
            "temperature_2m_max_ecmwf_ifs025": [15.6, 14.5],
        }
    }

    frame = daily_global_frame(payload)

    assert frame.loc[0, "gfs_seamless"] == 63.14
    assert frame.loc[0, "ecmwf"] == 60.08
    assert frame.loc[1, "ecmwf"] == 59.0


def test_peak_timing_marks_a_post_decision_daily_max() -> None:
    payload = {
        "hourly": {
            "time": ["2026-02-12T09:00", "2026-02-12T10:00", "2026-02-12T19:00"],
            "temperature_2m_gfs_seamless": [10.0, 11.0, 20.0],
        }
    }
    station_rows = pd.DataFrame(
        {
            "station": ["KATL"],
            "event_local_date": ["2026-02-12"],
            "decision_time_utc": [pd.Timestamp("2026-02-12T10:00:00Z")],
        }
    )

    rows = peak_timing_rows(
        payload,
        "temperature_2m_gfs_seamless",
        True,
        "GMT",
        station_rows,
        "gfs",
    )

    assert len(rows) == 1
    assert rows[0]["first_peak_hours_after_decision"] == 9.0
