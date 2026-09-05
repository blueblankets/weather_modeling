from __future__ import annotations

import importlib.util
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
PROGRAM = ROOT / "scripts/research/rebuild_intraday_probability_panels_qc_v1.py"
SPEC = importlib.util.spec_from_file_location("panel_qc_rebuild", PROGRAM)
assert SPEC and SPEC.loader
REBUILD = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(REBUILD)


def test_derived_config_preserves_inputs_and_changes_output_namespace() -> None:
    base = {
        "schema_version": 1,
        "panel_id": "base_panel",
        "station": "KLAX",
        "event_date_start": "2025-09-01",
        "event_date_end": "2026-06-29",
        "inputs": {"observations": {"sha256": "a" * 64}},
    }
    policy = {"policy_id": "causal_isolated_spike_confirmation_v1"}
    run_config = {
        "output_data_root": "data/processed/qc",
        "output_report_root": "reports/research/qc",
        "claim_scope": "test_only",
    }

    result = REBUILD.derived_panel_config(base, policy, run_config)

    assert result["inputs"] == base["inputs"]
    assert result["observation_quality_policy"] == policy
    assert result["panel_id"] == "base_panel_observation_qc_v1"
    assert result["output"]["panel_path"].startswith("data/processed/qc/KLAX/")
    assert result["output"]["manifest_path"] == (
        "reports/research/qc/KLAX/PANEL_BUILD_V1.json"
    )
