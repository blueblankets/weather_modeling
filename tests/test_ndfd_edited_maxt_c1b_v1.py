from __future__ import annotations

import copy
from pathlib import Path

import pytest

from scripts.research import ndfd_edited_maxt_c1b_v1 as ndfd


def _audit_fixture(tmp_path: Path, parsed: dict) -> tuple[dict, str]:
    raw = tmp_path / "objects" / "sample.grb2"
    raw.parent.mkdir(parents=True)
    raw.write_bytes(b"frozen source bytes")

    key = "wmo/maxt/2026/10/29/YGUZ98_KWBN_202610290446"
    ledger_path = tmp_path / "collector_ledger.jsonl"
    ledger = ndfd.HashChainLedger(ledger_path)
    ledger.append({"entry_type": "SESSION_START"})
    ledger.append({
        "entry_type": "OBJECT_READY",
        "key": key,
        "bytes": raw.stat().st_size,
        "sha256": ndfd.hash_file(raw),
        "raw_path": raw.relative_to(tmp_path).as_posix(),
        "parsed": parsed,
    })
    return {"collection": {"ledger_path": str(ledger_path)}}, key


def _parsed_payload() -> dict:
    return {
        "parser_version": "ndfd_maxt_rasterio_v1",
        "wmo": {"issue_time_utc": "2026-10-29T04:46:00Z"},
        "grid": {"grid_id_sha256": "a" * 64},
        "bands": [{
            "band": 1,
            "forecast_reference_time_utc": "2026-10-29T00:00:00Z",
            "forecast_seconds": 43200,
            "valid_time_utc": "2026-10-30T00:00:00Z",
        }],
        "station_values": {"KATL": [{"max_temperature_f": 76.0}]},
    }


def test_full_audit_verifies_the_entire_reparsed_payload(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    recorded = _parsed_payload()
    config, _ = _audit_fixture(tmp_path, recorded)
    monkeypatch.setattr(ndfd, "parse_grib_file", lambda path, cfg, key: copy.deepcopy(recorded))

    result = ndfd.audit(config, repo_root=tmp_path, reparse=True)

    assert result["status"] == "PASS"
    assert result["audit_mode"] == "full_parser_reparse"
    assert result["reparsed_verified_objects"] == 1


@pytest.mark.parametrize("changed_section", ["station_values", "bands"])
def test_full_audit_rejects_reparsed_value_or_interval_mismatch(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, changed_section: str
) -> None:
    recorded = _parsed_payload()
    reparsed = copy.deepcopy(recorded)
    if changed_section == "station_values":
        reparsed["station_values"]["KATL"][0]["max_temperature_f"] = 76.1
    else:
        reparsed["bands"][0]["valid_time_utc"] = "2026-10-30T01:00:00Z"
    config, key = _audit_fixture(tmp_path, recorded)
    monkeypatch.setattr(ndfd, "parse_grib_file", lambda path, cfg, obj_key: reparsed)

    with pytest.raises(RuntimeError, match="parsed payload changed on reparse") as error:
        ndfd.audit(config, repo_root=tmp_path, reparse=True)

    assert key in str(error.value)


def test_hash_only_audit_is_explicit_and_skips_parser(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    config, _ = _audit_fixture(tmp_path, _parsed_payload())

    def forbidden_parse(*args, **kwargs):
        raise AssertionError("hash-only audit must not invoke the GRIB parser")

    monkeypatch.setattr(ndfd, "parse_grib_file", forbidden_parse)
    result = ndfd.audit(config, repo_root=tmp_path, reparse=False)

    assert result["status"] == "PASS"
    assert result["audit_mode"] == "hash_only"
    assert result["reparsed_verified_objects"] == 0


def test_windows_access_denied_keeps_collector_lock_live_when_process_table_misses_pid(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    lock_path = tmp_path / "collector.lock"
    original = '{"pid": 5548, "process_start_token": "old"}'
    lock_path.write_text(original, encoding="utf-8")
    monkeypatch.setattr(ndfd.os, "name", "nt")
    monkeypatch.setattr(ndfd, "_windows_pid_exists", lambda pid: False)
    monkeypatch.setattr(ndfd, "_windows_process_info", lambda pid: (False, None, 5))

    with pytest.raises(RuntimeError, match="collector already running under process id 5548"):
        ndfd.ProcessLock(lock_path).__enter__()

    assert lock_path.read_text(encoding="utf-8") == original


def test_windows_confirmed_missing_pid_can_recover_stale_lock(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    lock_path = tmp_path / "collector.lock"
    lock_path.write_text('{"pid": 5548}', encoding="utf-8")
    monkeypatch.setattr(ndfd.os, "name", "nt")
    monkeypatch.setattr(ndfd, "_windows_pid_exists", lambda pid: False)
    monkeypatch.setattr(
        ndfd,
        "_windows_process_info",
        lambda pid: (False, None, 87) if pid == 5548 else (True, "current", 0),
    )

    with ndfd.ProcessLock(lock_path):
        assert '"process_start_token":"current"' in lock_path.read_text(encoding="utf-8")

    assert not lock_path.exists()


def test_windows_access_denied_is_conservative_if_process_table_is_unavailable(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(ndfd, "_windows_pid_exists", lambda pid: None)
    monkeypatch.setattr(ndfd, "_windows_process_info", lambda pid: (False, None, 5))

    assert ndfd._pid_alive(5548)
