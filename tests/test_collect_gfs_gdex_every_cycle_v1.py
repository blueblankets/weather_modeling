from __future__ import annotations

import io
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pytest
import requests
from scipy.io import netcdf_file


ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts" / "research"))

import collect_gfs_gdex_every_cycle_v1 as collector  # noqa: E402


def load_config() -> dict:
    return json.loads(
        (ROOT / "configs/gfs_gdex_every_cycle_v1.json").read_text(
            encoding="utf-8"
        )
    )


def netcdf_payload(
    cycle: datetime,
    forecast_hour: int,
    *,
    level: float = 2.0,
) -> bytes:
    handle = io.BytesIO()
    with netcdf_file(handle, "w") as dataset:
        dataset.createDimension("time", 1)
        dataset.createDimension("height_above_ground1", 1)
        dataset.createDimension("latitude", 2)
        dataset.createDimension("longitude", 3)
        reftime = dataset.createVariable("reftime", "d", ())
        reftime.units = (
            f"Hour since {cycle.strftime('%Y-%m-%dT%H:%M:%SZ')}"
        )
        reftime.data[...] = 0.0
        time = dataset.createVariable("time", "d", ("time",))
        time.units = reftime.units
        time[:] = [forecast_hour]
        height = dataset.createVariable(
            "height_above_ground1",
            "d",
            ("height_above_ground1",),
        )
        height.units = "m"
        height[:] = [level]
        latitude = dataset.createVariable(
            "latitude", "f", ("latitude",)
        )
        latitude.units = "degrees_north"
        latitude[:] = [34.0, 33.75]
        longitude = dataset.createVariable(
            "longitude", "f", ("longitude",)
        )
        longitude.units = "degrees_east"
        longitude[:] = [241.25, 241.5, 241.75]
        temperature = dataset.createVariable(
            "Temperature_height_above_ground",
            "f",
            (
                "time",
                "height_above_ground1",
                "latitude",
                "longitude",
            ),
        )
        temperature.units = "K"
        temperature[:] = np.array(
            [[[[290.0, 291.739, 292.0], [289.0, 290.0, 291.0]]]],
            dtype=np.float32,
        )
        dataset.flush()
        return handle.getvalue()


def test_cycle_values_are_four_synoptic_runs() -> None:
    start = datetime(2018, 1, 1, tzinfo=timezone.utc)
    end = datetime(2018, 1, 1, 18, tzinfo=timezone.utc)
    assert collector.cycle_values(start, end, [0, 6, 12, 18]) == [
        start,
        start.replace(hour=6),
        start.replace(hour=12),
        end,
    ]


def test_source_paths_match_gdex_archive_layout() -> None:
    config = load_config()
    cycle = datetime(2018, 1, 1, tzinfo=timezone.utc)
    source, ncss = collector.source_paths(config, cycle, 24)
    suffix = (
        "/2018/20180101/gfs.0p25.2018010100.f024.grib2"
    )
    assert source.endswith(suffix)
    assert ncss.endswith(suffix)


def test_subset_query_is_locked_to_two_meter_temperature() -> None:
    config = load_config()
    exact, params = collector.subset_query(config, "https://example.test/x")
    assert params["var"] == "Temperature_height_above_ground"
    assert params["vertCoord"] == "2.0"
    assert params["accept"] == "netcdf"
    assert "north=47.75" in exact
    assert "west=-122.6" in exact


def test_decode_subset_extracts_nearest_lax_grid_point() -> None:
    config = load_config()
    cycle = datetime(2018, 1, 1, tzinfo=timezone.utc)
    stations = {"KLAX": {"lat": 33.9425, "lon": -118.4081}}
    values, embedded = collector.decode_subset(
        netcdf_payload(cycle, 24), config, stations, cycle, 24
    )
    assert values["KLAX"]["grid_lat"] == 34.0
    assert values["KLAX"]["grid_lon"] == -118.5
    assert values["KLAX"]["temperature_2m_kelvin"] == 291.739
    assert embedded["forecast_hour"] == 24
    assert embedded["valid_time_utc"] == "2018-01-02T00:00:00Z"


def test_decode_subset_rejects_wrong_vertical_level() -> None:
    config = load_config()
    cycle = datetime(2018, 1, 1, tzinfo=timezone.utc)
    stations = {"KLAX": {"lat": 33.9425, "lon": -118.4081}}
    with pytest.raises(
        collector.CollectionFailure,
        match="embedded_netcdf_identity_mismatch",
    ):
        collector.decode_subset(
            netcdf_payload(cycle, 10, level=10.0),
            config,
            stations,
            cycle,
            10,
        )


def test_decode_subset_rejects_wrong_cycle_or_lead() -> None:
    config = load_config()
    cycle = datetime(2018, 1, 1, tzinfo=timezone.utc)
    stations = {"KLAX": {"lat": 33.9425, "lon": -118.4081}}
    with pytest.raises(
        collector.CollectionFailure,
        match="embedded_netcdf_identity_mismatch",
    ):
        collector.decode_subset(
            netcdf_payload(cycle, 24),
            config,
            stations,
            cycle,
            21,
        )


def test_config_covers_all_stations_and_exact_leads() -> None:
    config = load_config()
    stations = json.loads(
        (
            ROOT / config["station_catalog_source"]
        ).read_text(encoding="utf-8")
    )["stations"]
    collector.validate_config(config, stations)
    assert len(stations) == 20
    assert config["forecast_hours"] == list(range(0, 49, 3))


def test_source_404_requires_three_confirmations(monkeypatch) -> None:
    config = load_config()
    calls = []

    class Session:
        def head(self, url, timeout):
            calls.append((url, timeout))
            response = requests.Response()
            response.status_code = 404
            return response

    monkeypatch.setattr(collector, "thread_session", lambda _config: Session())
    monkeypatch.setattr(collector.time, "sleep", lambda _seconds: None)
    with pytest.raises(
        collector.CollectionFailure,
        match="after_3_confirmations",
    ) as failure:
        collector.fetch_source_identity(config, "https://example.test/file")
    assert failure.value.status == "source_not_listed"
    assert len(calls) == 3


def test_subset_404_is_retryable_not_a_source_gap(monkeypatch) -> None:
    config = load_config()

    class Session:
        def get(self, url, params, timeout):
            response = requests.Response()
            response.status_code = 404
            response._content = b"not indexed"
            return response

    monkeypatch.setattr(collector, "thread_session", lambda _config: Session())
    with pytest.raises(
        collector.CollectionFailure,
        match="subset_index_temporarily_unavailable",
    ) as failure:
        collector.fetch_subset(config, "https://example.test/ncss")
    assert failure.value.status == "source_request_failed"


def test_load_terminal_ignores_other_lineage(tmp_path: Path) -> None:
    config = load_config()
    stations = {"KLAX": {"lat": 33.9425, "lon": -118.4081}}
    row = collector.terminal_base(
        config,
        collector.quality.object_sha256(stations),
        datetime(2018, 1, 1, tzinfo=timezone.utc),
        "source_not_listed",
        "source_returned_http_404",
    )
    path = tmp_path / "terminal.jsonl"
    path.write_text(json.dumps(row) + "\n", encoding="utf-8")
    assert collector.load_terminal(path, config, stations) == {
        "2018-01-01T00:00:00Z": "source_not_listed"
    }
    row["collector_sha256"] = "0" * 64
    path.write_text(json.dumps(row) + "\n", encoding="utf-8")
    assert collector.load_terminal(path, config, stations) == {}


def test_progress_manifest_fails_closed_on_pending_cycle() -> None:
    config = load_config()
    stations = {"KLAX": {"lat": 33.9425, "lon": -118.4081}}
    cycles = [
        datetime(2018, 1, 1, tzinfo=timezone.utc),
        datetime(2018, 1, 1, 6, tzinfo=timezone.utc),
    ]
    manifest = collector.progress_manifest(
        config,
        stations,
        cycles,
        {"2018-01-01T00:00:00Z": "ok"},
    )
    assert manifest["coverage_complete"] is False
    assert manifest["pending_cycle_count"] == 1
    assert manifest["status"] == "incomplete_retry_required"
