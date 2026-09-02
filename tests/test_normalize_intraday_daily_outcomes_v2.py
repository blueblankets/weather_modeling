from __future__ import annotations

import csv
import gzip
import sys
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts" / "research"))

import normalize_intraday_daily_outcomes_v2 as outcomes  # noqa: E402


def write_source(path: Path, rows: list[tuple[str, str, str]]) -> None:
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerow(["station", "date", "maxt"])
        writer.writerows(rows)


def config_for(path: Path) -> dict:
    return {
        "normalization_id": "test-outcomes",
        "station": "KLAX",
        "timezone": "America/Los_Angeles",
        "event_date_start": "2026-03-07",
        "event_date_end": "2026-03-08",
        "expected_date_count": 2,
        "accepted_source_sha256": outcomes.file_sha256(path),
        "accepted_source_bytes": path.stat().st_size,
        "source_collection_id": "test-source",
        "settlement_source": "test-proxy",
        "authoritative_for_kalshi": False,
        "proxy_reason": "test-only",
        "publication_delay_hours_after_local_day_end": 24,
        "identity_evidence": "test-evidence.json",
    }


def test_normalization_is_deterministic_and_dst_aware(tmp_path: Path) -> None:
    source = tmp_path / "daily.csv"
    write_source(
        source,
        [("KLAX", "2026-03-07", "70"), ("KLAX", "2026-03-08", "71")],
    )
    config = config_for(source)
    first = tmp_path / "first.csv.gz"
    second = tmp_path / "second.csv.gz"

    first_manifest = outcomes.normalize(config, source, first)
    second_manifest = outcomes.normalize(config, source, second)

    assert first.read_bytes() == second.read_bytes()
    assert first_manifest["date_count"] == 2
    assert first_manifest["output"]["sha256"] == second_manifest["output"]["sha256"]
    with gzip.open(first, "rt", encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    assert rows[0]["label_available_at_utc"] == "2026-03-09T08:00:00Z"
    assert rows[1]["label_available_at_utc"] == "2026-03-10T07:00:00Z"
    assert {row["authoritative_for_kalshi"] for row in rows} == {"false"}


def test_changed_source_bytes_fail_closed(tmp_path: Path) -> None:
    source = tmp_path / "daily.csv"
    write_source(
        source,
        [("KLAX", "2026-03-07", "70"), ("KLAX", "2026-03-08", "71")],
    )
    config = config_for(source)
    source.write_text(source.read_text(encoding="utf-8") + "\n", encoding="utf-8")

    with pytest.raises(outcomes.OutcomeNormalizationError, match="size mismatch"):
        outcomes.normalize(config, source, tmp_path / "output.csv.gz")


def test_missing_date_or_station_substitution_fails_closed(tmp_path: Path) -> None:
    source = tmp_path / "daily.csv"
    write_source(source, [("KLAX", "2026-03-07", "70")])
    config = config_for(source)
    with pytest.raises(outcomes.OutcomeNormalizationError, match="coverage mismatch"):
        outcomes.normalize(config, source, tmp_path / "missing.csv.gz")

    write_source(
        source,
        [("KBOS", "2026-03-07", "70"), ("KLAX", "2026-03-08", "71")],
    )
    config = config_for(source)
    with pytest.raises(outcomes.OutcomeNormalizationError, match="station substitution"):
        outcomes.normalize(config, source, tmp_path / "station.csv.gz")


def test_duplicate_date_fails_closed(tmp_path: Path) -> None:
    source = tmp_path / "daily.csv"
    write_source(
        source,
        [("KLAX", "2026-03-07", "70"), ("KLAX", "2026-03-07", "71")],
    )
    config = config_for(source)
    with pytest.raises(outcomes.OutcomeNormalizationError, match="duplicate"):
        outcomes.normalize(config, source, tmp_path / "duplicate.csv.gz")
