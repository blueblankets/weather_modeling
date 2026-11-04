"""Prospective preflight remains disabled and refuses altered frozen evidence."""

from __future__ import annotations

import hashlib
import importlib.util
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts/research/check_researcher6_prequential_shadow_readiness_v1.py"
SPEC = importlib.util.spec_from_file_location("prequential_shadow_gate", SCRIPT)
assert SPEC and SPEC.loader
SHADOW = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(SHADOW)


def test_recover_frozen_release_hash_only_from_exact_crlf_bytes(tmp_path, monkeypatch):
    monkeypatch.setattr(SHADOW, "ROOT", tmp_path)
    p = tmp_path / "proof.json"
    raw = b'{\n  "frozen": true\n}\n'
    expected = raw.replace(b"\n", b"\r\n")
    p.write_bytes(raw)
    proof = SHADOW.verified_checkout_release(
        p, hashlib.sha256(expected).hexdigest(), len(expected),
    )
    assert proof["checkout_recovery"] == "SHA_verified_CRLF_checkout_normalization"
    assert p.read_bytes() == raw
    with pytest.raises(RuntimeError, match="not verified"):
        SHADOW.verified_checkout_release(
            p, hashlib.sha256(b"different").hexdigest(), len(expected),
        )


def test_real_ledger_is_disabled_until_future_evidence_exists():
    readiness = SHADOW.run()
    assert readiness["status"] == "BLOCKED_NO_PROSPECTIVE_MODEL_OR_CONFIRMED_FUTURE_PAIR"
    assert readiness["eligible_confirmed_eight_station_dates"] == 0
    assert readiness["existing_B_accepted_event_records"] == 0
    assert readiness["candidate_inference_enabled"] is False
