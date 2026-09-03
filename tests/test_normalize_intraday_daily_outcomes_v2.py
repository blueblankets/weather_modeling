from __future__ import annotations

import csv
import gzip
import json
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


def write_source_package(tmp_path: Path) -> tuple[Path, dict]:
    package = tmp_path / "package"
    stations = package / "stations"
    stations.mkdir(parents=True)
    source = stations / "acis_KLAX_daily_max.csv"
    write_source(
        source,
        [("KLAX", "2026-03-07", "70"), ("KLAX", "2026-03-08", "71")],
    )
    evidence = package / "evidence.jsonl"
    evidence.write_text('{"station":"KLAX"}\n', encoding="utf-8")
    manifest = {
        "dataset": "test-source",
        "complete": True,
        "date_start": "2026-03-07",
        "date_end": "2026-03-08",
        "expected_dates_per_station": 2,
        "collector_normalized_sha256": "a" * 64,
        "policy_normalized_sha256": "b" * 64,
        "station_catalog_normalized_sha256": "c" * 64,
        "evidence": {
            "path": "evidence.jsonl",
            "length": evidence.stat().st_size,
            "sha256": outcomes.file_sha256(evidence),
        },
        "csv_files": {
            "KLAX": {
                "path": "stations/acis_KLAX_daily_max.csv",
                "length": source.stat().st_size,
                "sha256": outcomes.file_sha256(source),
                "row_count": 2,
            }
        },
    }
    manifest_path = package / "manifest.json"
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    receipt = {
        "bucket": "test-bucket",
        "prefix": "test-prefix",
        "manifest": {
            "sha256": outcomes.file_sha256(manifest_path),
            "versioned_gs_uri": "gs://test-bucket/test-prefix/manifest.json#123",
        },
        "station_objects": {
            "KLAX": {
                "generation": "456",
                "size_bytes": source.stat().st_size,
                "sha256": outcomes.file_sha256(source),
            }
        },
    }
    receipt_path = tmp_path / "receipt.json"
    receipt_path.write_text(json.dumps(receipt), encoding="utf-8")
    config = config_for(source)
    config["source_package"] = {
        "manifest_path": str(manifest_path),
        "manifest_bytes": manifest_path.stat().st_size,
        "manifest_sha256": outcomes.file_sha256(manifest_path),
        "manifest_versioned_gs_uri": "gs://test-bucket/test-prefix/manifest.json#123",
        "cloud_receipt_path": str(receipt_path),
        "cloud_receipt_sha256": outcomes.file_sha256(receipt_path),
    }
    return source, config


def test_package_and_cloud_generation_are_bound(tmp_path: Path) -> None:
    source, config = write_source_package(tmp_path)
    result = outcomes.normalize(config, source, tmp_path / "output.csv.gz")

    package = result["source"]["package"]
    assert package["source_versioned_gs_uri"].endswith(
        "/stations/acis_KLAX_daily_max.csv#456"
    )
    assert package["manifest_sha256"] == config["source_package"]["manifest_sha256"]

    receipt_path = Path(config["source_package"]["cloud_receipt_path"])
    receipt_path.write_text(receipt_path.read_text(encoding="utf-8") + "\n")
    with pytest.raises(outcomes.OutcomeNormalizationError, match="receipt SHA-256"):
        outcomes.normalize(config, source, tmp_path / "tampered.csv.gz")
