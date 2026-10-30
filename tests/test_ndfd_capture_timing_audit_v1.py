from __future__ import annotations

from scripts.research import audit_ndfd_capture_timing_v1 as timing


def test_cycle_clock_audit_uses_local_receipt_and_first_grib_band() -> None:
    entry = {
        "key": "wmo/maxt/2026/10/30/YGUZ98_KWBN_202610300306",
        "source_receipt_utc": "2026-10-30T03:15:56.591Z",
        "parsed": {
            "wmo": {"issue_time_utc": "2026-10-30T03:06:00.000Z"},
            "bands": [{"forecast_reference_time_utc": "2026-10-30T03:30:00.000Z"}],
        },
    }

    row = timing.cycle_clock_rows([entry])[0]

    assert row["reference_minus_issue_minutes"] == 24
    assert round(row["receipt_before_reference_minutes"], 6) == 14.056817


def test_receipt_window_uses_half_open_interval_boundaries() -> None:
    rows = [
        {
            "event_date_if_unambiguous": "2026-10-30",
            "successful_get_receipt_utc": receipt,
            "interval_start_utc": "2026-10-30T12:00:00Z",
            "interval_end_utc": "2026-10-31T00:00:00Z",
        }
        for receipt in (
            "2026-10-30T11:59:59Z",
            "2026-10-30T12:00:00Z",
            "2026-10-31T00:00:00Z",
        )
    ]

    summary = timing.summarize_receipt_window(rows, "2026-10-30")

    assert summary["receipt_before_interval_start"] == 1
    assert summary["receipt_during_interval"] == 1
    assert summary["receipt_at_or_after_interval_end"] == 1
    assert summary["row_count"] == 3
