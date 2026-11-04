from __future__ import annotations

import copy
import csv
import gzip
import json
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from scripts.research import produce_event_driven_c1_b_shadow_v1 as producer


ROOT = Path(__file__).resolve().parents[1]
SOURCE_FIXTURE = ROOT / "tests/fixtures/event_driven_source_fixture.json"


def sha(path: Path) -> str:
    import hashlib

    return hashlib.sha256(path.read_bytes()).hexdigest()


def utc(value: datetime) -> str:
    return value.astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def make_event(context: dict, decision: datetime, *, offset_receipt_minutes: int = -1) -> dict:
    source_time = decision - timedelta(minutes=10)
    receipt_time = decision + timedelta(minutes=offset_receipt_minutes)
    event = {
        "schema_version": 1,
        "event_id": "",
        "model_id": "full_history_c1_b_shadow_v1",
        "station": "KATL",
        "event_local_date": (decision + timedelta(minutes=-300)).date().isoformat(),
        "decision_time_utc": utc(decision),
        "feature_builder": {
            "builder_id": "synthetic_fixture_builder_v1",
            "artifact_path": producer.project_relative(Path(producer.__file__)),
            "artifact_bytes": Path(producer.__file__).stat().st_size,
            "artifact_sha256": sha(Path(producer.__file__)),
        },
        "source_receipts": [
            {
                "source_id": "synthetic_obs_1",
                "source_kind": "observation",
                "source_key": "fixture:KATL:test-update-1",
                "artifact_path": SOURCE_FIXTURE.relative_to(ROOT).as_posix(),
                "artifact_bytes": SOURCE_FIXTURE.stat().st_size,
                "artifact_sha256": sha(SOURCE_FIXTURE),
                "local_receipt_time_utc": utc(receipt_time),
                "available_time_utc": utc(receipt_time - timedelta(seconds=1)),
                "observation_time_utc": utc(source_time),
            }
        ],
        "model_input": {
            "max_temp_so_far_f": 58.0,
            "consensus_remaining_max_f": 70.0,
            **{name: 0.0 for name in context["input_fields"][2:]},
        },
        "feature_lineage": {name: ["synthetic_obs_1"] for name in context["input_fields"]},
    }
    event["event_id"] = producer.event_hash(event)
    return event


def test_frozen_model_space_order_and_receipt_gate() -> None:
    context = producer.load_context(producer.DEFAULT_CONFIG)
    assert len(context["input_fields"]) == 31
    decision = datetime.now(timezone.utc).replace(microsecond=0)
    event = make_event(context, decision)
    validated = producer.validate_event(event, context)
    assert validated["decision_time_utc"] == utc(decision)

    late_event = make_event(context, decision, offset_receipt_minutes=1)
    with pytest.raises(producer.ProducerError, match="not locally received"):
        producer.validate_event(late_event, context)


def test_forecast_cycle_must_not_follow_decision_time() -> None:
    context = producer.load_context(producer.DEFAULT_CONFIG)
    decision = datetime(2026, 11, 4, 3, 30, tzinfo=timezone.utc)

    event_at_cycle = make_event(context, decision)
    receipt = event_at_cycle["source_receipts"][0]
    receipt["source_kind"] = "forecast"
    receipt.pop("observation_time_utc")
    receipt["forecast_cycle_time_utc"] = utc(decision)
    event_at_cycle["event_id"] = producer.event_hash(event_at_cycle)
    validated = producer.validate_event(event_at_cycle, context)
    assert validated["decision_time_utc"] == utc(decision)

    event_before_cycle = make_event(context, decision)
    receipt = event_before_cycle["source_receipts"][0]
    receipt["source_kind"] = "forecast"
    receipt.pop("observation_time_utc")
    receipt["forecast_cycle_time_utc"] = utc(decision + timedelta(seconds=1))
    event_before_cycle["event_id"] = producer.event_hash(event_before_cycle)
    with pytest.raises(producer.ProducerError, match="cycle is from after decision time"):
        producer.validate_event(event_before_cycle, context)


def test_event_runner_writes_complete_distributions_and_replays_idempotently(monkeypatch: pytest.MonkeyPatch) -> None:
    context = producer.load_context(producer.DEFAULT_CONFIG)
    model_ledger = context["scorer"].resolve(context["model_config"]["outputs"]["ledger"])
    frozen_ledger_bytes = model_ledger.read_bytes()

    with tempfile.TemporaryDirectory(prefix="event-producer-test-", dir=ROOT / "data") as temp_name:
        temp_root = Path(temp_name)
        inbox = temp_root / "inbox"
        inbox.mkdir(parents=True)
        relative = temp_root.relative_to(ROOT).as_posix()
        context["config"].update({
            "output_root": relative,
            "event_inbox": f"{relative}/inbox",
            "event_inputs": f"{relative}/inputs",
            "event_manifests": f"{relative}/manifests",
            "event_ledger": f"{relative}/EVENT_LEDGER.jsonl",
            "producer_lock": f"{relative}/PRODUCER.lock",
        })

        test_model_ledger = temp_root / "model-ledger.jsonl"
        test_model_ledger.write_bytes(frozen_ledger_bytes)
        test_batches = temp_root / "batches"
        original_loader = context["scorer"].load_freeze

        def isolated_loader(config_path: Path):
            config, manifest, frozen = original_loader(config_path)
            config = copy.deepcopy(config)
            config["outputs"]["ledger"] = str(test_model_ledger)
            config["outputs"]["shadow_batches"] = str(test_batches)
            return config, manifest, frozen

        monkeypatch.setattr(context["scorer"], "load_freeze", isolated_loader)
        context["model_config"]["outputs"]["ledger"] = str(test_model_ledger)
        context["model_config"]["outputs"]["shadow_batches"] = str(test_batches)

        decision = datetime.now(timezone.utc).replace(microsecond=0)
        event = make_event(context, decision)
        event_path = inbox / f"{event['event_id']}.json"
        producer.atomic_write(event_path, producer.canonical_bytes(event))

        first = producer.process_event(event_path, context)
        assert first["status"] == "SHADOW_EVENT_ACCEPTED"
        assert first["fit_performed"] is False
        assert first["model_modified"] is False
        assert first["labels_or_market_data_read"] is False
        prediction_path = producer.resolve_project_path(
            first["prediction_distribution"]["path"], purpose="test prediction"
        )
        with gzip.open(prediction_path, "rt", encoding="utf-8", newline="") as handle:
            rows = list(csv.DictReader(handle))
        assert len(rows) == 1
        row = rows[0]
        assert (row["station"], row["event_local_date"], row["decision_time_utc"]) == (
            "KATL",
            event["event_local_date"],
            event["decision_time_utc"],
        )
        for field in ("parent_survival", "b_survival"):
            probabilities = [float(value) for value in row[field].split("|")]
            assert len(probabilities) == 71
            assert all(0.0 <= value <= 1.0 for value in probabilities)
            assert all(left >= right for left, right in zip(probabilities, probabilities[1:]))

        event_ledger = producer.resolve_project_path(context["config"]["event_ledger"], purpose="test event ledger")
        before = event_ledger.read_bytes()
        replay = producer.process_event(event_path, context)
        assert replay == first
        assert event_ledger.read_bytes() == before
        assert len(test_model_ledger.read_text(encoding="utf-8").splitlines()) == 2

        conflict = make_event(context, decision)
        conflict["model_input"]["max_temp_so_far_f"] = 59.0
        conflict["event_id"] = producer.event_hash(conflict)
        conflict_path = inbox / f"{conflict['event_id']}.json"
        producer.atomic_write(conflict_path, producer.canonical_bytes(conflict))
        with pytest.raises(producer.ProducerError, match="different event payload"):
            producer.process_event(conflict_path, context)
