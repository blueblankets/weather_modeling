from __future__ import annotations

import pytest

from scripts.research import build_ndfd_consumer_readiness_sidecar_v1 as readiness


def source_row(*, get: str = "2026-10-29T00:30:00Z", parser: str = "2026-10-29T00:30:00.400Z", ledger: str = "2026-10-29T00:30:00.410Z") -> dict:
    return {
        "source_object_key": "YGUZ98_KWBN_202610290016",
        "source_object_sha256": "a" * 64,
        "station": "KATL",
        "band": 1,
        "successful_get_receipt_utc": get,
        "source_parser_completed_utc": parser,
        "source_ledger_entry_timestamp_preappend_utc": ledger,
        "availability_basis": "successful_get_response_receipt",
    }


def test_consumer_ready_time_is_explicitly_unmeasured_and_fails_closed() -> None:
    row = source_row()

    result = readiness.add_unmeasured_consumer_state([row])[0]

    assert result["successful_get_receipt_utc"] == row["successful_get_receipt_utc"]
    assert result["source_parser_completed_utc"] == row["source_parser_completed_utc"]
    assert result["downstream_consumer_feature_ready_utc"] is None
    assert result["downstream_consumer_acceptance_status"] == "unmeasured_by_source_capture"


@pytest.mark.parametrize(
    "row, message",
    [
        (source_row(get="2026-10-29T00:30:01Z"), "parser completion precedes"),
        (source_row(parser="2026-10-29T00:30:00.420Z", ledger="2026-10-29T00:30:00.410Z"), "pre-append ledger timestamp precedes"),
    ],
)
def test_consumer_readiness_rejects_inconsistent_upstream_stage_clock(row: dict, message: str) -> None:
    with pytest.raises(ValueError, match=message):
        readiness.add_unmeasured_consumer_state([row])
