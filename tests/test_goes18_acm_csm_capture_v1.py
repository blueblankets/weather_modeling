from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pytest
from netCDF4 import Dataset

from scripts.research import collect_goes18_acm_csm_capture_v1 as capture


KEY = "ABI-L2-ACMC/2026/301/00/OR_ABI-L2-ACMC-M6_G18_s20263010001171_e20263010003545_c20263010004288.nc"


def make_fixture(path: Path, *, platform: str = "G18") -> None:
    with Dataset(path, "w", format="NETCDF4") as dataset:
        dataset.createDimension("y", 2)
        dataset.createDimension("x", 3)
        dataset.platform_ID = platform
        dataset.scene_id = "CONUS"
        dataset.title = "ABI L2 Clear Sky Mask"
        dataset.dataset_name = Path(KEY).name
        dataset.time_coverage_start = "2026-10-28T00:01:17.1Z"
        dataset.time_coverage_end = "2026-10-28T00:03:54.5Z"
        dataset.date_created = "2026-10-28T00:04:28.8Z"
        dataset.production_data_source = "Realtime"
        dataset.license = "fixture"
        for name, dtype, fill in (
            ("ACM", "u1", 255),
            ("BCM", "u1", 255),
            ("Cloud_Probabilities", "u2", 65535),
            ("DQF", "u1", 255),
        ):
            variable = dataset.createVariable(name, dtype, ("y", "x"), fill_value=fill)
            if name == "Cloud_Probabilities":
                variable.scale_factor = np.float32(1.5261e-5)
                variable.add_offset = np.float32(0.0)
            variable[:] = 0


def test_decode_object_timestamps_and_hour_prefix() -> None:
    start, end, created = capture.parse_key_times(KEY)
    assert start.isoformat() == "2026-10-28T00:01:17.100000+00:00"
    assert end.isoformat() == "2026-10-28T00:03:54.500000+00:00"
    assert created.isoformat() == "2026-10-28T00:04:28.800000+00:00"
    assert capture.hour_prefix(start) == "ABI-L2-ACMC/2026/301/00/"


def test_resume_prefixes_cover_outage_with_overlap() -> None:
    floor = capture.parse_utc("2026-10-29T01:20:00Z")
    through = capture.parse_utc("2026-10-29T04:17:00Z")
    last_listing = capture.parse_utc("2026-10-29T03:40:00Z")
    assert capture.prefixes_for_catchup(through, floor, last_listing) == [
        "ABI-L2-ACMC/2026/302/02/",
        "ABI-L2-ACMC/2026/302/03/",
        "ABI-L2-ACMC/2026/302/04/",
    ]


def test_reject_non_product_filename() -> None:
    with pytest.raises(capture.CaptureError, match="not_g18_acm"):
        capture.parse_key_times("ABI-L2-ACMC/2026/301/00/not-the-product.nc")


def test_validate_realistic_netcdf_identity(tmp_path: Path) -> None:
    path = tmp_path / Path(KEY).name
    make_fixture(path)
    identity = capture.validate_netcdf(path, KEY)
    assert identity["platform_id"] == "G18"
    assert identity["scene_id"] == "CONUS"
    assert identity["dimensions_yx"] == [2, 3]
    assert "Cloud_Probabilities" in identity["required_variables"]


def test_reject_netcdf_from_wrong_platform(tmp_path: Path) -> None:
    path = tmp_path / Path(KEY).name
    make_fixture(path, platform="G16")
    with pytest.raises(capture.CaptureError, match="product_identity_mismatch"):
        capture.validate_netcdf(path, KEY)


def test_atomic_store_is_idempotent_and_detects_conflicts(tmp_path: Path) -> None:
    path = tmp_path / "raw.nc"
    capture.atomic_store(path, b"source bytes")
    capture.atomic_store(path, b"source bytes")
    assert path.read_bytes() == b"source bytes"
    with pytest.raises(capture.CaptureError, match="hash_conflict"):
        capture.atomic_store(path, b"different source bytes")


def test_append_only_ledger_reconstructs_attempt_state(tmp_path: Path) -> None:
    path = tmp_path / "capture_ledger.jsonl"
    capture.append_jsonl(path, {"event_type": "attempt", "source_key": KEY})
    capture.append_jsonl(
        path,
        {"event_type": "accepted", "source_key": KEY, "size_bytes": 12},
    )
    records = capture.read_ledger(path)
    accepted, terminal, attempts, total_bytes = capture.state_from_ledger(records)
    assert accepted == {KEY}
    assert not terminal
    assert attempts == {KEY: 1}
    assert total_bytes == 12
    assert all(json.loads(line) for line in path.read_text(encoding="utf-8").splitlines())


def test_manifest_resume_requires_same_capture_identity(tmp_path: Path) -> None:
    manifest = capture.validate_resume_config(
        tmp_path, None, "2026-11-13T08:00:00Z", 60, 20_000_000_000, 12
    )
    assert datetime.fromisoformat(manifest["capture_start_utc"].replace("Z", "+00:00"))
    resumed = capture.validate_resume_config(
        tmp_path, None, "2026-11-13T08:00:00Z", 60, 20_000_000_000, 12
    )
    assert resumed["created_at_utc"] == manifest["created_at_utc"]
    with pytest.raises(capture.CaptureError, match="poll_interval_differs"):
        capture.validate_resume_config(
            tmp_path, None, "2026-11-13T08:00:00Z", 30, 20_000_000_000, 12
        )


def test_http_404_is_recorded_as_missing() -> None:
    class Response:
        status_code = 404
        headers: dict[str, str] = {}

    class Session:
        @staticmethod
        def get(*args: object, **kwargs: object) -> Response:
            return Response()

    obj = capture.ListedObject(KEY, 100, '"etag"', "2026-10-28T00:04:44Z", "2026-10-28T00:05:00Z")
    with pytest.raises(capture.CaptureError) as error:
        capture.fetch_object(Session(), obj)  # type: ignore[arg-type]
    assert error.value.status == "missing"
