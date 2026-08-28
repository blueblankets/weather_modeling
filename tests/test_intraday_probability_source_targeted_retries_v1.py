import importlib.util
import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
RUNNER_PATH = (
    ROOT
    / "scripts/research/run_intraday_probability_source_targeted_retries_v1.py"
)
SPEC = importlib.util.spec_from_file_location("targeted_retry_runner", RUNNER_PATH)
runner = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(runner)
REMEDIATION = (
    ROOT
    / "reports/research/intraday_probability_forecast_adapter_v6/"
    "source_remediation_v1"
)


def test_reviewed_jobs_are_exact_and_hrrr_probes_deduplicate():
    jobs = runner.load_jobs(REMEDIATION, sorted(runner.FAMILY_SPECS))
    assert len(jobs) == 18 + 37 + 767 + 766
    source_url = runner.load_source_url_builder()
    hrrr = [job for job in jobs if job["family"].startswith("hrrr_")]
    keys = {runner.probe_key(source_url(job["family"], job)) for job in hrrr}
    assert len(keys) == 767
    assert len(hrrr) - len(keys) == 766


def make_package(tmp_path, jobs_by_family):
    root = tmp_path / "remediation"
    root.mkdir()
    hashes = {}
    for family, jobs in jobs_by_family.items():
        name = f"retry_manifest_{family}.json"
        path = root / name
        path.write_bytes(
            runner.canonical(
                {
                    "family": family,
                    "job_count": len(jobs),
                    "jobs": jobs,
                    "resume_contract": "test",
                }
            )
        )
        hashes[name] = runner.sha_file(path)
    (root / "build_manifest.json").write_bytes(
        runner.canonical({"files": hashes})
    )
    return root


def job(family, cycle):
    return {
        "family": family,
        "cycle_utc": cycle,
        "final_status": "source_not_listed",
        "missing_reason": "test",
        "lineage": {},
    }


def test_unavailable_shared_probe_is_called_once_and_collectors_are_not_called(
    tmp_path, monkeypatch
):
    cycle = "2020-01-01T00:00:00Z"
    jobs = {
        "hrrr_temp_v1": [job("hrrr_temp_v1", cycle)],
        "hrrr_supp_v1": [job("hrrr_supp_v1", cycle)],
    }
    package = make_package(tmp_path, jobs)
    calls = []

    monkeypatch.setattr(
        runner,
        "load_source_url_builder",
        lambda: (
            lambda family, row: (
                "https://example.test/shared/.zmetadata",
                "GET",
                {"Range": "bytes=0-10"},
            )
        ),
    )

    def fake_probe(key):
        calls.append(key)
        return {
            "response_status": 404,
            "available": False,
            "bytes_read": 0,
            "payload_sha256": "",
        }

    monkeypatch.setattr(runner, "probe_source", fake_probe)
    monkeypatch.setattr(
        runner,
        "load_family_runtime",
        lambda *args: (_ for _ in ()).throw(AssertionError("collector invoked")),
    )
    output = tmp_path / "output"
    summary = runner.run(
        package,
        output,
        list(jobs),
        probe_workers=2,
        collect_workers=1,
        validate_package=False,
    )

    assert len(calls) == 1
    assert summary["complete"] is True
    assert summary["remaining_non_ok_count"] == 2
    rows = [json.loads(line) for line in (output / "retry_attempts.jsonl").read_text().splitlines()]
    assert {row["outcome"] for row in rows} == {"source_still_unavailable"}


def test_available_probe_collects_only_listed_job_and_resume_skips_it(
    tmp_path, monkeypatch
):
    cycle = "2020-01-01T00:00:00Z"
    family = "gfs_gdex_v1"
    package = make_package(tmp_path, {family: [job(family, cycle)]})
    collected = []
    monkeypatch.setattr(
        runner,
        "load_source_url_builder",
        lambda: lambda family, row: ("https://example.test/file", "HEAD", {}),
    )
    monkeypatch.setattr(
        runner,
        "probe_source",
        lambda key: {
            "response_status": 200,
            "available": True,
            "bytes_read": 0,
            "payload_sha256": "",
        },
    )
    monkeypatch.setattr(runner, "load_family_runtime", lambda *args: {})

    def fake_collect(family, selected_job, runtime, output):
        collected.append((family, selected_job["cycle_utc"]))
        return {"status": "ok", "model_cycle_utc": selected_job["cycle_utc"]}

    monkeypatch.setattr(runner, "collect_job", fake_collect)
    output = tmp_path / "output"
    first = runner.run(
        package,
        output,
        [family],
        probe_workers=1,
        collect_workers=1,
        validate_package=False,
    )
    second = runner.run(
        package,
        output,
        [family],
        probe_workers=1,
        collect_workers=1,
        validate_package=False,
    )

    assert collected == [(family, cycle)]
    assert first["successful_retry_count"] == 1
    assert second["successful_retry_count"] == 1


def test_hrrr_grib_fallback_collects_when_reviewed_zarr_probe_is_404(
    tmp_path, monkeypatch
):
    cycle = "2020-01-01T00:00:00Z"
    family = "hrrr_temp_v1"
    package = make_package(tmp_path, {family: [job(family, cycle)]})
    monkeypatch.setattr(
        runner,
        "load_source_url_builder",
        lambda: lambda family, row: (
            "https://example.test/missing-zarr/.zmetadata",
            "GET",
            {"Range": "bytes=0-10"},
        ),
    )
    monkeypatch.setattr(
        runner,
        "probe_source",
        lambda key: {
            "response_status": 404,
            "available": False,
            "bytes_read": 0,
            "payload_sha256": "",
        },
    )
    monkeypatch.setattr(runner, "load_family_runtime", lambda *args: {})
    collected = []

    def fake_collect(family, selected_job, runtime, output):
        collected.append((family, selected_job["cycle_utc"]))
        return {"status": "ok", "model_cycle_utc": selected_job["cycle_utc"]}

    monkeypatch.setattr(runner, "collect_job", fake_collect)
    output = tmp_path / "output"
    summary = runner.run(
        package,
        output,
        [family],
        probe_workers=1,
        collect_workers=1,
        validate_package=False,
        hrrr_grib_fallback=True,
    )

    assert collected == [(family, cycle)]
    assert summary["successful_retry_count"] == 1
    row = json.loads((output / "retry_attempts.jsonl").read_text())
    assert row["outcome"] == "collector_ok"
    assert row["probe"]["response_status"] == 404
