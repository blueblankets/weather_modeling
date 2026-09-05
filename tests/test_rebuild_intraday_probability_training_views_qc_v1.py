from __future__ import annotations

import importlib.util
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
PROGRAM = ROOT / "scripts/research/rebuild_intraday_probability_training_views_qc_v1.py"
SPEC = importlib.util.spec_from_file_location("training_view_qc_rebuild", PROGRAM)
assert SPEC and SPEC.loader
REBUILD = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(REBUILD)


def test_derived_config_preserves_model_contract_and_binds_corrected_panel() -> None:
    base = {
        "training_view_id": "base_view",
        "station": "KLAX",
        "panel_input": {"sha256": "old"},
        "decision_group": {"expected_thresholds_f": [65.0, 70.0, 75.0]},
        "feature_allowlist": ["max_temp_so_far_f"],
        "target_contract": {"threshold_label_prefix": "y_ge_"},
    }
    panel = {
        "panel_path": "data/new_panel.csv.gz",
        "panel_bytes": 123,
        "panel_sha256": "a" * 64,
        "manifest_path": "reports/panel.json",
        "manifest_sha256": "b" * 64,
        "validation_path": "reports/validation.json",
        "validation_sha256": "c" * 64,
    }
    run_config = {
        "output_data_root": "data/processed/qc_views",
        "output_report_root": "reports/research/qc_views",
        "claim_scope": "test_only",
    }

    result = REBUILD.derived_training_config(base, panel, run_config)

    assert result["decision_group"] == base["decision_group"]
    assert result["feature_allowlist"] == base["feature_allowlist"]
    assert result["target_contract"] == base["target_contract"]
    assert result["panel_input"]["sha256"] == "a" * 64
    assert result["output"]["path"].startswith("data/processed/qc_views/KLAX/")
    assert result["training_view_id"].endswith("_observation_qc_v1")
