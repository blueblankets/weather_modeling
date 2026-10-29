from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

import pytest

from scripts.research import ndfd_edited_maxt_c1b_v1 as ndfd
from scripts.research import ndfd_interval_alignment_v1 as alignment


def test_12_hour_band_maps_to_one_partial_fixed_lstd_event_date() -> None:
    mapped = alignment.map_interval_to_lstd(
        "2026-10-29T12:00:00Z",
        "2026-10-30T00:00:00Z",
        "America/New_York",
    )

    assert mapped["interval_start_lstd"] == "2026-10-29T07:00:00"
    assert mapped["interval_end_lstd"] == "2026-10-29T19:00:00"
    assert mapped["event_dates_with_positive_overlap"] == ["2026-10-29"]
    assert mapped["event_date_if_unambiguous"] == "2026-10-29"
    assert mapped["fraction_of_one_settlement_day"] == 0.5
    assert mapped["right_boundary_at_lstd_midnight"] is False


def test_interval_crossing_fixed_lstd_midnight_is_not_assigned_to_one_date() -> None:
    mapped = alignment.map_interval_to_lstd(
        "2026-10-30T03:00:00Z",
        "2026-10-30T09:00:00Z",
        "America/Denver",
    )

    assert mapped["interval_start_lstd"] == "2026-10-29T20:00:00"
    assert mapped["interval_end_lstd"] == "2026-10-30T02:00:00"
    assert mapped["event_dates_with_positive_overlap"] == ["2026-10-29", "2026-10-30"]
    assert mapped["event_date_if_unambiguous"] is None
    assert mapped["alignment_status"] == "multiple_event_dates"


def test_right_endpoint_at_fixed_lstd_midnight_is_explicitly_ambiguous() -> None:
    mapped = alignment.map_interval_to_lstd(
        "2026-10-29T07:00:00Z",
        "2026-10-29T08:00:00Z",
        "America/Los_Angeles",
    )

    assert mapped["event_dates_with_positive_overlap"] == ["2026-10-28"]
    assert mapped["right_boundary_at_lstd_midnight"] is True
    assert mapped["event_date_if_unambiguous"] is None
    assert mapped["alignment_status"] == "right_boundary_at_lstd_midnight"


def test_interval_mapper_rejects_naive_datetimes() -> None:
    with pytest.raises(ValueError, match="timezone-aware"):
        alignment.map_interval_to_lstd(
            datetime(2026, 10, 29, 12),
            "2026-10-30T00:00:00Z",
            "America/New_York",
        )


def _fixture(tmp_path: Path, *, include_receipt: bool = True) -> tuple[dict, list[dict]]:
    raw = tmp_path / "data" / "raw" / "sample.grb2"
    raw.parent.mkdir(parents=True)
    raw.write_bytes(b"captured ndfd fixture")
    band = {
        "band": 1,
        "element": "MaxT",
        "unit": "C",
        "forecast_reference_time_utc": "2026-10-29T00:00:00Z",
        "forecast_seconds": 43200,
        "valid_time_utc": "2026-10-30T00:00:00Z",
    }
    parsed = {
        "parser_version": "ndfd_test_v1",
        "wmo": {"issue_time_utc": "2026-10-29T00:00:00Z"},
        "grid": {
            "grid_id_sha256": "a" * 64,
            "cells": {"KATL": {"row": 1, "col": 2, "cell_center_distance_m": 100.0}},
        },
        "bands": [band],
        "station_values": {
            "KATL": [{**band, "max_temperature_c": 24.0, "max_temperature_f": 75.2}],
        },
    }
    key = "wmo/maxt/2026/10/29/YGUZ98_KWBN_202610290016"
    entry = {
        "entry_type": "OBJECT_READY",
        "key": key,
        "bytes": raw.stat().st_size,
        "sha256": ndfd.hash_file(raw),
        "raw_path": raw.relative_to(tmp_path).as_posix(),
        "bucket_object_modified_utc": "2026-10-29T00:20:00Z",
        "parsed": parsed,
    }
    if include_receipt:
        entry["source_receipt_utc"] = "2026-10-29T00:30:00Z"
    ledger = ndfd.HashChainLedger(tmp_path / "data" / "raw" / "collector_ledger.jsonl")
    ledger.append({"entry_type": "SESSION_START"})
    ledger.append(entry)
    config = {
        "collection": {"ledger_path": "data/raw/collector_ledger.jsonl"},
        "stations": {"KATL": {"lat": 33.6, "lon": -84.4}},
        "station_timezones": {"KATL": "America/New_York"},
    }
    return config, ledger.entries


def test_materializer_keeps_local_receipt_separate_from_archive_modified(tmp_path: Path) -> None:
    config, entries = _fixture(tmp_path, include_receipt=False)

    rows = alignment.materialize_rows(config, entries, tmp_path, "b" * 64)

    assert len(rows) == 1
    assert rows[0]["successful_get_receipt_utc"] is None
    assert rows[0]["availability_basis"] == "unknown_no_local_receipt"
    assert rows[0]["archive_last_modified_utc"] == "2026-10-29T00:20:00Z"
    assert rows[0]["event_date_if_unambiguous"] == "2026-10-29"
    assert rows[0]["source_object_sha256"] == entries[-1]["sha256"]


def test_materializer_fails_closed_when_captured_bytes_change(tmp_path: Path) -> None:
    config, entries = _fixture(tmp_path)
    raw = tmp_path / entries[-1]["raw_path"]
    raw.write_bytes(b"changed")

    with pytest.raises(ValueError, match="byte count changed|hash changed"):
        alignment.materialize_rows(config, entries, tmp_path)


def test_materializer_rejects_malformed_local_receipt(tmp_path: Path) -> None:
    config, entries = _fixture(tmp_path)
    entries[-1]["source_receipt_utc"] = "not-a-time"

    with pytest.raises(ValueError, match="Invalid isoformat string"):
        alignment.materialize_rows(config, entries, tmp_path)


def test_interval_from_band_requires_complete_grib_timing() -> None:
    with pytest.raises(ValueError, match="lacks GRIB interval timing"):
        alignment.interval_from_band({"band": 1, "forecast_reference_time_utc": "2026-10-29T00:00:00Z"})


def test_output_is_atomic_idempotent_and_confined(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    derived_root = tmp_path / "derived" / "ndfd_edited_maxt_c1b_v1"
    monkeypatch.setattr(alignment, "DERIVED_ROOT", derived_root.resolve())
    output = derived_root / "snapshot.jsonl"

    first_digest = alignment._write_jsonl_atomic(output, {"record_type": "manifest"}, [{"row": 1}])
    first_bytes = output.read_bytes()
    second_digest = alignment._write_jsonl_atomic(output, {"record_type": "manifest"}, [{"row": 1}])

    assert first_digest == second_digest
    assert output.read_bytes() == first_bytes
    assert json.loads(first_bytes.splitlines()[0]) == {"record_type": "manifest"}
    with pytest.raises(ValueError, match="must stay under"):
        alignment._write_jsonl_atomic(tmp_path / "outside.jsonl", {}, [])
