from __future__ import annotations

import importlib.util
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pytest


MODULE_PATH = (
    Path(__file__).resolve().parents[1]
    / "scripts"
    / "research"
    / "collect_noaa_native_feature_comparators.py"
)
SPEC = importlib.util.spec_from_file_location(
    "collect_noaa_native_feature_comparators", MODULE_PATH
)
assert SPEC and SPEC.loader
collector = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = collector
SPEC.loader.exec_module(collector)


UTC = timezone.utc
LM_INDEX = "Thu, 02 Feb 2023 01:00:00 GMT"
LM_GRIB = "Thu, 02 Feb 2023 01:10:00 GMT"
INDEX = "\n".join(
    [
        "1:0:d=2023020200:VIS:surface:5 hour fcst:",
        "2:10:d=2023020200:TMP:2 m above ground:5 hour fcst:",
        "3:20:d=2023020200:DPT:2 m above ground:5 hour fcst:",
    ]
).encode()
PAYLOAD = b"0123456789"
LINEAGE = {
    "config_sha256": "config-hash",
    "nbm_collector_sha256": "nbm-hash",
    "comparator_collector_sha256": "comparator-hash",
}


class Response:
    def __init__(
        self,
        status_code: int,
        *,
        content: bytes = b"",
        headers: dict[str, str] | None = None,
    ) -> None:
        self.status_code = status_code
        self.content = content
        self.headers = headers or {}


class MockSession:
    def __init__(
        self,
        *,
        index: bytes = INDEX,
        range_status: int = 206,
        grib_etag: str = '"grib-etag"',
        post_grib_etag: str | None = None,
        head_status: int = 200,
    ) -> None:
        self.index = index
        self.range_status = range_status
        self.grib_etag = grib_etag
        self.post_grib_etag = post_grib_etag
        self.head_status = head_status
        self.calls: list[tuple[str, str, dict[str, Any]]] = []
        self.head_counts: dict[str, int] = {}
        self.closed = False

    def head(self, url: str, **kwargs: Any) -> Response:
        self.calls.append(("HEAD", url, kwargs))
        self.head_counts[url] = self.head_counts.get(url, 0) + 1
        if self.head_status != 200:
            return Response(self.head_status)
        if url.endswith(".idx"):
            return Response(
                200,
                headers={
                    "Last-Modified": LM_INDEX,
                    "ETag": '"idx-etag"',
                    "Content-Length": str(len(self.index)),
                },
            )
        etag = self.grib_etag
        if self.head_counts[url] > 1 and self.post_grib_etag is not None:
            etag = self.post_grib_etag
        return Response(
            200,
            headers={
                "Last-Modified": LM_GRIB,
                "ETag": etag,
                "Content-Length": "30",
            },
        )

    def get(self, url: str, **kwargs: Any) -> Response:
        self.calls.append(("GET", url, kwargs))
        if url.endswith(".idx"):
            return Response(
                200,
                content=self.index,
                headers={
                    "Last-Modified": LM_INDEX,
                    "ETag": '"idx-etag"',
                    "Content-Length": str(len(self.index)),
                },
            )
        return Response(
            self.range_status,
            content=PAYLOAD,
            headers={
                "Last-Modified": LM_GRIB,
                "ETag": self.grib_etag,
                "Content-Length": str(len(PAYLOAD)),
                "Content-Range": "bytes 10-19/30",
            },
        )

    def close(self) -> None:
        self.closed = True


def fixed_now() -> datetime:
    return datetime(2026, 7, 27, 12, 0, tzinfo=UTC)


def fake_decoder(
    payload: bytes, stations: dict[str, dict[str, float]]
) -> dict[str, dict[str, float]]:
    assert payload == PAYLOAD
    return {
        station: {
            "temperature_2m_f": 70.5,
            "grid_lat": details["lat"] + 0.01,
            "grid_lon": details["lon"] - 0.01,
        }
        for station, details in stations.items()
    }


def small_config(*, forecast_hours: list[int] | None = None) -> dict[str, Any]:
    hours = forecast_hours or [5]
    valid = [
        f"2023-02-02T{hour:02d}:00:00Z"
        for hour in hours
    ]
    return {
        "stations": {
            "KATL": {"lat": 33.6407, "lon": -84.4277},
            "KDEN": {"lat": 39.8561, "lon": -104.6737},
        },
        "comparator_jobs": [
            {
                "cycle_hour_utc": 0,
                "cycle_utc": "2023-02-02T00:00:00Z",
                "decision_time_utc": "2023-02-02T05:00:00Z",
                "expected_projection_count": len(hours),
                "expected_valid_times_utc": valid,
                "forecast_hours": hours,
                "job_id": "hrrr_conus_KATL_2023-02-02",
                "model": "hrrr_conus",
                "selection": "fixed_cycle_fail_closed_no_fallback",
                "station": "KATL",
                "target_date_local": "2023-02-02",
            },
            {
                "cycle_hour_utc": 0,
                "cycle_utc": "2023-02-02T00:00:00Z",
                "decision_time_utc": "2023-02-02T07:00:00Z",
                "expected_projection_count": len(hours),
                "expected_valid_times_utc": valid,
                "forecast_hours": hours,
                "job_id": "hrrr_conus_KDEN_2023-02-02",
                "model": "hrrr_conus",
                "selection": "fixed_cycle_fail_closed_no_fallback",
                "station": "KDEN",
                "target_date_local": "2023-02-02",
            },
        ],
    }


def test_exact_hrrr_and_gfs_urls_require_00z() -> None:
    cycle = datetime(2023, 2, 2, 0, tzinfo=UTC)
    hrrr, hrrr_idx = collector.comparator_urls("hrrr_conus", cycle, 5)
    assert hrrr == (
        "https://noaa-hrrr-bdp-pds.s3.amazonaws.com/"
        "hrrr.20230202/conus/hrrr.t00z.wrfnatf05.grib2"
    )
    assert hrrr_idx == f"{hrrr}.idx"
    gfs, gfs_idx = collector.comparator_urls("gfs_025", cycle, 31)
    assert gfs == (
        "https://noaa-gfs-bdp-pds.s3.amazonaws.com/"
        "gfs.20230202/00/atmos/gfs.t00z.pgrb2.0p25.f031"
    )
    assert gfs_idx == f"{gfs}.idx"
    with pytest.raises(collector.ConfigError, match="exact 00Z"):
        collector.comparator_urls(
            "hrrr_conus", datetime(2023, 2, 2, 1, tzinfo=UTC), 5
        )


@pytest.mark.parametrize(
    "text",
    [
        "1:0:d=x:TMP:2 m above ground:ens std dev:",
        "\n".join(
            [
                "1:0:d=x:TMP:2 m above ground:5 hour fcst:",
                "2:10:d=x:TMP:2 m above ground:5 hour fcst:",
            ]
        ),
        "malformed",
        "1:40:d=x:TMP:2 m above ground:5 hour fcst:",
    ],
)
def test_index_selection_rejects_missing_ambiguous_malformed_or_oob(
    text: str,
) -> None:
    with pytest.raises(collector.IndexSelectionError):
        collector.select_deterministic_tmp2m(text, 30)


def test_index_selection_verifies_exact_cycle_and_forecast_hour() -> None:
    cycle = datetime(2023, 2, 2, 0, tzinfo=UTC)
    record = collector.select_deterministic_tmp2m(
        INDEX.decode(),
        30,
        expected_cycle=cycle,
        expected_forecast_hour=5,
    )
    assert record.byte_range == "10-19"
    with pytest.raises(collector.IndexSelectionError, match="index cycle"):
        collector.select_deterministic_tmp2m(
            INDEX.decode(),
            30,
            expected_cycle=datetime(2023, 2, 3, 0, tzinfo=UTC),
            expected_forecast_hour=5,
        )
    with pytest.raises(collector.IndexSelectionError, match="qualifiers"):
        collector.select_deterministic_tmp2m(
            INDEX.decode(),
            30,
            expected_cycle=cycle,
            expected_forecast_hour=6,
        )


def test_build_expected_rows_consumes_exact_schedule() -> None:
    rows = collector.build_expected_rows(small_config(forecast_hours=[5, 6]))
    assert len(rows) == 4
    assert {row.forecast_hour for row in rows} == {5, 6}
    assert {row.model for row in rows} == {"hrrr_conus"}
    changed = small_config()
    changed["comparator_jobs"][0]["cycle_utc"] = "2023-02-02T01:00:00Z"
    with pytest.raises(collector.ConfigError, match="exact 00Z"):
        collector.build_expected_rows(changed)


def test_collect_projection_preserves_full_lineage_and_conditional_requests() -> None:
    rows = collector.build_expected_rows(small_config())
    task = collector.build_tasks(rows)[0]
    session = MockSession()
    outcomes = collector.collect_projection(
        task,
        session=session,
        lineage=LINEAGE,
        decoder=fake_decoder,
        now_fn=fixed_now,
    )
    assert [outcome.status for outcome in outcomes] == ["ok", "ok"]
    row = outcomes[0].row
    assert row is not None
    assert row["model_cycle_utc"] == "2023-02-02T00:00:00Z"
    assert row["forecast_valid_time_utc"] == "2023-02-02T05:00:00Z"
    assert row["source_available_at_utc"] == "2023-02-02T01:10:00Z"
    assert row["causal_available_at_utc"] == "2023-02-02T01:25:00Z"
    assert row["noaa_idx_content_length"] == len(INDEX)
    assert row["noaa_grib_content_length"] == 30
    assert row["noaa_byte_range"] == "10-19"
    assert row["noaa_content_range"] == "bytes 10-19/30"
    assert row["raw_index_sha256"] == collector.sha256_bytes(INDEX)
    assert row["raw_payload_sha256"] == collector.sha256_bytes(PAYLOAD)
    assert row["config_sha256"] == "config-hash"
    idx_get = next(
        call for call in session.calls if call[0] == "GET" and call[1].endswith(".idx")
    )
    grib_get = next(
        call for call in session.calls if call[0] == "GET" and not call[1].endswith(".idx")
    )
    assert idx_get[2]["headers"] == {"If-Match": '"idx-etag"'}
    assert grib_get[2]["headers"] == {
        "Range": "bytes=10-19",
        "If-Match": '"grib-etag"',
    }
    assert sum(call[0] == "HEAD" for call in session.calls) == 4


def test_availability_is_station_specific_and_skips_late_station() -> None:
    config = small_config()
    config["comparator_jobs"][0]["decision_time_utc"] = "2023-02-02T01:24:59Z"
    rows = collector.build_expected_rows(config)
    outcomes = collector.collect_projection(
        collector.build_tasks(rows)[0],
        session=MockSession(),
        lineage=LINEAGE,
        decoder=fake_decoder,
        now_fn=fixed_now,
    )
    by_station = {outcome.target.station: outcome for outcome in outcomes}
    assert by_station["KATL"].status == "excluded"
    assert isinstance(by_station["KATL"].error, collector.AvailabilityError)
    assert by_station["KDEN"].status == "ok"


@pytest.mark.parametrize("range_status", [200, 204])
def test_range_must_be_exact_http_206(range_status: int) -> None:
    task = collector.build_tasks(
        collector.build_expected_rows(small_config())
    )[0]
    outcomes = collector.execute_projection(
        task,
        session=MockSession(range_status=range_status),
        lineage=LINEAGE,
        decoder=fake_decoder,
        now_fn=fixed_now,
    )
    assert {outcome.status for outcome in outcomes} == {"failure"}
    assert all(
        isinstance(outcome.error, collector.HTTPCollectionError)
        for outcome in outcomes
    )


def test_repeated_head_rejects_changed_identity() -> None:
    task = collector.build_tasks(
        collector.build_expected_rows(small_config())
    )[0]
    outcomes = collector.execute_projection(
        task,
        session=MockSession(post_grib_etag='"changed"'),
        lineage=LINEAGE,
        decoder=fake_decoder,
        now_fn=fixed_now,
    )
    assert {outcome.status for outcome in outcomes} == {"excluded"}
    assert all(
        isinstance(outcome.error, collector.SourceIdentityError)
        for outcome in outcomes
    )


def test_missing_archive_object_is_explicit_exclusion() -> None:
    task = collector.build_tasks(
        collector.build_expected_rows(small_config())
    )[0]
    outcomes = collector.execute_projection(
        task,
        session=MockSession(head_status=404),
        lineage=LINEAGE,
        decoder=fake_decoder,
        now_fn=fixed_now,
    )
    assert {outcome.status for outcome in outcomes} == {"excluded"}
    assert all(
        isinstance(outcome.error, collector.SourceUnavailableError)
        for outcome in outcomes
    )


def test_resumable_run_deduplicates_and_writes_complete_manifest(
    tmp_path: Path,
) -> None:
    output = tmp_path / "observations.jsonl"
    events = tmp_path / "failures.jsonl"
    manifest = tmp_path / "manifest.json"
    sessions: list[MockSession] = []

    def factory() -> MockSession:
        session = MockSession()
        sessions.append(session)
        return session

    first = collector.run_collection(
        small_config(),
        lineage=LINEAGE,
        output_path=output,
        events_path=events,
        manifest_path=manifest,
        session_factory=factory,
        decoder=fake_decoder,
        now_fn=fixed_now,
        workers=2,
    )
    call_count = sum(len(session.calls) for session in sessions)
    second = collector.run_collection(
        small_config(),
        lineage=LINEAGE,
        output_path=output,
        events_path=events,
        manifest_path=manifest,
        session_factory=factory,
        decoder=fake_decoder,
        now_fn=fixed_now,
        workers=2,
    )
    assert first["status"] == "complete"
    assert first["scheduled_rows"] == 2
    assert first["ok_rows"] == 2
    assert second["status"] == "complete"
    assert sum(len(session.calls) for session in sessions) == call_count
    rows = [
        json.loads(line)
        for line in output.read_text(encoding="utf-8").splitlines()
    ]
    assert len(rows) == 2
    assert len({collector.row_key(row) for row in rows}) == 2
    assert json.loads(manifest.read_text(encoding="utf-8"))["output_sha256"]


def test_transient_failure_is_preserved_and_retried(
    tmp_path: Path,
) -> None:
    output = tmp_path / "observations.jsonl"
    events = tmp_path / "failures.jsonl"
    manifest = tmp_path / "manifest.json"
    queue = [MockSession(range_status=500), MockSession()]

    first = collector.run_collection(
        small_config(),
        lineage=LINEAGE,
        output_path=output,
        events_path=events,
        manifest_path=manifest,
        session_factory=lambda: queue[0],
        decoder=fake_decoder,
        now_fn=fixed_now,
        workers=1,
    )
    queue.pop(0)
    second = collector.run_collection(
        small_config(),
        lineage=LINEAGE,
        output_path=output,
        events_path=events,
        manifest_path=manifest,
        session_factory=lambda: queue[0],
        decoder=fake_decoder,
        now_fn=fixed_now,
        workers=1,
    )
    assert first["status"] == "incomplete"
    assert first["unresolved_rows"] == 2
    assert first["failure_attempts_preserved"] == 2
    assert second["status"] == "complete"
    assert second["ok_rows"] == 2
    assert second["failure_attempts_preserved"] == 2
    failure_rows = [
        json.loads(line)
        for line in events.read_text(encoding="utf-8").splitlines()
    ]
    assert {row["attempt"] for row in failure_rows} == {1}


def test_permanent_exclusion_is_terminal_and_excludes_whole_job(
    tmp_path: Path,
) -> None:
    output = tmp_path / "observations.jsonl"
    manifest_path = tmp_path / "manifest.json"
    result = collector.run_collection(
        small_config(),
        lineage=LINEAGE,
        output_path=output,
        events_path=tmp_path / "failures.jsonl",
        manifest_path=manifest_path,
        session_factory=lambda: MockSession(head_status=404),
        decoder=fake_decoder,
        now_fn=fixed_now,
        workers=1,
    )
    assert result["status"] == "complete_with_exclusions"
    assert result["excluded_rows"] == 2
    assert len(result["excluded_jobs"]) == 2
    assert all(
        item["policy"] == "exclude entire station-model-date"
        for item in result["excluded_jobs"]
    )
    terminal = [
        json.loads(line)
        for line in output.read_text(encoding="utf-8").splitlines()
    ]
    assert {row["status"] for row in terminal} == {"excluded"}
    assert {
        row["exclusion_class"] for row in terminal
    } == {"SourceUnavailableError"}


def test_resume_rejects_wrong_lineage_or_duplicate_terminal_rows(
    tmp_path: Path,
) -> None:
    expected_rows = collector.build_expected_rows(small_config())
    expected = {row.key: row for row in expected_rows}
    row = collector._base_row(expected_rows[0], LINEAGE)
    row["status"] = "excluded"
    path = tmp_path / "terminal.jsonl"
    path.write_text(json.dumps(row) + "\n", encoding="utf-8")
    wrong = dict(LINEAGE)
    wrong["config_sha256"] = "different"
    with pytest.raises(collector.ComparatorCollectionError, match="lineage mismatch"):
        collector.load_terminal_rows(path, expected=expected, lineage=wrong)
    path.write_text(
        json.dumps(row) + "\n" + json.dumps(row) + "\n",
        encoding="utf-8",
    )
    with pytest.raises(collector.ComparatorCollectionError, match="duplicate"):
        collector.load_terminal_rows(path, expected=expected, lineage=LINEAGE)


def test_changed_model_grid_is_rejected_on_resume(tmp_path: Path) -> None:
    config = small_config(forecast_hours=[5, 6])
    output = tmp_path / "observations.jsonl"
    events = tmp_path / "failures.jsonl"
    manifest = tmp_path / "manifest.json"
    calls = 0

    def changing_decoder(
        payload: bytes, stations: dict[str, dict[str, float]]
    ) -> dict[str, dict[str, float]]:
        nonlocal calls
        calls += 1
        decoded = fake_decoder(payload, stations)
        if calls > 1:
            for sample in decoded.values():
                sample["grid_lat"] += 0.1
        return decoded

    result = collector.run_collection(
        config,
        lineage=LINEAGE,
        output_path=output,
        events_path=events,
        manifest_path=manifest,
        session_factory=MockSession,
        decoder=changing_decoder,
        now_fn=fixed_now,
        workers=1,
    )
    assert result["status"] == "complete_with_exclusions"
    assert result["ok_rows"] == 2
    assert result["excluded_rows"] == 2
    assert sorted(
        item["grid_lat"] for item in result["frozen_grid_points"].values()
    ) == pytest.approx([33.6507, 39.8661])


def test_checked_in_config_and_source_hashes_are_locked() -> None:
    config, lineage = collector.load_locked_config(collector.DEFAULT_CONFIG)
    rows = collector.build_expected_rows(config)
    assert lineage["config_sha256"] == collector.sha256_file(
        collector.DEFAULT_CONFIG
    )
    with pytest.raises(collector.ConfigError, match="config SHA-256 changed"):
        collector.load_locked_config(
            collector.DEFAULT_CONFIG,
            expected_config_sha256="0" * 64,
        )
    assert len(config["comparator_jobs"]) == 720
    assert len(rows) == 17_286
    assert {row.model for row in rows} == {"hrrr_conus", "gfs_025"}
