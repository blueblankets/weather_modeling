from __future__ import annotations

import argparse
import csv
import hashlib
import json
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

import netCDF4
import numpy as np
from pyproj import CRS, Transformer

EXP = "goes19_east_lstc_coverage_v1"
STATIONS = ("KDEN", "KLAX", "KPHX")
CSV_REL = Path("data/local") / EXP / "goes19_lstc_coverage.csv"
DATA_REL = Path("data/local") / EXP
STATION_REL = Path("configs/geographic_rich_native_transfer_v1.json")
EXPECTED_MEANINGS = (
    "high_quality_retrieval_qf medium_quality_retrieval_qf "
    "low_quality_retrieval_qf no_retrieval_qf"
)


def frozen_quality_passes(raw: int, dqf: int, fill: int, low: int, high: int) -> bool:
    return raw != fill and low <= raw <= high and dqf == 0
def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def audit(owner_root: Path) -> dict[str, Any]:
    owner_root = owner_root.resolve()
    csv_path = owner_root / CSV_REL
    station_path = owner_root / STATION_REL
    with csv_path.open(newline="", encoding="utf-8") as stream:
        all_rows = list(csv.DictReader(stream))

    rows_by_station: dict[str, list[dict[str, str]]] = {
        station: [row for row in all_rows if row["station"] == station]
        for station in STATIONS
    }
    summary = {}
    samples = []
    rows_by_key: dict[str, list[dict[str, str]]] = defaultdict(list)

    for station, rows in rows_by_station.items():
        dqf_hist = Counter(row["dqf"] for row in rows if row["dqf"])
        summary[station] = {
            "fixed_rows": len(rows),
            "selected_scan_rows": sum(bool(row["selected_object_key"]) for row in rows),
            "no_selected_scan_rows": sum(not row["selected_object_key"] for row in rows),
            "coverage_csv_DQF_histogram": dict(sorted(dqf_hist.items(), key=lambda pair: int(pair[0]))),
            "coverage_csv_DQF_0_rows": int(dqf_hist.get("0", 0)),
            "coverage_csv_feature_valid_rows": sum(row["feature_valid"] == "1" for row in rows),
        }
        for value in ("1", "2", "3"):
            representative = next((row for row in rows if row["dqf"] == value), None)
            if representative is None:
                raise RuntimeError(f"No {station} row with DQF={value} to cross-check")
            samples.append(representative)
        for row in rows:
            if row["selected_object_key"]:
                rows_by_key[row["selected_object_key"]].append(row)

    config = json.loads(station_path.read_text(encoding="utf-8"))["stations"]
    data_root = owner_root / DATA_REL
    metadata_seen = set()
    sample_results = []
    verified_bytes = 0

    # Independently reopen one real pixel for every station and each nonzero
    # quality category appearing in the coverage output (nine source checks).
    for row in samples:
        key = row["selected_object_key"]
        path = data_root.joinpath(*key.split("/"))
        if not path.is_file():
            raise RuntimeError(f"Missing representative source object: {key}")
        if sha256(path) != row["selected_object_sha256"]:
            raise RuntimeError(f"Representative object SHA-256 mismatch: {key}")
        verified_bytes += path.stat().st_size

        station = row["station"]
        with netCDF4.Dataset(path) as ds:
            platform = str(getattr(ds, "platform_ID", ""))
            product = str(getattr(ds, "dataset_name", ""))
            if "G19" not in platform.upper() and "GOES-19" not in platform.upper():
                raise RuntimeError(f"Unexpected platform {platform!r}")
            if "LST" not in product.upper():
                raise RuntimeError(f"Unexpected product {product!r}")

            projection = ds["goes_imager_projection"]
            crs_attrs = {name: projection.getncattr(name) for name in projection.ncattrs()}
            crs = CRS.from_cf(crs_attrs)
            transformer = Transformer.from_crs("EPSG:4326", crs, always_xy=True)
            height = float(projection.perspective_point_height)
            xs = np.asarray(ds["x"][:], dtype=float) * height
            ys = np.asarray(ds["y"][:], dtype=float) * height
            coords = config[station]
            tx, ty = transformer.transform(float(coords["lon"]), float(coords["lat"]))
            ix = int(np.argmin(np.abs(xs - tx)))
            iy = int(np.argmin(np.abs(ys - ty)))
            stored_pixel = (int(row["pixel_x_index"]), int(row["pixel_y_index"]))
            if (ix, iy) != stored_pixel:
                raise RuntimeError(
                    f"Independent projection mismatch for {station}/{key}: "
                    f"calculated {(ix, iy)}, CSV has {stored_pixel}"
                )

            lst, dqf, pqi = ds["LST"], ds["DQF"], ds["PQI"]
            for variable in (lst, dqf, pqi):
                variable.set_auto_maskandscale(False)
            flag_values = [int(value) for value in np.asarray(dqf.getncattr("flag_values")).tolist()]
            flag_masks = [int(value) for value in np.asarray(dqf.getncattr("flag_masks")).tolist()]
            meanings = str(dqf.getncattr("flag_meanings"))
            valid_range = [int(value) for value in np.asarray(dqf.getncattr("valid_range")).tolist()]
            metadata_seen.add((tuple(flag_values), tuple(flag_masks), meanings, tuple(valid_range)))
            raw = int(lst[iy, ix])
            quality = int(dqf[iy, ix])
            pqi_value = int(pqi[iy, ix])
            low, high = (int(value) for value in lst.getncattr("valid_range"))
            fill = int(lst.getncattr("_FillValue"))
            valid = frozen_quality_passes(raw, quality, fill, low, high)
            if raw != int(row["lst_raw"]):
                raise RuntimeError(f"Raw LST mismatch for {station}/{key}")
            if quality != int(row["dqf"]) or pqi_value != int(row["pqi"]):
                raise RuntimeError(f"Raw quality mismatch for {station}/{key}")
            if valid != (row["feature_valid"] == "1"):
                raise RuntimeError(f"Frozen range/DQF predicate mismatch for {station}/{key}")

            sample_results.append({
                "station": station,
                "event_local_date": row["event_local_date"],
                "decision_time_utc": row["decision_time_utc"],
                "DQF": quality,
                "PQI": pqi_value,
                "LST_raw": raw,
                "source_key": key,
                "source_sha256": row["selected_object_sha256"],
                "source_bytes": path.stat().st_size,
                "recomputed_pixel_xy": [ix, iy],
                "csv_pixel_xy": list(stored_pixel),
                "raw_values_match_coverage_csv": True,
                "frozen_DQF_and_range_predicate_matches": True,
            })

    if metadata_seen != {
        ((0, 1, 2, 3), (3, 3, 3, 3), EXPECTED_MEANINGS, (0, 3))
    }:
        raise RuntimeError(f"Unexpected/inconsistent DQF metadata: {metadata_seen}")
    if any(item["coverage_csv_DQF_0_rows"] for item in summary.values()):
        raise RuntimeError("Coverage CSV contains a DQF=0 row in the requested stations")

    return {
        "audit_id": "goes19_lstc_dqf_audit_v1",
        "source_experiment_id": EXP,
        "stations": summary,
        "coverage_csv_sha256": sha256(csv_path),
        "station_config_sha256": sha256(station_path),
        "coverage_csv_selected_objects_for_three_stations": len(rows_by_key),
        "representative_source_objects_rehashed": len(samples),
        "representative_source_bytes_rehashed": verified_bytes,
        "DQF_metadata": {
            "dtype": "uint16",
            "flag_values": [0, 1, 2, 3],
            "flag_masks": [3, 3, 3, 3],
            "flag_meanings": EXPECTED_MEANINGS,
            "valid_range": [0, 3],
            "consistent_across_all_nine_samples": True,
        },
        "representative_raw_source_checks": sample_results,
        "verdict": (
            "NO_PIXEL_OR_DQF_PARSING_DEFECT_FOUND_IN_THE_CHECKED_EVIDENCE; "
            "the frozen DQF=0 gate correctly selects high-quality retrievals. "
            "The coverage CSV has zero DQF=0 pixels at the three stations."
        ),
        "limits": [
            "The entire coverage CSV histogram is checked, but raw NetCDF values are independently re-read for nine representative rows, not every selected row.",
            "No feature gate was changed, no model was fit or scored, and no label or market data was accessed.",
            "Current S3 LastModified is not historical first-receipt proof.",
        ],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--owner-worktree", type=Path, required=True)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    result = audit(args.owner_worktree)
    rendered = json.dumps(result, indent=2, sort_keys=True) + "\n"
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(rendered, encoding="utf-8")
    print(rendered, end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

