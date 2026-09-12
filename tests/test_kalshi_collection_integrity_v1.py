import hashlib
import json

import pytest

from scripts.research.kalshi_collection_integrity_v1 import (
    canonical_terminal_ledger_bytes,
    verify_collection_terminal_ledger,
)


def _build_collection(tmp_path):
    collector = tmp_path / "collector"
    records = []
    for day in ("2026-01-01", "2026-01-02"):
        for series in ("KXHIGHAUS", "KXHIGHLAX"):
            record = {
                "series_ticker": series,
                "event_date": day,
                "terminal_status": "accepted",
            }
            path = collector / "terminal" / series / f"{day}.json"
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(record), encoding="utf-8")
            records.append(record)
    ledger_bytes = canonical_terminal_ledger_bytes(records)
    (collector / "terminal_ledger.jsonl").write_bytes(ledger_bytes)
    ledger_sha = hashlib.sha256(ledger_bytes).hexdigest()
    manifest = {
        "start_date": "2026-01-01",
        "end_date": "2026-01-02",
        "expected_series": ["KXHIGHAUS", "KXHIGHLAX"],
        "expected_target_count": 4,
        "terminal_rows": 4,
        "terminal_status_counts": {"accepted": 4},
        "terminal_ledger_sha256": ledger_sha,
        "missing_or_unexamined": [],
    }
    (collector / "COLLECTION_MANIFEST.json").write_text(json.dumps(manifest), encoding="utf-8")
    return collector


def test_verify_collection_terminal_ledger_accepts_exact_reconstruction(tmp_path):
    collector = _build_collection(tmp_path)
    evidence = verify_collection_terminal_ledger(collector)
    assert evidence["verified"] is True
    assert evidence["terminal_rows"] == 4
    assert evidence["terminal_status_counts"] == {"accepted": 4}


def test_verify_collection_terminal_ledger_rejects_mutated_terminal(tmp_path):
    collector = _build_collection(tmp_path)
    path = collector / "terminal" / "KXHIGHLAX" / "2026-01-02.json"
    record = json.loads(path.read_text(encoding="utf-8"))
    record["terminal_status"] = "genuine_no_market"
    path.write_text(json.dumps(record), encoding="utf-8")
    with pytest.raises(ValueError, match="status counts mismatch|ledger SHA-256 mismatch"):
        verify_collection_terminal_ledger(collector)


def test_verify_collection_terminal_ledger_rejects_missing_terminal(tmp_path):
    collector = _build_collection(tmp_path)
    (collector / "terminal" / "KXHIGHLAX" / "2026-01-02.json").unlink()
    with pytest.raises(ValueError, match="key-set mismatch"):
        verify_collection_terminal_ledger(collector)
