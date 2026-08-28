"""Targeted GFS recovery from NOAA's public AWS GRIB2 archive.

This is deliberately not a replacement for the reviewed GDEX collector.  It
is an exact-cycle fallback for rows whose GDEX file identity or NCSS subset
failed.  It range-reads only the TMP:2 m message named by each GRIB index and
records the immutable index/object identity for every lead.
"""

from __future__ import annotations

import math
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from email.utils import parsedate_to_datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import collect_gefs_operational_every_cycle_v1 as gefs
import collect_gfs_gdex_every_cycle_v1 as base


AWS_BASE = "https://noaa-gfs-bdp-pds.s3.amazonaws.com"
GCS_BASE = "https://storage.googleapis.com/global-forecast-system"
CONTENT_RANGE_RE = re.compile(r"bytes (\d+)-(\d+)/(\d+)")
REPAIR_SCAN_BEFORE_BYTES = 3 * 1024 * 1024
REPAIR_SCAN_AFTER_BYTES = 5 * 1024 * 1024


def source_url(
    cycle: datetime, forecast_hour: int, archive_base: str = AWS_BASE
) -> str:
    date = cycle.strftime("%Y%m%d")
    hour = cycle.strftime("%H")
    return (
        f"{archive_base}/gfs.{date}/{hour}/atmos/"
        f"gfs.t{hour}z.pgrb2.0p25.f{forecast_hour:03d}"
    )


def _decode_stations(
    payload: bytes,
    stations: dict[str, Any],
    cycle: datetime,
    forecast_hour: int,
) -> tuple[dict[str, dict[str, Any]], dict[str, Any]]:
    gefs.ECCODES_LOCK.acquire()
    handle = None
    try:
        import eccodes

        handle = eccodes.codes_new_from_message(payload)
        embedded = {
            "short_name": str(eccodes.codes_get(handle, "shortName")),
            "type_of_level": str(eccodes.codes_get(handle, "typeOfLevel")),
            "level": int(eccodes.codes_get(handle, "level")),
            "data_date": int(eccodes.codes_get(handle, "dataDate")),
            "data_time": int(eccodes.codes_get(handle, "dataTime")),
            "forecast_hour": int(eccodes.codes_get(handle, "endStep")),
            "grid_ni": int(eccodes.codes_get(handle, "Ni")),
            "grid_nj": int(eccodes.codes_get(handle, "Nj")),
        }
        if (
            embedded["short_name"] not in ("2t", "t")
            or embedded["type_of_level"] != "heightAboveGround"
            or embedded["level"] != 2
            or embedded["data_date"] != int(cycle.strftime("%Y%m%d"))
            or embedded["data_time"] != int(cycle.strftime("%H")) * 100
            or embedded["forecast_hour"] != forecast_hour
            or embedded["grid_ni"] != 1440
            or embedded["grid_nj"] != 721
        ):
            raise base.CollectionFailure(
                "source_identity_invalid", "aws_grib_embedded_identity_mismatch"
            )
        values = {}
        for station in sorted(stations):
            target = stations[station]
            nearest = eccodes.codes_grib_find_nearest(
                handle,
                float(target["lat"]),
                float(target["lon"]),
                is_lsm=False,
                npoints=1,
            )[0]
            kelvin = float(nearest["value"])
            grid_lat = float(nearest["lat"])
            grid_lon_360 = float(nearest["lon"])
            grid_lon = grid_lon_360 - 360 if grid_lon_360 > 180 else grid_lon_360
            flat_index = int(nearest["index"])
            lat_index, lon_index = divmod(flat_index, embedded["grid_ni"])
            distance = base.haversine_km(
                float(target["lat"]),
                float(target["lon"]),
                grid_lat,
                grid_lon,
            )
            if not all(
                math.isfinite(item)
                for item in (kelvin, grid_lat, grid_lon, distance)
            ) or not 180 <= kelvin <= 340:
                raise base.CollectionFailure(
                    "decode_failed", f"invalid_aws_station_value:{station}"
                )
            values[station] = {
                "temperature_2m_kelvin": round(kelvin, 4),
                "temperature_2m_f": round(
                    (kelvin - 273.15) * 9.0 / 5.0 + 32.0, 4
                ),
                "grid_lat": round(grid_lat, 6),
                "grid_lon": round(grid_lon, 6),
                "grid_lat_index_in_subset": lat_index,
                "grid_lon_index_in_subset": lon_index,
                "grid_distance_km": round(distance, 6),
            }
        return values, embedded
    except base.CollectionFailure:
        raise
    except Exception as exc:
        raise base.CollectionFailure(
            "decode_failed", f"aws_eccodes_decode_failed:{type(exc).__name__}"
        ) from exc
    finally:
        if handle is not None:
            import eccodes

            eccodes.codes_release(handle)
        gefs.ECCODES_LOCK.release()


def _repair_shifted_message(
    config: dict[str, Any],
    url: str,
    expected_start: int,
    cycle: datetime,
    forecast_hour: int,
):
    """Find one exact TMP:2 m message near a proven-bad archive index offset."""
    scan_start = max(0, expected_start - REPAIR_SCAN_BEFORE_BYTES)
    scan_end = expected_start + REPAIR_SCAN_AFTER_BYTES
    response = gefs.thread_session(config).get(
        url,
        headers={"Range": f"bytes={scan_start}-{scan_end}"},
        timeout=int(config["network"]["request_timeout_seconds"]),
    )
    if response.status_code != 206:
        raise base.CollectionFailure(
            "source_request_failed",
            f"gfs_repair_scan_http_{response.status_code}:{url}",
        )
    content_range = str(response.headers.get("Content-Range") or "")
    match = CONTENT_RANGE_RE.fullmatch(content_range)
    if not match or int(match.group(1)) != scan_start:
        raise base.CollectionFailure(
            "source_identity_invalid", "gfs_repair_scan_content_range_invalid"
        )
    payload = bytes(response.content)
    candidates = []
    position = 0
    while True:
        position = payload.find(b"GRIB", position)
        if position < 0:
            break
        if position + 16 > len(payload):
            break
        message_size = int.from_bytes(payload[position + 8 : position + 16], "big")
        message = payload[position : position + message_size]
        if len(message) != message_size or not message.endswith(b"7777"):
            position += 4
            continue
        handle = None
        gefs.ECCODES_LOCK.acquire()
        try:
            import eccodes

            handle = eccodes.codes_new_from_message(message)
            identity = {
                "short_name": str(eccodes.codes_get(handle, "shortName")),
                "type_of_level": str(eccodes.codes_get(handle, "typeOfLevel")),
                "level": int(eccodes.codes_get(handle, "level")),
                "data_date": int(eccodes.codes_get(handle, "dataDate")),
                "data_time": int(eccodes.codes_get(handle, "dataTime")),
                "forecast_hour": int(eccodes.codes_get(handle, "endStep")),
            }
        except Exception:
            identity = {}
        finally:
            if handle is not None:
                import eccodes

                eccodes.codes_release(handle)
            gefs.ECCODES_LOCK.release()
        if identity == {
            "short_name": "2t",
            "type_of_level": "heightAboveGround",
            "level": 2,
            "data_date": int(cycle.strftime("%Y%m%d")),
            "data_time": int(cycle.strftime("%H")) * 100,
            "forecast_hour": forecast_hour,
        }:
            candidates.append((position, message))
        position += max(4, message_size)
    if len(candidates) != 1:
        raise base.CollectionFailure(
            "source_identity_invalid",
            f"gfs_repair_scan_tmp2m_candidate_count_{len(candidates)}",
        )
    relative_start, message = candidates[0]
    absolute_start = scan_start + relative_start
    absolute_end = absolute_start + len(message) - 1
    etag = str(response.headers.get("ETag") or "")
    modified_raw = str(response.headers.get("Last-Modified") or "")
    try:
        modified = parsedate_to_datetime(modified_raw).astimezone(base.timezone.utc)
    except (TypeError, ValueError) as exc:
        raise base.CollectionFailure(
            "source_identity_invalid", "gfs_repair_scan_last_modified_invalid"
        ) from exc
    if not etag or etag.startswith("W/"):
        raise base.CollectionFailure(
            "source_identity_invalid", "gfs_repair_scan_lacks_strong_etag"
        )
    return SimpleNamespace(
        url=url,
        etag=etag,
        last_modified_utc=base.quality.iso_utc(modified),
        object_length=int(match.group(3)),
        byte_range=f"{absolute_start}-{absolute_end}",
        content_range=content_range,
        payload_sha256=base.quality.bytes_sha256(message),
        payload=message,
        accessed_at_utc=base.quality.iso_utc(base.quality.utc_now()),
        http_status=response.status_code,
        repair_scan_byte_range=f"{scan_start}-{scan_end}",
        repair_scan_payload_sha256=base.quality.bytes_sha256(payload),
    )


def collect_lead(
    config: dict[str, Any],
    stations: dict[str, Any],
    cycle: datetime,
    forecast_hour: int,
) -> dict[str, Any]:
    failures = []
    for archive_base in (AWS_BASE, GCS_BASE):
        url = source_url(cycle, forecast_hour, archive_base)
        try:
            index = gefs.fetch_index(config, f"{url}.idx")
            selected = gefs.select_tmp2m(index.payload, cycle, forecast_hour)
            grib = gefs.fetch_range(config, url, selected)
            values, embedded = _decode_stations(
                grib.payload, stations, cycle, forecast_hour
            )
            break
        except (base.CollectionFailure, gefs.CollectionFailure) as exc:
            failures.append(f"{archive_base}:{exc.status}:{exc.reason}")
    else:
        url = source_url(cycle, forecast_hour, GCS_BASE)
        try:
            index = gefs.fetch_index(config, f"{url}.idx")
            selected = gefs.select_tmp2m(index.payload, cycle, forecast_hour)
            grib = _repair_shifted_message(
                config, url, selected.start, cycle, forecast_hour
            )
            values, embedded = _decode_stations(
                grib.payload, stations, cycle, forecast_hour
            )
            archive_base = GCS_BASE
        except (base.CollectionFailure, gefs.CollectionFailure) as exc:
            failures.append(f"bounded_repair:{exc.status}:{exc.reason}")
            raise base.CollectionFailure(
                "decode_failed",
                "gfs_public_mirrors_failed:" + "|".join(failures),
            ) from exc
    lineage = {
        "public_mirror_base_url": archive_base,
        "index_url": index.url,
        "index_etag": index.etag,
        "index_last_modified_utc": index.last_modified_utc,
        "index_content_length": index.content_length,
        "index_payload_sha256": index.payload_sha256,
        "selected_index_record": selected.line,
        "grib_url": grib.url,
        "grib_etag": grib.etag,
        "grib_last_modified_utc": grib.last_modified_utc,
        "grib_object_length": grib.object_length,
        "grib_byte_range": grib.byte_range,
        "grib_content_range": grib.content_range,
        "grib_range_payload_sha256": grib.payload_sha256,
        "accessed_at_utc": grib.accessed_at_utc,
    }
    if hasattr(grib, "repair_scan_byte_range"):
        lineage.update(
            {
                "repair_scan_byte_range": grib.repair_scan_byte_range,
                "repair_scan_payload_sha256": grib.repair_scan_payload_sha256,
            }
        )
    return {
        "forecast_hour": forecast_hour,
        "forecast_valid_time_utc": base.quality.iso_utc(
            cycle + timedelta(hours=forecast_hour)
        ),
        "station_values": values,
        "embedded_grib_identity": embedded,
        "source_lineage": lineage,
    }


def collect_cycle(
    config: dict[str, Any],
    stations: dict[str, Any],
    output_dir: Path,
    cycle: datetime,
) -> dict[str, Any]:
    station_hash = base.quality.object_sha256(stations)
    forecast_hours = [int(value) for value in config["forecast_hours"]]
    base_hash = base.quality.file_sha256(Path(base.__file__).resolve())
    fallback_hash = base.quality.file_sha256(Path(__file__).resolve())
    try:
        workers = min(6, len(forecast_hours))
        with ThreadPoolExecutor(max_workers=workers) as executor:
            leads = list(
                executor.map(
                    lambda lead: collect_lead(config, stations, cycle, lead),
                    forecast_hours,
                )
            )
        station_rows = []
        for station in sorted(stations):
            first = leads[0]["station_values"][station]
            identity_keys = (
                "grid_lat",
                "grid_lon",
                "grid_lat_index_in_subset",
                "grid_lon_index_in_subset",
                "grid_distance_km",
            )
            identity = {key: first[key] for key in identity_keys}
            for lead in leads[1:]:
                if any(
                    lead["station_values"][station][key] != value
                    for key, value in identity.items()
                ):
                    raise base.CollectionFailure(
                        "source_identity_invalid",
                        f"aws_station_grid_changed_within_cycle:{station}",
                    )
            station_rows.append(
                {
                    "station": station,
                    "station_lat": float(stations[station]["lat"]),
                    "station_lon": float(stations[station]["lon"]),
                    **identity,
                    "temperature_2m_f": [
                        lead["station_values"][station]["temperature_2m_f"]
                        for lead in leads
                    ],
                    "temperature_2m_kelvin": [
                        lead["station_values"][station]["temperature_2m_kelvin"]
                        for lead in leads
                    ],
                }
            )
        run_record = {
            "schema_version": base.SCHEMA_VERSION,
            "collection_id": config["collection_id"],
            "config_canonical_sha256": base.quality.object_sha256(config),
            "station_catalog_canonical_sha256": station_hash,
            "collector_sha256": base_hash,
            "base_collector_sha256": base_hash,
            "fallback_collector_sha256": fallback_hash,
            "source_recovery_method": "noaa_gfs_aws_indexed_grib_range_v2",
            "model_key": config["source"]["model_key"],
            "model_cycle_utc": base.quality.iso_utc(cycle),
            "forecast_hours": forecast_hours,
            "forecast_valid_times_utc": [
                base.quality.iso_utc(cycle + timedelta(hours=hour))
                for hour in forecast_hours
            ],
            "forecast_length": len(forecast_hours),
            "source_archive": "NOAA GFS AWS Open Data archive",
            "source_variable": "TMP",
            "source_level_meters": 2.0,
            "source_timestamp_interpretation": config["source"][
                "timestamp_interpretation"
            ],
            "availability_certification": config["source"][
                "availability_certification"
            ],
            "source_lineage": [
                {
                    "forecast_hour": lead["forecast_hour"],
                    "embedded_grib_identity": lead["embedded_grib_identity"],
                    **lead["source_lineage"],
                }
                for lead in leads
            ],
            "stations": station_rows,
        }
        base.quality.reject_forbidden_tokens(
            run_record, config["quality_contract"]["forbidden_missing_tokens"]
        )
        serialized = base.quality.canonical_json_bytes(run_record)
        compressed = base.deterministic_gzip(serialized)
        run_hash = base.quality.bytes_sha256(serialized)
        relative = (
            Path("runs")
            / cycle.strftime("%Y/%m/%d")
            / f"{cycle.strftime('%Y%m%dT%H%MZ')}.{run_hash}.json.gz"
        )
        base.quality.atomic_write_bytes(output_dir / relative, compressed)
        terminal = base.terminal_base(
            config, station_hash, cycle, "ok", ""
        )
        terminal.update(
            {
                "base_collector_sha256": base_hash,
                "fallback_collector_sha256": fallback_hash,
                "source_recovery_method": "noaa_gfs_aws_indexed_grib_range_v2",
                "forecast_length": len(forecast_hours),
                "station_count": len(station_rows),
                "stored_object_path": relative.as_posix(),
                "stored_object_bytes": len(compressed),
                "stored_object_sha256": base.quality.bytes_sha256(compressed),
                "run_record_sha256": run_hash,
            }
        )
    except (base.CollectionFailure, gefs.CollectionFailure) as exc:
        terminal = base.terminal_base(
            config, station_hash, cycle, exc.status, exc.reason
        )
        terminal.update(
            {
                "base_collector_sha256": base_hash,
                "fallback_collector_sha256": fallback_hash,
                "source_recovery_method": "noaa_gfs_aws_indexed_grib_range_v2",
            }
        )
    base.validate_terminal(config, terminal)
    return terminal


def main() -> int:
    raise SystemExit(
        "This exact-cycle fallback is invoked by the reviewed targeted retry runner."
    )


if __name__ == "__main__":
    main()
