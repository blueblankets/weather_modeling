from __future__ import annotations

import gzip
import json
import sys
from datetime import datetime, timezone
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts" / "research"))

import collect_rap_aws_grid130_every_cycle_v1 as collector  # noqa: E402


def load_config() -> dict:
    return json.loads(
        (
            ROOT / "configs/rap_aws_grid130_every_cycle_v1.json"
        ).read_text(encoding="utf-8")
    )


def load_stations() -> dict:
    return json.loads(
        (
            ROOT / "configs/geographic_rich_native_transfer_v1.json"
        ).read_text(encoding="utf-8")
    )["stations"]


def test_inventory_cycles_uses_only_audited_aws_routes(
    tmp_path: Path,
) -> None:
    lineage = {"config": "a", "collector": "b"}
    (tmp_path / "months").mkdir()
    (tmp_path / "summary.json").write_text(
        json.dumps({"status": "complete", "lineage": lineage}),
        encoding="ascii",
    )
    month = {
        "lineage": lineage,
        "cycle_plan": [
            {
                "cycle_utc": "2024-01-01T01:00:00Z",
                "acquisition_route": "has_tape_tar",
            },
            {
                "cycle_utc": "2024-01-01T00:00:00Z",
                "acquisition_route": "aws_text_index_range",
            },
        ],
    }
    payload = json.dumps(month, separators=(",", ":")).encode("ascii")
    (tmp_path / "months" / "202401.json.gz").write_bytes(
        gzip.compress(payload)
    )
    rows = collector.inventory_cycles(tmp_path)
    assert [row["cycle_utc"] for row in rows] == [
        "2024-01-01T00:00:00Z"
    ]


def test_v2_inventory_accepts_locked_mixed_producers_and_rejects_mutation(
    tmp_path: Path,
) -> None:
    months = tmp_path / "months"
    months.mkdir()
    summary_months = []
    expected_cycles = []
    for month_name, producer in [
        ("202401", "original_probe"),
        ("202402", "tolerant_completion_script"),
    ]:
        cycle = f"{month_name[:4]}-{month_name[4:]}-01T00:00:00Z"
        expected_cycles.append(cycle)
        month = {
            "lineage": {"producer": producer},
            "cycle_plan": [
                {
                    "cycle_utc": cycle,
                    "acquisition_route": "aws_text_index_range",
                }
            ],
        }
        path = months / f"{month_name}.json.gz"
        path.write_bytes(
            collector.deterministic_gzip(
                json.dumps(month, separators=(",", ":")).encode("ascii")
            )
        )
        summary_months.append(
            {
                "month": month_name,
                "producer": producer,
                "file_sha256": collector.quality.bytes_sha256(
                    path.read_bytes()
                ),
            }
        )
    summary_path = tmp_path / "inventory_summary_v2.json"
    summary_path.write_text(
        json.dumps({"schema_version": 2, "months": summary_months}),
        encoding="ascii",
    )

    rows = collector.inventory_cycles(tmp_path, summary_path)
    assert [row["cycle_utc"] for row in rows] == expected_cycles

    (months / "202402.json.gz").write_bytes(b"mutated")
    try:
        collector.inventory_cycles(tmp_path, summary_path)
    except ValueError as exc:
        assert "on-disk hash != V2 summary" in str(exc)
    else:
        raise AssertionError("mutated inventory month was accepted")


def test_source_urls_preserve_exact_inventory_object_key() -> None:
    config = load_config()
    index, grib = collector.source_urls(
        config,
        "rap.20240415/rap.t16z.awp130pgrbf01.grib2.idx",
    )
    assert index.endswith(
        "/rap.20240415/rap.t16z.awp130pgrbf01.grib2.idx"
    )
    assert grib == index.removesuffix(".idx")


def test_terminal_restore_uses_only_current_lineage(
    tmp_path: Path,
) -> None:
    config = load_config()
    stations = load_stations()
    cycle = datetime(2024, 4, 15, 16, tzinfo=timezone.utc)
    current = collector.terminal_base(
        config, stations, cycle, "ok", ""
    )
    artifact = tmp_path / "runs" / "rap_2024041516.fixture.json.gz"
    artifact.parent.mkdir()
    artifact.write_bytes(b"locked RAP artifact")
    current.update(
        {
            "stored_object_path": "runs/rap_2024041516.fixture.json.gz",
            "stored_object_bytes": artifact.stat().st_size,
            "stored_object_sha256": collector.quality.bytes_sha256(
                artifact.read_bytes()
            ),
        }
    )
    stale = {**current, "collector_sha256": "0" * 64}
    path = tmp_path / "terminal.jsonl"
    path.write_text(
        json.dumps(stale) + "\n" + json.dumps(current) + "\n",
        encoding="ascii",
    )
    restored = collector.load_terminal(path, config, stations)
    assert list(restored) == ["2024-04-15T16:00:00Z"]

    artifact.write_bytes(b"corrupt")
    assert collector.load_terminal(path, config, stations) == {}


def test_config_locks_decodable_grid130_product() -> None:
    config = load_config()
    stations = load_stations()
    collector.validate_config(config, stations)
    assert config["source"]["product"] == "awp130pgrb"
    assert config["quality_contract"]["silent_imputation_allowed"] is False
