from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pytest


ROOT = Path(__file__).resolve().parent.parent
RESEARCH = ROOT / "scripts" / "research"
sys.path.insert(0, str(RESEARCH))

import collect_hrrr_zarr_supplemental_variables_v1 as collector  # noqa: E402


CONFIG_PATH = ROOT / "configs" / "hrrr_zarr_supplemental_variables_v1.json"
UTC = timezone.utc


def config() -> dict:
    return json.loads(CONFIG_PATH.read_text(encoding="utf-8"))


def zarray(shape: list[int], dtype: str = "<f4") -> dict:
    return {
        "chunks": shape,
        "compressor": None,
        "dtype": dtype,
        "fill_value": None,
        "filters": None,
        "order": "C",
        "shape": shape,
        "zarr_format": 2,
    }


def source(url: str, payload: bytes) -> collector.SourceObject:
    return collector.SourceObject(
        url=url,
        etag='"fixture"',
        last_modified_utc="2025-01-01T02:00:00Z",
        bytes=len(payload),
        payload_sha256=collector.quality.bytes_sha256(payload),
        payload=payload,
        accessed_at_utc="2026-08-23T00:00:00Z",
        http_status=200,
    )


def consolidated_metadata(cfg: dict, forecast_length: int = 18) -> bytes:
    catalog: dict[str, dict] = {}
    for variable in cfg["source"]["variables"]:
        group = variable["variable_group_path"].strip("/")
        data_array = variable["data_array_path"].strip("/")
        key = f"{group}/{data_array}"
        spec = zarray([forecast_length, 1059, 1799])
        spec["chunks"] = [forecast_length, 150, 150]
        spec["compressor"] = {
            "blocksize": 0,
            "clevel": 9,
            "cname": "lz4",
            "id": "blosc",
            "shuffle": 1,
        }
        attrs = {
            "GRIB_PARAM": variable["grib_param"],
            "_ARRAY_DIMENSIONS": [
                "time",
                "projection_y_coordinate",
                "projection_x_coordinate",
            ],
        }
        if variable["source_units_origin"] == "zarr_zattrs":
            attrs["units"] = variable["source_units"]
        catalog[f"{key}/.zarray"] = spec
        catalog[f"{key}/.zattrs"] = attrs

    first_group = cfg["source"]["variables"][0][
        "variable_group_path"
    ].strip("/")
    catalog[f"{first_group}/forecast_period/.zarray"] = zarray(
        [forecast_length], "<f8"
    )
    catalog[f"{first_group}/forecast_period/.zattrs"] = {
        "_ARRAY_DIMENSIONS": ["time"],
        "units": "hours",
    }
    catalog[f"{first_group}/forecast_reference_time/.zarray"] = zarray(
        [], "<f8"
    )
    catalog[f"{first_group}/forecast_reference_time/.zattrs"] = {
        "_ARRAY_DIMENSIONS": [],
        "units": "hours since 1970-01-01",
    }
    return json.dumps(
        {"metadata": catalog, "zarr_consolidated_format": 1}
    ).encode("ascii")


def test_discovery_validates_all_supplemental_variables_and_coordinates(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
):
    cfg = config()
    cycle = datetime(2025, 1, 1, 0, tzinfo=UTC)
    metadata = consolidated_metadata(cfg)
    periods = np.arange(1, 19, dtype="<f8").tobytes()
    reference = np.array([cycle.timestamp() / 3600], dtype="<f8").tobytes()
    requested: list[str] = []

    def fake_fetch(_cfg: dict, url: str, **_kwargs) -> collector.SourceObject:
        requested.append(url)
        if url.endswith("/.zmetadata"):
            return source(url, metadata)
        if url.endswith("/forecast_period/0"):
            return source(url, periods)
        if url.endswith("/forecast_reference_time/0"):
            return source(url, reference)
        raise AssertionError(f"discovery unexpectedly fetched a data chunk: {url}")

    monkeypatch.setattr(collector, "fetch_source", fake_fetch)
    grid_map = {
        "stations": {
            "KLAX": {
                "grid_y": 1,
                "grid_x": 2,
                "grid_lat": 33.94,
                "grid_lon": -118.40,
                "chunk_id": "0.0",
                "in_chunk_y": 1,
                "in_chunk_x": 2,
            }
        }
    }
    station_catalog = {"stations": {"KLAX": {"lat": 33.94, "lon": -118.40}}}

    result, relative, payload = collector.collect_cycle(
        cycle,
        cfg,
        grid_map,
        station_catalog,
        tmp_path,
        discovery_only=True,
    )

    assert result == {
        "collection_id": "hrrr_zarr_supplemental_variables_v1",
        "cycle": "2025-01-01T00:00:00Z",
        "forecast_length": 18,
        "variable_names": [
            "dewpoint_2m",
            "u_wind_10m",
            "v_wind_10m",
            "total_cloud_cover",
        ],
        "status": "ok",
    }
    assert relative == ""
    assert payload == b""
    assert len(requested) == 3


def test_supplemental_collector_fails_before_network_on_temperature(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
):
    cfg = config()
    forbidden = dict(cfg["source"]["variables"][0])
    forbidden["canonical_name"] = "temperature_2m"
    cfg["source"]["variables"] = [*cfg["source"]["variables"], forbidden]
    monkeypatch.setattr(
        collector,
        "fetch_source",
        lambda *_args, **_kwargs: pytest.fail("network must not be called"),
    )

    with pytest.raises(ValueError, match="must NOT extract temperature"):
        collector.collect_cycle(
            datetime(2025, 1, 1, tzinfo=UTC),
            cfg,
            {"stations": {"KLAX": {}}},
            {"stations": {"KLAX": {"lat": 0.0, "lon": 0.0}}},
            tmp_path,
        )
