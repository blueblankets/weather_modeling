#!/usr/bin/env python3
"""Run the accepted bounded intraday components as one fail-closed pipeline.

This is an integration runner, not a strategy evaluator. It intentionally
preserves Component 3's statistical NO-GO and never places orders.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CONFIG = ROOT / "configs/intraday_probability_end_to_end_v1.json"
DEFAULT_RUN_DIR = (
    ROOT / "data/processed/intraday_probability_end_to_end_v1/bounded_klax_final_v1"
)
DEFAULT_OUTPUT_DIR = ROOT / "reports/research/intraday_probability_end_to_end_v1"


class IntegrationFailure(RuntimeError):
    pass


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def load_json(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise IntegrationFailure(f"cannot read JSON {path}: {exc}") from exc
    if not isinstance(value, dict):
        raise IntegrationFailure(f"JSON object required: {path}")
    return value


def write_json(path: Path, value: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def semantic_json_hash(path: Path, volatile_fields: list[str]) -> str:
    value = load_json(path)
    for field in volatile_fields:
        value.pop(field, None)
    encoded = json.dumps(value, sort_keys=True, separators=(",", ":")).encode()
    return hashlib.sha256(encoded).hexdigest()


def rel(path: Path) -> str:
    try:
        return path.resolve().relative_to(ROOT).as_posix()
    except ValueError:
        return path.resolve().as_posix()


def require_empty_directory(path: Path) -> None:
    if path.exists() and any(path.iterdir()):
        raise IntegrationFailure(
            f"run directory must be absent or empty; refusing to overwrite {path}"
        )
    path.mkdir(parents=True, exist_ok=True)


def verify_pins(config: dict[str, Any]) -> dict[str, str]:
    observed: dict[str, str] = {}
    suffixes = ("_sha256",)
    for component_name, component in config["components"].items():
        for key, expected in component.items():
            if not key.endswith(suffixes) or key.startswith("canonical_"):
                continue
            path_key = key.removesuffix("_sha256")
            raw_path = component.get(path_key)
            if not isinstance(raw_path, str):
                continue
            path = ROOT / raw_path
            if not path.is_file():
                raise IntegrationFailure(f"missing pinned file: {raw_path}")
            actual = sha256(path)
            observed[f"{component_name}.{path_key}"] = actual
            if actual != expected:
                raise IntegrationFailure(
                    f"pinned hash mismatch for {raw_path}: {actual} != {expected}"
                )
    return observed


def normalized_output(text: str, run_dir: Path) -> str:
    replacements = (
        (str(run_dir.resolve()), "{RUN_DIR}"),
        (str(ROOT.resolve()), "{ROOT}"),
        (str(run_dir.resolve()).replace("\\", "/"), "{RUN_DIR}"),
        (str(ROOT.resolve()).replace("\\", "/"), "{ROOT}"),
    )
    for source, target in replacements:
        text = text.replace(source, target)
    return text


def run_command(
    stage: str,
    command: list[str],
    run_dir: Path,
    command_dir: Path,
) -> dict[str, Any]:
    completed = subprocess.run(
        command,
        cwd=ROOT,
        text=True,
        encoding="utf-8",
        errors="replace",
        capture_output=True,
        check=False,
    )
    stdout = normalized_output(completed.stdout, run_dir)
    stderr = normalized_output(completed.stderr, run_dir)
    record = {
        "stage": stage,
        "argv": [normalized_output(item, run_dir) for item in command],
        "returncode": completed.returncode,
        "stdout": stdout,
        "stderr": stderr,
    }
    write_json(command_dir / f"{stage}.json", record)
    if completed.returncode != 0:
        raise IntegrationFailure(
            f"{stage} failed with exit {completed.returncode}: {stderr or stdout}"
        )
    return {
        "stage": stage,
        "returncode": 0,
        "log": rel(command_dir / f"{stage}.json"),
        "stdout_sha256": hashlib.sha256(stdout.encode()).hexdigest(),
        "stderr_sha256": hashlib.sha256(stderr.encode()).hexdigest(),
    }


def artifact_hashes(directory: Path, names: list[str]) -> dict[str, str]:
    result: dict[str, str] = {}
    for name in names:
        path = directory / name
        if not path.is_file():
            raise IntegrationFailure(f"missing expected artifact: {path}")
        result[name] = sha256(path)
    return result


def require_equal_hashes(
    label: str, actual: dict[str, str], expected: dict[str, str]
) -> None:
    if actual != expected:
        raise IntegrationFailure(
            f"{label} hash mismatch: actual={actual!r} expected={expected!r}"
        )


def read_csv_rows(path: Path) -> list[dict[str, str]]:
    with path.open("r", encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def build_manifest(
    config_path: Path,
    config: dict[str, Any],
    run_dir: Path,
    pin_hashes: dict[str, str],
    commands: list[dict[str, Any]],
) -> dict[str, Any]:
    c1_dir = run_dir / "component_1_source_adapter"
    c2_dir = run_dir / "component_2_causal_panel"
    c3_dir = run_dir / "component_3_probability_model"
    c4_dir = run_dir / "component_4_market_evaluator"
    expected = config["expected"]
    components = config["components"]

    c1_validation = load_json(c1_dir / "validation_result_v5.json")
    c2_validation = load_json(c2_dir / "validation_result_v1.json")
    c3_validation = load_json(c3_dir / "validation_result_v1.json")
    c3_verdict = load_json(c3_dir / "verdict.json")
    c3_manifest = load_json(c3_dir / "model_manifest.json")
    c4_acceptance = load_json(c4_dir / "validator_acceptance_lock.json")

    source_names = list(components["source_adapter"]["canonical_outputs"])
    source_hashes = artifact_hashes(c1_dir, source_names)
    source_canonical = artifact_hashes(
        ROOT / components["source_adapter"]["canonical_output_dir"], source_names
    )
    require_equal_hashes(
        "Component 1 staged outputs", source_hashes,
        components["source_adapter"]["canonical_outputs"],
    )
    require_equal_hashes("Component 1 handoff equivalence", source_hashes, source_canonical)
    staged_source_manifest = c1_dir / "source_manifest.json"
    canonical_source_manifest = ROOT / components["source_adapter"][
        "canonical_source_manifest"
    ]
    volatile_fields = components["source_adapter"]["source_manifest_volatile_fields"]
    staged_manifest_semantic_hash = semantic_json_hash(
        staged_source_manifest, volatile_fields
    )
    canonical_manifest_semantic_hash = semantic_json_hash(
        canonical_source_manifest, volatile_fields
    )
    if staged_manifest_semantic_hash != canonical_manifest_semantic_hash:
        raise IntegrationFailure("Component 1 source manifest semantics differ")

    panel_names = list(components["causal_panel"]["canonical_outputs"])
    panel_hashes = artifact_hashes(c2_dir, panel_names)
    require_equal_hashes(
        "Component 2 staged outputs", panel_hashes,
        components["causal_panel"]["canonical_outputs"],
    )
    staged_panel_manifest = c2_dir / "panel_manifest.json"
    canonical_panel_manifest = ROOT / components["causal_panel"][
        "canonical_panel_manifest"
    ]
    panel_volatile_fields = components["causal_panel"][
        "panel_manifest_volatile_fields"
    ]
    staged_panel_manifest_semantic_hash = semantic_json_hash(
        staged_panel_manifest, panel_volatile_fields
    )
    canonical_panel_manifest_semantic_hash = semantic_json_hash(
        canonical_panel_manifest, panel_volatile_fields
    )
    if staged_panel_manifest_semantic_hash != canonical_panel_manifest_semantic_hash:
        raise IntegrationFailure("Component 2 panel manifest semantics differ")

    prediction_path = c3_dir / "walk_forward_predictions.csv"
    verdict_path = c3_dir / "verdict.json"
    model_manifest_path = c3_dir / "model_manifest.json"
    prediction_hash = sha256(prediction_path)
    verdict_hash = sha256(verdict_path)
    if prediction_hash != components["probability_model"]["canonical_predictions_sha256"]:
        raise IntegrationFailure("Component 3 predictions differ from the accepted bytes")
    if verdict_hash != components["probability_model"]["canonical_verdict_sha256"]:
        raise IntegrationFailure("Component 3 verdict differs from the accepted NO-GO bytes")
    if c3_manifest.get("sha256_bindings", {}).get("predictions_csv") != prediction_hash:
        raise IntegrationFailure("Component 3 manifest does not bind its predictions")
    if c3_manifest.get("sha256_bindings", {}).get("verdict_json") != verdict_hash:
        raise IntegrationFailure("Component 3 manifest does not bind its verdict")

    predictions = read_csv_rows(prediction_path)
    candidates_path = c4_dir / "candidate_table_canonical.csv"
    candidates = read_csv_rows(candidates_path)
    selected = sum(not row.get("quote_exclusion_code") for row in candidates)
    exclusions = len(candidates) - selected
    if any(row.get("trade_action") != expected["trade_action"] for row in candidates):
        raise IntegrationFailure("Component 4 emitted a trading action")
    if any(
        row.get("model_verdict_no_go_preserved", "").lower() != "true"
        for row in candidates
    ):
        raise IntegrationFailure("Component 4 failed to preserve the model NO-GO")
    if any(row.get("prediction_source_sha256") != prediction_hash for row in candidates):
        raise IntegrationFailure("Component 4 candidate prediction lineage mismatch")

    observed_counts = {
        "source_forecast_rows": c1_validation.get("forecast_rows_actual"),
        "source_observation_rows": c1_validation.get("observation_rows"),
        "source_label_rows": c1_validation.get("label_rows"),
        "panel_rows": c2_validation.get("row_count"),
        "model_test_predictions": len(predictions),
        "candidate_rows": len(candidates),
        "selected_quotes": selected,
        "quote_exclusions": exclusions,
    }
    for key, actual in observed_counts.items():
        if actual != expected[key]:
            raise IntegrationFailure(
                f"count mismatch {key}: {actual} != {expected[key]}"
            )
    if c1_validation.get("status") != "PASS":
        raise IntegrationFailure("Component 1 validator did not PASS")
    if c2_validation.get("status") != "PASS":
        raise IntegrationFailure("Component 2 validator did not PASS")
    if c3_validation.get("status") != "PASS":
        raise IntegrationFailure("Component 3 validator did not PASS")
    if c3_verdict.get("verdict") != expected["model_verdict"]:
        raise IntegrationFailure("Component 3 statistical NO-GO was not preserved")
    if c4_acceptance.get("verdict") != "PASS":
        raise IntegrationFailure("Component 4 validator did not PASS")

    output_files = {
        "component_1": {
            **source_hashes,
            "source_manifest.json": sha256(staged_source_manifest),
            "validation_result_v5.json": sha256(c1_dir / "validation_result_v5.json"),
        },
        "component_2": {
            **panel_hashes,
            "panel_manifest.json": sha256(staged_panel_manifest),
            "validation_result_v1.json": sha256(c2_dir / "validation_result_v1.json"),
        },
        "component_3": artifact_hashes(
            c3_dir,
            [
                "walk_forward_predictions.csv", "fold_manifests.json",
                "metrics_by_event_date.json", "model_manifest.json",
                "verdict.json", "validation_result_v1.json", "validator_lock_v1.json",
            ],
        ),
        "component_4": artifact_hashes(
            c4_dir,
            [
                "candidate_table_canonical.csv", "transfer_manifest_canonical.json",
                "canonical_key_manifest.json", "validator_acceptance_lock.json",
            ],
        ),
    }
    return {
        "schema_version": 1,
        "integration_id": config["integration_id"],
        "scope": config["scope"],
        "verdict": config["verdict"],
        "trading_conclusion": "NO_TRADING_CONCLUSION_MODEL_STATISTICAL_NO_GO",
        "model_verdict": c3_verdict["verdict"],
        "trade_action": expected["trade_action"],
        "run_dir": rel(run_dir),
        "config_path": rel(config_path),
        "config_sha256": sha256(config_path),
        "runner_path": rel(Path(__file__)),
        "runner_sha256": sha256(Path(__file__)),
        "pinned_program_and_contract_hashes": pin_hashes,
        "commands": commands,
        "observed_counts": observed_counts,
        "component_status": {
            "source_adapter": c1_validation["status"],
            "causal_panel": c2_validation["status"],
            "probability_model_software": c3_validation["status"],
            "probability_model_statistics": c3_verdict["verdict"],
            "market_evaluator": c4_acceptance["verdict"],
        },
        "handoffs": {
            "source_to_panel": {
                "mode": "byte_identical_equivalence_to_path_locked_accepted_input",
                "passed": source_hashes == source_canonical,
                "hashes": source_hashes,
                "source_manifest_semantic_sha256": staged_manifest_semantic_hash,
                "canonical_source_manifest_semantic_sha256": canonical_manifest_semantic_hash,
                "ignored_volatile_fields": volatile_fields,
            },
            "panel_to_model": {
                "mode": "staged_panel_bytes_match_model_pinned_panel",
                "passed": panel_hashes[
                    "panel_KLAX_2026-06-15_2026-06-19.csv"
                ] == components["causal_panel"]["canonical_outputs"][
                    "panel_KLAX_2026-06-15_2026-06-19.csv"
                ],
                "panel_sha256": panel_hashes[
                    "panel_KLAX_2026-06-15_2026-06-19.csv"
                ],
                "panel_manifest_semantic_sha256": staged_panel_manifest_semantic_hash,
                "canonical_panel_manifest_semantic_sha256": canonical_panel_manifest_semantic_hash,
                "ignored_volatile_fields": panel_volatile_fields,
            },
            "model_to_market": {
                "mode": "exact_predictions_and_verdict_manifest_bindings",
                "passed": True,
                "predictions_sha256": prediction_hash,
                "model_manifest_sha256": sha256(model_manifest_path),
                "verdict_sha256": verdict_hash,
            },
            "market_to_integration": {
                "mode": "independently_validated_no_trade_candidate_table",
                "passed": True,
                "candidate_sha256": sha256(candidates_path),
                "transfer_manifest_sha256": sha256(
                    c4_dir / "transfer_manifest_canonical.json"
                ),
            },
        },
        "output_files": output_files,
        "guardrails": {
            "no_live_orders": True,
            "no_pnl_computation": True,
            "no_profitability_claim": True,
            "component_3_no_go_preserved": True,
            "all_candidate_rows_no_trade": True,
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument("--run-dir", type=Path, default=DEFAULT_RUN_DIR)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    args = parser.parse_args()

    config_path = args.config.resolve()
    run_dir = args.run_dir.resolve()
    output_dir = args.output_dir.resolve()
    try:
        config = load_json(config_path)
        require_empty_directory(run_dir)
        output_dir.mkdir(parents=True, exist_ok=True)
        command_dir = run_dir / "command_logs"
        command_dir.mkdir(parents=True, exist_ok=True)
        pin_hashes = verify_pins(config)
        components = config["components"]
        python = str(Path(sys.executable).resolve())
        commands: list[dict[str, Any]] = []

        c1 = run_dir / "component_1_source_adapter"
        c2 = run_dir / "component_2_causal_panel"
        c3 = run_dir / "component_3_probability_model"
        c4 = run_dir / "component_4_market_evaluator"
        canonical_source = ROOT / components["source_adapter"]["canonical_output_dir"]
        panel_name = "panel_KLAX_2026-06-15_2026-06-19.csv"

        commands.append(run_command("01_source_build", [
            python, str(ROOT / components["source_adapter"]["builder"]),
            "--config", str(ROOT / components["source_adapter"]["builder_config"]),
            "--raw-cache-dir", str(ROOT / components["source_adapter"]["raw_dir"]),
            "--output-dir", str(c1),
        ], run_dir, command_dir))
        commands.append(run_command("02_source_validate", [
            python, str(ROOT / components["source_adapter"]["validator"]),
            "--acceptance-config", str(ROOT / components["source_adapter"]["acceptance_config"]),
            "--lock", str(ROOT / components["source_adapter"]["validator_lock"]),
            "--raw-dir", str(ROOT / components["source_adapter"]["raw_dir"]),
            "--output-dir", str(c1),
            "--result-out", str(c1 / "validation_result_v5.json"),
        ], run_dir, command_dir))

        # Component 2 deliberately path-locks its accepted source directory. The
        # manifest proves the staged Component 1 output is byte-identical before
        # invoking Component 2 with that locked path.
        staged_source = artifact_hashes(
            c1, list(components["source_adapter"]["canonical_outputs"])
        )
        canonical_source_hashes = artifact_hashes(
            canonical_source, list(components["source_adapter"]["canonical_outputs"])
        )
        require_equal_hashes("source-to-panel handoff", staged_source, canonical_source_hashes)

        commands.append(run_command("03_panel_build", [
            python, str(ROOT / components["causal_panel"]["builder"]),
            "--config", str(ROOT / components["causal_panel"]["config"]),
            "--source-dir", str(canonical_source),
            "--output-dir", str(c2),
        ], run_dir, command_dir))
        commands.append(run_command("04_panel_validate", [
            python, str(ROOT / components["causal_panel"]["validator"]),
            "--config", str(ROOT / components["causal_panel"]["config"]),
            "--accepted-dir", str(canonical_source),
            "--output-dir", str(c2),
            "--result-out", str(c2 / "validation_result_v1.json"),
        ], run_dir, command_dir))

        commands.append(run_command("05_model_train", [
            python, str(ROOT / components["probability_model"]["trainer"]),
            "--config", str(ROOT / components["probability_model"]["config"]),
            "--panel", str(c2 / panel_name),
            "--output-dir", str(c3),
        ], run_dir, command_dir))
        shutil.copyfile(
            ROOT / components["probability_model"]["validator_lock"],
            c3 / "validator_lock_v1.json",
        )
        if sha256(c3 / "validator_lock_v1.json") != components[
            "probability_model"
        ]["validator_lock_sha256"]:
            raise IntegrationFailure("staged Component 3 validator lock mismatch")
        commands.append(run_command("06_model_validate", [
            python, str(ROOT / components["probability_model"]["validator"]),
            "--config", str(ROOT / components["probability_model"]["config"]),
            "--panel", str(c2 / panel_name),
            "--output-dir", str(c3),
        ], run_dir, command_dir))

        commands.append(run_command("07_market_evaluate", [
            python, str(ROOT / components["market_evaluator"]["evaluator"]),
            "--config", str(ROOT / components["market_evaluator"]["config"]),
            "--predictions", str(c3 / "walk_forward_predictions.csv"),
            "--model-manifest", str(c3 / "model_manifest.json"),
            "--model-verdict", str(c3 / "verdict.json"),
            "--collection", str(ROOT / components["market_evaluator"]["collection"]),
            "--output-dir", str(c4),
        ], run_dir, command_dir))
        commands.append(run_command("08_market_validate", [
            python, str(ROOT / components["market_evaluator"]["validator"]),
            "--config", str(ROOT / components["market_evaluator"]["config"]),
            "--predictions", str(c3 / "walk_forward_predictions.csv"),
            "--model-manifest", str(c3 / "model_manifest.json"),
            "--model-verdict", str(c3 / "verdict.json"),
            "--collection", str(ROOT / components["market_evaluator"]["collection"]),
            "--candidates", str(c4 / "candidate_table_canonical.csv"),
            "--transfer-manifest", str(c4 / "transfer_manifest_canonical.json"),
            "--output", str(c4 / "validator_acceptance_lock.json"),
        ], run_dir, command_dir))

        manifest = build_manifest(
            config_path, config, run_dir, pin_hashes, commands
        )
        manifest_path = output_dir / "integration_manifest_v1.json"
        write_json(manifest_path, manifest)
        print(json.dumps({
            "status": "PASS",
            "verdict": manifest["verdict"],
            "model_verdict": manifest["model_verdict"],
            "candidate_rows": manifest["observed_counts"]["candidate_rows"],
            "trade_action": manifest["trade_action"],
            "manifest": rel(manifest_path),
        }, indent=2))
        return 0
    except IntegrationFailure as exc:
        print(json.dumps({"status": "FAIL", "error": str(exc)}, indent=2), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
