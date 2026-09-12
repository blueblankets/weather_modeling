import json

import pytest

from scripts.research.update_kalshi_calendar_power_v1 import planning_mde, run


def test_frozen_182_date_mde_reproduces_prior_audit():
    result = planning_mde(182)
    assert result["absolute_rps_mde"] == pytest.approx(0.007622968788689353)
    assert result["relative_rps_mde_percent"] == pytest.approx(12.22261678196072)


def test_mde_scales_only_with_inverse_sqrt_calendar_dates():
    mde_200 = planning_mde(200)["absolute_rps_mde"]
    mde_250 = planning_mde(250)["absolute_rps_mde"]
    assert mde_200 == pytest.approx(0.00727184876, rel=1e-8)
    assert mde_250 == pytest.approx(0.00650413926, rel=1e-8)


def test_power_update_reads_evaluable_calendar_count_without_model_fit(tmp_path):
    missingness = tmp_path / "MISSINGNESS_AND_CONFLICTS.json"
    missingness.write_text(
        json.dumps({"settlement_evaluable": {"calendar_dates": 250, "station_dates": 4300}}),
        encoding="utf-8",
    )
    validation = tmp_path / "EXPANDED_ARCHIVE_VALIDATION.json"
    validation.write_text(
        json.dumps(
            {
                "verdict": "PASS",
                "errors": [],
                "expanded_coverage": {"evaluable_calendar_dates": 250, "evaluable_station_dates": 4300},
                "inputs": {
                    "expanded_source_manifest_sha256": "a" * 64,
                    "coverage_csv_sha256": "b" * 64,
                    "source_chain": {"normalized_dataset_manifest_sha256": "c" * 64},
                },
            }
        ),
        encoding="utf-8",
    )
    output = tmp_path / "POWER_UPDATE.json"
    payload = run(missingness, validation, output)
    assert payload["effective_calendar_date_sample_size"] == 250
    assert payload["settlement_evaluable_station_dates"] == 4300
    assert payload["planning_parameters"]["candidate_model_refit"] is False
    assert payload["input"]["validation_verdict"] == "PASS"
    assert output.exists()


def test_power_update_rejects_failed_validation_or_count_drift(tmp_path):
    missingness = tmp_path / "MISSINGNESS_AND_CONFLICTS.json"
    missingness.write_text(
        json.dumps({"settlement_evaluable": {"calendar_dates": 250, "station_dates": 4300}}),
        encoding="utf-8",
    )
    validation = tmp_path / "EXPANDED_ARCHIVE_VALIDATION.json"
    output = tmp_path / "POWER_UPDATE.json"
    validation.write_text(
        json.dumps(
            {
                "verdict": "FAIL",
                "errors": [{"type": "tamper"}],
                "expanded_coverage": {"evaluable_calendar_dates": 250, "evaluable_station_dates": 4300},
            }
        ),
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="must PASS"):
        run(missingness, validation, output)

    validation.write_text(
        json.dumps(
            {
                "verdict": "PASS",
                "errors": [],
                "expanded_coverage": {"evaluable_calendar_dates": 249, "evaluable_station_dates": 4300},
            }
        ),
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="count mismatch"):
        run(missingness, validation, output)
