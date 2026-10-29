from __future__ import annotations

import gzip
import json
import sys
from datetime import timedelta
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts" / "research"))

import capture_rap_prospective_live_v1 as capture  # noqa: E402


def load_inputs() -> tuple[dict, dict]:
    config = json.loads(
        (ROOT / "configs/rap_grid130_prospective_capture_v1.json").read_text(
            encoding="utf-8"
        )
    )
    station_doc = json.loads(
        (ROOT / "configs/rap_grid130_prospective_stations_v1.json").read_text(
            encoding="utf-8"
        )
    )
    return config, station_doc["stations"]


def test_cycle_schedule_is_hourly_and_end_exclusive() -> None:
    start = capture.parse_cycle("2026-10-29T17:00:00Z")
    end = start + timedelta(hours=3)
    assert capture.cycle_schedule(start, end) == [
        start,
        start + timedelta(hours=1),
        start + timedelta(hours=2),
    ]


def test_cycle_schedule_rejects_non_hour_boundary() -> None:
    start = capture.parse_cycle("2026-10-29T17:00:00Z")
    with pytest.raises(ValueError, match="exact UTC hour"):
        capture.cycle_schedule(start, start + timedelta(minutes=90))


def test_index_key_binds_utc_cycle_product_and_lead() -> None:
    config, _stations = load_inputs()
    cycle = capture.parse_cycle("2026-10-29T12:00:00Z")
    assert capture.index_object_key(config, cycle, 5) == (
        "rap.20261029/rap.t12z.awp130pgrbf05.grib2.idx"
    )


def test_expired_cycle_is_resumable_only_for_same_capture_window(
    tmp_path: Path,
) -> None:
    config, stations = load_inputs()
    cycle = capture.parse_cycle("2026-10-29T17:00:00Z")
    window_end = cycle + timedelta(hours=3)
    terminal = capture.rap.terminal_base(
        config,
        stations,
        cycle,
        "window_expired",
        "test_missing_cycle",
    )
    terminal.update(
        {
            "capture_window_start_utc": capture.quality.iso_utc(cycle),
            "capture_window_end_exclusive_utc": capture.quality.iso_utc(
                window_end
            ),
        }
    )
    terminal_path = tmp_path / "terminal.jsonl"
    capture.quality.append_jsonl(terminal_path, [terminal])
    same = capture.finalized_cycles(
        tmp_path,
        terminal_path,
        config,
        stations,
        cycle,
        window_end,
    )
    changed = capture.finalized_cycles(
        tmp_path,
        terminal_path,
        config,
        stations,
        cycle,
        window_end + timedelta(hours=1),
    )
    assert same[capture.quality.iso_utc(cycle)]["status"] == "window_expired"
    assert capture.quality.iso_utc(cycle) not in changed


def test_orphaned_atomic_run_is_recovered_without_redownloading(
    tmp_path: Path,
) -> None:
    config, stations = load_inputs()
    cycle = capture.parse_cycle("2026-10-29T17:00:00Z")
    end = cycle + timedelta(hours=1)
    relative = Path("runs") / cycle.strftime("%Y/%m/%d")
    run_dir = tmp_path / relative
    run_dir.mkdir(parents=True)
    record = {
        "model_cycle_utc": capture.quality.iso_utc(cycle),
        "config_canonical_sha256": capture.quality.object_sha256(config),
        "station_catalog_canonical_sha256": capture.quality.object_sha256(
            stations
        ),
        "forecast_hours": list(range(22)),
        "stations": [{"station": station} for station in sorted(stations)],
    }
    payload = capture.quality.canonical_json_bytes(record)
    digest = capture.quality.bytes_sha256(payload)
    compressed = gzip.compress(payload, compresslevel=9, mtime=0)
    artifact = run_dir / f"rap_{cycle:%Y%m%d%H}.{digest}.json.gz"
    artifact.write_bytes(compressed)

    recovered = capture.recover_orphan_artifact(
        tmp_path, cycle, config, stations, cycle, end
    )
    assert recovered is not None
    assert recovered["status"] == "ok"
    assert recovered["recovered_after_atomic_write"] is True
    assert capture.resume.stored_artifact_matches(recovered, tmp_path)


def test_lock_releases_after_clean_exit(tmp_path: Path) -> None:
    lock = tmp_path / ".capture.lock"
    with capture.single_instance_lock(lock):
        assert lock.exists()
    with capture.single_instance_lock(lock):
        assert lock.exists()
