"""Rebuild and independently validate eight panels with frozen causal QC."""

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

from scripts.research import build_intraday_probability_panel_v2 as builder  # noqa: E402
from scripts.research import validate_intraday_probability_panel_v2 as validator  # noqa: E402


DEFAULT_CONFIG = ROOT / "configs/intraday_probability_panel_observation_qc_v1.json"


class PanelQcRebuildError(RuntimeError):
    """Raised when a frozen input or generated panel fails closed."""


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
    if digest(path) != str(contract["sha256"]):
        raise PanelQcRebuildError(f"{name} SHA-256 mismatch")
    return path, json.loads(path.read_text(encoding="utf-8"))


def derived_panel_config(
    base: dict[str, Any], policy: dict[str, Any], run_config: dict[str, Any]
) -> dict[str, Any]:
    station = str(base["station"])
    derived = copy.deepcopy(base)
    derived["schema_version"] = 2
    derived["panel_id"] = f"{base['panel_id']}_observation_qc_v1"
    derived["observation_quality_policy"] = copy.deepcopy(policy)
    derived["claim_scope"] = str(run_config["claim_scope"])
    data_root = Path(str(run_config["output_data_root"])) / station
    report_root = Path(str(run_config["output_report_root"])) / station
    derived["output"] = {
        "panel_path": (
            data_root
            / f"panel_{station}_{base['event_date_start']}_{base['event_date_end']}.csv.gz"
        ).as_posix(),
        "manifest_path": (report_root / "PANEL_BUILD_V1.json").as_posix(),
    }
    return derived


def run(
    config: dict[str, Any],
    stations: set[str] | None = None,
    *,
    resume: bool = False,
) -> dict[str, Any]:
    _, base_index = verify_json(config["base_panel_index"], "base panel index")
    _, policy = verify_json(
        config["observation_quality_policy"], "observation quality policy"
    )
    selected = sorted(base_index["panel_configs"])
    if stations is not None:
        unknown = stations - set(selected)
        if unknown:
            raise PanelQcRebuildError(f"unknown stations: {sorted(unknown)}")
        selected = [station for station in selected if station in stations]
    outputs: dict[str, Any] = {}
    for station in selected:
        base_path, base = verify_json(
            base_index["panel_configs"][station], f"{station} base panel config"
        )
        if base.get("station") != station:
            raise PanelQcRebuildError(f"{station} base panel station mismatch")
        derived = derived_panel_config(base, policy, config)
        report_root = resolve(str(Path(derived["output"]["manifest_path"]).parent))
        report_root.mkdir(parents=True, exist_ok=True)
        derived_path = report_root / "PANEL_CONFIG_V1.json"
        derived_path.write_bytes(canonical(derived))
        panel_path = resolve(derived["output"]["panel_path"])
        manifest_path = resolve(derived["output"]["manifest_path"])
        reused_existing_panel = (
            resume and panel_path.is_file() and manifest_path.is_file()
        )
        if reused_existing_panel:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        else:
            manifest = builder.build_panel(derived, panel_path, manifest_path)
        validation = validator.validate_panel(derived, panel_path, manifest_path)
        validation_path = report_root / "PANEL_VALIDATION_V1.json"
        validation_path.write_bytes(canonical(validation))
        outputs[station] = {
            "base_panel_config_path": base_path.relative_to(ROOT).as_posix(),
            "base_panel_config_sha256": digest(base_path),
            "derived_panel_config_path": derived_path.relative_to(ROOT).as_posix(),
            "derived_panel_config_sha256": digest(derived_path),
            "panel_path": panel_path.relative_to(ROOT).as_posix(),
            "panel_bytes": panel_path.stat().st_size,
            "panel_sha256": digest(panel_path),
            "manifest_path": manifest_path.relative_to(ROOT).as_posix(),
            "manifest_sha256": digest(manifest_path),
            "validation_path": validation_path.relative_to(ROOT).as_posix(),
            "validation_sha256": digest(validation_path),
            "decision_count_with_qc_exclusions": manifest[
                "decisions_with_observation_qc_exclusions"
            ],
            "reused_existing_panel": reused_existing_panel,
            "validation_verdict": validation["verdict"],
        }
    return {
        "schema_version": 1,
        "run_id": config["run_id"],
        "verdict": "PASS",
        "station_count": len(outputs),
        "observation_quality_policy_sha256": config[
            "observation_quality_policy"
        ]["sha256"],
        "stations": outputs,
        "builder_program_sha256": digest(Path(builder.__file__)),
        "validator_program_sha256": digest(Path(validator.__file__)),
        "program_sha256": digest(Path(__file__)),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument("--station", action="append")
    parser.add_argument(
        "--resume",
        action="store_true",
        help="independently revalidate complete existing panels and build only missing ones",
    )
    args = parser.parse_args()
    try:
        config = json.loads(args.config.read_text(encoding="utf-8"))
        result = run(
            config,
            set(args.station) if args.station else None,
            resume=args.resume,
        )
        output = resolve(str(config["output_index"]))
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_bytes(canonical(result))
    except (
        OSError,
        KeyError,
        ValueError,
        json.JSONDecodeError,
        PanelQcRebuildError,
        builder.PanelBuildError,
        validator.PanelValidationError,
    ) as exc:
        print(f"ERROR: {exc}")
        return 2
    print(json.dumps({"verdict": result["verdict"], "station_count": result["station_count"]}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
