"""Compare bound panel observation-stream daily maxima with ACIS labels."""

from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import json
import math
from collections import Counter, defaultdict
from datetime import date, datetime, time, timezone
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


def parse_timestamp(timestamp: str) -> datetime:
    parsed = datetime.fromisoformat(timestamp.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        raise LabelOperatorAuditError("naive observation timestamp")
    return parsed.astimezone(timezone.utc)


def local_date(timestamp: str, timezone_name: str) -> str:
    return parse_timestamp(timestamp).astimezone(ZoneInfo(timezone_name)).date().isoformat()


def expected_civil_hours(day: str, timezone_name: str) -> set[int]:
    """Return local clock hours that exist on a civil date, including DST dates."""
    timezone_value = ZoneInfo(timezone_name)
    day_value = date.fromisoformat(day)
    expected: set[int] = set()
    for hour in range(24):
        naive = datetime.combine(day_value, time(hour=hour))
        for fold in (0, 1):
            candidate = naive.replace(tzinfo=timezone_value, fold=fold)
            roundtrip = candidate.astimezone(timezone.utc).astimezone(timezone_value)
            if roundtrip.replace(tzinfo=None) == naive:
                expected.add(hour)
                break
    return expected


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


def load_station(
    panel: dict[str, Any], comparison: dict[str, Any]
) -> tuple[dict[str, dict[str, Any]], dict[str, float]]:
    station = panel["station"]
    timezone_name = panel["timezone"]
    observation_path = verify_input(panel["inputs"]["observations"], f"{station} observations")
    label_path = verify_input(panel["inputs"]["labels"], f"{station} labels")
    values: dict[str, dict[datetime, dict[str, Any]]] = defaultdict(dict)
    with gzip.open(observation_path, "rt", encoding="utf-8", newline="") as handle:
        for number, row in enumerate(csv.DictReader(handle), start=2):
            if row["station"] != station or row["variable"] != "temperature_2m":
                raise LabelOperatorAuditError(f"{station} substituted observation at row {number}")
            value = float(row["value"])
            if not math.isfinite(value):
                raise LabelOperatorAuditError(f"{station} nonfinite observation at row {number}")
            timestamp = parse_timestamp(row["observation_time_utc"])
            day = timestamp.astimezone(ZoneInfo(timezone_name)).date().isoformat()
            prior = values[day].get(timestamp)
            current = {
                "value": value,
                "source_product": row["source_product"],
                "source_quality_flag": row["source_quality_flag"],
                "source_artifact_path": row["source_artifact_path"],
                "source_artifact_sha256": row["source_artifact_sha256"],
            }
            if prior is not None and prior["value"] != value:
                raise LabelOperatorAuditError(
                    f"{station} conflicting observation at {row['observation_time_utc']}"
                )
            values[day][timestamp] = current
    coverage = comparison["coverage_rule"]
    maximum_gap = float(coverage["maximum_consecutive_observation_gap_minutes"])
    spike_gap = float(
        comparison["suspect_isolated_maximum_rule"]
        ["maximum_minus_second_highest_greater_than_f"]
    )
    observations: dict[str, dict[str, Any]] = {}
    timezone_value = ZoneInfo(timezone_name)
    for day, timestamp_values in values.items():
        timestamps = sorted(timestamp_values)
        day_values = [timestamp_values[value]["value"] for value in timestamps]
        ordered_values = sorted(day_values, reverse=True)
        maximum_f = ordered_values[0]
        maximum_timestamp = min(
            value
            for value in timestamps
            if timestamp_values[value]["value"] == maximum_f
        )
        maximum_record = timestamp_values[maximum_timestamp]
        observed_hours = {
            value.astimezone(timezone_value).hour for value in timestamps
        }
        expected_hours = expected_civil_hours(day, timezone_name)
        gaps = [
            (right - left).total_seconds() / 60.0
            for left, right in zip(timestamps, timestamps[1:])
        ]
        maximum_observation_gap = max(gaps, default=math.inf)
        max_minus_second = (
            ordered_values[0] - ordered_values[1]
            if len(ordered_values) >= 2
            else math.inf
        )
        observations[day] = {
            "maximum_f": maximum_f,
            "maximum_observation_time_utc": maximum_timestamp.strftime(
                "%Y-%m-%dT%H:%M:%SZ"
            ),
            "maximum_source_product": maximum_record["source_product"],
            "maximum_source_quality_flag": maximum_record["source_quality_flag"],
            "maximum_source_artifact_path": maximum_record["source_artifact_path"],
            "maximum_source_artifact_sha256": maximum_record[
                "source_artifact_sha256"
            ],
            "observation_count": len(timestamps),
            "observed_civil_hour_count": len(observed_hours),
            "expected_civil_hour_count": len(expected_hours),
            "maximum_consecutive_observation_gap_minutes": maximum_observation_gap,
            "coverage_eligible": expected_hours <= observed_hours
            and maximum_observation_gap <= maximum_gap,
            "maximum_minus_second_highest_f": max_minus_second,
            "suspect_isolated_maximum": max_minus_second > spike_gap,
            "source_product_counts": dict(sorted(Counter(
                record["source_product"] for record in timestamp_values.values()
            ).items())),
        }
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
    if not rows:
        raise LabelOperatorAuditError("comparison scope contains no dates")
    differences = np.asarray([row["observation_minus_acis_f"] for row in rows])
    threshold_disagreements = np.asarray([row["integer_threshold_disagreement_count"] for row in rows])
    signs = Counter(
        "observation_higher" if value > 0 else "observation_lower" if value < 0 else "equal"
        for value in differences
    )
    absolute = np.abs(differences)
    return {
        "compared_date_count": len(rows),
        "observation_higher_date_count": signs["observation_higher"],
        "equal_date_count": signs["equal"],
        "observation_lower_date_count": signs["observation_lower"],
        "mean_observation_minus_acis_f": float(np.mean(differences)),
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
        observations, labels = load_station(panel, config["comparison"])
        common = sorted(set(observations) & set(labels))
        if not common:
            raise LabelOperatorAuditError(f"{station} has no comparable dates")
        rows = []
        for day in common:
            observation = observations[day]
            observation_maximum = observation["maximum_f"]
            acis = labels[day]
            disagreements = sum(
                (observation_maximum >= threshold) != (acis >= threshold)
                for threshold in range(start, end + 1)
            )
            rows.append({
                "station": station,
                "event_local_date": day,
                "panel_observation_stream_max_f": observation_maximum,
                "acis_daily_max_f": acis,
                "observation_minus_acis_f": observation_maximum - acis,
                "integer_threshold_disagreement_count": disagreements,
                "maximum_observation_time_utc": observation[
                    "maximum_observation_time_utc"
                ],
                "maximum_source_product": observation["maximum_source_product"],
                "maximum_source_quality_flag": observation[
                    "maximum_source_quality_flag"
                ],
                "maximum_source_artifact_path": observation[
                    "maximum_source_artifact_path"
                ],
                "maximum_source_artifact_sha256": observation[
                    "maximum_source_artifact_sha256"
                ],
                "observation_count": observation["observation_count"],
                "observed_civil_hour_count": observation["observed_civil_hour_count"],
                "expected_civil_hour_count": observation["expected_civil_hour_count"],
                "maximum_consecutive_observation_gap_minutes": observation[
                    "maximum_consecutive_observation_gap_minutes"
                ],
                "coverage_eligible": observation["coverage_eligible"],
                "maximum_minus_second_highest_f": observation[
                    "maximum_minus_second_highest_f"
                ],
                "suspect_isolated_maximum": observation[
                    "suspect_isolated_maximum"
                ],
                "source_product_counts": observation["source_product_counts"],
            })
        coverage_rows = [row for row in rows if row["coverage_eligible"]]
        quality_rows = [
            row for row in coverage_rows if not row["suspect_isolated_maximum"]
        ]
        station_results[station] = {
            "all_comparable_dates": summarize(rows),
            "coverage_eligible_dates": summarize(coverage_rows),
            "quality_screened_dates": summarize(quality_rows),
            "coverage_excluded_date_count": len(rows) - len(coverage_rows),
            "suspect_isolated_maximum_date_count": sum(
                row["suspect_isolated_maximum"] for row in coverage_rows
            ),
            "observation_only_date_count": len(set(observations) - set(labels)),
            "label_only_date_count": len(set(labels) - set(observations)),
        }
        daily.extend(rows)
        source_configs[station] = {"path": contract["path"], "sha256": contract["sha256"]}
    pooled_coverage = [row for row in daily if row["coverage_eligible"]]
    pooled_quality = [
        row for row in pooled_coverage if not row["suspect_isolated_maximum"]
    ]
    pooled = {
        "all_comparable_dates": summarize(daily),
        "coverage_eligible_dates": summarize(pooled_coverage),
        "quality_screened_dates": summarize(pooled_quality),
    }
    station_equal_weight_mean_absolute_difference = float(
        np.mean([
            value["quality_screened_dates"]["mean_absolute_difference_f"]
            for value in station_results.values()
        ])
    )
    return {
        "schema_version": 2,
        "audit_id": config["audit_id"],
        "verdict": "PASS",
        "finding": (
            "OBSERVATION_AND_LABEL_OPERATORS_DIFFER"
            if pooled["quality_screened_dates"]
            ["dates_with_any_integer_threshold_disagreement"]
            else "NO_INTEGER_THRESHOLD_DISAGREEMENT_OBSERVED"
        ),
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
    print(json.dumps({
        "verdict": result["verdict"],
        "finding": result["finding"],
        "station_count": result["station_count"],
        "quality_screened_date_count": result["pooled"]
        ["quality_screened_dates"]["compared_date_count"],
    }))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
