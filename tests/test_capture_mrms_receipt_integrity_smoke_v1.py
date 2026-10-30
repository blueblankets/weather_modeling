from __future__ import annotations

import gzip
import hashlib
import io
import json
import os
import re
import sys
import urllib.parse
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts" / "research"))

import capture_mrms_receipt_integrity_smoke_v1 as capture  # noqa: E402


UTC = timezone.utc
SOURCE_TIME = datetime(2026, 10, 30, 15, 0, tzinfo=UTC)
KEY = (
    "CONUS/MergedReflectivityQC_02.00/20261030/"
    "MRMS_MergedReflectivityQC_02.00_20261030-150000.grib2.gz"
)
ETAG = "fixture-etag"


class FakeClock:
    def __init__(self, start: datetime) -> None:
        self.value = start

    def __call__(self) -> datetime:
        self.value += timedelta(milliseconds=10)
        return self.value


class FakeResponse:
    def __init__(self, body: bytes, status: int, headers: dict[str, str]) -> None:
        self.body = io.BytesIO(body)
        self.status = status
        self.headers = headers

    def __enter__(self) -> FakeResponse:
        return self

    def __exit__(self, *_args: object) -> None:
        return None

    def getcode(self) -> int:
        return self.status

    def read(self, size: int = -1) -> bytes:
        return self.body.read(size)


class FakeMRMSSource:
    def __init__(self, payload: bytes) -> None:
        self.payload = payload
        self.get_ranges: list[str | None] = []
        self.get_count = 0

    def __call__(self, request: object, timeout: int) -> FakeResponse:
        del timeout
        url = urllib.parse.urlparse(request.full_url)
        query = urllib.parse.parse_qs(url.query)
        if "list-type" in query:
            prefix = query["prefix"][0]
            product_day = KEY.split("/")[2]
            contents = ""
            if prefix.endswith(f"{product_day}/"):
                contents = (
                    "<Contents><Key>"
                    + KEY
                    + "</Key><Size>"
                    + str(len(self.payload))
                    + f'</Size><ETag>"{ETAG}"</ETag>'
                    + "<LastModified>2026-10-30T15:00:02.000Z</LastModified></Contents>"
                )
            body = (
                "<ListBucketResult><IsTruncated>false</IsTruncated>"
                + contents
                + "</ListBucketResult>"
            ).encode()
            return FakeResponse(body, 200, {"Content-Length": str(len(body))})

        self.get_count += 1
        range_header = request.headers.get("Range")
        self.get_ranges.append(range_header)
        offset = int(re.fullmatch(r"bytes=(\d+)-", range_header).group(1)) if range_header else 0
        body = self.payload[offset:]
        status = 206 if range_header else 200
        headers = {
            "Content-Length": str(len(body)),
            "ETag": f'"{ETAG}"',
            "Last-Modified": "Fri, 30 Oct 2026 15:00:02 GMT",
        }
        if range_header:
            headers["Content-Range"] = f"bytes {offset}-{len(self.payload) - 1}/{len(self.payload)}"
        return FakeResponse(body, status, headers)


def stations() -> dict[str, capture.Station]:
    return {
        code: capture.Station(code, 35.0, -97.0, "America/Chicago")
        for code in capture.TARGET_STATIONS
    }


def collector(
    path: Path,
    source: FakeMRMSSource,
    *,
    byte_cap: int = capture.MAX_BYTE_CAP,
    interrupt_after_transfer_bytes: int | None = None,
    repair_corrupt: bool = False,
) -> capture.MRMSCollector:
    clock = FakeClock(SOURCE_TIME - timedelta(minutes=1))
    instance = capture.MRMSCollector(
        output_dir=path,
        stations=stations(),
        station_config_sha256="a" * 64,
        byte_cap=byte_cap,
        duration_seconds=capture.MAX_DURATION_SECONDS,
        poll_seconds=120,
        opener=source,
        clock=clock,
        interrupt_after_transfer_bytes=interrupt_after_transfer_bytes,
        repair_corrupt=repair_corrupt,
    )
    clock.value = SOURCE_TIME + timedelta(minutes=1)
    return instance


def install_fake_parser(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        capture,
        "parse_grib",
        lambda _payload, _stations: {
            "metadata": {"fixture": True},
            "station_nearest_points": [{"station": code} for code in capture.TARGET_STATIONS],
        },
    )
    monkeypatch.setattr(capture.MRMSCollector, "_eccodes_version", staticmethod(lambda: "fixture"))


def test_interruption_resume_idempotence_and_corrupt_repair(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    install_fake_parser(monkeypatch)
    payload = gzip.compress(os.urandom(180_000), mtime=0)
    source = FakeMRMSSource(payload)
    first = collector(
        tmp_path,
        source,
        interrupt_after_transfer_bytes=64 * 1024,
        repair_corrupt=True,
    )

    with pytest.raises(capture.SimulatedInterruption):
        first.poll_once(SOURCE_TIME)
    manifest = json.loads(first.manifest_path.read_text(encoding="utf-8"))
    assert manifest["objects"][KEY]["status"] == "partial"
    assert manifest["objects"][KEY]["partial_bytes"] == 64 * 1024
    assert all(page["evidence"]["path"] for page in manifest["polls"][0]["pages"])

    resumed = collector(tmp_path, source, repair_corrupt=True)
    resumed.poll_once(SOURCE_TIME)
    record = resumed.manifest["objects"][KEY]
    accepted_path = tmp_path / record["local_path"]
    assert record["status"] == "accepted"
    assert source.get_ranges[1] == f'bytes={64 * 1024}-'
    assert record["sha256"] == hashlib.sha256(payload).hexdigest().upper()
    assert record["first_seen_to_get_seconds"] >= 0
    assert record["parse_completed_at"] >= record["parse_started_at"]
    assert resumed.manifest["accepted_object_bytes"] == len(payload)

    rerun = collector(tmp_path, source, repair_corrupt=True)
    rerun.poll_once(SOURCE_TIME)
    assert rerun.manifest["objects"][KEY]["idempotent_skip_count"] == 1

    damaged = bytearray(accepted_path.read_bytes())
    damaged[0] ^= 0x01
    accepted_path.write_bytes(damaged)
    repair_run = collector(tmp_path, source, repair_corrupt=True)
    repair_run.poll_once(SOURCE_TIME)
    repaired = repair_run.manifest["objects"][KEY]
    assert repaired["status"] == "accepted"
    assert len(repaired["corrupt_backups"]) == 1
    assert accepted_path.read_bytes() == payload


def test_corrupt_accepted_object_is_rejected_without_overwrite(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    install_fake_parser(monkeypatch)
    payload = gzip.compress(os.urandom(1400), mtime=0)
    source = FakeMRMSSource(payload)
    first = collector(tmp_path, source, repair_corrupt=True)
    first.poll_once(SOURCE_TIME)
    record = first.manifest["objects"][KEY]
    accepted_path = tmp_path / record["local_path"]
    damaged = bytearray(accepted_path.read_bytes())
    damaged[0] ^= 0x01
    accepted_path.write_bytes(damaged)
    get_count = source.get_count

    reject_run = collector(tmp_path, source)
    reject_run.poll_once(SOURCE_TIME)

    assert reject_run.manifest["objects"][KEY]["status"] == "corrupt_rejected"
    assert accepted_path.read_bytes() == damaged
    assert source.get_count == get_count


def test_accepted_object_byte_cap_stops_before_get(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    install_fake_parser(monkeypatch)
    payload = gzip.compress(os.urandom(1000), mtime=0)
    source = FakeMRMSSource(payload)
    instance = collector(tmp_path, source, byte_cap=1)

    instance.poll_once(SOURCE_TIME)

    assert instance.manifest["status"] == "cap_reached"
    assert source.get_count == 0
    assert instance.manifest["accepted_object_bytes"] == 0


def test_validating_state_recovers_after_final_object_move(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    install_fake_parser(monkeypatch)
    payload = gzip.compress(os.urandom(1200), mtime=0)
    source = FakeMRMSSource(payload)
    instance = collector(tmp_path, source)
    instance.poll_once(SOURCE_TIME)
    record = instance.manifest["objects"][KEY]
    record["status"] = "validating"
    instance._save()
    get_count = source.get_count

    recovered = collector(tmp_path, source)
    recovered.poll_once(SOURCE_TIME)

    assert recovered.manifest["objects"][KEY]["status"] == "accepted"
    assert source.get_count == get_count


def test_pre_run_scans_are_excluded_from_prospective_capture(tmp_path: Path) -> None:
    source = FakeMRMSSource(gzip.compress(os.urandom(1200), mtime=0))
    instance = collector(tmp_path, source)
    instance.manifest["started_at"] = capture.iso_utc(SOURCE_TIME + timedelta(seconds=1))
    instance._save()

    poll = instance.poll_once(SOURCE_TIME + timedelta(minutes=1))

    assert poll["eligible_pre_run_keys_excluded"] == 1
    assert poll["new_eligible_keys"] == []
    assert instance.manifest["objects"] == {}
    assert source.get_count == 0


def test_resumed_run_records_live_status_and_session_history(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    install_fake_parser(monkeypatch)
    source = FakeMRMSSource(gzip.compress(os.urandom(1200), mtime=0))
    instance = collector(tmp_path, source)
    instance.manifest["status"] = "paused"
    instance.manifest["execution_sessions"] = [
        {"started_at": capture.iso_utc(SOURCE_TIME), "mode": "continuous"}
    ]
    instance._save()

    result = instance.run(once=True)

    assert result["status"] == "paused"
    assert result["execution_sessions"][-1]["mode"] == "once"
    assert result["execution_sessions"][-1]["previous_status"] == "paused"
    assert result["execution_sessions"][0]["termination"] == "unrecorded_exit_before_resume"
    assert result["execution_sessions"][-1]["termination"] == "paused"
