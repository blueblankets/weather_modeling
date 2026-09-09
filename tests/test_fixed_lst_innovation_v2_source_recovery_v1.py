from pathlib import Path

import pytest

from scripts.research import recover_fixed_lst_innovation_v2_sources_v1 as recovery
from scripts.research import rerun_settlement_window_residuals_v1 as rerun


def test_authoritative_manifest_is_exactly_the_frozen_32_requests():
    requests = recovery.load_frozen_requests()
    assert len(requests) == len({request.request_key for request in requests}) == 32
    assert sum(request.kind == "gfs" for request in requests) == 1
    assert [request.member for request in requests if request.kind == "gefs"] == [
        "c00",
        *[f"p{i:02d}" for i in range(1, 31)],
    ]


def test_index_selector_requires_exact_tmp2m_cycle_lead_and_member():
    request = recovery.expected_requests()[1]
    payload = (
        "1:0:d=2026071606:TMP:2 m above ground:24 hour fcst:ENS=low-res ctl\n"
        "2:100:d=2026071606:RH:2 m above ground:24 hour fcst:ENS=low-res ctl\n"
    ).encode()
    line, start, end = recovery.select_tmp2m(payload, request)
    assert "TMP:2 m above ground:24 hour fcst" in line
    assert (start, end) == (0, 99)
    with pytest.raises(recovery.RecoveryError):
        recovery.select_tmp2m(payload.replace(b"ENS=low-res ctl", b"ENS=+1"), request)


def _accepted_record(tmp_path: Path):
    request = recovery.expected_requests()[0]
    raw = tmp_path / "raw.grib2"
    raw.write_bytes(b"GRIBexact7777")
    index = tmp_path / "source.idx"
    index.write_bytes(b"index")
    record = {
        "request_key": request.request_key,
        "status": "ok",
        "payload": {
            "model": "gfs",
            "cycle_utc": recovery.SOURCE_CYCLE,
            "forecast_hour": 24,
            "valid_time_utc": recovery.VALID_TIME,
            "values": dict.fromkeys(
                ["KATL", "KAUS", "KBOS", "KDEN", "KLAX", "KMSY", "KPHX", "KSEA"],
                70.0,
            ),
        },
        "raw_objects": {
            "index": {
                "path": index.name,
                "bytes": index.stat().st_size,
                "sha256": recovery.sha256_file(index),
            },
            "grib_range": {
                "path": raw.name,
                "bytes": raw.stat().st_size,
                "sha256": recovery.sha256_file(raw),
            },
        },
    }
    accepted = tmp_path / "accepted.json.gz"
    accepted.write_bytes(recovery.deterministic_gzip(recovery.canonical_bytes(record)))
    return request, raw, accepted


def test_accepted_record_resumes_without_download_and_corruption_fails_closed(tmp_path):
    request, raw, accepted = _accepted_record(tmp_path)
    observed = recovery.validate_existing_record(accepted, request, tmp_path)
    assert observed["request_key"] == request.request_key
    raw.write_bytes(b"GRIBcorrupt7777")
    with pytest.raises(recovery.RecoveryError, match="raw source bytes changed"):
        recovery.validate_existing_record(accepted, request, tmp_path)


def test_atomic_write_and_cleanup_leave_no_partial_files(tmp_path):
    target = tmp_path / "nested" / "value.bin"
    recovery.atomic_write(target, b"accepted")
    assert target.read_bytes() == b"accepted"
    stale = tmp_path / "nested" / "abandoned.part"
    stale.write_bytes(b"partial")
    recovery.cleanup_parts(tmp_path)
    assert not list(tmp_path.rglob("*.part"))


def test_manifest_refuses_31_of_32_records(tmp_path):
    with pytest.raises(recovery.RecoveryError, match="incomplete"):
        recovery.write_manifest(
            tmp_path / "report",
            tmp_path / "raw",
            recovery.expected_requests(),
            [{}] * 31,
            {"commit": "test", "path": "script", "sha256": "0" * 64},
        )


def test_complete_evaluation_refuses_any_missing_source_record():
    rerun.require_complete_requests([], 29265)
    with pytest.raises(AssertionError, match="29265/29265"):
        rerun.require_complete_requests([{"request_key": "missing"}], 29265)
