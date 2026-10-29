#!/usr/bin/env python3
"""Audit multi-scan quality coverage in diagnostic GOES-19 CSM station crops.

This reports source coverage only. It does not construct a candidate feature,
infer first-public availability, read labels or market data, or score a model.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import tempfile
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import numpy as np
from netCDF4 import Dataset
from pyproj import CRS, Geod, Transformer


EXPERIMENT_ID = "goes19-acm-cloud-transition-feasibility-v1"
FILL_PROBABILITY = 65535
ACM_CLASSES = (0, 1, 2, 3)
WINDOW_SIZE = 5
WINDOW_RADIUS = WINDOW_SIZE // 2
DEFAULT_WINDOW_SIZES = (5,)


class CoverageAuditError(RuntimeError):
    """Raised when source identities or the station grid cannot be audited."""


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def window_bounds(center: int, size: int, radius: int = WINDOW_RADIUS) -> tuple[int, int]:
    """Return a centered, odd-width half-open window or fail at array edges."""
    start = center - radius
    stop = center + radius + 1
    if start < 0 or stop > size:
        raise CoverageAuditError("station_window_outside_source_grid")
    if stop - start != 2 * radius + 1:
        raise CoverageAuditError("station_window_has_wrong_width")
    return start, stop


def quality_counts(
    acm: np.ndarray,
    cloud_probability_raw: np.ndarray,
    dqf: np.ndarray,
    *,
    probability_fill: int = FILL_PROBABILITY,
    probability_scale: float = 1.0,
    probability_offset: float = 0.0,
) -> dict[str, Any]:
    """Count valid pixels and summarize decoded probability without masking."""
    if acm.shape != cloud_probability_raw.shape or acm.shape != dqf.shape:
        raise CoverageAuditError("station_crop_shapes_differ")
    if not np.isfinite(probability_scale) or probability_scale <= 0:
        raise CoverageAuditError("cloud_probability_scale_invalid")
    if not np.isfinite(probability_offset):
        raise CoverageAuditError("cloud_probability_offset_invalid")
    class_valid = np.isin(acm, ACM_CLASSES)
    probability_valid = cloud_probability_raw != probability_fill
    dqf_good = dqf == 0
    joint_good = class_valid & probability_valid & dqf_good
    decoded_probability = (
        cloud_probability_raw.astype(np.float64) * probability_scale + probability_offset
    )[joint_good]
    if decoded_probability.size and (
        not np.isfinite(decoded_probability).all()
        or np.any(decoded_probability < 0.0)
        or np.any(decoded_probability > 1.0)
    ):
        raise CoverageAuditError("decoded_cloud_probability_outside_unit_interval")
    class_counts = {
        str(value): int(np.count_nonzero(joint_good & (acm == value)))
        for value in ACM_CLASSES
    }
    dqf_counts = {
        str(int(value)): int(count)
        for value, count in zip(*np.unique(dqf, return_counts=True), strict=True)
    }
    return {
        "expected_pixels": int(acm.size),
        "dqf_good_pixels": int(np.count_nonzero(dqf_good)),
        "acm_valid_pixels": int(np.count_nonzero(class_valid)),
        "cloud_probability_nonfill_pixels": int(np.count_nonzero(probability_valid)),
        "joint_good_pixels": int(np.count_nonzero(joint_good)),
        "acm_class_counts_among_joint_good": class_counts,
        "dqf_value_counts": dqf_counts,
        "cloud_probability_mean": (
            float(np.mean(decoded_probability)) if decoded_probability.size else None
        ),
        "cloud_probability_std": (
            float(np.std(decoded_probability)) if decoded_probability.size else None
        ),
        "cloud_probability_min": (
            float(np.min(decoded_probability)) if decoded_probability.size else None
        ),
        "cloud_probability_max": (
            float(np.max(decoded_probability)) if decoded_probability.size else None
        ),
        "cloud_probability_p10": (
            float(np.percentile(decoded_probability, 10)) if decoded_probability.size else None
        ),
        "cloud_probability_p50": (
            float(np.percentile(decoded_probability, 50)) if decoded_probability.size else None
        ),
        "cloud_probability_p90": (
            float(np.percentile(decoded_probability, 90)) if decoded_probability.size else None
        ),
    }


def load_json(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise CoverageAuditError(f"json_read_failed:{path.name}") from exc
    if not isinstance(value, dict):
        raise CoverageAuditError(f"json_root_not_object:{path.name}")
    return value


def accepted_records(ledger_path: Path) -> tuple[list[dict[str, Any]], bool]:
    try:
        raw = ledger_path.read_bytes()
    except OSError as exc:
        raise CoverageAuditError("capture_ledger_unreadable") from exc
    lines = raw.splitlines(keepends=True)
    ignored_torn_tail = bool(lines and not lines[-1].endswith((b"\n", b"\r")))
    if ignored_torn_tail:
        lines = lines[:-1]
    records: dict[str, dict[str, Any]] = {}
    for line_number, line in enumerate(lines, start=1):
        if not line.strip():
            continue
        try:
            record = json.loads(line)
        except json.JSONDecodeError as exc:
            raise CoverageAuditError(f"ledger_json_invalid_line_{line_number}") from exc
        if (
            isinstance(record, dict)
            and record.get("event_type") == "accepted"
            and record.get("status") == "accepted"
        ):
            key = record.get("source_key")
            if not isinstance(key, str) or not key:
                raise CoverageAuditError("accepted_record_missing_source_key")
            existing = records.get(key)
            if existing is not None and (
                existing.get("sha256") != record.get("sha256")
                or existing.get("size_bytes") != record.get("size_bytes")
            ):
                raise CoverageAuditError("conflicting_accepted_source_identity")
            records[key] = record
    return sorted(records.values(), key=lambda item: item["scan_start_utc"]), ignored_torn_tail


def projection_for(dataset: Dataset) -> tuple[CRS, Transformer, Transformer, float]:
    if "goes_imager_projection" not in dataset.variables:
        raise CoverageAuditError("source_projection_missing")
    projection_variable = dataset.variables["goes_imager_projection"]
    projection_attrs = {
        name: getattr(projection_variable, name)
        for name in projection_variable.ncattrs()
        if name != "long_name"
    }
    try:
        source_crs = CRS.from_cf(projection_attrs)
        to_projected = Transformer.from_crs("EPSG:4326", source_crs, always_xy=True)
        from_projected = Transformer.from_crs(source_crs, "EPSG:4326", always_xy=True)
        height = float(projection_attrs["perspective_point_height"])
    except (KeyError, TypeError, ValueError) as exc:
        raise CoverageAuditError("source_projection_invalid") from exc
    if height <= 0:
        raise CoverageAuditError("source_projection_height_invalid")
    return source_crs, to_projected, from_projected, height


def station_pixels(
    dataset: Dataset,
    stations: list[dict[str, Any]],
    window_sizes: tuple[int, ...],
) -> tuple[list[dict[str, Any]], tuple[int, int]]:
    if "x" not in dataset.variables or "y" not in dataset.variables:
        raise CoverageAuditError("source_grid_coordinates_missing")
    x_values = np.asarray(dataset.variables["x"][:], dtype=np.float64)
    y_values = np.asarray(dataset.variables["y"][:], dtype=np.float64)
    if x_values.ndim != 1 or y_values.ndim != 1:
        raise CoverageAuditError("source_grid_coordinates_not_1d")
    shape = (len(y_values), len(x_values))
    if dataset.dimensions["y"].size != shape[0] or dataset.dimensions["x"].size != shape[1]:
        raise CoverageAuditError("source_grid_dimensions_mismatch")

    _crs, to_projected, from_projected, height = projection_for(dataset)
    geod = Geod(ellps="WGS84")
    mapped: list[dict[str, Any]] = []
    for station in stations:
        try:
            station_id = str(station["station"])
            latitude = float(station["latitude"])
            longitude = float(station["longitude"])
            expected_x = int(station["nearest_pixel_x"])
            expected_y = int(station["nearest_pixel_y"])
        except (KeyError, TypeError, ValueError) as exc:
            raise CoverageAuditError("station_geometry_invalid") from exc
        projected_x, projected_y = to_projected.transform(longitude, latitude)
        x_index = int(np.abs(x_values - projected_x / height).argmin())
        y_index = int(np.abs(y_values - projected_y / height).argmin())
        if x_index != expected_x or y_index != expected_y:
            raise CoverageAuditError(f"station_pixel_mapping_changed:{station_id}")
        center_longitude, center_latitude = from_projected.transform(
            float(x_values[x_index] * height), float(y_values[y_index] * height)
        )
        _az1, _az2, distance_m = geod.inv(
            longitude, latitude, center_longitude, center_latitude
        )
        window_bounds_by_size: dict[str, list[int]] = {}
        for window_size in window_sizes:
            radius = (window_size - 1) // 2
            y0, y1 = window_bounds(y_index, shape[0], radius=radius)
            x0, x1 = window_bounds(x_index, shape[1], radius=radius)
            window_bounds_by_size[str(window_size)] = [y0, y1, x0, x1]
        mapped.append(
            {
                "station": station_id,
                "pixel_x": x_index,
                "pixel_y": y_index,
                "pixel_center_distance_m": round(float(distance_m), 3),
                "window_bounds_by_size_yx": window_bounds_by_size,
            }
        )
    return mapped, shape


def audit_capture(
    capture_root: Path,
    station_geometry_path: Path,
    window_sizes: tuple[int, ...] = DEFAULT_WINDOW_SIZES,
) -> dict[str, Any]:
    if not window_sizes or len(set(window_sizes)) != len(window_sizes):
        raise CoverageAuditError("window_sizes_empty_or_repeated")
    if any(size <= 0 or size % 2 == 0 for size in window_sizes):
        raise CoverageAuditError("window_sizes_must_be_positive_odd_integers")
    if WINDOW_SIZE not in window_sizes:
        raise CoverageAuditError("window_sizes_must_include_five_pixel_reference")
    manifest_path = capture_root / "capture_manifest.json"
    ledger_path = capture_root / "capture_ledger.jsonl"
    manifest = load_json(manifest_path)
    geometry = load_json(station_geometry_path)
    stations = geometry.get("stations")
    if not isinstance(stations, list) or len(stations) != 8:
        raise CoverageAuditError("expected_eight_station_geometries")
    records, ignored_torn_tail = accepted_records(ledger_path)
    if not records:
        raise CoverageAuditError("no_accepted_source_objects")

    station_totals_by_window: dict[str, dict[str, dict[str, Any]]] = {
        str(window_size): {
            str(station["station"]): {
                "files_seen": 0,
                "expected_pixels": 0,
                "dqf_good_pixels": 0,
                "acm_valid_pixels": 0,
                "cloud_probability_nonfill_pixels": 0,
                "joint_good_pixels": 0,
                "scans_with_all_pixels_joint_good": 0,
                "acm_class_counts_among_joint_good": {str(value): 0 for value in ACM_CLASSES},
                "dqf_value_counts": Counter(),
                "cloud_probability_sum": 0.0,
                "cloud_probability_sum_squares": 0.0,
                "cloud_probability_min": 1.0,
                "cloud_probability_max": 0.0,
                "minimum_joint_good_pixels": window_size * window_size,
                "maximum_joint_good_pixels": 0,
            }
            for station in stations
        }
        for window_size in window_sizes
    }
    object_results: list[dict[str, Any]] = []
    verified_count = 0
    previous_shape: tuple[int, int] | None = None
    previous_mapping: list[dict[str, Any]] | None = None

    for record in records:
        relative_path = record.get("stored_relative_path")
        source_key = record.get("source_key")
        if not isinstance(relative_path, str) or not isinstance(source_key, str):
            raise CoverageAuditError("accepted_record_missing_object_path")
        object_path = capture_root / Path(relative_path)
        if not object_path.is_file():
            raise CoverageAuditError(f"accepted_object_missing:{source_key}")
        if object_path.stat().st_size != int(record["size_bytes"]):
            raise CoverageAuditError(f"accepted_object_size_mismatch:{source_key}")
        if sha256_file(object_path) != record["sha256"]:
            raise CoverageAuditError(f"accepted_object_hash_mismatch:{source_key}")

        with Dataset(object_path, mode="r") as dataset:
            for name in ("ACM", "Cloud_Probabilities", "DQF"):
                if name not in dataset.variables:
                    raise CoverageAuditError(f"required_variable_missing:{name}")
                dataset.variables[name].set_auto_maskandscale(False)
            probability_variable = dataset.variables["Cloud_Probabilities"]
            probability_scale = float(getattr(probability_variable, "scale_factor", 0.0))
            probability_offset = float(getattr(probability_variable, "add_offset", 0.0))
            probability_fill = int(getattr(probability_variable, "_FillValue", -1))
            if probability_fill != FILL_PROBABILITY:
                raise CoverageAuditError("cloud_probability_fill_value_changed")
            mapping, grid_shape = station_pixels(dataset, stations, window_sizes)
            if previous_shape is not None and grid_shape != previous_shape:
                raise CoverageAuditError("grid_shape_changed_within_snapshot")
            if previous_mapping is not None and mapping != previous_mapping:
                raise CoverageAuditError("station_mapping_changed_within_snapshot")
            previous_shape = grid_shape
            previous_mapping = mapping
            per_station: list[dict[str, Any]] = []
            for station, point in zip(stations, mapping, strict=True):
                station_id = str(station["station"])
                window_counts: dict[str, dict[str, Any]] = {}
                for window_size in window_sizes:
                    y0, y1, x0, x1 = point["window_bounds_by_size_yx"][str(window_size)]
                    counts = quality_counts(
                        np.asarray(dataset.variables["ACM"][y0:y1, x0:x1]),
                        np.asarray(dataset.variables["Cloud_Probabilities"][y0:y1, x0:x1]),
                        np.asarray(dataset.variables["DQF"][y0:y1, x0:x1]),
                        probability_fill=probability_fill,
                        probability_scale=probability_scale,
                        probability_offset=probability_offset,
                    )
                    total = station_totals_by_window[str(window_size)][station_id]
                    total["files_seen"] += 1
                    for key in (
                        "expected_pixels",
                        "dqf_good_pixels",
                        "acm_valid_pixels",
                        "cloud_probability_nonfill_pixels",
                        "joint_good_pixels",
                    ):
                        total[key] += counts[key]
                    if counts["joint_good_pixels"] == window_size * window_size:
                        total["scans_with_all_pixels_joint_good"] += 1
                    total["minimum_joint_good_pixels"] = min(
                        total["minimum_joint_good_pixels"], counts["joint_good_pixels"]
                    )
                    total["maximum_joint_good_pixels"] = max(
                        total["maximum_joint_good_pixels"], counts["joint_good_pixels"]
                    )
                    for key, count in counts["acm_class_counts_among_joint_good"].items():
                        total["acm_class_counts_among_joint_good"][key] += count
                    total["dqf_value_counts"].update(counts["dqf_value_counts"])
                    if counts["cloud_probability_mean"] is not None:
                        valid_count = counts["joint_good_pixels"]
                        total["cloud_probability_sum"] += (
                            counts["cloud_probability_mean"] * valid_count
                        )
                        total["cloud_probability_sum_squares"] += (
                            counts["cloud_probability_std"] ** 2
                            + counts["cloud_probability_mean"] ** 2
                        ) * valid_count
                        total["cloud_probability_min"] = min(
                            total["cloud_probability_min"], counts["cloud_probability_min"]
                        )
                        total["cloud_probability_max"] = max(
                            total["cloud_probability_max"], counts["cloud_probability_max"]
                        )
                    window_counts[str(window_size)] = {
                        "window_bounds_yx": [y0, y1, x0, x1],
                        **counts,
                    }
                per_station.append({**point, "windows": window_counts})
        verified_count += 1
        object_results.append(
            {
                "source_key": source_key,
                "sha256": record["sha256"],
                "size_bytes": int(record["size_bytes"]),
                "scan_start_utc": record["scan_start_utc"],
                "scan_end_utc": record["scan_end_utc"],
                "retrieved_at_utc": record["retrieved_at_utc"],
                "cloud_probability_scale_factor": probability_scale,
                "cloud_probability_add_offset": probability_offset,
                "stations": per_station,
            }
        )

    ordered_scans = sorted(object_results, key=lambda row: row["scan_start_utc"])
    scan_starts = [datetime.fromisoformat(row["scan_start_utc"].replace("Z", "+00:00")) for row in ordered_scans]
    interval_counts = Counter(
        int((later - earlier).total_seconds())
        for earlier, later in zip(scan_starts, scan_starts[1:])
    )
    for station_totals in station_totals_by_window.values():
        for total in station_totals.values():
            total["joint_good_pixel_fraction"] = (
                total["joint_good_pixels"] / total["expected_pixels"]
                if total["expected_pixels"]
                else None
            )
            total["dqf_value_counts"] = dict(sorted(total["dqf_value_counts"].items()))
            valid_count = total["joint_good_pixels"]
            if valid_count:
                mean = total["cloud_probability_sum"] / valid_count
                second_moment = total["cloud_probability_sum_squares"] / valid_count
                total["cloud_probability_mean"] = mean
                total["cloud_probability_std"] = max(0.0, second_moment - mean**2) ** 0.5
            else:
                total["cloud_probability_mean"] = None
                total["cloud_probability_std"] = None
                total["cloud_probability_min"] = None
                total["cloud_probability_max"] = None
            del total["cloud_probability_sum"]
            del total["cloud_probability_sum_squares"]
    window_summaries = {
        window_size: station_totals_by_window[window_size]
        for window_size in sorted(station_totals_by_window, key=int)
    }
    dynamics_by_window: dict[str, dict[str, dict[str, Any]]] = {}
    time_index = {
        datetime.fromisoformat(row["scan_start_utc"].replace("Z", "+00:00")): row
        for row in ordered_scans
    }
    for window_size in sorted(window_summaries, key=int):
        station_dynamics: dict[str, dict[str, Any]] = {}
        for station in stations:
            station_id = str(station["station"])
            station_rows: dict[datetime, dict[str, Any]] = {}
            for scan_time, scan in time_index.items():
                station_row = next(
                    item for item in scan["stations"] if item["station"] == station_id
                )
                station_rows[scan_time] = station_row["windows"][window_size]
            changes: list[dict[str, Any]] = []
            for current_time, current_row in station_rows.items():
                previous_time = current_time - timedelta(minutes=15)
                if previous_time not in station_rows:
                    continue
                previous_row = station_rows[previous_time]
                if (
                    current_row["cloud_probability_mean"] is None
                    or previous_row["cloud_probability_mean"] is None
                ):
                    continue
                previous_receipt = datetime.fromisoformat(
                    time_index[previous_time]["retrieved_at_utc"].replace("Z", "+00:00")
                )
                current_receipt = datetime.fromisoformat(
                    time_index[current_time]["retrieved_at_utc"].replace("Z", "+00:00")
                )
                pair_available_at = max(previous_receipt, current_receipt)
                changes.append(
                    {
                        "scan_start_utc": current_time.isoformat().replace("+00:00", "Z"),
                        "previous_scan_retrieved_at_utc": time_index[previous_time][
                            "retrieved_at_utc"
                        ],
                        "current_scan_retrieved_at_utc": time_index[current_time][
                            "retrieved_at_utc"
                        ],
                        "local_pair_available_at_utc": pair_available_at.isoformat().replace(
                            "+00:00", "Z"
                        ),
                        "difference_current_minus_15m": (
                            current_row["cloud_probability_mean"]
                            - previous_row["cloud_probability_mean"]
                        ),
                    }
                )
            values = [row["difference_current_minus_15m"] for row in changes]
            station_dynamics[station_id] = {
                "exact_15m_pair_count": len(values),
                "mean_signed_15m_change": float(np.mean(values)) if values else None,
                "mean_absolute_15m_change": float(np.mean(np.abs(values))) if values else None,
                "maximum_absolute_15m_change": float(np.max(np.abs(values))) if values else None,
                "pairs": changes,
            }
        dynamics_by_window[window_size] = station_dynamics

    return {
        "schema_version": 1,
        "audit_version": "1.1.0",
        "experiment_id": EXPERIMENT_ID,
        "audited_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z"),
        "capture_root": str(capture_root.resolve()),
        "manifest_snapshot": {
            "status": manifest.get("status"),
            "accepted_objects": manifest.get("accepted_objects"),
            "accepted_bytes": manifest.get("accepted_bytes"),
            "last_poll_finished_at_utc": manifest.get("last_poll_finished_at_utc"),
        },
        "station_geometry_sha256": sha256_file(station_geometry_path),
        "window_sizes_pixels": list(window_sizes),
        "window_definition": "odd-width diagnostic windows centered at the nearest grid cell; none is a frozen feature window",
        "raw_decode": "netCDF auto-mask and auto-scale disabled; Cloud_Probabilities fill is 65535; DQF good is exactly 0; ACM valid classes are 0 through 3",
        "accepted_objects_in_ledger": len(records),
        "objects_verified_and_parsed": verified_count,
        "ignored_unterminated_ledger_tail": ignored_torn_tail,
        "all_objects_verified": verified_count == len(records),
        "scan_start_min_utc": ordered_scans[0]["scan_start_utc"],
        "scan_start_max_utc": ordered_scans[-1]["scan_start_utc"],
        "scan_interval_seconds_counts": dict(sorted(interval_counts.items())),
        "station_summaries": window_summaries[str(WINDOW_SIZE)],
        "station_summaries_by_window": window_summaries,
        "exact_15m_cloud_probability_change_diagnostics": dynamics_by_window,
        "objects": ordered_scans,
        "interpretation_limit": "Coverage applies only to this captured source snapshot and diagnostic window. It does not select a feature, establish first public availability, or show predictive or trading value.",
    }


def atomic_json_write(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            "w", encoding="utf-8", dir=path.parent, prefix=f".{path.name}.", suffix=".tmp", delete=False
        ) as handle:
            temporary = Path(handle.name)
            json.dump(payload, handle, indent=2, sort_keys=True)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    finally:
        if temporary is not None and temporary.exists():
            temporary.unlink()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--capture-root", type=Path, default=Path("data/raw/goes19_acm_cloud_transition_v1"))
    parser.add_argument(
        "--station-geometry",
        type=Path,
        default=Path("reports/research/goes19_acm_cloud_transition_feasibility_v1/STATION_PIXEL_SMOKE.json"),
    )
    parser.add_argument(
        "--window-sizes",
        type=int,
        nargs="+",
        default=list(DEFAULT_WINDOW_SIZES),
        help="odd diagnostic widths in pixels; must include 5 for comparison",
    )
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        result = audit_capture(args.capture_root, args.station_geometry, tuple(args.window_sizes))
        atomic_json_write(args.output, result)
    except (CoverageAuditError, OSError, ValueError, KeyError) as exc:
        parser.error(str(exc))
    print(
        json.dumps(
            {
                "accepted_objects": result["accepted_objects_in_ledger"],
                "verified_objects": result["objects_verified_and_parsed"],
                "scan_interval_seconds_counts": result["scan_interval_seconds_counts"],
                "station_summaries": result["station_summaries"],
                "station_summaries_by_window": result["station_summaries_by_window"],
                "exact_15m_cloud_probability_change_diagnostics": result[
                    "exact_15m_cloud_probability_change_diagnostics"
                ],
                "output": str(args.output),
            },
            sort_keys=True,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
