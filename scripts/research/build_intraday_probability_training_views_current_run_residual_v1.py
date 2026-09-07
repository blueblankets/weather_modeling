"""Materialize and validate the frozen residual-augmentation training-view package.

This command performs no model fitting and no scoring.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.research import build_intraday_probability_training_view_current_run_residual_v1 as builder
from scripts.research import validate_intraday_probability_training_view_current_run_residual_v1 as validator


DEFAULT_CONFIG = ROOT / "configs/intraday_probability_current_run_residual_augmentation_v1.json"


def canonical(value: object) -> bytes:
    return (json.dumps(value, sort_keys=True, separators=(",", ":")) + "\n").encode("ascii")


def run(config: dict, stations: set[str] | None = None) -> dict:
    builder.verify_experiment_config(config)
    selected = sorted(config["stations"])
    if stations is not None:
        unknown = stations - set(selected)
        if unknown:
            raise builder.ResidualTrainingViewError(f"unknown stations: {sorted(unknown)}")
        selected = [station for station in selected if station in stations]
    outputs = {}
    for station in selected:
        data_root = builder.resolve(config["training_view_output_root"]) / station
        report_root = builder.resolve(config["report_output_root"]) / "training_views" / station
        view = data_root / f"training_view_{station}_2025-09-01_2026-06-29.csv.gz"
        manifest_path = report_root / "TRAINING_VIEW_MANIFEST_V1.json"
        validation_path = report_root / "TRAINING_VIEW_VALIDATION_V1.json"
        manifest = builder.build_station(config, station, view)
        report_root.mkdir(parents=True, exist_ok=True)
        manifest_path.write_bytes(canonical(manifest))
        validation = validator.validate_station(config, station, view, manifest_path)
        validation_path.write_bytes(canonical(validation))
        outputs[station] = {
            "view_path": view.relative_to(ROOT).as_posix(),
            "view_bytes": view.stat().st_size,
            "view_sha256": builder.digest(view),
            "manifest_path": manifest_path.relative_to(ROOT).as_posix(),
            "manifest_sha256": builder.digest(manifest_path),
            "validation_path": validation_path.relative_to(ROOT).as_posix(),
            "validation_sha256": builder.digest(validation_path),
            "validation_verdict": validation["verdict"],
        }
    return {
        "schema_version": 1,
        "package_id": f"{config['experiment_id']}_training_views",
        "verdict": "PASS",
        "model_fitting_performed": False,
        "model_scoring_performed": False,
        "stations": outputs,
        "builder_program_sha256": builder.digest(Path(builder.__file__)),
        "validator_program_sha256": builder.digest(Path(validator.__file__)),
        "program_sha256": builder.digest(Path(__file__)),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument("--station", action="append")
    args = parser.parse_args()
    try:
        config = json.loads(args.config.read_text(encoding="utf-8"))
        result = run(config, set(args.station) if args.station else None)
        output = builder.resolve(config["report_output_root"]) / "TRAINING_VIEW_PACKAGE_INDEX_V1.json"
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_bytes(canonical(result))
    except (OSError, KeyError, ValueError, json.JSONDecodeError, builder.ResidualTrainingViewError, validator.ResidualTrainingViewValidationError) as exc:
        print(f"ERROR: {exc}")
        return 2
    print(json.dumps({"verdict": result["verdict"], "station_count": len(result["stations"])}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
