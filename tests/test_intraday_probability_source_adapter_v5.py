import importlib.util
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
MODULE_PATH = ROOT / "scripts/research/validate_intraday_probability_source_adapter_v5.py"
SPEC = importlib.util.spec_from_file_location("source_adapter_v5_validator", MODULE_PATH)
v = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(v)


def test_parse_utc_rejects_naive_and_non_utc():
    with pytest.raises(ValueError):
        v.parse_utc("2026-06-15T12:00:00")
    with pytest.raises(ValueError):
        v.parse_utc("2026-06-15T05:00:00-07:00")


def test_expected_cycles_uses_exact_inclusive_bounds():
    spec = {
        "start_utc": "2026-06-15T00:00:00Z",
        "end_utc": "2026-06-15T12:00:00Z",
        "cadence_hours": 6,
    }
    assert v.expected_cycles(spec) == {
        "2026-06-15T00:00:00Z",
        "2026-06-15T06:00:00Z",
        "2026-06-15T12:00:00Z",
    }


def test_model_grid_identity_is_model_specific():
    gfs = {
        "model_key": "gfs_025",
        "config_canonical_sha256": "a",
        "station_catalog_canonical_sha256": "b",
    }
    gefs = {**gfs, "model_key": "gefs_operational"}
    assert v.model_grid_identity("gfs", gfs) != v.model_grid_identity("gefs", gefs)


def test_compare_forecasts_rejects_omitted_and_extra_rows():
    key = (
        "hrrr",
        "KLAX",
        "2026-06-15T07:00:00Z",
        1,
        "2026-06-15T08:00:00Z",
        "temperature_2m",
        "",
        "grid",
    )
    errors = []
    v.compare_forecasts({key: {}}, {}, errors)
    assert any("missing" in error for error in errors)
    errors = []
    v.compare_forecasts({}, {key: {}}, errors)
    assert any("extra" in error for error in errors)


def test_compare_forecasts_rejects_wrong_raw_value():
    key = (
        "gfs",
        "KLAX",
        "2026-06-15T12:00:00Z",
        0,
        "2026-06-15T12:00:00Z",
        "temperature_2m",
        "",
        "grid",
    )
    metadata = {
        "unit": "degF",
        "grid_x": "1",
        "grid_y": "2",
        "grid_lat": "3",
        "grid_lon": "4",
        "source_config_canonical_sha256": "config",
        "collector_sha256": "collector",
        "source_artifact_path": "raw.gz",
        "source_artifact_sha256": "raw",
        "assumed_available_at_utc": "2026-06-15T15:30:00Z",
    }
    expected = {key: {**metadata, "value": 70.0}}
    actual = {
        key: {
            **metadata,
            "value": 75.0,
            "availability_certified": "false",
            "certified_available_at_utc": "",
            "availability_method": "configured_delay_assumption",
        }
    }
    errors = []
    v.compare_forecasts(expected, actual, errors)
    assert any("value mismatch" in error for error in errors)


def test_gap_evidence_is_exactly_two_shared_404_cycles():
    config = v.json.loads(v.DEFAULT_ACCEPTANCE.read_text(encoding="utf-8"))
    errors = []
    v.validate_gap_evidence(
        config,
        {"hrrr_v1": {}, "hrrr_supp_v1": {}},
        errors,
    )
    assert errors == []


def test_real_bounded_integration_passes_locked_validator():
    result = v.validate(v.DEFAULT_ACCEPTANCE, v.DEFAULT_LOCK, v.DEFAULT_RAW, v.DEFAULT_OUTPUT)
    assert result["status"] == "PASS", result["errors"]
    assert result["forecast_rows_expected"] == 24500
    assert result["forecast_rows_actual"] == 24500
    assert result["observation_rows"] == 6233
    assert result["label_rows"] == 5
