from __future__ import annotations

import csv
import hashlib
import importlib.util
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


MODULE_PATH = (
    Path(__file__).resolve().parents[1]
    / "scripts"
    / "research"
    / "recheck_geographic_v2_noaa_sources.py"
)
SPEC = importlib.util.spec_from_file_location("geo_v2_recheck", MODULE_PATH)
assert SPEC and SPEC.loader
recheck = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = recheck
SPEC.loader.exec_module(recheck)


FIXED = datetime(2026, 8, 1, 12, 0, tzinfo=timezone.utc)
LM_RAW = "Thu, 02 Feb 2023 01:00:00 GMT"
LM_ISO = "2023-02-02T01:00:00Z"
STATIONS = [f"K{i:03d}" for i in range(20)]


class Response:
    def __init__(self, status_code: int, headers: dict[str, str]) -> None:
        self.status_code = status_code
        self.headers = headers


class Session:
    def __init__(
        self,
        identities: dict[str, tuple[str, str, int] | Response],
        calls: list[str],
    ) -> None:
        self.identities = identities
        self.calls = calls

    def head(self, url: str, *, timeout: float, allow_redirects: bool) -> Response:
        assert timeout > 0
        assert allow_redirects is False
        self.calls.append(url)
        value = self.identities[url]
        if isinstance(value, Response):
            return value
        etag, modified, length = value
        return Response(
            200,
            {
                "ETag": etag,
                "Last-Modified": modified,
                "Content-Length": str(length),
            },
        )

    def close(self) -> None:
        pass


def factory(
    identities: dict[str, tuple[str, str, int] | Response], calls: list[str]
):
    return lambda: Session(identities, calls)


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def make_policy(tmp_path: Path) -> tuple[Path, str]:
    policy = {
        "name": "test",
        "core_market_training_stations": STATIONS[:12],
        "holdout_stations": STATIONS[12:],
    }
    path = tmp_path / "policy.json"
    path.write_text(json.dumps(policy, indent=2) + "\n", encoding="utf-8")
    return path, recheck.object_sha256(policy)


def row(station: str, policy_sha: str, *, suffix: str = "") -> dict[str, str]:
    grib = (
        "https://noaa-hrrr-bdp-pds.s3.amazonaws.com/"
        f"hrrr.20230202/conus/hrrr.t00z.wrfnatf24.grib2{suffix}"
    )
    values = {
        "source_schema_version": "3",
        "source_record_sha256": "",
        "policy_canonical_sha256": policy_sha,
        "collector_normalized_sha256": "a" * 64,
        "station": station,
        "noaa_grib_url": grib,
        "noaa_idx_url": f"{grib}.idx",
        "noaa_byte_range": "100-199",
        "noaa_grib_last_modified_utc": LM_ISO,
        "noaa_idx_last_modified_utc": LM_ISO,
        "noaa_grib_etag": '"grib"',
        "noaa_idx_etag": '"idx"',
        "noaa_grib_range_etag": '"grib"',
        "noaa_idx_get_etag": '"idx"',
        "noaa_grib_recheck_etag": '"grib"',
        "noaa_idx_recheck_etag": '"idx"',
        "noaa_grib_range_last_modified_utc": LM_ISO,
        "noaa_idx_get_last_modified_utc": LM_ISO,
        "noaa_grib_recheck_last_modified_utc": LM_ISO,
        "noaa_idx_recheck_last_modified_utc": LM_ISO,
        "noaa_grib_object_length": "1000",
        "noaa_idx_object_length": "100",
        "noaa_grib_range_content_length": "100",
        "noaa_grib_content_range": "bytes 100-199/1000",
        "noaa_grib_range_payload_sha256": "b" * 64,
        "noaa_idx_full_payload_sha256": "c" * 64,
        "noaa_grib_sha256": "b" * 64,
        "noaa_idx_sha256": "c" * 64,
        "http_status_grib_head_initial": "200",
        "http_status_idx_head_initial": "200",
        "http_status_grib_range_get": "206",
        "http_status_idx_get": "200",
        "http_status_grib_head_recheck": "200",
        "http_status_idx_head_recheck": "200",
        "http_status_grib": "206",
        "http_status_idx": "200",
        "status": "ok",
        "error": "",
    }
    values["source_record_sha256"] = recheck.object_sha256(
        {key: value for key, value in values.items() if key != "source_record_sha256"}
    )
    return values


def write_csv(path: Path, values: dict[str, str]) -> None:
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(values))
        writer.writeheader()
        writer.writerow(values)


def build_fixture(tmp_path: Path):
    policy_path, policy_sha = make_policy(tmp_path)
    directory = tmp_path / "noaa"
    directory.mkdir()
    hashes = {}
    identities: dict[str, tuple[str, str, int]] = {}
    for number, station in enumerate(STATIONS):
        values = row(station, policy_sha, suffix=f"?bad={number}")
        # Replace the deliberately noncanonical query with a unique path component.
        values = row(station, policy_sha).copy()
        grib = values["noaa_grib_url"].replace(
            ".grib2", f".station{number}.grib2"
        )
        values["noaa_grib_url"] = grib
        values["noaa_idx_url"] = f"{grib}.idx"
        values["source_record_sha256"] = recheck.object_sha256(
            {
                key: value
                for key, value in values.items()
                if key != "source_record_sha256"
            }
        )
        path = directory / f"snapshots_{station.lower()}.csv"
        write_csv(path, values)
        hashes[path.name] = sha(path)
        identities[grib] = ('"grib"', LM_RAW, 1000)
        identities[f"{grib}.idx"] = ('"idx"', LM_RAW, 100)
    manifest = {
        "manifest_schema_version": 3,
        "dataset_complete": True,
        "policy_normalized_sha256": recheck.normalized_file_sha256(policy_path),
        "policy_canonical_sha256": policy_sha,
        "collector_normalized_sha256": "a" * 64,
        "file_hashes_sha256": hashes,
    }
    (directory / "manifest.json").write_text(
        json.dumps(manifest, indent=2) + "\n", encoding="utf-8"
    )
    return directory, policy_path, policy_sha, identities


def invoke(tmp_path: Path, **changes: Any):
    directory, policy, policy_sha, identities = build_fixture(tmp_path)
    calls: list[str] = []
    output = tmp_path / "result" / "recheck.json"
    args = {
        "noaa_directory": directory,
        "policy_path": policy,
        "expected_policy_sha256": sha(policy),
        "output_manifest": output,
        "session_factory": factory(identities, calls),
        "clock": lambda: FIXED,
    }
    args.update(changes)
    result = recheck.run_recheck(**args)
    return result, output, directory, policy, identities, calls


def test_success_rechecks_every_unique_source_and_writes_atomic_manifest(
    tmp_path: Path,
) -> None:
    result, output, _, policy, _, calls = invoke(tmp_path)

    assert result["complete"] is True
    assert result["snapshot_count"] == 20
    assert result["unique_source_url_count"] == 40
    assert result["checked_source_count"] == 40
    assert len(calls) == 40
    assert {item["status"] for item in result["sources"]} == {"match"}
    assert result["policy"]["raw_sha256"] == sha(policy)
    assert json.loads(output.read_text(encoding="utf-8")) == result
    assert not list(output.parent.glob(f".{output.name}.*.tmp"))


def test_source_mutation_fails_closed(tmp_path: Path) -> None:
    directory, policy, policy_sha, identities = build_fixture(tmp_path)
    target = next(url for url in identities if not url.endswith(".idx"))
    identities[target] = ('"changed"', LM_RAW, 1000)
    result = recheck.run_recheck(
        noaa_directory=directory,
        policy_path=policy,
        expected_policy_sha256=sha(policy),
        output_manifest=tmp_path / "out.json",
        session_factory=factory(identities, []),
        clock=lambda: FIXED,
    )

    assert result["complete"] is False
    failed = next(item for item in result["sources"] if item["url"] == target)
    assert failed["status"] == "error"
    assert "ETag" in failed["errors"][0]["message"]


def test_conflicting_original_identity_fails_but_heads_unique_url_once(
    tmp_path: Path,
) -> None:
    directory, policy, policy_sha, identities = build_fixture(tmp_path)
    path = directory / f"snapshots_{STATIONS[1].lower()}.csv"
    with path.open("r", encoding="utf-8", newline="") as handle:
        values = next(csv.DictReader(handle))
    first_path = directory / f"snapshots_{STATIONS[0].lower()}.csv"
    with first_path.open("r", encoding="utf-8", newline="") as handle:
        first = next(csv.DictReader(handle))
    old_url = values["noaa_grib_url"]
    values["noaa_grib_url"] = first["noaa_grib_url"]
    values["noaa_idx_url"] = first["noaa_idx_url"]
    values["noaa_grib_etag"] = '"other"'
    values["noaa_grib_range_etag"] = '"other"'
    values["noaa_grib_recheck_etag"] = '"other"'
    values["source_record_sha256"] = recheck.object_sha256(
        {key: value for key, value in values.items() if key != "source_record_sha256"}
    )
    write_csv(path, values)
    manifest_path = directory / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["file_hashes_sha256"][path.name] = sha(path)
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    identities.pop(old_url)
    identities.pop(f"{old_url}.idx")
    calls: list[str] = []

    result = recheck.run_recheck(
        noaa_directory=directory,
        policy_path=policy,
        expected_policy_sha256=sha(policy),
        output_manifest=tmp_path / "out.json",
        session_factory=factory(identities, calls),
        clock=lambda: FIXED,
    )

    assert result["complete"] is False
    assert result["conflicts"]
    assert calls.count(first["noaa_grib_url"]) == 1


def test_malformed_lineage_fails_closed(tmp_path: Path) -> None:
    directory, policy, policy_sha, identities = build_fixture(tmp_path)
    path = directory / f"snapshots_{STATIONS[0].lower()}.csv"
    with path.open("r", encoding="utf-8", newline="") as handle:
        values = next(csv.DictReader(handle))
    values["noaa_grib_range_payload_sha256"] = "bad"
    values["source_record_sha256"] = recheck.object_sha256(
        {key: value for key, value in values.items() if key != "source_record_sha256"}
    )
    write_csv(path, values)
    manifest_path = directory / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["file_hashes_sha256"][path.name] = sha(path)
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")

    result = recheck.run_recheck(
        noaa_directory=directory,
        policy_path=policy,
        expected_policy_sha256=sha(policy),
        output_manifest=tmp_path / "out.json",
        session_factory=factory(identities, []),
        clock=lambda: FIXED,
    )

    assert result["complete"] is False
    assert any(
        item["code"] == "malformed_snapshot_row" for item in result["errors"]
    )


def test_missing_snapshot_fails_closed_and_still_writes_manifest(
    tmp_path: Path,
) -> None:
    directory, policy, policy_sha, identities = build_fixture(tmp_path)
    missing = directory / f"snapshots_{STATIONS[-1].lower()}.csv"
    missing.unlink()
    output = tmp_path / "out.json"

    result = recheck.run_recheck(
        noaa_directory=directory,
        policy_path=policy,
        expected_policy_sha256=sha(policy),
        output_manifest=output,
        session_factory=factory(identities, []),
        clock=lambda: FIXED,
    )

    assert result["complete"] is False
    assert output.is_file()
    assert any(item["code"] == "snapshot_file_set_mismatch" for item in result["errors"])
    assert any(item["code"] == "collector_file_hash_error" for item in result["errors"])


def test_cli_returns_nonzero_for_wrong_expected_policy_sha(
    tmp_path: Path, monkeypatch: Any
) -> None:
    directory, policy, _, _ = build_fixture(tmp_path)
    output = tmp_path / "out.json"
    monkeypatch.setattr(
        recheck.requests,
        "Session",
        lambda: (_ for _ in ()).throw(AssertionError("network was accessed")),
    )

    code = recheck.main(
        [
            "--noaa-directory",
            str(directory),
            "--policy",
            str(policy),
            "--expected-policy-sha256",
            "f" * 64,
            "--output-manifest",
            str(output),
        ]
    )

    assert code == 2
    assert json.loads(output.read_text(encoding="utf-8"))["complete"] is False
