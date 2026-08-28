from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts/research"))

import collect_gfs_aws_range_retry_v2 as fallback  # noqa: E402


def test_source_url_is_exact_noaa_gfs_quarter_degree_object():
    cycle = datetime(2022, 4, 17, 18, tzinfo=timezone.utc)
    assert fallback.source_url(cycle, 3) == (
        "https://noaa-gfs-bdp-pds.s3.amazonaws.com/"
        "gfs.20220417/18/atmos/gfs.t18z.pgrb2.0p25.f003"
    )


def test_fallback_cycle_records_both_collector_identities(tmp_path, monkeypatch):
    config = json.loads(
        (ROOT / "configs/gfs_gdex_every_cycle_v1.json").read_text()
    )
    cycle = datetime(2022, 4, 17, 18, tzinfo=timezone.utc)
    stations = {"KLAX": {"lat": 33.9425, "lon": -118.4081}}

    def fake_lead(_config, _stations, _cycle, forecast_hour):
        return {
            "forecast_hour": forecast_hour,
            "forecast_valid_time_utc": fallback.base.quality.iso_utc(
                cycle.replace() + fallback.timedelta(hours=forecast_hour)
            ),
            "station_values": {
                "KLAX": {
                    "temperature_2m_kelvin": 290.0,
                    "temperature_2m_f": 62.33,
                    "grid_lat": 34.0,
                    "grid_lon": -118.5,
                    "grid_lat_index_in_subset": 224,
                    "grid_lon_index_in_subset": 966,
                    "grid_distance_km": 10.616366,
                }
            },
            "embedded_grib_identity": {"forecast_hour": forecast_hour},
            "source_lineage": {"grib_url": f"https://example/{forecast_hour}"},
        }

    monkeypatch.setattr(fallback, "collect_lead", fake_lead)
    terminal = fallback.collect_cycle(config, stations, tmp_path, cycle)
    assert terminal["status"] == "ok"
    assert terminal["collector_sha256"] == terminal["base_collector_sha256"]
    assert len(terminal["fallback_collector_sha256"]) == 64
    assert terminal["source_recovery_method"] == (
        "noaa_gfs_aws_indexed_grib_range_v2"
    )
    assert (tmp_path / terminal["stored_object_path"]).is_file()
