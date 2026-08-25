"""Reviewed-lock retrieval mode for the V6 evidence capture program.

Proves the anti-version-substitution contract: with --verify-reviewed-lock,
capture describes and downloads each object by the lock's exact
``gs://…#generation`` URI, so capture succeeds even when the bucket's current
unversioned object has drifted to a newer generation. Without lock mode,
capture simply records whatever the unversioned head returns.
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
CAPTURE = ROOT / "scripts/research/capture_v6_full_history_gcs_evidence.py"
CONFIG = ROOT / "configs/intraday_probability_forecast_adapter_v6_full_history_launch.json"

LOCKED_GEN = "1111111111111111"
DRIFTED_GEN = "2222222222222222"


def canon(value) -> bytes:
    return (json.dumps(value, sort_keys=True, separators=(",", ":")) + "\n").encode()


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def describe_for(uri: str, size: int, update_time: str) -> dict:
    versioned = "#" in uri
    return {
        "bucket": "kalshi-weather-research-noaa-native-20260712",
        "creation_time": update_time,
        "generation": uri.rsplit("#", 1)[1] if versioned else DRIFTED_GEN,
        "name": uri.split("#", 1)[0].split(".com/", 1)[-1],
        "size": size,
        "storage_url": uri if versioned else f"{uri}#{DRIFTED_GEN}",
        "update_time": update_time,
    }


@pytest.fixture()
def capture_module():
    spec = importlib.util.spec_from_file_location("capture_v6_under_test", CAPTURE)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture()
def drifted_world(tmp_path, capture_module):
    """Unversioned head returns a NEWER generation than the reviewed lock."""
    payload = b'{"locked": true}\n'
    terminal_payload = b'{"cycle": "ok"}\n'
    root_uri = (
        "gs://kalshi-weather-research-noaa-native-20260712/"
        "intraday-data-foundation-v1/example-v1/checkpoints/abc/example"
    )
    object_uri = f"{root_uri}/progress.json"
    terminal_uri = f"{root_uri}/terminal_records.jsonl"
    locked_versioned = f"{object_uri}#{LOCKED_GEN}"
    locked_terminal_versioned = f"{terminal_uri}#{LOCKED_GEN}"
    drifted_payload = b'{"drifted": true}\n'
    locked_describe = describe_for(locked_versioned, len(payload), "2026-08-16T00:00:00+0000")
    locked_terminal_describe = describe_for(
        locked_terminal_versioned, len(terminal_payload), "2026-08-16T00:01:00+0000"
    )
    drifted_describe = describe_for(object_uri, len(drifted_payload), "2026-08-24T00:00:00+0000")
    drifted_terminal_describe = describe_for(
        terminal_uri, len(drifted_payload), "2026-08-24T00:01:00+0000"
    )

    def fake_run_json(command):
        target = command[-2]
        if "#" not in target:
            doc = (
                drifted_describe
                if target == object_uri
                else drifted_terminal_describe
            )
        elif target == locked_versioned:
            doc = locked_describe
        elif target == locked_terminal_versioned:
            doc = locked_terminal_describe
        else:
            raise AssertionError(f"unexpected describe target: {target}")
        return doc

    def fake_run_bytes(command):
        url = command[-1]
        if url.endswith(f"#{LOCKED_GEN}") and url.startswith(object_uri):
            return payload
        if url.endswith(f"#{LOCKED_GEN}") and url.startswith(terminal_uri):
            return terminal_payload
        if url.endswith(f"#{DRIFTED_GEN}"):
            return b'{"drifted": true}\n'
        raise AssertionError(f"refused to download unexpected bytes: {url}")

    capture_module.run_json = fake_run_json
    capture_module.run_bytes = fake_run_bytes

    lock = {
        "schema_version": 1,
        "lock_id": "pytest-drift-lock",
        "source_transfer_manifest_sha256": "0" * 64,
        "objects": [
            {
                "family": "example_v1",
                "role": "progress",
                "object_uri": object_uri,
                "versioned_gs_uri": locked_versioned,
                "generation": LOCKED_GEN,
                "size_bytes": len(payload),
                "content_sha256": sha(payload),
                "metadata_sha256": sha(canon(locked_describe)),
                "gcs_update_time": "2026-08-16T00:00:00+0000",
            },
            {
                "family": "example_v1",
                "role": "terminal",
                "object_uri": terminal_uri,
                "versioned_gs_uri": locked_terminal_versioned,
                "generation": LOCKED_GEN,
                "size_bytes": len(terminal_payload),
                "content_sha256": sha(terminal_payload),
                "metadata_sha256": sha(canon(locked_terminal_describe)),
                "gcs_update_time": "2026-08-16T00:01:00+0000",
            },
        ],
    }
    lock_path = tmp_path / "lock.json"
    lock_path.write_bytes(canon(lock))

    config_path = tmp_path / "launch_config.json"
    config = json.loads(CONFIG.read_text(encoding="utf-8"))
    config["source_families"] = {
        "example_v1": {
            "canonical_family": "example_v1",
            "checkpoint_root": root_uri,
            "progress_object": "progress.json",
            "terminal_object": "terminal_records.jsonl",
            "cadence_hours": 1,
            "publication_delay_minutes": 45,
            "allowed_terminal_gap_statuses": [],
            "required": True,
        }
    }
    config["evidence_contract"]["reviewed_lock_path"] = str(lock_path)
    config_path.write_bytes(canon(config))
    return {
        "module": capture_module,
        "config": config_path,
        "payload": payload,
        "terminal_payload": terminal_payload,
    }


def _capture(world, out: Path, *flags):
    return world["module"].main(
        ["--config", str(world["config"]), "--output-dir", str(out), *flags]
    )


def test_lock_mode_retrieves_locked_generation_despite_head_drift(tmp_path, drifted_world):
    out = tmp_path / "evidence"
    assert _capture(drifted_world, out, "--verify-reviewed-lock") == 0
    content = out / "example_v1" / "progress.json"
    assert content.read_bytes() == drifted_world["payload"]
    terminal = out / "example_v1" / "terminal_records.jsonl"
    assert terminal.read_bytes() == drifted_world["terminal_payload"]
    sidecar = json.loads((out / "example_v1" / "progress.json.gcs_metadata.json").read_bytes())
    assert sidecar["generation"] == LOCKED_GEN
    manifest = json.loads((out / "transfer_manifest.json").read_bytes())
    entries = {e["role"]: e for e in manifest["entries"]}
    assert entries["progress"]["generation"] == LOCKED_GEN
    assert entries["terminal"]["versioned_gs_uri"].endswith(f"#{LOCKED_GEN}")
    assert entries["progress"]["content_sha256"] == sha(drifted_world["payload"])
    body = {k: v for k, v in manifest.items() if k != "manifest_sha256"}
    assert manifest["manifest_sha256"] == sha(canon(body))


def test_unreviewed_capture_records_drifted_head(tmp_path, drifted_world):
    """Without lock mode there is no drift guard: capture records whatever the
    unversioned head currently serves. This documents why lock mode is
    mandatory for reviewed retrieval."""
    out = tmp_path / "evidence_unreviewed"
    assert _capture(drifted_world, out) == 0
    manifest = json.loads((out / "transfer_manifest.json").read_bytes())
    assert manifest["entries"][0]["generation"] == DRIFTED_GEN
