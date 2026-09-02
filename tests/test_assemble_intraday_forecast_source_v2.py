from __future__ import annotations

import csv
import gzip
import hashlib
import json
import sys
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts" / "research"))

import assemble_intraday_forecast_source_v2 as assembler  # noqa: E402


HEADER = ["model", "station", "cycle_utc", "valid_time_utc", "value"]


def write_shard(path: Path, model: str, station: str = "KLAX") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("wb") as raw:
        with gzip.GzipFile(filename="", fileobj=raw, mode="wb", mtime=0) as compressed:
            with __import__("io").TextIOWrapper(
                compressed, encoding="utf-8", newline=""
            ) as text:
                writer = csv.writer(text, lineterminator="\n")
                writer.writerow(HEADER)
                writer.writerow(
                    [model, station, "2026-01-01T00:00:00Z", "2026-01-01T01:00:00Z", "60"]
                )


def fixture_surface(tmp_path: Path) -> tuple[dict, Path]:
    dataset = tmp_path / "dataset"
    objects = {}
    for model in ("gfs", "hrrr"):
        relative = f"shards/model={model}/station=KLAX/2026-01/forecast.csv.gz"
        path = dataset / "months" / "2026-01" / relative
        write_shard(path, model)
        objects[relative] = {
            "sha256": assembler.file_sha256(path),
            "size_bytes": path.stat().st_size,
        }
    checkpoint = {
        "schema_version": 1,
        "lineage": {"bundle_sha256": "b" * 64, "authorization_sha256": "a" * 64},
        "months": {"2026-01": {"objects": objects}},
    }
    checkpoint_bytes = assembler.canonical_json_bytes(checkpoint)
    checkpoint_sha = hashlib.sha256(checkpoint_bytes).hexdigest()
    checkpoint_path = dataset / "checkpoint" / "versions" / f"{checkpoint_sha}.json"
    checkpoint_path.parent.mkdir(parents=True)
    checkpoint_path.write_bytes(checkpoint_bytes)
    config = {
        "assembly_id": "test-assembly",
        "station": "KLAX",
        "models": ["gfs", "hrrr"],
        "partition_start_month": "2026-01",
        "partition_end_month": "2026-01",
        "event_date_start": "2026-01-01",
        "event_date_end": "2026-01-31",
        "accepted_checkpoint_sha256": checkpoint_sha,
        "accepted_bundle_sha256": "b" * 64,
        "accepted_authorization_sha256": "a" * 64,
        "selection_policy": "test-selection",
    }
    return config, dataset


def test_assembly_is_checkpoint_bound_and_deterministic(tmp_path: Path) -> None:
    config, dataset = fixture_surface(tmp_path)
    first = tmp_path / "first.csv.gz"
    second = tmp_path / "second.csv.gz"
    first_manifest = assembler.assemble(config, dataset, first)
    second_manifest = assembler.assemble(config, dataset, second)
    assert first.read_bytes() == second.read_bytes()
    assert first_manifest["forecast_row_count"] == 2
    assert first_manifest["forecast_rows_by_model"] == {"gfs": 1, "hrrr": 1}
    with gzip.open(first, "rt", encoding="utf-8") as handle:
        assert len(list(csv.DictReader(handle))) == 2
    assert first_manifest["output"]["sha256"] == second_manifest["output"]["sha256"]


def test_changed_shard_bytes_fail_closed(tmp_path: Path) -> None:
    config, dataset = fixture_surface(tmp_path)
    shard = next(
        (dataset / "months" / "2026-01" / "shards" / "model=gfs").rglob(
            "*.csv.gz"
        )
    )
    shard.write_bytes(shard.read_bytes() + b"changed")
    with pytest.raises(assembler.AssemblyError, match="size mismatch"):
        assembler.assemble(config, dataset, tmp_path / "output.csv.gz")


def test_station_substitution_fails_closed(tmp_path: Path) -> None:
    config, dataset = fixture_surface(tmp_path)
    shard = next(
        (dataset / "months" / "2026-01" / "shards" / "model=gfs").rglob(
            "*.csv.gz"
        )
    )
    write_shard(shard, "gfs", station="KBOS")
    checkpoint_path = next((dataset / "checkpoint" / "versions").glob("*.json"))
    checkpoint = json.loads(checkpoint_path.read_text(encoding="utf-8"))
    relative = shard.relative_to(dataset / "months" / "2026-01").as_posix()
    checkpoint["months"]["2026-01"]["objects"][relative] = {
        "sha256": assembler.file_sha256(shard),
        "size_bytes": shard.stat().st_size,
    }
    updated = assembler.canonical_json_bytes(checkpoint)
    updated_sha = hashlib.sha256(updated).hexdigest()
    checkpoint_path.unlink()
    (dataset / "checkpoint" / "versions" / f"{updated_sha}.json").write_bytes(updated)
    config["accepted_checkpoint_sha256"] = updated_sha
    with pytest.raises(assembler.AssemblyError, match="station substitution"):
        assembler.assemble(config, dataset, tmp_path / "output.csv.gz")
