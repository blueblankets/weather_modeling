from __future__ import annotations

import gzip
import hashlib
import sys
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts" / "research"))

import normalize_ncei_asos_page2_v2 as normalizer  # noqa: E402


REAL_SAMPLE = (
    "23174KLAX LAX2025090103491149   NP  0000    0.00                      "
    "29.564  29.558  29.564   68   66          \n"
)


def make_line(
    *, station: str = "KLAX", local: str = "202601312000", utc_clock: str = "0400",
    temperature: str = "59"
) -> str:
    chars = [" "] * 112
    chars[0:5] = "23174"
    chars[5:9] = station
    chars[9] = " "
    chars[10:13] = station[1:4]
    chars[13:25] = local
    chars[25:29] = utc_clock
    rendered = temperature.rjust(5)
    chars[93:98] = rendered
    return "".join(chars) + "\n"


def test_official_page2_sample_parses_temperature_and_utc() -> None:
    row = normalizer.parse_page2_line(
        REAL_SAMPLE, expected_station="KLAX", standard_utc_offset_hours=8
    )
    assert row == {
        "station": "KLAX",
        "observation_time_utc": "2025-09-01T11:49:00Z",
        "local_standard_time": "2025-09-01T03:49:00",
        "value": 68.0,
        "source_quality_flag": "unflagged",
    }


def test_bracketed_numeric_value_is_retained_and_marked() -> None:
    row = normalizer.parse_page2_line(
        make_line(temperature="[ 76]"),
        expected_station="KLAX",
        standard_utc_offset_hours=8,
    )
    assert row is not None
    assert row["value"] == 76.0
    assert row["source_quality_flag"] == "bracketed_source_value"


def test_implausible_temperature_is_explicitly_rejected() -> None:
    row = normalizer.parse_page2_line(
        make_line(temperature="1384"),
        expected_station="KLAX",
        standard_utc_offset_hours=8,
    )
    assert row is not None
    assert row["_reject_reason"] == "temperature_out_of_range"


def test_local_standard_time_crosses_to_next_utc_day() -> None:
    row = normalizer.parse_page2_line(
        make_line(), expected_station="KLAX", standard_utc_offset_hours=8
    )
    assert row is not None
    assert row["observation_time_utc"] == "2026-02-01T04:00:00Z"


def test_station_or_clock_substitution_fails_closed() -> None:
    with pytest.raises(normalizer.NormalizationError, match="station substitution"):
        normalizer.parse_page2_line(
            make_line(station="KBOS"),
            expected_station="KLAX",
            standard_utc_offset_hours=8,
        )
    with pytest.raises(normalizer.NormalizationError, match="clock mismatch"):
        normalizer.parse_page2_line(
            make_line(utc_clock="0300"),
            expected_station="KLAX",
            standard_utc_offset_hours=8,
        )


def test_normalization_is_source_bound_and_byte_deterministic(tmp_path: Path) -> None:
    raw = tmp_path / "raw" / "page2" / "klax" / "2026-01.dat.gz"
    raw.parent.mkdir(parents=True)
    with raw.open("wb") as handle:
        with gzip.GzipFile(filename="", fileobj=handle, mode="wb", mtime=0) as gz:
            gz.write((make_line() + make_line()).encode("ascii"))
    source_sha = normalizer.file_sha256(raw)
    ledger_row = {
        "product": "page2",
        "station": "KLAX",
        "target_month": "2026-01",
        "status": "ok",
        "recorded_at_utc": "2026-07-01T00:00:00Z",
        "stored_object_path": raw.relative_to(tmp_path).as_posix(),
        "stored_object_bytes": raw.stat().st_size,
        "stored_object_sha256": source_sha,
    }
    ledger_payload = normalizer.canonical_json_bytes(ledger_row)
    (tmp_path / "terminal_records.jsonl").write_bytes(ledger_payload)
    ledger_sha = hashlib.sha256(ledger_payload).hexdigest()
    config = {
        "normalization_id": "test-normalization",
        "station": "KLAX",
        "product": "page2",
        "history_start_month": "2026-01",
        "history_end_month": "2026-01",
        "local_standard_to_utc_offset_hours": 8,
        "assumed_observation_delay_minutes": 15,
        "accepted_terminal_ledger_sha256": ledger_sha,
        "source_format": {"dataset": "test"},
        "availability_policy": {
            "certified": False,
            "method": "historical_archive_assumed_delay",
        },
        "quality_gate": {"max_rejected_temperature_fraction": 0.001},
    }
    first = tmp_path / "first.csv.gz"
    second = tmp_path / "second.csv.gz"

    first_manifest = normalizer.normalize(config, tmp_path, first)
    second_manifest = normalizer.normalize(config, tmp_path, second)

    assert first.read_bytes() == second.read_bytes()
    assert first_manifest["temperature_row_count"] == 1
    assert first_manifest["duplicate_identical_record_count"] == 1
    assert first_manifest["output"]["sha256"] == second_manifest["output"]["sha256"]
    with gzip.open(first, "rt", encoding="utf-8") as handle:
        output = handle.read()
    assert "2026-02-01T04:00:00Z" in output
    assert "2026-02-01T04:15:00Z" in output


def test_conflicting_duplicate_temperature_is_excluded(tmp_path: Path) -> None:
    raw = tmp_path / "raw" / "page2" / "klax" / "2026-01.dat.gz"
    raw.parent.mkdir(parents=True)
    with raw.open("wb") as handle:
        with gzip.GzipFile(filename="", fileobj=handle, mode="wb", mtime=0) as gz:
            rows = (
                make_line(temperature="59")
                + make_line(temperature="60")
                + make_line(local="202601312001", utc_clock="0401", temperature="61")
            )
            gz.write(rows.encode("ascii"))
    ledger_row = {
        "product": "page2",
        "station": "KLAX",
        "target_month": "2026-01",
        "status": "ok",
        "recorded_at_utc": "2026-07-01T00:00:00Z",
        "stored_object_path": raw.relative_to(tmp_path).as_posix(),
        "stored_object_bytes": raw.stat().st_size,
        "stored_object_sha256": normalizer.file_sha256(raw),
    }
    ledger_payload = normalizer.canonical_json_bytes(ledger_row)
    (tmp_path / "terminal_records.jsonl").write_bytes(ledger_payload)
    config = {
        "normalization_id": "test-normalization",
        "station": "KLAX",
        "product": "page2",
        "history_start_month": "2026-01",
        "history_end_month": "2026-01",
        "local_standard_to_utc_offset_hours": 8,
        "assumed_observation_delay_minutes": 15,
        "accepted_terminal_ledger_sha256": hashlib.sha256(ledger_payload).hexdigest(),
        "source_format": {"dataset": "test"},
        "availability_policy": {
            "certified": False,
            "method": "historical_archive_assumed_delay",
        },
        "quality_gate": {"max_rejected_temperature_fraction": 1.0},
    }

    manifest = normalizer.normalize(config, tmp_path, tmp_path / "output.csv.gz")
    assert manifest["temperature_row_count"] == 1
    assert manifest["conflicting_timestamp_count"] == 1
    assert manifest["rejected_temperature_record_counts"] == {
        "conflicting_timestamp_values": 1
    }


def test_changed_source_bytes_are_rejected(tmp_path: Path) -> None:
    raw = tmp_path / "raw.dat.gz"
    raw.write_bytes(b"changed")
    ledger_row = {
        "product": "page2",
        "station": "KLAX",
        "target_month": "2026-01",
        "status": "ok",
        "recorded_at_utc": "2026-07-01T00:00:00Z",
        "stored_object_path": raw.name,
        "stored_object_bytes": len(b"changed"),
        "stored_object_sha256": "0" * 64,
    }
    payload = normalizer.canonical_json_bytes(ledger_row)
    (tmp_path / "terminal_records.jsonl").write_bytes(payload)
    config = {
        "station": "KLAX",
        "product": "page2",
        "history_start_month": "2026-01",
        "history_end_month": "2026-01",
        "accepted_terminal_ledger_sha256": hashlib.sha256(payload).hexdigest(),
    }
    with pytest.raises(normalizer.NormalizationError, match="SHA-256 mismatch"):
        normalizer.select_sources(config, tmp_path)
