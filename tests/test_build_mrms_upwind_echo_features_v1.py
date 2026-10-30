from __future__ import annotations

import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts" / "research"))

import build_mrms_upwind_echo_features_v1 as adapter  # noqa: E402


UTC = timezone.utc


def decision_time(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def production_grid_metadata() -> dict[str, object]:
    return {
        "Ni": 7000,
        "Nj": 3500,
        "discipline": 209,
        "parameterCategory": 9,
        "parameterNumber": 0,
        "typeOfFirstFixedSurface": 102,
        "scaledValueOfFirstFixedSurface": 2000,
        "level": 2000,
        "scanningMode": 0,
        "iScansNegatively": 0,
        "jScansPositively": 0,
        "jPointsAreConsecutive": 0,
        "alternativeRowScanning": 0,
        "gridType": "regular_ll",
        "typeOfLevel": "heightAboveSea",
        "latitudeOfFirstGridPointInDegrees": 54.995,
        "longitudeOfFirstGridPointInDegrees": 230.005,
        "latitudeOfLastGridPointInDegrees": 20.005,
        "longitudeOfLastGridPointInDegrees": 299.995,
        "iDirectionIncrementInDegrees": 0.01,
        "jDirectionIncrementInDegrees": 0.01,
        "missingValue": 9999.0,
    }


def accepted_scan_record(product_time: datetime, get_time: datetime) -> tuple[str, dict[str, object]]:
    stamp = product_time.strftime("%Y%m%d-%H%M%S")
    day = product_time.strftime("%Y%m%d")
    key = (
        f"CONUS/MergedReflectivityQC_02.00/{day}/"
        f"MRMS_MergedReflectivityQC_02.00_{stamp}.grib2.gz"
    )
    record: dict[str, object] = {
        "status": "accepted",
        "product_time": adapter.iso_utc(product_time),
        "size_bytes": 100,
        "partial_bytes": 100,
        "get_response_bytes": 100,
        "get_completed_at": adapter.iso_utc(get_time),
        "parse_completed_at": adapter.iso_utc(get_time + timedelta(seconds=1)),
        "sha256": "A" * 64,
        "last_get_response": {"status": 200, "content_length": "100", "content_range": None},
        "attempts": [{"status": "downloaded", "bytes_received": 100}],
        "local_path": "objects/fixture.grib2.gz",
        "etag": "fixture-etag",
        "station_nearest_points": [],
    }
    return key, record


def test_grid_contract_accepts_verified_row_major_orientation() -> None:
    metadata = production_grid_metadata()
    spec = adapter.validate_grid_metadata(metadata, 7000 * 3500)

    assert spec.ni == 7000
    assert spec.nj == 3500
    assert spec.first_lat == pytest.approx(54.995)
    assert spec.first_lon == pytest.approx(230.005)
    assert spec.first_lat - (spec.nj - 1) * spec.j_increment == pytest.approx(20.005)
    assert spec.first_lon + (spec.ni - 1) * spec.i_increment == pytest.approx(299.995)
    assert (spec.nj - 1) * spec.ni + (spec.ni - 1) == spec.ni * spec.nj - 1


@pytest.mark.parametrize(
    "key,value",
    [
        ("scanningMode", 64),
        ("jPointsAreConsecutive", 1),
        ("iScansNegatively", 1),
        ("latitudeOfLastGridPointInDegrees", 20.015),
    ],
)
def test_grid_contract_rejects_orientation_or_endpoint_change(key: str, value: object) -> None:
    metadata = production_grid_metadata()
    metadata[key] = value

    with pytest.raises(adapter.AdapterError):
        adapter.validate_grid_metadata(metadata, 7000 * 3500)


def test_grid_contract_rejects_wrong_value_count() -> None:
    with pytest.raises(adapter.AdapterError, match="value count"):
        adapter.validate_grid_metadata(production_grid_metadata(), 7000 * 3500 - 1)


def test_wgs84_inverse_returns_geodesic_distances_and_bearings() -> None:
    distance, bearing = adapter.wgs84_distance_and_bearing(
        0.0,
        0.0,
        np.array([[0.0, 1.0]]),
        np.array([[1.0, 0.0]]),
    )

    assert distance[0, 0] == pytest.approx(111.3194908, abs=0.001)
    assert distance[0, 1] == pytest.approx(110.5743886, abs=0.001)
    assert bearing[0, 0] == pytest.approx(90.0, abs=1e-7)
    assert bearing[0, 1] == pytest.approx(0.0, abs=1e-7)


def test_masked_sentinels_reduce_coverage_and_never_become_echo() -> None:
    values = np.array([-99.0, -999.0, 9999.0, 25.0])
    echo, coverage = adapter._region_summary(values, np.ones(4, dtype=bool), 9999.0)

    assert echo == 1.0
    assert coverage == 0.25


def test_near_and_upwind_fractions_use_frozen_regions_and_sector(monkeypatch: pytest.MonkeyPatch) -> None:
    geometry = {
        "row_slice": slice(0, 1),
        "col_slice": slice(0, 5),
        "distance_km": np.array([[0.0, 20.0, 40.0, 75.0, 75.0]]),
        "bearing_deg": np.array([[0.0, 270.0, 270.0, 270.0, 90.0]]),
    }
    monkeypatch.setattr(adapter, "_geographic_masks", lambda _grid, _station: geometry)
    grid = adapter.GridData(
        spec=adapter.GridSpec(5, 1, 0.0, 0.0, 1.0, 1.0, 9999.0),
        values=np.array([[25.0, 25.0, 0.0, 25.0, 25.0]]),
        metadata={},
    )
    station = SimpleNamespace(station="KATL", lat=0.0, lon=0.0)

    result = adapter.summarize_scan_for_station(grid, station, 270.0)

    assert result["mrms_echo_fraction_near"] == 1.0
    assert result["mrms_echo_fraction_upwind_10_50km"] == 0.5
    assert result["mrms_echo_valid_fraction_upwind_10_50km"] == 1.0
    assert result["mrms_echo_fraction_upwind_50_100km"] == 1.0
    assert result["mrms_echo_valid_fraction_upwind_50_100km"] == 1.0


def test_existing_hrrr_supp_wind_conversion_and_asof_checks() -> None:
    decision = decision_time("2026-10-30T15:00:00Z")
    valid = {
        "station": "KATL",
        "wind": {
            "source_model": "hrrr_supp",
            "u_ms": 10.0,
            "v_ms": 0.0,
            "cycle_utc": "2026-10-30T12:00:00Z",
            "available_at_utc": "2026-10-30T12:45:00Z",
            "valid_time_utc": "2026-10-30T15:00:00Z",
            "max_staleness_hours": 6.0,
        },
    }
    direction, lineage = adapter.wind_from_decision_row(valid, decision)
    assert direction == pytest.approx(270.0)
    assert lineage["source_model"] == "hrrr_supp"

    future = {**valid, "wind": {**valid["wind"], "available_at_utc": "2026-10-30T15:01:00Z"}}
    direction, lineage = adapter.wind_from_decision_row(future, decision)
    assert direction is None
    assert lineage["reason"] == "causal_wind_after_decision"

    calm = {**valid, "wind": {**valid["wind"], "u_ms": 0.0, "v_ms": 0.0}}
    direction, lineage = adapter.wind_from_decision_row(calm, decision)
    assert direction is None
    assert lineage["reason"] == "calm_wind_direction_undefined"


def test_existing_panel_cycle_selector_supplies_only_causal_wind() -> None:
    cycle = decision_time("2026-10-30T12:00:00Z")
    available = decision_time("2026-10-30T12:45:00Z")
    valid = decision_time("2026-10-30T15:00:00Z")
    late_cycle = decision_time("2026-10-30T14:00:00Z")
    decision = valid
    forecast_index = {
        "hrrr_supp": {
            "2026-10-30T12:00:00Z": {
                "cycle_dt": cycle,
                "available_at_utc": available,
                "vars": {
                    "u_wind_10m": {"": [(valid, 10.0)]},
                    "v_wind_10m": {"": [(valid, 0.0)]},
                },
            },
            "2026-10-30T14:00:00Z": {
                "cycle_dt": late_cycle,
                "available_at_utc": decision + timedelta(minutes=1),
                "vars": {
                    "u_wind_10m": {"": [(valid, -10.0)]},
                    "v_wind_10m": {"": [(valid, 0.0)]},
                },
            },
        }
    }

    context = adapter.causal_wind_context_from_forecast_index(forecast_index, decision, 6.0)

    assert context["wind"]["cycle_utc"] == adapter.iso_utc(cycle)
    direction, lineage = adapter.wind_from_decision_row(context, decision)
    assert direction == pytest.approx(270.0)
    assert lineage["available_at_utc"] == adapter.iso_utc(available)


def test_asof_selection_requires_product_time_get_receipt_and_parse_completion() -> None:
    decision = decision_time("2026-10-30T15:30:00Z")
    current_key, current_record = accepted_scan_record(
        decision - timedelta(minutes=2), decision - timedelta(minutes=1)
    )
    prior_key, prior_record = accepted_scan_record(
        decision - timedelta(minutes=15), decision - timedelta(minutes=14)
    )
    late_key, late_record = accepted_scan_record(
        decision - timedelta(minutes=1), decision + timedelta(seconds=1)
    )
    future_key, future_record = accepted_scan_record(
        decision + timedelta(minutes=1), decision + timedelta(minutes=2)
    )
    manifest = {
        "objects": {
            current_key: current_record,
            prior_key: prior_record,
            late_key: late_record,
            future_key: future_record,
        }
    }

    current, prior, current_gap, prior_gap = adapter.select_asof_scans(manifest, decision)

    assert current is not None and current.key == current_key
    assert prior is not None and prior.key == prior_key
    assert current_gap is None
    assert prior_gap is None


def test_asof_selection_reports_missing_current_receipt_as_gap() -> None:
    decision = decision_time("2026-10-30T15:30:00Z")
    key, record = accepted_scan_record(
        decision - timedelta(minutes=1), decision + timedelta(seconds=1)
    )
    manifest = {"objects": {key: record}}

    current, prior, current_gap, growth_gap = adapter.select_asof_scans(manifest, decision)

    assert current is None
    assert prior is None
    assert current_gap == "current_scan_receipt_or_parse_not_complete_by_decision"
    assert growth_gap == "no_current_scan"


def test_asof_selection_rejects_folder_filename_date_mismatch() -> None:
    key = (
        "CONUS/MergedReflectivityQC_02.00/20261029/"
        "MRMS_MergedReflectivityQC_02.00_20261030-150000.grib2.gz"
    )
    with pytest.raises(adapter.AdapterError, match="folder date"):
        adapter.select_asof_scans({"objects": {key: {"status": "listed"}}}, decision_time("2026-10-30T15:30:00Z"))


def test_complete_get_receipt_accepts_valid_resumed_206() -> None:
    record = {
        "size_bytes": 100,
        "partial_bytes": 100,
        "get_response_bytes": 40,
        "last_get_response": {
            "status": 206,
            "content_length": "40",
            "content_range": "bytes 60-99/100",
        },
        "attempts": [{"status": "downloaded", "bytes_received": 40}],
    }
    assert adapter._complete_get_receipt(record)


def test_missing_manifest_scan_produces_explicit_feature_gaps(tmp_path: Path) -> None:
    decision = {
        "station": "KATL",
        "decision_time_utc": "2026-10-30T15:30:00Z",
        "wind": None,
    }
    manifest_path = tmp_path / "manifest.json"
    manifest_path.write_text(json.dumps({"objects": {}}), encoding="utf-8")
    stations = {"KATL": SimpleNamespace(station="KATL", lat=33.64, lon=-84.43)}

    rows, hashes = adapter.build_feature_rows(manifest_path, [decision], stations)

    assert hashes == {}
    assert rows[0]["scan_status"] == "missing"
    assert rows[0]["scan_gap_reason"] == "no_accepted_scan_within_10_minute_age_cap"
    assert rows[0]["mrms_echo_fraction_near"] is None
    assert rows[0]["growth_missing_reason"] == "no_current_scan"


def test_end_to_end_missing_scan_output_binds_inputs_and_output_hashes(tmp_path: Path) -> None:
    config_path = ROOT / "configs" / "geographic_rich_native_transfer_v1.json"
    _, config_hash = adapter.capture.load_stations(config_path)
    manifest_path = tmp_path / "manifest.json"
    manifest_path.write_text(
        json.dumps(
            {
                "status": "running",
                "contract": {
                    "experiment_id": "mrms_receipt_integrity_smoke_v1",
                    "product_prefix": adapter.PRODUCT_PREFIX,
                    "station_config_sha256": config_hash,
                },
                "objects": {},
            }
        ),
        encoding="utf-8",
    )
    decisions_path = tmp_path / "decisions.jsonl"
    decisions_path.write_text(
        json.dumps(
            {
                "station": "KATL",
                "decision_time_utc": "2026-10-30T15:30:00Z",
                "wind": None,
            }
        )
        + "\n",
        encoding="utf-8",
    )
    output_path = tmp_path / "features.jsonl"

    result = adapter.run_adapter(manifest_path, decisions_path, config_path, output_path)

    output_bytes = output_path.read_bytes()
    sidecar = json.loads(Path(result["manifest_path"]).read_text(encoding="utf-8"))
    row = json.loads(output_bytes)
    assert result["output_rows"] == 1
    assert sidecar["output_rows_sha256"] == adapter.sha256_bytes(output_bytes)
    assert sidecar["collector_manifest_sha256"] == adapter.sha256_bytes(manifest_path.read_bytes())
    assert sidecar["decision_input_sha256"] == adapter.sha256_bytes(decisions_path.read_bytes())
    assert sidecar["scored"] is False
    assert row["scan_status"] == "missing"
    assert row["wind_status"] == "missing"
