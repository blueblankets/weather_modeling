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
