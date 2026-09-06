import csv
import copy
import importlib.util
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest


PATH = (
    Path(__file__).resolve().parents[1]
    / "scripts/research/audit_geographic_v2_timestamp_readiness_v1.py"
)
SPEC = importlib.util.spec_from_file_location("geographic_v2_timestamp_audit", PATH)
MODULE = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(MODULE)


STATION = {
    "station": "KATL",
    "city_name": "Atlanta Hartsfield-Jackson",
    "lat": 33.6407,
    "lon": -84.4277,
    "timezone": "America/New_York",
}


def _source_row(
    *,
    station: str = "KATL",
    run_time: datetime = datetime(2026, 1, 1, tzinfo=timezone.utc),
    lead: int = 0,
) -> dict[str, str]:
    valid = run_time + timedelta(hours=lead)
    grib = (
        "https://noaa-gfs-bdp-pds.s3.amazonaws.com/"
        f"gfs.{run_time:%Y%m%d}/{run_time:%H}/atmos/"
        f"gfs.t{run_time:%H}z.pgrb2.0p25.f{lead:03d}"
    )
    row = {column: "" for column in MODULE.SNAPSHOT_COLUMNS}
    row.update(
        {
            "source_schema_version": "3",
            "policy_canonical_sha256": MODULE.EXPECTED_POLICY_CANONICAL_SHA256,
            "collector_normalized_sha256": MODULE.EXPECTED_COLLECTOR_SHA256,
            "station": station,
            "city_name": STATION["city_name"],
            "latitude": str(STATION["lat"]),
            "longitude": str(STATION["lon"]),
            "timezone": STATION["timezone"],
            "event_date": valid.date().isoformat(),
            "model_key": "gfs_025",
            "run_time_utc": MODULE.iso_utc(run_time),
            "forecast_horizon_hour": str(lead),
            "forecast_valid_time_utc": MODULE.iso_utc(valid),
            "temperature_2m_f": "72.5",
            "grid_latitude": str(STATION["lat"]),
            "grid_longitude": str(STATION["lon"]),
            "noaa_grib_url": grib,
            "noaa_idx_url": f"{grib}.idx",
            "noaa_byte_range": "0-9",
            "noaa_grib_last_modified_utc": "2025-12-31T23:00:00Z",
            "noaa_idx_last_modified_utc": "2025-12-31T23:01:00Z",
            "source_availability_time_utc": "2025-12-31T23:01:00Z",
            "noaa_initial_access_time_utc": "2026-01-01T00:00:00Z",
            "noaa_recheck_access_time_utc": "2026-01-01T00:01:00Z",
            "noaa_grib_etag": '"grib-etag"',
            "noaa_idx_etag": '"idx-etag"',
            "noaa_grib_range_etag": '"grib-etag"',
            "noaa_idx_get_etag": '"idx-etag"',
            "noaa_grib_recheck_etag": '"grib-etag"',
            "noaa_idx_recheck_etag": '"idx-etag"',
            "noaa_grib_range_last_modified_utc": "2025-12-31T23:00:00Z",
            "noaa_idx_get_last_modified_utc": "2025-12-31T23:01:00Z",
            "noaa_grib_recheck_last_modified_utc": "2025-12-31T23:00:00Z",
            "noaa_idx_recheck_last_modified_utc": "2025-12-31T23:01:00Z",
            "noaa_grib_object_length": "100",
            "noaa_idx_object_length": "20",
            "noaa_grib_range_content_length": "10",
            "noaa_grib_content_range": "bytes 0-9/100",
            "noaa_grib_range_payload_sha256": "a" * 64,
            "noaa_idx_full_payload_sha256": "b" * 64,
            "noaa_grib_sha256": "a" * 64,
            "noaa_idx_sha256": "b" * 64,
            "http_status_grib_head_initial": "200",
            "http_status_idx_head_initial": "200",
            "http_status_grib_range_get": "206",
            "http_status_idx_get": "200",
            "http_status_grib_head_recheck": "200",
            "http_status_idx_head_recheck": "200",
            "http_status_grib": "206",
            "http_status_idx": "200",
            "status": "ok",
            "error": "",
        }
    )
    row["source_record_sha256"] = MODULE.normalized_source_row_hash(row)
    return row


def _compact_rows(expected_times, *, availability=None):
    if availability is None:
        availability = datetime(2026, 3, 8, 9, 0, tzinfo=timezone.utc)
    return [
        MODULE.CompactSnapshotRow(
            source_record_sha256=f"{index:064x}",
            forecast_valid_time_utc=value,
            temperature_2m_f=60.0 + index,
            source_availability_time_utc=availability,
            noaa_initial_access_time_utc=availability + timedelta(minutes=1),
            noaa_recheck_access_time_utc=availability + timedelta(minutes=2),
        )
        for index, value in enumerate(expected_times)
    ]


def _summary(expected_times, availability):
    hashes = MODULE.object_sha256([MODULE.iso_utc(value) for value in expected_times])
    return {
        "expected_valid_time_sha256": hashes,
        "collected_valid_time_sha256": hashes,
        "trajectory_availability_time_utc": MODULE.iso_utc(availability),
    }


def test_dst_hours_are_real_utc_hours_for_local_day():
    spring = MODULE.expected_valid_times("2026-03-08", "America/Chicago")
    fall = MODULE.expected_valid_times("2026-11-01", "America/Chicago")
    normal = MODULE.expected_valid_times("2026-04-01", "America/Chicago")
    assert len(spring) == 23
    assert len(fall) == 25
    assert len(normal) == 24
    assert MODULE.iso_utc(spring[0]) == "2026-03-08T06:00:00Z"
    assert MODULE.iso_utc(fall[-1]) == "2026-11-02T05:00:00Z"


@pytest.mark.parametrize(
    ("field", "value", "reason"),
    [
        ("source_record_sha256", "0" * 64, "source_record_sha256"),
        ("noaa_grib_range_etag", '"different"', "grib_etag_lineage"),
        ("source_availability_time_utc", "2026-01-01T00:00:00Z", "source_availability_max"),
    ],
)
def test_changed_source_certificate_is_rejected(field, value, reason):
    row = _source_row()
    row[field] = value
    if field != "source_record_sha256":
        row["source_record_sha256"] = MODULE.normalized_source_row_hash(row)
    reasons = MODULE.validate_snapshot_row(row, STATION)
    assert reason in reasons


@pytest.mark.parametrize(
    ("field", "value", "reasons"),
    [
        ("station", "KSEA", {"station", "timezone"}),
        ("run_time_utc", "2026-01-01T06:00:00Z", {"run_lead_valid_time", "noaa_grib_url"}),
    ],
)
def test_cross_station_or_run_substitution_is_rejected(field, value, reasons):
    row = _source_row()
    row[field] = value
    if field == "station":
        row["timezone"] = "America/Los_Angeles"
    row["source_record_sha256"] = MODULE.normalized_source_row_hash(row)
    observed = set(MODULE.validate_snapshot_row(row, STATION))
    assert reasons.issubset(observed)


def test_late_slice_invalidates_whole_trajectory_and_missing_duplicate_hours():
    expected = MODULE.expected_valid_times("2026-03-08", "America/Chicago")
    cutoff = datetime(2026, 3, 8, 9, 45, tzinfo=timezone.utc)
    available = datetime(2026, 3, 8, 9, 30, tzinfo=timezone.utc)
    summary = _summary(expected, available)
    rows = _compact_rows(expected, availability=available)

    late = copy.copy(rows[-1])
    late = MODULE.CompactSnapshotRow(
        source_record_sha256=late.source_record_sha256,
        forecast_valid_time_utc=late.forecast_valid_time_utc,
        temperature_2m_f=late.temperature_2m_f,
        source_availability_time_utc=cutoff + timedelta(seconds=1),
        noaa_initial_access_time_utc=late.noaa_initial_access_time_utc,
        noaa_recheck_access_time_utc=late.noaa_recheck_access_time_utc,
    )
    late_result = MODULE.validate_trajectory_rows(expected, [*rows[:-1], late], summary, cutoff)
    assert "late_whole_trajectory_availability" in late_result["reason_codes"]

    missing_result = MODULE.validate_trajectory_rows(expected, rows[:-1], summary, cutoff)
    assert "missing_valid_hour" in missing_result["reason_codes"]

    duplicate_result = MODULE.validate_trajectory_rows(expected, [*rows, rows[-1]], summary, cutoff)
    assert "duplicate_valid_hour" in duplicate_result["reason_codes"]


def test_latest_eligible_run_is_selected_and_error_history_is_explicit():
    expected = MODULE.expected_valid_times("2026-04-01", STATION["timezone"])
    available = datetime(2026, 4, 1, 8, 30, tzinfo=timezone.utc)
    old = MODULE.CandidateCycle(
        "KATL", "2026-04-01", "gfs_025", datetime(2026, 3, 31, 18, tzinfo=timezone.utc), expected
    )
    new = MODULE.CandidateCycle(
        "KATL", "2026-04-01", "gfs_025", datetime(2026, 4, 1, 0, tzinfo=timezone.utc), expected
    )
    error_only = MODULE.CandidateCycle(
        "KATL", "2026-04-01", "gfs_025", datetime(2026, 4, 1, 6, tzinfo=timezone.utc), expected
    )
    expected_candidates = {("KATL", "2026-04-01", "gfs_025"): [old, new, error_only]}
    summary_rows = {
        candidate.key: _summary(expected, available)
        for candidate in (old, new)
    }
    summary_rows[old.key].update({"status": "complete", "error": ""})
    summary_rows[new.key].update({"status": "complete", "error": ""})
    rows_by_key = {
        old.key: [summary_rows[old.key]],
        new.key: [summary_rows[new.key], {
            "status": "error",
            "error": "transient mirror failure",
            "run_time_utc": new.key[-1],
        }],
        error_only.key: [{"status": "error", "error": "no rows", "run_time_utc": error_only.key[-1]}],
    }
    snapshots = {
        candidate.key: {
            row.forecast_valid_time_utc: row
            for row in _compact_rows(expected, availability=available)
        }
        for candidate in (old, new, error_only)
    }
    audits, selected = MODULE.audit_candidates(
        expected_candidates,
        {"KATL": STATION},
        {"noaa_safety_margin_minutes": 15},
        {"valid_complete": summary_rows, "rows_by_key": rows_by_key},
        {"groups": snapshots},
        {"snapshots_katl.csv": "f" * 64},
        "m" * 64,
    )
    assert selected[("KATL", "2026-04-01", "gfs_025")].candidate.run_time_utc == new.run_time_utc
    error_audit = next(item for item in audits if item.candidate is error_only)
    assert not error_audit.eligible
    assert "summary_failure_or_missing" in error_audit.reason_codes
    assert error_audit.summary_error_history[0]["error"] == "no rows"


@pytest.mark.parametrize("event_date", ["2026-03-08", "2026-04-01", "2026-11-01"])
def test_selected_daily_bounds_end_at_next_local_midnight(event_date):
    from zoneinfo import ZoneInfo

    expected = MODULE.expected_valid_times(event_date, STATION["timezone"])
    candidate = MODULE.CandidateCycle(
        "KATL", event_date, "gfs_025", expected[0] - timedelta(hours=12), expected
    )
    item = MODULE.CandidateAudit(
        candidate=candidate, timezone=STATION["timezone"], decision_local="",
        decision_utc=expected[0], cutoff_utc=expected[0], summary_row=None,
        summary_row_sha256="", summary_error_history=[], snapshot_file="",
        snapshot_file_sha256="", valid_hours=len(expected), availability_utc=None,
        row_hashes=[], max_temperature_f=70.0, max_temperature_valid_time_utc=expected[0],
        eligible=True, selection_status="selected", reason_codes=[],
    )
    row, = MODULE.selected_daily_rows(
        {("KATL", event_date, "gfs_025"): item}, {"KATL": STATION},
        {"noaa_safety_margin_minutes": 15}, "m" * 64,
    )
    start = datetime.fromisoformat(row["utc_day_start"].replace("Z", "+00:00"))
    end = datetime.fromisoformat(row["utc_day_end"].replace("Z", "+00:00"))
    next_midnight = (
        datetime.fromisoformat(event_date).replace(tzinfo=ZoneInfo(STATION["timezone"]))
        + timedelta(days=1)
    )
    assert end == next_midnight.astimezone(timezone.utc)
    assert end - start == timedelta(hours=len(expected))


def test_write_gzip_csv_is_deterministic():
    scratch = MODULE.ROOT / ".codex_tmp"
    scratch.mkdir(exist_ok=True)
    first = scratch / "geographic_timestamp_test_first.csv.gz"
    second = scratch / "geographic_timestamp_test_second.csv.gz"
    rows = [{"a": "1", "b": "x"}, {"a": "2", "b": "y"}]
    try:
        MODULE.write_gz_csv(first, ["a", "b"], rows)
        MODULE.write_gz_csv(second, ["a", "b"], rows)
        assert first.read_bytes() == second.read_bytes()
        with gzip_open_text(first) as handle:
            assert list(csv.DictReader(handle)) == rows
    finally:
        first.unlink(missing_ok=True)
        second.unlink(missing_ok=True)


def gzip_open_text(path):
    import gzip

    return gzip.open(path, "rt", encoding="utf-8", newline="")
