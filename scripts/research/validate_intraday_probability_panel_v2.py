"""Independently validate the causal KLAX Panel V2 pilot."""

from __future__ import annotations

import argparse
import bisect
import csv
import gzip
import hashlib
import json
import math
import os
import statistics
import sys
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo


ROOT = Path(__file__).resolve().parent.parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.research.settlement_window import settlement_event_date  # noqa: E402

DEFAULT_CONFIG = ROOT / "configs/intraday_probability_panel_v2_pilot.json"
DEFAULT_REPORT = (
    ROOT
    / "reports/research/intraday_probability_full_history_panel_v2"
    / "PANEL_VALIDATION_PILOT_V1.json"
)
MODELS = ("gefs", "gfs", "hrrr", "hrrr_supp")


class PanelValidationError(RuntimeError):
    """Raised when the materialized panel violates its independent contract."""


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()


def parse_utc(value: str) -> datetime:
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        raise PanelValidationError(f"naive UTC timestamp: {value}")
    return parsed.astimezone(timezone.utc)


def resolve_path(value: str) -> Path:
    path = Path(value)
    return path.resolve() if path.is_absolute() else (ROOT / path).resolve()


def canonical_json_bytes(value: Any) -> bytes:
    return (
        json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
        + "\n"
    ).encode("ascii")


def expected_dates(config: dict[str, Any]) -> list[str]:
    start = date.fromisoformat(str(config["event_date_start"]))
    end = date.fromisoformat(str(config["event_date_end"]))
    values = [
        (start + timedelta(days=offset)).isoformat()
        for offset in range((end - start).days + 1)
    ]
    if len(values) != int(config["expected_date_count"]):
        raise PanelValidationError("configured date count is inconsistent")
    return values


def verify_bound_file(path: Path, contract: dict[str, Any], name: str) -> None:
    if not path.is_file():
        raise PanelValidationError(f"{name} is missing")
    if path.stat().st_size != int(contract["bytes"]):
        raise PanelValidationError(f"{name} size mismatch")
    if file_sha256(path) != str(contract["sha256"]):
        raise PanelValidationError(f"{name} SHA-256 mismatch")


def load_cycle_catalog(
    path: Path, config: dict[str, Any]
) -> tuple[
    dict[str, dict[str, tuple[datetime, datetime, str]]],
    dict[str, list[datetime]],
    dict[str, list[str]],
]:
    station = str(config["station"])
    catalog: dict[str, dict[str, tuple[datetime, datetime, str]]] = defaultdict(dict)
    with gzip.open(path, "rt", encoding="utf-8", newline="") as handle:
        for line_number, row in enumerate(csv.DictReader(handle), start=2):
            model = row.get("model", "")
            if model not in MODELS or row.get("station") != station:
                raise PanelValidationError(
                    f"forecast identity mismatch at line {line_number}"
                )
            cycle = row["cycle_utc"]
            identity = (
                parse_utc(cycle),
                parse_utc(row["assumed_available_at_utc"]),
                row["source_grid_identity_sha256"],
            )
            existing = catalog[model].setdefault(cycle, identity)
            if existing != identity:
                raise PanelValidationError(
                    f"inconsistent forecast cycle identity for {model} {cycle}"
                )
    times: dict[str, list[datetime]] = {}
    names: dict[str, list[str]] = {}
    for model in MODELS:
        ordered = sorted((value[0], key) for key, value in catalog[model].items())
        times[model] = [item[0] for item in ordered]
        names[model] = [item[1] for item in ordered]
    return dict(catalog), times, names


def expected_cycle(
    catalog: dict[str, dict[str, tuple[datetime, datetime, str]]],
    times: dict[str, list[datetime]],
    names: dict[str, list[str]],
    model: str,
    decision: datetime,
    max_stale_hours: float,
) -> str:
    lower = decision - timedelta(hours=max_stale_hours)
    left = bisect.bisect_left(times[model], lower)
    right = bisect.bisect_right(times[model], decision)
    for position in range(right - 1, left - 1, -1):
        cycle = names[model][position]
        if catalog[model][cycle][1] <= decision:
            return cycle
    return ""


def load_observation_catalog(
    path: Path, config: dict[str, Any], dates: set[str]
) -> dict[str, list[dict[str, Any]]]:
    station = str(config["station"])
    by_date: dict[str, list[dict[str, Any]]] = defaultdict(list)
    with gzip.open(path, "rt", encoding="utf-8", newline="") as handle:
        for line_number, row in enumerate(csv.DictReader(handle), start=2):
            if row.get("station") != station:
                raise PanelValidationError(
                    f"observation station mismatch at line {line_number}"
                )
            observed = parse_utc(row["observation_time_utc"])
            available = parse_utc(row["assumed_available_at_utc"])
            event_date = settlement_event_date(observed, config)
            if event_date in dates:
                by_date[event_date].append(
                    {
                        "observed": observed,
                        "available": available,
                        "value": float(row["value"]),
                        "time": row["observation_time_utc"],
                        "available_text": row["assumed_available_at_utc"],
                        "product": row["source_product"],
                        "artifact_sha256": row["source_artifact_sha256"],
                        "certified": row["causal_availability_certified"],
                    }
                )
    for rows in by_date.values():
        rows.sort(key=lambda row: row["observed"])
    return dict(by_date)


def load_label_catalog(path: Path, station: str) -> dict[str, dict[str, str]]:
    labels: dict[str, dict[str, str]] = {}
    with gzip.open(path, "rt", encoding="utf-8", newline="") as handle:
        for line_number, row in enumerate(csv.DictReader(handle), start=2):
            if row.get("station") != station:
                raise PanelValidationError(f"label station mismatch at line {line_number}")
            event_date = row["event_local_date"]
            if event_date in labels:
                raise PanelValidationError(f"duplicate label date: {event_date}")
            labels[event_date] = row
    return labels


def optional_float(value: str) -> float | None:
    return float(value) if value != "" else None


def close(actual: str, expected: float | None, name: str) -> None:
    parsed = optional_float(actual)
    if parsed is None or expected is None:
        if parsed is not expected:
            raise PanelValidationError(f"{name} missingness mismatch")
        return
    if not math.isclose(parsed, expected, rel_tol=0.0, abs_tol=1e-9):
        raise PanelValidationError(f"{name} mismatch: {parsed} != {expected}")


def apply_observation_quality_policy(
    rows: list[dict[str, Any]], policy: dict[str, Any] | None
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Independently reconstruct the decision-time-causal quality rule."""
    if not policy:
        return rows, []
    if policy.get("policy_id") != "causal_isolated_spike_confirmation_v1":
        raise PanelValidationError("unknown observation quality policy")
    lookback = timedelta(minutes=float(policy["lookback_minutes"]))
    confirmation_window = timedelta(
        minutes=float(policy["confirmation_window_minutes"])
    )
    minimum_prior = int(policy["minimum_prior_observations"])
    deviation_limit = float(policy["deviation_from_prior_median_f"])
    confirmation_tolerance = float(policy["confirmation_tolerance_f"])
    accepted: list[dict[str, Any]] = []
    rejected: list[dict[str, Any]] = []
    for position, candidate in enumerate(rows):
        prior: list[float] = []
        lower = candidate["observed"] - lookback
        for prior_position in range(position - 1, -1, -1):
            row = rows[prior_position]
            if row["observed"] < lower:
                break
            prior.append(row["value"])
        if len(prior) < minimum_prior:
            accepted.append(candidate)
            continue
        deviation = abs(candidate["value"] - statistics.median(prior))
        if deviation <= deviation_limit:
            accepted.append(candidate)
            continue
        upper = candidate["observed"] + confirmation_window
        confirmed = False
        for later_position in range(position + 1, len(rows)):
            row = rows[later_position]
            if row["observed"] > upper:
                break
            if abs(row["value"] - candidate["value"]) <= confirmation_tolerance:
                confirmed = True
                break
        if confirmed:
            accepted.append(candidate)
        else:
            rejected.append(candidate)
    return accepted, rejected


def validate_panel(
    config: dict[str, Any], panel_path: Path, manifest_path: Path
) -> dict[str, Any]:
    if not manifest_path.is_file():
        raise PanelValidationError("panel manifest is missing")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if manifest.get("verdict") != "PASS":
        raise PanelValidationError("panel build manifest is not PASS")
    expected_config_sha = hashlib.sha256(canonical_json_bytes(config)).hexdigest()
    if manifest.get("config_canonical_sha256") != expected_config_sha:
        raise PanelValidationError("panel build config identity mismatch")
    output_contract = manifest.get("output", {})
    verify_bound_file(panel_path, output_contract, "panel output")
    if resolve_path(str(output_contract.get("path", ""))) != panel_path.resolve():
        raise PanelValidationError("panel output path does not match manifest")

    for name in ("forecast", "observations", "labels"):
        contract = config["inputs"][name]
        verify_bound_file(resolve_path(str(contract["path"])), contract, name)
        manifest_contract = {
            "bytes": resolve_path(str(contract["manifest_path"])).stat().st_size,
            "sha256": contract["manifest_sha256"],
        }
        verify_bound_file(
            resolve_path(str(contract["manifest_path"])),
            manifest_contract,
            f"{name} manifest",
        )

    dates = expected_dates(config)
    date_set = set(dates)
    station = str(config["station"])
    thresholds = [float(value) for value in config["materialized_thresholds_f"]]
    decision_times = list(config["decision_times_local"])
    station_tz = ZoneInfo(str(config["timezone"]))
    catalog, cycle_times, cycle_names = load_cycle_catalog(
        resolve_path(str(config["inputs"]["forecast"]["path"])), config
    )
    observations = load_observation_catalog(
        resolve_path(str(config["inputs"]["observations"]["path"])), config, date_set
    )
    labels = load_label_catalog(
        resolve_path(str(config["inputs"]["labels"]["path"])), station
    )

    expected_order: list[tuple[str, str, float]] = []
    for event_date in dates:
        for local_hm in decision_times:
            decision = datetime.combine(
                date.fromisoformat(event_date),
                datetime.strptime(local_hm, "%H:%M").time(),
                tzinfo=station_tz,
            ).astimezone(timezone.utc)
            expected_order.extend(
                (event_date, decision.strftime("%Y-%m-%dT%H:%M:%SZ"), threshold)
                for threshold in thresholds
            )

    row_count = 0
    missing_decisions: Counter[str] = Counter()
    decisions_with_observation_qc_exclusions = 0
    current_decision: tuple[str, str] | None = None
    first_threshold_row: dict[str, str] | None = None
    with gzip.open(panel_path, "rt", encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            if row_count >= len(expected_order):
                raise PanelValidationError("panel contains extra rows")
            event_date, expected_decision_text, expected_threshold = expected_order[row_count]
            key = (
                row.get("event_local_date", ""),
                row.get("decision_time_utc", ""),
                float(row.get("threshold_f", "nan")),
            )
            if key != (event_date, expected_decision_text, expected_threshold):
                raise PanelValidationError(f"panel key/order mismatch at row {row_count + 2}")
            if row.get("station") != station:
                raise PanelValidationError(f"panel station mismatch at row {row_count + 2}")
            decision = parse_utc(row["decision_time_utc"])
            threshold = float(row["threshold_f"])
            label = labels[event_date]
            label_max = float(label["settlement_max_temp_f"])
            if int(row["y_ge_threshold"]) != int(label_max >= threshold):
                raise PanelValidationError("threshold label mismatch")
            if row["label_max_temp_f"] != str(label_max):
                raise PanelValidationError("daily maximum label mismatch")
            if row["label_available_at_utc"] != label["label_available_at_utc"]:
                raise PanelValidationError("label availability identity mismatch")
            if int(row["label_available_by_decision"]) != 0:
                raise PanelValidationError("label is available by decision")
            if parse_utc(label["label_available_at_utc"]) <= decision:
                raise PanelValidationError("label timestamp leaks into decision")

            decision_key = (event_date, row["decision_time_utc"])
            if decision_key != current_decision:
                current_decision = decision_key
                first_threshold_row = row
                available = [
                    item
                    for item in observations.get(event_date, [])
                    if item["observed"] <= decision and item["available"] <= decision
                ]
                quality_available, quality_rejected = apply_observation_quality_policy(
                    available, config.get("observation_quality_policy")
                )
                fresh = [
                    item
                    for item in quality_available
                    if (decision - item["observed"]).total_seconds() / 3600.0
                    <= float(config["max_staleness_hours"]["asos"])
                ]
                expected_current = fresh[-1] if fresh else None
                expected_max = max(
                    (item["value"] for item in quality_available), default=None
                )
                close(row["current_temp_f"], expected_current["value"] if expected_current else None, "current temperature")
                close(row["max_temp_so_far_f"], expected_max, "maximum temperature so far")
                if config.get("observation_quality_policy"):
                    if int(row.get("observation_qc_excluded_count", "-1")) != len(
                        quality_rejected
                    ):
                        raise PanelValidationError(
                            "observation QC exclusion count mismatch"
                        )
                if quality_rejected:
                    decisions_with_observation_qc_exclusions += 1
                expected_time = expected_current["time"] if expected_current else ""
                if row["current_observation_time_utc"] != expected_time:
                    raise PanelValidationError("current observation selection mismatch")
                if expected_current:
                    if (
                        row["current_observation_assumed_available_at_utc"]
                        != expected_current["available_text"]
                        or row["current_observation_source_product"]
                        != expected_current["product"]
                        or row["current_observation_source_artifact_sha256"]
                        != expected_current["artifact_sha256"]
                    ):
                        raise PanelValidationError("current observation lineage mismatch")

                for model in MODELS:
                    expected = expected_cycle(
                        catalog,
                        cycle_times,
                        cycle_names,
                        model,
                        decision,
                        float(config["max_staleness_hours"][model]),
                    )
                    selected = row[f"{model}_selected_cycle_utc"]
                    if selected != expected:
                        raise PanelValidationError(
                            f"{model} selected cycle mismatch at {decision_key}"
                        )
                    expected_grid = catalog[model][expected][2] if expected else ""
                    if row[f"{model}_selected_grid_identity_sha256"] != expected_grid:
                        raise PanelValidationError(f"{model} grid lineage mismatch")
                    if int(row[f"is_missing_{model}"]) == int(bool(expected)):
                        raise PanelValidationError(f"{model} missing flag mismatch")
                    if not expected:
                        missing_decisions[model] += 1
                if not expected_current:
                    missing_decisions["asos"] += 1
            else:
                assert first_threshold_row is not None
                invariant_fields = [
                    "current_temp_f",
                    "max_temp_so_far_f",
                    "hrrr_selected_cycle_utc",
                    "hrrr_supp_selected_cycle_utc",
                    "gfs_selected_cycle_utc",
                    "gefs_selected_cycle_utc",
                    "label_max_temp_f",
                ]
                if config.get("observation_quality_policy"):
                    invariant_fields.append("observation_qc_excluded_count")
                if any(row[field] != first_threshold_row[field] for field in invariant_fields):
                    raise PanelValidationError("threshold-independent field changed")
            row_count += 1

    if row_count != len(expected_order):
        raise PanelValidationError(
            f"panel row count mismatch: expected {len(expected_order)}, got {row_count}"
        )
    if row_count != int(manifest.get("row_count", -1)):
        raise PanelValidationError("manifest row count mismatch")
    if manifest.get("observation_quality_policy") != config.get(
        "observation_quality_policy"
    ):
        raise PanelValidationError("observation quality policy mismatch")
    default_qc_count = -1 if config.get("observation_quality_policy") else 0
    recorded_qc_count = int(
        manifest.get("decisions_with_observation_qc_exclusions", default_qc_count)
    )
    if recorded_qc_count != decisions_with_observation_qc_exclusions:
        raise PanelValidationError("observation QC decision count mismatch")
    report = {
        "schema_version": 1,
        "validation_id": f"{config['panel_id']}_validation_v1",
        "verdict": "PASS",
        "config_canonical_sha256": expected_config_sha,
        "panel_manifest_sha256": file_sha256(manifest_path),
        "validator_program_sha256": file_sha256(Path(__file__).resolve()),
        "panel_sha256": file_sha256(panel_path),
        "panel_bytes": panel_path.stat().st_size,
        "row_count": row_count,
        "unique_decision_count": len(dates) * len(decision_times),
        "date_count": len(dates),
        "threshold_count": len(thresholds),
        "missing_decisions_by_source": dict(sorted(missing_decisions.items())),
        "decisions_with_observation_qc_exclusions": (
            decisions_with_observation_qc_exclusions
        ),
        "checks": [
            "exact input and producer-manifest identities",
            "exact panel output identity and deterministic key order",
            "unique complete date/decision/threshold surface",
            "latest assumed-available forecast cycle under staleness cap",
            "latest assumed-available observation and observation lineage",
            "same-day maximum from only assumed-available observations",
            "independent decision-time reconstruction of observation spike QC",
            "threshold label recomputation with no same-day label availability",
            "threshold-independent feature consistency",
        ],
    }
    return report


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument("--panel", type=Path)
    parser.add_argument("--manifest", type=Path)
    parser.add_argument("--report", type=Path, default=DEFAULT_REPORT)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    try:
        config = json.loads(args.config.read_text(encoding="utf-8"))
        panel = args.panel or resolve_path(str(config["output"]["panel_path"]))
        manifest = args.manifest or resolve_path(
            str(config["output"]["manifest_path"])
        )
        report = validate_panel(config, panel, manifest)
        args.report.parent.mkdir(parents=True, exist_ok=True)
        temporary = args.report.with_name(args.report.name + ".tmp")
        temporary.write_bytes(canonical_json_bytes(report))
        os.replace(temporary, args.report)
    except (OSError, KeyError, ValueError, json.JSONDecodeError, PanelValidationError) as exc:
        print(f"ERROR: {exc}")
        return 2
    print(
        f"PASS: independently validated {report['row_count']} panel rows "
        f"({report['panel_sha256']})"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
