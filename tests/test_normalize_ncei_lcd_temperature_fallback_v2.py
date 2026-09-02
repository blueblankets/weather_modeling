from __future__ import annotations

import csv
import gzip
import hashlib
import importlib.util
import io
import json
from pathlib import Path
from typing import Any

import pytest


ROOT = Path(__file__).resolve().parent.parent
PROGRAM = ROOT / "scripts/research/normalize_ncei_lcd_temperature_fallback_v2.py"
SPEC = importlib.util.spec_from_file_location("lcd_temperature_fallback_v2", PROGRAM)
assert SPEC and SPEC.loader
LCD = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(LCD)


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write_gzip_bytes(path: Path, payload: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("wb") as raw:
        with gzip.GzipFile(filename="", fileobj=raw, mode="wb", mtime=0) as handle:
            handle.write(payload)


def primary_row(timestamp: str, available: str, value: str) -> dict[str, str]:
    return {
        "station": "KLAX",
        "observation_time_utc": timestamp,
        "local_standard_time": timestamp,
        "assumed_available_at_utc": available,
        "availability_method": "historical_archive_assumed_delay",
        "causal_availability_certified": "false",
        "variable": "temperature_2m",
        "value": value,
        "unit": "degF",
        "source_quality_flag": "unflagged",
        "source_product": "page2",
        "source_artifact_path": "raw/page2/klax/2026-01.dat.gz",
        "source_artifact_sha256": "a" * 64,
        "source_terminal_ledger_sha256": "primary-ledger",
    }


def write_primary(path: Path) -> None:
    rows = [
        primary_row(
            "2026-01-01T11:00:00Z", "2026-01-01T14:00:00Z", "50.0"
        ),
        primary_row(
            "2026-01-01T13:00:00Z", "2026-01-01T16:00:00Z", "60.0"
        ),
    ]
    with path.open("wb") as raw:
        with gzip.GzipFile(filename="", fileobj=raw, mode="wb", mtime=0) as compressed:
            with io.TextIOWrapper(compressed, encoding="utf-8", newline="") as text:
                writer = csv.DictWriter(
                    text, fieldnames=LCD.CSV_FIELDS, lineterminator="\n"
                )
                writer.writeheader()
                writer.writerows(rows)


def lcd_payload(station: str = "USW00023174") -> bytes:
    buffer = io.StringIO(newline="")
    writer = csv.DictWriter(
        buffer,
        fieldnames=[
            "STATION",
            "DATE",
            "REPORT_TYPE",
            "HourlyDryBulbTemperature",
        ],
        lineterminator="\n",
    )
    writer.writeheader()
    writer.writerows(
        [
            {
                "STATION": station,
                "DATE": "2026-01-01T04:00:00",
                "REPORT_TYPE": "FM-15",
                "HourlyDryBulbTemperature": "20",
            },
            {
                "STATION": station,
                "DATE": "2026-01-01T05:00:00",
                "REPORT_TYPE": "FM-16",
                "HourlyDryBulbTemperature": "30",
            },
        ]
    )
    return buffer.getvalue().encode("utf-8")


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

    auxiliary_root = tmp_path / "auxiliary"
    stored = auxiliary_root / "raw/lcd/USW00023174/2026.csv.gz"
    payload = lcd_payload()
    write_gzip_bytes(stored, payload)
    ledger_row = {
        "product": "lcd",
        "station_id": "USW00023174",
        "target_period": "2026",
        "status": "ok",
        "stored_object_path": "raw/lcd/USW00023174/2026.csv.gz",
        "stored_object_bytes": stored.stat().st_size,
        "stored_object_sha256": sha256(stored),
        "source_payload_bytes": len(payload),
        "source_payload_sha256": hashlib.sha256(payload).hexdigest(),
    }
    ledger = auxiliary_root / "terminal_records.jsonl"
    ledger.write_text(json.dumps(ledger_row, sort_keys=True) + "\n", encoding="utf-8")

    config: dict[str, Any] = {
        "normalization_id": "test_lcd_fallback",
        "station": "KLAX",
        "lcd_station_id": "USW00023174",
        "target_years": [2026],
        "accepted_auxiliary_ledger_sha256": sha256(ledger),
        "local_standard_to_utc_offset_hours": 8,
        "assumed_lcd_delay_minutes": 60,
        "accepted_report_types": ["FM-15", "FM-16"],
        "primary_input": {
            "path": str(primary),
            "bytes": primary.stat().st_size,
            "sha256": sha256(primary),
            "manifest_path": str(primary_manifest),
            "manifest_sha256": sha256(primary_manifest),
        },
        "selection_policy": {
            "priority": ["page2", "five_minute", "lcd_hourly"],
            "cross_source_averaging_allowed": False,
            "interpolation_allowed": False,
            "station_substitution_allowed": False,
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
            "min_recovered_decisions": 1,
            "max_rejected_lcd_fraction": 0.01,
        },
    }
    return config, auxiliary_root


def read_rows(path: Path) -> list[dict[str, str]]:
    with gzip.open(path, "rt", encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def test_lcd_fallback_is_deterministic_primary_wins_and_recovers_decision(
    tmp_path: Path,
) -> None:
    config, root = fixture_config(tmp_path)
    output_a = tmp_path / "combined_a.csv.gz"
    output_b = tmp_path / "combined_b.csv.gz"

    result_a = LCD.normalize(config, root, output_a)
    result_b = LCD.normalize(config, root, output_b)

    assert output_a.read_bytes() == output_b.read_bytes()
    assert result_a["output"]["sha256"] == result_b["output"]["sha256"]
    assert result_a["lcd_fallback"]["fallback_rows_added"] == 1
    assert result_a["lcd_fallback"]["overlap_with_primary_timestamps"] == 1
    assert result_a["decision_coverage"] == {
        "decision_count": 1,
        "missing_before": 1,
        "missing_after": 0,
        "recovered": 1,
    }
    rows = read_rows(output_a)
    assert [row["observation_time_utc"] for row in rows] == [
        "2026-01-01T11:00:00Z",
        "2026-01-01T12:00:00Z",
        "2026-01-01T13:00:00Z",
    ]
    assert rows[1]["source_product"] == "lcd_hourly"
    assert rows[1]["value"] == "68"
    assert rows[2]["source_product"] == "page2"
    assert rows[2]["value"] == "60.0"


def test_changed_lcd_bytes_fail_closed(tmp_path: Path) -> None:
    config, root = fixture_config(tmp_path)
    stored = root / "raw/lcd/USW00023174/2026.csv.gz"
    stored.write_bytes(stored.read_bytes() + b"substitution")

    with pytest.raises(LCD.LCDFallbackError, match="stored size mismatch"):
        LCD.normalize(config, root, tmp_path / "combined.csv.gz")


def test_station_substitution_fails_closed(tmp_path: Path) -> None:
    config, root = fixture_config(tmp_path)
    stored = root / "raw/lcd/USW00023174/2026.csv.gz"
    payload = lcd_payload(station="USW00099999")
    write_gzip_bytes(stored, payload)
    ledger = root / "terminal_records.jsonl"
    ledger_row = json.loads(ledger.read_text(encoding="utf-8"))
    ledger_row.update(
        {
            "stored_object_bytes": stored.stat().st_size,
            "stored_object_sha256": sha256(stored),
            "source_payload_bytes": len(payload),
            "source_payload_sha256": hashlib.sha256(payload).hexdigest(),
        }
    )
    ledger.write_text(json.dumps(ledger_row, sort_keys=True) + "\n", encoding="utf-8")
    config["accepted_auxiliary_ledger_sha256"] = sha256(ledger)

    with pytest.raises(LCD.LCDFallbackError, match="station mismatch"):
        LCD.normalize(config, root, tmp_path / "combined.csv.gz")
