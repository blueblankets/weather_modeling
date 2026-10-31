from __future__ import annotations

import pytest

from scripts.research import build_ndfd_parser_acceptance_sidecar_v1 as sidecar


def alignment_row(key: str, digest: str, receipt: str) -> dict:
    return {
        "source_object_key": key,
        "source_object_sha256": digest,
        "successful_get_receipt_utc": receipt,
        "availability_basis": "successful_get_response_receipt",
        "station": "KATL",
        "band": 1,
    }


def object_clock(digest: str, receipt: str, parser: str, ledger: str) -> dict:
    return {
        "sha256": digest,
        "get_receipt_utc": receipt,
        "parser_completed_utc": parser,
        "ledger_recorded_utc": ledger,
        "get_to_parse_seconds": 0.4,
        "get_to_ledger_record_seconds": 0.41,
    }


def test_sidecar_adds_parser_timing_without_changing_get_receipt_basis() -> None:
    key = "YGUZ98_KWBN_202610290016"
    digest = "a" * 64
    receipt = "2026-10-29T00:30:00Z"
    rows = [alignment_row(key, digest, receipt)]
    clocks = {
        key: object_clock(
            digest,
            receipt,
            "2026-10-29T00:30:00.400Z",
            "2026-10-29T00:30:00.410Z",
        )
    }

    result = sidecar.enrich_alignment_rows(rows, clocks)

    assert result[0]["availability_basis"] == "successful_get_response_receipt"
    assert result[0]["successful_get_receipt_utc"] == receipt
    assert result[0]["source_parser_completed_utc"] == "2026-10-29T00:30:00.400Z"
    assert result[0]["source_ledger_entry_timestamp_preappend_utc"] == "2026-10-29T00:30:00.410Z"
    assert result[0]["source_get_to_parser_completion_seconds"] == 0.4


def test_sidecar_rejects_hash_mismatch() -> None:
    key = "YGUZ98_KWBN_202610290016"
    digest = "a" * 64
    rows = [alignment_row(key, digest, "2026-10-29T00:30:00Z")]
    clocks = {
        key: object_clock(
            "b" * 64,
            "2026-10-29T00:30:00Z",
            "2026-10-29T00:30:00.400Z",
            "2026-10-29T00:30:00.410Z",
        )
    }

    with pytest.raises(ValueError, match="not bound to ledger"):
        sidecar.enrich_alignment_rows(rows, clocks)


def test_sidecar_rejects_receipt_mismatch() -> None:
    key = "YGUZ98_KWBN_202610290016"
    digest = "a" * 64
    rows = [alignment_row(key, digest, "2026-10-29T00:30:01Z")]
    clocks = {
        key: object_clock(
            digest,
            "2026-10-29T00:30:00Z",
            "2026-10-29T00:30:00.400Z",
            "2026-10-29T00:30:00.410Z",
        )
    }

    with pytest.raises(ValueError, match="receipt differs from ledger"):
        sidecar.enrich_alignment_rows(rows, clocks)
