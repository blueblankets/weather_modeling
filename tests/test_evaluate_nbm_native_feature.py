from __future__ import annotations

import hashlib
import importlib.util
import json
from datetime import datetime, timedelta
from pathlib import Path

import pandas as pd
import pytest


ROOT = Path(__file__).resolve().parent.parent
MODULE_PATH = ROOT / "scripts" / "research" / "evaluate_nbm_native_feature.py"
SPEC = importlib.util.spec_from_file_location("evaluate_nbm_native_feature", MODULE_PATH)
assert SPEC and SPEC.loader
evaluator = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(evaluator)


def _cycle_before(valid_time: str, model: str) -> datetime:
    valid = evaluator.parse_utc(valid_time, field="valid")
    if model == "hrrr_conus":
        return valid - timedelta(hours=6)
    allowed = {0, 6, 12, 18} if model == "gfs_025" else {1, 7, 13, 19}
    candidate = valid.replace(minute=0, second=0, microsecond=0)
    while candidate.hour not in allowed or candidate >= valid:
        candidate -= timedelta(hours=1)
    return candidate


def _policy() -> dict:
    schedule = []
    for target_date in evaluator.frozen_dates():
        for station, station_info in evaluator.FROZEN_STATIONS.items():
            valid_times = evaluator.expected_local_valid_times(
                target_date, station_info["timezone"]
            )
            models = {}
            for model in evaluator.MODELS:
                models[model] = {
                    "cycle_utc": evaluator.iso_utc(
                        _cycle_before(valid_times[0], model)
                    ),
                    "expected_valid_times_utc": valid_times,
                }
            schedule.append(
                {
                    "station": station,
                    "target_date": target_date,
                    "decision_time_utc": evaluator.expected_decision_time(
                        target_date, station_info["timezone"]
                    ),
                    "models": models,
                }
            )
    return {
        "name": "nbm_native_feature_v1",
        "policy_count": 1,
        "baseline_weights": evaluator.BASELINE_WEIGHTS,
        "candidate_weights": evaluator.CANDIDATE_WEIGHTS,
        "bootstrap_draws": 100_000,
        "bootstrap_seed": 20_260_726,
        "block_length": 7,
        "alpha": 0.05,
        "minimum_complete_dates": 114,
        "minimum_complete_rows": 342,
        "minimum_absolute_improvement_f": 0.10,
        "minimum_relative_improvement_pct": 2.0,
        "minimum_improved_stations": 2,
        "maximum_station_degradation_f": 0.10,
        "latency_margin_minutes": 15,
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
        "design_sha256": "pending",
        "fixed_formulas": {
            "role": "diagnostic_only_not_decisive",
            "coefficient_training_permitted": False,
        },
        "implementation_hashes_sha256": {
            "scripts/research/evaluate_nbm_native_feature.py": "pending"
        },
        "stations": evaluator.FROZEN_STATIONS,
        "scheduled_station_dates": schedule,
    }


def _forecast_row(
    station: str,
    model: str,
    cycle_text: str,
    valid_text: str,
    decision_text: str,
    temperature: float,
) -> dict:
    cycle = evaluator.parse_utc(cycle_text, field="cycle")
    valid = evaluator.parse_utc(valid_text, field="valid")
    forecast_hour = int((valid - cycle).total_seconds() // 3600)
    grib_url, idx_url = evaluator.expected_source_urls(
        model, cycle, forecast_hour
    )
    available = evaluator.parse_utc(decision_text, field="decision") - timedelta(
        hours=1
    )
    byte_start, byte_end, object_length = 100, 199, 1000
    return {
        "station": station,
        "station_lat": evaluator.FROZEN_STATIONS[station]["lat"],
        "station_lon": evaluator.FROZEN_STATIONS[station]["lon"],
        "grid_lat": evaluator.FROZEN_STATIONS[station]["lat"] + 0.01,
        "grid_lon": evaluator.FROZEN_STATIONS[station]["lon"] + 0.01,
        "model_key": model,
        "source_kind": (
            "noaa_native_indexed_grib"
            if model == "nbm_core_v4"
            else "noaa_native_grib"
        ),
        "model_cycle_utc": cycle_text,
        "forecast_hour": forecast_hour,
        "forecast_valid_time_utc": valid_text,
        "decision_time_utc": decision_text,
        "temperature_2m_f": temperature,
        "noaa_grib_url": grib_url,
        "noaa_idx_url": idx_url,
        "noaa_grib_last_modified_utc": evaluator.iso_utc(available),
        "noaa_idx_last_modified_utc": evaluator.iso_utc(available),
        "noaa_grib_etag": '"grib-etag"',
        "noaa_idx_etag": '"idx-etag"',
        "raw_payload_sha256": hashlib.sha256(
            f"{station}/{model}/{valid_text}".encode()
        ).hexdigest(),
        "noaa_idx_sha256": hashlib.sha256(idx_url.encode()).hexdigest(),
        "noaa_byte_range": f"{byte_start}-{byte_end}",
        "noaa_grib_content_range": (
            f"bytes {byte_start}-{byte_end}/{object_length}"
        ),
        "noaa_range_content_length": byte_end - byte_start + 1,
        "noaa_grib_content_length": object_length,
        "noaa_idx_content_length": 500,
        "noaa_index_record": (
            f"1:{byte_start}:d=20230101:TMP:2 m above ground:"
            f"{forecast_hour} hour fcst:"
        ),
        "noaa_grib_head_status": 200,
        "noaa_idx_head_status": 200,
        "noaa_idx_http_status": 200,
        "noaa_grib_http_status": 206,
        "status": "ok",
    }


def _all_inputs(policy: dict) -> tuple[list[dict], list[dict]]:
    forecasts = []
    targets = []
    date_positions = {
        target_date: index
        for index, target_date in enumerate(evaluator.frozen_dates())
    }
    for item in policy["scheduled_station_dates"]:
        station = item["station"]
        target_date = item["target_date"]
        target = 50.0 + (int(target_date[-2:]) % 7)
        noise = 2.0 if date_positions[target_date] % 2 == 0 else -2.0
        targets.append(
            {
                "station": station,
                "source_station": policy["stations"][station]["lcd_station_id"],
                "lcd_station_id": policy["stations"][station]["lcd_station_id"],
                "target_date": target_date,
                "daily_max_dry_bulb_f": target,
                "source_url": (
                    "https://www.ncei.noaa.gov/data/local-climatological-data/"
                    f"{target_date[:4]}/{station}.csv"
                ),
                "retrieval_timestamp_utc": "2026-07-26T00:00:00Z",
                "source_http_status": 200,
                "source_response_sha256": hashlib.sha256(
                    f"{station}/{target_date}/lcd".encode()
                ).hexdigest(),
                "status": "ok",
            }
        )
        for model, model_spec in item["models"].items():
            model_max = target if model == "nbm_core_v4" else target + noise
            for valid_time in model_spec["expected_valid_times_utc"]:
                forecasts.append(
                    _forecast_row(
                        station,
                        model,
                        model_spec["cycle_utc"],
                        valid_time,
                        item["decision_time_utc"],
                        model_max,
                    )
                )
    return forecasts, targets


def _write_inputs(
    tmp_path: Path, policy: dict, forecasts: list[dict], targets: list[dict]
) -> tuple[Path, Path, Path, Path, Path]:
    implementation_paths = {
        "scripts/research/collect_nbm_native_t24.py": (
            ROOT / "scripts/research/collect_nbm_native_t24.py"
        ),
        "scripts/research/collect_noaa_native_feature_comparators.py": (
            ROOT / "scripts/research/collect_noaa_native_feature_comparators.py"
        ),
        "scripts/research/collect_ncei_lcd_daily_max.py": (
            ROOT / "scripts/research/collect_ncei_lcd_daily_max.py"
        ),
    }
    policy["immutable_input_hashes_sha256"] = {
        relative: evaluator.file_sha256(path)
        for relative, path in implementation_paths.items()
    }
    policy_path = tmp_path / "policy.json"
    policy_path.write_text(json.dumps(policy), encoding="utf-8")
    policy_sha256 = evaluator.file_sha256(policy_path)
    for row in forecasts:
        if row["model_key"] == "nbm_core_v4":
            row["experiment_config_sha256"] = policy_sha256
            row["collector_sha256"] = policy[
                "immutable_input_hashes_sha256"
            ]["scripts/research/collect_nbm_native_t24.py"]
        else:
            row["config_sha256"] = policy_sha256
            row["comparator_collector_sha256"] = policy[
                "immutable_input_hashes_sha256"
            ]["scripts/research/collect_noaa_native_feature_comparators.py"]
    for row in targets:
        row["experiment_config_sha256"] = policy_sha256
        row["target_collector_sha256"] = policy[
            "immutable_input_hashes_sha256"
        ]["scripts/research/collect_ncei_lcd_daily_max.py"]

    nbm_path = tmp_path / "nbm.jsonl"
    nbm_rows = [row for row in forecasts if row["model_key"] == "nbm_core_v4"]
    nbm_path.write_text(
        "".join(json.dumps(row) + "\n" for row in nbm_rows), encoding="utf-8"
    )
    native_dir = tmp_path / "native"
    native_dir.mkdir()
    comparator_path = native_dir / "noaa_native_comparators.jsonl"
    comparator_path.write_text(
        "".join(
            json.dumps(row) + "\n"
            for row in forecasts
            if row["model_key"] != "nbm_core_v4"
        ),
        encoding="utf-8",
    )
    target_path = tmp_path / "lcd.csv"
    pd.DataFrame(targets).to_csv(target_path, index=False)
    recheck_path = tmp_path / "source_recheck.json"
    recheck_path.write_text(
        json.dumps(
            {
                "tool": "recheck_nbm_feature_sources",
                "complete": True,
                "expected_config_sha256": policy_sha256,
                "errors": [],
                "conflicted_sources": [],
                "checked_source_count": 2,
                "unique_source_url_count": 2,
                "inputs": [
                    {
                        "kind": "nbm",
                        "path": str(nbm_path.resolve()),
                        "sha256": evaluator.file_sha256(nbm_path),
                        "status": "ok",
                    },
                    {
                        "kind": "comparator",
                        "path": str(comparator_path.resolve()),
                        "sha256": evaluator.file_sha256(comparator_path),
                        "status": "ok",
                    },
                ],
            }
        ),
        encoding="utf-8",
    )
    return policy_path, nbm_path, native_dir, target_path, recheck_path


def test_frozen_schedule_handles_dst_day_lengths() -> None:
    assert len(evaluator.frozen_dates()) == 120
    assert (
        len(
            evaluator.expected_local_valid_times(
                "2023-11-05", "America/New_York"
            )
        )
        == 25
    )
    assert evaluator.expected_decision_time(
        "2023-11-05", "America/New_York"
    ) == "2023-11-05T05:00:00Z"


def test_checked_in_generated_policy_is_accepted_and_hashed() -> None:
    policy_path = ROOT / "configs" / "nbm_native_feature_v1.json"
    policy = json.loads(policy_path.read_text(encoding="utf-8"))
    schedule, hashes = evaluator.verify_policy(policy, policy_path)
    assert len(schedule) == 360
    assert {
        (row["station"], row["target_date"]) for row in schedule
    } == {
        (station, target_date)
        for station in evaluator.FROZEN_STATIONS
        for target_date in evaluator.frozen_dates()
    }
    for relative, expected in policy["immutable_input_hashes_sha256"].items():
        if expected == "pending":
            assert relative not in hashes
        else:
            assert hashes[relative] == expected


def test_validate_source_certificate_rejects_late_data() -> None:
    policy = _policy()
    item = policy["scheduled_station_dates"][0]
    model = "nbm_core_v4"
    spec = item["models"][model]
    row = _forecast_row(
        item["station"],
        model,
        spec["cycle_utc"],
        spec["expected_valid_times_utc"][0],
        item["decision_time_utc"],
        55.0,
    )
    row["noaa_idx_last_modified_utc"] = item["decision_time_utc"]
    value, reasons = evaluator.validate_forecast_row(
        row,
        station=item["station"],
        model=model,
        cycle_utc=spec["cycle_utc"],
        valid_time_utc=spec["expected_valid_times_utc"][0],
        decision_time_utc=item["decision_time_utc"],
    )
    assert value is None
    assert "availability_after_decision" in reasons


def test_market_fields_and_populated_hash_mismatch_fail_closed(
    tmp_path: Path,
) -> None:
    with pytest.raises(evaluator.EvaluationError, match="market fields"):
        evaluator._assert_no_market_fields(
            {"station", "temperature_2m_f", "yes_bid"},
            source="synthetic",
        )

    policy = _policy()
    policy["implementation_hashes_sha256"] = {
        "scripts/research/evaluate_nbm_native_feature.py": "0" * 64
    }
    policy_path = tmp_path / "policy.json"
    policy_path.write_text(json.dumps(policy), encoding="utf-8")
    with pytest.raises(evaluator.EvaluationError, match="lock hash mismatch"):
        evaluator.verify_policy(policy, policy_path)


def test_policy_rejects_unregistered_rolling_ridge_change(
    tmp_path: Path,
) -> None:
    policy = _policy()
    policy["rolling_ridge"]["alpha"] = 0.5
    policy_path = tmp_path / "policy.json"
    policy_path.write_text(json.dumps(policy), encoding="utf-8")
    with pytest.raises(
        evaluator.EvaluationError,
        match="rolling-Ridge setting alpha",
    ):
        evaluator.verify_policy(policy, policy_path)


def test_policy_rejects_weaker_outcome_availability_lag(
    tmp_path: Path,
) -> None:
    policy = _policy()
    policy["rolling_ridge"]["minimum_outcome_availability_lag_hours"] = 23
    policy_path = tmp_path / "policy.json"
    policy_path.write_text(json.dumps(policy), encoding="utf-8")
    with pytest.raises(
        evaluator.EvaluationError,
        match="minimum_outcome_availability_lag_hours",
    ):
        evaluator.verify_policy(policy, policy_path)


def test_target_day_end_uses_station_timezone_and_exact_24h_boundary() -> None:
    atl_end = evaluator.target_day_end_utc(
        "2023-11-05", "America/New_York"
    )
    den_end = evaluator.target_day_end_utc(
        "2023-11-05", "America/Denver"
    )
    assert evaluator.iso_utc(atl_end) == "2023-11-06T05:00:00Z"
    assert evaluator.iso_utc(den_end) == "2023-11-06T07:00:00Z"

    prior_end = evaluator.target_day_end_utc(
        "2023-02-26", "America/New_York"
    )
    prediction_decision = evaluator.parse_utc(
        evaluator.expected_decision_time(
            "2023-02-28", "America/New_York"
        ),
        field="prediction decision",
    )
    assert prediction_decision - prior_end == timedelta(hours=24)


def test_standardized_ridge_uses_training_statistics_and_unpenalized_intercept() -> None:
    features = evaluator.np.array([[10.0], [20.0], [30.0], [40.0]])
    targets = evaluator.np.array([3.0, 5.0, 7.0, 9.0])
    prediction, fit = evaluator.standardized_ridge_predict(
        features,
        targets,
        evaluator.np.array([50.0]),
        alpha=1.0,
    )
    assert fit["feature_means"] == pytest.approx([25.0])
    assert fit["feature_scales"] == pytest.approx(
        [features[:, 0].std(ddof=0)]
    )
    assert prediction > targets.mean()

    constant_prediction, constant_fit = evaluator.standardized_ridge_predict(
        evaluator.np.ones((4, 1)) * 7.0,
        targets,
        evaluator.np.array([999.0]),
        alpha=1.0,
    )
    assert constant_fit["coefficients"] == pytest.approx([0.0])
    assert constant_prediction == pytest.approx(targets.mean())


def _paired_ridge_rows() -> pd.DataFrame:
    rows = []
    for date_index, target_date in enumerate(evaluator.frozen_dates()):
        for station_index, station in enumerate(evaluator.FROZEN_STATIONS):
            target = (
                55.0
                + 6.0 * evaluator.math.sin(date_index / 9.0)
                + station_index
            )
            noise = 2.5 if date_index % 2 == 0 else -2.5
            hrrr = target + noise
            gfs = target + 0.8 * noise
            nbm = target + 0.1 * noise
            baseline = 0.5 * hrrr + 0.5 * gfs
            candidate = 0.375 * hrrr + 0.375 * gfs + 0.25 * nbm
            rows.append(
                {
                    "station": station,
                    "target_date": target_date,
                    "decision_time_utc": evaluator.expected_decision_time(
                        target_date,
                        evaluator.FROZEN_STATIONS[station]["timezone"],
                    ),
                    "target_daily_max_f": target,
                    "hrrr_daily_max_f": hrrr,
                    "gfs_daily_max_f": gfs,
                    "nbm_daily_max_f": nbm,
                    "baseline_f": baseline,
                    "candidate_f": candidate,
                    "baseline_error_f": baseline - target,
                    "candidate_error_f": candidate - target,
                    "paired_improvement_f": abs(baseline - target)
                    - abs(candidate - target),
                }
            )
    return pd.DataFrame(rows)


def test_walk_forward_ridge_is_strictly_causal_and_windowed() -> None:
    paired = _paired_ridge_rows()
    predictions, audit = evaluator.walk_forward_ridge(paired)
    assert audit["prediction_dates"] == 80
    assert audit["prediction_station_dates"] == 240
    assert audit["warmup_station_dates"] == 120
    assert audit["all_training_target_dates_strictly_earlier"] is True
    assert audit["all_training_outcomes_meet_minimum_lag"] is True
    assert audit["total_too_recent_prior_outcomes_excluded"] == 0
    assert audit["minimum_observed_training_outcome_lag_hours"] == 24.0
    assert predictions.groupby("target_date")["station"].nunique().eq(3).all()
    assert predictions["ridge_train_rows"].min() == 40
    assert predictions["ridge_train_rows"].max() == 60
    assert (
        predictions["ridge_max_training_target_date"]
        < predictions["target_date"]
    ).all()
    first = predictions.sort_values(["target_date", "station"]).iloc[0]
    assert first["target_date"] == evaluator.frozen_dates()[40]
    assert first["ridge_train_start_date"] == evaluator.frozen_dates()[0]
    assert first["ridge_train_end_date"] == evaluator.frozen_dates()[39]
    last = predictions.sort_values(["target_date", "station"]).iloc[-1]
    assert last["ridge_train_start_date"] == evaluator.frozen_dates()[59]
    assert last["ridge_train_end_date"] == evaluator.frozen_dates()[118]
    assert (
        predictions["ridge_min_training_outcome_lag_hours"] >= 24.0
    ).all()
    assert predictions[
        "ridge_latest_training_outcome_available_at_utc"
    ].notna().all()
    assert predictions[
        "ridge_training_outcome_availability_json"
    ].str.startswith("[").all()


def test_too_recent_prior_target_is_excluded_by_timestamp_lag() -> None:
    paired = _paired_ridge_rows()
    station = "KATL"
    recent_target_date = evaluator.frozen_dates()[40]
    prediction_date = evaluator.frozen_dates()[41]
    recent_outcome_available = evaluator.target_day_end_utc(
        recent_target_date,
        evaluator.FROZEN_STATIONS[station]["timezone"],
    )
    adversarial_decision = evaluator.iso_utc(
        recent_outcome_available + timedelta(hours=23, minutes=59)
    )
    paired.loc[
        paired["station"].eq(station)
        & paired["target_date"].eq(prediction_date),
        "decision_time_utc",
    ] = adversarial_decision

    predictions, audit = evaluator.walk_forward_ridge(paired)
    row = predictions[
        predictions["station"].eq(station)
        & predictions["target_date"].eq(prediction_date)
    ].iloc[0]
    assert row["ridge_train_rows"] == 40
    assert row["ridge_train_end_date"] == evaluator.frozen_dates()[39]
    assert row["ridge_too_recent_prior_targets_excluded"] == 1
    assert json.loads(
        row["ridge_too_recent_prior_target_dates_json"]
    ) == [recent_target_date]
    assert row["ridge_min_training_outcome_lag_hours"] >= 24.0
    assert audit["total_too_recent_prior_outcomes_excluded"] == 1


def test_future_target_cannot_change_earlier_ridge_predictions() -> None:
    paired = _paired_ridge_rows()
    original, _ = evaluator.walk_forward_ridge(paired)
    future_date = evaluator.frozen_dates()[70]
    mutated = paired.copy()
    mutated.loc[
        mutated["target_date"].eq(future_date), "target_daily_max_f"
    ] += 10_000.0
    changed, _ = evaluator.walk_forward_ridge(mutated)
    comparison_dates = original["target_date"] <= future_date
    assert original.loc[
        comparison_dates, "ridge_baseline_f"
    ].to_numpy() == pytest.approx(
        changed.loc[comparison_dates, "ridge_baseline_f"].to_numpy()
    )
    assert original.loc[
        comparison_dates, "ridge_candidate_f"
    ].to_numpy() == pytest.approx(
        changed.loc[comparison_dates, "ridge_candidate_f"].to_numpy()
    )


def test_walk_forward_ridge_rejects_duplicate_eligibility_rows() -> None:
    paired = _paired_ridge_rows()
    duplicated = pd.concat([paired, paired.iloc[[0]]], ignore_index=True)
    with pytest.raises(
        evaluator.EvaluationError, match="duplicate station-date"
    ):
        evaluator.walk_forward_ridge(duplicated)


def test_decisive_ridge_failure_cannot_be_rescued_by_fixed_screen() -> None:
    paired = _paired_ridge_rows()
    audit = {
        "complete_dates": 120,
        "complete_station_dates": 360,
        "exclusion_reason_counts": {},
    }
    fixed = evaluator.score_fixed_screen(paired, audit)
    predictions, ridge_audit = evaluator.walk_forward_ridge(paired)
    predictions["ridge_candidate_f"] = predictions["ridge_baseline_f"] + 20.0
    predictions["ridge_candidate_error_f"] = (
        predictions["ridge_candidate_f"]
        - predictions["target_daily_max_f"]
    )
    predictions["ridge_paired_improvement_f"] = (
        predictions["ridge_baseline_error_f"].abs()
        - predictions["ridge_candidate_error_f"].abs()
    )
    ridge = evaluator.score_rolling_ridge(
        predictions,
        audit,
        ridge_audit,
    )
    assert fixed["passed"] is True
    assert ridge["passed"] is False
    assert ridge["gates"]["positive_delta_mae"] is False


def test_complete_case_mask_excludes_all_stations_for_one_missing_hour() -> None:
    policy = _policy()
    schedule = policy["scheduled_station_dates"][:3]
    # The first three rows are the three stations on the first scheduled date.
    forecasts, targets = _all_inputs(
        {**policy, "scheduled_station_dates": schedule}
    )
    missing = next(
        row
        for row in forecasts
        if row["station"] == "KATL" and row["model_key"] == "nbm_core_v4"
    )
    forecasts.remove(missing)
    paired, exclusions, audit = evaluator.assemble_rows(
        schedule,
        pd.DataFrame(forecasts),
        pd.DataFrame(targets),
        policy,
    )
    assert paired.empty
    assert len(exclusions) == 3
    assert audit["complete_dates"] == 0
    assert (
        exclusions["reason"].str.contains("nbm_core_v4:missing_valid_hour").sum()
        == 1
    )
    assert exclusions["reason"].str.contains("incomplete_date_mask").sum() == 2


def test_end_to_end_frozen_feature_pass_and_writes_all_outputs(
    tmp_path: Path,
) -> None:
    policy = _policy()
    forecasts, targets = _all_inputs(policy)
    policy_path, nbm_path, native_dir, target_path, recheck_path = _write_inputs(
        tmp_path, policy, forecasts, targets
    )
    output_dir = tmp_path / "output"
    summary = evaluator.evaluate(
        policy_path=policy_path,
        nbm_path=nbm_path,
        native_dir=native_dir,
        lcd_path=target_path,
        source_recheck_manifest=recheck_path,
        output_dir=output_dir,
    )
    assert summary["passed"] is True
    assert summary["decisive_screen"] == "causal_station_level_rolling_ridge"
    assert summary["audit"]["complete_dates"] == 120
    assert summary["audit"]["complete_station_dates"] == 360
    assert summary["audit"]["rolling_ridge"]["prediction_dates"] == 80
    fixed = summary["diagnostic_fixed_screen"]
    ridge = summary["decisive_rolling_ridge_screen"]
    assert fixed["role"] == "diagnostic_only_not_decisive"
    assert ridge["role"] == "decisive"
    assert fixed["metrics"]["delta_mae_f"] == pytest.approx(0.5)
    assert ridge["metrics"]["delta_mae_f"] > 0.1
    assert (
        fixed["metrics"]["bootstrap"]["one_sided_centered_p"]
        == pytest.approx(1 / 100_001)
    )
    assert fixed["gates"]["all_passed"] is True
    assert ridge["gates"]["all_passed"] is True
    assert (output_dir / "summary.json").is_file()
    assert len(pd.read_csv(output_dir / "paired_rows.csv")) == 360
    ridge_rows = pd.read_csv(output_dir / "rolling_ridge_rows.csv")
    assert len(ridge_rows) == 240
    assert (
        ridge_rows["ridge_max_training_target_date"]
        < ridge_rows["target_date"]
    ).all()
    assert pd.read_csv(output_dir / "exclusions.csv").empty
    assert "not a trading result" in (
        output_dir / "analysis_report.md"
    ).read_text(encoding="utf-8")
