from __future__ import annotations

import argparse
import hashlib
import json
import math
from pathlib import Path
from typing import Any

import numpy as np
from pyproj import CRS, Transformer

ROOT = Path(__file__).resolve().parents[2]
COLLECTOR_PATH = ROOT / "scripts/research/collect_goes18_dsr_prospective_v1.py"
DEFAULT_RECEIPT = ROOT / (
    "data/raw/goes18_dsr_prospective_capture_v1/objects/"
    "d8a16a1195c32842d587f2f8aad05e415b8e7ad4066859989deb11a77184eab0.json"
)
DEFAULT_OUTPUT = ROOT / (
    "reports/research/goes18_dsr_prospective_capture_v1/"
    "CENTER_MAPPING_DIAGNOSTIC_20261104.json"
)
EXPECTED_OBJECT_KEY = (
    "ABI-L2-DSRF/2026/304/04/"
    "OR_ABI-L2-DSRF-M6_G18_s20263040440210_e20263040449518_c20263040455133.nc"
)
EXPECTED_RECEIPT_SHA256 = "f2939e5e4fe93be49eb719073edec2d71d08ddd258ecc3799b8fd058fdb894bf"


class GeometryAuditError(ValueError):
    pass


def axis_from_packed_index(size: int, scale_factor: float, add_offset: float) -> np.ndarray:
    """Reconstruct a regular coordinate axis from its retained packing metadata."""
    if size < 1 or not math.isfinite(scale_factor) or not math.isfinite(add_offset):
        raise GeometryAuditError("invalid packed coordinate-axis metadata")
    return np.arange(size, dtype=np.float64) * scale_factor + add_offset


def _make_forward_projection(projection: dict[str, Any]) -> tuple[float, Transformer]:
    height = float(projection["perspective_point_height"])
    crs = CRS.from_proj4(
        f"+proj=geos +h={height} "
        f"+lon_0={projection['longitude_of_projection_origin']} "
        f"+sweep={projection['sweep_angle_axis']} "
        f"+a={projection['semi_major_axis']} +b={projection['semi_minor_axis']} "
        "+units=m +no_defs"
    )
    return height, Transformer.from_crs("EPSG:4326", crs, always_xy=True)


def audit_receipt(receipt: dict[str, Any], receipt_file_sha256: str) -> dict[str, Any]:
    if receipt.get("object_key") != EXPECTED_OBJECT_KEY:
        raise GeometryAuditError("receipt object key differs from the frozen diagnostic object")
    if receipt.get("receipt_sha256") != EXPECTED_RECEIPT_SHA256:
        raise GeometryAuditError("canonical receipt hash differs from the frozen identity")

    metadata = receipt.get("source_metadata", {})
    axes = metadata.get("coordinate_metadata", {})
    projection = axes.get("projection", {})
    if axes.get("x_dtype") != "int16" or axes.get("y_dtype") != "int16":
        raise GeometryAuditError("coordinate axes are not the registered int16 fields")
    if axes.get("x_units") != "rad" or axes.get("y_units") != "rad":
        raise GeometryAuditError("coordinate axes are not in radians")

    x_axis = axis_from_packed_index(
        int(axes["x_shape"][0]),
        float(axes["x_scale_factor"]),
        float(axes["x_add_offset"]),
    )
    y_axis = axis_from_packed_index(
        int(axes["y_shape"][0]),
        float(axes["y_scale_factor"]),
        float(axes["y_add_offset"]),
    )
    height, forward = _make_forward_projection(projection)

    station_centers: dict[str, dict[str, Any]] = {}
    for station, window in sorted(receipt["station_windows"].items()):
        latitude = float(window["latitude"])
        longitude = float(window["longitude"])
        projected_x, projected_y = forward.transform(longitude, latitude)
        column = int(np.argmin(np.abs(x_axis - projected_x / height)))
        row = int(np.argmin(np.abs(y_axis - projected_y / height)))
        recorded_center = (int(window["row"]), int(window["column"]))
        reconstructed_center = (row, column)
        if reconstructed_center != recorded_center:
            raise GeometryAuditError(
                f"{station} reconstructed center {reconstructed_center} differs from "
                f"accepted center {recorded_center}"
            )
        station_centers[station] = {
            "accepted_center_row": recorded_center[0],
            "accepted_center_column": recorded_center[1],
            "reconstructed_center_matches": True,
        }

    if len(station_centers) != 8:
        raise GeometryAuditError(
            f"expected the frozen 8-station receipt, found {len(station_centers)} stations"
        )

    return {
        "schema_version": 1,
        "experiment_id": "goes18_dsr_receipt_center_mapping_diagnostic_v1",
        "source_experiment_id": receipt["experiment_id"],
        "object_key": receipt["object_key"],
        "object_etag": receipt["object_identity"]["head_etag"],
        "canonical_receipt_sha256": receipt["receipt_sha256"],
        "local_receipt_file_sha256": receipt_file_sha256,
        "diagnostic_scope": "metadata-only regular-grid station-center consistency check",
        "coordinate_method": {
            "axes": "zero-based index multiplied by the receipt scale_factor plus add_offset",
            "projection": "GOES geostationary CRS from the accepted receipt projection attributes",
            "validation": "all 8 reconstructed airport centers match the accepted receipt row/column",
            "collector_script_sha256": hashlib.sha256(COLLECTOR_PATH.read_bytes()).hexdigest(),
        },
        "station_center_count": len(station_centers),
        "station_centers": station_centers,
        "limitations": [
            "Raw x/y axis sample values and 5x5 pixel centers were not retained in this receipt. The regular-grid reconstruction is checked against the eight accepted center indices, not byte-compared to the original arrays.",
            "This diagnostic does not classify per-pixel geometry, DQF, or flux and does not change the frozen station-center gate.",
            "The receipt is a nighttime all-fill observation; it provides no usable DSR flux, model score, or market-edge evidence.",
        ],
        "no_labels_prices_scores_or_probabilities": True,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--receipt", type=Path, default=DEFAULT_RECEIPT)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()
    raw = args.receipt.read_bytes()
    receipt = json.loads(raw)
    result = audit_receipt(receipt, hashlib.sha256(raw).hexdigest())
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        json.dumps(result, sort_keys=True, indent=2) + "\n",
        encoding="utf-8",
    )
    print(
        f"status=pass center_mappings={result['station_center_count']}/8 "
        f"output={args.output}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
