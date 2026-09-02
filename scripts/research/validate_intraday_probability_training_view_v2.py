"""Independently reconstruct and validate the KLAX V2 training view."""

from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import json
import os
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parent.parent.parent
DEFAULT_CONFIG = ROOT / "configs/intraday_probability_training_view_v2_pilot.json"
DEFAULT_VIEW = (
    ROOT
    / "data/processed/intraday_probability_panel_v2_pilot"
    / "training_view_KLAX_2025-09-01_2026-06-29.csv.gz"
)
DEFAULT_MANIFEST = (
    ROOT
    / "reports/research/intraday_probability_full_history_panel_v2"
    / "TRAINING_VIEW_PILOT_V1.json"
)
DEFAULT_REPORT = (
    ROOT
    / "reports/research/intraday_probability_full_history_panel_v2"
    / "TRAINING_VIEW_VALIDATION_PILOT_V1.json"
)


class TrainingViewValidationError(RuntimeError):
    """Raised when a training-view validation invariant fails."""


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def canonical_json_bytes(value: Any) -> bytes:
    return (
        json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
        + "\n"
    ).encode("ascii")


def resolve_path(value: str) -> Path:
    path = Path(value)
    return path if path.is_absolute() else ROOT / path


def expected_fields(config: dict[str, Any]) -> list[str]:
    labels = [
        f"{config['target_contract']['threshold_label_prefix']}{int(float(value))}"
        for value in config["decision_group"]["expected_thresholds_f"]
    ]
    return [
        *config["decision_group"]["key_columns"],
        *config["feature_allowlist"],
        "label_max_temp_f",
        *labels,
        "label_available_at_utc",
        "label_authoritative_for_kalshi",
        "label_proxy_reason",
        "label_settlement_source",
    ]


def verify_bound_artifacts(
    config: dict[str, Any], view_path: Path, manifest_path: Path
) -> tuple[Path, dict[str, Any]]:
    contract = config["panel_input"]
    panel_path = resolve_path(str(contract["path"]))
    panel_manifest_path = resolve_path(str(contract["manifest_path"]))
    panel_validation_path = resolve_path(str(contract["validation_path"]))
    for name, path in (
        ("panel", panel_path),
        ("panel manifest", panel_manifest_path),
        ("panel validation", panel_validation_path),
        ("training view", view_path),
        ("training view manifest", manifest_path),
    ):
        if not path.is_file():
            raise TrainingViewValidationError(f"{name} is missing")
    if panel_path.stat().st_size != int(contract["bytes"]):
        raise TrainingViewValidationError("panel size mismatch")
    if file_sha256(panel_path) != contract["sha256"]:
        raise TrainingViewValidationError("panel SHA-256 mismatch")
    if file_sha256(panel_manifest_path) != contract["manifest_sha256"]:
        raise TrainingViewValidationError("panel manifest SHA-256 mismatch")
    if file_sha256(panel_validation_path) != contract["validation_sha256"]:
        raise TrainingViewValidationError("panel validation SHA-256 mismatch")
    panel_manifest = json.loads(panel_manifest_path.read_text(encoding="utf-8"))
    panel_validation = json.loads(panel_validation_path.read_text(encoding="utf-8"))
    if panel_manifest.get("verdict") != "PASS" or panel_validation.get("verdict") != "PASS":
        raise TrainingViewValidationError("upstream panel is not independently accepted")
    if panel_manifest.get("output", {}).get("sha256") != contract["sha256"]:
        raise TrainingViewValidationError("panel producer identity mismatch")
    if panel_validation.get("panel_sha256") != contract["sha256"]:
        raise TrainingViewValidationError("panel validation identity mismatch")

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if manifest.get("verdict") != "PASS":
        raise TrainingViewValidationError("training view producer verdict is not PASS")
    config_hash = hashlib.sha256(canonical_json_bytes(config)).hexdigest()
    if manifest.get("config_canonical_sha256") != config_hash:
        raise TrainingViewValidationError("training view config identity mismatch")
    output = manifest.get("output", {})
    if view_path.stat().st_size != int(output.get("bytes", -1)):
        raise TrainingViewValidationError("training view size mismatch")
    if file_sha256(view_path) != output.get("sha256"):
        raise TrainingViewValidationError("training view SHA-256 mismatch")
    return panel_path, manifest


def load_panel_groups(
    panel_path: Path, config: dict[str, Any]
) -> dict[tuple[str, ...], list[dict[str, str]]]:
    key_columns = list(config["decision_group"]["key_columns"])
    groups: dict[tuple[str, ...], list[dict[str, str]]] = defaultdict(list)
    with gzip.open(panel_path, "rt", encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        for line_number, row in enumerate(reader, start=2):
            if row.get("station") != config["station"]:
                raise TrainingViewValidationError(
                    f"panel station substitution at line {line_number}"
                )
            groups[tuple(row[column] for column in key_columns)].append(row)
    return groups


def reconstruct(
    groups: dict[tuple[str, ...], list[dict[str, str]]], config: dict[str, Any]
) -> tuple[list[dict[str, str]], Counter[str]]:
    key_columns = list(config["decision_group"]["key_columns"])
    features = list(config["feature_allowlist"])
    thresholds = [float(value) for value in config["decision_group"]["expected_thresholds_f"]]
    threshold_set = set(thresholds)
    label_prefix = config["target_contract"]["threshold_label_prefix"]
    invariant = [
        *features,
        "label_max_temp_f",
        "label_available_at_utc",
        "label_available_by_decision",
        "label_authoritative_for_kalshi",
        "label_proxy_reason",
        "label_settlement_source",
        "is_missing_asos",
    ]
    expected: list[dict[str, str]] = []
    exclusions: Counter[str] = Counter()
    for key in sorted(groups):
        rows = groups[key]
        actual_thresholds = [float(row["threshold_f"]) for row in rows]
        if (
            len(rows) != len(thresholds)
            or len(set(actual_thresholds)) != len(thresholds)
            or set(actual_thresholds) != threshold_set
        ):
            raise TrainingViewValidationError(f"invalid threshold surface for {key}")
        first = rows[0]
        for column in invariant:
            if any(row[column] != first[column] for row in rows[1:]):
                raise TrainingViewValidationError(
                    f"threshold-dependent invariant {column} for {key}"
                )
        if first["label_available_by_decision"] != "0":
            raise TrainingViewValidationError(f"label available at decision {key}")
        if first["is_missing_asos"] != "0":
            exclusions["missing_asos"] += 1
            continue
        by_threshold = {float(row["threshold_f"]): row for row in rows}
        output = {column: first[column] for column in key_columns + features}
        output["label_max_temp_f"] = first["label_max_temp_f"]
        for threshold in thresholds:
            label = by_threshold[threshold]["y_ge_threshold"]
            recomputed = str(int(float(first["label_max_temp_f"]) >= threshold))
            if label != recomputed:
                raise TrainingViewValidationError(f"panel target mismatch for {key}")
            output[f"{label_prefix}{int(threshold)}"] = label
        for column in (
            "label_available_at_utc",
            "label_authoritative_for_kalshi",
            "label_proxy_reason",
            "label_settlement_source",
        ):
            output[column] = first[column]
        expected.append(output)
    return expected, exclusions


def load_view(path: Path, fields: list[str]) -> list[dict[str, str]]:
    with gzip.open(path, "rt", encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        if list(reader.fieldnames or []) != fields:
            raise TrainingViewValidationError("training view columns or order mismatch")
        return list(reader)


def validate(
    config: dict[str, Any], view_path: Path, manifest_path: Path
) -> dict[str, Any]:
    panel_path, manifest = verify_bound_artifacts(config, view_path, manifest_path)
    groups = load_panel_groups(panel_path, config)
    expected, exclusions = reconstruct(groups, config)
    actual = load_view(view_path, expected_fields(config))
    if actual != expected:
        mismatch = next(
            (
                index
                for index, pair in enumerate(zip(actual, expected, strict=False))
                if pair[0] != pair[1]
            ),
            min(len(actual), len(expected)),
        )
        raise TrainingViewValidationError(
            f"training view differs from independent reconstruction at row {mismatch}"
        )
    decision_summary = manifest.get("decision_groups", {})
    expected_summary = {
        "input": len(groups),
        "retained": len(expected),
        "excluded": sum(exclusions.values()),
        "exclusion_reasons": dict(sorted(exclusions.items())),
    }
    for key, value in expected_summary.items():
        if decision_summary.get(key) != value:
            raise TrainingViewValidationError(f"manifest decision summary mismatch: {key}")
    return {
        "schema_version": 1,
        "validation_id": "intraday_probability_training_view_v2_pilot_validation_v1",
        "verdict": "PASS",
        "panel_sha256": file_sha256(panel_path),
        "training_view_sha256": file_sha256(view_path),
        "input_decision_groups": len(groups),
        "retained_decision_groups": len(actual),
        "excluded_decision_groups": sum(exclusions.values()),
        "exclusion_reasons": dict(sorted(exclusions.items())),
        "feature_count": len(config["feature_allowlist"]),
        "checks": [
            "exact panel, producer-manifest, and independent-validation identities",
            "exact training-view output identity",
            "complete unique threshold surface per decision",
            "threshold-independent feature and label metadata",
            "whole-group exclusion for missing causal observation",
            "threshold target recomputation from daily maximum",
            "exact row-by-row reconstruction and deterministic key order",
        ],
    }


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument("--view", type=Path, default=DEFAULT_VIEW)
    parser.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    parser.add_argument("--report", type=Path, default=DEFAULT_REPORT)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    try:
        config = json.loads(args.config.read_text(encoding="utf-8"))
        report = validate(config, args.view, args.manifest)
        args.report.parent.mkdir(parents=True, exist_ok=True)
        temporary = args.report.with_name(args.report.name + ".tmp")
        temporary.write_bytes(canonical_json_bytes(report))
        os.replace(temporary, args.report)
    except (
        OSError,
        KeyError,
        ValueError,
        json.JSONDecodeError,
        TrainingViewValidationError,
    ) as exc:
        print(f"ERROR: {exc}")
        return 2
    print(
        f"PASS: independently reconstructed {report['retained_decision_groups']} "
        f"training rows ({report['training_view_sha256']})"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
