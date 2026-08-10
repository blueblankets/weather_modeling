from __future__ import annotations

import hashlib
import importlib.util
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parent.parent
MODULE_PATH = ROOT / "scripts/research/collect_acis_geographic_v2.py"
POLICY_PATH = ROOT / "configs/geographic_rich_native_transfer_v2.json"


def load_module():
    name = "collect_acis_geographic_v2_under_test"
    spec = importlib.util.spec_from_file_location(name, MODULE_PATH)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


acis = load_module()


class FakeResponse:
    def __init__(
        self,
        content: bytes,
        status_code: int = 200,
        headers: dict[str, str] | None = None,
    ):
        self.content = content
        self.status_code = status_code
        self.headers = headers or {
            "Content-Type": "application/json",
            "X-Test-Request": "fixture",
        }


class FakeSession:
    def __init__(self, responses: list[FakeResponse | Exception]):
        self.responses = list(responses)
        self.calls: list[dict] = []

    def post(self, url, *, data, headers, timeout):
        self.calls.append(
            {"url": url, "data": data, "headers": headers, "timeout": timeout}
        )
        response = self.responses.pop(0)
        if isinstance(response, Exception):
            raise response
        return response


def fixed_clock():
    return datetime(2026, 7, 28, 12, 34, 56, tzinfo=timezone.utc)


def surface():
    return acis.load_surface(POLICY_PATH)


def response_bytes(
    station,
    *,
    dates=None,
    values=None,
    meta_sid=None,
    ll=None,
    name=None,
):
    locked = surface()
    dates = list(dates or locked.dates)
    values = list(values or [70] * len(dates))
    body = {
        "meta": {
            "name": name or f"{station.code} fixture airport",
            "sids": [meta_sid or f"{station.code} 5", "USW00000000 6"],
            "ll": ll or [station.longitude, station.latitude],
        },
        "data": [[day, value] for day, value in zip(dates, values, strict=True)],
    }
    return json.dumps(body, separators=(",", ":")).encode()


def test_locked_surface_is_exactly_20_by_303():
    locked = surface()
    assert len(locked.stations) == 20
    assert len(locked.dates) == 303
    assert locked.dates[0] == "2025-09-01"
    assert locked.dates[-1] == "2026-06-30"
    assert len(locked.stations) * len(locked.dates) == 6060
    assert {item.code for item in locked.stations} == {
        "KATL",
        "KAUS",
        "KBOS",
        "KDCA",
        "KDEN",
        "KDFW",
        "KHOU",
        "KLAS",
        "KLAX",
        "KMDW",
        "KMIA",
        "KMSP",
        "KMSY",
        "KNYC",
        "KOKC",
        "KPHL",
        "KPHX",
        "KSAT",
        "KSEA",
        "KSFO",
    }


def test_request_body_is_exact_canonical_stndata_payload():
    locked = surface()
    station = locked.stations[0]
    payload = acis.request_payload(station, locked)
    body = acis.canonical_json_bytes(payload)

    assert json.loads(body) == {
        "sid": f"{station.code} icao",
        "sdate": "2025-09-01",
        "edate": "2026-06-30",
        "elems": [{"name": "maxt", "interval": "dly"}],
        "output": "json",
    }
    assert body == (
        b'{"edate":"2026-06-30","elems":[{"interval":"dly","name":"maxt"}],'
        b'"output":"json","sdate":"2025-09-01","sid":"' + station.code.encode()
        + b' icao"}'
    )


def test_parse_rejects_station_substitution():
    locked = surface()
    station = locked.stations[0]
    raw = response_bytes(station, meta_sid="KBAD 5")

    with pytest.raises(acis.CollectionError, match="station substitution"):
        acis.parse_response(raw, station, locked.dates)


def test_parse_rejects_matching_code_with_non_icao_identifier_type():
    locked = surface()
    station = locked.stations[0]
    raw = response_bytes(station, meta_sid=f"{station.code} 3")

    with pytest.raises(acis.CollectionError, match="type 5 absent"):
        acis.parse_response(raw, station, locked.dates)


def test_parse_rejects_coordinate_substitution_even_with_matching_sid():
    locked = surface()
    station = locked.stations[0]
    raw = response_bytes(
        station, ll=[station.longitude + 2, station.latitude + 2]
    )

    with pytest.raises(acis.CollectionError, match="coordinates"):
        acis.parse_response(raw, station, locked.dates)


def test_parse_rejects_missing_date():
    locked = surface()
    station = locked.stations[0]
    raw = response_bytes(station, dates=locked.dates[:-1])

    with pytest.raises(acis.CollectionError, match="missing=1"):
        acis.parse_response(raw, station, locked.dates)


@pytest.mark.parametrize("bad_value", ["M", "", None, "nan", float("inf")])
def test_parse_rejects_nonnumeric_daily_max(bad_value):
    locked = surface()
    station = locked.stations[0]
    values = [70] * len(locked.dates)
    values[17] = bad_value
    raw = response_bytes(station, values=values)

    with pytest.raises(acis.CollectionError, match="nonnumeric=1"):
        acis.parse_response(raw, station, locked.dates)


def test_parse_rejects_duplicate_date():
    locked = surface()
    station = locked.stations[0]
    dates = list(locked.dates)
    dates[-1] = dates[-2]
    raw = response_bytes(station, dates=dates)

    with pytest.raises(acis.CollectionError, match="duplicates=1"):
        acis.parse_response(raw, station, locked.dates)


def test_fetch_preserves_raw_request_headers_and_hash(tmp_path):
    locked = surface()
    station = locked.stations[0]
    raw = response_bytes(station)
    session = FakeSession(
        [FakeResponse(raw, headers={"ETag": '"fixture"', "X-Raw": "kept"})]
    )
    evidence_path = tmp_path / "evidence.jsonl"

    parsed, record, _ = acis.fetch_station(
        session=session,
        output_dir=tmp_path,
        evidence_path=evidence_path,
        station=station,
        surface=locked,
        collector_sha256="c" * 64,
        timeout=19,
        attempts=1,
        clock=fixed_clock,
        sleeper=lambda _: None,
    )

    assert parsed is not None
    assert record is not None
    digest = hashlib.sha256(raw).hexdigest()
    raw_path = tmp_path / "raw" / "sha256" / digest[:2] / f"{digest}.json"
    assert raw_path.read_bytes() == raw
    assert record["raw_sha256"] == digest
    assert record["raw_length"] == len(raw)
    assert record["response_headers"] == {"ETag": '"fixture"', "X-Raw": "kept"}
    assert record["request_body_utf8"].encode() == session.calls[0]["data"]
    assert record["request_payload"]["sid"] == f"{station.code} icao"
    assert record["retrieved_at_utc"] == "2026-07-28T12:34:56+00:00"
    [evidence] = acis.read_evidence(evidence_path)
    assert evidence["raw_sha256"] == digest


def test_fetch_retries_error_and_preserves_both_attempts(tmp_path):
    locked = surface()
    station = locked.stations[0]
    bad = b'{"not":"the expected schema"}'
    good = response_bytes(station)
    session = FakeSession([FakeResponse(bad), FakeResponse(good)])
    sleeps = []
    evidence_path = tmp_path / "evidence.jsonl"

    parsed, record, _ = acis.fetch_station(
        session=session,
        output_dir=tmp_path,
        evidence_path=evidence_path,
        station=station,
        surface=locked,
        collector_sha256="c" * 64,
        timeout=60,
        attempts=2,
        clock=fixed_clock,
        sleeper=sleeps.append,
    )

    assert parsed is not None and record is not None
    records = acis.read_evidence(evidence_path)
    assert [item["validation_status"] for item in records] == ["error", "valid"]
    assert records[0]["raw_sha256"] == hashlib.sha256(bad).hexdigest()
    assert sleeps == [1.0]


def write_valid_evidence(tmp_path, station, locked, collector_hash):
    raw = response_bytes(station)
    parsed = acis.parse_response(raw, station, locked.dates)
    digest, raw_path = acis.preserve_raw(tmp_path, raw)
    payload = acis.request_payload(station, locked)
    request_body = acis.canonical_json_bytes(payload)
    record = {
        "schema_version": 1,
        "record_type": "acis_response",
        "validation_status": "valid",
        "station": station.code,
        "policy_normalized_sha256": locked.policy_sha256,
        "station_catalog_normalized_sha256": locked.catalog_sha256,
        "collector_normalized_sha256": collector_hash,
        "source_url": acis.ACIS_URL,
        "request_payload": payload,
        "request_body_utf8": request_body.decode(),
        "request_body_sha256": hashlib.sha256(request_body).hexdigest(),
        "retrieved_at_utc": "2026-07-28T00:00:00+00:00",
        "http_status": 200,
        "response_headers": {"ETag": '"fixture"'},
        "raw_sha256": digest,
        "raw_length": len(raw),
        "raw_path": raw_path.relative_to(tmp_path).as_posix(),
        "acis_meta": parsed.meta,
        "rows_sha256": hashlib.sha256(
            acis.canonical_json_bytes(parsed.rows)
        ).hexdigest(),
        "row_count": len(parsed.rows),
        "duplicate_count": 0,
        "missing_count": 0,
        "nonnumeric_count": 0,
    }
    acis.append_evidence(tmp_path / "acis_geographic_v2_evidence.jsonl", record)
    return record


def test_resume_requires_current_collector_lineage(tmp_path):
    locked = surface()
    station = locked.stations[0]
    write_valid_evidence(tmp_path, station, locked, "a" * 64)
    evidence = acis.read_evidence(
        tmp_path / "acis_geographic_v2_evidence.jsonl"
    )

    assert (
        acis.resume_records(tmp_path, evidence, locked, "b" * 64) == {}
    )
    resumed = acis.resume_records(tmp_path, evidence, locked, "a" * 64)
    assert set(resumed) == {station.code}


def test_resume_revalidates_raw_hash(tmp_path):
    locked = surface()
    station = locked.stations[0]
    record = write_valid_evidence(tmp_path, station, locked, "a" * 64)
    raw_path = tmp_path / record["raw_path"]
    raw_path.write_bytes(b"tampered")
    evidence = acis.read_evidence(
        tmp_path / "acis_geographic_v2_evidence.jsonl"
    )

    with pytest.raises(acis.CollectionError, match="raw evidence mismatch"):
        acis.resume_records(tmp_path, evidence, locked, "a" * 64)


def test_conflicting_valid_resume_fails_closed(tmp_path):
    locked = surface()
    station = locked.stations[0]
    write_valid_evidence(tmp_path, station, locked, "a" * 64)
    raw = response_bytes(station, values=[71] * len(locked.dates))
    parsed = acis.parse_response(raw, station, locked.dates)
    digest, raw_path = acis.preserve_raw(tmp_path, raw)
    payload = acis.request_payload(station, locked)
    body = acis.canonical_json_bytes(payload)
    second = {
        "schema_version": 1,
        "record_type": "acis_response",
        "validation_status": "valid",
        "station": station.code,
        "policy_normalized_sha256": locked.policy_sha256,
        "station_catalog_normalized_sha256": locked.catalog_sha256,
        "collector_normalized_sha256": "a" * 64,
        "source_url": acis.ACIS_URL,
        "request_payload": payload,
        "request_body_utf8": body.decode(),
        "request_body_sha256": hashlib.sha256(body).hexdigest(),
        "retrieved_at_utc": "2026-07-28T01:00:00+00:00",
        "http_status": 200,
        "response_headers": {},
        "raw_sha256": digest,
        "raw_length": len(raw),
        "raw_path": raw_path.relative_to(tmp_path).as_posix(),
        "acis_meta": parsed.meta,
        "rows_sha256": hashlib.sha256(
            acis.canonical_json_bytes(parsed.rows)
        ).hexdigest(),
        "row_count": len(parsed.rows),
        "duplicate_count": 0,
        "missing_count": 0,
        "nonnumeric_count": 0,
    }
    evidence_path = tmp_path / "acis_geographic_v2_evidence.jsonl"
    acis.append_evidence(evidence_path, second)

    with pytest.raises(acis.CollectionError, match="conflicting valid"):
        acis.resume_records(
            tmp_path,
            acis.read_evidence(evidence_path),
            locked,
            "a" * 64,
        )


def test_complete_manifest_and_deterministic_csvs(tmp_path):
    locked = surface()
    collector_hash = acis.normalized_file_sha256(MODULE_PATH)
    for station in locked.stations:
        write_valid_evidence(tmp_path, station, locked, collector_hash)
    no_network = FakeSession([])

    manifest = acis.run_collection(
        policy_path=POLICY_PATH,
        output_dir=tmp_path,
        session=no_network,
        attempts=1,
        clock=fixed_clock,
        sleeper=lambda _: None,
        collector_path=MODULE_PATH,
    )

    assert no_network.calls == []
    assert manifest["complete"] is True
    assert manifest["expected_station_count"] == 20
    assert manifest["valid_station_count"] == 20
    assert manifest["expected_dates_per_station"] == 303
    assert manifest["expected_station_days"] == 6060
    assert manifest["valid_station_days"] == 6060
    assert manifest["duplicate_count"] == 0
    assert manifest["missing_count"] == 0
    assert manifest["nonnumeric_count"] == 0
    assert manifest["unresolved_stations"] == []
    assert set(manifest["stations"]) == {item.code for item in locked.stations}
    assert all(item["resumed"] for item in manifest["stations"].values())
    for code, file_info in manifest["csv_files"].items():
        path = tmp_path / file_info["path"]
        content = path.read_bytes()
        assert hashlib.sha256(content).hexdigest() == file_info["sha256"]
        assert content.startswith(b"station,date,maxt\n")
        assert len(content.splitlines()) == 304
        assert code.encode() in content
    written = json.loads((tmp_path / "manifest.json").read_text())
    assert written == manifest


def test_incomplete_run_writes_manifest_and_remains_noncomplete(tmp_path):
    session = FakeSession([FakeResponse(b"not-json") for _ in range(20)])

    manifest = acis.run_collection(
        policy_path=POLICY_PATH,
        output_dir=tmp_path,
        session=session,
        attempts=1,
        clock=fixed_clock,
        sleeper=lambda _: None,
        collector_path=MODULE_PATH,
    )

    assert manifest["complete"] is False
    assert manifest["valid_station_count"] == 0
    assert manifest["valid_station_days"] == 0
    assert manifest["missing_count"] == 6060
    assert manifest["unresolved_stations"] == sorted(
        item.code for item in surface().stations
    )
    assert manifest["current_lineage_error_attempts"] == 20
