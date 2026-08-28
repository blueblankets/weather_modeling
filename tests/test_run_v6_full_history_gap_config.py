from __future__ import annotations

import hashlib
import importlib.util
import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts/research/run_v6_full_history_months.py"
SPEC = importlib.util.spec_from_file_location("v6_full_history_runner", SCRIPT)
runner = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(runner)


def test_runtime_config_binds_exact_mounted_terminal_gap_evidence(tmp_path):
    raw = tmp_path / "raw"
    evidence = raw / "recovery/package/terminal_source_gap_evidence.json"
    evidence.parent.mkdir(parents=True)
    evidence.write_bytes(b'{"schema_version":2}\n')
    digest = hashlib.sha256(evidence.read_bytes()).hexdigest()
    lineage = {"collection_id": "hrrr_zarr_every_cycle_v1"}
    config = {
        "source_families": {
            "hrrr_temp_v1": {
                "checkpoint_root": (
                    "gs://bucket/intraday-data-foundation-v1/base/hrrr_temp"
                ),
                "recovery_checkpoint_root": (
                    "gs://bucket/intraday-data-foundation-v1/recovery/hrrr_temp"
                ),
            }
        },
        "source_recovery_overlay": {
            "terminal_gap_evidence": {
                "raw_root_relative_path": (
                    "recovery/package/terminal_source_gap_evidence.json"
                ),
                "expected_sha256": digest,
                "expected_lineage_by_family": {"hrrr_temp_v1": lineage},
            }
        },
    }
    canonical = {"source_roots": {"hrrr_temp_v1": {}}}
    output = runner.build_runtime_config(
        tmp_path, config, canonical, raw, tmp_path / "work"
    )
    derived = json.loads(output.read_text())
    assert derived["gap_evidence"]["hrrr_temp_v1"] == {
        "path": "recovery/package/terminal_source_gap_evidence.json",
        "type": "source_retry_terminal_dispositions_v2",
        "expected_sha256": digest,
        "family_key": "hrrr_temp_v1",
        "expected_lineage": lineage,
    }
    assert derived["source_roots"]["hrrr_temp_v1"][
        "overlay_root_relatives"
    ] == ["recovery/hrrr_temp"]
