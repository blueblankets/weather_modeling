from __future__ import annotations

import csv
import gzip
import hashlib
import importlib.util
import io
import json
import re
from pathlib import Path
from typing import Any

import pytest


ROOT = Path(__file__).resolve().parent.parent
PROGRAM = ROOT / "scripts/research/normalize_ncei_asos_temperature_fallback_v2.py"
SPEC = importlib.util.spec_from_file_location("temperature_fallback_v2", PROGRAM)
assert SPEC and SPEC.loader
FALLBACK = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(FALLBACK)


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write_gzip_bytes(path: Path, payload: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("wb") as raw:
        with gzip.GzipFile(filename="", fileobj=raw, mode="wb", mtime=0) as handle:
            handle.write(payload)


def write_primary(path: Path) -> None:
    row = {
        "station": "KLAX",
        "observation_time_utc": "2026-01-01T13:00:00Z",
        "local_standard_time": "2026-01-01T05:00:00",
        "assumed_available_at_utc": "2026-01-01T13:15:00Z",
        "availability_method": "historical_archive_assumed_delay",
        "causal_availability_certified": "false",
        "variable": "temperature_2m",
        "value": "60.0",
        "unit": "degF",
        "source_quality_flag": "unflagged",
        "source_product": "page2",
        "source_artifact_path": "raw/page2/klax/2026-01.dat.gz",
        "source_artifact_sha256": "a" * 64,
        "source_terminal_ledger_sha256": "ledger",
    }
    with path.open("wb") as raw:
        with gzip.GzipFile(filename="", fileobj=raw, mode="wb", mtime=0) as compressed:
            with io.TextIOWrapper(compressed, encoding="utf-8", newline="") as text:
                writer = csv.DictWriter(
                    text, fieldnames=FALLBACK.CSV_FIELDS, lineterminator="\n"
                )
                writer.writeheader()
                writer.writerow(row)


def fixture_config(tmp_path: Path) -> tuple[dict[str, Any], Path]:
    primary = tmp_path / "primary.csv.gz"
    write_primary(primary)
    primary_manifest = tmp_path / "primary_manifest.json"
    primary_manifest.write_text(
        json.dumps(
            {
                "verdict": "PASS",
                "station": "KLAX",
                "output": {"sha256": sha256(primary)},
            },
            sort_keys=True,
        )
        + "\n",
        encoding="utf-8",
    )

    observation_root = tmp_path / "observations"
    stored = observation_root / "raw/five_minute/klax/2026-01.dat.gz"
    payload = (
        b"23174KLAX LAX20260101044510001/01/26 04:45:31  5-MIN KLAX "
        b"011245Z 00000KT 10SM CLR 20/10 A3000 RMK AO2 T02000100 $\n"
        b"23174KLAX LAX20260101050010001/01/26 05:00:31  5-MIN KLAX "
        b"011300Z 00000KT 10SM CLR 30/10 A3000 RMK AO2 T03000100 $\n"
    )
    write_gzip_bytes(stored, payload)
    ledger_row = {
        "station": "KLAX",
        "product": "five_minute",
        "target_month": "2026-01",
        "status": "ok",
        "stored_object_path": "raw/five_minute/klax/2026-01.dat.gz",
        "stored_object_bytes": stored.stat().st_size,
        "stored_object_sha256": sha256(stored),
        "raw_payload_bytes": len(payload),
        "raw_payload_sha256": hashlib.sha256(payload).hexdigest(),
    }
    ledger = observation_root / "terminal_records.jsonl"
    ledger.write_text(json.dumps(ledger_row, sort_keys=True) + "\n", encoding="utf-8")

    config: dict[str, Any] = {
        "normalization_id": "test_fallback",
        "station": "KLAX",
        "history_start_month": "2026-01",
        "history_end_month": "2026-01",
        "local_standard_to_utc_offset_hours": 8,
        "assumed_observation_delay_minutes": 15,
        "accepted_terminal_ledger_sha256": sha256(ledger),
        "primary_input": {
            "path": str(primary),
            "bytes": primary.stat().st_size,
            "sha256": sha256(primary),
            "manifest_path": str(primary_manifest),
            "manifest_sha256": sha256(primary_manifest),
        },
        "fallback_source": {
            "temperature_pattern": r"(?:^| )T([01])(\d{3})([01])(\d{3})(?: |$)",
            "documentation_url": "https://example.test/official.pdf",
            "documentation_sha256": "b" * 64,
        },
        "selection_policy": {
            "priority": ["page2", "five_minute"],
            "cross_source_averaging_allowed": False,
        },
        "decision_coverage_audit": {
            "timezone": "America/Los_Angeles",
            "event_date_start": "2026-01-01",
            "event_date_end": "2026-01-01",
            "decision_start_local": "05:00",
            "decision_end_local": "05:00",
            "decision_interval_minutes": 15,
            "max_observation_staleness_hours": 3,
        },
        "quality_gate": {
            "min_fallback_rows_added": 1,
            "max_rejected_five_minute_fraction": 0.01,
        },
    }
    return config, observation_root


def read_rows(path: Path) -> list[dict[str, str]]:
    with gzip.open(path, "rt", encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def test_parse_five_minute_t_group_and_reject_missing_group() -> None:
    pattern = re.compile(r"(?:^| )T([01])(\d{3})([01])(\d{3})(?: |$)")
    line = (
        "23174KLAX LAX20260101044510001/01/26 04:45:31  5-MIN KLAX "
        "011245Z 00000KT 10SM CLR 20/10 A3000 RMK AO2 T02000100 $"
    )
    row, status = FALLBACK.parse_five_minute_record(
        line,
        station="KLAX",
        target_month="2026-01",
        offset_hours=8,
        delay_minutes=15,
        pattern=pattern,
    )
    assert status == "ok"
    assert row is not None
    assert row["observation_time_utc"] == "2026-01-01T12:45:00Z"
    assert row["assumed_available_at_utc"] == "2026-01-01T13:00:00Z"
    assert row["value"] == "68"

    missing, status = FALLBACK.parse_five_minute_record(
        line.replace(" T02000100", ""),
        station="KLAX",
        target_month="2026-01",
        offset_hours=8,
        delay_minutes=15,
        pattern=pattern,
    )
    assert missing is None
    assert status == "missing_temperature_t_group"


def test_fallback_is_deterministic_primary_wins_and_recovers_decision(
    tmp_path: Path,
) -> None:
    config, root = fixture_config(tmp_path)
    output_a = tmp_path / "combined_a.csv.gz"
    output_b = tmp_path / "combined_b.csv.gz"

    result_a = FALLBACK.normalize(config, root, output_a)
    result_b = FALLBACK.normalize(config, root, output_b)

    assert output_a.read_bytes() == output_b.read_bytes()
    assert result_a["output"]["sha256"] == result_b["output"]["sha256"]
    assert result_a["fallback"]["fallback_rows_added"] == 1
    assert result_a["fallback"]["overlap_with_primary_timestamps"] == 1
    assert result_a["decision_coverage"] == {
        "decision_count": 1,
        "missing_before": 1,
        "missing_after": 0,
        "recovered": 1,
    }
    rows = read_rows(output_a)
    assert [row["observation_time_utc"] for row in rows] == [
        "2026-01-01T12:45:00Z",
        "2026-01-01T13:00:00Z",
    ]
    assert rows[1]["source_product"] == "page2"
    assert rows[1]["value"] == "60.0"


def test_changed_five_minute_bytes_fail_closed(tmp_path: Path) -> None:
    config, root = fixture_config(tmp_path)
    stored = root / "raw/five_minute/klax/2026-01.dat.gz"
    stored.write_bytes(stored.read_bytes() + b"substitution")

    with pytest.raises(FALLBACK.FallbackNormalizationError, match="stored size mismatch"):
        FALLBACK.normalize(config, root, tmp_path / "combined.csv.gz")
