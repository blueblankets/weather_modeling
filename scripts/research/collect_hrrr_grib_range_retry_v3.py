"""Exact-cycle HRRR recovery from indexed NOAA GRIB2 objects.

Used only when the reviewed University of Utah Zarr object is present but has
invalid shape/cycle identity.  The fallback discovers the cycle's contiguous
forecast leads, range-reads only the requested meteorological messages, checks
their embedded cycle/lead/level identities, and requires the nearest GRIB grid
point to match the reviewed HRRR grid map.
"""

from __future__ import annotations

import gzip
import math
import re
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import collect_gefs_operational_every_cycle_v1 as transport
import collect_hrrr_zarr_every_cycle_v1 as temp_base
import collect_hrrr_zarr_supplemental_variables_v1 as supp_base


AWS_BASE = "https://noaa-hrrr-bdp-pds.s3.amazonaws.com"
KEY_RE = re.compile(r"wrfsfcf(\d{2})\.grib2\.idx$")
FIELD_SPECS = {
    "temperature_2m": ("TMP", "2 m above ground"),
    "dewpoint_2m": ("DPT", "2 m above ground"),
    "u_wind_10m": ("UGRD", "10 m above ground"),
    "v_wind_10m": ("VGRD", "10 m above ground"),
    "total_cloud_cover": ("TCDC", "entire atmosphere"),
}
GRID_INDEX_CACHE: dict[
    tuple[str, tuple[Any, ...]], dict[str, dict[str, Any]]
] = {}


def cycle_prefix(cycle: datetime) -> str:
    return (
        f"hrrr.{cycle:%Y%m%d}/conus/hrrr.t{cycle:%H}z.wrfsfcf"
    )


def source_url(cycle: datetime, forecast_hour: int) -> str:
    return f"{AWS_BASE}/{cycle_prefix(cycle)}{forecast_hour:02d}.grib2"


def forecast_hours(config: dict[str, Any], cycle: datetime) -> list[int]:
    prefix = cycle_prefix(cycle)
    response = transport.thread_session(config).get(
        AWS_BASE,
        params={"list-type": "2", "prefix": prefix, "max-keys": "1000"},
        timeout=int(config["network"]["request_timeout_seconds"]),
    )
    if response.status_code != 200:
        raise temp_base.CollectionFailure(
            "source_request_failed",
            f"hrrr_s3_list_http_{response.status_code}:{prefix}",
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
        match = KEY_RE.search(element.text)
        if match:
            observed.add(int(match.group(1)))
    if not observed or 0 not in observed:
        raise temp_base.CollectionFailure(
            "source_not_listed", "hrrr_grib_cycle_has_no_forecast_index_set"
        )
    maximum = max(observed)
    expected = set(range(maximum + 1))
    if observed != expected:
        raise temp_base.CollectionFailure(
            "source_payload_invalid", "hrrr_grib_forecast_index_set_not_contiguous"
        )
    output = list(range(1, maximum + 1))
    if len(output) not in {
        int(item) for item in config["source"]["allowed_forecast_lengths"]
    }:
        raise temp_base.CollectionFailure(
            "source_identity_invalid",
            f"hrrr_grib_forecast_length_not_allowed:{len(output)}",
        )
    return output


def select_field(
    index_payload: bytes,
    cycle: datetime,
    forecast_hour: int,
    variable: str,
):
    try:
        text = index_payload.decode("ascii")
    except UnicodeDecodeError as exc:
        raise temp_base.CollectionFailure(
            "source_payload_invalid", "hrrr_index_is_not_ascii"
        ) from exc
    parsed = []
    for raw in text.splitlines():
        fields = raw.strip().split(":")
        if len(fields) < 6:
            continue
        try:
            offset = int(fields[1])
        except ValueError:
            continue
        parsed.append((raw.strip(), offset, fields))
    name, level = FIELD_SPECS[variable]
    positions = [
        pos
        for pos, (_, _, fields) in enumerate(parsed)
        if fields[3].strip() == name and fields[4].strip() == level
    ]
    if len(positions) != 1 or positions[0] + 1 >= len(parsed):
        raise temp_base.CollectionFailure(
            "index_selection_failed",
            f"hrrr_{variable}_candidate_count_{len(positions)}",
        )
    pos = positions[0]
    line, start, fields = parsed[pos]
    expected_step = f"{forecast_hour} hour fcst"
    if (
        fields[2].strip() != f"d={cycle:%Y%m%d%H}"
        or expected_step not in {item.strip() for item in fields[5:]}
    ):
        raise temp_base.CollectionFailure(
            "index_selection_failed", f"hrrr_{variable}_index_identity_mismatch"
        )
    end = parsed[pos + 1][1] - 1
    return transport.IndexRecord(line=line, start=start, end=end)


def decode_field(
    payload: bytes,
    variable: str,
    grid_map: dict[str, Any],
    cycle: datetime,
    forecast_hour: int,
) -> tuple[dict[str, float], dict[str, Any]]:
    transport.ECCODES_LOCK.acquire()
    handle = None
    try:
        import eccodes

        handle = eccodes.codes_new_from_message(payload)
        short_name, expected_level = FIELD_SPECS[variable]
        embedded = {
            "short_name": str(eccodes.codes_get(handle, "shortName")),
            "type_of_level": str(eccodes.codes_get(handle, "typeOfLevel")),
            "level": int(eccodes.codes_get(handle, "level")),
            "data_date": int(eccodes.codes_get(handle, "dataDate")),
            "data_time": int(eccodes.codes_get(handle, "dataTime")),
            "forecast_hour": int(eccodes.codes_get(handle, "endStep")),
        }
        geometry = tuple(
            eccodes.codes_get(handle, key)
            for key in (
                "gridType",
                "numberOfDataPoints",
                "Nx",
                "Ny",
                "latitudeOfFirstGridPointInDegrees",
                "longitudeOfFirstGridPointInDegrees",
                "DxInMetres",
                "DyInMetres",
                "LoVInDegrees",
                "Latin1InDegrees",
                "Latin2InDegrees",
                "iScansNegatively",
                "jScansPositively",
                "jPointsAreConsecutive",
            )
        )
        allowed_short_names = {
            "temperature_2m": {"2t", "t"},
            "dewpoint_2m": {"2d", "dpt"},
            "u_wind_10m": {"10u", "u"},
            "v_wind_10m": {"10v", "v"},
            "total_cloud_cover": {"tcc", "tcdc"},
        }[variable]
        expected_type = (
            "atmosphere" if variable == "total_cloud_cover" else "heightAboveGround"
        )
        expected_numeric_level = 0 if variable == "total_cloud_cover" else int(
            expected_level.split()[0]
        )
        if (
            embedded["short_name"].lower() not in allowed_short_names
            or embedded["type_of_level"] != expected_type
            or embedded["level"] != expected_numeric_level
            or embedded["data_date"] != int(cycle.strftime("%Y%m%d"))
            or embedded["data_time"] != int(cycle.strftime("%H")) * 100
            or embedded["forecast_hour"] != forecast_hour
        ):
            raise temp_base.CollectionFailure(
                "source_identity_invalid",
                f"hrrr_{variable}_grib_identity_mismatch:{embedded}",
            )
        cache_key = (temp_base.quality.object_sha256(grid_map), geometry)
        grid_points = GRID_INDEX_CACHE.get(cache_key)
        if grid_points is None:
            grid_points = {}
            for station, mapping in sorted(grid_map["stations"].items()):
                nearest = eccodes.codes_grib_find_nearest(
                    handle,
                    float(mapping["grid_lat"]),
                    float(mapping["grid_lon"]),
                    is_lsm=False,
                    npoints=1,
                )[0]
                grid_lon = float(nearest["lon"])
                if grid_lon > 180:
                    grid_lon -= 360
                if (
                    abs(float(nearest["lat"]) - float(mapping["grid_lat"]))
                    > 1e-4
                    or abs(grid_lon - float(mapping["grid_lon"])) > 1e-4
                ):
                    raise temp_base.CollectionFailure(
                        "source_identity_invalid",
                        f"hrrr_grib_grid_map_mismatch:{station}",
                    )
                grid_points[station] = {
                    "index": int(nearest["index"]),
                    "lat": float(nearest["lat"]),
                    "lon": grid_lon,
                }
            GRID_INDEX_CACHE[cache_key] = grid_points
        ordered_stations = sorted(grid_map["stations"])
        decoded = eccodes.codes_get_double_elements(
            handle,
            "values",
            [grid_points[station]["index"] for station in ordered_stations],
        )
        values = {}
        for station, raw_value in zip(ordered_stations, decoded):
            value = float(raw_value)
            if not math.isfinite(value):
                raise temp_base.CollectionFailure(
                    "decode_failed", f"hrrr_grib_nonfinite_value:{station}"
                )
            values[station] = value
        return values, embedded
    except temp_base.CollectionFailure:
        raise
    except Exception as exc:
        raise temp_base.CollectionFailure(
            "decode_failed", f"hrrr_grib_decode_failed:{type(exc).__name__}"
        ) from exc
    finally:
        if handle is not None:
            import eccodes

            eccodes.codes_release(handle)
        transport.ECCODES_LOCK.release()


def collect_lead(
    config: dict[str, Any],
    grid_map: dict[str, Any],
    cycle: datetime,
    forecast_hour: int,
    variables: list[str],
):
    url = source_url(cycle, forecast_hour)
    index = transport.fetch_index(config, f"{url}.idx")
    values = {}
    lineage = []
    embedded = {}
    for variable in variables:
        selected = select_field(
            index.payload, cycle, forecast_hour, variable
        )
        grib = transport.fetch_range(config, url, selected)
        field_values, field_embedded = decode_field(
            grib.payload, variable, grid_map, cycle, forecast_hour
        )
        values[variable] = field_values
        embedded[variable] = field_embedded
        lineage.append(
            {
                "source_role": f"{variable}_grib_range",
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
                "embedded_grib_identity": field_embedded,
            }
        )
    return {"forecast_hour": forecast_hour, "values": values, "lineage": lineage}


def _timestamp(lineage: list[dict[str, Any]]) -> dict[str, Any]:
    latest = max(
        datetime.strptime(
            item["source_last_modified_utc"], "%Y-%m-%dT%H:%M:%SZ"
        ).replace(tzinfo=timezone.utc)
        for item in lineage
    )
    return {
        "latest_archive_object_last_modified_utc": temp_base.quality.iso_utc(latest),
        "archive_timestamp_class": "archive_backfill_or_migration",
        "zarr_conversion_timestamp_near_operational": False,
        "native_model_publication_timestamp_certified": False,
    }


def _collect(
    family: str,
    config: dict[str, Any],
    grid_map: dict[str, Any],
    station_catalog_doc: dict[str, Any],
    output_dir: Path,
    cycle: datetime,
    *,
    fallback_collector_path: Path | None = None,
    recovery_method: str = "noaa_hrrr_aws_indexed_grib_range_v3",
    forecast_hours_loader=None,
    lead_collector=None,
) -> dict[str, Any]:
    base_module = temp_base if family == "hrrr_temp_v1" else supp_base
    config_hash = base_module.quality.object_sha256(config)
    grid_hash = base_module.quality.object_sha256(grid_map)
    base_hash = base_module.quality.file_sha256(Path(base_module.__file__).resolve())
    fallback_hash = base_module.quality.file_sha256(
        (fallback_collector_path or Path(__file__)).resolve()
    )
    catalog = station_catalog_doc.get("stations", station_catalog_doc)
    selected_catalog_hash = None
    if family == "hrrr_supp_v1":
        selected = supp_base.selected_station_catalog_object(
            station_catalog_doc, sorted(grid_map["stations"])
        )
        selected_catalog_hash = supp_base.quality.object_sha256(selected)
    variables = (
        ["temperature_2m"]
        if family == "hrrr_temp_v1"
        else [
            "dewpoint_2m",
            "u_wind_10m",
            "v_wind_10m",
            "total_cloud_cover",
        ]
    )
    try:
        hours = (forecast_hours_loader or forecast_hours)(config, cycle)
        selected_lead_collector = lead_collector or collect_lead
        with ThreadPoolExecutor(max_workers=min(4, len(hours))) as executor:
            leads = list(
                executor.map(
                    lambda hour: selected_lead_collector(
                        config, grid_map, cycle, hour, variables
                    ),
                    hours,
                )
            )
        all_lineage = [item for lead in leads for item in lead["lineage"]]
        timestamp = _timestamp(all_lineage)
        station_rows = []
        for station, mapping in sorted(grid_map["stations"].items()):
            record = {
                "station": station,
                "station_lat": float(catalog[station]["lat"]),
                "station_lon": float(catalog[station]["lon"]),
                "grid_y": int(mapping["grid_y"]),
                "grid_x": int(mapping["grid_x"]),
                "grid_lat": float(mapping["grid_lat"]),
                "grid_lon": float(mapping["grid_lon"]),
                "chunk_id": str(mapping["chunk_id"]),
                "in_chunk_y": int(mapping["in_chunk_y"]),
                "in_chunk_x": int(mapping["in_chunk_x"]),
            }
            if family == "hrrr_temp_v1":
                kelvin = [lead["values"]["temperature_2m"][station] for lead in leads]
                record["temperature_2m_kelvin"] = kelvin
                record["temperature_2m_f"] = [
                    round((value - 273.15) * 9.0 / 5.0 + 32.0, 4)
                    for value in kelvin
                ]
            else:
                for spec in config["source"]["variables"]:
                    raw = [lead["values"][spec["canonical_name"]][station] for lead in leads]
                    for field, output_spec in spec["output_fields"].items():
                        record[field] = supp_base.convert_values(raw, output_spec)
            station_rows.append(record)
        common = {
            "schema_version": base_module.SCHEMA_VERSION,
            "collection_id": config["collection_id"],
            "config_canonical_sha256": config_hash,
            "grid_map_canonical_sha256": grid_hash,
            "collector_sha256": base_hash,
            "base_collector_sha256": base_hash,
            "fallback_collector_sha256": fallback_hash,
            "source_recovery_method": recovery_method,
            "model_key": config["source"]["model_key"],
            "model_cycle_utc": temp_base.quality.iso_utc(cycle),
            "forecast_hours": hours,
            "forecast_valid_times_utc": [
                temp_base.quality.iso_utc(cycle + timedelta(hours=hour))
                for hour in hours
            ],
            "forecast_length": len(hours),
            "source_archive": "NOAA HRRR AWS Open Data archive",
            "source_array_root": f"{AWS_BASE}/{cycle_prefix(cycle)}",
            "source_lineage": all_lineage,
            "source_chunk_count": len(all_lineage),
            "source_timestamp_interpretation": config["source"]["timestamp_interpretation"],
            "availability_certification": config["source"]["availability_certification"],
            **timestamp,
            "stations": station_rows,
        }
        if family == "hrrr_temp_v1":
            common.update(
                {
                    "source_variable": config["source"]["variable"],
                    "source_level": config["source"]["level"],
                    "source_dtype": "GRIB2",
                }
            )
        else:
            names = [item["canonical_name"] for item in config["source"]["variables"]]
            common.update(
                {
                    "selected_station_catalog_canonical_sha256": selected_catalog_hash,
                    "recorded_at_utc": temp_base.quality.iso_utc(temp_base.quality.utc_now()),
                    "station_count": len(station_rows),
                    "variable_count": len(names),
                    "variable_names": names,
                    "source_variables": names,
                }
            )
        base_module.quality.reject_forbidden_tokens(
            common, config["quality_contract"]["forbidden_missing_tokens"]
        )
        serialized = base_module.quality.canonical_json_bytes(common)
        compressed = gzip.compress(serialized, mtime=0)
        run_hash = base_module.quality.bytes_sha256(serialized)
        relative = (
            Path("runs")
            / cycle.strftime("%Y/%m/%d")
            / f"{cycle.strftime('%Y%m%dT%H%MZ')}.{run_hash}.json.gz"
        )
        base_module.quality.atomic_write_bytes(output_dir / relative, compressed)
        terminal = {
            "schema_version": base_module.SCHEMA_VERSION,
            "collection_id": config["collection_id"],
            "config_canonical_sha256": config_hash,
            "grid_map_canonical_sha256": grid_hash,
            "collector_sha256": base_hash,
            "base_collector_sha256": base_hash,
            "fallback_collector_sha256": fallback_hash,
            "source_recovery_method": recovery_method,
            "model_key": config["source"]["model_key"],
            "model_cycle_utc": temp_base.quality.iso_utc(cycle),
            "recorded_at_utc": temp_base.quality.iso_utc(temp_base.quality.utc_now()),
            "status": "ok",
            "missing_reason": "",
            "forecast_length": len(hours),
            "station_count": len(station_rows),
            "source_chunk_count": len(all_lineage),
            "source_array_root": f"{AWS_BASE}/{cycle_prefix(cycle)}",
            "source_metadata_sha256": base_module.quality.object_sha256(
                sorted(item["index_payload_sha256"] for item in all_lineage)
            ),
            "stored_object_path": relative.as_posix(),
            "stored_object_bytes": len(compressed),
            "stored_object_sha256": base_module.quality.bytes_sha256(compressed),
            "run_record_sha256": run_hash,
            **timestamp,
        }
        if selected_catalog_hash:
            terminal["selected_station_catalog_canonical_sha256"] = selected_catalog_hash
            terminal["variable_count"] = len(variables)
    except (temp_base.CollectionFailure, transport.CollectionFailure) as exc:
        terminal = {
            "schema_version": base_module.SCHEMA_VERSION,
            "collection_id": config["collection_id"],
            "config_canonical_sha256": config_hash,
            "grid_map_canonical_sha256": grid_hash,
            "collector_sha256": base_hash,
            "base_collector_sha256": base_hash,
            "fallback_collector_sha256": fallback_hash,
            "source_recovery_method": recovery_method,
            "model_key": config["source"]["model_key"],
            "model_cycle_utc": temp_base.quality.iso_utc(cycle),
            "recorded_at_utc": temp_base.quality.iso_utc(temp_base.quality.utc_now()),
            "status": exc.status,
            "missing_reason": exc.reason,
        }
        if selected_catalog_hash:
            terminal["selected_station_catalog_canonical_sha256"] = selected_catalog_hash
    base_module.quality.reject_forbidden_tokens(
        terminal, config["quality_contract"]["forbidden_missing_tokens"]
    )
    return terminal


def collect_temp_cycle(config, grid_map, station_catalog, output_dir, cycle):
    return _collect(
        "hrrr_temp_v1", config, grid_map, station_catalog, output_dir, cycle
    )


def collect_supp_cycle(cycle, config, grid_map, station_catalog, output_dir):
    return _collect(
        "hrrr_supp_v1", config, grid_map, station_catalog, output_dir, cycle
    )
