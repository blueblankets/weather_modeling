from __future__ import annotations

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
    / "recheck_nbm_feature_sources.py"
)
SPEC = importlib.util.spec_from_file_location(
    "recheck_nbm_feature_sources", MODULE_PATH
)
assert SPEC and SPEC.loader
recheck = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = recheck
SPEC.loader.exec_module(recheck)


CONFIG_SHA = "a" * 64
IDX_SHA = "b" * 64
PAYLOAD_SHA = "c" * 64
FIXED_TIME = datetime(2026, 7, 26, 12, 0, tzinfo=timezone.utc)
LM_RAW = "Thu, 02 Feb 2023 01:00:00 GMT"
LM_ISO = "2023-02-02T01:00:00Z"
NBM_GRIB = (
    "https://noaa-nbm-grib2-pds.s3.amazonaws.com/"
    "blend.20230202/00/core/blend.t00z.core.f024.co.grib2"
)
HRRR_GRIB = (
    "https://noaa-hrrr-bdp-pds.s3.amazonaws.com/"
    "hrrr.20230202/conus/hrrr.t00z.wrfnatf24.grib2"
)


class Response:
    def __init__(
        self,
        status_code: int = 200,
        *,
        headers: dict[str, str] | None = None,
    ) -> None:
        self.status_code = status_code
        self.headers = headers or {}


class MockSession:
    def __init__(
        self,
        identities: dict[str, tuple[str, str, int] | Response],
        calls: list[tuple[str, float, bool]],
    ) -> None:
        self.identities = identities
        self.calls = calls
        self.closed = False

    def head(
        self, url: str, *, timeout: float, allow_redirects: bool
    ) -> Response:
        self.calls.append((url, timeout, allow_redirects))
        value = self.identities[url]
        if isinstance(value, Response):
            return value
        etag, modified, length = value
        return Response(
            headers={
                "ETag": etag,
                "Last-Modified": modified,
                "Content-Length": str(length),
            }
        )

    def close(self) -> None:
        self.closed = True


def row(
    grib_url: str,
    *,
    config_field: str,
    config_sha: str = CONFIG_SHA,
    grib_etag: str = '"grib-etag"',
    status: str = "ok",
) -> dict[str, Any]:
    return {
        "status": status,
        config_field: config_sha,
        "noaa_idx_url": f"{grib_url}.idx",
        "noaa_grib_url": grib_url,
        "noaa_idx_etag": '"idx-etag"',
        "noaa_grib_etag": grib_etag,
        "noaa_idx_last_modified_utc": LM_ISO,
        "noaa_grib_last_modified_utc": LM_ISO,
        "noaa_idx_content_length": 100,
        "noaa_grib_content_length": 1000,
        "raw_index_sha256": IDX_SHA,
        "raw_payload_sha256": PAYLOAD_SHA,
    }


def write_jsonl(path: Path, rows: list[dict[str, Any]]) -> None:
    path.write_text(
        "".join(json.dumps(item, sort_keys=True) + "\n" for item in rows),
        encoding="utf-8",
    )


def factory_for(
    identities: dict[str, tuple[str, str, int] | Response],
    calls: list[tuple[str, float, bool]],
):
    return lambda: MockSession(identities, calls)


def matching_identities(*grib_urls: str):
    identities: dict[str, tuple[str, str, int]] = {}
    for grib_url in grib_urls:
        identities[grib_url] = ('"grib-etag"', LM_RAW, 1000)
        identities[f"{grib_url}.idx"] = ('"idx-etag"', LM_RAW, 100)
    return identities


def test_complete_manifest_rechecks_each_unique_url_once(tmp_path: Path) -> None:
    nbm = tmp_path / "nbm.jsonl"
    comparators = tmp_path / "comparators.jsonl"
    output = tmp_path / "manifest.json"
    write_jsonl(
        nbm,
        [
            row(NBM_GRIB, config_field="experiment_config_sha256"),
            row(NBM_GRIB, config_field="experiment_config_sha256"),
        ],
    )
    write_jsonl(
        comparators, [row(HRRR_GRIB, config_field="config_sha256")]
    )
    calls: list[tuple[str, float, bool]] = []

    manifest = recheck.run_recheck(
        nbm_jsonl=nbm,
        comparator_jsonl=comparators,
        output_manifest=output,
        expected_config_sha256=CONFIG_SHA,
        workers=3,
        timeout=7,
        session_factory=factory_for(
            matching_identities(NBM_GRIB, HRRR_GRIB), calls
        ),
        clock=lambda: FIXED_TIME,
    )

    assert manifest["complete"] is True
    assert manifest["source_pair_count"] == 2
    assert manifest["unique_source_url_count"] == 4
    assert manifest["checked_source_count"] == 4
    assert len(calls) == 4
    assert all(timeout == 7 and redirects is False for _, timeout, redirects in calls)
    assert {source["status"] for source in manifest["sources"]} == {"match"}
    assert all(source["original"]["lineage_sha256"] for source in manifest["sources"])
    assert json.loads(output.read_text(encoding="utf-8")) == manifest
    assert not list(tmp_path.glob(f".{output.name}.*.tmp"))
    assert manifest["inputs"][0]["sha256"] == recheck.sha256_file(nbm)


def test_non_ok_rows_are_not_enumerated(tmp_path: Path) -> None:
    nbm = tmp_path / "nbm.jsonl"
    comparators = tmp_path / "comparators.jsonl"
    output = tmp_path / "manifest.json"
    write_jsonl(
        nbm,
        [
            row(
                NBM_GRIB,
                config_field="experiment_config_sha256",
                status="excluded",
            ),
            row(HRRR_GRIB, config_field="experiment_config_sha256"),
        ],
    )
    write_jsonl(comparators, [])

    manifest = recheck.run_recheck(
        nbm_jsonl=nbm,
        comparator_jsonl=comparators,
        output_manifest=output,
        expected_config_sha256=CONFIG_SHA,
        session_factory=factory_for(matching_identities(HRRR_GRIB), []),
        clock=lambda: FIXED_TIME,
    )

    assert manifest["complete"] is True
    assert manifest["source_pair_count"] == 1
    assert manifest["inputs"][0]["row_count"] == 2
    assert manifest["inputs"][0]["ok_row_count"] == 1


def test_changed_etag_fails_closed_and_is_preserved(tmp_path: Path) -> None:
    nbm = tmp_path / "nbm.jsonl"
    comparators = tmp_path / "comparators.jsonl"
    output = tmp_path / "manifest.json"
    write_jsonl(nbm, [row(NBM_GRIB, config_field="experiment_config_sha256")])
    write_jsonl(comparators, [])
    identities = matching_identities(NBM_GRIB)
    identities[NBM_GRIB] = ('"changed"', LM_RAW, 1000)

    manifest = recheck.run_recheck(
        nbm_jsonl=nbm,
        comparator_jsonl=comparators,
        output_manifest=output,
        expected_config_sha256=CONFIG_SHA,
        session_factory=factory_for(identities, []),
        clock=lambda: FIXED_TIME,
    )

    assert manifest["complete"] is False
    failed = next(source for source in manifest["sources"] if source["url"] == NBM_GRIB)
    assert failed["rechecked"]["etag"] == '"changed"'
    assert "ETag" in failed["errors"][0]["message"]
    assert any(error["url"] == NBM_GRIB for error in manifest["errors"])


def test_http_error_and_missing_headers_fail_closed(tmp_path: Path) -> None:
    nbm = tmp_path / "nbm.jsonl"
    comparators = tmp_path / "comparators.jsonl"
    output = tmp_path / "manifest.json"
    write_jsonl(nbm, [row(NBM_GRIB, config_field="experiment_config_sha256")])
    write_jsonl(comparators, [])
    identities: dict[str, tuple[str, str, int] | Response] = {
        NBM_GRIB: Response(404),
        f"{NBM_GRIB}.idx": Response(200, headers={"ETag": '"idx-etag"'}),
    }

    manifest = recheck.run_recheck(
        nbm_jsonl=nbm,
        comparator_jsonl=comparators,
        output_manifest=output,
        expected_config_sha256=CONFIG_SHA,
        session_factory=factory_for(identities, []),
        clock=lambda: FIXED_TIME,
    )

    assert manifest["complete"] is False
    assert len(manifest["errors"]) == 2
    assert {source["status"] for source in manifest["sources"]} == {"error"}


def test_duplicate_conflicting_source_identity_is_headed_but_fails(
    tmp_path: Path,
) -> None:
    nbm = tmp_path / "nbm.jsonl"
    comparators = tmp_path / "comparators.jsonl"
    output = tmp_path / "manifest.json"
    write_jsonl(
        nbm,
        [
            row(NBM_GRIB, config_field="experiment_config_sha256"),
            row(
                NBM_GRIB,
                config_field="experiment_config_sha256",
                grib_etag='"other"',
            ),
        ],
    )
    write_jsonl(comparators, [])
    calls: list[tuple[str, float, bool]] = []

    manifest = recheck.run_recheck(
        nbm_jsonl=nbm,
        comparator_jsonl=comparators,
        output_manifest=output,
        expected_config_sha256=CONFIG_SHA,
        session_factory=factory_for(matching_identities(NBM_GRIB), calls),
        clock=lambda: FIXED_TIME,
    )

    assert manifest["complete"] is False
    assert len(manifest["conflicted_sources"]) == 1
    assert manifest["conflicted_sources"][0]["url"] == NBM_GRIB
    assert len(manifest["conflicted_sources"][0]["original_identities"]) == 2
    assert NBM_GRIB in {call[0] for call in calls}
    assert f"{NBM_GRIB}.idx" in {call[0] for call in calls}


def test_malformed_json_and_bad_lineage_are_recorded(tmp_path: Path) -> None:
    nbm = tmp_path / "nbm.jsonl"
    comparators = tmp_path / "comparators.jsonl"
    output = tmp_path / "manifest.json"
    bad = row(NBM_GRIB, config_field="experiment_config_sha256")
    bad["raw_payload_sha256"] = "not-a-sha"
    nbm.write_text("{bad json}\n" + json.dumps(bad) + "\n", encoding="utf-8")
    write_jsonl(comparators, [])

    manifest = recheck.run_recheck(
        nbm_jsonl=nbm,
        comparator_jsonl=comparators,
        output_manifest=output,
        expected_config_sha256=CONFIG_SHA,
        session_factory=factory_for({}, []),
        clock=lambda: FIXED_TIME,
    )

    assert manifest["complete"] is False
    assert [error["code"] for error in manifest["errors"]].count(
        "malformed_ok_row"
    ) == 2
    assert any(
        error["code"] == "no_valid_source_identities"
        for error in manifest["errors"]
    )
    assert json.loads(output.read_text(encoding="utf-8"))["complete"] is False


def test_wrong_config_sha_and_noncanonical_url_are_rejected(tmp_path: Path) -> None:
    nbm = tmp_path / "nbm.jsonl"
    comparators = tmp_path / "comparators.jsonl"
    output = tmp_path / "manifest.json"
    wrong_config = row(
        NBM_GRIB,
        config_field="experiment_config_sha256",
        config_sha="d" * 64,
    )
    bad_url = row(HRRR_GRIB, config_field="experiment_config_sha256")
    bad_url["noaa_grib_url"] = "http://noaa-hrrr-bdp-pds.s3.amazonaws.com/file"
    bad_url["noaa_idx_url"] = f"{bad_url['noaa_grib_url']}.idx"
    write_jsonl(nbm, [wrong_config, bad_url])
    write_jsonl(comparators, [])

    manifest = recheck.run_recheck(
        nbm_jsonl=nbm,
        comparator_jsonl=comparators,
        output_manifest=output,
        expected_config_sha256=CONFIG_SHA,
        session_factory=factory_for({}, []),
        clock=lambda: FIXED_TIME,
    )

    assert manifest["complete"] is False
    assert len(
        [error for error in manifest["errors"] if error["code"] == "malformed_ok_row"]
    ) == 2


def test_missing_input_still_writes_incomplete_manifest(tmp_path: Path) -> None:
    nbm = tmp_path / "missing.jsonl"
    comparators = tmp_path / "comparators.jsonl"
    output = tmp_path / "nested" / "manifest.json"
    write_jsonl(comparators, [])

    manifest = recheck.run_recheck(
        nbm_jsonl=nbm,
        comparator_jsonl=comparators,
        output_manifest=output,
        expected_config_sha256=CONFIG_SHA,
        session_factory=factory_for({}, []),
        clock=lambda: FIXED_TIME,
    )

    assert manifest["complete"] is False
    assert output.exists()
    assert any(error["code"] == "input_read_error" for error in manifest["errors"])


def test_main_returns_nonzero_for_incomplete_manifest(
    tmp_path: Path, monkeypatch
) -> None:
    nbm = tmp_path / "nbm.jsonl"
    comparators = tmp_path / "comparators.jsonl"
    output = tmp_path / "manifest.json"
    write_jsonl(nbm, [])
    write_jsonl(comparators, [])
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "recheck",
            "--nbm-jsonl",
            str(nbm),
            "--comparator-jsonl",
            str(comparators),
            "--output-manifest",
            str(output),
            "--expected-config-sha256",
            CONFIG_SHA,
        ],
    )

    assert recheck.main() == 2
    assert json.loads(output.read_text(encoding="utf-8"))["complete"] is False

