from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
RUNNER = ROOT / "scripts" / "research" / "gcp_nbm_native_feature_v1_startup.sh"


def runner_text() -> str:
    return RUNNER.read_text(encoding="utf-8").replace("\r\n", "\n")


def block(text: str, start: str, end: str) -> str:
    match = re.search(
        rf"<<'{re.escape(start)}'[^\n]*\n(.*?)\n{re.escape(end)}",
        text,
        flags=re.DOTALL,
    )
    assert match, f"missing heredoc {start}"
    return match.group(1)


def test_metadata_pins_every_external_artifact() -> None:
    text = runner_text()
    for attribute in (
        "NBM_V1_BUCKET",
        "NBM_V1_BUNDLE_OBJECT",
        "NBM_V1_BUNDLE_GENERATION",
        "NBM_V1_BUNDLE_SHA256",
        "NBM_V1_RUNNER_RAW_SHA256",
        "NBM_V1_EXPERIMENT_CONFIG_SHA256",
    ):
        assert f"metadata {attribute}" in text
    assert 'sha256sum "$0"' in text
    assert '"$SELF_SHA256" != "$RUNNER_SHA256"' in text


def test_bundle_generation_and_digest_precede_extraction() -> None:
    text = runner_text()
    generation_check = text.index('metadata.get("generation")')
    digest_check = text.index('observed != os.environ["BUNDLE_SHA256"]')
    extraction = text.index("archive.extractall(destination)")
    assert generation_check < extraction
    assert digest_check < extraction
    assert "unsafe bundle member" in text


def test_config_and_all_populated_immutable_hashes_are_verified() -> None:
    verify = block(runner_text(), "PY_VERIFY", "PY_VERIFY")
    assert 'config_sha != os.environ["EXPECTED_CONFIG_SHA256"]' in verify
    assert 'config.get("immutable_input_hashes_sha256")' in verify
    assert "for relative, expected in sorted(locked.items())" in verify
    assert "if expected in (None, \"\")" in verify
    assert "hashlib.sha256(path.read_bytes()).hexdigest()" in verify
    assert "observed != expected" in verify
    assert 'os.environ["RUNNER_SHA256"]' in verify


def test_dependency_versions_are_fully_pinned() -> None:
    text = runner_text()
    for requirement in (
        "numpy==2.2.6",
        "pandas==2.3.3",
        "requests==2.34.2",
        "scikit-learn==1.7.2",
        "xarray==2025.6.1",
        "cfgrib==0.9.15.1",
        "eccodes==2.47.0",
    ):
        assert requirement in text
    install = re.search(
        r'"\$VENV/bin/pip" install.*?(?=\n\n)', text, flags=re.DOTALL
    )
    assert install
    assert not re.search(r"(?<![=!<>])\b(?:numpy|pandas|requests|scikit-learn"
                         r"|xarray|cfgrib|eccodes)\b(?![=])", install.group(0))


def test_checkpoint_is_config_scoped_resumable_and_runs_every_15_minutes() -> None:
    text = runner_text()
    assert (
        'CHECKPOINT_PREFIX="$ROOT_PREFIX/checkpoints/$EXPECTED_CONFIG_SHA256"'
        in text
    )
    assert (
        'gcloud storage rsync --recursive \\\n'
        '    "gs://$BUCKET/$CHECKPOINT_PREFIX" "$STATE_DIR"'
        in text
    )
    assert re.search(
        r'gcloud storage rsync --recursive\s+\\\s+'
        r'"\$snapshot" "gs://\$BUCKET/\$CHECKPOINT_PREFIX"',
        text,
    )
    assert "sleep 900" in text
    checkpoint = block(text, "PY_CHECKPOINT", "PY_CHECKPOINT")
    assert 'if path.suffix == ".jsonl"' in checkpoint
    assert 'not payload.endswith(b"\\n")' in checkpoint
    assert "before.st_mtime_ns" in checkpoint
    assert "after.st_mtime_ns" in checkpoint
    assert "work not in source.parents" in checkpoint
    assert "work not in snapshot.parents" in checkpoint
    assert "source not in snapshot.parents" not in checkpoint


def test_materialization_is_exact_and_deterministic() -> None:
    materialize = block(runner_text(), "PY_MATERIALIZE", "PY_MATERIALIZE")
    assert 'expected_stations = ("KATL", "KDEN", "KLAX")' in materialize
    assert "tuple(sorted(embedded)) != expected_stations" in materialize
    assert "json.dumps(config, indent=2, sort_keys=True, ensure_ascii=True)" in materialize
    assert 'path = output_dir / f"nbm-{station.lower()}.json"' in materialize
    assert "hashlib.sha256(payload).hexdigest()" in materialize


def test_station_collectors_are_resumable_parent_bound_and_retried() -> None:
    text = runner_text()
    station_function = text[text.index("run_nbm_station()") : text.index(
        "run_manifest_collector()"
    )]
    assert "--experiment-config-sha256 \"$EXPECTED_CONFIG_SHA256\"" in station_function
    assert "--errors \"$errors\"" in station_function
    assert "for attempt in 1 2 3 4 5 6" in station_function
    assert 'command_status" -ne 0 ] && [ "$command_status" -ne 2' in station_function
    assert "checkpoint_once" in station_function
    for station in ("KATL", "KDEN", "KLAX"):
        assert f"run_nbm_station {station}" in text


def test_strict_comparator_and_lcd_collectors_are_hash_bound() -> None:
    text = runner_text()
    comparator_call = text[text.index("run_manifest_collector comparators") :]
    assert "collect_noaa_native_feature_comparators.py" in comparator_call
    assert '--expected-config-sha256 "$EXPECTED_CONFIG_SHA256"' in comparator_call
    assert '--events "$COMPARATOR_EVENTS"' in comparator_call
    assert '--manifest "$COMPARATOR_MANIFEST"' in comparator_call
    lcd_call = text[text.index("run_manifest_collector ncei-lcd") :]
    assert "collect_ncei_lcd_daily_max.py" in lcd_call
    assert '--expected-config-sha256 "$EXPECTED_CONFIG_SHA256"' in lcd_call
    terminal = block(text, "PY_MANIFEST_TERMINAL", "PY_MANIFEST_TERMINAL")
    assert '{"complete", "complete_with_exclusions"}' in terminal
    assert 'manifest.get("complete") is True' in terminal


def test_merge_fails_closed_on_duplicates_conflicts_missing_and_lineage() -> None:
    merge = block(runner_text(), "PY_MERGE", "PY_MERGE")
    assert 'kind = "duplicate" if prior == current else "conflict"' in merge
    assert "unscheduled NBM row" in merge
    assert "experiment lineage mismatch" in merge
    assert "collector lineage mismatch" in merge
    assert "station config lineage mismatch" in merge
    assert "NBM merge is incomplete" in merge
    assert "for key in sorted(rows)" in merge
    assert 'json.dumps(rows[key], sort_keys=True, separators=(",", ":"))' in merge


def test_evaluator_native_dir_contains_only_terminal_comparator_jsonl() -> None:
    text = runner_text()
    isolation = text[
        text.index('EVALUATOR_NATIVE_DIR="$WORK_DIR/evaluator-native-only"') :
        text.index('FAILED_STAGE="source_recheck"')
    ]
    assert 'if [ -e "$EVALUATOR_NATIVE_DIR" ]' in isolation
    assert (
        'cp "$COMPARATOR_JSONL" '
        '"$EVALUATOR_NATIVE_DIR/noaa-native-comparators.terminal.jsonl"'
        in isolation
    )
    assert 'native_file_count="$(find "$EVALUATOR_NATIVE_DIR"' in isolation
    assert "COMPARATOR_EVENTS" not in isolation
    assert "COMPARATOR_MANIFEST" not in isolation


def test_recheck_is_mandatory_and_immediately_precedes_evaluation() -> None:
    text = runner_text()
    recheck_call = text.index(
        '"$PYTHON_BIN" "$WORK_DIR/scripts/research/recheck_nbm_feature_sources.py"'
    )
    evaluation_call = text.index(
        '"$PYTHON_BIN" "$WORK_DIR/scripts/research/evaluate_nbm_native_feature.py"'
    )
    between = text[recheck_call:evaluation_call]
    assert '--output-manifest "$RECHECK_MANIFEST"' in between
    assert '[ "$recheck_status" -eq 0 ]' in between
    assert "checkpoint_once" not in between
    evaluation = text[evaluation_call:]
    assert '--source-recheck-manifest "$RECHECK_MANIFEST"' in evaluation
    assert recheck_call < evaluation_call


def test_attempt_uploads_are_immutable_and_complete() -> None:
    text = runner_text()
    assert "ATTEMPT_PREFIX=\"$ROOT_PREFIX/attempts/$ATTEMPT_ID/results\"" in text
    assert "gcloud storage cp --if-generation-match=0" in text
    finalize = text[text.index("finalize()") : text.index("trap finalize EXIT")]
    for artifact in (
        '"$STATE_DIR" data',
        '"$WORK_DIR/materialized-configs" materialized-configs',
        '"$WORK_DIR/manifests" manifests',
        '"$WORK_DIR/reports" reports',
        "configs/nbm_native_feature_v1.json",
        "runner/startup-executed.sh",
        "nbm-native-feature-v1-run-status.json",
        "nbm-native-feature-v1.log",
    ):
        assert artifact in finalize


def test_exit_two_is_valid_only_for_evaluator_falsification() -> None:
    text = runner_text()
    final_evaluation = text[text.index('FAILED_STAGE="evaluation"') :]
    assert 'elif [ "$evaluation_status" -eq 2 ]' in final_evaluation
    assert 'RUN_OUTCOME="falsified"' in final_evaluation
    assert "else\n  echo \"evaluator failed" in final_evaluation
    assert "exit 0" in final_evaluation
    assert "trap finalize EXIT" in text
    assert "shutdown -h now" in text
    finalize = text[text.index("finalize()") : text.index("trap finalize EXIT")]
    assert "command -v python3" in finalize
    assert 'STATUS_PYTHON="$PYTHON_BIN"' in finalize


def test_status_manifest_preserves_all_stage_failures() -> None:
    status = block(runner_text(), "PY_STATUS", "PY_STATUS")
    for key in (
        "nbm_KATL",
        "nbm_KDEN",
        "nbm_KLAX",
        "comparators",
        "ncei_lcd",
        "nbm_merge",
        "source_recheck",
        "evaluation",
    ):
        assert f'"{key}"' in status
    assert '"failed_stage"' in status
    assert '"failed_command"' in status
    assert '"process_status"' in status


def test_mocked_lock_verifier_accepts_exact_bytes_and_rejects_mutation(
    tmp_path: Path,
) -> None:
    verify = block(runner_text(), "PY_VERIFY", "PY_VERIFY")
    work = tmp_path / "work"
    locked_path = work / "scripts" / "research" / "locked.py"
    runner_path = (
        work / "scripts" / "research" / "gcp_nbm_native_feature_v1_startup.sh"
    )
    policy_path = work / "configs" / "nbm_native_feature_v1.json"
    locked_path.parent.mkdir(parents=True)
    policy_path.parent.mkdir(parents=True)
    locked_path.write_bytes(b"locked implementation\n")
    runner_path.write_bytes(b"pinned runner\n")
    policy = {
        "immutable_input_hashes_sha256": {
            "scripts/research/locked.py": hashlib.sha256(
                locked_path.read_bytes()
            ).hexdigest()
        }
    }
    policy_path.write_text(
        json.dumps(policy, sort_keys=True) + "\n", encoding="ascii"
    )
    environment = {
        **os.environ,
        "WORK_DIR": str(work),
        "POLICY": str(policy_path),
        "EXPECTED_CONFIG_SHA256": hashlib.sha256(
            policy_path.read_bytes()
        ).hexdigest(),
        "RUNNER_SHA256": hashlib.sha256(runner_path.read_bytes()).hexdigest(),
    }

    accepted = subprocess.run(
        [sys.executable, "-c", verify],
        env=environment,
        capture_output=True,
        text=True,
        check=False,
    )
    assert accepted.returncode == 0, accepted.stderr

    locked_path.write_bytes(b"mutated implementation\n")
    rejected = subprocess.run(
        [sys.executable, "-c", verify],
        env=environment,
        capture_output=True,
        text=True,
        check=False,
    )
    assert rejected.returncode != 0
    assert "immutable input SHA-256 mismatch" in rejected.stderr


def test_mocked_merge_is_deterministic_and_rejects_duplicate(
    tmp_path: Path,
) -> None:
    merge = block(runner_text(), "PY_MERGE", "PY_MERGE")
    work = tmp_path / "work"
    config_dir = work / "materialized-configs"
    nbm_dir = work / "state" / "nbm"
    manifest_dir = work / "manifests"
    policy_path = work / "configs" / "nbm_native_feature_v1.json"
    collector_path = work / "scripts" / "research" / "collect_nbm_native_t24.py"
    output_path = work / "state" / "merged.jsonl"
    manifest_path = manifest_dir / "merge.json"
    for directory in (
        config_dir,
        nbm_dir,
        manifest_dir,
        policy_path.parent,
        collector_path.parent,
    ):
        directory.mkdir(parents=True, exist_ok=True)

    collector_path.write_bytes(b"mock collector\n")
    collector_sha = hashlib.sha256(collector_path.read_bytes()).hexdigest()
    experiment_sha = "a" * 64
    policy_path.write_text(
        json.dumps(
            {
                "immutable_input_hashes_sha256": {
                    "scripts/research/collect_nbm_native_t24.py": collector_sha
                }
            }
        ),
        encoding="ascii",
    )
    rows: dict[str, dict[str, object]] = {}
    for station in ("KATL", "KDEN", "KLAX"):
        config = {
            "stations": {station: {"lat": 0.0, "lon": 0.0}},
            "jobs": [
                {
                    "cycle_utc": "2023-02-02T01:00:00Z",
                    "decision_time_utc": "2023-02-02T05:00:00Z",
                    "forecast_hours": [4],
                }
            ],
        }
        config_path = config_dir / f"nbm-{station.lower()}.json"
        config_path.write_text(
            json.dumps(config, indent=2, sort_keys=True) + "\n", encoding="ascii"
        )
        row = {
            "station": station,
            "model_key": "nbm_core_v4",
            "model_cycle_utc": "2023-02-02T01:00:00Z",
            "forecast_hour": 4,
            "status": "ok",
            "experiment_config_sha256": experiment_sha,
            "collector_sha256": collector_sha,
            "collection_config_sha256": hashlib.sha256(
                config_path.read_bytes()
            ).hexdigest(),
        }
        rows[station] = row
        (nbm_dir / f"nbm-{station.lower()}.jsonl").write_text(
            json.dumps(row) + "\n", encoding="ascii"
        )

    environment = {
        **os.environ,
        "POLICY": str(policy_path),
        "MATERIALIZED_CONFIG_DIR": str(config_dir),
        "NBM_DIR": str(nbm_dir),
        "MERGED_NBM": str(output_path),
        "MERGE_MANIFEST": str(manifest_path),
        "EXPECTED_CONFIG_SHA256": experiment_sha,
    }
    accepted = subprocess.run(
        [sys.executable, "-c", merge],
        env=environment,
        capture_output=True,
        text=True,
        check=False,
    )
    assert accepted.returncode == 0, accepted.stderr
    merged = [
        json.loads(line)
        for line in output_path.read_text(encoding="ascii").splitlines()
    ]
    assert [row["station"] for row in merged] == ["KATL", "KDEN", "KLAX"]
    assert json.loads(manifest_path.read_text(encoding="ascii"))["rows"] == 3

    duplicate_path = nbm_dir / "nbm-katl.jsonl"
    duplicate_path.write_text(
        json.dumps(rows["KATL"]) + "\n" + json.dumps(rows["KATL"]) + "\n",
        encoding="ascii",
    )
    rejected = subprocess.run(
        [sys.executable, "-c", merge],
        env=environment,
        capture_output=True,
        text=True,
        check=False,
    )
    assert rejected.returncode != 0
    assert "duplicate NBM row" in rejected.stderr
