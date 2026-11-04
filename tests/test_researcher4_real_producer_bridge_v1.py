"""Run genuine committed #21 producer + frozen scorer into #47 supervisor.

All weather inputs, proofs, and outcomes are SYNTHETIC TEMP FIXTURES.
We COPY the exact #21 code/assets into an isolated temporary project root;
never touch its clean branch's live producer/ledger or download anything.
"""
from __future__ import annotations

import importlib.util
import json
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch
from datetime import datetime, timedelta, timezone
from pathlib import Path

TEST_ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(TEST_ROOT/"scripts/research"))
import researcher4_prospective_core_v1 as r4
import score_researcher4_width_prospective_v1 as scorer
import run_researcher4_width_service_v1 as service

UPSTREAM=(TEST_ROOT.parent/"coordination-enforcement-v1/.worktrees/event-driven-c1b-shadow-producer-v1").resolve()
SOURCE_FILES=(
    "scripts/research/produce_event_driven_c1_b_shadow_v1.py",
    "scripts/research/score_full_history_c1_b_shadow_v1.py",
    "reports/research/event_driven_c1_b_shadow_producer_v1/config.json",
    "reports/research/event_driven_c1_b_shadow_producer_v1/EVENT_SCHEMA.json",
    "reports/research/event_driven_c1_b_shadow_producer_v1/frozen_assets/FROZEN_MODEL.json",
    "reports/research/event_driven_c1_b_shadow_producer_v1/frozen_assets/SHADOW_INPUT_SCHEMA.json",
    "reports/research/full_history_c1_b_shadow_v1/config.json",
    "reports/research/full_history_c1_b_shadow_v1/FREEZE_MANIFEST.json",
    "reports/research/full_history_c1_b_shadow_v1/shadow/LEDGER.jsonl",
    "configs/intraday_settlement_window_rules_v1.json",
    "tests/fixtures/event_driven_source_fixture.json",
)


class ActualProducerBridge(unittest.TestCase):
    def setUp(self):
        self.workspace=tempfile.TemporaryDirectory(prefix="r4-real-producer-",ignore_cleanup_errors=True)
        self.addCleanup(self.workspace.cleanup)
        self.root=Path(self.workspace.name)/"project"
        self.runtime=Path(self.workspace.name)/"runtime"
        self.ready_dir=Path(self.workspace.name)/"ready"
        self.outcome_dir=Path(self.workspace.name)/"outcomes"
        self.sources=Path(self.workspace.name)/"outcome_sources"
        self.ready_dir.mkdir()
        for rel in SOURCE_FILES:
            original=UPSTREAM/rel
            if not original.is_file():
                raise RuntimeError(f"upstream clean #21 contract fixture missing: {original}")
            dest=self.root/rel
            dest.parent.mkdir(parents=True,exist_ok=True)
            shutil.copy2(original,dest)
        # Import the actual copied #21 producer, which loads the copied frozen
        # scorer and writes to this disposable project root.
        entry=self.root/"scripts/research/produce_event_driven_c1_b_shadow_v1.py"
        spec=importlib.util.spec_from_file_location("producer_real_cross_component_fixture",entry)
        self.prod=importlib.util.module_from_spec(spec)
        sys.modules[spec.name]=self.prod
        spec.loader.exec_module(self.prod)
        self.ctx=self.prod.load_context(self.prod.DEFAULT_CONFIG)
        self.decision=datetime.now(timezone.utc).replace(microsecond=0)-timedelta(minutes=10)
        self.event=self.producer_event(self.decision)
        self.manifest=self.produce(self.event)

    def producer_event(self,decision:datetime):
        stamp=lambda when:self.prod.utc_text(when)
        raw=self.root/"tests/fixtures/event_driven_source_fixture.json"
        builder=Path(self.prod.__file__)
        data={
            "schema_version":1,"event_id":"",
            "model_id":"full_history_c1_b_shadow_v1",
            "station":"KATL",
            "event_local_date":(decision+timedelta(minutes=-300)).date().isoformat(),
            "decision_time_utc":stamp(decision),
            "feature_builder":{
                "builder_id":"synthetic_exact_committed_producer_fixture",
                "artifact_path":builder.relative_to(self.root).as_posix(),
                "artifact_bytes":builder.stat().st_size,
                "artifact_sha256":r4.hash_file(builder)
            },
            "source_receipts":[{
                "source_id":"synthetic_observation",
                "source_kind":"observation",
                "source_key":"test_fixture_not_real_weather",
                "artifact_path":raw.relative_to(self.root).as_posix(),
                "artifact_bytes":raw.stat().st_size,
                "artifact_sha256":r4.hash_file(raw),
                "local_receipt_time_utc":stamp(decision-timedelta(minutes=2)),
                "available_time_utc":stamp(decision-timedelta(minutes=3)),
                "observation_time_utc":stamp(decision-timedelta(minutes=4))
            }],
            "model_input":{"max_temp_so_far_f":58.0,
                           "consensus_remaining_max_f":70.0,
                           **{f:0.0 for f in self.ctx["input_fields"][2:]}},
            "feature_lineage":{field:["synthetic_observation"] for field in self.ctx["input_fields"]}
        }
        data["event_id"]=self.prod.event_hash(data)
        return data

    def produce(self,event):
        file=self.root/"data/raw/full_history_c1_b_shadow_event_v1/inbox"/f"{event['event_id']}.json"
        self.prod.atomic_write(file,self.prod.canonical_bytes(event))
        output=self.prod.process_event(file,self.ctx)
        self.assertEqual(output["status"],"SHADOW_EVENT_ACCEPTED")
        return self.root/"data/raw/full_history_c1_b_shadow_event_v1/manifests"/f"{event['event_id']}.json"

    def cert(self):
        digest=r4.hash_file(self.manifest)
        ledger=r4.chain_ledger(self.root/"data/raw/full_history_c1_b_shadow_event_v1/EVENT_LEDGER.jsonl",expected_first="GENESIS")
        receipt=r4.hash_bytes(r4.canonical(self.event["source_receipts"]))
        cert={
            "schema_version":1,
            "producer_event_manifest_sha256":digest,
            "producer_event_ledger_entry_hash":ledger[-1]["entry_hash"],
            "source_receipts_sha256":receipt,
            "consumer_ready_time_utc":r4.timestamp(self.decision-timedelta(minutes=1)),
            "builder_output_verified":True,"real_source_verified":True,
            "verified_by":"SYNTHETIC_TEST_ONLY_NOT_AN_INDEPENDENT_SOURCE"
        }
        self.ready_dir.joinpath(self.event["event_id"]+".json").write_bytes(r4.canonical(cert))

    def outcome_cert(self):
        rules=r4.strict_json(r4.RULES)
        station="KATL"
        event_day=self.event["event_local_date"]
        day=datetime.fromisoformat(event_day).date()
        offset=rules["rules"][station]["standard_utc_offset_minutes"]
        finished=datetime.combine(day+timedelta(days=1),datetime.min.time(),tzinfo=timezone.utc)-timedelta(minutes=offset)
        published=max(self.decision+timedelta(hours=2),finished+timedelta(hours=2))
        received=published+timedelta(minutes=5)
        self.outcome_dir.mkdir(parents=True,exist_ok=True)
        self.sources.mkdir(parents=True,exist_ok=True)
        def item(path:Path):
            return {"path":path.relative_to(self.sources).as_posix(),
                    "bytes":path.stat().st_size,"sha256":r4.hash_file(path)}
        raw=self.sources/"raw/cli_fixture.txt"
        raw.parent.mkdir(parents=True,exist_ok=True)
        raw.write_text("SYNTHETIC NWS CLI DAILY MAX 72 F; NO REAL OUTCOME\n",encoding="utf-8")
        source={
            "schema_version":1,"station":station,"event_local_date":event_day,
            "label_f":72.0,"label_kind":"EXACT_SETTLEMENT",
            "first_public_time_utc":r4.timestamp(published),
            "source_received_time_utc":r4.timestamp(received),
            "source_product":rules["rules"][station]["settlement_product"],
            "source_version":"test-v1","measurement_operator":"ASOS_CLI_DAILY_MAX",
            "source_final":True,"raw_source":item(raw)
        }
        parsed=self.sources/"normalized/parsed.json"
        parsed.parent.mkdir(parents=True,exist_ok=True)
        parsed.write_bytes(r4.canonical(source))
        revision=self.sources/"revision/version.txt"
        revision.parent.mkdir(parents=True,exist_ok=True)
        revision.write_text("SYNTHETIC FINAL TEST VERSION\n",encoding="utf-8")
        proof={
            "schema_version":1,"station":station,"event_local_date":event_day,
            "source_product":source["source_product"],"source_version":"test-v1",
            "measurement_operator":source["measurement_operator"],
            "rules_sha256":r4.hash_file(r4.RULES),
            "parsed_source_sha256":r4.hash_file(parsed),
            "raw_source_sha256":r4.hash_file(raw),
            "revision_policy":"FINAL_VERSION_BOUND",
            "revision_evidence":item(revision)
        }
        proof_path=self.sources/"revision/operator.json"
        proof_path.write_bytes(r4.canonical(proof))
        cert={
            **{key:source[key] for key in (
                "schema_version","station","event_local_date","label_f","label_kind",
                "first_public_time_utc","source_received_time_utc","source_product",
                "source_version","measurement_operator","source_final")},
            "source_artifact_path":item(parsed)["path"],
            "source_artifact_bytes":item(parsed)["bytes"],
            "source_artifact_sha256":item(parsed)["sha256"],
            "rules_sha256":r4.hash_file(r4.RULES),
            "independent_verifier":"SYNTHETIC_NOT_AUTHENTIC_SETTLEMENT",
            "operator_proof_path":item(proof_path)["path"],
            "operator_proof_bytes":item(proof_path)["bytes"],
            "operator_proof_sha256":item(proof_path)["sha256"]
        }
        path=self.outcome_dir/"KATL_test_v1.json"
        path.write_bytes(r4.canonical(cert))
        return path, received

    def cycle(self,now,**overrides):
        kwargs={"runtime":self.runtime,"producer_root":self.root,
                "ready_dir":self.ready_dir,"outcome_cert_dir":None,
                "outcome_source_root":None,"now":now}
        kwargs.update(overrides)
        return service.collect_tick(**kwargs)

    def test_producer_to_consumer_real_code_and_restart_capture(self):
        # Genuine #21 process_event + frozen C1/B scorer produced the manifest
        # and source receipts; R4 has not manufactured a B prediction.
        first=self.cycle(self.decision+timedelta(minutes=5))
        self.assertEqual(first["counts"]["WAITING_FOR_READINESS_CERTIFICATE"],1)
        self.assertEqual(first["score_status"],"ACCRUING_NOT_YET_CONFIRMABLE")
        self.assertEqual(len(r4.load_records(self.runtime,"predictions")),0)
        self.cert()
        second=self.cycle(self.decision+timedelta(minutes=6))
        self.assertEqual(second["counts"]["LIVE_FROZEN"],1)
        self.assertEqual(second["accepted_producer_event_count"],1)
        captured=r4.load_records(self.runtime,"predictions")[0]
        self.assertEqual(captured["producer_model_sha256"],self.ctx["freeze_manifest"]["output"]["sha256"])
        self.assertEqual(captured["mode"],"LIVE_AT_CAPTURE")
        self.assertTrue(captured["fresh_source_ready_claimed"])  # synthetic local attestation, not external proof
        # Restart after many days must preserve the *original* UTC capture and
        # original width state; it must not turn a valid record into stale.
        restart=self.cycle(self.decision+timedelta(days=15))
        self.assertEqual(restart["counts"]["ALREADY_FROZEN"],1)
        self.assertEqual(r4.load_records(self.runtime,"predictions")[0],captured)
        self.assertEqual(self.cycle(self.decision+timedelta(days=16))["counts"]["ALREADY_FROZEN"],1)
        self.assertEqual(len(r4.load_records(self.runtime,"predictions")),1)

    def test_stale_restart_records_permanently_ineligible_recovery(self):
        output=self.cycle(self.decision+timedelta(days=2))
        self.assertEqual(output["counts"]["LATE_CAPTURE_UNCONFIRMED"],1)
        frozen=r4.load_records(self.runtime,"predictions")[0]
        self.assertEqual(frozen["mode"],"LATE_RECOVERY_DIAGNOSTIC")
        self.cert()
        # No retroactive readiness can be asserted for a stale recovery.
        again=self.cycle(self.decision+timedelta(days=4))
        self.assertEqual(again["counts"]["ALREADY_FROZEN"],1)
        self.assertEqual(r4.load_records(self.runtime,"predictions")[0]["mode"],
                         "LATE_RECOVERY_DIAGNOSTIC")
        self.assertEqual(scorer.evaluate(self.runtime)["event_quality_counts"]["REPLAY_ONLY"],1)

    def test_bound_producer_rejects_later_identity_drift(self):
        self.cycle(self.decision+timedelta(minutes=5))
        fixture=self.root/"scripts/research/produce_event_driven_c1_b_shadow_v1.py"
        fixture.write_bytes(fixture.read_bytes()+b"\n# modified after binding\n")
        with self.assertRaisesRegex(r4.EvidenceError,"another producer or model version"):
            self.cycle(self.decision+timedelta(minutes=6))

    def test_accepted_producer_event_visible_without_any_capture(self):
        self.cycle(self.decision+timedelta(minutes=3))
        score=scorer.evaluate(self.runtime,now=self.decision+timedelta(minutes=5))
        self.assertEqual(score["raw_accepted_events"],0)
        self.assertEqual(score["confirmation_start_first_full_day"],
                         (self.decision+timedelta(minutes=-300)).date().__add__(timedelta(days=1)).isoformat())

    def test_one_supervisor_recovers_delayed_source_and_scores_exact_paired_forecast(self):
        # Actual #21 event produced at a studied civil-local decision time
        # in a simulated clock context; this is still SYNTHETIC, not fresh.
        yesterday=(datetime.now(timezone.utc).date()-timedelta(days=1))
        self.decision=datetime.combine(yesterday,datetime.min.time(),tzinfo=timezone.utc)+timedelta(hours=15)
        self.event=self.producer_event(self.decision)
        self.manifest=self.produce(self.event)
        self.cert()
        first=self.cycle(self.decision+timedelta(minutes=5))
        self.assertEqual(first["counts"]["LIVE_FROZEN"],1)
        original=[p for p in r4.load_records(self.runtime,"predictions")
                  if p["event_id"]==self.event["event_id"]][0]
        self.assertEqual(original["candidate_status"],"SUPPORTED")
        cert, received=self.outcome_cert()
        second=self.cycle(received+timedelta(minutes=3),
                          outcome_cert_dir=self.outcome_dir,
                          outcome_source_root=self.sources)
        self.assertEqual(second["counts"]["LABEL_CERTIFICATES_PRESENT"],1)
        self.assertNotEqual(second["score_status"],"EVALUATION_INTEGRITY_BLOCKED")
        rows=r4.load_records(self.runtime,"outcomes")
        self.assertEqual(len(rows),1)
        report=scorer.evaluate(self.runtime,now=received+timedelta(minutes=10))
        self.assertEqual(report["exact_settlement_preliminary"]["decisions"],1)
        self.assertIn("EXACT_SETTLEMENT_CANDIDATE_FOR_AUDIT",report["event_quality_counts"])
        self.assertIsNone(report["prospective_metric"])
        self.assertTrue(report["independent_external_verification_pending"])
        # Process restart must re-ingest identical label evidence idempotently.
        again=self.cycle(received+timedelta(days=2),
                         outcome_cert_dir=self.outcome_dir,
                         outcome_source_root=self.sources)
        self.assertEqual(again["counts"]["ALREADY_FROZEN"],2)
        self.assertEqual(len(r4.load_records(self.runtime,"outcomes")),1)

    def test_only_one_writer_can_mutate_one_prospective_runtime(self):
        with service.single_writer(self.runtime):
            with self.assertRaisesRegex(r4.EvidenceError,"another #47 writer"):
                self.cycle(self.decision+timedelta(minutes=3))

    def test_verified_ledgers_built_once_per_cycle_not_per_forecast(self):
        self.cert()
        # Add a second accepted, same-model event in the copied real producer.
        second=self.producer_event(self.decision+timedelta(minutes=1))
        self.produce(second)
        with patch.object(r4,"chain_ledger",wraps=r4.chain_ledger) as checked:
            self.cycle(self.decision+timedelta(minutes=6))
        # Event + C1+B scorer ledgers: one full hash chain each, not one
        # repeated for each event and another for every prediction score.
        self.assertEqual(checked.call_count,2)

    def test_full_score_snapshot_does_not_multiply_with_minute_forecasts(self):
        self.cert()
        first=self.cycle(self.decision+timedelta(minutes=5))
        self.assertTrue(first["full_evaluation_snapshot_persisted"])
        count=lambda:len(list((self.runtime/"evaluations").glob("*.json")))
        self.assertEqual(count(),1)
        new=self.producer_event(self.decision+timedelta(minutes=1))
        self.produce(new)
        next_tick=self.cycle(self.decision+timedelta(minutes=6))
        self.assertFalse(next_tick["full_evaluation_snapshot_persisted"])
        self.assertEqual(count(),1)
        daily=self.cycle(self.decision+timedelta(days=1))
        self.assertTrue(daily["full_evaluation_snapshot_persisted"])
        self.assertEqual(count(),2)

    def test_append_only_producer_ledger_rollback_is_detected_across_restart(self):
        self.cert()
        first=self.cycle(self.decision+timedelta(minutes=5))
        self.assertEqual(first["counts"]["LIVE_FROZEN"],1)
        witness_dir=self.runtime/"ledger_witness"
        self.assertEqual(len(list(witness_dir.glob("*.json"))),1)
        ledger=self.root/"data/raw/full_history_c1_b_shadow_event_v1/EVENT_LEDGER.jsonl"
        genesis=ledger.read_bytes().splitlines(keepends=True)[0]
        ledger.write_bytes(genesis)
        with self.assertRaisesRegex(r4.EvidenceError,"rolled back or forked"):
            self.cycle(self.decision+timedelta(days=1))

    def test_existing_capture_source_tamper_detected_on_daily_restart(self):
        self.cert()
        first=self.cycle(self.decision+timedelta(minutes=5))
        self.assertEqual(first["counts"]["LIVE_FROZEN"],1)
        original=self.root/"tests/fixtures/event_driven_source_fixture.json"
        original.write_bytes(original.read_bytes()+b"\nALTERED_AFTER_CAPTURE")
        with self.assertRaisesRegex(r4.EvidenceError,"artifact missing or mutated"):
            self.cycle(self.decision+timedelta(days=1))

    def test_same_ledger_unchanged_restarts_do_not_create_witness_proliferation(self):
        first=self.cycle(self.decision+timedelta(minutes=5))
        self.assertEqual(first["counts"]["WAITING_FOR_READINESS_CERTIFICATE"],1)
        witness_dir=self.runtime/"ledger_witness"
        first_set=sorted(x.name for x in witness_dir.glob("*.json"))
        self.assertEqual(len(first_set),1)
        for delta in range(1,5):
            self.cycle(self.decision+timedelta(minutes=5+delta))
        self.assertEqual(sorted(x.name for x in witness_dir.glob("*.json")),first_set)


if __name__=="__main__":
    unittest.main()
