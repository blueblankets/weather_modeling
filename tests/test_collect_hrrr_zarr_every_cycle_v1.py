from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pytest
from numcodecs import get_codec


ROOT = Path(__file__).resolve().parent.parent
RESEARCH = ROOT / "scripts" / "research"
sys.path.insert(0, str(RESEARCH))

import collect_hrrr_zarr_every_cycle_v1 as collector  # noqa: E402


CONFIG_PATH = ROOT / "configs" / "hrrr_zarr_every_cycle_v1.json"
GRID_PATH = ROOT / "configs" / "hrrr_zarr_grid_map_v1.json"
UTC = timezone.utc


def config() -> dict:
    return json.loads(CONFIG_PATH.read_text(encoding="utf-8"))


def grid_map() -> dict:
    return json.loads(GRID_PATH.read_text(encoding="utf-8"))


def zarray(
    shape: list[int], dtype: str = "<f4", chunks: list[int] | None = None
) -> dict:
    return {
        "chunks": chunks or shape,
        "compressor": {
            "blocksize": 0,
            "clevel": 9,
            "cname": "lz4",
            "id": "blosc",
            "shuffle": 1,
        },
        "dtype": dtype,
        "fill_value": -9999.0,
        "filters": None,
        "order": "C",
        "shape": shape,
        "zarr_format": 2,
    }


def consolidated_metadata(
    forecast_length: int = 48, dtype: str = "<f4"
) -> collector.SourceObject:
    group = "2m_above_ground/TMP"
    data_array = "2m_above_ground/TMP"
    catalog = {
        f"{group}/{data_array}/.zarray": zarray(
            [forecast_length, 1059, 1799],
            dtype,
            [forecast_length, 150, 150],
        ),
        f"{group}/{data_array}/.zattrs": {
            "GRIB_PARAM": [2, 0, 0, 0],
            "_ARRAY_DIMENSIONS": [
                "time",
                "projection_y_coordinate",
                "projection_x_coordinate",
            ],
            "coordinates": "forecast_reference_time forecast_period",
            "units": "K",
        },
        f"{group}/forecast_period/.zarray": zarray(
            [forecast_length], "<i8"
        ),
        f"{group}/forecast_period/.zattrs": {
            "_ARRAY_DIMENSIONS": ["time"],
            "units": "hours",
        },
        f"{group}/forecast_reference_time/.zarray": {
            "chunks": [],
            "compressor": None,
            "dtype": "<f8",
            "fill_value": "NaN",
            "filters": None,
            "order": "C",
            "shape": [],
            "zarr_format": 2,
        },
        f"{group}/forecast_reference_time/.zattrs": {
            "_ARRAY_DIMENSIONS": [],
            "units": "hours since 1970-01-01",
        },
    }
    payload = json.dumps(
        {"metadata": catalog, "zarr_consolidated_format": 1}
    ).encode()
    return collector.SourceObject(
        "https://example.invalid/.zmetadata",
        '"etag"',
        "2025-01-01T02:00:00Z",
        len(payload),
        collector.quality.bytes_sha256(payload),
        payload,
        "2026-07-29T18:00:00Z",
        200,
    )


def test_cycle_values_are_hourly_and_inclusive():
    values = collector.cycle_values(
        datetime(2025, 1, 1, 22, tzinfo=UTC),
        datetime(2025, 1, 2, 1, tzinfo=UTC),
    )
    assert [collector.quality.iso_utc(value) for value in values] == [
        "2025-01-01T22:00:00Z",
        "2025-01-01T23:00:00Z",
        "2025-01-02T00:00:00Z",
        "2025-01-02T01:00:00Z",
    ]


@pytest.mark.parametrize(
    ("forecast_length", "dtype"), [(18, "<f2"), (36, "<f2"), (48, "<f4")]
)
def test_metadata_contract_accepts_real_archive_generations(
    forecast_length: int, dtype: str
):
    observed = collector.metadata_spec(
        config(), consolidated_metadata(forecast_length, dtype)
    )
    assert observed["forecast_length"] == forecast_length
    assert observed["variable"]["dtype"] == dtype


def test_metadata_contract_rejects_unrecognized_grid_or_variable():
    source = consolidated_metadata()
    document = json.loads(source.payload)
    document["metadata"][
        "2m_above_ground/TMP/2m_above_ground/TMP/.zattrs"
    ][
        "GRIB_PARAM"
    ] = [2, 0, 1, 0]
    payload = json.dumps(document).encode()
    changed = collector.SourceObject(
        source.url,
        source.etag,
        source.last_modified_utc,
        len(payload),
        collector.quality.bytes_sha256(payload),
        payload,
        source.accessed_at_utc,
        source.http_status,
    )
    with pytest.raises(
        collector.CollectionFailure, match="variable_identity"
    ):
        collector.metadata_spec(config(), changed)


def test_blosc_temperature_chunk_decoding_obeys_dtype_and_shape():
    values = np.arange(2 * 150 * 150, dtype="<f4").reshape(
        2, 150, 150
    )
    spec = zarray([2, 300, 300], "<f4")
    payload = bytes(get_codec(spec["compressor"]).encode(values.tobytes()))
    source = collector.SourceObject(
        "https://example.invalid/chunk",
        '"chunk"',
        "2025-01-01T02:00:00Z",
        len(payload),
        collector.quality.bytes_sha256(payload),
        payload,
        "2026-07-29T18:00:00Z",
        200,
    )
    decoded = collector.decode_temperature_chunk(source, spec, "0.0")
    np.testing.assert_array_equal(decoded, values)


def test_timestamp_classification_never_calls_migration_publication():
    cycle = datetime(2018, 1, 15, 0, tzinfo=UTC)
    migrated = [
        {"source_last_modified_utc": "2020-10-16T09:28:43Z"}
    ]
    result = collector.timestamp_classification(cycle, migrated)
    assert result["archive_timestamp_class"] == (
        "archive_backfill_or_migration"
    )
    assert result["zarr_conversion_timestamp_near_operational"] is False
    assert result["native_model_publication_timestamp_certified"] is False
    recent = [
        {"source_last_modified_utc": "2018-01-15T02:00:00Z"}
    ]
    assert collector.timestamp_classification(
        cycle, recent
    )["zarr_conversion_timestamp_near_operational"] is True
    assert collector.timestamp_classification(
        cycle, recent
    )["native_model_publication_timestamp_certified"] is False


def test_frozen_grid_map_is_exact_and_chunk_coordinates_are_consistent():
    observed = grid_map()
    assert observed["grid_shape"] == [1059, 1799]
    assert len(observed["stations"]) == 20
    assert len(
        {row["chunk_id"] for row in observed["stations"].values()}
    ) == 18
    for row in observed["stations"].values():
        assert row["chunk_id"] == (
            f"{row['grid_y'] // 150}.{row['grid_x'] // 150}"
        )
        assert row["in_chunk_y"] == row["grid_y"] % 150
        assert row["in_chunk_x"] == row["grid_x"] % 150


def test_full_inventory_starts_at_first_zarr_forecast_cycle():
    observed = config()
    start = collector.parse_utc(observed["history_start_utc"])
    end = collector.parse_utc(observed["history_end_utc"])
    assert collector.quality.iso_utc(start) == "2018-07-12T13:00:00Z"
    assert len(collector.cycle_values(start, end)) > 69000
    assert observed["quality_contract"]["raw_chunk_retention"] is False
    assert observed["quality_contract"]["raw_chunk_hash_retention"] is True
