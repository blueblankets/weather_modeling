"""Build a hash-bound, one-row-per-decision KLAX training view."""

from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import io
import json
import os
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parent.parent.parent
DEFAULT_CONFIG = ROOT / "configs/intraday_probability_training_view_v2_pilot.json"
DEFAULT_OUTPUT = (
    ROOT
    / "data/processed/intraday_probability_panel_v2_pilot"
    / "training_view_KLAX_2025-09-01_2026-06-29.csv.gz"
)
DEFAULT_MANIFEST = (
    ROOT
    / "reports/research/intraday_probability_full_history_panel_v2"
    / "TRAINING_VIEW_PILOT_V1.json"
)


class TrainingViewError(RuntimeError):
    """Raised when a training-view identity or grouping invariant fails."""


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


def relative_path(path: Path) -> str:
    try:
        return path.resolve().relative_to(ROOT.resolve()).as_posix()
    except ValueError:
        return str(path.resolve())


def verify_input(config: dict[str, Any]) -> tuple[Path, dict[str, Any]]:
    contract = config["panel_input"]
    panel_path = resolve_path(str(contract["path"]))
    manifest_path = resolve_path(str(contract["manifest_path"]))
    validation_path = resolve_path(str(contract["validation_path"]))
    for name, path in (
        ("panel", panel_path),
        ("manifest", manifest_path),
        ("validation", validation_path),
    ):
        if not path.is_file():
            raise TrainingViewError(f"{name} input is missing")
    if panel_path.stat().st_size != int(contract["bytes"]):
        raise TrainingViewError("panel size mismatch")
    if file_sha256(panel_path) != str(contract["sha256"]):
        raise TrainingViewError("panel SHA-256 mismatch")
    if file_sha256(manifest_path) != str(contract["manifest_sha256"]):
        raise TrainingViewError("panel manifest SHA-256 mismatch")
    if file_sha256(validation_path) != str(contract["validation_sha256"]):
        raise TrainingViewError("panel validation SHA-256 mismatch")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    validation = json.loads(validation_path.read_text(encoding="utf-8"))
    if manifest.get("verdict") != "PASS" or validation.get("verdict") != "PASS":
        raise TrainingViewError("panel producer or independent validation is not PASS")
    if manifest.get("output", {}).get("sha256") != contract["sha256"]:
        raise TrainingViewError("panel producer output identity mismatch")
    if validation.get("panel_sha256") != contract["sha256"]:
        raise TrainingViewError("panel validation output identity mismatch")
    return panel_path, manifest


def output_fields(config: dict[str, Any]) -> list[str]:
    thresholds = config["decision_group"]["expected_thresholds_f"]
    labels = [f"y_ge_{int(float(value))}" for value in thresholds]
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


def load_groups(
    panel_path: Path, config: dict[str, Any]
) -> tuple[dict[tuple[str, ...], list[dict[str, str]]], list[str]]:
    keys = list(config["decision_group"]["key_columns"])
    features = list(config["feature_allowlist"])
    required = {
        *keys,
        *features,
        "threshold_f",
        "y_ge_threshold",
        "label_max_temp_f",
        "label_available_at_utc",
        "label_available_by_decision",
        "label_authoritative_for_kalshi",
        "label_proxy_reason",
        "label_settlement_source",
        "is_missing_asos",
    }
    groups: dict[tuple[str, ...], list[dict[str, str]]] = defaultdict(list)
    with gzip.open(panel_path, "rt", encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        fieldnames = list(reader.fieldnames or [])
        missing = sorted(required - set(fieldnames))
        if missing:
            raise TrainingViewError(f"panel columns missing: {missing}")
        for line_number, row in enumerate(reader, start=2):
            if row["station"] != config["station"]:
                raise TrainingViewError(f"station substitution at line {line_number}")
            groups[tuple(row[key] for key in keys)].append(row)
    if not groups:
        raise TrainingViewError("panel has no decision groups")
    return groups, fieldnames


def collapse_groups(
    groups: dict[tuple[str, ...], list[dict[str, str]]], config: dict[str, Any]
) -> tuple[list[dict[str, str]], Counter[str]]:
    if not config["decision_group"]["require_exact_threshold_surface"]:
        raise TrainingViewError("exact threshold surface must remain required")
    if config["complete_group_policy"]["drop_individual_threshold_rows"]:
        raise TrainingViewError("individual threshold-row dropping is forbidden")
    if config["complete_group_policy"]["interpolation_allowed"]:
        raise TrainingViewError("training-view interpolation is forbidden")
    key_columns = list(config["decision_group"]["key_columns"])
    features = list(config["feature_allowlist"])
    expected = [float(value) for value in config["decision_group"]["expected_thresholds_f"]]
    expected_set = set(expected)
    invariant_columns = [
        *features,
        "label_max_temp_f",
        "label_available_at_utc",
        "label_available_by_decision",
        "label_authoritative_for_kalshi",
        "label_proxy_reason",
        "label_settlement_source",
        "is_missing_asos",
    ]
    output: list[dict[str, str]] = []
    exclusions: Counter[str] = Counter()
    for key in sorted(groups):
        rows = groups[key]
        thresholds = [float(row["threshold_f"]) for row in rows]
        if len(rows) != len(expected) or set(thresholds) != expected_set:
            raise TrainingViewError(f"incomplete threshold surface for decision {key}")
        if len(thresholds) != len(set(thresholds)):
            raise TrainingViewError(f"duplicate threshold for decision {key}")
        first = rows[0]
        for column in invariant_columns:
            if any(row[column] != first[column] for row in rows[1:]):
                raise TrainingViewError(
                    f"threshold-dependent value in {column} for decision {key}"
                )
        if config["target_contract"]["require_label_unavailable_at_decision"]:
            if first["label_available_by_decision"] != "0":
                raise TrainingViewError(f"label available at decision {key}")
        if config["complete_group_policy"]["require_is_missing_asos_zero"]:
            if first["is_missing_asos"] != "0":
                exclusions["missing_asos"] += 1
                continue
        by_threshold = {float(row["threshold_f"]): row for row in rows}
        collapsed = {column: first[column] for column in key_columns + features}
        collapsed["label_max_temp_f"] = first["label_max_temp_f"]
        for threshold in expected:
            label = by_threshold[threshold]["y_ge_threshold"]
            if label not in {"0", "1"}:
                raise TrainingViewError(f"invalid threshold label for decision {key}")
            target_name = (
                f"{config['target_contract']['threshold_label_prefix']}"
                f"{int(threshold)}"
            )
            collapsed[target_name] = label
            recomputed = int(float(first["label_max_temp_f"]) >= threshold)
            if int(label) != recomputed:
                raise TrainingViewError(f"threshold label mismatch for decision {key}")
        for column in (
            "label_available_at_utc",
            "label_authoritative_for_kalshi",
            "label_proxy_reason",
            "label_settlement_source",
        ):
            collapsed[column] = first[column]
        output.append(collapsed)
    return output, exclusions


def write_output(path: Path, fields: list[str], rows: list[dict[str, str]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    with temporary.open("wb") as raw:
        with gzip.GzipFile(filename="", fileobj=raw, mode="wb", mtime=0) as compressed:
            with io.TextIOWrapper(compressed, encoding="utf-8", newline="") as text:
                writer = csv.DictWriter(text, fieldnames=fields, lineterminator="\n")
                writer.writeheader()
                writer.writerows(rows)
    os.replace(temporary, path)


def build(
    config: dict[str, Any], output_path: Path
) -> dict[str, Any]:
    panel_path, panel_manifest = verify_input(config)
    groups, _ = load_groups(panel_path, config)
    rows, exclusions = collapse_groups(groups, config)
    if not rows:
        raise TrainingViewError("complete-group policy excluded every decision")
    fields = output_fields(config)
    write_output(output_path, fields, rows)
    dates = sorted({row["event_local_date"] for row in rows})
    return {
        "schema_version": 1,
        "training_view_id": config["training_view_id"],
        "verdict": "PASS",
        "station": config["station"],
        "claim_scope": config["claim_scope"],
        "config_canonical_sha256": hashlib.sha256(
            canonical_json_bytes(config)
        ).hexdigest(),
        "program_sha256": file_sha256(Path(__file__)),
        "panel_input": {
            "path": relative_path(panel_path),
            "bytes": panel_path.stat().st_size,
            "sha256": file_sha256(panel_path),
            "manifest_sha256": config["panel_input"]["manifest_sha256"],
            "validation_sha256": config["panel_input"]["validation_sha256"],
            "producer_verdict": panel_manifest["verdict"],
        },
        "decision_groups": {
            "input": len(groups),
            "retained": len(rows),
            "excluded": sum(exclusions.values()),
            "exclusion_reasons": dict(sorted(exclusions.items())),
            "date_count": len(dates),
            "event_date_start": dates[0],
            "event_date_end": dates[-1],
        },
        "expected_thresholds_f": config["decision_group"]["expected_thresholds_f"],
        "feature_allowlist": config["feature_allowlist"],
        "output": {
            "path": relative_path(output_path),
            "rows": len(rows),
            "columns": len(fields),
            "bytes": output_path.stat().st_size,
            "sha256": file_sha256(output_path),
            "deterministic_gzip_mtime": 0,
        },
    }


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    try:
        config = json.loads(args.config.read_text(encoding="utf-8"))
        manifest = build(config, args.output)
        args.manifest.parent.mkdir(parents=True, exist_ok=True)
        temporary = args.manifest.with_name(args.manifest.name + ".tmp")
        temporary.write_bytes(canonical_json_bytes(manifest))
        os.replace(temporary, args.manifest)
    except (OSError, KeyError, ValueError, json.JSONDecodeError, TrainingViewError) as exc:
        print(f"ERROR: {exc}")
        return 2
    print(
        f"PASS: retained {manifest['decision_groups']['retained']} of "
        f"{manifest['decision_groups']['input']} decision groups "
        f"({manifest['output']['sha256']})"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
