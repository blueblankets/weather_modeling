#!/usr/bin/env python3
"""Independently validate the bounded Component 1-5 integration artifacts."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CONFIG = ROOT / "configs/intraday_probability_end_to_end_v1.json"
DEFAULT_MANIFEST = (
    ROOT / "reports/research/intraday_probability_end_to_end_v1/integration_manifest_v1.json"
)
DEFAULT_LOCK = (
    ROOT / "reports/research/intraday_probability_end_to_end_v1/validator_lock_v1.json"
)
DEFAULT_RESULT = (
    ROOT / "reports/research/intraday_probability_end_to_end_v1/validation_result_v1.json"
)


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def read_json(path: Path, errors: list[str], label: str) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        errors.append(f"{label} unreadable: {exc}")
        return {}
    if not isinstance(value, dict):
        errors.append(f"{label} must be a JSON object")
        return {}
    return value


def read_csv(path: Path, errors: list[str], label: str) -> list[dict[str, str]]:
    try:
        with path.open("r", encoding="utf-8", newline="") as handle:
            return list(csv.DictReader(handle))
    except OSError as exc:
        errors.append(f"{label} unreadable: {exc}")
        return []


def semantic_json_hash(
    path: Path, volatile_fields: list[str], errors: list[str], label: str
) -> str:
    value = read_json(path, errors, label)
    for field in volatile_fields:
        value.pop(field, None)
    encoded = json.dumps(value, sort_keys=True, separators=(",", ":")).encode()
    return hashlib.sha256(encoded).hexdigest()


def resolve_recorded(path_text: str) -> Path:
    path = Path(path_text)
    return path if path.is_absolute() else ROOT / path


def check_hash(path: Path, expected: Any, label: str, errors: list[str]) -> None:
    if not path.is_file():
        errors.append(f"{label} missing: {path}")
        return
    actual = sha256(path)
    if actual != expected:
        errors.append(f"{label} hash mismatch: {actual} != {expected}")


def validate_lock(
    lock_path: Path, config_path: Path, errors: list[str]
) -> dict[str, Any]:
    lock = read_json(lock_path, errors, "Component 5 validator lock")
    targets = {
        "validator_program_sha256": Path(__file__).resolve(),
        "validator_config_sha256": config_path.resolve(),
        "validator_test_sha256": ROOT / "tests/test_intraday_probability_end_to_end_v1.py",
        "runner_program_sha256": ROOT / "scripts/research/run_intraday_probability_end_to_end_v1.py",
    }
    for key, path in targets.items():
        check_hash(path, lock.get(key), f"lock {key}", errors)
    if lock.get("integration_id") != "intraday_probability_end_to_end_v1":
        errors.append("validator lock integration_id mismatch")
    return lock


def validate_pinned_dependencies(
    config: dict[str, Any], errors: list[str]
) -> None:
    for component_name, component in config.get("components", {}).items():
        for key, expected in component.items():
            if not key.endswith("_sha256") or key.startswith("canonical_"):
                continue
            path_value = component.get(key.removesuffix("_sha256"))
            if not isinstance(path_value, str):
                continue
            check_hash(
                ROOT / path_value,
                expected,
                f"pinned dependency {component_name}.{path_value}",
                errors,
            )


def validate_command_logs(
    manifest: dict[str, Any], run_dir: Path, errors: list[str]
) -> None:
    expected_stages = [
        "01_source_build", "02_source_validate", "03_panel_build",
        "04_panel_validate", "05_model_train", "06_model_validate",
        "07_market_evaluate", "08_market_validate",
    ]
    commands = manifest.get("commands")
    if not isinstance(commands, list):
        errors.append("commands must be a list")
        return
    if [item.get("stage") for item in commands] != expected_stages:
        errors.append("command stage sequence mismatch")
    for item in commands:
        if item.get("returncode") != 0:
            errors.append(f"nonzero command return: {item.get('stage')}")
        log_path = resolve_recorded(str(item.get("log", "")))
        try:
            log_path.resolve().relative_to(run_dir.resolve())
        except ValueError:
            errors.append(f"command log outside run directory: {item.get('stage')}")
        log = read_json(log_path, errors, f"command log {item.get('stage')}")
        if log.get("stage") != item.get("stage") or log.get("returncode") != 0:
            errors.append(f"command log mismatch: {item.get('stage')}")
        stdout = str(log.get("stdout", ""))
        stderr = str(log.get("stderr", ""))
        if hashlib.sha256(stdout.encode()).hexdigest() != item.get("stdout_sha256"):
            errors.append(f"stdout binding mismatch: {item.get('stage')}")
        if hashlib.sha256(stderr.encode()).hexdigest() != item.get("stderr_sha256"):
            errors.append(f"stderr binding mismatch: {item.get('stage')}")
        argv = log.get("argv", [])
        if any(str(run_dir.resolve()) in str(arg) for arg in argv):
            errors.append(f"command log was not path-normalized: {item.get('stage')}")


def validate_output_hashes(
    manifest: dict[str, Any], run_dir: Path, errors: list[str]
) -> None:
    directories = {
        "component_1": run_dir / "component_1_source_adapter",
        "component_2": run_dir / "component_2_causal_panel",
        "component_3": run_dir / "component_3_probability_model",
        "component_4": run_dir / "component_4_market_evaluator",
    }
    outputs = manifest.get("output_files", {})
    for component, directory in directories.items():
        records = outputs.get(component)
        if not isinstance(records, dict) or not records:
            errors.append(f"output hash records missing: {component}")
            continue
        for name, expected in records.items():
            if Path(name).name != name:
                errors.append(f"unsafe output artifact name: {component}/{name}")
                continue
            check_hash(directory / name, expected, f"{component}/{name}", errors)


def validate_handoffs(
    config: dict[str, Any], manifest: dict[str, Any], run_dir: Path,
    errors: list[str],
) -> None:
    handoffs = manifest.get("handoffs", {})
    if set(handoffs) != {
        "source_to_panel", "panel_to_model", "model_to_market",
        "market_to_integration",
    }:
        errors.append("handoff set mismatch")
    if any(not value.get("passed") for value in handoffs.values() if isinstance(value, dict)):
        errors.append("one or more handoffs are not marked passed")

    c1 = run_dir / "component_1_source_adapter"
    c2 = run_dir / "component_2_causal_panel"
    c3 = run_dir / "component_3_probability_model"
    c4 = run_dir / "component_4_market_evaluator"
    source = config["components"]["source_adapter"]
    for name, expected in source["canonical_outputs"].items():
        staged = c1 / name
        canonical = ROOT / source["canonical_output_dir"] / name
        check_hash(staged, expected, f"staged Component 1 {name}", errors)
        if staged.is_file() and canonical.is_file() and sha256(staged) != sha256(canonical):
            errors.append(f"source-to-panel byte equivalence failed: {name}")
    volatile_fields = source["source_manifest_volatile_fields"]
    staged_manifest_hash = semantic_json_hash(
        c1 / "source_manifest.json", volatile_fields, errors,
        "staged source manifest",
    )
    canonical_manifest_hash = semantic_json_hash(
        ROOT / source["canonical_source_manifest"], volatile_fields, errors,
        "canonical source manifest",
    )
    if staged_manifest_hash != canonical_manifest_hash:
        errors.append("source manifest semantic equivalence failed")
    source_handoff = handoffs.get("source_to_panel", {})
    if source_handoff.get("source_manifest_semantic_sha256") != staged_manifest_hash:
        errors.append("staged source manifest semantic binding mismatch")
    if source_handoff.get("canonical_source_manifest_semantic_sha256") != canonical_manifest_hash:
        errors.append("canonical source manifest semantic binding mismatch")

    panel_path = c2 / "panel_KLAX_2026-06-15_2026-06-19.csv"
    panel_expected = config["components"]["causal_panel"]["canonical_outputs"][
        panel_path.name
    ]
    check_hash(panel_path, panel_expected, "panel-to-model panel", errors)
    panel_component = config["components"]["causal_panel"]
    panel_volatile_fields = panel_component["panel_manifest_volatile_fields"]
    staged_panel_manifest_hash = semantic_json_hash(
        c2 / "panel_manifest.json", panel_volatile_fields, errors,
        "staged panel manifest",
    )
    canonical_panel_manifest_hash = semantic_json_hash(
        ROOT / panel_component["canonical_panel_manifest"],
        panel_volatile_fields, errors, "canonical panel manifest",
    )
    if staged_panel_manifest_hash != canonical_panel_manifest_hash:
        errors.append("panel manifest semantic equivalence failed")
    panel_handoff = handoffs.get("panel_to_model", {})
    if panel_handoff.get("panel_manifest_semantic_sha256") != staged_panel_manifest_hash:
        errors.append("staged panel manifest semantic binding mismatch")
    if panel_handoff.get("canonical_panel_manifest_semantic_sha256") != canonical_panel_manifest_hash:
        errors.append("canonical panel manifest semantic binding mismatch")

    predictions_path = c3 / "walk_forward_predictions.csv"
    verdict_path = c3 / "verdict.json"
    model_manifest = read_json(c3 / "model_manifest.json", errors, "model manifest")
    if predictions_path.is_file():
        pred_hash = sha256(predictions_path)
        if pred_hash != config["components"]["probability_model"][
            "canonical_predictions_sha256"
        ]:
            errors.append("staged predictions differ from accepted Component 3 bytes")
        if model_manifest.get("sha256_bindings", {}).get("predictions_csv") != pred_hash:
            errors.append("model manifest predictions binding mismatch")
    else:
        pred_hash = ""
    if verdict_path.is_file():
        verdict_hash = sha256(verdict_path)
        if verdict_hash != config["components"]["probability_model"][
            "canonical_verdict_sha256"
        ]:
            errors.append("staged verdict differs from accepted Component 3 bytes")
        if model_manifest.get("sha256_bindings", {}).get("verdict_json") != verdict_hash:
            errors.append("model manifest verdict binding mismatch")

    candidates = read_csv(
        c4 / "candidate_table_canonical.csv", errors, "candidate table"
    )
    for row in candidates:
        if row.get("prediction_source_sha256") != pred_hash:
            errors.append("candidate prediction lineage mismatch")
            break


def validate_semantics(
    config: dict[str, Any], manifest: dict[str, Any], run_dir: Path,
    errors: list[str],
) -> dict[str, int]:
    expected = config["expected"]
    c1 = run_dir / "component_1_source_adapter"
    c2 = run_dir / "component_2_causal_panel"
    c3 = run_dir / "component_3_probability_model"
    c4 = run_dir / "component_4_market_evaluator"
    c1_result = read_json(c1 / "validation_result_v5.json", errors, "C1 result")
    c2_result = read_json(c2 / "validation_result_v1.json", errors, "C2 result")
    c3_result = read_json(c3 / "validation_result_v1.json", errors, "C3 result")
    verdict = read_json(c3 / "verdict.json", errors, "C3 verdict")
    c4_result = read_json(c4 / "validator_acceptance_lock.json", errors, "C4 result")
    predictions = read_csv(c3 / "walk_forward_predictions.csv", errors, "predictions")
    candidates = read_csv(c4 / "candidate_table_canonical.csv", errors, "candidates")
    transfer = read_json(c4 / "transfer_manifest_canonical.json", errors, "transfer manifest")

    statuses = (
        (c1_result.get("status"), "PASS", "Component 1"),
        (c2_result.get("status"), "PASS", "Component 2"),
        (c3_result.get("status"), "PASS", "Component 3 software"),
        (verdict.get("verdict"), expected["model_verdict"], "Component 3 statistics"),
        (c4_result.get("verdict"), "PASS", "Component 4"),
    )
    for actual, wanted, label in statuses:
        if actual != wanted:
            errors.append(f"{label} status mismatch: {actual} != {wanted}")

    prediction_keys = {
        (row.get("station"), row.get("event_local_date"), row.get("decision_time_utc"))
        for row in predictions
    }
    if len(predictions) != expected["model_test_predictions"]:
        errors.append("prediction row count mismatch")
    if len(prediction_keys) != len(predictions):
        errors.append("duplicate prediction decision keys")
    probability_columns = [
        name for name in (predictions[0].keys() if predictions else [])
        if name.startswith("prob_bracket_") and name != "prob_bracket_probs_sum"
    ]
    for row in predictions:
        try:
            total = sum(float(row[name]) for name in probability_columns)
        except (KeyError, ValueError):
            errors.append("invalid prediction probability")
            break
        if abs(total - 1.0) > 1e-4:
            errors.append("prediction bracket mass mismatch")
            break

    selected = sum(not row.get("quote_exclusion_code") for row in candidates)
    excluded = len(candidates) - selected
    if len(candidates) != expected["candidate_rows"]:
        errors.append("candidate row count mismatch")
    if selected != expected["selected_quotes"] or excluded != expected["quote_exclusions"]:
        errors.append("candidate quote coverage mismatch")
    row_keys = [row.get("row_key") for row in candidates]
    if len(set(row_keys)) != len(row_keys) or any(not key for key in row_keys):
        errors.append("candidate row keys missing or duplicated")
    if any(row.get("trade_action") != expected["trade_action"] for row in candidates):
        errors.append("candidate table contains a trading action")
    if any(
        row.get("model_verdict_no_go_preserved", "").lower() != "true"
        for row in candidates
    ):
        errors.append("candidate table dropped model NO-GO")
    forbidden_columns = {"pnl", "profitability", "recommended_side", "net_payout"}
    if candidates and forbidden_columns.intersection(candidates[0]):
        errors.append("candidate table contains forbidden strategy columns")
    if transfer.get("unit_count") != 39 or len(transfer.get("raw_units", [])) != 39:
        errors.append("transfer manifest must contain exactly 39 raw units")
    raw_units = transfer.get("raw_units", [])
    serialized_units = [
        json.dumps(unit, sort_keys=True, separators=(",", ":")) for unit in raw_units
    ] if isinstance(raw_units, list) else []
    if len(set(serialized_units)) != len(serialized_units):
        errors.append("transfer manifest contains duplicate raw units")

    candidate_path = c4 / "candidate_table_canonical.csv"
    transfer_path = c4 / "transfer_manifest_canonical.json"
    if candidate_path.is_file() and sha256(candidate_path) != config["components"][
        "market_evaluator"
    ]["canonical_candidate_sha256"]:
        errors.append("candidate table differs from accepted Component 4 bytes")
    if transfer_path.is_file() and sha256(transfer_path) != config["components"][
        "market_evaluator"
    ]["canonical_transfer_sha256"]:
        errors.append("transfer manifest differs from accepted Component 4 bytes")
    acceptance_hashes = c4_result.get("artifact_hashes", {})
    bindings = {
        "candidate_table_sha256": candidate_path,
        "transfer_manifest_sha256": transfer_path,
        "predictions_bytes_sha256": c3 / "walk_forward_predictions.csv",
        "model_manifest_sha256": c3 / "model_manifest.json",
        "model_verdict_sha256": c3 / "verdict.json",
        "collection_manifest_sha256": ROOT / config["components"][
            "market_evaluator"
        ]["collection"],
    }
    for key, path in bindings.items():
        check_hash(path, acceptance_hashes.get(key), f"Component 4 acceptance {key}", errors)

    observed = {
        "source_forecast_rows": int(c1_result.get("forecast_rows_actual", -1)),
        "source_observation_rows": int(c1_result.get("observation_rows", -1)),
        "source_label_rows": int(c1_result.get("label_rows", -1)),
        "panel_rows": int(c2_result.get("row_count", -1)),
        "model_test_predictions": len(predictions),
        "candidate_rows": len(candidates),
        "selected_quotes": selected,
        "quote_exclusions": excluded,
    }
    for key, actual in observed.items():
        if actual != expected[key]:
            errors.append(f"semantic count mismatch {key}: {actual} != {expected[key]}")
    if manifest.get("observed_counts") != observed:
        errors.append("integration manifest observed_counts mismatch")
    return observed


def validate(
    config_path: Path, manifest_path: Path, lock_path: Path
) -> dict[str, Any]:
    errors: list[str] = []
    config = read_json(config_path, errors, "Component 5 config")
    manifest = read_json(manifest_path, errors, "Component 5 manifest")
    validate_lock(lock_path, config_path, errors)
    validate_pinned_dependencies(config, errors)

    if manifest.get("integration_id") != config.get("integration_id"):
        errors.append("integration_id mismatch")
    if manifest.get("verdict") != config.get("verdict"):
        errors.append("bounded mechanics verdict mismatch")
    if manifest.get("trading_conclusion") != "NO_TRADING_CONCLUSION_MODEL_STATISTICAL_NO_GO":
        errors.append("trading conclusion guardrail mismatch")
    if manifest.get("model_verdict") != config.get("expected", {}).get("model_verdict"):
        errors.append("manifest promoted Component 3")
    if manifest.get("trade_action") != config.get("expected", {}).get("trade_action"):
        errors.append("manifest trade action mismatch")
    check_hash(config_path, manifest.get("config_sha256"), "manifest config", errors)
    check_hash(
        ROOT / "scripts/research/run_intraday_probability_end_to_end_v1.py",
        manifest.get("runner_sha256"), "manifest runner", errors,
    )

    run_dir = resolve_recorded(str(manifest.get("run_dir", "")))
    if not run_dir.is_dir():
        errors.append(f"run directory missing: {run_dir}")
        observed: dict[str, int] = {}
    else:
        validate_command_logs(manifest, run_dir, errors)
        validate_output_hashes(manifest, run_dir, errors)
        validate_handoffs(config, manifest, run_dir, errors)
        observed = validate_semantics(config, manifest, run_dir, errors)

    guardrails = manifest.get("guardrails", {})
    required_guardrails = {
        "no_live_orders", "no_pnl_computation", "no_profitability_claim",
        "component_3_no_go_preserved", "all_candidate_rows_no_trade",
    }
    if set(guardrails) != required_guardrails or not all(guardrails.values()):
        errors.append("integration guardrails incomplete or false")
    return {
        "schema_version": 1,
        "integration_id": config.get("integration_id"),
        "status": "PASS" if not errors else "FAIL",
        "verdict": config.get("verdict") if not errors else "NO_GO",
        "model_verdict": config.get("expected", {}).get("model_verdict"),
        "observed_counts": observed,
        "error_count": len(errors),
        "errors": errors,
    }


def write_json(path: Path, value: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    parser.add_argument("--lock", type=Path, default=DEFAULT_LOCK)
    parser.add_argument("--result-out", type=Path, default=DEFAULT_RESULT)
    args = parser.parse_args()
    result = validate(args.config.resolve(), args.manifest.resolve(), args.lock.resolve())
    write_json(args.result_out.resolve(), result)
    print(json.dumps(result, indent=2))
    return 0 if result["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
