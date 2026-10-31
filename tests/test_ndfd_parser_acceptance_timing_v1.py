from __future__ import annotations

import pytest

from scripts.research import audit_ndfd_parser_acceptance_timing_v1 as audit


def object_clock(
    key: str,
    *,
    receipt: str,
    parser: str,
    ledger: str,
) -> dict:
    return {
        "sha256": key[-64:],
        "get_receipt_utc": receipt,
        "parser_completed_utc": parser,
        "ledger_recorded_utc": ledger,
    }


def candidate(key: str, receipt: str, band: int = 1) -> dict:
    return {
        "station": "KATL",
        "event_date_if_unambiguous": "2026-10-29",
        "source_object_key": key,
        "source_object_sha256": key[-64:],
        "successful_get_receipt_utc": receipt,
        "availability_basis": "successful_get_response_receipt",
        "band": band,
    }


def test_parse_completion_must_precede_decision_and_falls_back_to_ready_object() -> None:
    old_key = "old-" + "a" * 64
    new_key = "new-" + "b" * 64
    rows = [
        candidate(old_key, "2026-10-29T09:00:00Z"),
        candidate(new_key, "2026-10-29T10:00:00Z"),
    ]
    clocks = {
        old_key: object_clock(
            old_key,
            receipt="2026-10-29T09:00:00Z",
            parser="2026-10-29T09:00:01Z",
            ledger="2026-10-29T09:00:01.010Z",
        ),
        new_key: object_clock(
            new_key,
            receipt="2026-10-29T10:00:00Z",
            parser="2026-10-29T10:30:00Z",
            ledger="2026-10-29T10:30:00.010Z",
        ),
    }

    selected = audit.select_latest_ready(
        rows,
        clocks,
        station="KATL",
        event_date="2026-10-29",
        decision_utc="2026-10-29T10:15:00Z",
        readiness="parser_complete",
    )

    assert selected == (old_key, 1, old_key[-64:])


def test_latest_get_receipt_ranks_ready_sources_even_if_older_parse_finished_later() -> None:
    old_key = "old-" + "c" * 64
    new_key = "new-" + "d" * 64
    rows = [
        candidate(old_key, "2026-10-29T09:00:00Z"),
        candidate(new_key, "2026-10-29T10:00:00Z"),
    ]
    clocks = {
        old_key: object_clock(
            old_key,
            receipt="2026-10-29T09:00:00Z",
            parser="2026-10-29T10:30:00Z",
            ledger="2026-10-29T10:30:00.010Z",
        ),
        new_key: object_clock(
            new_key,
            receipt="2026-10-29T10:00:00Z",
            parser="2026-10-29T10:01:00Z",
            ledger="2026-10-29T10:01:00.010Z",
        ),
    }

    selected = audit.select_latest_ready(
        rows,
        clocks,
        station="KATL",
        event_date="2026-10-29",
        decision_utc="2026-10-29T11:00:00Z",
        readiness="parser_complete",
    )

    assert selected == (new_key, 1, new_key[-64:])


def test_equal_latest_get_receipts_fail_closed() -> None:
    first_key = "one-" + "e" * 64
    second_key = "two-" + "f" * 64
    receipt = "2026-10-29T10:00:00Z"
    rows = [candidate(first_key, receipt), candidate(second_key, receipt, band=2)]
    clocks = {
        key: object_clock(
            key,
            receipt=receipt,
            parser="2026-10-29T10:00:01Z",
            ledger="2026-10-29T10:00:01.010Z",
        )
        for key in (first_key, second_key)
    }

    with pytest.raises(ValueError, match="ambiguous latest accepted source"):
        audit.select_latest_ready(
            rows,
            clocks,
            station="KATL",
            event_date="2026-10-29",
            decision_utc="2026-10-29T11:00:00Z",
            readiness="ledger_record",
        )


def test_compare_decisions_uses_captured_clock_field_names_for_every_basis() -> None:
    key = "one-" + "a" * 64
    receipt = "2026-10-29T10:00:00Z"
    rows = [candidate(key, receipt)]
    clocks = {
        key: object_clock(
            key,
            receipt=receipt,
            parser="2026-10-29T10:00:30Z",
            ledger="2026-10-29T10:00:30.010Z",
        )
    }
    decision_time = "2026-10-29T10:00:30.005Z"
    decisions = [{
        "station": "KATL",
        "event_date_fixed_lstd": "2026-10-29",
        "decision_time_utc": decision_time,
    }]

    result = audit.compare_decisions(rows, decisions, clocks, decision_time)

    available = result["availability_by_readiness_basis"]
    assert available["get_receipt"]["available_decision_rows"] == 1
    assert available["parser_complete"]["available_decision_rows"] == 1
    assert available["ledger_record"]["available_decision_rows"] == 0
    assert result["changes_relative_to_get_receipt_selection"]["ledger_record"][
        "get_receipt_source_available_but_basis_not_ready_rows"
    ] == 1
