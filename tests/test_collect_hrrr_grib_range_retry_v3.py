from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts/research"))

import collect_hrrr_grib_range_retry_v3 as fallback  # noqa: E402


def test_source_url_is_exact_noaa_hrrr_surface_object():
    cycle = datetime(2021, 8, 23, 0, tzinfo=timezone.utc)
    assert fallback.source_url(cycle, 3) == (
        "https://noaa-hrrr-bdp-pds.s3.amazonaws.com/"
        "hrrr.20210823/conus/hrrr.t00z.wrfsfcf03.grib2"
    )


def test_select_field_binds_cycle_lead_variable_and_exact_range():
    cycle = datetime(2021, 8, 23, 0, tzinfo=timezone.utc)
    index = (
        "1:0:d=2021082300:REFC:entire atmosphere:3 hour fcst:\n"
        "2:100:d=2021082300:TMP:2 m above ground:3 hour fcst:\n"
        "3:250:d=2021082300:DPT:2 m above ground:3 hour fcst:\n"
    ).encode()
    selected = fallback.select_field(
        index, cycle, 3, "temperature_2m"
    )
    assert selected.start == 100
    assert selected.end == 249
    assert "d=2021082300:TMP:2 m above ground:3 hour fcst" in selected.line


def test_temp_fallback_records_both_collectors_and_exact_lineage(
    tmp_path, monkeypatch
):
    config = json.loads(
        (ROOT / "configs/hrrr_zarr_every_cycle_v1.json").read_text()
    )
    cycle = datetime(2021, 8, 23, 0, tzinfo=timezone.utc)
    grid_map = {
        "stations": {
            "KLAX": {
                "chunk_id": "2.1",
                "grid_lat": 33.945547,
                "grid_lon": -118.401649,
                "grid_x": 260,
                "grid_y": 433,
                "in_chunk_x": 110,
                "in_chunk_y": 133,
            }
        }
    }
    stations = {"KLAX": {"lat": 33.9425, "lon": -118.4081}}

    monkeypatch.setattr(fallback, "forecast_hours", lambda *_: [1])
    monkeypatch.setattr(
        fallback,
        "collect_lead",
        lambda *_: {
            "forecast_hour": 1,
            "values": {"temperature_2m": {"KLAX": 290.0}},
            "lineage": [
                {
                    "index_payload_sha256": "1" * 64,
                    "source_last_modified_utc": "2021-08-23T01:20:00Z",
                }
            ],
        },
    )

    terminal = fallback.collect_temp_cycle(
        config, grid_map, stations, tmp_path, cycle
    )
    assert terminal["status"] == "ok"
    assert terminal["collector_sha256"] == terminal["base_collector_sha256"]
    assert len(terminal["fallback_collector_sha256"]) == 64
    assert terminal["source_recovery_method"] == (
        "noaa_hrrr_aws_indexed_grib_range_v3"
    )
    assert terminal["source_chunk_count"] == 1
    assert (tmp_path / terminal["stored_object_path"]).is_file()
