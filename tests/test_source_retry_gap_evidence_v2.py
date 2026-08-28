from __future__ import annotations

import hashlib
import importlib.util
import json
import sys
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts/research"))

from forecast_adapter_v6.gaps import GapEvidenceSet, GapProvenError  # noqa: E402

VALIDATOR_PATH = (
    ROOT / "scripts/research/validate_intraday_probability_forecast_adapter_v6.py"
)
VALIDATOR_SPEC = importlib.util.spec_from_file_location(
    "independent_v6_validator", VALIDATOR_PATH
)
validator = importlib.util.module_from_spec(VALIDATOR_SPEC)
VALIDATOR_SPEC.loader.exec_module(validator)


FAMILY = "hrrr_temp_v1"
CYCLE = "2018-07-21T18:00:00Z"
LINEAGE = {
    "collection_id": "hrrr_zarr_every_cycle_v1",
    "collector_sha256": "1" * 64,
    "config_canonical_sha256": "2" * 64,
    "grid_map_canonical_sha256": "3" * 64,
    "model_key": "hrrr_conus",
}


def evidence_document():
    return {
        "schema_version": 2,
        "package_id": "intraday_probability_terminal_source_gaps_v2",
        "accepted_disposition": "accepted_terminal_source_gap",
        "accepted_counts_by_family": {FAMILY: 1},
        "review_required_count": 0,
        "review_required": [],
        "cycles": [
            {
                "family": FAMILY,
                "cycle_utc": CYCLE,
                "disposition": "accepted_terminal_source_gap",
                "retry_job_sha256": "4" * 64,
                "reviewed_evidence_content_sha256": "5" * 64,
                "reviewed_evidence_generation": "12345",
                "reviewed_terminal_row_sha256": "6" * 64,
                "reviewed_lineage": LINEAGE,
                "source_checks": {
                    "reviewed_zarr_probe": {
                        "available": False,
                        "response_status": 404,
                    },
                    "retry_terminal_binding": {
                        "status": "source_not_listed",
                        "source_recovery_method": (
                            "noaa_hrrr_aws_indexed_grib_range_v3"
                        ),
                    },
                    "exact_missing_native_objects": [
                        {"response_status": 404},
                        {"response_status": 404},
                    ],
                },
            }
        ],
    }


def build_config(path, payload):
    digest = hashlib.sha256(payload).hexdigest()
    return {
        "source_roots": {FAMILY: {}},
        "gap_evidence": {
            FAMILY: {
                "path": path.name,
                "type": "source_retry_terminal_dispositions_v2",
                "expected_sha256": digest,
                "expected_lineage": LINEAGE,
            }
        },
    }


def test_exact_source_retry_disposition_is_accepted(tmp_path):
    path = tmp_path / "terminal_source_gap_evidence.json"
    payload = json.dumps(evidence_document(), sort_keys=True).encode()
    path.write_bytes(payload)
    evidence = GapEvidenceSet(build_config(path, payload), tmp_path).load_all()
    assert evidence.is_accepted(FAMILY, CYCLE)


def test_source_retry_disposition_rejects_available_native_object(tmp_path):
    document = evidence_document()
    document["cycles"][0]["source_checks"]["exact_missing_native_objects"][0][
        "response_status"
    ] = 206
    path = tmp_path / "terminal_source_gap_evidence.json"
    payload = json.dumps(document, sort_keys=True).encode()
    path.write_bytes(payload)
    with pytest.raises(GapProvenError, match="invalid HRRR proof"):
        GapEvidenceSet(build_config(path, payload), tmp_path).load_all()


def test_independent_validator_reconstructs_same_exact_cycle_set():
    entry = {"expected_lineage": LINEAGE}
    assert validator._validate_source_retry_gap_doc(
        FAMILY, entry, evidence_document(), []
    ) == {CYCLE}
