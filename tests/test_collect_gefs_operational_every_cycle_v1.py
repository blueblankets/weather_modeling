from __future__ import annotations

import gzip
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parent.parent
RESEARCH = ROOT / "scripts" / "research"
sys.path.insert(0, str(RESEARCH))

import collect_gefs_operational_every_cycle_v1 as collector  # noqa: E402


CONFIG_PATH = ROOT / "configs" / "gefs_operational_every_cycle_v1.json"
STATION_PATH = (
    ROOT / "configs" / "geographic_rich_native_transfer_v1.json"
)
RUNNER_PATH = (
    ROOT
    / "scripts"
    / "research"
    / "gcp_gefs_operational_every_cycle_v1_startup.sh"
)
UTC = timezone.utc


def config() -> dict:
    return json.loads(CONFIG_PATH.read_text(encoding="utf-8"))


def stations() -> dict:
    return json.loads(STATION_PATH.read_text(encoding="utf-8"))["stations"]


def test_cycle_inventory_is_four_cycles_per_day_and_inclusive():
    values = collector.cycle_values(
        datetime(2025, 1, 1, 0, tzinfo=UTC),
        datetime(2025, 1, 2, 18, tzinfo=UTC),
        [0, 6, 12, 18],
    )
    assert [collector.quality.iso_utc(value) for value in values] == [
        "2025-01-01T00:00:00Z",
        "2025-01-01T06:00:00Z",
        "2025-01-01T12:00:00Z",
        "2025-01-01T18:00:00Z",
        "2025-01-02T00:00:00Z",
        "2025-01-02T06:00:00Z",
        "2025-01-02T12:00:00Z",
        "2025-01-02T18:00:00Z",
    ]


def test_frozen_generation_boundaries_cover_switch_cycles_exactly():
    observed = config()
    expected = {
        "2018-07-26T18:00:00Z": "legacy_flat",
        "2018-07-27T00:00:00Z": "legacy_folder",
        "2020-09-23T00:00:00Z": "legacy_folder",
        "2020-09-23T06:00:00Z": "legacy_folder",
        "2020-09-23T12:00:00Z": "gefs_v12",
    }
    assert {
        timestamp: collector.generation_for(
            observed, collector.parse_utc(timestamp)
        )["generation"]
        for timestamp in expected
    } == expected


@pytest.mark.parametrize(
    ("timestamp", "member", "lead", "suffix"),
    [
        (
            "2018-01-01T00:00:00Z",
            "p01",
            24,
            "/gefs.20180101/00/gep01.t00z.pgrb2af024",
        ),
        (
            "2019-01-01T06:00:00Z",
            "c00",
            6,
            "/gefs.20190101/06/pgrb2a/gec00.t06z.pgrb2af06",
        ),
        (
            "2025-01-01T12:00:00Z",
            "p30",
            3,
            (
                "/gefs.20250101/12/atmos/pgrb2ap5/"
                "gep30.t12z.pgrb2a.0p50.f003"
            ),
        ),
    ],
)
def test_archive_urls_preserve_layout_member_and_lead(
    timestamp: str, member: str, lead: int, suffix: str
):
    observed = config()
    cycle = collector.parse_utc(timestamp)
    generation = collector.generation_for(observed, cycle)
    assert collector.grib_url(
        observed, generation, cycle, member, lead
    ).endswith(suffix)


def test_generation_member_and_lead_contracts_are_not_diluted():
    observed = config()
    legacy = observed["generations"][0]
    modern = observed["generations"][-1]
    assert len(collector.generation_members(legacy)) == 21
    assert collector.generation_members(legacy)[-1] == "p20"
    assert legacy["forecast_hours"] == list(range(0, 49, 6))
    assert len(collector.generation_members(modern)) == 31
    assert collector.generation_members(modern)[-1] == "p30"
    assert modern["forecast_hours"] == list(range(0, 49, 3))


def test_tmp2m_index_selection_validates_cycle_and_analysis_step():
    cycle = collector.parse_utc("2018-01-01T00:00:00Z")
    payload = (
        "61:300:d=2018010100:DPT:2 m above ground:anl:\n"
        "62:400:d=2018010100:TMP:2 m above ground:anl:ENS=low-res ctl\n"
        "63:500:d=2018010100:RH:2 m above ground:anl:\n"
    ).encode("ascii")
    selected = collector.select_tmp2m(payload, cycle, 0)
    assert selected.byte_range == "400-499"
    assert ":TMP:2 m above ground:anl:" in selected.line


def test_tmp2m_index_selection_validates_forecast_step():
    cycle = collector.parse_utc("2025-01-01T00:00:00Z")
    payload = (
        "1:100:d=2025010100:TMP:2 m above ground:24 hour fcst:ENS=+1\n"
        "2:200:d=2025010100:RH:2 m above ground:24 hour fcst:\n"
    ).encode("ascii")
    assert collector.select_tmp2m(payload, cycle, 24).byte_range == "100-199"
    with pytest.raises(
        collector.CollectionFailure, match="embedded_index_step_mismatch"
    ):
        collector.select_tmp2m(payload, cycle, 18)


def test_tmp2m_index_selection_fails_closed_on_ambiguity():
    cycle = collector.parse_utc("2025-01-01T00:00:00Z")
    payload = (
        "1:100:d=2025010100:TMP:2 m above ground:anl:\n"
        "2:200:d=2025010100:TMP:2 m above ground:anl:\n"
        "3:300:d=2025010100:RH:2 m above ground:anl:\n"
    ).encode("ascii")
    with pytest.raises(
        collector.CollectionFailure, match="tmp2m_candidate_count_2"
    ):
        collector.select_tmp2m(payload, cycle, 0)


def test_full_inventory_counts_are_stable():
    observed = config()
    cycles = collector.cycle_values(
        collector.parse_utc(observed["history_start_utc"]),
        collector.parse_utc(observed["history_end_utc"]),
        observed["cycle_hours_utc"],
    )
    collector.validate_generation_coverage(observed, cycles)
    counts: dict[str, int] = {}
    projections = 0
    for cycle in cycles:
        generation = collector.generation_for(observed, cycle)
        key = generation["generation"]
        counts[key] = counts.get(key, 0) + 1
        projections += len(
            collector.generation_members(generation)
        ) * len(generation["forecast_hours"])
    assert len(cycles) == 12412
    assert counts == {
        "legacy_flat": 828,
        "legacy_folder": 3158,
        "gefs_v12": 8426,
    }
    assert projections == 5193856


def test_generation_coverage_rejects_a_six_hour_hole():
    observed = config()
    observed["generations"][1]["start_utc"] = "2018-07-27T06:00:00Z"
    cycles = collector.cycle_values(
        collector.parse_utc(observed["history_start_utc"]),
        collector.parse_utc(observed["history_end_utc"]),
        observed["cycle_hours_utc"],
    )
    with pytest.raises(ValueError, match="not contiguous"):
        collector.validate_generation_coverage(observed, cycles)


def test_collect_cycle_writes_complete_member_lead_matrix(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
):
    observed = config()
    observed["generations"] = [
        {
            "generation": "test",
            "start_utc": "2025-01-01T00:00:00Z",
            "end_utc": "2025-01-01T00:00:00Z",
            "layout": "atmos_pgrb2ap5_0p50",
            "grid_resolution_degrees": 0.5,
            "ensemble_perturbation_count": 1,
            "forecast_hours": [0, 3],
        }
    ]
    observed["network"]["slice_worker_count"] = 2
    frozen_stations = {
        "KLAX": {
            "lat": 33.9425,
            "lon": -118.4081,
        }
    }

    def fake_slice(
        _config: dict,
        _generation: dict,
        _stations: dict,
        cycle: datetime,
        member: str,
        forecast_hour: int,
    ) -> dict:
        value = 280.0 + forecast_hour + (1 if member == "p01" else 0)
        return {
            "member": member,
            "forecast_hour": forecast_hour,
            "forecast_valid_time_utc": collector.quality.iso_utc(
                cycle
            ),
            "station_values": {
                "KLAX": {
                    "temperature_2m_kelvin": value,
                    "temperature_2m_f": round(
                        (value - 273.15) * 9 / 5 + 32, 4
                    ),
                    "grid_lat": 34.0,
                    "grid_lon": -118.5,
                    "grid_index": 123,
                    "grid_distance_km": 10.0,
                }
            },
            "embedded_grib_identity": {"short_name": "2t"},
            "source_lineage": {
                "index_url": "https://example.invalid/index",
                "grib_url": "https://example.invalid/grib",
            },
        }

    monkeypatch.setattr(collector, "collect_slice", fake_slice)
    terminal = collector.collect_cycle(
        observed,
        frozen_stations,
        tmp_path,
        collector.parse_utc("2025-01-01T00:00:00Z"),
    )
    assert terminal["status"] == "ok"
    assert terminal["projection_count"] == 4
    assert terminal["member_count"] == 2
    stored = tmp_path / terminal["stored_object_path"]
    record = json.loads(gzip.decompress(stored.read_bytes()))
    assert record["members"] == ["c00", "p01"]
    assert record["forecast_hours"] == [0, 3]
    assert record["stations"][0]["temperature_2m_kelvin_by_member"] == {
        "c00": [280.0, 283.0],
        "p01": [281.0, 284.0],
    }
    assert record["availability_certification"].endswith(
        "not_historical_publication_timestamp"
    )


def test_resume_ignores_terminal_records_from_other_lineage(tmp_path: Path):
    observed = config()
    frozen_stations = stations()
    cycle = collector.parse_utc("2025-01-01T00:00:00Z")
    path = tmp_path / "terminal_records.jsonl"
    valid = collector.terminal_base(
        observed,
        collector.quality.object_sha256(frozen_stations),
        cycle,
        "source_not_listed",
        "missing",
    )
    invalid = dict(valid)
    invalid["collector_sha256"] = "0" * 64
    path.write_text(
        json.dumps(invalid) + "\n" + json.dumps(valid) + "\n",
        encoding="ascii",
    )
    assert collector.load_terminal(
        path, observed, frozen_stations
    ) == {"2025-01-01T00:00:00Z": "source_not_listed"}


def test_progress_distinguishes_clean_completion_from_source_gaps():
    observed = config()
    frozen_stations = stations()
    cycles = [collector.parse_utc("2025-01-01T00:00:00Z")]
    assert collector.progress_manifest(
        observed,
        frozen_stations,
        cycles,
        {"2025-01-01T00:00:00Z": "ok"},
    )["status"] == "complete"
    assert collector.progress_manifest(
        observed,
        frozen_stations,
        cycles,
        {"2025-01-01T00:00:00Z": "source_not_listed"},
    )["status"] == "complete_with_source_gaps"


def test_deterministic_compression_is_byte_identical():
    payload = b'{"cycle":"2025-01-01T00:00:00Z"}'
    assert collector.deterministic_gzip(
        payload
    ) == collector.deterministic_gzip(payload)


def test_cloud_runner_is_pinned_resumable_and_fail_closed():
    runner = RUNNER_PATH.read_text(encoding="utf-8")
    assert 'RUNNER_SHA256="$(metadata GEFS_RUNNER_SHA256)"' in runner
    assert 'CONFIG_FILE_SHA256="$(metadata GEFS_CONFIG_FILE_SHA256)"' in runner
    assert 'STATION_FILE_SHA256="$(metadata GEFS_STATION_FILE_SHA256)"' in runner
    assert "eccodes==2.47.0" in runner
    assert 'gcloud storage rsync --recursive "$STATE_DIR"' in runner
    assert 'for pass_number in 1 2 3; do' in runner
    assert 'if [ "$process_status" -ne 2 ]; then' in runner
    assert "shutdown -h now" in runner
