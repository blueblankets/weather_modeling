"""Complete exact partial HRRR cycles from NOAA's Google public mirror."""

from __future__ import annotations

import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

import collect_gefs_operational_every_cycle_v1 as transport
import collect_hrrr_grib_range_retry_v3 as aws
import collect_hrrr_zarr_every_cycle_v1 as temp_base


GCS_BASE = "https://storage.googleapis.com/high-resolution-rapid-refresh"
METHOD = "noaa_hrrr_aws_gcs_indexed_grib_range_v4"


def source_url(cycle, forecast_hour, base=GCS_BASE):
    return f"{base}/{aws.cycle_prefix(cycle)}{forecast_hour:02d}.grib2"


def _aws_hours(config: dict[str, Any], cycle) -> set[int]:
    prefix = aws.cycle_prefix(cycle)
    response = transport.thread_session(config).get(
        aws.AWS_BASE,
        params={"list-type": "2", "prefix": prefix, "max-keys": "1000"},
        timeout=int(config["network"]["request_timeout_seconds"]),
    )
    if response.status_code != 200:
        raise temp_base.CollectionFailure(
            "source_request_failed", f"hrrr_s3_list_http_{response.status_code}:{prefix}"
        )
    try:
        root = ET.fromstring(response.content)
    except ET.ParseError as exc:
        raise temp_base.CollectionFailure(
            "source_payload_invalid", "hrrr_s3_list_xml_invalid"
        ) from exc
    observed = set()
    for element in root.iter():
        if element.tag.rsplit("}", 1)[-1] != "Key" or not element.text:
            continue
        match = aws.KEY_RE.search(element.text)
        if match:
            observed.add(int(match.group(1)))
    return observed


def forecast_hours(config: dict[str, Any], cycle) -> list[int]:
    observed = _aws_hours(config, cycle)
    if not observed or 0 not in observed:
        raise temp_base.CollectionFailure(
            "source_not_listed", "hrrr_grib_cycle_has_no_forecast_index_set"
        )
    maximum = max(observed)
    allowed = {int(item) for item in config["source"]["allowed_forecast_lengths"]}
    if maximum not in allowed:
        raise temp_base.CollectionFailure(
            "source_identity_invalid",
            f"hrrr_mirror_forecast_length_not_allowed:{maximum}",
        )
    expected = set(range(maximum + 1))
    for hour in sorted(expected - observed):
        try:
            transport.fetch_index(config, f"{source_url(cycle, hour)}.idx")
        except transport.CollectionFailure as exc:
            raise temp_base.CollectionFailure(
                "source_not_listed",
                f"hrrr_forecast_hour_absent_all_mirrors:{hour}",
            ) from exc
    return list(range(1, maximum + 1))


def _collect_lead_from(
    base: str,
    config: dict[str, Any],
    grid_map: dict[str, Any],
    cycle,
    forecast_hour: int,
    variables: list[str],
):
    url = source_url(cycle, forecast_hour, base)
    index = transport.fetch_index(config, f"{url}.idx")
    values = {}
    lineage = []
    for variable in variables:
        selected = aws.select_field(index.payload, cycle, forecast_hour, variable)
        grib = transport.fetch_range(config, url, selected)
        field_values, embedded = aws.decode_field(
            grib.payload, variable, grid_map, cycle, forecast_hour
        )
        values[variable] = field_values
        lineage.append(
            {
                "source_role": f"{variable}_grib_range",
                "public_mirror_base_url": base,
                "forecast_hour": forecast_hour,
                "index_url": index.url,
                "index_etag": index.etag,
                "index_last_modified_utc": index.last_modified_utc,
                "index_content_length": index.content_length,
                "index_payload_sha256": index.payload_sha256,
                "selected_index_record": selected.line,
                "source_url": grib.url,
                "source_etag": grib.etag,
                "source_last_modified_utc": grib.last_modified_utc,
                "source_object_length": grib.object_length,
                "source_byte_range": grib.byte_range,
                "source_content_range": grib.content_range,
                "source_payload_sha256": grib.payload_sha256,
                "source_accessed_at_utc": grib.accessed_at_utc,
                "embedded_grib_identity": embedded,
            }
        )
    return {"forecast_hour": forecast_hour, "values": values, "lineage": lineage}


def collect_lead(config, grid_map, cycle, forecast_hour, variables):
    failures = []
    for base in (aws.AWS_BASE, GCS_BASE):
        try:
            return _collect_lead_from(
                base, config, grid_map, cycle, forecast_hour, variables
            )
        except (temp_base.CollectionFailure, transport.CollectionFailure) as exc:
            failures.append(f"{base}:{exc.status}:{exc.reason}")
    raise temp_base.CollectionFailure(
        "source_not_listed", "hrrr_public_mirrors_failed:" + "|".join(failures)
    )


def _collect(family, config, grid_map, station_catalog, output_dir, cycle):
    return aws._collect(
        family,
        config,
        grid_map,
        station_catalog,
        output_dir,
        cycle,
        fallback_collector_path=Path(__file__),
        recovery_method=METHOD,
        forecast_hours_loader=forecast_hours,
        lead_collector=collect_lead,
    )


def collect_temp_cycle(config, grid_map, station_catalog, output_dir, cycle):
    return _collect("hrrr_temp_v1", config, grid_map, station_catalog, output_dir, cycle)


def collect_supp_cycle(cycle, config, grid_map, station_catalog, output_dir):
    return _collect("hrrr_supp_v1", config, grid_map, station_catalog, output_dir, cycle)
