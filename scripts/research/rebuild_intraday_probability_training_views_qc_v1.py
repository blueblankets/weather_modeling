"""Build and independently validate eight views from corrected QC panels."""

from __future__ import annotations

import argparse
import copy
import hashlib
import json
import sys
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.research import build_intraday_probability_training_view_v2 as builder  # noqa: E402
from scripts.research import validate_intraday_probability_training_view_v2 as validator  # noqa: E402


DEFAULT_CONFIG = ROOT / "configs/intraday_probability_training_view_observation_qc_v1.json"


class TrainingViewQcRebuildError(RuntimeError):
    """Raised when an input identity or generated view fails closed."""


def canonical(value: Any) -> bytes:
    return (json.dumps(value, sort_keys=True, separators=(",", ":")) + "\n").encode(
        "ascii"
    )


def digest(path: Path) -> str:
    value = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            value.update(chunk)
    return value.hexdigest()


def resolve(value: str) -> Path:
    path = Path(value)
    return path.resolve() if path.is_absolute() else (ROOT / path).resolve()


def verify_json(contract: dict[str, Any], name: str) -> tuple[Path, dict[str, Any]]:
    path = resolve(str(contract["path"]))
    if not path.is_file() or digest(path) != str(contract["sha256"]):
        raise TrainingViewQcRebuildError(f"{name} SHA-256 mismatch")
    return path, json.loads(path.read_text(encoding="utf-8"))


def derived_training_config(
    base: dict[str, Any],
    panel_contract: dict[str, Any],
    run_config: dict[str, Any],
) -> dict[str, Any]:
    station = str(base["station"])
    derived = copy.deepcopy(base)
    derived["training_view_id"] = f"{base['training_view_id']}_observation_qc_v1"
    derived["panel_input"] = {
        "path": panel_contract["panel_path"],
        "bytes": panel_contract["panel_bytes"],
        "sha256": panel_contract["panel_sha256"],
        "manifest_path": panel_contract["manifest_path"],
        "manifest_sha256": panel_contract["manifest_sha256"],
        "validation_path": panel_contract["validation_path"],
        "validation_sha256": panel_contract["validation_sha256"],
    }
    derived["claim_scope"] = str(run_config["claim_scope"])
    output_name = f"training_view_{station}_2025-09-01_2026-06-29.csv.gz"
    derived["output"] = {
        "path": (
            Path(str(run_config["output_data_root"])) / station / output_name
        ).as_posix(),
        "manifest_path": (
            Path(str(run_config["output_report_root"]))
            / station
            / "TRAINING_VIEW_V1.json"
        ).as_posix(),
    }
    return derived


def run(config: dict[str, Any], stations: set[str] | None = None) -> dict[str, Any]:
    panel_index_path, panel_index = verify_json(
        config["corrected_panel_index"], "corrected panel index"
    )
    if panel_index.get("verdict") != "PASS":
        raise TrainingViewQcRebuildError("corrected panel index is not PASS")
    selected = sorted(config["base_training_configs"])
    if stations is not None:
        unknown = stations - set(selected)
        if unknown:
            raise TrainingViewQcRebuildError(f"unknown stations: {sorted(unknown)}")
        selected = [station for station in selected if station in stations]

    outputs: dict[str, Any] = {}
    for station in selected:
        base_path, base = verify_json(
            config["base_training_configs"][station],
            f"{station} base training config",
        )
        if base.get("station") != station:
            raise TrainingViewQcRebuildError(f"{station} base config station mismatch")
        panel_contract = panel_index["stations"][station]
        if panel_contract.get("validation_verdict") != "PASS":
            raise TrainingViewQcRebuildError(f"{station} corrected panel is not PASS")
        derived = derived_training_config(base, panel_contract, config)
        report_root = resolve(str(Path(derived["output"]["manifest_path"]).parent))
        report_root.mkdir(parents=True, exist_ok=True)
        derived_path = report_root / "TRAINING_VIEW_CONFIG_V1.json"
        derived_path.write_bytes(canonical(derived))
        view_path = resolve(str(derived["output"]["path"]))
        manifest_path = resolve(str(derived["output"]["manifest_path"]))
        manifest = builder.build(derived, view_path)
        manifest_path.write_bytes(canonical(manifest))
        validation = validator.validate(derived, view_path, manifest_path)
        validation_path = report_root / "TRAINING_VIEW_VALIDATION_V1.json"
        validation_path.write_bytes(canonical(validation))
        outputs[station] = {
            "base_training_config_path": base_path.relative_to(ROOT).as_posix(),
            "base_training_config_sha256": digest(base_path),
            "derived_training_config_path": derived_path.relative_to(ROOT).as_posix(),
            "derived_training_config_sha256": digest(derived_path),
            "panel_sha256": panel_contract["panel_sha256"],
            "view_path": view_path.relative_to(ROOT).as_posix(),
            "view_bytes": view_path.stat().st_size,
            "view_sha256": digest(view_path),
            "manifest_path": manifest_path.relative_to(ROOT).as_posix(),
            "manifest_sha256": digest(manifest_path),
            "validation_path": validation_path.relative_to(ROOT).as_posix(),
            "validation_sha256": digest(validation_path),
            "input_decision_groups": validation["input_decision_groups"],
            "retained_decision_groups": validation["retained_decision_groups"],
            "excluded_decision_groups": validation["excluded_decision_groups"],
            "validation_verdict": validation["verdict"],
        }
    return {
        "schema_version": 1,
        "run_id": config["run_id"],
        "verdict": "PASS",
        "station_count": len(outputs),
        "corrected_panel_index_path": panel_index_path.relative_to(ROOT).as_posix(),
        "corrected_panel_index_sha256": digest(panel_index_path),
        "stations": outputs,
        "builder_program_sha256": digest(Path(builder.__file__)),
        "validator_program_sha256": digest(Path(validator.__file__)),
        "program_sha256": digest(Path(__file__)),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument("--station", action="append")
    args = parser.parse_args()
    try:
        config = json.loads(args.config.read_text(encoding="utf-8"))
        result = run(config, set(args.station) if args.station else None)
        output = resolve(str(config["output_index"]))
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_bytes(canonical(result))
    except (
        OSError,
        KeyError,
        ValueError,
        json.JSONDecodeError,
        TrainingViewQcRebuildError,
        builder.TrainingViewError,
        validator.TrainingViewValidationError,
    ) as exc:
        print(f"ERROR: {exc}")
        return 2
    print(json.dumps({"verdict": result["verdict"], "station_count": result["station_count"]}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
