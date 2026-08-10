"""Fail-closed evaluation of the pre-registered NOAA-native NBM feature.

The policy schema is deliberately explicit. ``scheduled_station_dates`` must
contain one row for every frozen station/date and each row must contain:

{
  "station": "KATL",
  "target_date": "2023-02-02",
  "decision_time_utc": "...Z",
  "models": {
    "hrrr_conus": {
      "cycle_utc": "...Z",
      "expected_valid_times_utc": ["...Z", "...Z"]
    },
    "gfs_025": {...},
    "nbm_core_v4": {...}
  }
}

Forecast inputs are local files only. The evaluator never performs network
requests and never reads market data. It verifies the source certificates
preserved by the collectors before using a temperature value.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import re
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence
from urllib.parse import urlparse
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd


ROOT = Path(__file__).resolve().parent.parent.parent
DEFAULT_POLICY = ROOT / "configs" / "nbm_native_feature_v1.json"
DEFAULT_OUTPUT = ROOT / "reports" / "research" / "nbm_native_feature"

MODELS = ("hrrr_conus", "gfs_025", "nbm_core_v4")
BASELINE_WEIGHTS = {"hrrr_conus": 0.5, "gfs_025": 0.5, "nbm_core_v4": 0.0}
CANDIDATE_WEIGHTS = {
    "hrrr_conus": 0.375,
    "gfs_025": 0.375,
    "nbm_core_v4": 0.25,
}
FROZEN_STATIONS = {
    "KATL": {
        "timezone": "America/New_York",
        "lat": 33.6407,
        "lon": -84.4277,
        "lcd_station_id": "USW00013874",
    },
    "KDEN": {
        "timezone": "America/Denver",
        "lat": 39.8561,
        "lon": -104.6737,
        "lcd_station_id": "USW00003017",
    },
    "KLAX": {
        "timezone": "America/Los_Angeles",
        "lat": 33.9425,
        "lon": -118.4081,
        "lcd_station_id": "USW00023174",
    },
}
SEALED_STATIONS = {
    "KAUS",
    "KMDW",
    "KDFW",
    "KLAS",
    "KMSP",
    "KMSY",
    "KOKC",
    "KSAT",
}
NBM_V41_START = datetime(2023, 1, 17, 12, tzinfo=timezone.utc)
NBM_V42_START = datetime(2024, 5, 15, 12, tzinfo=timezone.utc)
LATENCY_MARGIN = timedelta(minutes=15)
BOOTSTRAP_DRAWS = 100_000
BOOTSTRAP_SEED = 20_260_726
BLOCK_LENGTH = 7
ALPHA = 0.05
MIN_COMPLETE_DATES = 114
MIN_COMPLETE_ROWS = 342
MIN_ABSOLUTE_IMPROVEMENT_F = 0.10
MIN_RELATIVE_IMPROVEMENT_PCT = 2.0
MIN_IMPROVED_STATIONS = 2
MAX_STATION_DEGRADATION_F = 0.10
RIDGE_ALPHA = 1.0
RIDGE_TRAIN_WINDOW = 60
RIDGE_MIN_HISTORY = 40
RIDGE_MIN_OUTCOME_LAG = timedelta(hours=24)
RIDGE_MIN_PREDICTION_DATES = MIN_COMPLETE_DATES - RIDGE_MIN_HISTORY
RIDGE_MIN_PREDICTION_ROWS = RIDGE_MIN_PREDICTION_DATES * len(FROZEN_STATIONS)
RIDGE_BASELINE_FEATURES = ("hrrr_daily_max_f", "gfs_daily_max_f")
RIDGE_CANDIDATE_FEATURES = (
    "hrrr_daily_max_f",
    "gfs_daily_max_f",
    "nbm_daily_max_f",
)

_HASH_RE = re.compile(r"^[0-9a-f]{64}$")
_RANGE_RE = re.compile(r"^(\d+)-(\d+)$")
_CONTENT_RANGE_RE = re.compile(r"^bytes (\d+)-(\d+)/(\d+)$")
_MARKET_FIELD_RE = re.compile(
    r"(?:^|_)(?:kalshi|ticker|price|bid|ask|candle|order_?book|volume|"
    r"open_?interest|settlement_?value|expiration_?value|pnl|profit|fee|"
    r"trade|fill|contract)(?:_|$)",
    re.IGNORECASE,
)
_PLACEHOLDER_HASHES = {"", "pending", "tbd", "to_be_filled", "none", "null"}


class EvaluationError(RuntimeError):
    """The lock or an input is structurally unsafe to evaluate."""


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def normalized_text_sha256(path: Path) -> str:
    text = path.read_text(encoding="utf-8").replace("\r\n", "\n")
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def parse_utc(value: Any, *, field: str) -> datetime:
    if value is None or str(value).strip() == "":
        raise ValueError(f"missing {field}")
    parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        raise ValueError(f"{field} lacks a UTC offset")
    parsed = parsed.astimezone(timezone.utc)
    return parsed


def iso_utc(value: datetime) -> str:
    return value.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def frozen_dates() -> list[str]:
    days = (2, 5, 8, 11, 14, 17, 20, 23, 26, 28)
    values: list[str] = []
    for month_start in pd.period_range("2023-02", "2024-01", freq="M"):
        values.extend(
            date(month_start.year, month_start.month, day).isoformat()
            for day in days
        )
    return values


def expected_local_valid_times(target_date: str, timezone_name: str) -> list[str]:
    local_zone = ZoneInfo(timezone_name)
    start_local = datetime.fromisoformat(target_date).replace(tzinfo=local_zone)
    end_local = (
        datetime.fromisoformat(target_date) + timedelta(days=1)
    ).replace(tzinfo=local_zone)
    start_utc = start_local.astimezone(timezone.utc)
    end_utc = end_local.astimezone(timezone.utc)
    count = int((end_utc - start_utc).total_seconds() // 3600)
    return [iso_utc(start_utc + timedelta(hours=offset)) for offset in range(count)]


def expected_decision_time(target_date: str, timezone_name: str) -> str:
    local_zone = ZoneInfo(timezone_name)
    next_midnight = (
        datetime.fromisoformat(target_date) + timedelta(days=1)
    ).replace(tzinfo=local_zone)
    return iso_utc(next_midnight.astimezone(timezone.utc) - timedelta(hours=24))


def target_day_end_utc(target_date: str, timezone_name: str) -> datetime:
    """Return the UTC instant when a station's target local day has ended."""

    try:
        local_date = date.fromisoformat(target_date)
        zone = ZoneInfo(timezone_name)
    except (TypeError, ValueError, KeyError) as exc:
        raise EvaluationError(
            f"cannot derive target outcome availability for "
            f"{target_date!r}/{timezone_name!r}"
        ) from exc
    local_end = datetime.combine(
        local_date + timedelta(days=1),
        datetime.min.time(),
        tzinfo=zone,
    )
    return local_end.astimezone(timezone.utc)


def _weights(policy: Mapping[str, Any], name: str) -> Mapping[str, Any] | None:
    direct = policy.get(f"{name}_weights")
    if isinstance(direct, Mapping):
        return direct
    formulas = policy.get("formulas")
    if isinstance(formulas, Mapping):
        item = formulas.get(name)
        if isinstance(item, Mapping):
            nested = item.get("weights")
            return nested if isinstance(nested, Mapping) else item
    return None


def _number(policy: Mapping[str, Any], keys: Sequence[str], default: Any = None) -> Any:
    sources: list[Mapping[str, Any]] = [policy]
    for section in ("inference", "gates", "coverage_gates"):
        value = policy.get(section)
        if isinstance(value, Mapping):
            sources.append(value)
    for source in sources:
        for key in keys:
            if key in source:
                return source[key]
    return default


def verify_lock_hashes(policy: Mapping[str, Any], policy_path: Path) -> dict[str, str]:
    """Verify every populated hash in the lock.

    Placeholder values are allowed while the lock is being assembled. Once a
    value is a 64-character digest it is mandatory and any mismatch is fatal.
    """

    observed: dict[str, str] = {}
    maps = (
        ("immutable_input_hashes_sha256", file_sha256),
        ("source_hashes_sha256", file_sha256),
        ("implementation_hashes_sha256", file_sha256),
        ("source_hashes_normalized_sha256", normalized_text_sha256),
        ("implementation_hashes_normalized_sha256", normalized_text_sha256),
        ("lock_hashes", file_sha256),
    )
    for field, hasher in maps:
        raw = policy.get(field, {})
        if raw is None:
            continue
        if not isinstance(raw, Mapping):
            raise EvaluationError(f"{field} must be an object")
        for relative, expected_raw in raw.items():
            expected = str(expected_raw).strip().lower()
            if expected in _PLACEHOLDER_HASHES:
                continue
            if not _HASH_RE.fullmatch(expected):
                raise EvaluationError(f"malformed populated hash for {relative}")
            path = Path(relative)
            if not path.is_absolute():
                path = ROOT / path
            if not path.is_file():
                raise EvaluationError(f"hashed lock source is missing: {path}")
            actual = hasher(path)
            observed[str(relative)] = actual
            if actual != expected:
                raise EvaluationError(
                    f"lock hash mismatch for {relative}: expected {expected}, got {actual}"
                )

    design_hash = policy.get("design_sha256")
    if design_hash is not None:
        expected = str(design_hash).strip().lower()
        if expected not in _PLACEHOLDER_HASHES:
            if not _HASH_RE.fullmatch(expected):
                raise EvaluationError("malformed populated design_sha256")
            design_path = Path(
                policy.get(
                    "design_path",
                    "reports/research/nbm_native_feature/RESEARCH_DESIGN.md",
                )
            )
            if not design_path.is_absolute():
                design_path = ROOT / design_path
            actual = file_sha256(design_path)
            observed[str(design_path)] = actual
            if actual != expected:
                raise EvaluationError(
                    f"design hash mismatch: expected {expected}, got {actual}"
                )
    observed[str(policy_path)] = file_sha256(policy_path)
    return observed


def verify_policy(policy: Mapping[str, Any], policy_path: Path) -> tuple[list[dict[str, Any]], dict[str, str]]:
    if policy.get("name") != "nbm_native_feature_v1":
        raise EvaluationError("policy name must be nbm_native_feature_v1")
    if int(policy.get("policy_count", 1)) != 1:
        raise EvaluationError("exactly one candidate is permitted")

    for label, expected in (
        ("baseline", BASELINE_WEIGHTS),
        ("candidate", CANDIDATE_WEIGHTS),
    ):
        actual = _weights(policy, label)
        if actual is None or set(actual) != set(expected):
            raise EvaluationError(f"{label} weights do not match the frozen formula")
        if any(
            not math.isclose(float(actual[key]), value, abs_tol=1e-12)
            for key, value in expected.items()
        ):
            raise EvaluationError(f"{label} weights do not match the frozen formula")

    constants = (
        (("bootstrap_draws", "draws", "inference_draws"), BOOTSTRAP_DRAWS),
        (("bootstrap_seed", "seed"), BOOTSTRAP_SEED),
        (("block_length", "block_length_dates"), BLOCK_LENGTH),
        (("alpha",), ALPHA),
        (("minimum_complete_dates", "min_complete_dates"), MIN_COMPLETE_DATES),
        (("minimum_complete_rows", "min_complete_rows"), MIN_COMPLETE_ROWS),
        (
            ("minimum_absolute_improvement_f", "min_absolute_improvement_f"),
            MIN_ABSOLUTE_IMPROVEMENT_F,
        ),
        (
            ("minimum_relative_improvement_pct", "min_relative_improvement_pct"),
            MIN_RELATIVE_IMPROVEMENT_PCT,
        ),
        (("minimum_improved_stations", "min_improved_stations"), MIN_IMPROVED_STATIONS),
        (
            ("maximum_station_degradation_f", "max_station_degradation_f"),
            MAX_STATION_DEGRADATION_F,
        ),
        (("latency_margin_minutes",), 15),
    )
    for keys, expected in constants:
        actual = _number(policy, keys)
        if actual is None or not math.isclose(float(actual), float(expected), abs_tol=1e-12):
            raise EvaluationError(
                f"frozen setting {keys[0]} must be {expected!r}, got {actual!r}"
            )

    ridge = policy.get("rolling_ridge")
    if not isinstance(ridge, Mapping):
        raise EvaluationError("rolling_ridge must be an object")
    ridge_exact = {
        "fit_scope": "separate_per_station",
        "outcome_availability_timestamp": (
            "UTC(local midnight immediately after training target date)"
        ),
        "outcome_eligibility_gate": (
            "outcome_available_at_utc + 24 hours <= prediction decision_time_utc"
        ),
        "role": "decisive",
        "standardization": "training_window_population_statistics",
        "target_date_gate": "training target_date < prediction target_date",
    }
    for key, expected in ridge_exact.items():
        if ridge.get(key) != expected:
            raise EvaluationError(
                f"frozen rolling-Ridge setting {key} must be {expected!r}"
            )
    ridge_booleans = {
        "intercept": True,
        "alpha_tuning_permitted": False,
        "common_training_rows_required": True,
    }
    for key, expected in ridge_booleans.items():
        if ridge.get(key) is not expected:
            raise EvaluationError(
                f"frozen rolling-Ridge setting {key} must be {expected!r}"
            )
    ridge_numbers = {
        "alpha": RIDGE_ALPHA,
        "training_window_observations": RIDGE_TRAIN_WINDOW,
        "minimum_history_observations": RIDGE_MIN_HISTORY,
        "minimum_outcome_availability_lag_hours": (
            RIDGE_MIN_OUTCOME_LAG.total_seconds() / 3600
        ),
        "standardization_ddof": 0,
        "expected_prediction_dates_if_complete": (
            len(frozen_dates()) - RIDGE_MIN_HISTORY
        ),
        "minimum_prediction_dates": RIDGE_MIN_PREDICTION_DATES,
        "minimum_prediction_rows": RIDGE_MIN_PREDICTION_ROWS,
    }
    for key, expected in ridge_numbers.items():
        actual = ridge.get(key)
        if actual is None or not math.isclose(
            float(actual), float(expected), abs_tol=1e-12
        ):
            raise EvaluationError(
                f"frozen rolling-Ridge setting {key} must be {expected!r}, "
                f"got {actual!r}"
            )
    for key, expected in (
        ("baseline_features", RIDGE_BASELINE_FEATURES),
        ("candidate_features", RIDGE_CANDIDATE_FEATURES),
    ):
        actual = ridge.get(key)
        if not isinstance(actual, list) or tuple(actual) != expected:
            raise EvaluationError(
                f"frozen rolling-Ridge setting {key} must be {list(expected)!r}"
            )
    fixed_formulas = policy.get("fixed_formulas")
    if isinstance(fixed_formulas, Mapping):
        if fixed_formulas.get("role") != "diagnostic_only_not_decisive":
            raise EvaluationError("fixed-formula screen must remain diagnostic")
        if fixed_formulas.get("coefficient_training_permitted") is not False:
            raise EvaluationError(
                "fixed-formula diagnostic cannot estimate coefficients"
            )

    stations = policy.get("stations")
    if not isinstance(stations, Mapping) or set(stations) != set(FROZEN_STATIONS):
        raise EvaluationError("policy must contain exactly KATL, KDEN, and KLAX")
    if set(stations) & SEALED_STATIONS:
        raise EvaluationError("sealed geographic station entered NBM development")
    for station, expected in FROZEN_STATIONS.items():
        actual = stations[station]
        if not isinstance(actual, Mapping):
            raise EvaluationError(f"station metadata missing for {station}")
        if actual.get("timezone") != expected["timezone"]:
            raise EvaluationError(f"timezone mismatch for {station}")
        if actual.get("lcd_station_id") != expected["lcd_station_id"]:
            raise EvaluationError(f"LCD station identifier mismatch for {station}")
        for coordinate in ("lat", "lon"):
            if not math.isclose(
                float(actual.get(coordinate, math.nan)),
                float(expected[coordinate]),
                abs_tol=1e-6,
            ):
                raise EvaluationError(f"{coordinate} mismatch for {station}")

    raw_schedule = policy.get("scheduled_station_dates", policy.get("schedule"))
    if not isinstance(raw_schedule, list):
        panel = policy.get("panel")
        jobs = [
            *policy.get("nbm_jobs", []),
            *policy.get("comparator_jobs", []),
        ]
        if isinstance(panel, list) and all(
            isinstance(job, Mapping) for job in jobs
        ):
            jobs_by_id = {
                str(job.get("job_id")): job
                for job in jobs
                if str(job.get("job_id", "")).strip()
            }
            converted: list[dict[str, Any]] = []
            for row in panel:
                if not isinstance(row, Mapping):
                    raise EvaluationError("panel rows must be objects")
                ids = row.get("model_job_ids")
                if not isinstance(ids, Mapping) or set(ids) != set(MODELS):
                    raise EvaluationError(
                        "panel model_job_ids must specify all frozen models"
                    )
                models: dict[str, dict[str, Any]] = {}
                for model in MODELS:
                    job_id = str(ids[model])
                    if job_id not in jobs_by_id:
                        raise EvaluationError(
                            f"panel references missing job {job_id}"
                        )
                    job = jobs_by_id[job_id]
                    if str(job.get("model")) != model:
                        raise EvaluationError(
                            f"job model mismatch for {job_id}"
                        )
                    models[model] = {
                        "cycle_utc": job.get("cycle_utc"),
                        "expected_valid_times_utc": job.get(
                            "expected_valid_times_utc"
                        ),
                    }
                converted.append(
                    {
                        "station": row.get("station"),
                        "target_date": row.get("target_date_local"),
                        "decision_time_utc": row.get("decision_time_utc"),
                        "models": models,
                    }
                )
            raw_schedule = converted
    if not isinstance(raw_schedule, list):
        raise EvaluationError("scheduled_station_dates must be an array")
    expected_keys = {
        (station, target_date)
        for target_date in frozen_dates()
        for station in FROZEN_STATIONS
    }
    schedule: list[dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()
    for raw in raw_schedule:
        if not isinstance(raw, Mapping):
            raise EvaluationError("schedule rows must be objects")
        station = str(raw.get("station", ""))
        target_date = str(raw.get("target_date", raw.get("date", "")))
        key = (station, target_date)
        if key in seen:
            raise EvaluationError(f"duplicate schedule row {key}")
        seen.add(key)
        if key not in expected_keys:
            raise EvaluationError(f"unexpected schedule row {key}")
        decision = iso_utc(parse_utc(raw.get("decision_time_utc"), field="decision_time_utc"))
        expected_decision = expected_decision_time(
            target_date, FROZEN_STATIONS[station]["timezone"]
        )
        if decision != expected_decision:
            raise EvaluationError(
                f"decision time mismatch for {key}: {decision} != {expected_decision}"
            )
        models = raw.get("models")
        if not isinstance(models, Mapping) or set(models) != set(MODELS):
            raise EvaluationError(f"{key} must specify exactly {MODELS}")
        canonical_models: dict[str, dict[str, Any]] = {}
        local_times = expected_local_valid_times(
            target_date, FROZEN_STATIONS[station]["timezone"]
        )
        for model in MODELS:
            spec = models[model]
            if not isinstance(spec, Mapping):
                raise EvaluationError(f"invalid {model} schedule for {key}")
            cycle = parse_utc(spec.get("cycle_utc"), field=f"{model}.cycle_utc")
            valid_raw = spec.get("expected_valid_times_utc")
            if not isinstance(valid_raw, list):
                raise EvaluationError(f"missing expected valid times for {key}/{model}")
            valid_times = [
                iso_utc(parse_utc(value, field=f"{model}.expected_valid_times_utc"))
                for value in valid_raw
            ]
            if valid_times != local_times:
                raise EvaluationError(
                    f"valid-hour schedule is not the complete local day for {key}/{model}"
                )
            if cycle >= min(parse_utc(value, field="valid_time") for value in valid_times):
                raise EvaluationError(f"cycle does not precede local day for {key}/{model}")
            if model == "gfs_025" and cycle.hour not in {0, 6, 12, 18}:
                raise EvaluationError(f"invalid GFS cycle hour for {key}")
            if model == "nbm_core_v4":
                if cycle.hour not in {1, 7, 13, 19}:
                    raise EvaluationError(f"invalid NBM full cycle hour for {key}")
                if not NBM_V41_START <= cycle < NBM_V42_START:
                    raise EvaluationError(f"NBM cycle outside v4.1 for {key}")
            canonical_models[model] = {
                "cycle_utc": iso_utc(cycle),
                "expected_valid_times_utc": valid_times,
            }
        schedule.append(
            {
                "station": station,
                "target_date": target_date,
                "decision_time_utc": decision,
                "models": canonical_models,
            }
        )
    missing = expected_keys - seen
    if missing:
        raise EvaluationError(f"schedule is missing {len(missing)} frozen station-dates")
    if any("2026-04-01" <= row["target_date"] <= "2026-06-30" for row in schedule):
        raise EvaluationError("sealed April-June 2026 dates entered development")
    schedule.sort(key=lambda row: (row["target_date"], row["station"]))
    return schedule, verify_lock_hashes(policy, policy_path)


def _read_jsonl(path: Path) -> tuple[list[dict[str, Any]], set[str]]:
    rows: list[dict[str, Any]] = []
    fields: set[str] = set()
    with path.open(encoding="utf-8") as handle:
        for line_number, line in enumerate(handle, start=1):
            if not line.strip():
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError as exc:
                raise EvaluationError(f"invalid JSON at {path}:{line_number}") from exc
            if not isinstance(row, dict):
                raise EvaluationError(f"non-object JSON at {path}:{line_number}")
            rows.append(row)
            fields.update(map(str, row))
    return rows, fields


def _read_csv(path: Path) -> tuple[list[dict[str, Any]], set[str]]:
    with path.open(encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        fields = set(reader.fieldnames or [])
        return [dict(row) for row in reader], fields


def _assert_no_market_fields(fields: Iterable[str], *, source: str) -> None:
    forbidden = sorted(field for field in fields if _MARKET_FIELD_RE.search(field))
    if forbidden:
        raise EvaluationError(f"market fields in {source}: {forbidden}")


def load_forecasts(nbm_path: Path, native_dir: Path) -> tuple[pd.DataFrame, dict[str, str]]:
    if not nbm_path.is_file():
        raise EvaluationError(f"NBM JSONL is missing: {nbm_path}")
    if not native_dir.is_dir():
        raise EvaluationError(f"native snapshot directory is missing: {native_dir}")
    rows, fields = _read_jsonl(nbm_path)
    _assert_no_market_fields(fields, source=str(nbm_path))
    input_hashes = {str(nbm_path): file_sha256(nbm_path)}

    csv_paths = sorted(native_dir.glob("snapshots_*.csv"))
    jsonl_paths = sorted(native_dir.glob("*.jsonl"))
    if not csv_paths and not jsonl_paths:
        raise EvaluationError(
            f"no comparator CSV or JSONL files in {native_dir}"
        )
    for path in csv_paths:
        file_rows, file_fields = _read_csv(path)
        _assert_no_market_fields(file_fields, source=str(path))
        rows.extend(file_rows)
        input_hashes[str(path)] = file_sha256(path)
    for path in jsonl_paths:
        file_rows, file_fields = _read_jsonl(path)
        _assert_no_market_fields(file_fields, source=str(path))
        rows.extend(file_rows)
        input_hashes[str(path)] = file_sha256(path)
    if not rows:
        raise EvaluationError("forecast inputs contain no rows")
    return pd.DataFrame(rows, dtype=object), input_hashes


def load_targets(path: Path) -> tuple[pd.DataFrame, dict[str, str]]:
    if not path.is_file():
        raise EvaluationError(f"NOAA LCD target file is missing: {path}")
    if path.suffix.lower() == ".jsonl":
        rows, fields = _read_jsonl(path)
    elif path.suffix.lower() == ".csv":
        rows, fields = _read_csv(path)
    else:
        raise EvaluationError("NOAA LCD targets must be CSV or JSONL")
    _assert_no_market_fields(fields, source=str(path))
    return pd.DataFrame(rows, dtype=object), {str(path): file_sha256(path)}


def validate_input_lineage(
    forecasts: pd.DataFrame,
    targets: pd.DataFrame,
    *,
    policy: Mapping[str, Any],
    policy_path: Path,
) -> None:
    policy_sha256 = file_sha256(policy_path)
    implementations = policy.get("immutable_input_hashes_sha256")
    if not isinstance(implementations, Mapping):
        raise EvaluationError("policy lacks immutable implementation hashes")
    required = {
        "nbm": "scripts/research/collect_nbm_native_t24.py",
        "comparators": (
            "scripts/research/collect_noaa_native_feature_comparators.py"
        ),
        "targets": "scripts/research/collect_ncei_lcd_daily_max.py",
    }
    expected: dict[str, str] = {}
    for label, relative in required.items():
        digest = str(implementations.get(relative, "")).lower()
        if not _HASH_RE.fullmatch(digest):
            raise EvaluationError(f"policy lacks locked {label} collector hash")
        expected[label] = digest

    for row_number, row in enumerate(forecasts.to_dict("records"), start=1):
        model = str(row.get("model_key", row.get("model", "")))
        if model == "nbm_core_v4":
            config_field = "experiment_config_sha256"
            collector_field = "collector_sha256"
            collector_digest = expected["nbm"]
        elif model in {"hrrr_conus", "gfs_025"}:
            config_field = "config_sha256"
            collector_field = "comparator_collector_sha256"
            collector_digest = expected["comparators"]
        else:
            raise EvaluationError(
                f"unknown model in forecast lineage row {row_number}: {model!r}"
            )
        if str(row.get(config_field, "")).lower() != policy_sha256:
            raise EvaluationError(
                f"forecast config lineage mismatch at row {row_number}"
            )
        if str(row.get(collector_field, "")).lower() != collector_digest:
            raise EvaluationError(
                f"forecast collector lineage mismatch at row {row_number}"
            )

    for row_number, row in enumerate(targets.to_dict("records"), start=1):
        if str(row.get("experiment_config_sha256", "")).lower() != policy_sha256:
            raise EvaluationError(
                f"target config lineage mismatch at row {row_number}"
            )
        if (
            str(row.get("target_collector_sha256", "")).lower()
            != expected["targets"]
        ):
            raise EvaluationError(
                f"target collector lineage mismatch at row {row_number}"
            )


def validate_source_recheck_manifest(
    manifest_path: Path,
    *,
    policy_path: Path,
    forecast_hashes: Mapping[str, str],
) -> str:
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise EvaluationError(
            f"cannot read source recheck manifest: {manifest_path}"
        ) from exc
    if not isinstance(manifest, Mapping):
        raise EvaluationError("source recheck manifest must be an object")
    if manifest.get("tool") != "recheck_nbm_feature_sources":
        raise EvaluationError("wrong source recheck tool")
    if manifest.get("complete") is not True:
        raise EvaluationError("source identity recheck is incomplete")
    if manifest.get("errors") != [] or manifest.get("conflicted_sources") != []:
        raise EvaluationError("source identity recheck contains errors")
    policy_sha256 = file_sha256(policy_path)
    if manifest.get("expected_config_sha256") != policy_sha256:
        raise EvaluationError("source recheck config lineage mismatch")
    inputs = manifest.get("inputs")
    if not isinstance(inputs, list) or len(inputs) != 2:
        raise EvaluationError("source recheck must bind exactly two forecast inputs")
    rechecked_hashes: dict[str, str] = {}
    for item in inputs:
        if not isinstance(item, Mapping) or item.get("status") != "ok":
            raise EvaluationError("source recheck input is not valid")
        path = str(Path(str(item.get("path", ""))).resolve())
        digest = str(item.get("sha256", "")).lower()
        if not _HASH_RE.fullmatch(digest):
            raise EvaluationError("source recheck input hash is malformed")
        if path in rechecked_hashes:
            raise EvaluationError("duplicate source recheck input path")
        rechecked_hashes[path] = digest
    actual_hashes = {
        str(Path(path).resolve()): digest
        for path, digest in forecast_hashes.items()
    }
    if rechecked_hashes != actual_hashes:
        raise EvaluationError(
            "source recheck inputs do not exactly match evaluation forecasts"
        )
    checked = int(manifest.get("checked_source_count", 0))
    unique = int(manifest.get("unique_source_url_count", 0))
    if checked < 1 or checked != unique:
        raise EvaluationError("source recheck did not cover every unique URL")
    return file_sha256(manifest_path)


def _first(row: Mapping[str, Any], names: Sequence[str]) -> Any:
    for name in names:
        value = row.get(name)
        if value is not None and str(value).strip() != "":
            return value
    raise ValueError(f"missing required field: {' or '.join(names)}")


def _integer(row: Mapping[str, Any], names: Sequence[str]) -> int:
    raw = _first(row, names)
    value = float(raw)
    if not value.is_integer():
        raise ValueError(f"{names[0]} must be an integer")
    return int(value)


def expected_source_urls(model: str, cycle: datetime, forecast_hour: int) -> tuple[str, str]:
    if model == "nbm_core_v4":
        key = (
            f"blend.{cycle:%Y%m%d}/{cycle:%H}/core/"
            f"blend.t{cycle:%H}z.core.f{forecast_hour:03d}.co.grib2"
        )
        host = "noaa-nbm-grib2-pds.s3.amazonaws.com"
    elif model == "gfs_025":
        key = (
            f"gfs.{cycle:%Y%m%d}/{cycle:%H}/atmos/"
            f"gfs.t{cycle:%H}z.pgrb2.0p25.f{forecast_hour:03d}"
        )
        host = "noaa-gfs-bdp-pds.s3.amazonaws.com"
    elif model == "hrrr_conus":
        key = (
            f"hrrr.{cycle:%Y%m%d}/conus/"
            f"hrrr.t{cycle:%H}z.wrfnatf{forecast_hour:02d}.grib2"
        )
        host = "noaa-hrrr-bdp-pds.s3.amazonaws.com"
    else:
        raise ValueError(f"unknown model {model}")
    grib = f"https://{host}/{key}"
    return grib, f"{grib}.idx"


def _url_matches(actual: str, expected: str) -> bool:
    actual_parts = urlparse(actual)
    expected_parts = urlparse(expected)
    allowed_hosts = {
        expected_parts.hostname,
        (expected_parts.hostname or "").replace(
            ".s3.amazonaws.com", ".s3.us-east-1.amazonaws.com"
        ),
    }
    return (
        actual_parts.scheme == "https"
        and actual_parts.hostname in allowed_hosts
        and actual_parts.path == expected_parts.path
        and not actual_parts.query
        and not actual_parts.fragment
    )


def validate_forecast_row(
    row: Mapping[str, Any],
    *,
    station: str,
    model: str,
    cycle_utc: str,
    valid_time_utc: str,
    decision_time_utc: str,
) -> tuple[float | None, list[str]]:
    reasons: list[str] = []

    def check(condition: bool, reason: str) -> None:
        if not condition:
            reasons.append(reason)

    try:
        check(str(_first(row, ("station",))).upper() == station, "station_mismatch")
        check(str(_first(row, ("model_key", "model"))) == model, "model_mismatch")
        cycle = parse_utc(
            _first(row, ("model_cycle_utc", "run_time_utc", "model_init_time_utc")),
            field="model_cycle_utc",
        )
        valid = parse_utc(
            _first(row, ("forecast_valid_time_utc",)), field="forecast_valid_time_utc"
        )
        decision = parse_utc(decision_time_utc, field="decision_time_utc")
        check(iso_utc(cycle) == cycle_utc, "cycle_mismatch")
        check(iso_utc(valid) == valid_time_utc, "valid_time_mismatch")
        if "decision_time_utc" in row and str(row.get("decision_time_utc", "")).strip():
            row_decision = parse_utc(row["decision_time_utc"], field="decision_time_utc")
            check(row_decision == decision, "row_decision_mismatch")
        forecast_hour = int((valid - cycle).total_seconds() // 3600)
        check(valid > cycle, "nonpositive_forecast_horizon")
        check((valid - cycle).total_seconds() % 3600 == 0, "nonhourly_valid_time")
        check(
            _integer(row, ("forecast_hour", "forecast_horizon_hour")) == forecast_hour,
            "forecast_hour_mismatch",
        )

        grib_url = str(_first(row, ("noaa_grib_url",)))
        idx_url = str(_first(row, ("noaa_idx_url",)))
        expected_grib, expected_idx = expected_source_urls(model, cycle, forecast_hour)
        check(_url_matches(grib_url, expected_grib), "grib_url_mismatch")
        check(_url_matches(idx_url, expected_idx), "idx_url_mismatch")

        grib_modified = parse_utc(
            _first(
                row,
                ("noaa_grib_last_modified_utc", "grib_last_modified_utc"),
            ),
            field="noaa_grib_last_modified_utc",
        )
        idx_modified = parse_utc(
            _first(row, ("noaa_idx_last_modified_utc", "idx_last_modified_utc")),
            field="noaa_idx_last_modified_utc",
        )
        check(
            max(grib_modified, idx_modified) + LATENCY_MARGIN <= decision,
            "availability_after_decision",
        )

        check(
            str(_first(row, ("status",))).lower() == "ok",
            "row_status_not_ok",
        )
        status_checks = (
            (("noaa_grib_head_status", "grib_head_status"), 200, "grib_head"),
            (("noaa_idx_head_status", "idx_head_status"), 200, "idx_head"),
            (("noaa_idx_http_status", "idx_get_status"), 200, "idx_get"),
            (("noaa_grib_http_status", "grib_range_status"), 206, "grib_range"),
        )
        for names, expected_status, label in status_checks:
            check(
                _integer(row, names) == expected_status,
                f"{label}_status_not_{expected_status}",
            )

        for field_names in (
            ("noaa_grib_etag", "grib_etag"),
            ("noaa_idx_etag", "idx_etag"),
        ):
            check(bool(str(_first(row, field_names)).strip()), f"missing_{field_names[0]}")
        for field_names in (
            ("raw_payload_sha256", "raw_response_sha256", "grib_payload_sha256"),
            ("noaa_idx_sha256", "idx_payload_sha256", "raw_index_sha256"),
        ):
            digest = str(_first(row, field_names)).strip().lower()
            check(bool(_HASH_RE.fullmatch(digest)), f"invalid_{field_names[0]}")

        byte_range = str(_first(row, ("noaa_byte_range", "byte_range"))).strip()
        range_match = _RANGE_RE.fullmatch(byte_range)
        check(range_match is not None, "invalid_byte_range")
        content_range = str(
            _first(
                row,
                ("noaa_grib_content_range", "noaa_content_range", "content_range"),
            )
        ).strip()
        content_match = _CONTENT_RANGE_RE.fullmatch(content_range)
        check(content_match is not None, "invalid_content_range")
        if range_match and content_match:
            start, end = int(range_match.group(1)), int(range_match.group(2))
            check(
                (start, end)
                == (int(content_match.group(1)), int(content_match.group(2))),
                "content_range_mismatch",
            )
            check(end >= start, "invalid_byte_range_order")
            range_length_names = (
                "noaa_range_content_length",
                "range_content_length",
            )
            if any(str(row.get(name, "")).strip() for name in range_length_names):
                payload_length = _integer(row, range_length_names)
                check(payload_length == end - start + 1, "range_length_mismatch")
            object_length = _integer(
                row, ("noaa_grib_content_length", "grib_content_length")
            )
            check(
                object_length == int(content_match.group(3)),
                "object_length_mismatch",
            )
            check(end < object_length, "byte_range_outside_object")
        check(
            _integer(row, ("noaa_idx_content_length", "idx_content_length")) > 0,
            "invalid_idx_content_length",
        )

        index_record = str(
            _first(row, ("noaa_index_record", "index_record"))
        )
        lowered = index_record.lower()
        check(":tmp:2 m above ground:" in lowered, "wrong_grib_record")
        check("ens std dev" not in lowered, "probabilistic_grib_record")

        station_lat = float(_first(row, ("station_lat", "latitude")))
        station_lon = float(_first(row, ("station_lon", "longitude")))
        check(
            math.isclose(station_lat, FROZEN_STATIONS[station]["lat"], abs_tol=1e-6),
            "station_lat_mismatch",
        )
        check(
            math.isclose(station_lon, FROZEN_STATIONS[station]["lon"], abs_tol=1e-6),
            "station_lon_mismatch",
        )
        grid_lat = float(_first(row, ("grid_lat", "grid_latitude")))
        grid_lon = float(_first(row, ("grid_lon", "grid_longitude")))
        check(math.isfinite(grid_lat) and math.isfinite(grid_lon), "missing_grid_point")

        if model == "nbm_core_v4":
            check(NBM_V41_START <= cycle < NBM_V42_START, "wrong_nbm_version_regime")
            check(
                str(_first(row, ("source_kind",)))
                == "noaa_native_indexed_grib",
                "wrong_nbm_source_kind",
            )
        else:
            check(
                str(_first(row, ("source_kind",))).startswith("noaa_native"),
                "wrong_native_source_kind",
            )
        temperature = float(_first(row, ("temperature_2m_f",)))
        check(math.isfinite(temperature), "nonfinite_temperature")
        if not reasons:
            return temperature, []
    except (KeyError, TypeError, ValueError, OverflowError) as exc:
        reasons.append(f"invalid_source_certificate:{exc}")
    return None, sorted(set(reasons))


def _forecast_lookup(
    frame: pd.DataFrame,
) -> tuple[
    dict[tuple[str, str, str, str], list[dict[str, Any]]],
    list[str],
]:
    lookup: dict[tuple[str, str, str, str], list[dict[str, Any]]] = defaultdict(list)
    ingestion_issues: list[str] = []
    for row_number, row in enumerate(frame.to_dict("records"), start=1):
        try:
            station = str(_first(row, ("station",))).upper()
            model = str(_first(row, ("model_key", "model")))
            cycle = iso_utc(
                parse_utc(
                    _first(
                        row,
                        ("model_cycle_utc", "run_time_utc", "model_init_time_utc"),
                    ),
                    field="model_cycle_utc",
                )
            )
            valid = iso_utc(
                parse_utc(
                    _first(row, ("forecast_valid_time_utc",)),
                    field="forecast_valid_time_utc",
                )
            )
        except (TypeError, ValueError) as exc:
            ingestion_issues.append(f"forecast_input_unindexable:{row_number}:{exc}")
            continue
        lookup[(station, model, cycle, valid)].append(row)
    return lookup, ingestion_issues


def _target_value_column(frame: pd.DataFrame) -> str:
    allowed = (
        "daily_max_dry_bulb_f",
        "target_temp_f",
        "daily_max_temp_f",
        "lcd_daily_max_f",
    )
    found = [column for column in allowed if column in frame]
    if len(found) != 1:
        raise EvaluationError(
            f"target input must contain exactly one NOAA LCD value column from {allowed}"
        )
    return found[0]


def validate_targets(
    frame: pd.DataFrame, policy: Mapping[str, Any]
) -> tuple[dict[tuple[str, str], float], dict[tuple[str, str], list[str]]]:
    value_column = _target_value_column(frame)
    grouped: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for row in frame.to_dict("records"):
        try:
            station = str(_first(row, ("station",))).upper()
            target_date = str(_first(row, ("target_date", "date")))
        except (TypeError, ValueError):
            continue
        grouped[(station, target_date)].append(row)

    targets: dict[tuple[str, str], float] = {}
    issues: dict[tuple[str, str], list[str]] = {}
    for target_date in frozen_dates():
        for station in FROZEN_STATIONS:
            key = (station, target_date)
            rows = grouped.get(key, [])
            reasons: list[str] = []
            if len(rows) != 1:
                reasons.append(
                    "missing_noaa_lcd_target" if not rows else "duplicate_noaa_lcd_target"
                )
            else:
                row = rows[0]
                try:
                    source_station = str(_first(row, ("lcd_station_id",)))
                    expected_source = str(
                        policy["stations"][station]["lcd_station_id"]
                    )
                    if source_station != expected_source:
                        reasons.append("lcd_source_station_mismatch")
                    if str(_first(row, ("source_station",))) != expected_source:
                        reasons.append("lcd_source_station_mismatch")
                    if str(_first(row, ("status",))).lower() != "ok":
                        reasons.append("lcd_target_status_not_ok")
                    if _integer(row, ("source_http_status",)) != 200:
                        reasons.append("lcd_source_http_status_not_200")
                    raw_digest = str(
                        _first(row, ("source_response_sha256",))
                    ).strip().lower()
                    if not _HASH_RE.fullmatch(raw_digest):
                        reasons.append("invalid_lcd_source_response_sha256")
                    source_url = str(_first(row, ("source_url", "noaa_source_url")))
                    parsed_url = urlparse(source_url)
                    if (
                        parsed_url.scheme != "https"
                        or parsed_url.hostname not in {"www.ncei.noaa.gov", "ncei.noaa.gov"}
                    ):
                        reasons.append("non_noaa_lcd_source_url")
                    parse_utc(
                        _first(
                            row,
                            ("retrieval_timestamp_utc", "retrieved_at_utc"),
                        ),
                        field="retrieval_timestamp_utc",
                    )
                    value = float(row[value_column])
                    if not math.isfinite(value):
                        reasons.append("nonnumeric_noaa_lcd_target")
                    else:
                        targets[key] = value
                except (TypeError, ValueError) as exc:
                    reasons.append(f"invalid_noaa_lcd_target:{exc}")
            if reasons:
                targets.pop(key, None)
                issues[key] = sorted(set(reasons))
    return targets, issues


def assemble_rows(
    schedule: Sequence[Mapping[str, Any]],
    forecasts: pd.DataFrame,
    targets: pd.DataFrame,
    policy: Mapping[str, Any],
) -> tuple[pd.DataFrame, pd.DataFrame, dict[str, Any]]:
    lookup, ingestion_issues = _forecast_lookup(forecasts)
    target_values, target_issues = validate_targets(targets, policy)
    provisional: list[dict[str, Any]] = []
    issue_counter: Counter[str] = Counter()

    for scheduled in schedule:
        station = str(scheduled["station"])
        target_date = str(scheduled["target_date"])
        decision = str(scheduled["decision_time_utc"])
        key = (station, target_date)
        reasons = list(target_issues.get(key, []))
        daily_maxima: dict[str, float] = {}
        source_rows = 0
        for model in MODELS:
            model_spec = scheduled["models"][model]
            cycle = str(model_spec["cycle_utc"])
            values: list[float] = []
            for valid_time in model_spec["expected_valid_times_utc"]:
                matching = lookup.get((station, model, cycle, valid_time), [])
                if len(matching) != 1:
                    reason = (
                        f"{model}:missing_valid_hour"
                        if not matching
                        else f"{model}:duplicate_valid_hour"
                    )
                    reasons.append(reason)
                    continue
                source_rows += 1
                value, row_reasons = validate_forecast_row(
                    matching[0],
                    station=station,
                    model=model,
                    cycle_utc=cycle,
                    valid_time_utc=valid_time,
                    decision_time_utc=decision,
                )
                reasons.extend(f"{model}:{reason}" for reason in row_reasons)
                if value is not None:
                    values.append(value)
            if len(values) == len(model_spec["expected_valid_times_utc"]):
                daily_maxima[model] = max(values)

        record: dict[str, Any] = {
            "station": station,
            "target_date": target_date,
            "decision_time_utc": decision,
            "expected_hours": len(
                scheduled["models"]["hrrr_conus"]["expected_valid_times_utc"]
            ),
            "validated_source_rows": source_rows,
            "exclusion_reasons": sorted(set(reasons)),
        }
        if not reasons and key in target_values and set(daily_maxima) == set(MODELS):
            hrrr = daily_maxima["hrrr_conus"]
            gfs = daily_maxima["gfs_025"]
            nbm = daily_maxima["nbm_core_v4"]
            target = target_values[key]
            baseline = 0.5 * hrrr + 0.5 * gfs
            candidate = 0.375 * hrrr + 0.375 * gfs + 0.25 * nbm
            record.update(
                {
                    "hrrr_daily_max_f": hrrr,
                    "gfs_daily_max_f": gfs,
                    "nbm_daily_max_f": nbm,
                    "target_daily_max_f": target,
                    "baseline_f": baseline,
                    "candidate_f": candidate,
                    "baseline_error_f": baseline - target,
                    "candidate_error_f": candidate - target,
                    "paired_improvement_f": abs(baseline - target)
                    - abs(candidate - target),
                }
            )
        provisional.append(record)
        issue_counter.update(record["exclusion_reasons"])

    complete_by_date: dict[str, bool] = {}
    for target_date in frozen_dates():
        rows = [row for row in provisional if row["target_date"] == target_date]
        complete_by_date[target_date] = (
            len(rows) == len(FROZEN_STATIONS)
            and all(not row["exclusion_reasons"] for row in rows)
        )

    paired: list[dict[str, Any]] = []
    exclusions: list[dict[str, Any]] = []
    for row in provisional:
        if complete_by_date[row["target_date"]]:
            output = dict(row)
            output.pop("exclusion_reasons", None)
            paired.append(output)
            continue
        reasons = list(row["exclusion_reasons"])
        if not reasons:
            reasons.append("incomplete_date_mask")
            issue_counter["incomplete_date_mask"] += 1
        exclusions.append(
            {
                "station": row["station"],
                "target_date": row["target_date"],
                "decision_time_utc": row["decision_time_utc"],
                "reason": "|".join(sorted(set(reasons))),
            }
        )

    audit = {
        "scheduled_dates": len(frozen_dates()),
        "scheduled_station_dates": len(provisional),
        "complete_dates": sum(complete_by_date.values()),
        "complete_station_dates": len(paired),
        "excluded_dates": sum(not value for value in complete_by_date.values()),
        "excluded_station_dates": len(exclusions),
        "exclusion_reason_counts": dict(sorted(issue_counter.items())),
        "complete_case_date_mask_applied": True,
        "market_fields_read": False,
    }
    if ingestion_issues:
        audit["forecast_ingestion_issues"] = ingestion_issues
        audit["exclusion_reason_counts"]["forecast_input_unindexable"] = len(
            ingestion_issues
        )
    else:
        audit["forecast_ingestion_issues"] = []
    return pd.DataFrame(paired), pd.DataFrame(exclusions), audit


def circular_block_bootstrap(
    date_values: Sequence[float],
    *,
    draws: int = BOOTSTRAP_DRAWS,
    seed: int = BOOTSTRAP_SEED,
    block_length: int = BLOCK_LENGTH,
    batch_size: int = 4096,
) -> tuple[float, float]:
    values = np.asarray(date_values, dtype=float)
    if values.ndim != 1 or len(values) == 0 or not np.isfinite(values).all():
        raise EvaluationError("bootstrap requires a non-empty finite date series")
    if draws < 1 or block_length < 1 or batch_size < 1:
        raise ValueError("bootstrap settings must be positive")
    observed = float(values.mean())
    centered = values - observed
    blocks_per_draw = math.ceil(len(values) / block_length)
    offsets = np.arange(block_length, dtype=np.int64)
    rng = np.random.default_rng(seed)
    null_exceedances = 0
    uncentered_means = np.empty(draws, dtype=float)
    written = 0
    while written < draws:
        count = min(batch_size, draws - written)
        starts = rng.integers(0, len(values), size=(count, blocks_per_draw))
        indices = (starts[:, :, None] + offsets[None, None, :]) % len(values)
        indices = indices.reshape(count, -1)[:, : len(values)]
        null_means = centered[indices].mean(axis=1)
        sample_means = values[indices].mean(axis=1)
        null_exceedances += int(np.count_nonzero(null_means >= observed))
        uncentered_means[written : written + count] = sample_means
        written += count
    p_value = (1 + null_exceedances) / (draws + 1)
    lower_bound = float(np.quantile(uncentered_means, ALPHA))
    return float(p_value), lower_bound


def _metrics(actual: np.ndarray, forecast: np.ndarray) -> dict[str, float]:
    errors = forecast - actual
    return {
        "mae_f": float(np.mean(np.abs(errors))),
        "rmse_f": float(np.sqrt(np.mean(np.square(errors)))),
        "median_absolute_error_f": float(np.median(np.abs(errors))),
        "mean_signed_error_f": float(np.mean(errors)),
    }


def _correlation(left: pd.Series, right: pd.Series) -> float | None:
    if len(left) < 2 or left.nunique() < 2 or right.nunique() < 2:
        return None
    value = float(left.corr(right))
    return value if math.isfinite(value) else None


def score_fixed_screen(
    paired: pd.DataFrame, audit: Mapping[str, Any]
) -> dict[str, Any]:
    if paired.empty:
        metrics: dict[str, Any] = {
            "baseline": None,
            "candidate": None,
            "delta_mae_f": None,
            "relative_mae_improvement_pct": None,
            "bootstrap": None,
            "by_station": {},
            "by_month": {},
            "correlations": {},
        }
        p_value = None
        lower_bound = None
        improved_stations = 0
        max_degradation = math.inf
    else:
        actual = paired["target_daily_max_f"].to_numpy(dtype=float)
        baseline = paired["baseline_f"].to_numpy(dtype=float)
        candidate = paired["candidate_f"].to_numpy(dtype=float)
        baseline_metrics = _metrics(actual, baseline)
        candidate_metrics = _metrics(actual, candidate)
        delta = baseline_metrics["mae_f"] - candidate_metrics["mae_f"]
        relative = (
            100 * delta / baseline_metrics["mae_f"]
            if baseline_metrics["mae_f"] > 0
            else math.inf if delta > 0 else 0.0
        )
        date_improvement = (
            paired.groupby("target_date", sort=True)["paired_improvement_f"].mean()
        )
        p_value, lower_bound = circular_block_bootstrap(date_improvement.to_numpy())

        station_results: dict[str, Any] = {}
        station_degradations: list[float] = []
        improved_stations = 0
        for station in FROZEN_STATIONS:
            city = paired[paired["station"].eq(station)]
            city_actual = city["target_daily_max_f"].to_numpy(dtype=float)
            city_baseline = _metrics(
                city_actual, city["baseline_f"].to_numpy(dtype=float)
            )
            city_candidate = _metrics(
                city_actual, city["candidate_f"].to_numpy(dtype=float)
            )
            city_delta = city_baseline["mae_f"] - city_candidate["mae_f"]
            improved_stations += int(city_delta > 0)
            station_degradations.append(-city_delta)
            station_results[station] = {
                "rows": len(city),
                "baseline_mae_f": city_baseline["mae_f"],
                "candidate_mae_f": city_candidate["mae_f"],
                "delta_mae_f": city_delta,
            }
        max_degradation = max(station_degradations)

        month_results: dict[str, Any] = {}
        for month, frame in paired.assign(
            calendar_month=paired["target_date"].str[:7]
        ).groupby("calendar_month", sort=True):
            month_actual = frame["target_daily_max_f"].to_numpy(dtype=float)
            base_mae = _metrics(
                month_actual, frame["baseline_f"].to_numpy(dtype=float)
            )["mae_f"]
            candidate_mae = _metrics(
                month_actual, frame["candidate_f"].to_numpy(dtype=float)
            )["mae_f"]
            month_results[str(month)] = {
                "rows": len(frame),
                "baseline_mae_f": base_mae,
                "candidate_mae_f": candidate_mae,
                "delta_mae_f": base_mae - candidate_mae,
            }

        nbm_error = paired["nbm_daily_max_f"] - paired["target_daily_max_f"]
        hrrr_error = paired["hrrr_daily_max_f"] - paired["target_daily_max_f"]
        gfs_error = paired["gfs_daily_max_f"] - paired["target_daily_max_f"]
        baseline_error = paired["baseline_error_f"]
        correction = paired["nbm_daily_max_f"] - paired["baseline_f"]
        metrics = {
            "baseline": baseline_metrics,
            "candidate": candidate_metrics,
            "delta_mae_f": delta,
            "relative_mae_improvement_pct": relative,
            "bootstrap": {
                "draws": BOOTSTRAP_DRAWS,
                "seed": BOOTSTRAP_SEED,
                "block_length_dates": BLOCK_LENGTH,
                "one_sided_centered_p": p_value,
                "one_sided_95pct_lower_bound_f": lower_bound,
            },
            "by_station": station_results,
            "by_month": month_results,
            "correlations": {
                "nbm_error_with_hrrr_error": _correlation(nbm_error, hrrr_error),
                "nbm_error_with_gfs_error": _correlation(nbm_error, gfs_error),
                "nbm_error_with_baseline_error": _correlation(
                    nbm_error, baseline_error
                ),
                "nbm_correction_with_baseline_error": _correlation(
                    correction, baseline_error
                ),
            },
        }

    delta_value = metrics["delta_mae_f"]
    relative_value = metrics["relative_mae_improvement_pct"]
    benign_missing = re.compile(
        r"^(?:missing_noaa_lcd_target|incomplete_date_mask|"
        r"(?:hrrr_conus|gfs_025|nbm_core_v4):missing_valid_hour)$"
    )
    lineage_passed = all(
        benign_missing.fullmatch(reason)
        for reason in audit["exclusion_reason_counts"]
    )
    gates = {
        "all_lineage_and_no_market_gates_passed": lineage_passed,
        "minimum_114_complete_dates": audit["complete_dates"] >= MIN_COMPLETE_DATES,
        "minimum_342_complete_station_dates": (
            audit["complete_station_dates"] >= MIN_COMPLETE_ROWS
        ),
        "positive_delta_mae": delta_value is not None and delta_value > 0,
        "practical_improvement": (
            delta_value is not None
            and relative_value is not None
            and (
                delta_value >= MIN_ABSOLUTE_IMPROVEMENT_F
                or relative_value >= MIN_RELATIVE_IMPROVEMENT_PCT
            )
        ),
        "bootstrap_p_below_0_05": p_value is not None and p_value < ALPHA,
        "bootstrap_lower_bound_above_zero": (
            lower_bound is not None and lower_bound > 0
        ),
        "at_least_two_stations_improve": (
            improved_stations >= MIN_IMPROVED_STATIONS
        ),
        "no_station_degraded_over_0_10f": (
            max_degradation <= MAX_STATION_DEGRADATION_F
        ),
    }
    gates["all_passed"] = all(gates.values())
    return {"metrics": metrics, "gates": gates, "passed": gates["all_passed"]}


def standardized_ridge_predict(
    train_features: np.ndarray,
    train_targets: np.ndarray,
    prediction_features: np.ndarray,
    *,
    alpha: float = RIDGE_ALPHA,
) -> tuple[float, dict[str, list[float]]]:
    """Fit one standardized Ridge model and predict one held-out row.

    Feature means and population standard deviations, the unpenalized
    intercept, and all coefficients are estimated from ``train_features``
    only. Constant training features are represented by zero standardized
    values and therefore receive a zero coefficient.
    """

    features = np.asarray(train_features, dtype=float)
    targets = np.asarray(train_targets, dtype=float)
    prediction = np.asarray(prediction_features, dtype=float)
    if features.ndim != 2 or targets.ndim != 1:
        raise EvaluationError("Ridge training arrays have invalid dimensions")
    if len(features) != len(targets) or len(features) == 0:
        raise EvaluationError("Ridge training features and targets do not align")
    if prediction.shape != (features.shape[1],):
        raise EvaluationError("Ridge prediction row has the wrong feature count")
    if not (
        np.isfinite(features).all()
        and np.isfinite(targets).all()
        and np.isfinite(prediction).all()
    ):
        raise EvaluationError("Ridge inputs must be finite")
    if alpha <= 0:
        raise EvaluationError("Ridge alpha must be positive")

    means = features.mean(axis=0)
    raw_scales = features.std(axis=0, ddof=0)
    constant = raw_scales <= np.finfo(float).eps
    scales = np.where(constant, 1.0, raw_scales)
    standardized = (features - means) / scales
    centered_targets = targets - targets.mean()
    gram = standardized.T @ standardized
    coefficients = np.linalg.solve(
        gram + alpha * np.eye(features.shape[1]),
        standardized.T @ centered_targets,
    )
    coefficients[constant] = 0.0
    prediction_standardized = (prediction - means) / scales
    fitted = float(targets.mean() + prediction_standardized @ coefficients)
    return fitted, {
        "feature_means": means.astype(float).tolist(),
        "feature_scales": scales.astype(float).tolist(),
        "coefficients": coefficients.astype(float).tolist(),
    }


def walk_forward_ridge(
    paired: pd.DataFrame,
) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Generate strictly causal, station-specific rolling-Ridge predictions."""

    required = {
        "decision_time_utc",
        "station",
        "target_date",
        "target_daily_max_f",
        *RIDGE_CANDIDATE_FEATURES,
    }
    missing = required - set(paired.columns)
    if missing:
        raise EvaluationError(
            f"paired rows are missing rolling-Ridge fields: {sorted(missing)}"
        )
    if paired.duplicated(["station", "target_date"]).any():
        raise EvaluationError("duplicate station-date entered rolling Ridge")

    ordered = paired.sort_values(["station", "target_date"]).reset_index(drop=True)
    predictions: list[dict[str, Any]] = []
    warmup_rows = 0
    total_too_recent_prior_outcomes = 0
    for station in FROZEN_STATIONS:
        station_rows = ordered[ordered["station"].eq(station)].copy()
        timezone_name = str(FROZEN_STATIONS[station]["timezone"])
        for _, prediction_row in station_rows.iterrows():
            prediction_date = str(prediction_row["target_date"])
            prediction_decision = parse_utc(
                prediction_row["decision_time_utc"],
                field="ridge prediction decision_time_utc",
            )
            prior_rows = station_rows[
                station_rows["target_date"].astype(str) < prediction_date
            ].copy()
            outcome_availability = prior_rows["target_date"].astype(str).map(
                lambda value: target_day_end_utc(value, timezone_name)
            )
            outcome_lags = outcome_availability.map(
                lambda value: prediction_decision - value
            )
            eligible_mask = outcome_lags >= RIDGE_MIN_OUTCOME_LAG
            too_recent_rows = prior_rows.loc[~eligible_mask]
            too_recent_dates = too_recent_rows["target_date"].astype(str).tolist()
            total_too_recent_prior_outcomes += len(too_recent_dates)
            prior_rows["_outcome_available_at_utc"] = outcome_availability
            prior_rows["_outcome_lag"] = outcome_lags
            history = prior_rows.loc[eligible_mask].tail(RIDGE_TRAIN_WINDOW)
            if len(history) < RIDGE_MIN_HISTORY:
                warmup_rows += 1
                continue

            train_dates = history["target_date"].astype(str)
            training_outcome_evidence = [
                {
                    "target_date": str(row["target_date"]),
                    "outcome_available_at_utc": iso_utc(
                        row["_outcome_available_at_utc"]
                    ),
                    "lag_hours": (
                        row["_outcome_lag"].total_seconds() / 3600
                    ),
                }
                for _, row in history.iterrows()
            ]
            minimum_outcome_lag_hours = min(
                item["lag_hours"] for item in training_outcome_evidence
            )
            latest_outcome_available_at = max(
                parse_utc(
                    item["outcome_available_at_utc"],
                    field="training outcome availability",
                )
                for item in training_outcome_evidence
            )
            if minimum_outcome_lag_hours < (
                RIDGE_MIN_OUTCOME_LAG.total_seconds() / 3600
            ):
                raise EvaluationError(
                    "rolling-Ridge training outcome violates minimum "
                    "availability lag"
                )
            max_training_date = str(train_dates.max())
            if max_training_date >= prediction_date:
                raise EvaluationError(
                    "rolling-Ridge training target date is not strictly earlier "
                    "than prediction date"
                )
            train_targets = history["target_daily_max_f"].to_numpy(dtype=float)
            baseline_prediction, baseline_fit = standardized_ridge_predict(
                history[list(RIDGE_BASELINE_FEATURES)].to_numpy(dtype=float),
                train_targets,
                prediction_row[list(RIDGE_BASELINE_FEATURES)].to_numpy(dtype=float),
            )
            candidate_prediction, candidate_fit = standardized_ridge_predict(
                history[list(RIDGE_CANDIDATE_FEATURES)].to_numpy(dtype=float),
                train_targets,
                prediction_row[list(RIDGE_CANDIDATE_FEATURES)].to_numpy(dtype=float),
            )
            actual = float(prediction_row["target_daily_max_f"])
            training_row_ids = [
                f"{station}/{target_date}"
                for target_date in train_dates.tolist()
            ]
            training_rows_sha256 = hashlib.sha256(
                json.dumps(
                    training_row_ids,
                    separators=(",", ":"),
                ).encode("utf-8")
            ).hexdigest()
            output = prediction_row.to_dict()
            output.update(
                {
                    "ridge_baseline_f": baseline_prediction,
                    "ridge_candidate_f": candidate_prediction,
                    "ridge_baseline_error_f": baseline_prediction - actual,
                    "ridge_candidate_error_f": candidate_prediction - actual,
                    "ridge_paired_improvement_f": abs(baseline_prediction - actual)
                    - abs(candidate_prediction - actual),
                    "ridge_train_rows": len(history),
                    "ridge_train_start_date": str(train_dates.min()),
                    "ridge_train_end_date": max_training_date,
                    "ridge_max_training_target_date": max_training_date,
                    "ridge_training_rows_sha256": training_rows_sha256,
                    "ridge_prediction_decision_time_utc": iso_utc(
                        prediction_decision
                    ),
                    "ridge_minimum_outcome_lag_hours_required": (
                        RIDGE_MIN_OUTCOME_LAG.total_seconds() / 3600
                    ),
                    "ridge_min_training_outcome_lag_hours": (
                        minimum_outcome_lag_hours
                    ),
                    "ridge_latest_training_outcome_available_at_utc": iso_utc(
                        latest_outcome_available_at
                    ),
                    "ridge_too_recent_prior_targets_excluded": len(
                        too_recent_dates
                    ),
                    "ridge_too_recent_prior_target_dates_json": json.dumps(
                        too_recent_dates,
                        separators=(",", ":"),
                    ),
                    "ridge_training_outcome_availability_json": json.dumps(
                        training_outcome_evidence,
                        sort_keys=True,
                        separators=(",", ":"),
                    ),
                    "ridge_alpha": RIDGE_ALPHA,
                    "ridge_baseline_fit_json": json.dumps(
                        baseline_fit, sort_keys=True, separators=(",", ":")
                    ),
                    "ridge_candidate_fit_json": json.dumps(
                        candidate_fit, sort_keys=True, separators=(",", ":")
                    ),
                }
            )
            predictions.append(output)

    result = pd.DataFrame(predictions)
    if not result.empty:
        station_counts = result.groupby("target_date")["station"].nunique()
        if not station_counts.eq(len(FROZEN_STATIONS)).all():
            raise EvaluationError(
                "rolling-Ridge prediction dates lost fixed station composition"
            )
        if not result["ridge_train_rows"].between(
            RIDGE_MIN_HISTORY, RIDGE_TRAIN_WINDOW
        ).all():
            raise EvaluationError("rolling-Ridge training window is outside lock")
        if not (
            result["ridge_max_training_target_date"].astype(str)
            < result["target_date"].astype(str)
        ).all():
            raise EvaluationError("rolling-Ridge output failed causal date audit")
        if not (
            result["ridge_min_training_outcome_lag_hours"]
            >= RIDGE_MIN_OUTCOME_LAG.total_seconds() / 3600
        ).all():
            raise EvaluationError(
                "rolling-Ridge output failed outcome-availability lag audit"
            )

    audit = {
        "fit_scope": "separate_per_station",
        "alpha": RIDGE_ALPHA,
        "alpha_tuned": False,
        "prediction_target_read_after_both_fits": True,
        "standardized_from_training_window_only": True,
        "training_window_observations": RIDGE_TRAIN_WINDOW,
        "minimum_history_observations": RIDGE_MIN_HISTORY,
        "minimum_outcome_availability_lag_hours": (
            RIDGE_MIN_OUTCOME_LAG.total_seconds() / 3600
        ),
        "outcome_availability_derived_from_station_timezone": True,
        "total_too_recent_prior_outcomes_excluded": (
            total_too_recent_prior_outcomes
        ),
        "minimum_observed_training_outcome_lag_hours": (
            float(result["ridge_min_training_outcome_lag_hours"].min())
            if not result.empty
            else None
        ),
        "warmup_station_dates": warmup_rows,
        "prediction_station_dates": len(result),
        "prediction_dates": (
            int(result["target_date"].nunique()) if not result.empty else 0
        ),
        "common_baseline_candidate_rows": True,
        "all_training_target_dates_strictly_earlier": (
            bool(
                (
                    result["ridge_max_training_target_date"].astype(str)
                    < result["target_date"].astype(str)
                ).all()
            )
            if not result.empty
            else False
        ),
        "all_training_outcomes_meet_minimum_lag": (
            bool(
                (
                    result["ridge_min_training_outcome_lag_hours"]
                    >= RIDGE_MIN_OUTCOME_LAG.total_seconds() / 3600
                ).all()
            )
            if not result.empty
            else False
        ),
    }
    return result, audit


def score_rolling_ridge(
    predictions: pd.DataFrame,
    audit: Mapping[str, Any],
    ridge_audit: Mapping[str, Any],
) -> dict[str, Any]:
    if predictions.empty:
        metrics: dict[str, Any] = {
            "baseline": None,
            "candidate": None,
            "delta_mae_f": None,
            "relative_mae_improvement_pct": None,
            "bootstrap": None,
            "by_station": {},
            "by_month": {},
        }
        p_value = None
        lower_bound = None
        improved_stations = 0
        max_degradation = math.inf
    else:
        actual = predictions["target_daily_max_f"].to_numpy(dtype=float)
        baseline = predictions["ridge_baseline_f"].to_numpy(dtype=float)
        candidate = predictions["ridge_candidate_f"].to_numpy(dtype=float)
        baseline_metrics = _metrics(actual, baseline)
        candidate_metrics = _metrics(actual, candidate)
        delta = baseline_metrics["mae_f"] - candidate_metrics["mae_f"]
        relative = (
            100 * delta / baseline_metrics["mae_f"]
            if baseline_metrics["mae_f"] > 0
            else math.inf if delta > 0 else 0.0
        )
        date_improvement = predictions.groupby("target_date", sort=True)[
            "ridge_paired_improvement_f"
        ].mean()
        p_value, lower_bound = circular_block_bootstrap(date_improvement.to_numpy())

        station_results: dict[str, Any] = {}
        station_degradations: list[float] = []
        improved_stations = 0
        for station in FROZEN_STATIONS:
            station_rows = predictions[predictions["station"].eq(station)]
            station_actual = station_rows["target_daily_max_f"].to_numpy(dtype=float)
            station_baseline = _metrics(
                station_actual,
                station_rows["ridge_baseline_f"].to_numpy(dtype=float),
            )
            station_candidate = _metrics(
                station_actual,
                station_rows["ridge_candidate_f"].to_numpy(dtype=float),
            )
            station_delta = (
                station_baseline["mae_f"] - station_candidate["mae_f"]
            )
            improved_stations += int(station_delta > 0)
            station_degradations.append(-station_delta)
            station_results[station] = {
                "rows": len(station_rows),
                "baseline_mae_f": station_baseline["mae_f"],
                "candidate_mae_f": station_candidate["mae_f"],
                "delta_mae_f": station_delta,
            }
        max_degradation = max(station_degradations)

        month_results: dict[str, Any] = {}
        monthly = predictions.assign(
            calendar_month=predictions["target_date"].str[:7]
        ).groupby("calendar_month", sort=True)
        for month, frame in monthly:
            month_actual = frame["target_daily_max_f"].to_numpy(dtype=float)
            baseline_mae = _metrics(
                month_actual, frame["ridge_baseline_f"].to_numpy(dtype=float)
            )["mae_f"]
            candidate_mae = _metrics(
                month_actual, frame["ridge_candidate_f"].to_numpy(dtype=float)
            )["mae_f"]
            month_results[str(month)] = {
                "rows": len(frame),
                "baseline_mae_f": baseline_mae,
                "candidate_mae_f": candidate_mae,
                "delta_mae_f": baseline_mae - candidate_mae,
            }

        metrics = {
            "baseline": baseline_metrics,
            "candidate": candidate_metrics,
            "delta_mae_f": delta,
            "relative_mae_improvement_pct": relative,
            "bootstrap": {
                "draws": BOOTSTRAP_DRAWS,
                "seed": BOOTSTRAP_SEED,
                "block_length_dates": BLOCK_LENGTH,
                "one_sided_centered_p": p_value,
                "one_sided_95pct_lower_bound_f": lower_bound,
            },
            "by_station": station_results,
            "by_month": month_results,
        }

    delta_value = metrics["delta_mae_f"]
    relative_value = metrics["relative_mae_improvement_pct"]
    benign_missing = re.compile(
        r"^(?:missing_noaa_lcd_target|incomplete_date_mask|"
        r"(?:hrrr_conus|gfs_025|nbm_core_v4):missing_valid_hour)$"
    )
    lineage_passed = all(
        benign_missing.fullmatch(reason)
        for reason in audit["exclusion_reason_counts"]
    )
    gates = {
        "all_lineage_and_no_market_gates_passed": lineage_passed,
        "minimum_114_complete_source_dates": (
            audit["complete_dates"] >= MIN_COMPLETE_DATES
        ),
        "minimum_74_walk_forward_prediction_dates": (
            ridge_audit["prediction_dates"] >= RIDGE_MIN_PREDICTION_DATES
        ),
        "minimum_222_walk_forward_station_dates": (
            ridge_audit["prediction_station_dates"] >= RIDGE_MIN_PREDICTION_ROWS
        ),
        "common_baseline_candidate_rows": bool(
            ridge_audit["common_baseline_candidate_rows"]
        ),
        "strictly_earlier_training_targets": bool(
            ridge_audit["all_training_target_dates_strictly_earlier"]
        ),
        "minimum_24h_outcome_availability_lag": bool(
            ridge_audit["all_training_outcomes_meet_minimum_lag"]
        ),
        "positive_delta_mae": delta_value is not None and delta_value > 0,
        "practical_improvement": (
            delta_value is not None
            and relative_value is not None
            and (
                delta_value >= MIN_ABSOLUTE_IMPROVEMENT_F
                or relative_value >= MIN_RELATIVE_IMPROVEMENT_PCT
            )
        ),
        "bootstrap_p_below_0_05": p_value is not None and p_value < ALPHA,
        "bootstrap_lower_bound_above_zero": (
            lower_bound is not None and lower_bound > 0
        ),
        "at_least_two_stations_improve": (
            improved_stations >= MIN_IMPROVED_STATIONS
        ),
        "no_station_degraded_over_0_10f": (
            max_degradation <= MAX_STATION_DEGRADATION_F
        ),
    }
    gates["all_passed"] = all(gates.values())
    return {"metrics": metrics, "gates": gates, "passed": gates["all_passed"]}


def write_outputs(
    output_dir: Path,
    *,
    policy: Mapping[str, Any],
    policy_path: Path,
    paired: pd.DataFrame,
    ridge_predictions: pd.DataFrame,
    exclusions: pd.DataFrame,
    audit: Mapping[str, Any],
    fixed_scored: Mapping[str, Any],
    ridge_scored: Mapping[str, Any],
    input_hashes: Mapping[str, str],
    lock_hashes: Mapping[str, str],
) -> dict[str, Any]:
    output_dir.mkdir(parents=True, exist_ok=True)
    paired_path = output_dir / "paired_rows.csv"
    ridge_path = output_dir / "rolling_ridge_rows.csv"
    exclusions_path = output_dir / "exclusions.csv"
    paired.to_csv(paired_path, index=False)
    ridge_predictions.to_csv(ridge_path, index=False)
    if exclusions.empty:
        exclusions = pd.DataFrame(
            columns=["station", "target_date", "decision_time_utc", "reason"]
        )
    exclusions.to_csv(exclusions_path, index=False)
    summary = {
        "policy": policy["name"],
        "experiment_type": "weather_only_feature_development",
        "candidate_count": 1,
        "decisive_screen": "causal_station_level_rolling_ridge",
        "diagnostic_fixed_formula": {
            "baseline": "0.5*H + 0.5*G",
            "candidate": "0.375*H + 0.375*G + 0.25*N",
        },
        "decisive_rolling_ridge_formula": {
            "baseline_features": list(RIDGE_BASELINE_FEATURES),
            "candidate_features": list(RIDGE_CANDIDATE_FEATURES),
            "alpha": RIDGE_ALPHA,
            "training_window_observations": RIDGE_TRAIN_WINDOW,
            "minimum_history_observations": RIDGE_MIN_HISTORY,
        },
        "audit": dict(audit),
        "diagnostic_fixed_screen": {
            "role": "diagnostic_only_not_decisive",
            **dict(fixed_scored),
        },
        "decisive_rolling_ridge_screen": {
            "role": "decisive",
            **dict(ridge_scored),
        },
        "passed": bool(ridge_scored["passed"]),
        "input_hashes_sha256": dict(sorted(input_hashes.items())),
        "verified_lock_hashes_sha256": dict(sorted(lock_hashes.items())),
        "output_hashes_sha256": {
            "paired_rows.csv": file_sha256(paired_path),
            "rolling_ridge_rows.csv": file_sha256(ridge_path),
            "exclusions.csv": file_sha256(exclusions_path),
        },
    }
    summary_path = output_dir / "summary.json"
    summary_path.write_text(
        json.dumps(summary, indent=2, sort_keys=True, allow_nan=False),
        encoding="utf-8",
    )
    fixed_metrics = summary["diagnostic_fixed_screen"]["metrics"]
    ridge_metrics = summary["decisive_rolling_ridge_screen"]["metrics"]
    report = [
        "# NBM Timestamp-Native Feature Evaluation",
        "",
        f"- Decisive rolling-Ridge pass: **{summary['passed']}**",
        f"- Complete dates: {audit['complete_dates']} / {audit['scheduled_dates']}",
        (
            f"- Walk-forward prediction dates: "
            f"{audit['rolling_ridge']['prediction_dates']}"
        ),
        "",
        "## Decisive causal rolling-Ridge screen",
        "",
        (
            f"- Delta MAE: {ridge_metrics['delta_mae_f']:.4f} F"
            if ridge_metrics["delta_mae_f"] is not None
            else "- Delta MAE: unavailable"
        ),
        (
            f"- Relative MAE improvement: "
            f"{ridge_metrics['relative_mae_improvement_pct']:.3f}%"
            if ridge_metrics["relative_mae_improvement_pct"] is not None
            else "- Relative MAE improvement: unavailable"
        ),
        (
            f"- Centered seven-date block p: "
            f"{ridge_metrics['bootstrap']['one_sided_centered_p']:.6f}"
            if ridge_metrics["bootstrap"] is not None
            else "- Centered seven-date block p: unavailable"
        ),
        "",
        "## Diagnostic fixed-weight screen",
        "",
        (
            f"- Diagnostic pass: "
            f"{summary['diagnostic_fixed_screen']['passed']}"
        ),
        (
            f"- Delta MAE: {fixed_metrics['delta_mae_f']:.4f} F"
            if fixed_metrics["delta_mae_f"] is not None
            else "- Delta MAE: unavailable"
        ),
        (
            f"- Centered seven-date block p: "
            f"{fixed_metrics['bootstrap']['one_sided_centered_p']:.6f}"
            if fixed_metrics["bootstrap"] is not None
            else "- Centered seven-date block p: unavailable"
        ),
        "",
        "This is a weather-only feature screen. It is not a trading result.",
        "",
        "## Decisive rolling-Ridge gates",
        "",
    ]
    report.extend(
        f"- {name}: {value}"
        for name, value in summary["decisive_rolling_ridge_screen"]["gates"].items()
    )
    report.extend(
        [
            "",
            "## Diagnostic fixed-weight gates",
            "",
        ]
    )
    report.extend(
        f"- {name}: {value}"
        for name, value in summary["diagnostic_fixed_screen"]["gates"].items()
    )
    report.extend(
        [
            "",
            "## Audit",
            "",
            "```json",
            json.dumps(audit, indent=2, sort_keys=True),
            "```",
            "",
        ]
    )
    (output_dir / "analysis_report.md").write_text(
        "\n".join(report), encoding="utf-8"
    )
    return summary


def evaluate(
    *,
    policy_path: Path,
    nbm_path: Path,
    native_dir: Path,
    lcd_path: Path,
    source_recheck_manifest: Path,
    output_dir: Path,
) -> dict[str, Any]:
    policy = json.loads(policy_path.read_text(encoding="utf-8"))
    schedule, lock_hashes = verify_policy(policy, policy_path)
    forecasts, forecast_hashes = load_forecasts(nbm_path, native_dir)
    targets, target_hashes = load_targets(lcd_path)
    validate_input_lineage(
        forecasts,
        targets,
        policy=policy,
        policy_path=policy_path,
    )
    recheck_sha256 = validate_source_recheck_manifest(
        source_recheck_manifest,
        policy_path=policy_path,
        forecast_hashes=forecast_hashes,
    )
    paired, exclusions, audit = assemble_rows(
        schedule, forecasts, targets, policy
    )
    ridge_predictions, ridge_audit = walk_forward_ridge(paired)
    audit["rolling_ridge"] = ridge_audit
    fixed_scored = score_fixed_screen(paired, audit)
    ridge_scored = score_rolling_ridge(
        ridge_predictions,
        audit,
        ridge_audit,
    )
    return write_outputs(
        output_dir,
        policy=policy,
        policy_path=policy_path,
        paired=paired,
        ridge_predictions=ridge_predictions,
        exclusions=exclusions,
        audit=audit,
        fixed_scored=fixed_scored,
        ridge_scored=ridge_scored,
        input_hashes={
            **forecast_hashes,
            **target_hashes,
            str(source_recheck_manifest): recheck_sha256,
        },
        lock_hashes=lock_hashes,
    )


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--policy", type=Path, default=DEFAULT_POLICY)
    parser.add_argument("--nbm-jsonl", type=Path, required=True)
    parser.add_argument("--native-dir", type=Path, required=True)
    parser.add_argument("--lcd-targets", type=Path, required=True)
    parser.add_argument("--source-recheck-manifest", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()
    summary = evaluate(
        policy_path=args.policy,
        nbm_path=args.nbm_jsonl,
        native_dir=args.native_dir,
        lcd_path=args.lcd_targets,
        source_recheck_manifest=args.source_recheck_manifest,
        output_dir=args.output_dir,
    )
    print(json.dumps(summary, indent=2, sort_keys=True, allow_nan=False))
    return 0 if summary["passed"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
