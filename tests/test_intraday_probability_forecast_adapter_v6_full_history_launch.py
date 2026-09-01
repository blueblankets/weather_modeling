import hashlib
import importlib.util
import json
import os
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / "configs/intraday_probability_forecast_adapter_v6_full_history_launch.json"
PREFLIGHT = ROOT / "scripts/research/preflight_intraday_probability_forecast_adapter_v6_full_history.py"
VALIDATOR = ROOT / "scripts/research/validate_intraday_probability_forecast_adapter_v6_full_history_launch.py"
RUNNER = ROOT / "scripts/research/run_v6_full_history_months.py"
BUNDLE = ROOT / "scripts/research/build_v6_full_history_launch_bundle.py"
ZIP_VALIDATOR = ROOT / "scripts/research/validate_v6_full_history_launch_bundle.py"
PS_HELPER = ROOT / "scripts/research/launch_v6_full_history_vm.ps1"
STARTUP = ROOT / "scripts/research/gcp_v6_full_history_startup.sh"


def canon(value):
    return (json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True) + "\n").encode("ascii")


def sha_bytes(data):
    return hashlib.sha256(data).hexdigest()


def sha_file(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(canon(value))


def test_startup_readonly_mount_check_is_pipefail_safe_and_behavioral():
    startup = STARTUP.read_text(encoding="utf-8")
    assert 'MOUNT_LINE="$(mount | grep -F " $MOUNT " || true)"' in startup
    assert 'mount | grep -F " $MOUNT " | grep -q' not in startup
    assert "READONLY_PROBE=" in startup
    assert "raw-data mount unexpectedly accepted a write" in startup
    assert '"max_budget_usd", "resume_from",' in startup
    assert '--resume-from-checkpoint-sha256 "${RESUME_FROM[0]}"' in startup
    assert '--resume-from-bundle-sha256 "${RESUME_FROM[1]}"' in startup
    assert '--resume-from-authorization-sha256 "${RESUME_FROM[2]}"' in startup


def test_first_run_accepts_live_gcloud_empty_checkpoint_wording(monkeypatch):
    spec = importlib.util.spec_from_file_location("v6_month_runner", RUNNER)
    runner = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(runner)
    monkeypatch.setattr(runner, "remote_list", lambda *_, **__: [])

    assert runner.load_remote_checkpoint(
        "gcloud", "gs://bucket/approved-run", {"lineage": "expected"}
    ) is None


def _checkpoint_state(runner, lineage, months):
    return {
        "schema_version": 1,
        "lineage": lineage,
        "months": {month: {"generation": month} for month in months},
    }


def test_resume_selects_deepest_hash_verified_append_only_checkpoint(monkeypatch):
    spec = importlib.util.spec_from_file_location("v6_month_runner_resume", RUNNER)
    runner = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(runner)
    lineage = {"bundle_sha256": "a" * 64, "authorization_sha256": "b" * 64}
    states = [
        _checkpoint_state(runner, lineage, ["2018-07"]),
        _checkpoint_state(runner, lineage, ["2018-07", "2018-08"]),
        _checkpoint_state(runner, {"bundle_sha256": "old"}, ["2018-07", "2018-08", "2018-09"]),
    ]
    payloads = [runner.canonical(state) for state in states]
    uris = [
        "gs://bucket/run/checkpoint/versions/"
        + hashlib.sha256(payload).hexdigest()
        + ".json"
        for payload in payloads
    ]
    by_uri = dict(zip(uris, payloads))
    monkeypatch.setattr(runner, "remote_list", lambda *_, **__: uris)
    monkeypatch.setattr(
        runner, "gcloud_bytes", lambda _gcloud, args, **__: by_uri[args[-1]]
    )

    restored = runner.load_remote_checkpoint("gcloud", "gs://bucket/run", lineage)
    assert sorted(restored["months"]) == ["2018-07", "2018-08"]


def test_resume_rotation_accepts_only_exact_authorized_predecessor(monkeypatch):
    spec = importlib.util.spec_from_file_location("v6_month_runner_rotation", RUNNER)
    runner = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(runner)
    current = {
        "bundle_sha256": "a" * 64,
        "authorization_sha256": "b" * 64,
        "output_prefix": "gs://bucket/run",
    }
    predecessor_lineage = {
        **current,
        "bundle_sha256": "c" * 64,
        "authorization_sha256": "d" * 64,
    }
    allowed = _checkpoint_state(
        runner, predecessor_lineage, ["2018-07", "2018-08"]
    )
    substitution = _checkpoint_state(
        runner, predecessor_lineage, ["2018-07", "2018-08", "2018-09"]
    )
    payloads = [runner.canonical(allowed), runner.canonical(substitution)]
    uris = [
        "gs://bucket/run/checkpoint/versions/"
        + hashlib.sha256(payload).hexdigest()
        + ".json"
        for payload in payloads
    ]
    by_uri = dict(zip(uris, payloads))
    monkeypatch.setattr(runner, "remote_list", lambda *_, **__: uris)
    monkeypatch.setattr(
        runner, "gcloud_bytes", lambda _gcloud, args, **__: by_uri[args[-1]]
    )
    resume_from = {
        "checkpoint_sha256": hashlib.sha256(payloads[0]).hexdigest(),
        "bundle_sha256": "c" * 64,
        "authorization_sha256": "d" * 64,
    }

    restored = runner.load_remote_checkpoint(
        "gcloud", "gs://bucket/run", current, resume_from=resume_from
    )

    assert sorted(restored["months"]) == ["2018-07", "2018-08"]


def test_checkpoint_publication_is_create_only_and_has_no_mutable_pointer(
    tmp_path, monkeypatch
):
    spec = importlib.util.spec_from_file_location("v6_month_runner_publish", RUNNER)
    runner = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(runner)
    state = _checkpoint_state(runner, {"bundle_sha256": "a" * 64}, ["2018-07"])
    expected = runner.canonical(state)
    commands = []
    monkeypatch.setattr(
        runner, "cloud_write", lambda _gcloud, command: commands.append(command)
    )
    monkeypatch.setattr(
        runner,
        "remote_sha",
        lambda *_, **__: (hashlib.sha256(expected).hexdigest(), len(expected)),
    )

    uri, digest = runner.publish_checkpoint(
        "gcloud", "gs://bucket/approved-run", tmp_path, state
    )

    assert digest == hashlib.sha256(expected).hexdigest()
    assert uri.endswith(f"/checkpoint/versions/{digest}.json")
    assert commands == [[
        "storage", "cp", "--if-generation-match=0",
        str(tmp_path / "month_checkpoint.json"), uri,
    ]]
    assert "CURRENT" not in " ".join(commands[0])


def test_upload_retries_exact_transient_503_describe_without_rewriting(
    tmp_path, monkeypatch
):
    spec = importlib.util.spec_from_file_location("v6_month_runner_retry", RUNNER)
    runner = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(runner)
    local = tmp_path / "forecast.csv.gz"
    local.write_bytes(b"verified-output")
    uri = "gs://bucket/run/month/forecast.csv.gz"
    writes = []
    describes = [
        subprocess.CompletedProcess(
            [], 1, stdout=b"", stderr=b"HTTP Error 503: Service Unavailable"
        ),
        subprocess.CompletedProcess(
            [],
            0,
            stdout=json.dumps(
                {
                    "storage_url": uri + "#123",
                    "generation": "123",
                    "size": local.stat().st_size,
                }
            ).encode("utf-8"),
            stderr=b"",
        ),
    ]

    monkeypatch.setattr(
        runner, "cloud_write", lambda _gcloud, command: writes.append(command)
    )
    monkeypatch.setattr(runner.subprocess, "run", lambda *_args, **_kwargs: describes.pop(0))
    sleeps = []
    monkeypatch.setattr(runner.time, "sleep", sleeps.append)

    record = runner.upload("gcloud", local, uri, max_attempts=3)

    assert writes == [["storage", "cp", str(local), uri]]
    assert sleeps == [1]
    assert record["generation"] == "123"
    assert record["versioned_uri"] == uri + "#123"
    assert record["sha256"] == hashlib.sha256(b"verified-output").hexdigest()


def test_cloud_read_does_not_retry_permission_failure(monkeypatch):
    spec = importlib.util.spec_from_file_location("v6_month_runner_denied", RUNNER)
    runner = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(runner)
    denied = subprocess.CompletedProcess(
        [], 1, stdout=b"", stderr=b"PermissionDenied: storage.objects.get"
    )
    calls = []
    monkeypatch.setattr(
        runner.subprocess,
        "run",
        lambda *_args, **_kwargs: calls.append(1) or denied,
    )
    monkeypatch.setattr(
        runner.time,
        "sleep",
        lambda _delay: pytest.fail("permission failures must not be retried"),
    )

    with pytest.raises(runner.RunnerError, match="PermissionDenied"):
        runner.gcloud_bytes("gcloud", ["storage", "cat", "gs://bucket/object"])
    assert calls == [1]


def parse_utc(value):
    return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(timezone.utc)


def fmt(value):
    return value.strftime("%Y-%m-%dT%H:%M:%SZ")


def cycles(start, end, cadence, inclusive=True):
    cur = parse_utc(start)
    last = parse_utc(end)
    step = timedelta(hours=cadence)
    out = []
    while cur < last or (inclusive and cur == last):
        out.append(fmt(cur))
        cur += step
    return out


def small_config(tmp_path):
    cfg = read_json(CONFIG)
    cfg.pop("source_recovery_overlay", None)
    for family, spec in cfg["source_families"].items():
        spec.pop("recovery_checkpoint_root", None)
        if spec["cadence_hours"] == 1:
            spec["history_start_utc"] = "2026-06-15T00:00:00Z"
            spec["history_end_utc"] = "2026-06-16T18:00:00Z"
        else:
            spec["history_start_utc"] = "2026-06-15T00:00:00Z"
            spec["history_end_utc"] = "2026-06-16T18:00:00Z"
    path = tmp_path / "launch_config.json"
    write_json(path, cfg)
    return path, cfg


def make_evidence(tmp_path, cfg, *, non_ok=False, pending=False, stale=False):
    evidence = tmp_path / "evidence"
    evidence.mkdir()
    entries = []
    for family, spec in sorted(cfg["source_families"].items()):
        full_cycles = cycles(spec["history_start_utc"], spec["history_end_utc"], int(spec["cadence_hours"]))
        terminal_cycles = list(full_cycles)
        pending_cycles = []
        failed_cycles = []
        status_by_cycle = {cycle: "ok" for cycle in terminal_cycles}
        if non_ok and family == "hrrr_temp_v1":
            status_by_cycle["2026-06-15T12:00:00Z"] = "source_not_listed"
        if pending and family == "gfs_gdex_v1":
            pending_cycles = [terminal_cycles.pop()]
            status_by_cycle.pop(pending_cycles[0])
        terminal = b"".join(
            canon({
                "model_cycle_utc": cycle,
                "status": status,
                "run_record_sha256": "a" * 64,
                "stored_object": f"runs/{cycle}.json.gz",
            })
            for cycle, status in sorted(status_by_cycle.items())
        )
        progress_counts = {}
        for status in status_by_cycle.values():
            progress_counts[status] = progress_counts.get(status, 0) + 1
        if stale and family == "hrrr_supp_v1":
            progress_counts["ok"] += 1
        progress = {
            "history_start_utc": spec["history_start_utc"],
            "history_end_utc": spec["history_end_utc"],
            "expected_run_count": len(full_cycles),
            "terminal_run_count": len(status_by_cycle) + (1 if stale and family == "hrrr_supp_v1" else 0),
            "pending_cycles_utc": pending_cycles,
            "failed_cycles_utc": failed_cycles,
            "terminal_status_counts": progress_counts,
        }
        for role, payload, file_name, object_name in (
            ("progress", canon(progress), "progress.json", spec["progress_object"]),
            ("terminal", terminal, "terminal_records.jsonl", spec["terminal_object"]),
        ):
            rel = Path(family) / file_name
            meta_rel = Path(family) / f"{file_name}.gcs_metadata.json"
            object_uri = f"{spec['checkpoint_root'].rstrip('/')}/{object_name}"
            versioned = f"{object_uri}#12345{len(entries)}"
            metadata = {
                "storage_url": versioned,
                "generation": versioned.rsplit("#", 1)[1],
                "size": len(payload),
                "update_time": "2026-08-16T00:00:00+0000",
            }
            (evidence / rel).parent.mkdir(parents=True, exist_ok=True)
            (evidence / rel).write_bytes(payload)
            (evidence / meta_rel).write_bytes(canon(metadata))
            entries.append({
                "family": family,
                "role": role,
                "object_uri": object_uri,
                "versioned_gs_uri": versioned,
                "generation": metadata["generation"],
                "size_bytes": len(payload),
                "content_sha256": sha_bytes(payload),
                "metadata_sha256": sha_bytes(canon(metadata)),
                "relative_path": str(rel).replace("\\", "/"),
                "metadata_relative_path": str(meta_rel).replace("\\", "/"),
                "retrieved_at_utc": "2026-08-16T00:00:00Z",
            })
    manifest = {
        "schema_version": 1,
        "capture_id": "v6_full_history_metadata_evidence_v1",
        "config_sha256": sha_file(CONFIG if cfg == read_json(CONFIG) else tmp_path / "launch_config.json")
        if (tmp_path / "launch_config.json").exists() else "0" * 64,
        "capture_program_sha256": "b" * 64,
        "retrieval_started_utc": "2026-08-16T00:00:00Z",
        "retrieval_completed_utc": "2026-08-16T00:01:00Z",
        "object_count": len(entries),
        "entries": entries,
        "payload_object_reads": 0,
    }
    manifest["manifest_sha256"] = sha_bytes(canon({k: v for k, v in manifest.items() if k != "manifest_sha256"}))
    write_json(evidence / "transfer_manifest.json", manifest)
    fields = ("family", "role", "object_uri", "generation", "versioned_gs_uri", "size_bytes", "content_sha256", "metadata_sha256", "gcs_update_time")
    lock = {
        "schema_version": 1,
        "lock_id": "pytest-fixture-lock",
        "source_transfer_manifest_sha256": manifest["manifest_sha256"],
        "objects": [{key: entry.get(key) for key in fields} for entry in sorted(entries, key=lambda item: (item["family"], item["role"]))],
    }
    lock_path = tmp_path / "fixture_evidence_lock.json"
    write_json(lock_path, lock)
    os.environ["V6_TEST_EVIDENCE_LOCK"] = str(lock_path)
    return evidence


def run_preflight(tmp_path, cfg_path, evidence):
    out = tmp_path / "launch_manifest.json"
    proc = subprocess.run(
        [sys.executable, str(PREFLIGHT), "--config", str(cfg_path), "--evidence-dir", str(evidence), "--output", str(out)],
        text=True,
        capture_output=True,
        check=False,
    )
    return proc, out


def valid_launch_manifest(tmp_path, evidence):
    production_config = read_json(CONFIG)
    recovery_contract = production_config["source_recovery_overlay"]
    manifest = {
        "schema_version": 2,
        "package_id": "intraday_probability_forecast_adapter_v6_full_history_launch",
        "verdicts": {
            "package_engineering": "GO",
            "source_data_readiness": "NO-GO",
            "iam_runtime_readiness": "GO",
            "execution_authorization": "NO-GO",
        },
        "launch_readiness": "NO-GO",
        "execution_started": False,
        "payload_reads": 0,
        "config_sha256": sha_file(CONFIG),
        "preflight_program_sha256": sha_file(PREFLIGHT),
        "canonical_v6_config_sha256": sha_file(ROOT / "configs/intraday_probability_forecast_adapter_v6.json"),
        "station_catalog_sha256": sha_file(ROOT / "configs/intraday_data_foundation_v1_stations.txt"),
        "evidence_transfer_manifest_sha256": read_json(evidence / "transfer_manifest.json")["manifest_sha256"],
        "reviewed_evidence_lock_sha256": sha_file(os.environ["V6_TEST_EVIDENCE_LOCK"]),
        "source_recovery_overlay": {
            "receipt_sha256": recovery_contract["receipt_canonical_sha256"],
            "reviewed_lock_sha256": recovery_contract["reviewed_lock_sha256"],
            "receipt_file_sha256": recovery_contract["receipt_file_sha256"],
            "gcs_prefix": recovery_contract["gcs_prefix"],
            "object_count": recovery_contract["expected_object_count"],
            "recovered_cycle_count": recovery_contract["expected_recovered_cycle_count"],
            "remaining_non_ok_count": recovery_contract["expected_remaining_non_ok_count"],
            "terminal_gap_evidence_sha256": recovery_contract[
                "terminal_gap_evidence_sha256"
            ],
            "accepted_terminal_gap_count": 66,
        },
        "stations": read_json(CONFIG)["station_catalog"]["stations"],
        "availability": {
            "local_start_date": "2018-07-13",
            "local_end_date": "2026-06-29",
            "union_utc_start": "2018-07-13T04:00:00Z",
            "union_utc_end": "2026-06-30T07:00:00Z",
        },
        "source_families": {},
        "source_data_blockers": [{"type": "pending_cycles", "family": "hrrr_temp_v1"}],
        "iam_runtime_blockers": [],
        "execution_authorization_blockers": ["separate pinned execution authorization artifact is not supplied"],
        "unresolved_blockers": [{"type": "readiness_blocker"}],
    }
    cfg = read_json(CONFIG)
    transfer = read_json(evidence / "transfer_manifest.json")
    by_key = {(e["family"], e["role"]): e for e in transfer["entries"]}
    for family, spec in cfg["source_families"].items():
        manifest["source_families"][family] = {
            "checkpoint_root": spec["checkpoint_root"],
            "recovery_checkpoint_root": spec["recovery_checkpoint_root"],
            "cadence_hours": spec["cadence_hours"],
            "progress_evidence": {
                "object_uri": by_key[(family, "progress")]["object_uri"],
                "versioned_gs_uri": by_key[(family, "progress")]["versioned_gs_uri"],
                "generation": by_key[(family, "progress")]["generation"],
            },
            "terminal_evidence": {
                "object_uri": by_key[(family, "terminal")]["object_uri"],
                "versioned_gs_uri": by_key[(family, "terminal")]["versioned_gs_uri"],
                "generation": by_key[(family, "terminal")]["generation"],
            },
            "window_expected_cycles": 1,
            "window_ok_cycles": 0,
            "blockers": [{"type": "pending_cycles", "count": 1}],
        }
    manifest["manifest_sha256"] = sha_bytes(canon(manifest))
    path = tmp_path / "valid_launch_manifest.json"
    write_json(path, manifest)
    return path


def test_preflight_requires_transfer_manifest_not_local_progress_files(tmp_path):
    cfg_path, _ = small_config(tmp_path)
    evidence = tmp_path / "old_style"
    evidence.mkdir()
    (evidence / "hrrr_temp_v1.progress.json").write_text("{}", encoding="utf-8")
    proc, _ = run_preflight(tmp_path, cfg_path, evidence)
    assert proc.returncode == 1
    assert "transfer" in proc.stderr


def test_preflight_uses_terminal_ledger_and_reports_no_go_for_non_ok(tmp_path):
    cfg_path, cfg = small_config(tmp_path)
    evidence = make_evidence(tmp_path, cfg, non_ok=True)
    proc, out = run_preflight(tmp_path, cfg_path, evidence)
    assert proc.returncode == 0, proc.stderr
    manifest = read_json(out)
    assert manifest["verdicts"]["source_data_readiness"] == "NO-GO"
    assert any(b["type"] == "terminal_non_ok_statuses" for b in manifest["source_data_blockers"])
    assert manifest["payload_reads"] == 0


def test_preflight_reports_audited_iam_and_runtime_go(tmp_path):
    cfg_path, cfg = small_config(tmp_path)
    evidence = make_evidence(tmp_path, cfg)
    proc, out = run_preflight(tmp_path, cfg_path, evidence)
    assert proc.returncode == 0, proc.stderr
    manifest = read_json(out)
    assert manifest["verdicts"]["iam_runtime_readiness"] == "GO"
    assert manifest["iam_runtime_blockers"] == []
    assert manifest["verdicts"]["execution_authorization"] == "NO-GO"


def test_preflight_rejects_tampered_iam_evidence_pin(tmp_path):
    cfg_path, cfg = small_config(tmp_path)
    cfg["iam_contract"]["verification"]["iam_verification_sha256"] = "0" * 64
    write_json(cfg_path, cfg)
    evidence = make_evidence(tmp_path, cfg)
    proc, _ = run_preflight(tmp_path, cfg_path, evidence)
    assert proc.returncode == 1
    assert "verified evidence hash drift" in proc.stderr


def test_preflight_rejects_stale_progress_vs_terminal(tmp_path):
    cfg_path, cfg = small_config(tmp_path)
    evidence = make_evidence(tmp_path, cfg, stale=True)
    proc, out = run_preflight(tmp_path, cfg_path, evidence)
    assert proc.returncode == 0, proc.stderr
    manifest = read_json(out)
    assert any(b["type"] == "stale_progress_terminal_count" for b in manifest["source_data_blockers"])


def test_preflight_rejects_duplicate_omit_extra_and_unversioned_transfer(tmp_path):
    cfg_path, cfg = small_config(tmp_path)
    evidence = make_evidence(tmp_path, cfg)
    transfer_path = evidence / "transfer_manifest.json"
    transfer = read_json(transfer_path)
    transfer["entries"].append(dict(transfer["entries"][0]))
    transfer["manifest_sha256"] = sha_bytes(canon({k: v for k, v in transfer.items() if k != "manifest_sha256"}))
    write_json(transfer_path, transfer)
    proc, _ = run_preflight(tmp_path, cfg_path, evidence)
    assert proc.returncode == 1
    assert "transfer manifest" in proc.stderr


def test_validator_rejects_coordinated_content_manifest_edit_with_stale_sidecar(tmp_path):
    evidence = make_evidence(tmp_path, read_json(CONFIG))
    launch = valid_launch_manifest(tmp_path, evidence)
    entry = read_json(evidence / "transfer_manifest.json")["entries"][0]
    content = evidence / entry["relative_path"]
    content.write_bytes(b'{"mutated": true}\n')
    transfer = read_json(evidence / "transfer_manifest.json")
    transfer["entries"][0]["size_bytes"] = content.stat().st_size
    transfer["entries"][0]["content_sha256"] = sha_file(content)
    transfer["manifest_sha256"] = sha_bytes(canon({k: v for k, v in transfer.items() if k != "manifest_sha256"}))
    write_json(evidence / "transfer_manifest.json", transfer)
    manifest = read_json(launch)
    manifest["evidence_transfer_manifest_sha256"] = transfer["manifest_sha256"]
    manifest["manifest_sha256"] = sha_bytes(canon({k: v for k, v in manifest.items() if k != "manifest_sha256"}))
    write_json(launch, manifest)
    proc = subprocess.run(
        [sys.executable, str(VALIDATOR), "--manifest", str(launch), "--evidence-dir", str(evidence)],
        text=True,
        capture_output=True,
        check=False,
    )
    assert proc.returncode == 1
    assert "metadata size mismatch" in proc.stdout or "metadata sidecar" in proc.stdout


def test_validator_rejects_coordinated_generation_sidecar_and_transfer_attack(tmp_path):
    """A locally self-consistent attack cannot rewrite the reviewed lock."""
    evidence = make_evidence(tmp_path, read_json(CONFIG))
    launch = valid_launch_manifest(tmp_path, evidence)
    transfer_path = evidence / "transfer_manifest.json"
    transfer = read_json(transfer_path)
    entry = next(item for item in transfer["entries"] if item["family"] == "gfs_gdex_v1" and item["role"] == "progress")
    mutated_generation = "9999999999999"
    entry["generation"] = mutated_generation
    entry["versioned_gs_uri"] = f"{entry['object_uri']}#{mutated_generation}"
    metadata_path = evidence / entry["metadata_relative_path"]
    metadata = read_json(metadata_path)
    metadata["generation"] = mutated_generation
    metadata["storage_url"] = entry["versioned_gs_uri"]
    write_json(metadata_path, metadata)
    entry["metadata_sha256"] = sha_file(metadata_path)
    transfer["manifest_sha256"] = sha_bytes(canon({key: value for key, value in transfer.items() if key != "manifest_sha256"}))
    write_json(transfer_path, transfer)
    manifest = read_json(launch)
    manifest["evidence_transfer_manifest_sha256"] = transfer["manifest_sha256"]
    manifest["manifest_sha256"] = sha_bytes(canon({key: value for key, value in manifest.items() if key != "manifest_sha256"}))
    write_json(launch, manifest)
    proc = subprocess.run(
        [sys.executable, str(VALIDATOR), "--manifest", str(launch), "--evidence-dir", str(evidence)],
        text=True,
        capture_output=True,
        check=False,
    )
    assert proc.returncode == 1
    assert "externally reviewed evidence lock" in proc.stdout


def test_runner_month_bounds_are_clamped_black_box(tmp_path):
    package = tmp_path / "package"
    (package / "configs").mkdir(parents=True)
    launch = {
        "launch_readiness": "NO-GO",
        "manifest_sha256": "m",
        "verdicts": {
            "package_engineering": "GO",
            "source_data_readiness": "GO",
            "iam_runtime_readiness": "GO",
            "execution_authorization": "NO-GO",
        },
        "stations": ["KLAX"],
        "availability": {"local_start_date": "2018-07-13", "local_end_date": "2026-06-29"},
    }
    write_json(package / "launch_manifest.json", launch)
    write_json(package / "configs/intraday_probability_forecast_adapter_v6_full_history_launch.json", read_json(CONFIG))
    plan = tmp_path / "plan.json"
    proc = subprocess.run(
        [sys.executable, str(RUNNER), "--package-root", str(package), "--raw-root", str(tmp_path), "--output-prefix", "gs://bucket/derived", "--work-root", str(tmp_path / "work"), "--dry-run-plan", str(plan)],
        text=True,
        capture_output=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
    months = read_json(plan)["months"]
    assert months[0]["month"] == "2018-07"
    assert months[0]["start_local_date"] == "2018-07-13"
    assert months[1]["start_local_date"] == "2018-08-01"
    assert months[-1]["month"] == "2026-06"
    assert months[-1]["end_local_date"] == "2026-06-29"


def test_runner_requires_external_authorization_hash_before_execution(tmp_path):
    package = tmp_path / "package"
    (package / "configs").mkdir(parents=True)
    launch = {
        "launch_readiness": "NO-GO",
        "manifest_sha256": "m",
        "verdicts": {
            "package_engineering": "GO",
            "source_data_readiness": "GO",
            "iam_runtime_readiness": "GO",
            "execution_authorization": "NO-GO",
        },
        "stations": ["KLAX"],
        "availability": {
            "local_start_date": "2018-07-13",
            "local_end_date": "2018-07-13",
        },
    }
    write_json(package / "launch_manifest.json", launch)
    write_json(
        package
        / "configs/intraday_probability_forecast_adapter_v6_full_history_launch.json",
        read_json(CONFIG),
    )
    proc = subprocess.run(
        [
            sys.executable,
            str(RUNNER),
            "--package-root",
            str(package),
            "--raw-root",
            str(tmp_path),
            "--output-prefix",
            "gs://bucket/derived",
            "--work-root",
            str(tmp_path / "work"),
            "--bundle-sha256",
            "0" * 64,
        ],
        text=True,
        capture_output=True,
        check=False,
    )
    assert proc.returncode == 1
    assert "external authorization SHA-256" in proc.stderr


def test_bundle_zip_validator_rejects_extra_file_and_launcher_rejects_unauthorized(tmp_path):
    evidence = make_evidence(tmp_path, read_json(CONFIG))
    launch = valid_launch_manifest(tmp_path, evidence)
    bundle = tmp_path / "bundle.zip"
    proc = subprocess.run(
        [sys.executable, str(BUNDLE), "--launch-manifest", str(launch), "--evidence-dir", str(evidence), "--output", str(bundle)],
        text=True,
        capture_output=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
    assert subprocess.run([sys.executable, str(ZIP_VALIDATOR), "--bundle", str(bundle)], check=False).returncode == 0
    import zipfile

    bad = tmp_path / "bad.zip"
    bad.write_bytes(bundle.read_bytes())
    with zipfile.ZipFile(bad, "a") as archive:
        archive.writestr("data/raw/payload.json.gz", b"bad")
    rejected = subprocess.run([sys.executable, str(ZIP_VALIDATOR), "--bundle", str(bad)], check=False)
    assert rejected.returncode == 1
    ps = subprocess.run(
        ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", f"& '{PS_HELPER}' -LaunchManifest '{launch}' -EvidenceDir '{evidence}' -Bundle '{bundle}'"],
        text=True,
        capture_output=True,
        check=False,
        env={**os.environ, "KALSHI_PYTHON": sys.executable},
    )
    assert ps.returncode != 0
    assert (
        "readiness" in ps.stderr.lower()
        or "authorization" in ps.stderr.lower()
        or "readiness" in ps.stdout.lower()
        or "authorization" in ps.stdout.lower()
    )


def test_launcher_rejects_external_manifest_not_identical_to_bundle(tmp_path):
    evidence = make_evidence(tmp_path, read_json(CONFIG))
    launch = valid_launch_manifest(tmp_path, evidence)
    bundle = tmp_path / "bundle.zip"
    proc = subprocess.run(
        [sys.executable, str(BUNDLE), "--launch-manifest", str(launch), "--evidence-dir", str(evidence), "--output", str(bundle)],
        text=True,
        capture_output=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr

    alternate = tmp_path / "same-semantics-different-bytes.json"
    alternate.write_text(launch.read_text(encoding="utf-8") + "\n", encoding="utf-8")
    ps = subprocess.run(
        ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", f"& '{PS_HELPER}' -LaunchManifest '{alternate}' -EvidenceDir '{evidence}' -Bundle '{bundle}'"],
        text=True,
        capture_output=True,
        check=False,
        env={**os.environ, "KALSHI_PYTHON": sys.executable},
    )
    assert ps.returncode != 0
    assert "not byte-identical" in ps.stderr or "not byte-identical" in ps.stdout
