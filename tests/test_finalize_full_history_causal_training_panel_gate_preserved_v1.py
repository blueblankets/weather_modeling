from __future__ import annotations

import hashlib
import json
import sys
from argparse import Namespace
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts" / "research"))

import finalize_full_history_causal_training_panel_gate_v1 as gate  # noqa: E402


def _months() -> list[str]:
    result: list[str] = []
    for year in range(2018, 2027):
        for month in range(1, 13):
            value = f"{year:04d}-{month:02d}"
            if gate.FROZEN_START_MONTH <= value <= gate.FROZEN_END_MONTH:
                result.append(value)
    return result


def _write_preserved_fixture(tmp_path: Path, monkeypatch) -> tuple[Path, dict, Path]:
    monkeypatch.setattr(gate, "C1_STATIONS", ("KLAX",))
    preserved = tmp_path / "preserved"
    stored = preserved / "raw" / "page2" / "klax" / "2018-07.dat.gz"
    stored.parent.mkdir(parents=True)
    payload = b"frozen raw bytes"
    stored.write_bytes(payload)

    rows: list[dict] = []
    gaps: list[dict] = []
    for month in _months():
        for product in gate.PRODUCTS:
            key = {"station": "KLAX", "target_month": month, "product": product}
            if month == "2018-07" and product == "page2":
                rows.append(
                    {
                        **key,
                        "status": "ok",
                        "stored_object_path": "raw/page2/klax/2018-07.dat.gz",
                        "stored_object_bytes": len(payload),
                        "stored_object_sha256": hashlib.sha256(payload).hexdigest(),
                    }
                )
            else:
                rows.append({**key, "status": "source_not_listed"})
                gaps.append({**key, "status": "source_not_listed"})

    terminal = preserved / "terminal_records.jsonl"
    terminal.write_text(
        "".join(json.dumps(row, sort_keys=True, separators=(",", ":")) + "\n" for row in rows),
        encoding="utf-8",
    )
    ledger_sha = gate.sha256_file(terminal)
    manifest = preserved / "manifest.json"
    manifest.write_text(json.dumps({"terminal_records_sha256": ledger_sha}), encoding="utf-8")
    audit = {
        "ledger": {"sha256": ledger_sha},
        "surface": {
            "history_start_month": gate.FROZEN_START_MONTH,
            "history_end_month": gate.FROZEN_END_MONTH,
        },
        "coverage": {"gaps": gaps},
    }
    return preserved, audit, stored


def test_preserved_archive_proves_terminal_identity_and_all_c1_ok_bytes(tmp_path: Path, monkeypatch) -> None:
    preserved, audit, _ = _write_preserved_fixture(tmp_path, monkeypatch)

    result = gate.verify_preserved_archive(preserved, audit)

    assert result["passed"] is True
    assert result["errors"] == []
    assert result["expected_c1_station_product_month_keys"] == 192
    assert result["ok_objects_physically_verified"] == 1
    assert result["explicit_gap_keys_verified"] == 191
    assert result["terminal_records_sha256"] == result["recovery_manifest_terminal_records_sha256"]
    assert result["terminal_records_sha256"] == result["frozen_audit_terminal_records_sha256"]


def test_preserved_archive_fails_closed_on_physical_object_hash_drift(tmp_path: Path, monkeypatch) -> None:
    preserved, audit, stored = _write_preserved_fixture(tmp_path, monkeypatch)
    stored.write_bytes(b"tampered frozen bytes")

    result = gate.verify_preserved_archive(preserved, audit)

    assert result["passed"] is False
    assert any("stored bytes" in error or "stored SHA-256" in error for error in result["errors"])


def test_preserved_archive_fails_closed_when_three_terminal_identities_disagree(tmp_path: Path, monkeypatch) -> None:
    preserved, audit, _ = _write_preserved_fixture(tmp_path, monkeypatch)
    manifest = preserved / "manifest.json"
    manifest.write_text(json.dumps({"terminal_records_sha256": "0" * 64}), encoding="utf-8")

    result = gate.verify_preserved_archive(preserved, audit)

    assert result["passed"] is False
    assert any("terminal ledger identity mismatch" in error for error in result["errors"])


def test_passed_in_non_pass_prerequisite_is_a_blocker(tmp_path: Path) -> None:
    passed = tmp_path / "pass.json"
    blocked = tmp_path / "blocked.json"
    passed.write_text(json.dumps({"verdict": "PASS"}), encoding="utf-8")
    blocked.write_text(json.dumps({"verdict": "BLOCKED"}), encoding="utf-8")

    evidence, blockers = gate.load_prerequisite_audits([passed, blocked])

    assert [item["verdict"] for item in evidence] == ["PASS", "BLOCKED"]
    assert [item["path"] for item in blockers] == [blocked.as_posix()]


def test_main_returns_zero_only_for_proven_lineage_without_passed_in_blocker(
    tmp_path: Path, monkeypatch
) -> None:
    audit_path = tmp_path / "audit.json"
    audit_path.write_text(
        json.dumps(
            {
                "surface": {
                    "history_start_month": gate.FROZEN_START_MONTH,
                    "history_end_month": gate.FROZEN_END_MONTH,
                },
                "coverage": {"gaps": []},
                "ledger": {"sha256": "a" * 64},
            }
        ),
        encoding="utf-8",
    )
    index = tmp_path / "INDEX.json"
    index.write_text("{}", encoding="utf-8")
    report_dir = tmp_path / "reports"
    args = Namespace(
        recovery_root=tmp_path / "preserved",
        current_upstream_root=None,
        frozen_observation_audit=audit_path,
        accepted_overlap_root=tmp_path / "overlap",
        accepted_overlap_index=index,
        prerequisite_audit=[],
        report_dir=report_dir,
    )
    monkeypatch.setattr(gate, "parse_args", lambda: args)
    monkeypatch.setattr(gate, "accepted_overlap_counts", lambda _root: {})
    monkeypatch.setattr(gate, "latest_terminal", lambda _path: {})
    monkeypatch.setattr(
        gate,
        "verify_preserved_archive",
        lambda _root, _audit: {"passed": True, "errors": [], "ok_objects_physically_verified": 1},
    )

    assert gate.main() == 0
    assert json.loads((report_dir / "FINAL_PANEL_AUDIT.json").read_text())["verdict"] == "PASS"

    monkeypatch.setattr(
        gate,
        "verify_preserved_archive",
        lambda _root, _audit: {"passed": False, "errors": ["lineage mismatch"], "ok_objects_physically_verified": 0},
    )
    assert gate.main() == 2
    assert json.loads((report_dir / "FINAL_PANEL_AUDIT.json").read_text())["verdict"] == "BLOCKED"
