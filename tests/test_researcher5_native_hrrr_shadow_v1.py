"""R5 read-only attestation against an actual synthetic #21 process_event run."""
from __future__ import annotations

import copy
import importlib.util
import json
import shutil
import subprocess
import sys
import types
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts/research"))
import verify_researcher5_native_hrrr_shadow_v1 as bridge
import score_researcher5_hrrr_path_shadow_v1 as old

UPSTREAM_21 = "23c35d5"


def utc(value: datetime) -> str:
    return value.astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def import_producer(root: Path):
    path = root / "scripts/research/produce_event_driven_c1_b_shadow_v1.py"
    spec = importlib.util.spec_from_file_location("r5_actual_21_producer", path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def make_event(producer, context: dict, decision: datetime) -> dict:
    source = producer.ROOT / "tests/fixtures/event_driven_source_fixture.json"
    receipt = decision - timedelta(minutes=5)
    cycle = decision - timedelta(hours=1)
    inputs = {name: 0.0 for name in context["input_fields"]}
    inputs["max_temp_so_far_f"] = 74.0
    inputs["consensus_remaining_max_f"] = 77.0
    inputs["is_missing_hrrr"] = 0.0
    sid = "synthetic_hrrr_forecast"
    event = {
        "schema_version": 1,
        "event_id": "",
        "model_id": "full_history_c1_b_shadow_v1",
        "station": "KATL",
        "event_local_date": (decision + timedelta(minutes=-300)).date().isoformat(),
        "decision_time_utc": utc(decision),
        "feature_builder": {
            "builder_id": "actual_21_process_event_synthetic_fixture",
            "artifact_path": producer.project_relative(Path(producer.__file__)),
            "artifact_bytes": Path(producer.__file__).stat().st_size,
            "artifact_sha256": producer.sha_file(Path(producer.__file__)),
        },
        "source_receipts": [{
            "source_id": sid,
            "source_kind": "forecast",
            "source_key": "HRRR_SYNTHETIC_R5_LEDGER_TEST",
            "artifact_path": source.relative_to(producer.ROOT).as_posix(),
            "artifact_bytes": source.stat().st_size,
            "artifact_sha256": producer.sha_file(source),
            "local_receipt_time_utc": utc(receipt),
            "available_time_utc": utc(receipt - timedelta(seconds=1)),
            "forecast_cycle_time_utc": utc(cycle),
        }],
        "model_input": inputs,
        "feature_lineage": {name: [sid] for name in context["input_fields"]},
    }
    event["event_id"] = producer.event_hash(event)
    return event


def make_a(root: Path, event: dict) -> Path:
    transfer, _ = old.load_transfer()
    source = event["source_receipts"][0]
    extractor = root / "scripts/research/produce_event_driven_c1_b_shadow_v1.py"
    a = {
        "schema_version": 1,
        "event_id": event["event_id"],
        "station": event["station"],
        "source_id": source["source_id"],
        "source_cycle_utc": source["forecast_cycle_time_utc"],
        "source_artifact_sha256": source["artifact_sha256"],
        "feature_ready_utc": "2026-11-06T17:57:00Z",
        "extractor": {
            "builder_id": "SYNTHETIC_A_EXTRACTOR_TEST_ONLY",
            "artifact_path": "scripts/research/produce_event_driven_c1_b_shadow_v1.py",
            "artifact_bytes": extractor.stat().st_size,
            "artifact_sha256": bridge.file_sha(extractor),
        },
        "values": dict(zip(transfer["A_feature_order"], [180.0, -2.0, 3.0, 3.0])),
        "missing_reason": None,
    }
    path = root / "synthetic_A_proof.json"
    path.write_bytes(bridge.canonical(a))
    return path


@pytest.fixture()
def accepted(tmp_path: Path):
    """Materialize exact #21 commit, then create acceptance through process_event."""
    upstream = tmp_path / "upstream21"
    subprocess.run(["git", "worktree", "add", "--detach", str(upstream), UPSTREAM_21],
                   cwd=ROOT, check=True, capture_output=True, text=True)
    try:
        producer = import_producer(upstream)
        # #51's frozen future boundary is Nov 5 while this test may execute
        # earlier. Advance only the disposable producer module's wall clock;
        # event/source timestamps remain explicit fixed synthetic values.
        class TestClock(datetime):
            @classmethod
            def now(cls, tz=None):
                value = datetime(2026, 11, 7, 0, 0, tzinfo=timezone.utc)
                return value if tz is None else value.astimezone(tz)
        producer.dt = types.SimpleNamespace(datetime=TestClock, date=producer.dt.date,
                                            timedelta=producer.dt.timedelta, timezone=producer.dt.timezone)
        context = producer.load_context(producer.DEFAULT_CONFIG)
        decision = datetime(2026, 11, 6, 18, 0, tzinfo=timezone.utc)
        event = make_event(producer, context, decision)
        inbox = upstream / context["config"]["event_inbox"]
        inbox.mkdir(parents=True, exist_ok=True)
        event_path = inbox / f"{event['event_id']}.json"
        producer.atomic_write(event_path, producer.canonical_bytes(event))
        manifest = producer.process_event(event_path, context)
        manifest_path = upstream / context["config"]["event_manifests"] / f"{event['event_id']}.json"
        a_path = make_a(upstream, event)
        yield upstream, manifest_path, a_path, event, manifest
    finally:
        subprocess.run(["git", "worktree", "remove", "--force", str(upstream)], cwd=ROOT,
                       check=True, capture_output=True, text=True)


def rewrite_chain(path: Path, mutate):
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    mutate(rows)
    previous = None
    for sequence, row in enumerate(rows):
        row["sequence"] = sequence
        row["previous_hash"] = previous
        row["entry_hash"] = bridge.ledger_hash(row)
        previous = row["entry_hash"]
    path.write_bytes(b"".join(bridge.canonical(row) for row in rows))


def test_actual_21_process_event_is_ledger_attested_before_research_shadow(accepted):
    root, manifest, a, _, _ = accepted
    result = bridge.score_only(manifest, a, root)
    assert result["status"] == "LEDGER_ATTESTED_NATIVE_ACCEPTED_SOURCE_CONSISTENT_RESEARCH_ONLY_NO_CONFIRMATION"
    assert result["accepted_event_ledger_independently_replayed"] is True
    assert result["eligible_as_fresh_independent_model_confirmation"] is False
    assert result["source_receipt_timestamps_authenticated"] is False
    assert result["raw_to_29_or_A_feature_values_independently_certified"] is False
    assert len(result["candidate_survival_40_to_110"].split("|")) == 71


def test_declared_manifest_copy_outside_canonical_21_path_fails_closed(accepted, tmp_path):
    root, manifest, a, _, _ = accepted
    forged = tmp_path / "declared_only.json"
    shutil.copyfile(manifest, forged)
    with pytest.raises(RuntimeError, match="canonical manifest path"):
        bridge.score_only(forged, a, root)


def test_event_ledger_rollback_removing_acceptance_fails_closed(accepted):
    root, manifest, a, _, _ = accepted
    ledger = root / "data/raw/full_history_c1_b_shadow_event_v1/EVENT_LEDGER.jsonl"
    rows = ledger.read_text(encoding="utf-8").splitlines()
    assert len(rows) == 2
    ledger.write_text(rows[0] + "\n", encoding="utf-8")
    with pytest.raises(RuntimeError, match="not uniquely durably accepted"):
        bridge.score_only(manifest, a, root)


def test_event_ledger_fork_or_replay_hash_fails_closed(accepted):
    root, manifest, a, _, _ = accepted
    ledger = root / "data/raw/full_history_c1_b_shadow_event_v1/EVENT_LEDGER.jsonl"
    rows = ledger.read_text(encoding="utf-8").splitlines()
    bad = json.loads(rows[1])
    bad["previous_hash"] = "0" * 64
    ledger.write_text(rows[0] + "\n" + json.dumps(bad, sort_keys=True) + "\n", encoding="utf-8")
    with pytest.raises(RuntimeError, match="hash-chain mismatch"):
        bridge.score_only(manifest, a, root)


def test_rehashed_event_ledger_manifest_identity_tamper_still_fails_closed(accepted):
    root, manifest, a, _, _ = accepted
    ledger = root / "data/raw/full_history_c1_b_shadow_event_v1/EVENT_LEDGER.jsonl"
    rewrite_chain(ledger, lambda rows: rows[1].update({"event_manifest_sha256": "0" * 64}))
    with pytest.raises(RuntimeError, match="acceptance identities differ"):
        bridge.score_only(manifest, a, root)


def test_rehashed_model_shadow_run_prediction_mismatch_fails_closed(accepted):
    root, manifest, a, _, _ = accepted
    model_ledger = root / "reports/research/full_history_c1_b_shadow_v1/shadow/LEDGER.jsonl"
    rewrite_chain(model_ledger, lambda rows: rows[1].update({"predictions_sha256": "0" * 64}))
    # Rehashing changes the SHADOW_RUN identity, so the event's original reference
    # must fail before a consumer can bless the altered model ledger.
    with pytest.raises(RuntimeError, match="lacks unique frozen scorer SHADOW_RUN"):
        bridge.score_only(manifest, a, root)


def test_prediction_artifact_tamper_fails_before_a_or_scoring(accepted):
    root, manifest_path, a, _, manifest = accepted
    prediction = root / manifest["prediction_distribution"]["path"]
    prediction.write_bytes(prediction.read_bytes() + b"tamper")
    with pytest.raises(RuntimeError, match="prediction_distribution artifact changed"):
        bridge.score_only(manifest_path, a, root)
