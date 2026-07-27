"""Audit and package holdout prediction lineage from NOAA-native records."""

from __future__ import annotations

import argparse
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd


ROOT = Path(__file__).resolve().parent.parent.parent
POLICY_PATH = ROOT / "reports/research/market_prior_correction/locked_policy.json"
DEFAULT_PREDICTIONS = (
    ROOT
    / "reports/research/market_prior_correction/holdout_weather_base"
    / "causal_predictions.csv"
)
DEFAULT_QUOTE_DIR = ROOT / "data/market_candles/market_prior_holdout"
DEFAULT_NATIVE_DIRS = [
    ROOT / "data/intraday_weather_model_backfill/noaa_native_core_t24",
    ROOT / "data/intraday_weather_model_backfill/locked_t24_native",
]
DEFAULT_OUTPUT_DIR = (
    ROOT / "data/market_candles/market_prior_holdout/evaluation_inputs"
)
MODELS = ["hrrr_conus", "gfs_025"]
TIMEZONES = {
    "KATL": "America/New_York",
    "KBOS": "America/New_York",
    "KDCA": "America/New_York",
    "KDEN": "America/Denver",
    "KHOU": "America/Chicago",
    "KLAX": "America/Los_Angeles",
    "KMIA": "America/New_York",
    "KNYC": "America/New_York",
    "KPHL": "America/New_York",
    "KPHX": "America/Phoenix",
    "KSEA": "America/Los_Angeles",
    "KSFO": "America/Los_Angeles",
}


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def normalized_text_sha256(path: Path) -> str:
    content = path.read_text(encoding="utf-8").replace("\r\n", "\n")
    return hashlib.sha256(content.encode("utf-8")).hexdigest()


def utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def load_native(
    directories: list[Path], stations: list[str]
) -> tuple[pd.DataFrame, int]:
    columns = [
        "station",
        "model_key",
        "run_time_utc",
        "forecast_valid_time_utc",
        "daily_target_date_local",
        "daily_max_temp_f_for_target_date",
        "daily_extrema_availability_time_utc",
        "noaa_grib_url",
        "noaa_idx_url",
        "noaa_byte_range",
        "noaa_object_last_modified_utc",
        "raw_response_sha256",
        "status",
    ]
    frames: list[pd.DataFrame] = []
    for directory in directories:
        for station in stations:
            path = directory / f"snapshots_{station.lower()}.csv"
            if path.exists():
                frames.append(
                    pd.read_csv(path, usecols=columns, low_memory=False)
                )
    if not frames:
        raise RuntimeError("No NOAA-native snapshot files found")
    rows = pd.concat(frames, ignore_index=True)
    rows = rows[
        rows["model_key"].isin(MODELS)
        & rows["daily_max_temp_f_for_target_date"].notna()
    ].copy()
    key = [
        "station",
        "model_key",
        "run_time_utc",
        "forecast_valid_time_utc",
    ]
    conflict_columns = [
        "daily_target_date_local",
        "daily_max_temp_f_for_target_date",
        "daily_extrema_availability_time_utc",
        "noaa_grib_url",
        "noaa_idx_url",
        "noaa_byte_range",
        "noaa_object_last_modified_utc",
        "raw_response_sha256",
        "status",
    ]
    conflicts = (
        rows.groupby(key, dropna=False)[conflict_columns]
        .nunique(dropna=False)
        .gt(1)
        .any(axis=1)
    )
    conflict_count = int(conflicts.sum())
    rows = rows.sort_values("noaa_object_last_modified_utc").drop_duplicates(
        key, keep="last"
    )
    return rows, conflict_count


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--predictions", type=Path, default=DEFAULT_PREDICTIONS)
    parser.add_argument(
        "--quotes", type=Path, default=DEFAULT_QUOTE_DIR / "holdout_quotes.csv"
    )
    parser.add_argument(
        "--coverage",
        type=Path,
        default=DEFAULT_QUOTE_DIR / "holdout_quotes.coverage.csv",
    )
    parser.add_argument(
        "--quote-evidence",
        type=Path,
        default=DEFAULT_QUOTE_DIR / "holdout_quote_evidence_canonical.jsonl",
    )
    parser.add_argument(
        "--market-manifest",
        type=Path,
        default=DEFAULT_QUOTE_DIR / "holdout_market_manifest.json",
    )
    parser.add_argument(
        "--native-dir", action="append", type=Path, dest="native_dirs"
    )
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    args = parser.parse_args()

    policy = json.loads(POLICY_PATH.read_text(encoding="utf-8"))
    start = policy["holdout_start"]
    end = policy["holdout_end"]
    stations = list(policy["holdout_protocol"]["required_stations"])
    all_predictions = pd.read_csv(args.predictions, low_memory=False)
    all_predictions["event_date"] = all_predictions["event_date"].astype(str)
    predictions = all_predictions[
        all_predictions["event_date"].between(start, end)
        & all_predictions["station"].isin(stations)
    ].copy()
    predictions = predictions.sort_values(["station", "event_date"])
    expected = pd.MultiIndex.from_product(
        [stations, pd.date_range(start, end).strftime("%Y-%m-%d")],
        names=["station", "event_date"],
    )
    prediction_index = pd.MultiIndex.from_frame(
        predictions[["station", "event_date"]]
    )
    violations: list[dict[str, str]] = []
    if predictions.duplicated(["station", "event_date"]).any():
        violations.append({"reason": "duplicate_predictions", "detail": ""})
    for key in expected.difference(prediction_index):
        violations.append(
            {
                "reason": "missing_prediction",
                "detail": f"{key[0]} {key[1]}",
            }
        )
    for key in prediction_index.difference(expected):
        violations.append(
            {
                "reason": "unexpected_prediction",
                "detail": f"{key[0]} {key[1]}",
            }
        )

    native, native_conflicts = load_native(
        args.native_dirs or DEFAULT_NATIVE_DIRS, stations
    )
    if native_conflicts:
        violations.append(
            {
                "reason": "conflicting_duplicate_native_rows",
                "detail": str(native_conflicts),
            }
        )
    datetime_columns = [
        "run_time_utc",
        "forecast_valid_time_utc",
        "daily_extrema_availability_time_utc",
        "noaa_object_last_modified_utc",
    ]
    for column in datetime_columns:
        native[column] = pd.to_datetime(native[column], utc=True, errors="coerce")

    proven_rows = 0
    for prediction in predictions.itertuples(index=False):
        decision = pd.Timestamp(prediction.decision_time)
        if decision.tzinfo is None:
            decision = decision.tz_localize("UTC")
        else:
            decision = decision.tz_convert("UTC")
        for model in MODELS:
            run = pd.Timestamp(getattr(prediction, f"{model}_run_time_utc"))
            available = pd.Timestamp(
                getattr(prediction, f"{model}_availability_time_utc")
            )
            run = run.tz_localize("UTC") if run.tzinfo is None else run.tz_convert("UTC")
            available = (
                available.tz_localize("UTC")
                if available.tzinfo is None
                else available.tz_convert("UTC")
            )
            group = native[
                native["station"].eq(prediction.station)
                & native["model_key"].eq(model)
                & native["run_time_utc"].eq(run)
                & native["daily_target_date_local"].astype(str).eq(
                    prediction.event_date
                )
                & native["daily_max_temp_f_for_target_date"].notna()
            ].copy()
            reasons: list[str] = []
            if run > decision or available > decision:
                reasons.append("selected_after_decision")
            if group.empty:
                reasons.append("native_group_missing")
            else:
                proven_rows += len(group)
                if group["forecast_valid_time_utc"].nunique() != 24:
                    reasons.append(
                        "incomplete_local_day:"
                        f"{group['forecast_valid_time_utc'].nunique()}"
                    )
                valid_times = (
                    group["forecast_valid_time_utc"].dropna().sort_values()
                )
                local_dates = valid_times.dt.tz_convert(
                    TIMEZONES[prediction.station]
                ).dt.strftime("%Y-%m-%d")
                if not local_dates.eq(prediction.event_date).all():
                    reasons.append("forecast_valid_time_wrong_local_date")
                if len(valid_times) > 1 and not valid_times.diff().dropna().eq(
                    pd.Timedelta(hours=1)
                ).all():
                    reasons.append("noncontiguous_hourly_forecast")
                if not group["status"].eq("ok").all():
                    reasons.append("non_ok_native_rows")
                provenance = [
                    "noaa_grib_url",
                    "noaa_idx_url",
                    "noaa_byte_range",
                    "noaa_object_last_modified_utc",
                ]
                if group[provenance].isna().any().any():
                    reasons.append("missing_noaa_provenance")
                expected_prefix = (
                    "https://noaa-hrrr-bdp-pds.s3.amazonaws.com/"
                    if model == "hrrr_conus"
                    else "https://noaa-gfs-bdp-pds.s3.amazonaws.com/"
                )
                if not group["noaa_grib_url"].astype(str).str.startswith(
                    expected_prefix
                ).all():
                    reasons.append("unexpected_noaa_grib_host")
                if not (
                    group["noaa_idx_url"].astype(str)
                    == group["noaa_grib_url"].astype(str) + ".idx"
                ).all():
                    reasons.append("idx_grib_url_mismatch")
                if not group["noaa_byte_range"].astype(str).str.fullmatch(
                    r"\d+-\d+"
                ).all():
                    reasons.append("invalid_noaa_byte_range")
                if not group["raw_response_sha256"].astype(str).str.fullmatch(
                    r"[0-9a-fA-F]{64}"
                ).all():
                    reasons.append("invalid_raw_response_sha256")
                observed_available = group[
                    "daily_extrema_availability_time_utc"
                ].max()
                if observed_available != available:
                    reasons.append("availability_mismatch")
                if (group["noaa_object_last_modified_utc"] > decision).any():
                    reasons.append("object_modified_after_decision")
                model_values = pd.to_numeric(
                    group["daily_max_temp_f_for_target_date"], errors="coerce"
                )
                if model_values.nunique(dropna=True) != 1 or not np.isclose(
                    model_values.dropna().iloc[0],
                    float(getattr(prediction, model)),
                    atol=1e-6,
                ):
                    reasons.append("daily_max_value_mismatch")
            for reason in reasons:
                violations.append(
                    {
                        "reason": reason,
                        "detail": (
                            f"{prediction.station} {prediction.event_date} "
                            f"{model} {run.isoformat()}"
                        ),
                    }
                )

    quotes = pd.read_csv(args.quotes, low_memory=False)
    evidence = pd.read_json(
        args.quote_evidence, lines=True, convert_dates=False
    )
    evidence = evidence.sort_values("retrieved_at_utc").drop_duplicates(
        ["station", "event_date", "bracket_ticker"], keep="last"
    )
    actuals = (
        evidence.assign(
            actual_temp=pd.to_numeric(evidence["actual_temp"], errors="coerce")
        )
        .groupby(["station", "event_date"])["actual_temp"]
        .agg(["min", "max"])
    )
    prediction_actuals = predictions.set_index(["station", "event_date"])[
        "actual_temp"
    ]
    common = prediction_actuals.index.intersection(actuals.index)
    missing_actuals = len(expected.difference(actuals.index))
    if missing_actuals:
        violations.append(
            {
                "reason": "missing_kalshi_actual",
                "detail": str(missing_actuals),
            }
        )
    mismatched_actuals = int(
        (
            ~np.isclose(
                prediction_actuals.loc[common].astype(float),
                actuals.loc[common, "min"].astype(float),
            )
            | ~np.isclose(
                actuals.loc[common, "min"].astype(float),
                actuals.loc[common, "max"].astype(float),
            )
        ).sum()
    )
    if mismatched_actuals:
        violations.append(
            {
                "reason": "kalshi_acis_actual_mismatch",
                "detail": str(mismatched_actuals),
            }
        )

    args.output_dir.mkdir(parents=True, exist_ok=True)
    prediction_path = args.output_dir / "holdout_predictions.csv"
    violation_path = args.output_dir / "native_lineage_violations.csv"
    lineage_path = args.output_dir / "holdout_lineage.json"
    predictions.to_csv(prediction_path, index=False)
    pd.DataFrame(violations, columns=["reason", "detail"]).to_csv(
        violation_path, index=False
    )
    market_manifest = json.loads(
        args.market_manifest.read_text(encoding="utf-8")
    )
    expected_policy_hash = normalized_text_sha256(POLICY_PATH)
    expected_collector_hash = normalized_text_sha256(
        ROOT / "scripts/research/collect_market_prior_holdout_quotes.py"
    )
    manifest_hash_failures = int(
        market_manifest.get("quote_sha256") != sha256(args.quotes)
    ) + int(
        market_manifest.get("coverage_sha256") != sha256(args.coverage)
    ) + int(
        market_manifest.get("canonical_evidence_sha256")
        != sha256(args.quote_evidence)
    ) + int(
        market_manifest.get("policy_normalized_sha256")
        != expected_policy_hash
    ) + int(
        market_manifest.get("collector_normalized_sha256")
        != expected_collector_hash
    )
    if manifest_hash_failures:
        violations.append(
            {
                "reason": "market_manifest_hash_mismatch",
                "detail": str(manifest_hash_failures),
            }
        )
    lineage = {
        "generated_at_utc": utc_now(),
        "prediction_rows": len(predictions),
        "expected_prediction_rows": len(expected),
        "native_provenance_rows": proven_rows,
        "native_timestamp_violations": len(violations),
        "market_api_enumeration_complete": bool(
            market_manifest["enumeration_complete"]
            and market_manifest.get("dataset_complete", False)
        ),
        "kalshi_acis_actual_mismatches": mismatched_actuals,
        "prediction_sha256": sha256(prediction_path),
        "quote_sha256": sha256(args.quotes),
        "coverage_sha256": sha256(args.coverage),
        "market_manifest_sha256": sha256(args.market_manifest),
        "quote_evidence_sha256": sha256(args.quote_evidence),
        "violation_report_sha256": sha256(violation_path),
    }
    lineage_path.write_text(
        json.dumps(lineage, indent=2, sort_keys=True), encoding="utf-8"
    )
    print(json.dumps(lineage, indent=2, sort_keys=True))
    return 0 if not violations and lineage["market_api_enumeration_complete"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
