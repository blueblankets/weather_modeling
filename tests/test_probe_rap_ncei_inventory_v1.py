from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts" / "research"))

import probe_rap_ncei_inventory_v1 as inventory  # noqa: E402


def load_config() -> dict:
    return json.loads(
        (ROOT / "configs/rap_ncei_inventory_v1.json").read_text(
            encoding="utf-8"
        )
    )


def test_month_values_cover_inclusive_bounds() -> None:
    assert inventory.month_values(
        datetime(2018, 12, 1, tzinfo=timezone.utc),
        datetime(2019, 2, 28, 23, tzinfo=timezone.utc),
    ) == ["201812", "201901", "201902"]


def test_has_form_is_inventory_only_and_has_all_cycles() -> None:
    config = load_config()
    fields = inventory.has_inventory_form("201802", config)
    assert [value for key, value in fields if key == "stations"] == [
        f"{hour:02d}" for hour in range(24)
    ]
    assert ("directsub", "N") in fields
    assert ("endday", "28") in fields
    assert ("emailadd", "test@example.com") in fields


def test_parse_has_inventory_reconciles_count_and_bytes() -> None:
    payload = b"""
    There are 2 files available for ordering ( 300 bytes of data).
    <OPTION SELECTED VALUE="10">
      rap_130_2018010100.g2.tar - 100
    <OPTION SELECTED VALUE="11">
      rap_130_2018010101.g2.tar - 200
    """
    parsed = inventory.parse_has_inventory(payload, "201801")
    assert parsed["reported_file_count"] == 2
    assert parsed["reported_bytes"] == 300
    assert parsed["forecast_file_count"] == 2
    assert parsed["excluded_nonforecast_file_count"] == 0
    assert parsed["cycles"][1]["cycle_utc"] == "2018-01-01T01:00:00Z"


def test_parse_has_inventory_rejects_bad_total() -> None:
    payload = b"""
    There are 1 files available for ordering ( 99 bytes of data).
    <OPTION SELECTED VALUE="10">
      rap_130_2018010100.g2.tar - 100
    """
    with pytest.raises(
        inventory.InventoryFailure, match="byte total"
    ):
        inventory.parse_has_inventory(payload, "201801")


def test_parse_has_inventory_explicitly_excludes_analysis_bundle() -> None:
    payload = b"""
    There are 2 files available for ordering ( 150 bytes of data).
    <OPTION SELECTED VALUE="10">
      rap_130_2021031402.g2.tar - 100
    <OPTION SELECTED VALUE="11">
      rapanl_130_2021031402.g2.tar - 50
    """
    parsed = inventory.parse_has_inventory(payload, "202103")
    assert parsed["forecast_file_count"] == 1
    assert parsed["excluded_nonforecast_file_count"] == 1
    assert parsed["excluded_nonforecast_bytes"] == 50
    assert parsed["excluded_nonforecast_options"][0][
        "exclusion_reason"
    ] == "nonforecast_bundle_name"


def test_parse_month_catalog_resolves_day_urls() -> None:
    payload = b"""<?xml version="1.0"?>
    <catalog
      xmlns="http://www.unidata.ucar.edu/namespaces/thredds/InvCatalog/v1.0"
      xmlns:xlink="http://www.w3.org/1999/xlink">
      <dataset>
        <catalogRef xlink:href="20180102/catalog.xml"
          xlink:title="20180102"/>
        <catalogRef xlink:href="20180101/catalog.xml"
          xlink:title="20180101"/>
      </dataset>
    </catalog>
    """
    assert inventory.parse_month_catalog(
        payload, "https://example.test/201801/catalog.xml"
    ) == [
        (
            "20180101",
            "https://example.test/201801/20180101/catalog.xml",
        ),
        (
            "20180102",
            "https://example.test/201801/20180102/catalog.xml",
        ),
    ]


def test_parse_day_catalog_preserves_lineage_and_identity() -> None:
    payload = b"""<?xml version="1.0"?>
    <catalog
      xmlns="http://www.unidata.ucar.edu/namespaces/thredds/InvCatalog/v1.0">
      <dataset>
        <dataset name="rap_130_20180101_0600_021.grb2"
          urlPath="model-rap130-old/x.grb2">
          <dataSize units="Mbytes">17.50</dataSize>
          <date type="modified">2018-01-02T00:00:00Z</date>
        </dataset>
      </dataset>
    </catalog>
    """
    rows = inventory.parse_day_catalog(
        payload,
        "20180101",
        "model-rap130-old",
        "https://example.test/fileServer",
        "https://example.test/catalog.xml",
        "a" * 64,
    )
    assert rows == [
        {
            "cycle_utc": "2018-01-01T06:00:00Z",
            "forecast_hour": 21,
            "file_name": "rap_130_20180101_0600_021.grb2",
            "url_path": "model-rap130-old/x.grb2",
            "source_url": (
                "https://example.test/fileServer/"
                "model-rap130-old/x.grb2"
            ),
            "catalog_root": "model-rap130-old",
            "catalog_url": "https://example.test/catalog.xml",
            "catalog_sha256": "a" * 64,
            "catalog_data_size_status": "listed",
            "catalog_data_size_value": 17.5,
            "catalog_data_size_units": "Mbytes",
            "source_last_modified_status": "listed",
            "source_last_modified_utc": "2018-01-02T00:00:00Z",
        }
    ]


def test_parse_day_catalog_labels_missing_optional_metadata() -> None:
    payload = b"""<?xml version="1.0"?>
    <catalog
      xmlns="http://www.unidata.ucar.edu/namespaces/thredds/InvCatalog/v1.0">
      <dataset>
        <dataset name="rap_130_20180101_0600_000.grb2"
          urlPath="model-rap130-old/x.grb2"/>
      </dataset>
    </catalog>
    """
    row = inventory.parse_day_catalog(
        payload,
        "20180101",
        "model-rap130-old",
        "https://example.test/fileServer",
        "https://example.test/catalog.xml",
        "a" * 64,
    )[0]
    assert row["catalog_data_size_status"] == "not_listed"
    assert "catalog_data_size_value" not in row
    assert row["source_last_modified_status"] == "not_listed"
    assert "source_last_modified_utc" not in row


@pytest.mark.parametrize(
    ("cycle", "maximum"),
    [
        ("2018-07-11T03:00:00Z", 21),
        ("2018-07-11T12:00:00Z", 21),
        ("2018-07-11T15:00:00Z", 39),
        ("2020-12-02T09:00:00Z", 39),
        ("2020-12-02T12:00:00Z", 21),
        ("2020-12-02T15:00:00Z", 51),
        ("2026-01-01T04:00:00Z", 21),
    ],
)
def test_expected_forecast_hours_follow_rap_version_policy(
    cycle: str, maximum: int
) -> None:
    values = inventory.expected_forecast_hours(
        load_config(), inventory.parse_utc(cycle)
    )
    assert values == list(range(maximum + 1))


def test_parse_aws_listing_keeps_only_grid130_indices() -> None:
    payload = b"""<?xml version="1.0" encoding="UTF-8"?>
    <ListBucketResult xmlns="http://s3.amazonaws.com/doc/2006-03-01/">
      <IsTruncated>true</IsTruncated>
      <Contents>
        <Key>rap.20240415/rap.t16z.awp130pgrbf01.grib2.idx</Key>
        <LastModified>2024-04-15T17:00:00.000Z</LastModified>
        <ETag>&quot;abc&quot;</ETag><Size>184384</Size>
      </Contents>
      <Contents>
        <Key>rap.20240415/rap.t16z.wrfnatf01.grib2.idx</Key>
        <LastModified>2024-04-15T17:00:00.000Z</LastModified>
        <ETag>&quot;def&quot;</ETag><Size>1</Size>
      </Contents>
      <NextContinuationToken>opaque-token</NextContinuationToken>
    </ListBucketResult>"""
    parsed = inventory.parse_aws_listing(payload)
    assert parsed["is_truncated"] is True
    assert parsed["next_continuation_token"] == "opaque-token"
    assert parsed["rows"] == [
        {
            "cycle_utc": "2024-04-15T16:00:00Z",
            "forecast_hour": 1,
            "index_object_key": (
                "rap.20240415/rap.t16z.awp130pgrbf01.grib2.idx"
            ),
            "grib_object_key": (
                "rap.20240415/rap.t16z.awp130pgrbf01.grib2"
            ),
            "source_last_modified_status": "listed",
            "source_last_modified_utc": "2024-04-15T17:00:00.000Z",
            "source_etag_status": "listed",
            "source_etag": "abc",
            "index_object_bytes": 184384,
        }
    ]


def test_summary_routes_only_exact_online_lead_sets_to_ncss() -> None:
    config = load_config()
    cycle_ok = {
        "cycle_utc": "2018-01-01T00:00:00Z",
        "bundle_bytes": 1,
        "acquisition_route": "thredds_ncss",
    }
    cycle_tape = {
        "cycle_utc": "2018-01-01T01:00:00Z",
        "bundle_bytes": 2,
        "acquisition_route": "has_tape_tar",
    }
    month = {
        "cycle_plan": [cycle_ok, cycle_tape],
        "has_missing_cycles_utc": [],
        "source_gap_cycles_utc": [],
        "expected_cycle_count": 2,
        "has_cycle_count": 2,
        "has_inventory": {
            "excluded_nonforecast_file_count": 0,
            "excluded_nonforecast_bytes": 0,
        },
    }
    result = inventory.summary(config, [month], {"x": "y"})
    assert result["status"] == "complete"
    assert result["aws_range_cycle_count"] == 0
    assert result["thredds_complete_cycle_count"] == 1
    assert result["online_complete_cycle_count"] == 1
    assert result["tape_required_cycle_count"] == 1
    assert result["tape_required_bundle_bytes"] == 2
    assert result["analysis_substitution_used"] is False
    assert result["orders_submitted"] is False


def test_summary_completes_with_explicit_source_gaps() -> None:
    config = load_config()
    month = {
        "cycle_plan": [],
        "has_missing_cycles_utc": ["2018-01-01T00:00:00Z"],
        "source_gap_cycles_utc": ["2018-01-01T00:00:00Z"],
        "expected_cycle_count": 1,
        "has_cycle_count": 0,
        "has_inventory": {
            "excluded_nonforecast_file_count": 0,
            "excluded_nonforecast_bytes": 0,
        },
    }
    result = inventory.summary(config, [month], {"x": "y"})
    assert result["status"] == "complete_with_source_gaps"
    assert result["has_missing_cycle_count"] == 1
    assert result["source_gap_cycle_count"] == 1


def test_config_is_locked_to_forecasts_and_non_ordering_inventory() -> None:
    config = load_config()
    inventory.validate_config(config)
    assert config["forecast_lead_policy"][
        "standard_max_forecast_hour"
    ] == 21
    assert (
        config["quality_contract"]["never_substitute_analysis_for_forecast"]
        is True
    )
