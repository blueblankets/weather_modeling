"""Compare frozen pre-QC and corrected panels without loading model outputs."""

from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import json
from collections import Counter
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CONFIG = ROOT / "configs/intraday_probability_panel_observation_qc_v1.json"


class PanelQcAuditError(RuntimeError):
    """Raised when an identity or row-alignment invariant fails."""


def digest(path: Path) -> str:
    value = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            value.update(chunk)
    return value.hexdigest()


def resolve(value: str) -> Path:
    path = Path(value)
    return path.resolve() if path.is_absolute() else (ROOT / path).resolve()


def load_bound_json(contract: dict[str, Any], name: str) -> dict[str, Any]:
    path = resolve(str(contract["path"]))
    if not path.is_file() or digest(path) != str(contract["sha256"]):
        raise PanelQcAuditError(f"{name} identity mismatch")
    return json.loads(path.read_text(encoding="utf-8"))


def load_panel(path: Path) -> tuple[list[str], dict[tuple[str, ...], dict[str, str]]]:
    rows: dict[tuple[str, ...], dict[str, str]] = {}
    with gzip.open(path, "rt", encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        fields = list(reader.fieldnames or [])
        for line_number, row in enumerate(reader, start=2):
            key = (
                row.get("station", ""),
                row.get("event_local_date", ""),
                row.get("decision_time_utc", ""),
                row.get("threshold_f", ""),
            )
            if key in rows:
                raise PanelQcAuditError(f"duplicate panel key at {path}:{line_number}")
            rows[key] = row
    if not rows:
        raise PanelQcAuditError(f"empty panel: {path}")
    return fields, rows


def compare_station(
    station: str,
    base_config: dict[str, Any],
    corrected_contract: dict[str, Any],
    known_anomaly_dates: set[str],
) -> dict[str, Any]:
    old_path = resolve(str(base_config["output"]["panel_path"]))
    old_manifest_path = resolve(str(base_config["output"]["manifest_path"]))
    old_manifest = json.loads(old_manifest_path.read_text(encoding="utf-8"))
    if old_manifest.get("output", {}).get("sha256") != digest(old_path):
        raise PanelQcAuditError(f"{station} base panel manifest mismatch")

    new_path = resolve(str(corrected_contract["panel_path"]))
    if new_path.stat().st_size != int(corrected_contract["panel_bytes"]):
        raise PanelQcAuditError(f"{station} corrected panel size mismatch")
    if digest(new_path) != str(corrected_contract["panel_sha256"]):
        raise PanelQcAuditError(f"{station} corrected panel SHA-256 mismatch")
    corrected_manifest_path = resolve(str(corrected_contract["manifest_path"]))
    corrected_validation_path = resolve(str(corrected_contract["validation_path"]))
    if digest(corrected_manifest_path) != str(corrected_contract["manifest_sha256"]):
        raise PanelQcAuditError(f"{station} corrected manifest SHA-256 mismatch")
    if digest(corrected_validation_path) != str(corrected_contract["validation_sha256"]):
        raise PanelQcAuditError(f"{station} corrected validation SHA-256 mismatch")
    corrected_manifest = json.loads(corrected_manifest_path.read_text(encoding="utf-8"))
    corrected_validation = json.loads(
        corrected_validation_path.read_text(encoding="utf-8")
    )
    if (
        corrected_manifest.get("verdict") != "PASS"
        or corrected_validation.get("verdict") != "PASS"
    ):
        raise PanelQcAuditError(f"{station} corrected evidence is not PASS")

    old_fields, old_rows = load_panel(old_path)
    new_fields, new_rows = load_panel(new_path)
    if set(old_rows) != set(new_rows):
        raise PanelQcAuditError(f"{station} panel key surface changed")
    if not set(old_fields).issubset(new_fields) or set(new_fields) - set(
        old_fields
    ) != {"observation_qc_excluded_count"}:
        raise PanelQcAuditError(f"{station} unexpected corrected panel columns")

    comparable_fields = [field for field in old_fields if field in new_fields]
    field_changes: Counter[str] = Counter()
    changed_rows = 0
    changed_decisions: set[tuple[str, str, str]] = set()
    excluded_decisions: set[tuple[str, str, str]] = set()
    changed_known_anomaly_decisions: Counter[str] = Counter()
    for key in sorted(old_rows):
        old = old_rows[key]
        new = new_rows[key]
        decision_key = key[:3]
        if int(new["observation_qc_excluded_count"]) > 0:
            excluded_decisions.add(decision_key)
        changed = False
        for field in comparable_fields:
            if old[field] != new[field]:
                field_changes[field] += 1
                changed = True
        if changed:
            changed_rows += 1
            changed_decisions.add(decision_key)
    for decision in changed_decisions:
        if decision[1] in known_anomaly_dates:
            changed_known_anomaly_decisions[decision[1]] += 1

    return {
        "base_panel": {
            "bytes": old_path.stat().st_size,
            "path": old_path.relative_to(ROOT).as_posix(),
            "sha256": digest(old_path),
        },
        "corrected_panel": {
            "bytes": new_path.stat().st_size,
            "path": new_path.relative_to(ROOT).as_posix(),
            "sha256": digest(new_path),
        },
        "decision_count": len({key[:3] for key in new_rows}),
        "threshold_row_count": len(new_rows),
        "decision_count_with_qc_exclusions": len(excluded_decisions),
        "decision_count_with_feature_changes": len(changed_decisions),
        "threshold_row_count_with_changes": changed_rows,
        "field_change_row_counts": dict(sorted(field_changes.items())),
        "known_anomaly_changed_decisions": dict(
            sorted(changed_known_anomaly_decisions.items())
        ),
    }


def audit(config: dict[str, Any], config_path: Path) -> dict[str, Any]:
    base_index = load_bound_json(config["base_panel_index"], "base panel index")
    policy = load_bound_json(config["observation_quality_policy"], "QC policy")
    rebuild_index_path = resolve(str(config["output_index"]))
    rebuild_index = json.loads(rebuild_index_path.read_text(encoding="utf-8"))
    if rebuild_index.get("verdict") != "PASS":
        raise PanelQcAuditError("corrected rebuild index is not PASS")
    if rebuild_index.get("observation_quality_policy_sha256") != config[
        "observation_quality_policy"
    ]["sha256"]:
        raise PanelQcAuditError("corrected rebuild policy identity mismatch")

    stations: dict[str, Any] = {}
    for station in sorted(base_index["panel_configs"]):
        base_config = load_bound_json(
            base_index["panel_configs"][station], f"{station} base panel config"
        )
        if base_config.get("station") != station:
            raise PanelQcAuditError(f"{station} base config station mismatch")
        stations[station] = compare_station(
            station,
            base_config,
            rebuild_index["stations"][station],
            set(policy.get("known_anomaly_dates", {}).get(station, [])),
        )

    decision_count = sum(item["decision_count"] for item in stations.values())
    changed_decisions = sum(
        item["decision_count_with_feature_changes"] for item in stations.values()
    )
    return {
        "schema_version": 1,
        "audit_id": "intraday_probability_panel_observation_qc_impact_v1",
        "verdict": "PASS",
        "claim_scope": "bounded_panel_feature_impact_only_no_model_settlement_or_market_claim",
        "config_sha256": digest(config_path),
        "program_sha256": digest(Path(__file__)),
        "rebuild_index_sha256": digest(rebuild_index_path),
        "station_count": len(stations),
        "decision_count": decision_count,
        "threshold_row_count": sum(
            item["threshold_row_count"] for item in stations.values()
        ),
        "decision_count_with_qc_exclusions": sum(
            item["decision_count_with_qc_exclusions"] for item in stations.values()
        ),
        "decision_count_with_feature_changes": changed_decisions,
        "decision_fraction_with_feature_changes": changed_decisions / decision_count,
        "stations": stations,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument(
        "--output",
        type=Path,
        default=ROOT
        / "reports/research/intraday_probability_observation_qc_v1/IMPACT_AUDIT_V1.json",
    )
    args = parser.parse_args()
    try:
        config_path = args.config.resolve()
        result = audit(
            json.loads(config_path.read_text(encoding="utf-8")), config_path
        )
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(
            json.dumps(result, sort_keys=True, separators=(",", ":")) + "\n",
            encoding="ascii",
            newline="",
        )
    except (OSError, KeyError, ValueError, json.JSONDecodeError, PanelQcAuditError) as exc:
        print(f"ERROR: {exc}")
        return 2
    print(json.dumps({"verdict": result["verdict"], "decision_count": result["decision_count"]}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
