"""Compare Page-2 one-minute daily maxima with bound ACIS daily labels."""

from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import json
import math
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import numpy as np


ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CONFIG = ROOT / "configs/intraday_label_operator_audit_v1.json"


class LabelOperatorAuditError(RuntimeError):
    """Raised when source identity or operator comparison fails closed."""


def digest(path: Path) -> str:
    value = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            value.update(chunk)
    return value.hexdigest()


def canonical(value: Any) -> bytes:
    return (json.dumps(value, sort_keys=True, separators=(",", ":")) + "\n").encode("ascii")


def resolve(value: str) -> Path:
    path = Path(value)
    return path.resolve() if path.is_absolute() else (ROOT / path).resolve()


def local_date(timestamp: str, timezone_name: str) -> str:
    parsed = datetime.fromisoformat(timestamp.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        raise LabelOperatorAuditError("naive observation timestamp")
    return parsed.astimezone(ZoneInfo(timezone_name)).date().isoformat()


def verify_input(contract: dict[str, Any], kind: str) -> Path:
    path = resolve(contract["path"])
    if path.stat().st_size != int(contract["bytes"]) or digest(path) != contract["sha256"]:
        raise LabelOperatorAuditError(f"{kind} artifact identity mismatch")
    manifest = resolve(contract["manifest_path"])
    if digest(manifest) != contract["manifest_sha256"]:
        raise LabelOperatorAuditError(f"{kind} manifest identity mismatch")
    if json.loads(manifest.read_text(encoding="utf-8")).get("verdict") != "PASS":
        raise LabelOperatorAuditError(f"{kind} manifest is not PASS")
    return path


def load_station(panel: dict[str, Any]) -> tuple[dict[str, float], dict[str, float]]:
    station = panel["station"]
    timezone_name = panel["timezone"]
    observation_path = verify_input(panel["inputs"]["observations"], f"{station} observations")
    label_path = verify_input(panel["inputs"]["labels"], f"{station} labels")
    values: dict[str, list[float]] = defaultdict(list)
    with gzip.open(observation_path, "rt", encoding="utf-8", newline="") as handle:
        for number, row in enumerate(csv.DictReader(handle), start=2):
            if row["station"] != station or row["variable"] != "temperature_2m":
                raise LabelOperatorAuditError(f"{station} substituted observation at row {number}")
            value = float(row["value"])
            if not math.isfinite(value):
                raise LabelOperatorAuditError(f"{station} nonfinite observation at row {number}")
            values[local_date(row["observation_time_utc"], timezone_name)].append(value)
    observations = {day: max(day_values) for day, day_values in values.items()}
    labels = {}
    with gzip.open(label_path, "rt", encoding="utf-8", newline="") as handle:
        for number, row in enumerate(csv.DictReader(handle), start=2):
            if row["station"] != station:
                raise LabelOperatorAuditError(f"{station} substituted label at row {number}")
            day = row["event_local_date"]
            if day in labels:
                raise LabelOperatorAuditError(f"{station} duplicate label date {day}")
            labels[day] = float(row["settlement_max_temp_f"])
    return observations, labels


def summarize(rows: list[dict[str, Any]]) -> dict[str, Any]:
    differences = np.asarray([row["page2_minus_acis_f"] for row in rows])
    threshold_disagreements = np.asarray([row["integer_threshold_disagreement_count"] for row in rows])
    signs = Counter(
        "page2_higher" if value > 0 else "page2_lower" if value < 0 else "equal"
        for value in differences
    )
    absolute = np.abs(differences)
    return {
        "compared_date_count": len(rows),
        "page2_higher_date_count": signs["page2_higher"],
        "equal_date_count": signs["equal"],
        "page2_lower_date_count": signs["page2_lower"],
        "mean_page2_minus_acis_f": float(np.mean(differences)),
        "mean_absolute_difference_f": float(np.mean(absolute)),
        "root_mean_squared_difference_f": float(np.sqrt(np.mean(differences**2))),
        "maximum_absolute_difference_f": float(np.max(absolute)),
        "within_1f_fraction": float(np.mean(absolute <= 1.0)),
        "within_2f_fraction": float(np.mean(absolute <= 2.0)),
        "dates_with_any_integer_threshold_disagreement": int(np.sum(threshold_disagreements > 0)),
        "integer_threshold_disagreement_count": int(np.sum(threshold_disagreements)),
    }


def run(config: dict[str, Any]) -> dict[str, Any]:
    start = int(config["comparison"]["integer_threshold_start_f"])
    end = int(config["comparison"]["integer_threshold_end_f"])
    daily = []
    station_results = {}
    source_configs = {}
    for station, contract in config["panel_configs"].items():
        path = resolve(contract["path"])
        if digest(path) != contract["sha256"]:
            raise LabelOperatorAuditError(f"{station} panel-config identity mismatch")
        panel = json.loads(path.read_text(encoding="utf-8"))
        if panel["station"] != station:
            raise LabelOperatorAuditError(f"{station} panel-config station mismatch")
        observations, labels = load_station(panel)
        common = sorted(set(observations) & set(labels))
        if not common:
            raise LabelOperatorAuditError(f"{station} has no comparable dates")
        rows = []
        for day in common:
            page2 = observations[day]
            acis = labels[day]
            disagreements = sum((page2 >= threshold) != (acis >= threshold) for threshold in range(start, end + 1))
            rows.append({
                "station": station,
                "event_local_date": day,
                "page2_one_minute_max_f": page2,
                "acis_daily_max_f": acis,
                "page2_minus_acis_f": page2 - acis,
                "integer_threshold_disagreement_count": disagreements,
            })
        station_results[station] = {
            **summarize(rows),
            "observation_only_date_count": len(set(observations) - set(labels)),
            "label_only_date_count": len(set(labels) - set(observations)),
        }
        daily.extend(rows)
        source_configs[station] = {"path": contract["path"], "sha256": contract["sha256"]}
    pooled = summarize(daily)
    station_equal_weight_mean_absolute_difference = float(
        np.mean([value["mean_absolute_difference_f"] for value in station_results.values()])
    )
    return {
        "schema_version": 1,
        "audit_id": config["audit_id"],
        "verdict": "MATERIAL_OPERATOR_DISAGREEMENT",
        "comparison": config["comparison"],
        "source_panel_configs": source_configs,
        "station_count": len(station_results),
        "station_equal_weight_mean_absolute_difference_f": station_equal_weight_mean_absolute_difference,
        "pooled": pooled,
        "stations": station_results,
        "daily": daily,
        "program_sha256": digest(Path(__file__)),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    try:
        config = json.loads(args.config.read_text(encoding="utf-8"))
        result = run(config)
        output = args.output or resolve(config["output"])
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_bytes(canonical(result))
    except (OSError, KeyError, ValueError, json.JSONDecodeError, LabelOperatorAuditError) as exc:
        print(f"ERROR: {exc}")
        return 2
    print(json.dumps({"verdict": result["verdict"], "station_count": result["station_count"], "compared_date_count": result["pooled"]["compared_date_count"]}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
