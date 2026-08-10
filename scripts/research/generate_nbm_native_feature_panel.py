"""Generate the immutable, weather-only NBM native feature experiment panel.

This module performs calendar arithmetic only. It does not inspect target
temperatures, forecast values, decoded GRIB data, or market data.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
from typing import Any, Iterable
from zoneinfo import ZoneInfo


ROOT = Path(__file__).resolve().parents[2]
DEFAULT_OUTPUT = ROOT / "configs" / "nbm_native_feature_v1.json"
DESIGN_PATH = ROOT / "reports" / "research" / "nbm_native_feature" / "RESEARCH_DESIGN.md"
NBM_COLLECTOR_PATH = ROOT / "scripts" / "research" / "collect_nbm_native_t24.py"
IMPLEMENTATION_PATHS = (
    ROOT / "scripts" / "research" / "generate_nbm_native_feature_panel.py",
    NBM_COLLECTOR_PATH,
    ROOT / "scripts" / "research" / "collect_noaa_native_feature_comparators.py",
    ROOT / "scripts" / "research" / "collect_ncei_lcd_daily_max.py",
    ROOT / "scripts" / "research" / "evaluate_nbm_native_feature.py",
    ROOT / "scripts" / "research" / "recheck_nbm_feature_sources.py",
    ROOT / "scripts" / "research" / "gcp_nbm_native_feature_v1_startup.sh",
)
PENDING_RELOCK_PATHS: set[str] = set()

UTC = timezone.utc
TARGET_DAYS = (2, 5, 8, 11, 14, 17, 20, 23, 26, 28)
SEALED_STATIONS = ("KAUS", "KDFW", "KLAS", "KMDW", "KMSP", "KMSY", "KOKC", "KSAT")
SEALED_START = "2026-04-01"
SEALED_END = "2026-06-30"

STATIONS: dict[str, dict[str, Any]] = {
    "KATL": {
        "name": "Atlanta Hartsfield-Jackson",
        "timezone": "America/New_York",
        "lat": 33.6407,
        "lon": -84.4277,
        "lcd_station_id": "USW00013874",
    },
    "KDEN": {
        "name": "Denver International",
        "timezone": "America/Denver",
        "lat": 39.8561,
        "lon": -104.6737,
        "lcd_station_id": "USW00003017",
    },
    "KLAX": {
        "name": "Los Angeles International",
        "timezone": "America/Los_Angeles",
        "lat": 33.9425,
        "lon": -118.4081,
        "lcd_station_id": "USW00023174",
    },
}

MODEL_CYCLE_HOURS = {
    "hrrr_conus": 0,
    "gfs_025": 0,
    "nbm_core_v4": 1,
}


def iso_utc(value: datetime) -> str:
    return value.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def canonical_json_bytes(value: Any) -> bytes:
    return (
        json.dumps(value, indent=2, sort_keys=True, ensure_ascii=True).encode("ascii")
        + b"\n"
    )


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def target_dates() -> tuple[date, ...]:
    dates: list[date] = []
    year, month = 2023, 2
    for _ in range(12):
        dates.extend(date(year, month, day) for day in TARGET_DAYS)
        month += 1
        if month == 13:
            year += 1
            month = 1
    return tuple(dates)


def hourly_range(start: datetime, end: datetime) -> tuple[datetime, ...]:
    if start.tzinfo is None or end.tzinfo is None:
        raise ValueError("hourly boundaries must be timezone-aware")
    values: list[datetime] = []
    current = start.astimezone(UTC)
    end_utc = end.astimezone(UTC)
    while current < end_utc:
        values.append(current)
        current += timedelta(hours=1)
    if current != end_utc:
        raise ValueError("local-day UTC boundaries are not whole hours")
    return tuple(values)


def local_day_schedule(target: date, timezone_name: str) -> dict[str, Any]:
    zone = ZoneInfo(timezone_name)
    start_local = datetime.combine(target, time.min, tzinfo=zone)
    end_local = datetime.combine(target + timedelta(days=1), time.min, tzinfo=zone)
    start_utc = start_local.astimezone(UTC)
    end_utc = end_local.astimezone(UTC)
    decision_utc = end_utc - timedelta(hours=24)
    valid_times = hourly_range(start_utc, end_utc)
    return {
        "target_interval_start_local": start_local.isoformat(),
        "target_interval_end_local": end_local.isoformat(),
        "target_interval_start_utc": iso_utc(start_utc),
        "target_interval_end_utc": iso_utc(end_utc),
        "decision_time_utc": iso_utc(decision_utc),
        "decision_time_local": decision_utc.astimezone(zone).isoformat(),
        "expected_valid_times_utc": [iso_utc(value) for value in valid_times],
        "expected_local_day_hours": len(valid_times),
    }


def cycle_for_decision(decision_time_utc: str, cycle_hour: int) -> datetime:
    decision = datetime.fromisoformat(decision_time_utc.replace("Z", "+00:00"))
    cycle = datetime.combine(decision.date(), time(cycle_hour), tzinfo=UTC)
    if cycle >= decision:
        raise ValueError(
            f"fixed {cycle_hour:02d}Z cycle is not nominally before {decision_time_utc}"
        )
    return cycle


def forecast_hours(cycle: datetime, valid_times_utc: Iterable[str]) -> list[int]:
    hours: list[int] = []
    for raw_valid in valid_times_utc:
        valid = datetime.fromisoformat(raw_valid.replace("Z", "+00:00"))
        seconds = (valid - cycle).total_seconds()
        if seconds < 0 or seconds % 3600:
            raise ValueError(f"valid time {raw_valid} is not an hourly lead from {iso_utc(cycle)}")
        hours.append(int(seconds // 3600))
    if len(hours) != len(set(hours)):
        raise ValueError("forecast-hour schedule contains duplicates")
    return hours


def model_job(
    *,
    model: str,
    station: str,
    target: date,
    schedule: dict[str, Any],
) -> dict[str, Any]:
    cycle = cycle_for_decision(
        schedule["decision_time_utc"],
        MODEL_CYCLE_HOURS[model],
    )
    return {
        "job_id": f"{model}_{station}_{target.isoformat()}",
        "model": model,
        "station": station,
        "target_date_local": target.isoformat(),
        "cycle_utc": iso_utc(cycle),
        "cycle_hour_utc": MODEL_CYCLE_HOURS[model],
        "decision_time_utc": schedule["decision_time_utc"],
        "forecast_hours": forecast_hours(cycle, schedule["expected_valid_times_utc"]),
        "expected_valid_times_utc": schedule["expected_valid_times_utc"],
        "expected_projection_count": schedule["expected_local_day_hours"],
        "selection": "fixed_cycle_fail_closed_no_fallback",
    }


def build_config(root: Path = ROOT) -> dict[str, Any]:
    design_path = root / DESIGN_PATH.relative_to(ROOT)
    design_relative = str(design_path.relative_to(root)).replace("\\", "/")
    immutable_hashes = {
        design_relative: (
            "pending"
            if design_relative in PENDING_RELOCK_PATHS
            else sha256_file(design_path)
        )
    }
    for original_path in IMPLEMENTATION_PATHS:
        relative = str(original_path.relative_to(ROOT)).replace("\\", "/")
        path = root / original_path.relative_to(ROOT)
        immutable_hashes[relative] = (
            "pending"
            if relative in PENDING_RELOCK_PATHS
            else sha256_file(path)
        )
    dates = target_dates()
    panel: list[dict[str, Any]] = []
    nbm_jobs: list[dict[str, Any]] = []
    comparator_jobs: list[dict[str, Any]] = []

    for target in dates:
        for station, details in STATIONS.items():
            schedule = local_day_schedule(target, str(details["timezone"]))
            jobs = {
                model: model_job(
                    model=model,
                    station=station,
                    target=target,
                    schedule=schedule,
                )
                for model in MODEL_CYCLE_HOURS
            }
            panel.append(
                {
                    "station_date_id": f"{station}_{target.isoformat()}",
                    "station": station,
                    "target_date_local": target.isoformat(),
                    **schedule,
                    "model_job_ids": {
                        model: job["job_id"] for model, job in jobs.items()
                    },
                }
            )
            nbm_jobs.append(jobs["nbm_core_v4"])
            comparator_jobs.extend((jobs["hrrr_conus"], jobs["gfs_025"]))

    nbm_collector_configs: dict[str, dict[str, Any]] = {}
    for station, details in STATIONS.items():
        station_jobs = [job for job in nbm_jobs if job["station"] == station]
        nbm_collector_configs[station] = {
            "latency_margin_minutes": 15,
            "stations": {
                station: {
                    "lat": details["lat"],
                    "lon": details["lon"],
                }
            },
            "jobs": [
                {
                    "cycle_utc": job["cycle_utc"],
                    "decision_time_utc": job["decision_time_utc"],
                    "forecast_hours": job["forecast_hours"],
                }
                for job in station_jobs
            ],
        }

    config: dict[str, Any] = {
        "name": "nbm_native_feature_v1",
        "schema_version": 1,
        "status": "locked_pre_access",
        "policy_count": 1,
        "baseline_weights": {
            "hrrr_conus": 0.5,
            "gfs_025": 0.5,
            "nbm_core_v4": 0.0,
        },
        "candidate_weights": {
            "hrrr_conus": 0.375,
            "gfs_025": 0.375,
            "nbm_core_v4": 0.25,
        },
        "latency_margin_minutes": 15,
        "alpha": 0.05,
        "generated_by": "scripts/research/generate_nbm_native_feature_panel.py",
        "design_source": "reports/research/nbm_native_feature/RESEARCH_DESIGN.md",
        "immutable_input_hashes_sha256": immutable_hashes,
        "data_access_boundary": {
            "generator_allowed_inputs": [
                "calendar and IANA timezone rules",
                "the design document bytes for SHA-256",
                "the NBM collector bytes for SHA-256",
            ],
            "generator_prohibited_inputs": [
                "decoded forecast values",
                "NOAA LCD target temperatures",
                "ACIS observations",
                "Kalshi endpoints or files",
                "prices, candles, order books, settlements, or outcomes",
            ],
            "market_files_required": False,
            "target_values_required": False,
            "forecast_values_required": False,
        },
        "panel_specification": {
            "station_order": list(STATIONS),
            "target_month_start": "2023-02",
            "target_month_end": "2024-01",
            "target_days_each_month": list(TARGET_DAYS),
            "scheduled_dates": len(dates),
            "scheduled_station_dates": len(panel),
            "sealed_geographic_stations": list(SEALED_STATIONS),
            "sealed_geographic_date_start": SEALED_START,
            "sealed_geographic_date_end": SEALED_END,
            "sealed_panel_overlap_permitted": False,
        },
        "stations": STATIONS,
        "decision_rule": {
            "formula": (
                "decision_time_utc = UTC(local midnight immediately after target date) "
                "- 24 elapsed hours"
            ),
            "target_interval": "[target date 00:00 local, next date 00:00 local)",
            "dst_rule": (
                "Include every integral UTC valid hour in the local interval; retain "
                "23-hour and 25-hour days without coercion."
            ),
        },
        "cycle_lock": {
            "hrrr_conus_cycle_hour_utc": 0,
            "gfs_025_cycle_hour_utc": 0,
            "nbm_core_v4_cycle_hour_utc": 1,
            "cycle_date_rule": "UTC calendar date containing decision_time_utc",
            "selection": "fixed nominal cycle; fail closed if unavailable; no fallback cycle",
            "rationale": (
                "The fixed 00Z HRRR/GFS and 01Z NBM runs are nominally initialized "
                "before every station-specific decision in this panel. Nominal cycle "
                "time is not treated as publication evidence: every required projection "
                "must later pass the object-timestamp availability gate."
            ),
        },
        "source_and_version_gates": {
            "provider": "NOAA public cloud archives only",
            "open_meteo_permitted": False,
            "legacy_reconstructed_files_permitted": False,
            "nbm_core_v4": {
                "source_base_url": "https://noaa-nbm-grib2-pds.s3.amazonaws.com",
                "source_bucket": "s3://noaa-nbm-grib2-pds",
                "grib_key_pattern": (
                    "blend.YYYYMMDD/01/core/blend.t01z.core.fXXX.co.grib2"
                ),
                "index_key_suffix": ".idx",
                "version": "NBM v4.1",
                "version_start_cycle_utc_inclusive": "2023-01-17T12:00:00Z",
                "version_end_cycle_utc_exclusive": "2024-05-15T12:00:00Z",
                "record_match": ":TMP:2 m above ground:XXX hour fcst:",
                "prohibited_record_qualifier": "ens std dev",
            },
            "hrrr_conus": {
                "source_base_url": "https://noaa-hrrr-bdp-pds.s3.amazonaws.com",
                "product": "CONUS wrfnat 2 m temperature",
                "grib_key_pattern": (
                    "hrrr.YYYYMMDD/conus/hrrr.t00z.wrfnatfXX.grib2"
                ),
                "index_key_suffix": ".idx",
            },
            "gfs_025": {
                "source_base_url": "https://noaa-gfs-bdp-pds.s3.amazonaws.com",
                "product": "GFS 0.25-degree pgrb2 2 m temperature",
                "grib_key_pattern": (
                    "gfs.YYYYMMDD/00/atmos/gfs.t00z.pgrb2.0p25.fXXX"
                ),
                "index_key_suffix": ".idx",
            },
        },
        "availability_and_integrity_gates": {
            "head_required_for": ["GRIB2 object", "index object"],
            "required_head_status": 200,
            "required_metadata": ["Last-Modified", "ETag", "Content-Length"],
            "projection_available_at": (
                "max(GRIB2 Last-Modified, index Last-Modified)"
            ),
            "run_day_available_at": "max availability across every required projection",
            "causal_gate": "run_day_available_at + 15 minutes <= decision_time_utc",
            "latency_margin_minutes": 15,
            "index_download_status": 200,
            "grib_range_download_status": 206,
            "exact_content_range_required": True,
            "repeat_head_before_evaluation": True,
            "fail_on_etag_or_length_change": True,
            "missing_projection_policy": "exclude station-date; no interpolation or fallback",
            "lineage_fields_required": [
                "source key and URL",
                "nominal cycle",
                "forecast projection and valid time",
                "GRIB and index Last-Modified",
                "GRIB and index ETag",
                "GRIB and index Content-Length",
                "byte range and Content-Range",
                "index body SHA-256",
                "GRIB message SHA-256",
                "access timestamps",
                "station coordinates and selected grid coordinates",
            ],
        },
        "forecast_definition": {
            "field": "deterministic TMP at 2 m above ground",
            "unit_conversion": "fahrenheit = (kelvin - 273.15) * 9 / 5 + 32",
            "rounding_before_maximum": False,
            "spatial_selection": "nearest frozen model grid point",
            "spatial_interpolation": "none",
            "daily_value": "maximum over exactly expected_valid_times_utc",
        },
        "fixed_formulas": {
            "baseline": "B = 0.50 * H + 0.50 * G",
            "candidate": "C = B + 0.25 * (N - B)",
            "candidate_expanded": "C = 0.375 * H + 0.375 * G + 0.25 * N",
            "primary_improvement": "delta_MAE = MAE(B, Y) - MAE(C, Y)",
            "date_improvement": (
                "d_t = mean_station(abs(B - Y) - abs(C - Y))"
            ),
            "candidate_count": 1,
            "coefficient_training_permitted": False,
            "role": "diagnostic_only_not_decisive",
        },
        "coverage_gates": {
            "complete_date_rule": (
                "all three stations have NOAA LCD target plus causally valid HRRR, "
                "GFS, and NBM values"
            ),
            "minimum_complete_dates": 114,
            "scheduled_dates": 120,
            "minimum_complete_station_dates": 342,
            "minimum_complete_rows": 342,
            "scheduled_station_dates": 360,
            "common_missing_mask_required": True,
            "failed_requests_and_exclusions_must_be_preserved": True,
        },
        "inference": {
            "unit": "complete scheduled target date with fixed three-station composition",
            "primary_metric": (
                "paired walk-forward mean absolute error improvement for "
                "station-level rolling Ridge"
            ),
            "diagnostic_fixed_metric": (
                "paired mean absolute error improvement for fixed 50/50 versus "
                "fixed 37.5/37.5/25"
            ),
            "alternative": "mean paired improvement is positive",
            "bootstrap": "centered circular moving-block bootstrap",
            "block_length_scheduled_dates": 7,
            "block_length_dates": 7,
            "draws": 100000,
            "bootstrap_draws": 100000,
            "seed": 20260726,
            "bootstrap_seed": 20260726,
            "p_value_formula": (
                "(1 + count(centered_bootstrap_mean >= observed_mean)) / 100001"
            ),
            "confidence_bound": "one-sided 95% uncentered percentile lower bound",
            "analysis_looks": 1,
            "optional_stopping_permitted": False,
            "pass_gates": {
                "delta_mae_positive": True,
                "minimum_absolute_improvement_f": 0.10,
                "minimum_relative_improvement": 0.02,
                "practical_gate_logic": "absolute OR relative",
                "maximum_one_sided_p_value_exclusive": 0.05,
                "lower_confidence_bound_positive": True,
                "minimum_improving_stations": 2,
                "maximum_station_degradation_f": 0.10,
            },
        },
        "gates": {
            "minimum_absolute_improvement_f": 0.10,
            "minimum_relative_improvement_pct": 2.0,
            "minimum_improved_stations": 2,
            "maximum_station_degradation_f": 0.10,
        },
        "rolling_ridge": {
            "alpha": 1.0,
            "alpha_tuning_permitted": False,
            "baseline_features": [
                "hrrr_daily_max_f",
                "gfs_daily_max_f",
            ],
            "candidate_features": [
                "hrrr_daily_max_f",
                "gfs_daily_max_f",
                "nbm_daily_max_f",
            ],
            "common_training_rows_required": True,
            "expected_prediction_dates_if_complete": 80,
            "fit_scope": "separate_per_station",
            "intercept": True,
            "minimum_history_observations": 40,
            "minimum_outcome_availability_lag_hours": 24,
            "minimum_prediction_dates": 74,
            "minimum_prediction_rows": 222,
            "outcome_availability_timestamp": (
                "UTC(local midnight immediately after training target date)"
            ),
            "outcome_eligibility_gate": (
                "outcome_available_at_utc + 24 hours <= "
                "prediction decision_time_utc"
            ),
            "role": "decisive",
            "standardization": "training_window_population_statistics",
            "standardization_ddof": 0,
            "target_date_gate": (
                "training target_date < prediction target_date"
            ),
            "training_window_observations": 60,
        },
        "panel": panel,
        "nbm_jobs": nbm_jobs,
        "comparator_jobs": comparator_jobs,
        "nbm_collector_configs": nbm_collector_configs,
    }
    return config


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument(
        "--check",
        action="store_true",
        help="Fail if the checked-in artifact differs from deterministic output.",
    )
    args = parser.parse_args()

    payload = canonical_json_bytes(build_config())
    if args.check:
        if not args.output.exists() or args.output.read_bytes() != payload:
            raise SystemExit(f"generated config is stale: {args.output}")
        print(f"canonical config verified: {args.output}")
        return 0

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_bytes(payload)
    print(
        json.dumps(
            {
                "output": str(args.output),
                "sha256": hashlib.sha256(payload).hexdigest(),
                "station_dates": 360,
            },
            sort_keys=True,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
