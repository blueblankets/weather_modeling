from __future__ import annotations

import hashlib
import importlib.util
import json
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parent.parent
REPAIR_PATH = ROOT / "scripts" / "research" / "rebind_nbm_source_recheck_manifest.py"
REPAIR_SPEC = importlib.util.spec_from_file_location("rebind_nbm_source_recheck", REPAIR_PATH)
assert REPAIR_SPEC and REPAIR_SPEC.loader
repair = importlib.util.module_from_spec(REPAIR_SPEC)
REPAIR_SPEC.loader.exec_module(repair)

EVALUATOR_PATH = ROOT / "scripts" / "research" / "evaluate_nbm_native_feature.py"
EVALUATOR_SPEC = importlib.util.spec_from_file_location("evaluate_nbm_native_feature", EVALUATOR_PATH)
assert EVALUATOR_SPEC and EVALUATOR_SPEC.loader
evaluator = importlib.util.module_from_spec(EVALUATOR_SPEC)
EVALUATOR_SPEC.loader.exec_module(evaluator)


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _source_manifest(path: Path, nbm_sha: str, comparator_sha: str) -> dict:
    return {
        "tool": "recheck_nbm_feature_sources",
        "complete": True,
        "errors": [],
        "conflicted_sources": [],
        "checked_source_count": 2,
        "unique_source_url_count": 2,
        "expected_config_sha256": "a" * 64,
        "inputs": [
            {
                "kind": "nbm",
                "path": "/opt/original/state/nbm.jsonl",
                "sha256": nbm_sha,
                "status": "ok",
            },
            {
                "kind": "comparator",
                "path": "/opt/original/state/comparator.jsonl",
                "sha256": comparator_sha,
                "status": "ok",
            },
        ],
        "source_pairs": [{"unchanged": True}],
    }


def test_rebind_requires_exact_bytes_and_preserves_source_evidence(tmp_path: Path) -> None:
    nbm = tmp_path / "nbm.jsonl"
    comparator = tmp_path / "comparator.jsonl"
    nbm.write_bytes(b'{"model":"nbm"}\n')
    comparator.write_bytes(b'{"model":"gfs"}\n')
    original = _source_manifest(tmp_path, _sha(nbm.read_bytes()), _sha(comparator.read_bytes()))
    source = tmp_path / "source-recheck.json"
    source.write_text(json.dumps(original), encoding="utf-8")

    rebound = repair.build_rebound_manifest(
        source,
        nbm_path=nbm,
        comparator_path=comparator,
    )

    assert json.loads(source.read_text(encoding="utf-8")) == original
    assert rebound["source_pairs"] == original["source_pairs"]
    rebound_by_kind = {item["kind"]: item for item in rebound["inputs"]}
    assert rebound_by_kind["nbm"]["path"] == str(nbm.resolve())
    assert rebound_by_kind["comparator"]["path"] == str(comparator.resolve())
    assert rebound_by_kind["nbm"]["sha256"] == original["inputs"][0]["sha256"]
    assert rebound_by_kind["comparator"]["sha256"] == original["inputs"][1]["sha256"]
    proof = rebound["identity_binding_repair"]["forecast_byte_equivalence"]
    assert proof["nbm"]["original_path"] == "/opt/original/state/nbm.jsonl"
    assert proof["comparator"]["original_path"] == "/opt/original/state/comparator.jsonl"
    assert rebound["identity_binding_repair"]["source_recheck_evidence_modified"] is False


def test_rebind_fails_closed_on_any_byte_mismatch_and_writes_nothing(tmp_path: Path) -> None:
    nbm = tmp_path / "nbm.jsonl"
    comparator = tmp_path / "comparator.jsonl"
    nbm.write_bytes(b"retained-nbm\n")
    comparator.write_bytes(b"different-comparator\n")
    source = tmp_path / "source-recheck.json"
    source.write_text(
        json.dumps(_source_manifest(tmp_path, _sha(nbm.read_bytes()), _sha(b"expected\n"))),
        encoding="utf-8",
    )
    output = tmp_path / "rebound.json"

    with pytest.raises(repair.IdentityRepairError, match="comparator SHA-256 mismatch"):
        repair.write_rebound_manifest(
            source,
            nbm_path=nbm,
            comparator_path=comparator,
            output_path=output,
        )
    assert not output.exists()


def test_rebound_paths_satisfy_locked_evaluator_identity_check(tmp_path: Path) -> None:
    nbm = tmp_path / "nbm.jsonl"
    comparator = tmp_path / "comparator.jsonl"
    policy = tmp_path / "policy.json"
    nbm.write_bytes(b"nbm\n")
    comparator.write_bytes(b"comparator\n")
    policy.write_bytes(b"policy\n")
    source = tmp_path / "source-recheck.json"
    manifest = _source_manifest(tmp_path, _sha(nbm.read_bytes()), _sha(comparator.read_bytes()))
    manifest["expected_config_sha256"] = evaluator.file_sha256(policy)
    source.write_text(json.dumps(manifest), encoding="utf-8")
    rebound = repair.build_rebound_manifest(
        source,
        nbm_path=nbm,
        comparator_path=comparator,
    )
    rebound_path = tmp_path / "rebound.json"
    rebound_path.write_text(json.dumps(rebound), encoding="utf-8")

    observed = evaluator.validate_source_recheck_manifest(
        rebound_path,
        policy_path=policy,
        forecast_hashes={
            str(nbm): evaluator.file_sha256(nbm),
            str(comparator): evaluator.file_sha256(comparator),
        },
    )
    assert observed == evaluator.file_sha256(rebound_path)
