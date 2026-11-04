"""Independent audit must recover only pinned Git newline transformations."""
from __future__ import annotations

import importlib.util
import hashlib
import json
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts/research/audit_researcher6_r5_clean_source_v1.py"
SPEC = importlib.util.spec_from_file_location("audit_clean_source", SCRIPT)
assert SPEC is not None and SPEC.loader is not None
AUDIT = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(AUDIT)


def test_exact_crlf_reconstruction_does_not_mutate_original(tmp_path, monkeypatch):
    monkeypatch.setattr(AUDIT, "ROOT", tmp_path)
    monkeypatch.setattr(AUDIT, "SCRATCH", tmp_path / "reconstructed")
    source = tmp_path / "metadata" / "example.json"
    source.parent.mkdir()
    raw = b'{\n  "one": 1,\n  "two": 2\n}\n'
    expected = raw.replace(b"\n", b"\r\n")
    source.write_bytes(raw)
    recovered = AUDIT.frozen_metadata(source, hashlib.sha256(expected).hexdigest(), len(expected))
    assert recovered != source
    assert recovered.read_bytes() == expected
    assert source.read_bytes() == raw
    assert AUDIT.reconstructed["metadata/example.json"]["restored_crlf_count"] == 4


def test_reject_arbitrary_content_change(tmp_path, monkeypatch):
    monkeypatch.setattr(AUDIT, "ROOT", tmp_path)
    monkeypatch.setattr(AUDIT, "SCRATCH", tmp_path / "reconstructed")
    source = tmp_path / "metadata.json"
    source.write_bytes(b'{"some": "different"}\n')
    expected = b'{"some": "thing"}\r\n'
    with pytest.raises(ValueError, match="source differs"):
        AUDIT.frozen_metadata(source, hashlib.sha256(expected).hexdigest(), len(expected))


def test_reject_any_path_outside_approved_clean_checkout(tmp_path, monkeypatch):
    accepted = tmp_path / "approved"
    accepted.mkdir()
    outsider = tmp_path / "other.json"
    outsider.write_bytes(b"{}\n")
    monkeypatch.setattr(AUDIT, "ROOT", accepted)
    with pytest.raises(ValueError):
        AUDIT.frozen_metadata(outsider, hashlib.sha256(outsider.read_bytes()).hexdigest())


def test_clean_local_b_sidecar_matches_original_manifest():
    sidecar = AUDIT.ROOT / "reports/research/full_history_feature_mechanisms_v1/sidecars/B.csv.gz"
    assert sidecar.is_file()
    assert AUDIT.sha_file(sidecar) == AUDIT.B_SIDECAR_SHA


def test_manifest_absolute_b_sidecar_path_is_redirected_before_open():
    r5 = AUDIT.load_r5_scorer()
    manifest_path = AUDIT.ROOT / "reports/research/full_history_feature_mechanisms_v1/sidecars/B.MANIFEST.json"
    declared = json.loads(manifest_path.read_text(encoding="utf-8"))["output"]["path"]
    actual = r5.family.resolve(declared)
    assert actual == AUDIT.ROOT / "reports/research/full_history_feature_mechanisms_v1/sidecars/B.csv.gz"
    assert AUDIT.sha_file(actual) == AUDIT.B_SIDECAR_SHA
    assert AUDIT.source_redirects["B_sidecar"]["foreign_source_path_opened"] is False
