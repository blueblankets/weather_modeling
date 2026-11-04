from __future__ import annotations

import importlib.util
import hashlib
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pytest

MODULE_PATH = (
    Path(__file__).resolve().parents[1]
    / "scripts"
    / "research"
    / "audit_rrfs_tmax_cycle_v1.py"
)
SPEC = importlib.util.spec_from_file_location("audit_rrfs_tmax_cycle_v1", MODULE_PATH)
assert SPEC and SPEC.loader
rrfs = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = rrfs
SPEC.loader.exec_module(rrfs)

CYCLE = datetime(2026, 10, 29, 0, tzinfo=timezone.utc)
INDEX = "\n".join(
    [
        "1:0:d=2026102900:TMP:2 m above ground:1 hour fcst:",
        "79:100:d=2026102900:TMAX:2 m above ground:0-1 hour max fcst:",
        "80:200:d=2026102900:TMAX:2 m above ground:1-2 hour max fcst:",
        "81:350:d=2026102900:RH:2 m above ground:1 hour fcst:",
    ]
)
LONG_LEAD_INDEX = "\n".join(
    [
        "85:500:d=2026102900:TMAX:2 m above ground:28-29 hour max fcst:",
        "86:650:d=2026102900:TMAX:2 m above ground:31-32 hour max fcst:",
        "87:800:d=2026102900:TMAX:2 m above ground:83-84 hour max fcst:",
        "88:900:d=2026102900:RH:2 m above ground:84 hour fcst:",
    ]
)


def valid_metadata() -> dict[str, Any]:
    return {
        "short_name": "tmax",
        "type_of_level": "heightAboveGround",
        "level": 2,
        "units": "K",
        "step_type": "max",
        "start_step": 0,
        "end_step": 1,
        "step_range": "0-1",
        "data_date": 20261029,
        "data_time": 0,
        "validity_date": 20261029,
        "validity_time": 100,
        "grid_type": "lambert",
        "ni": 1799,
        "nj": 1059,
        "number_of_data_points": 1905141,
        "statistical_processing": 2,
    }


def test_parse_cycle_requires_hour_aligned_utc() -> None:
    assert rrfs.parse_cycle("2026-10-29T00:00:00Z") == CYCLE
    with pytest.raises(rrfs.AuditError, match="UTC offset"):
        rrfs.parse_cycle("2026-10-29T00:00:00")
    with pytest.raises(rrfs.AuditError, match="aligned to the hour"):
        rrfs.parse_cycle("2026-10-29T00:15:00Z")


def test_audit_script_identity_is_content_bound() -> None:
    identity = rrfs.audit_script_identity()
    assert identity["path"] == "scripts/research/audit_rrfs_tmax_cycle_v1.py"
    assert identity["sha256"] == hashlib.sha256(MODULE_PATH.read_bytes()).hexdigest()


def test_source_urls_bind_cycle_feed_and_lead() -> None:
    urls = rrfs.source_urls(CYCLE, 2, "para")
    assert urls["nomads"].endswith(
        "/rrfs/para/rrfs.20261029/00/rrfs.t00z.2dfld.3km.f002.conus.grib2"
    )
    assert urls["s3"].endswith(
        "/rrfs.20261029/00/rrfs.t00z.2dfld.3km.f002.conus.grib2"
    )
    prod_urls = rrfs.source_urls(CYCLE, 2, "prod")
    assert set(prod_urls) == {"nomads", "s3"}
    assert prod_urls["nomads"].endswith(
        "/rrfs/prod/rrfs.20261029/00/rrfs.t00z.2dfld.3km.f002.conus.grib2"
    )
    assert prod_urls["s3"].endswith(
        "/rrfs.20261029/00/rrfs.t00z.2dfld.3km.f002.conus.grib2"
    )
    assert prod_urls["s3"].startswith(
        "https://noaa-rrfs-ops-pds.s3.amazonaws.com/"
    )
    assert rrfs.source_urls(CYCLE, 29, "para")["nomads"].endswith(
        "rrfs.t00z.2dfld.3km.f029.conus.grib2"
    )
    assert rrfs.source_urls(CYCLE, 84, "para")["nomads"].endswith(
        "rrfs.t00z.2dfld.3km.f084.conus.grib2"
    )
    with pytest.raises(rrfs.AuditError, match="lead hour"):
        rrfs.source_urls(CYCLE, 85, "para")
    short_cycle = datetime(2026, 10, 29, 3, tzinfo=timezone.utc)
    with pytest.raises(rrfs.AuditError, match="lead hour"):
        rrfs.source_urls(short_cycle, 19, "para")
    with pytest.raises(rrfs.AuditError, match="unsupported RRFS feed"):
        rrfs.source_urls(CYCLE, 1, "unknown")


def test_explicit_lead_hours_are_sorted_unique_and_cycle_bounded() -> None:
    assert rrfs.normalize_lead_hours(CYCLE, [32, 29, 31, 30]) == [29, 30, 31, 32]
    assert rrfs.normalize_lead_hours(CYCLE, None) == list(range(1, 19))
    with pytest.raises(rrfs.AuditError, match="at least one"):
        rrfs.normalize_lead_hours(CYCLE, [])
    with pytest.raises(rrfs.AuditError, match="duplicates"):
        rrfs.normalize_lead_hours(CYCLE, [29, 29])
    with pytest.raises(rrfs.AuditError, match="lead hours must be in"):
        rrfs.normalize_lead_hours(CYCLE, [85])
    short_cycle = datetime(2026, 10, 29, 3, tzinfo=timezone.utc)
    with pytest.raises(rrfs.AuditError, match="lead hours must be in"):
        rrfs.normalize_lead_hours(short_cycle, [19])


def test_custom_lead_output_path_cannot_overwrite_default_audit() -> None:
    default = rrfs.audit_output_path(CYCLE, "para", None)
    custom = rrfs.audit_output_path(CYCLE, "para", [32, 29])
    assert default.name == "TMAX_CYCLE_AUDIT_20261029T00Z_para.json"
    assert custom.name == "TMAX_CYCLE_AUDIT_20261029T00Z_para_f029-f032.json"
    assert default != custom


def test_single_endpoint_manifest_does_not_claim_mirror_parity() -> None:
    endpoint, parity = rrfs.summarize_endpoint_payloads(
        {"nomads": {"payload_sha256": "a" * 64}}
    )
    assert endpoint == "nomads"
    assert parity is None


def test_multiple_endpoint_payloads_must_match() -> None:
    endpoint, parity = rrfs.summarize_endpoint_payloads(
        {
            "nomads": {"payload_sha256": "a" * 64},
            "s3": {"payload_sha256": "a" * 64},
        }
    )
    assert endpoint == "s3"
    assert parity is True
    with pytest.raises(rrfs.AuditError, match="payload parity failed"):
        rrfs.summarize_endpoint_payloads(
            {
                "nomads": {"payload_sha256": "a" * 64},
                "s3": {"payload_sha256": "b" * 64},
            }
        )


def test_select_exact_hourly_tmax_record_and_next_offset() -> None:
    first = rrfs.parse_tmax_index_record(INDEX, CYCLE, 1)
    second = rrfs.parse_tmax_index_record(INDEX, CYCLE, 2)
    assert (first.start, first.end, first.byte_count) == (100, 199, 100)
    assert (second.start, second.end, second.byte_count) == (200, 349, 150)
    assert "0-1 hour max fcst" in first.line
    assert "1-2 hour max fcst" in second.line


def test_select_late_hourly_tmax_records_through_long_cycle_horizon() -> None:
    eastern_end = rrfs.parse_tmax_index_record(LONG_LEAD_INDEX, CYCLE, 29)
    pacific_end = rrfs.parse_tmax_index_record(LONG_LEAD_INDEX, CYCLE, 32)
    long_horizon = rrfs.parse_tmax_index_record(LONG_LEAD_INDEX, CYCLE, 84)
    assert (eastern_end.start, eastern_end.end) == (500, 649)
    assert (pacific_end.start, pacific_end.end) == (650, 799)
    assert (long_horizon.start, long_horizon.end) == (800, 899)


def test_index_selection_fails_closed_on_duplicate_or_wrong_cycle() -> None:
    duplicate = INDEX + "\n82:400:d=2026102900:TMAX:2 m above ground:0-1 hour max fcst:"
    with pytest.raises(rrfs.AuditError, match="exactly one"):
        rrfs.parse_tmax_index_record(duplicate, CYCLE, 1)
    with pytest.raises(rrfs.AuditError, match="exactly one"):
        rrfs.parse_tmax_index_record(INDEX, datetime(2026, 10, 29, 6, tzinfo=timezone.utc), 1)


def test_range_guard_requires_partial_response_exact_range_and_length() -> None:
    record = rrfs.IndexRecord("TMAX", 100, 109, 1)
    assert rrfs.validate_range_response(
        status=206,
        content_range="bytes 100-109/1000",
        payload=b"0123456789",
        record=record,
    ) == 1000
    with pytest.raises(rrfs.AuditError, match="expected 206"):
        rrfs.validate_range_response(
            status=200,
            content_range="",
            payload=b"full object",
            record=record,
        )
    with pytest.raises(rrfs.AuditError, match="does not match indexed range"):
        rrfs.validate_range_response(
            status=206,
            content_range="bytes 99-108/1000",
            payload=b"0123456789",
            record=record,
        )
    with pytest.raises(rrfs.AuditError, match="payload length"):
        rrfs.validate_range_response(
            status=206,
            content_range="bytes 100-109/1000",
            payload=b"short",
            record=record,
        )


def test_ignored_range_response_is_rejected_after_bounded_read(monkeypatch: pytest.MonkeyPatch) -> None:
    class FakeResponse:
        status = 200
        headers: dict[str, str] = {}

        def __init__(self) -> None:
            self.read_sizes: list[int] = []

        def __enter__(self) -> FakeResponse:
            return self

        def __exit__(self, *_: object) -> None:
            return None

        def geturl(self) -> str:
            return "https://example.invalid/large.grib2"

        def read(self, size: int) -> bytes:
            self.read_sizes.append(size)
            return b"x" * size

    response = FakeResponse()
    monkeypatch.setattr(rrfs, "urlopen", lambda *_args, **_kwargs: response)
    with pytest.raises(rrfs.AuditError, match="expected 206"):
        rrfs._request_bytes(
            "https://example.invalid/large.grib2",
            expected_status=206,
            byte_range=(100, 109),
            max_bytes=10,
            throttle_seconds=0,
            retries=0,
        )
    assert response.read_sizes == [1024]


def test_message_identity_and_kelvin_conversion() -> None:
    rrfs.validate_message_metadata(valid_metadata(), CYCLE, 1)
    wrong_period = valid_metadata()
    wrong_period["start_step"] = 1
    with pytest.raises(rrfs.AuditError, match="identity mismatch"):
        rrfs.validate_message_metadata(wrong_period, CYCLE, 1)
    assert rrfs.kelvin_to_fahrenheit(273.15) == 32.0


def test_message_identity_validates_high_lead_across_utc_date_boundary() -> None:
    metadata = valid_metadata()
    metadata.update(
        {
            "start_step": 28,
            "end_step": 29,
            "step_range": "28-29",
            "validity_date": 20261030,
            "validity_time": 500,
        }
    )
    rrfs.validate_message_metadata(metadata, CYCLE, 29)
