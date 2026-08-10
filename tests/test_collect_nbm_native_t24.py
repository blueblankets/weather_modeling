from __future__ import annotations

import importlib.util
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pytest


MODULE_PATH = (
    Path(__file__).resolve().parents[1]
    / "scripts"
    / "research"
    / "collect_nbm_native_t24.py"
)
SPEC = importlib.util.spec_from_file_location("collect_nbm_native_t24", MODULE_PATH)
assert SPEC and SPEC.loader
nbm = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = nbm
SPEC.loader.exec_module(nbm)


UTC = timezone.utc
LM_IDX = "Wed, 01 May 2024 02:10:00 GMT"
LM_GRIB = "Wed, 01 May 2024 02:12:00 GMT"
INDEX = "\n".join(
    [
        "1:0:d=2024050101:VIS:surface:24 hour fcst:",
        "2:10:d=2024050101:TMP:2 m above ground:24 hour fcst:",
        "3:20:d=2024050101:TMP:2 m above ground:ens std dev:24 hour fcst:",
        "4:30:d=2024050101:DPT:2 m above ground:24 hour fcst:",
    ]
)


class Response:
    def __init__(
        self,
        status_code: int,
        content: bytes = b"",
        headers: dict[str, str] | None = None,
    ) -> None:
        self.status_code = status_code
        self.content = content
        self.headers = headers or {}


class Session:
    def __init__(self, *, range_status: int = 206, range_headers: dict[str, str] | None = None):
        self.calls: list[tuple[str, str, dict[str, Any]]] = []
        self.range_status = range_status
        self.range_headers = range_headers

    def get(self, url: str, **kwargs: Any) -> Response:
        self.calls.append(("GET", url, kwargs))
        if url.endswith(".idx"):
            return Response(
                200,
                INDEX.encode(),
                {
                    "Last-Modified": LM_IDX,
                    "ETag": '"idx-etag"',
                    "Content-Length": str(len(INDEX.encode())),
                },
            )
        headers = self.range_headers or {
            "Last-Modified": LM_GRIB,
            "ETag": '"grib-etag"',
            "Content-Range": "bytes 10-19/40",
        }
        return Response(self.range_status, b"0123456789", headers)

    def head(self, url: str, **kwargs: Any) -> Response:
        self.calls.append(("HEAD", url, kwargs))
        if url.endswith(".idx"):
            return Response(
                200,
                headers={
                    "Last-Modified": LM_IDX,
                    "ETag": '"idx-etag"',
                    "Content-Length": str(len(INDEX.encode())),
                },
            )
        return Response(
            200,
            headers={
                "Last-Modified": LM_GRIB,
                "ETag": '"grib-etag"',
                "Content-Length": "40",
            },
        )


def fixed_now() -> datetime:
    return datetime(2026, 7, 26, 12, 0, tzinfo=UTC)


def fake_decoder(
    payload: bytes, stations: dict[str, dict[str, float]]
) -> dict[str, dict[str, float]]:
    assert payload == b"0123456789"
    return {
        station: {
            "temperature_2m_f": 70.0 + position,
            "grid_lat": details["lat"] + 0.01,
            "grid_lon": details["lon"] - 0.01,
        }
        for position, (station, details) in enumerate(stations.items())
    }


def test_nbm_v4_core_urls() -> None:
    cycle = datetime(2024, 5, 1, 1, tzinfo=UTC)
    grib, idx = nbm.nbm_urls(cycle, 24)
    assert grib == (
        "https://noaa-nbm-grib2-pds.s3.amazonaws.com/"
        "blend.20240501/01/core/blend.t01z.core.f024.co.grib2"
    )
    assert idx == f"{grib}.idx"


def test_selects_deterministic_tmp2m_and_excludes_std_dev() -> None:
    selected = nbm.select_deterministic_tmp2m(INDEX, grib_size=40)
    assert selected.start == 10
    assert selected.end == 19
    assert "ens std dev" not in selected.line


@pytest.mark.parametrize(
    "index_text",
    [
        "1:0:d=2024050101:TMP:2 m above ground:ens std dev:",
        "\n".join(
            [
                "1:0:d=2024050101:TMP:2 m above ground:24 hour fcst:",
                "2:10:d=2024050101:TMP:2 m above ground:24 hour fcst:",
            ]
        ),
        "malformed",
    ],
)
def test_index_selection_fails_closed_when_missing_ambiguous_or_malformed(
    index_text: str,
) -> None:
    with pytest.raises(nbm.IndexSelectionError):
        nbm.select_deterministic_tmp2m(index_text, grib_size=100)


def test_availability_gate_uses_latest_object_plus_margin() -> None:
    idx_modified = datetime(2024, 5, 1, 2, 10, tzinfo=UTC)
    grib_modified = datetime(2024, 5, 1, 2, 12, tzinfo=UTC)
    source, gated = nbm.causal_availability(
        idx_modified,
        grib_modified,
        datetime(2024, 5, 1, 2, 27, tzinfo=UTC),
        timedelta(minutes=15),
    )
    assert source == grib_modified
    assert gated == datetime(2024, 5, 1, 2, 27, tzinfo=UTC)

    source, gated = nbm.causal_availability(
        datetime(2024, 5, 1, 2, 20, tzinfo=UTC),
        grib_modified,
        datetime(2024, 5, 1, 2, 35, tzinfo=UTC),
        timedelta(minutes=15),
    )
    assert source == datetime(2024, 5, 1, 2, 20, tzinfo=UTC)
    assert gated == datetime(2024, 5, 1, 2, 35, tzinfo=UTC)

    with pytest.raises(nbm.AvailabilityError):
        nbm.causal_availability(
            idx_modified,
            grib_modified,
            datetime(2024, 5, 1, 2, 26, 59, tzinfo=UTC),
            timedelta(minutes=15),
        )


def test_collect_slice_preserves_lineage_and_decodes_once_for_all_stations() -> None:
    session = Session()
    stations = {
        "KORD": {"lat": 41.9602, "lon": -87.9316},
        "KATL": {"lat": 33.6407, "lon": -84.4277},
    }
    decoder_calls = 0

    def counting_decoder(payload: bytes, configured: Any) -> dict[str, dict[str, float]]:
        nonlocal decoder_calls
        decoder_calls += 1
        assert configured is stations
        return fake_decoder(payload, configured)

    rows = nbm.collect_slice(
        cycle=datetime(2024, 5, 1, 1, tzinfo=UTC),
        forecast_hour=24,
        decision_time=datetime(2024, 5, 1, 3, tzinfo=UTC),
        stations=stations,
        latency_margin=timedelta(minutes=15),
        session=session,
        decoder=counting_decoder,
        now_fn=fixed_now,
    )

    assert decoder_calls == 1
    assert [row["station"] for row in rows] == ["KATL", "KORD"]
    row = rows[0]
    assert row["model_cycle_utc"] == "2024-05-01T01:00:00Z"
    assert row["forecast_hour"] == 24
    assert row["forecast_valid_time_utc"] == "2024-05-02T01:00:00Z"
    assert row["noaa_idx_last_modified_utc"] == "2024-05-01T02:10:00Z"
    assert row["noaa_grib_last_modified_utc"] == "2024-05-01T02:12:00Z"
    assert row["noaa_idx_etag"] == '"idx-etag"'
    assert row["noaa_grib_etag"] == '"grib-etag"'
    assert row["noaa_idx_content_length"] == len(INDEX.encode())
    assert row["noaa_grib_content_length"] == 40
    assert row["noaa_byte_range"] == "10-19"
    assert row["noaa_content_range"] == "bytes 10-19/40"
    assert row["raw_index_sha256"] == nbm.hashlib.sha256(
        INDEX.encode()
    ).hexdigest()
    assert row["raw_payload_sha256"] == (
        "84d89877f0d4041efb6bf91a16f0248f2fd573e6af05c19f96bed"
        "b9f882f7882"
    )
    assert row["causal_available_at_utc"] == "2024-05-01T02:27:00Z"
    assert row["request_access_time_utc"] == "2026-07-26T12:00:00Z"
    range_call = next(
        call
        for call in session.calls
        if call[0] == "GET" and not call[1].endswith(".idx")
    )
    assert range_call[0] == "GET"
    assert range_call[2]["headers"] == {
        "Range": "bytes=10-19",
        "If-Match": '"grib-etag"',
    }
    assert row["idx_recheck_accessed_at_utc"] == "2026-07-26T12:00:00Z"
    assert row["grib_recheck_accessed_at_utc"] == "2026-07-26T12:00:00Z"
    assert [call[0] for call in session.calls].count("HEAD") == 4


def test_range_download_requires_206_before_decode() -> None:
    decoded = False

    def decoder(_payload: bytes, _stations: Any) -> dict[str, dict[str, float]]:
        nonlocal decoded
        decoded = True
        return {}

    with pytest.raises(nbm.NBMCollectionError, match="required 206"):
        nbm.collect_slice(
            cycle=datetime(2024, 5, 1, 1, tzinfo=UTC),
            forecast_hour=24,
            decision_time=datetime(2024, 5, 1, 3, tzinfo=UTC),
            stations={"KORD": {"lat": 41.9602, "lon": -87.9316}},
            latency_margin=timedelta(minutes=15),
            session=Session(range_status=200),
            decoder=decoder,
            now_fn=fixed_now,
        )
    assert not decoded


def test_range_download_rejects_changed_grib_identity() -> None:
    session = Session(
        range_headers={
            "Last-Modified": LM_GRIB,
            "ETag": '"changed-etag"',
            "Content-Range": "bytes 10-19/40",
        }
    )
    with pytest.raises(nbm.SourceIdentityError, match="identity changed"):
        nbm.collect_slice(
            cycle=datetime(2024, 5, 1, 1, tzinfo=UTC),
            forecast_hour=24,
            decision_time=datetime(2024, 5, 1, 3, tzinfo=UTC),
            stations={"KORD": {"lat": 41.9602, "lon": -87.9316}},
            latency_margin=timedelta(minutes=15),
            session=session,
            decoder=fake_decoder,
            now_fn=fixed_now,
        )


def test_range_download_rejects_wrong_total_object_size() -> None:
    session = Session(
        range_headers={
            "Last-Modified": LM_GRIB,
            "ETag": '"grib-etag"',
            "Content-Range": "bytes 10-19/41",
        }
    )
    with pytest.raises(nbm.SourceIdentityError, match="does not match GRIB size"):
        nbm.collect_slice(
            cycle=datetime(2024, 5, 1, 1, tzinfo=UTC),
            forecast_hour=24,
            decision_time=datetime(2024, 5, 1, 3, tzinfo=UTC),
            stations={"KORD": {"lat": 41.9602, "lon": -87.9316}},
            latency_margin=timedelta(minutes=15),
            session=session,
            decoder=fake_decoder,
            now_fn=fixed_now,
        )


def test_run_collection_resumes_and_deduplicates(tmp_path: Path) -> None:
    output = tmp_path / "nbm.jsonl"
    config = {
        "latency_margin_minutes": 15,
        "stations": {
            "KORD": {"lat": 41.9602, "lon": -87.9316},
            "KATL": {"lat": 33.6407, "lon": -84.4277},
        },
        "jobs": [
            {
                "cycle_utc": "2024-05-01T01:00:00Z",
                "forecast_hours": [24],
                "decision_time_utc": "2024-05-01T03:00:00Z",
            }
        ],
    }
    first = nbm.run_collection(
        config,
        output,
        session=Session(),
        decoder=fake_decoder,
        now_fn=fixed_now,
    )
    second_session = Session()
    second = nbm.run_collection(
        config,
        output,
        session=second_session,
        decoder=fake_decoder,
        now_fn=fixed_now,
    )

    assert first == {
        "jobs_configured": 1,
        "jobs_fetched": 1,
        "jobs_failed": 0,
        "jobs_skipped_complete": 0,
        "rows_appended": 2,
        "rows_complete": 2,
    }
    assert second == {
        "jobs_configured": 1,
        "jobs_fetched": 0,
        "jobs_failed": 0,
        "jobs_skipped_complete": 1,
        "rows_appended": 0,
        "rows_complete": 2,
    }
    assert second_session.calls == []
    rows = [json.loads(line) for line in output.read_text(encoding="utf-8").splitlines()]
    assert len(rows) == 2
    assert len({nbm.row_key(row) for row in rows}) == 2


def test_run_collection_preserves_failures_and_returns_incomplete_summary(
    tmp_path: Path,
) -> None:
    output = tmp_path / "nbm.jsonl"
    errors = tmp_path / "nbm.errors.jsonl"
    config = {
        "latency_margin_minutes": 15,
        "stations": {"KATL": {"lat": 33.6407, "lon": -84.4277}},
        "jobs": [
            {
                "cycle_utc": "2024-05-01T01:00:00Z",
                "forecast_hours": [24],
                "decision_time_utc": "2024-05-01T03:00:00Z",
            }
        ],
        "_collection_config_sha256": "a" * 64,
        "_collector_sha256": "b" * 64,
    }

    summary = nbm.run_collection(
        config,
        output,
        session=Session(range_status=500),
        decoder=fake_decoder,
        now_fn=fixed_now,
        error_path=errors,
    )

    assert summary["jobs_failed"] == 1
    assert summary["jobs_fetched"] == 0
    assert summary["rows_appended"] == 0
    record = json.loads(errors.read_text(encoding="utf-8"))
    assert record["record_type"] == "collection_error"
    assert record["error_type"] == "NBMCollectionError"
    assert record["collection_config_sha256"] == "a" * 64
    assert record["collector_sha256"] == "b" * 64


def test_config_rejects_conflicting_decision_times_for_same_slice() -> None:
    jobs = [
        {
            "cycle_utc": "2024-05-01T01:00:00Z",
            "forecast_hours": [24],
            "decision_time_utc": "2024-05-01T03:00:00Z",
        },
        {
            "cycle_utc": "2024-05-01T01:00:00Z",
            "forecast_hours": [24],
            "decision_time_utc": "2024-05-01T04:00:00Z",
        },
    ]
    with pytest.raises(ValueError, match="conflicting decision times"):
        nbm._expanded_jobs(jobs)


def test_resume_fails_closed_on_corrupt_or_duplicate_rows(tmp_path: Path) -> None:
    corrupt = tmp_path / "corrupt.jsonl"
    corrupt.write_text("{not-json}\n", encoding="utf-8")
    with pytest.raises(nbm.NBMCollectionError, match="invalid resume row"):
        nbm.load_completed_keys(corrupt)

    duplicate = tmp_path / "duplicate.jsonl"
    row = {
        "station": "KORD",
        "model_cycle_utc": "2024-05-01T01:00:00Z",
        "forecast_hour": 24,
        "status": "ok",
    }
    line = json.dumps(row)
    duplicate.write_text(f"{line}\n{line}\n", encoding="utf-8")
    with pytest.raises(nbm.NBMCollectionError, match="duplicate resume key"):
        nbm.load_completed_keys(duplicate)
