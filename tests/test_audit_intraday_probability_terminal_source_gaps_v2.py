from __future__ import annotations

import importlib.util
from datetime import datetime, timezone
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = (
    ROOT / "scripts/research/audit_intraday_probability_terminal_source_gaps_v2.py"
)
SPEC = importlib.util.spec_from_file_location("terminal_gap_audit_v2", SCRIPT)
audit = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(audit)


def test_hrrr_short_cycle_checks_exact_next_hour_on_both_archives():
    cycle = datetime(2019, 3, 11, 12, tzinfo=timezone.utc)
    urls = audit.hrrr_terminal_check_urls(
        cycle,
        {"missing_reason": "hrrr_grib_forecast_length_not_allowed:7"},
    )
    assert urls == [
        "https://noaa-hrrr-bdp-pds.s3.amazonaws.com/"
        "hrrr.20190311/conus/hrrr.t12z.wrfsfcf08.grib2.idx",
        "https://storage.googleapis.com/high-resolution-rapid-refresh/"
        "hrrr.20190311/conus/hrrr.t12z.wrfsfcf08.grib2.idx",
    ]


def test_hrrr_mirror_failure_extracts_only_exact_object_urls():
    cycle = datetime(2022, 2, 26, 18, tzinfo=timezone.utc)
    aws = (
        "https://noaa-hrrr-bdp-pds.s3.amazonaws.com/"
        "hrrr.20220226/conus/hrrr.t18z.wrfsfcf12.grib2"
    )
    gcs = (
        "https://storage.googleapis.com/high-resolution-rapid-refresh/"
        "hrrr.20220226/conus/hrrr.t18z.wrfsfcf12.grib2"
    )
    reason = (
        "hrrr_public_mirrors_failed:"
        f"{audit.HRRR_AWS_BASE}:source_not_listed:grib_returned_http_404:{aws}|"
        f"{audit.HRRR_GCS_BASE}:source_not_listed:grib_returned_http_404:{gcs}"
    )
    assert audit.hrrr_terminal_check_urls(
        cycle, {"missing_reason": reason}
    ) == sorted([aws, gcs])


def test_gefs_neighbor_control_changes_member_without_changing_cycle_or_lead():
    target = (
        "https://noaa-gefs-pds.s3.amazonaws.com/gefs.20210209/18/atmos/"
        "pgrb2ap5/gec00.t18z.pgrb2a.0p50.f036.idx"
    )
    assert audit.gefs_neighbor_control_url(target) == target.replace(
        "gec00.t18z", "gep01.t18z"
    )
