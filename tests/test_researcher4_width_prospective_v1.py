"""Contract-level, synthetic-only tests of prospective forecast/outcome boundary.

Tests create disposable stand-in #21 manifests. They do not access the #21
collector, count as prospective observations, or change the frozen model.
"""
from __future__ import annotations

import csv
import gzip
import io
import json
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np

SCRIPTS=Path(__file__).resolve().parents[1]/"scripts/research"
sys.path.insert(0,str(SCRIPTS))
import researcher4_prospective_core_v1 as core
import score_researcher4_width_prospective_v1 as scoring
import shadow_researcher4_online_width_v1 as frozen_shadow


def saved(path:Path,body:dict):
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_bytes(core.canonical(body))
    return path


def artifact(root:Path,rel:str,content:bytes):
    p=root/rel
    p.parent.mkdir(parents=True,exist_ok=True)
    p.write_bytes(content)
    return {"artifact_path":rel,"artifact_bytes":len(content),"artifact_sha256":core.hash_file(p)}


class ProspectiveTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)
        self.prod=self.root/"producer"
        self.runtime=self.root/"runtime"
        self.lroot=self.root/"labelsource"
        frozen_dir=self.prod/"reports/research/event_driven_c1_b_shadow_producer_v1/frozen_assets"
        frozen_dir.mkdir(parents=True,exist_ok=True)
        original=core.strict_json(core.B_MANIFEST)
        for name,contract in (("FROZEN_MODEL.json",original["output"]),
                               ("SHADOW_INPUT_SCHEMA.json",original["input_schema"])):
            source=(core.ROOT/"reports/research/full_history_c1_b_shadow_v1"/name).read_bytes()
            # The existing repo checkout normalizes a final CRLF to LF.
            source=source[:-1]+b"\r\n"
            assert len(source)==contract["bytes"] and core.hash_bytes(source)==contract["sha256"]
            (frozen_dir/name).write_bytes(source)
        upstream=(core.ROOT.parent/"coordination-enforcement-v1/.worktrees/event-driven-c1b-shadow-producer-v1")
        for relative in core.PRODUCER_FILES.values():
            target=self.prod/relative
            target.parent.mkdir(parents=True,exist_ok=True)
            shutil.copy2(upstream/relative,target)
        self.decision=datetime(2026,11,5,18,0,tzinfo=timezone.utc)
        self.at=self.decision+timedelta(minutes=15)
        self.manifest,self.ready=self.make_forecast()

    def make_forecast(self,decision=None,station="KATL",corrupt_receipt=False,):
        now=decision or self.decision
        at=lambda mins:core.timestamp(now+timedelta(minutes=mins))
        builder=artifact(self.prod,"scripts/research/synthetic_builder_fixture.py",b"# synthetic only\n")
        builder={"builder_id":"test_fixture_only",**builder}
        source=artifact(self.prod,"data/raw/test_metar.txt",b"synthetic METAR fixture\n")
        receipt={"source_id":"metar","source_kind":"observation","source_key":"synthetic_station",
                 **source,"local_receipt_time_utc":at(1 if corrupt_receipt else -10),
                 "observation_time_utc":at(-15)}
        input_schema=core.strict_json(core.INPUT_SCHEMA)
        feature_names=["max_temp_so_far_f","consensus_remaining_max_f",
                       *input_schema["ordered_model_feature_columns"]]
        vals={f:0. for f in feature_names}
        vals["max_temp_so_far_f"]=78.
        vals["consensus_remaining_max_f"]=85.
        event={
            "schema_version":1,"model_id":"full_history_c1_b_shadow_v1",
            "station":station,"event_local_date":now.date().isoformat(),
            "decision_time_utc":core.timestamp(now),
            "feature_builder":builder,"source_receipts":[receipt],
            "model_input":vals,"feature_lineage":{f:["metar"] for f in feature_names}
        }
        eid=core.hash_bytes(core.canonical(event))
        event["event_id"]=eid
        event_path=saved(self.prod/f"data/raw/full_history_c1_b_shadow_event_v1/inbox/{eid}.json",event)
        input_field=["station","event_local_date","decision_time_utc",*feature_names]
        buf=io.StringIO(newline="")
        w=csv.DictWriter(buf,fieldnames=input_field,lineterminator="\n")
        w.writeheader()
        w.writerow({**{k:event[k] for k in input_field[:3]},**vals})
        inp=artifact(self.prod,f"data/raw/full_history_c1_b_shadow_event_v1/model_inputs/{eid}.csv",buf.getvalue().encode())
        fixed=core.strict_json(core.B_MANIFEST)
        model=core.strict_json(self.prod/"reports/research/event_driven_c1_b_shadow_producer_v1/frozen_assets/FROZEN_MODEL.json")
        def forecast_arm(which):
            arm=model["stations"][station][which]
            mdl=arm["ridge_model"]
            vector=np.asarray([vals[x] for x in arm["feature_names"]],dtype=float)
            normalized=(vector-np.asarray(mdl["means"]))/np.asarray(mdl["scales"])
            correction=float(np.clip(mdl["intercept"]+normalized@np.asarray(mdl["coefficients"]),-8.,8.))
            location=max(vals["max_temp_so_far_f"],max(vals["max_temp_so_far_f"],vals["consensus_remaining_max_f"])+correction)
            return correction,location,arm["scale_f"]
        pc,pl,ps=forecast_arm("baseline")
        bc,bl,bs=forecast_arm("B")
        f=io.StringIO(newline="")
        fields=["station","event_local_date","decision_time_utc","operator_base_location_f",
                "max_temp_so_far_f","parent_residual_correction_f","b_residual_correction_f",
                "parent_location_f","b_location_f","parent_scale_f","b_scale_f",
                "parent_survival","b_survival"]
        w=csv.DictWriter(f,fieldnames=fields,lineterminator="\n")
        w.writeheader()
        w.writerow({
            "station":station,"event_local_date":event["event_local_date"],
            "decision_time_utc":event["decision_time_utc"],
            "operator_base_location_f":85.,"max_temp_so_far_f":78.,
            "parent_residual_correction_f":f"{pc:.10f}",
            "b_residual_correction_f":f"{bc:.10f}",
            "parent_location_f":f"{pl:.10f}","b_location_f":f"{bl:.10f}",
            "parent_scale_f":f"{ps:.10f}","b_scale_f":f"{bs:.10f}",
            "parent_survival":"|".join(f"{v:.10f}" for v in core.logistic(pl,ps)),
            "b_survival":"|".join(f"{v:.10f}" for v in core.logistic(bl,bs))
        })
        pred=self.prod/f"reports/research/full_history_c1_b_shadow_v1/shadow/batches/{eid}/predictions.csv.gz"
        pred.parent.mkdir(parents=True,exist_ok=True)
        with pred.open("wb") as raw:
            with gzip.GzipFile(fileobj=raw,filename="",mode="wb",mtime=0) as gz:
                gz.write(f.getvalue().encode())
        pred_ref={"path":pred.relative_to(self.prod).as_posix(),
                  "bytes":pred.stat().st_size,"sha256":core.hash_file(pred)}
        batch=saved(pred.parent/"manifest.json",{
            "schema_version":1,"status":"SHADOW_NO_REFIT",
            "input":{"path":str(self.prod/inp["artifact_path"]),"sha256":inp["artifact_sha256"],"bytes":inp["artifact_bytes"]},
            "predictions":{"sha256":pred_ref["sha256"],"path":str(pred),"bytes":pred_ref["bytes"]},
            "frozen_model_sha256":fixed["output"]["sha256"],
            "scorer_sha256":fixed["shadow_scorer_sha256"],
            "rows":1,"unique_keys":1,"labels_or_market_data_read":False,"fit_performed":False})
        batch_ref={"path":batch.relative_to(self.prod).as_posix(),
                   "bytes":batch.stat().st_size,"sha256":core.hash_file(batch)}
        manifest={
            "schema_version":1,"status":"SHADOW_EVENT_ACCEPTED","experiment_id":"event_driven_c1_b_shadow_producer_v1",
            "event_id":eid,"event_json_path":event_path.relative_to(self.prod).as_posix(),
            "event_json_sha256":core.hash_file(event_path),
            "decision_key":{"station":station,"event_local_date":event["event_local_date"],
                            "decision_time_utc":event["decision_time_utc"]},
            "source_receipts":[receipt],"feature_builder":builder,
            "canonical_model_input":{"path":inp["artifact_path"],"bytes":inp["artifact_bytes"],"sha256":inp["artifact_sha256"]},
            "shadow_batch_manifest":batch_ref,"prediction_distribution":pred_ref,
            "frozen_model_sha256":fixed["output"]["sha256"],
            "freeze_manifest_sha256":core.hash_file(core.B_MANIFEST),
            "settlement_window_rules_sha256":core.hash_file(core.RULES),
            "frozen_scorer_sha256":fixed["shadow_scorer_sha256"],
            "labels_or_market_data_read":False,"fit_performed":False
        }
        model_ledger=self.prod/"reports/research/full_history_c1_b_shadow_v1/shadow/LEDGER.jsonl"
        root_ledger=self.prod/"data/raw/full_history_c1_b_shadow_event_v1/EVENT_LEDGER.jsonl"
        def append_chain(path,first,payload):
            path.parent.mkdir(parents=True,exist_ok=True)
            prior=[json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()] if path.exists() else []
            if not prior:
                if first=="FREEZE":
                    genesis=json.loads((core.ROOT/"reports/research/full_history_c1_b_shadow_v1/shadow/LEDGER.jsonl").read_text(encoding="utf-8").splitlines()[0])
                else:
                    genesis={"sequence":0,"entry_type":first,"previous_hash":None,
                             "freeze_manifest_sha256":core.hash_file(core.B_MANIFEST),
                             "frozen_model_sha256":fixed["output"]["sha256"],
                             "input_schema_sha256":fixed["input_schema"]["sha256"],
                             "settlement_window_rules_sha256":core.hash_file(core.RULES),
                             **{k:core.hash_file(self.prod/v) for k,v in core.PRODUCER_FILES.items()}}
                    genesis["entry_hash"]=core.hash_bytes(core.canonical(genesis))
                prior=[genesis]
            entry={"sequence":len(prior),"previous_hash":prior[-1]["entry_hash"],**payload}
            entry["entry_hash"]=core.hash_bytes(core.canonical(entry))
            prior.append(entry)
            path.write_bytes(b"".join(core.canonical(row) for row in prior))
            return entry
        run=append_chain(model_ledger,"FREEZE",{
            "entry_type":"SHADOW_RUN","input_sha256":inp["artifact_sha256"],
            "predictions_sha256":pred_ref["sha256"],"model_sha256":fixed["output"]["sha256"],
            "scorer_sha256":fixed["shadow_scorer_sha256"]})
        manifest["model_shadow_ledger_entry_hash"]=run["entry_hash"]
        path=saved(self.prod/f"data/raw/full_history_c1_b_shadow_event_v1/manifests/{eid}.json",manifest)
        producer_entry=append_chain(root_ledger,"GENESIS",{
            "entry_type":"SHADOW_EVENT","event_id":eid,
            "station":station,"event_local_date":event["event_local_date"],
            "decision_time_utc":event["decision_time_utc"],
            "event_manifest_sha256":core.hash_file(path),
            "input_sha256":inp["artifact_sha256"],"predictions_sha256":pred_ref["sha256"],
            "model_shadow_ledger_entry_hash":run["entry_hash"]})
        ready=saved(self.root/f"readiness/{eid}.json",{
            "schema_version":1,"producer_event_manifest_sha256":core.hash_file(path),
            "source_receipts_sha256":core.hash_bytes(core.canonical([receipt])),
            "producer_event_ledger_entry_hash":producer_entry["entry_hash"],
            "consumer_ready_time_utc":at(-2),"builder_output_verified":True,
            "real_source_verified":True,"verified_by":"synthetic_test_fixture_only"
        })
        return path,ready

    def make_label(self,station="KATL",kind="EXACT_SETTLEMENT",source_version="v1",value=86,
                   public=None):
        e_date=self.decision.date().isoformat()
        raw=artifact(self.lroot,f"labels/{station}_{kind}_{source_version}_raw.txt",f"synthetic maximum {value}".encode())
        rules=core.strict_json(core.RULES)
        first=public or datetime(2026,11,7,1,0,tzinfo=timezone.utc)
        parsed={
            "schema_version":1,"station":station,"event_local_date":e_date,
            "label_f":value,"label_kind":kind,
            "first_public_time_utc":core.timestamp(first),
            "source_received_time_utc":core.timestamp(first+timedelta(minutes=5)),
            "source_product":rules["rules"][station]["settlement_product"] if kind=="EXACT_SETTLEMENT" else "ACIS proxy",
            "source_version":source_version,
            "measurement_operator":"ASOS_CLI_DAILY_MAX" if kind=="EXACT_SETTLEMENT" else "ACIS_DAILY_MAX_PROXY",
            "source_final":True,"raw_source":{"path":raw["artifact_path"],"bytes":raw["artifact_bytes"],
                                                "sha256":raw["artifact_sha256"]}
        }
        sample=artifact(self.lroot,f"labels/{station}_{kind}_{source_version}_parsed.json",core.canonical(parsed))
        row={
            "schema_version":1,"station":station,"event_local_date":e_date,
            "label_f":value,"label_kind":kind,
            "source_artifact_path":sample["artifact_path"],
            "source_artifact_bytes":sample["artifact_bytes"],
            "source_artifact_sha256":sample["artifact_sha256"],
            "first_public_time_utc":parsed["first_public_time_utc"],
            "source_received_time_utc":parsed["source_received_time_utc"],
            "source_product":parsed["source_product"],
            "source_version":parsed["source_version"],
            "measurement_operator":parsed["measurement_operator"],
            "source_final":True,"rules_sha256":core.hash_file(core.RULES),
            "independent_verifier":"synthetic test fixture",
            "operator_proof_path":None,"operator_proof_bytes":None,"operator_proof_sha256":None
        }
        if kind=="EXACT_SETTLEMENT":
            revision=artifact(self.lroot,f"revision/{station}_{source_version}.txt",
                              f"synthetic final revision {source_version}".encode())
            proof={
                "schema_version":1,"station":station,"event_local_date":e_date,
                "source_product":row["source_product"],"source_version":source_version,
                "measurement_operator":row["measurement_operator"],"rules_sha256":row["rules_sha256"],
                "parsed_source_sha256":sample["artifact_sha256"],"raw_source_sha256":raw["artifact_sha256"],
                "revision_policy":"FINAL_VERSION_BOUND",
                "revision_evidence":{"path":revision["artifact_path"],"bytes":revision["artifact_bytes"],
                                     "sha256":revision["artifact_sha256"]}
            }
            verified=artifact(self.lroot,f"revision/{station}_{source_version}_operator.json",core.canonical(proof))
            row.update({"operator_proof_path":verified["artifact_path"],
                        "operator_proof_bytes":verified["artifact_bytes"],
                        "operator_proof_sha256":verified["artifact_sha256"]})
        return saved(self.root/f"certs/{station}_{kind}_{source_version}.json",row),first

    def capture(self,mode="live",manifest=None,ready=None,now=None):
        return core.capture(self.prod,manifest or self.manifest,self.runtime,mode=mode,
                            ready_cert=ready if ready is not None else self.ready,
                            now=now or self.at)

    def test_live_forecast_frozen_before_label_and_idempotent(self):
        forecast=self.capture()
        self.assertEqual(forecast["candidate_status"],"SUPPORTED")
        self.assertTrue(forecast["fresh_source_ready_claimed"])
        # Independent equivalence with the already-frozen #45 adapter.
        state=core.strict_json(core.STATE)
        matched=frozen_shadow.apply_one({
            "station":forecast["station"],"event_local_date":forecast["event_local_date"],
            "decision_time_utc":forecast["decision_time_utc"],
            "b_location_f":forecast["b_location_f"],"b_scale_f":forecast["b_scale_f"],
            "b_survival":"|".join(f"{x:.10f}" for x in forecast["b_survival"])
        },state)
        np.testing.assert_allclose(
            forecast["candidate_survival"],
            [float(x) for x in matched["candidate_survival"].split("|")],
            atol=5e-11,rtol=0)
        self.assertEqual(self.capture(),forecast)
        self.assertEqual(scoring.evaluate(self.runtime)["status"],"ACCRUING_NOT_YET_CONFIRMABLE")
        label,first=self.make_label()
        core.ingest_outcome(label,self.lroot,self.runtime,now=first+timedelta(hours=1))
        score=scoring.evaluate(self.runtime)
        self.assertEqual(score["event_quality_counts"]["EXACT_SETTLEMENT_CANDIDATE_FOR_AUDIT"],1)
        self.assertEqual(score["complete_date_count"],0) # only one of eight stations
        self.assertEqual(score["exact_settlement_preliminary"]["decisions"],1)
        self.assertIsNone(score["prospective_metric"])
        self.assertEqual(scoring.evaluate(self.runtime),score)

    def test_manifest_without_durable_producer_ledger_acceptance_rejected(self):
        ledger=self.prod/"data/raw/full_history_c1_b_shadow_event_v1/EVENT_LEDGER.jsonl"
        lines=ledger.read_text(encoding="utf-8").splitlines()
        ledger.write_text(lines[0]+"\n",encoding="utf-8")
        with self.assertRaisesRegex(core.EvidenceError,"not durably accepted"):
            self.capture()

    def test_pure_model_center_reconstruction_rejects_wrong_location(self):
        event=core.strict_json(core.within(self.prod,
            core.strict_json(self.manifest)["event_json_path"]))
        model,_=core.verified_frozen_assets(self.prod)
        entry={"parent_location_f":"86.0","parent_residual_correction_f":"0",
               "parent_scale_f":str(model["stations"]["KATL"]["baseline"]["scale_f"]),
               "parent_survival":"|".join(str(x) for x in core.logistic(86,1)),
               "b_location_f":"86.0","b_residual_correction_f":"0",
               "b_scale_f":str(model["stations"]["KATL"]["B"]["scale_f"]),
               "b_survival":"|".join(str(x) for x in core.logistic(86,1))}
        with self.assertRaisesRegex(core.EvidenceError,"cannot be reconstructed"):
            core.reconstruct_frozen_centers(event,model,entry)

    def test_stale_live_capture_rejected_and_replay_remains_excluded(self):
        with self.assertRaisesRegex(core.EvidenceError,"stale"):
            self.capture(now=self.decision+timedelta(hours=3))
        record=self.capture(mode="replay",now=self.decision+timedelta(days=14))
        self.assertEqual(record["mode"],"REPLAY_DIAGNOSTIC")
        label,first=self.make_label()
        core.ingest_outcome(label,self.lroot,self.runtime,now=first+timedelta(hours=1))
        score=scoring.evaluate(self.runtime)
        self.assertEqual(score["event_quality_counts"]["REPLAY_ONLY"],1)
        self.assertEqual(score["exact_settlement_preliminary"]["decisions"],0)

    def test_forecast_artifact_mutation_and_conflicting_decision_key_fail(self):
        self.capture()
        self.manifest.write_text(self.manifest.read_text(encoding="utf-8")+" ",encoding="utf-8")
        with self.assertRaises(core.EvidenceError):
            self.capture()
        self.assertEqual(len(core.load_records(self.runtime,"predictions")),1)

    def test_future_source_receipt_rejected_before_writing(self):
        manifest,cert=self.make_forecast(corrupt_receipt=True)
        with self.assertRaisesRegex(core.EvidenceError,"after decision"):
            self.capture(manifest=manifest,ready=cert)
        self.assertEqual(len(core.load_records(self.runtime,"predictions")),0)

    def test_offgrid_event_is_recorded_but_not_scored(self):
        decision=self.decision+timedelta(minutes=7)
        manifest,cert=self.make_forecast(decision=decision)
        p=self.capture(manifest=manifest,ready=cert,now=decision+timedelta(minutes=7))
        self.assertEqual(p["candidate_status"],"OUT_OF_SUPPORT")
        self.assertIsNone(p["candidate_survival"])
        label,first=self.make_label()
        core.ingest_outcome(label,self.lroot,self.runtime,now=first+timedelta(hours=1))
        self.assertEqual(scoring.evaluate(self.runtime)["event_quality_counts"]["OUT_OF_SUPPORT"],1)

    def test_final_revisions_cannot_silently_change_a_label(self):
        self.capture()
        label,first=self.make_label()
        core.ingest_outcome(label,self.lroot,self.runtime,now=first+timedelta(hours=1))
        other,_=self.make_label(source_version="v2",value=90)
        core.ingest_outcome(other,self.lroot,self.runtime,now=first+timedelta(hours=1))
        output=scoring.evaluate(self.runtime)
        self.assertEqual(output["event_quality_counts"]["OUTCOME_VERSION_CONFLICT"],1)
        self.assertEqual(output["exact_settlement_preliminary"]["decisions"],0)

    def test_replay_proxy_does_not_poison_valid_live_exact_label(self):
        self.capture()
        exact,t=self.make_label()
        core.ingest_outcome(exact,self.lroot,self.runtime,now=t+timedelta(hours=1))
        proxy,_=self.make_label(kind="ACIS_PROXY")
        core.ingest_outcome(proxy,self.lroot,self.runtime,mode="replay",now=t+timedelta(hours=1))
        result=scoring.evaluate(self.runtime)
        self.assertEqual(result["event_quality_counts"]["EXACT_SETTLEMENT_CANDIDATE_FOR_AUDIT"],1)

    def test_normalized_extraction_value_cannot_diverge_from_certificate(self):
        certificate,t=self.make_label()
        document=core.strict_json(certificate)
        document["label_f"]=document["label_f"]+10
        certificate.write_bytes(core.canonical(document))
        with self.assertRaisesRegex(core.EvidenceError,"not derived from normalized source"):
            core.ingest_outcome(certificate,self.lroot,self.runtime,now=t+timedelta(hours=1))

    def test_delayed_outcome_raw_bytes_mutated_before_scoring(self):
        self.capture()
        certificate,t=self.make_label()
        core.ingest_outcome(certificate,self.lroot,self.runtime,now=t+timedelta(hours=1))
        raw=self.lroot/"labels/KATL_EXACT_SETTLEMENT_v1_raw.txt"
        raw.write_bytes(b"tampered")
        with self.assertRaisesRegex(core.EvidenceError,"raw label evidence modified"):
            scoring.evaluate(self.runtime)

    def test_asof_status_phase_change_makes_new_immutable_snapshot(self):
        self.capture()
        first=scoring.evaluate(self.runtime,now=self.decision+timedelta(days=2))
        second=scoring.evaluate(self.runtime,now=self.decision+timedelta(days=120))
        self.assertEqual(first["status"],"ACCRUING_NOT_YET_CONFIRMABLE")
        self.assertEqual(second["status"],"COVERAGE_NO_GO")
        self.assertNotEqual(first["input_set_sha256"],second["input_set_sha256"])
        self.assertEqual(len(core.load_records(self.runtime,"evaluations")),2)

    def test_missing_accepted_producer_event_blocks_station_day_completeness(self):
        self.capture()
        other=self.decision+timedelta(minutes=15)
        self.make_forecast(decision=other)
        accepted,_=scoring.accepted_daytime_events(core.load_records(self.runtime,"predictions"))
        self.assertEqual(len(accepted),2)
        certificate,t=self.make_label()
        core.ingest_outcome(certificate,self.lroot,self.runtime,now=t+timedelta(hours=1))
        result=scoring.evaluate(self.runtime)
        # The initial partial date is intentionally excluded from the 90-day
        # full-day window; its full accepted-event universe still has 2 keys.
        self.assertEqual(result["all_producer_accepted_daytime_event_count"],2)
        self.assertEqual(result["complete_date_count"],0)

    def test_acis_is_diagnostic_and_never_exact_settlement(self):
        self.capture()
        label,first=self.make_label(kind="ACIS_PROXY")
        core.ingest_outcome(label,self.lroot,self.runtime,now=first+timedelta(hours=1))
        scored=scoring.evaluate(self.runtime)
        self.assertEqual(scored["event_quality_counts"]["ACIS_PROXY_DIAGNOSTIC"],1)
        self.assertEqual(scored["proxy_diagnostic"]["decisions"],1)
        self.assertEqual(scored["exact_settlement_preliminary"]["decisions"],0)

    def test_station_with_new_exact_operator_proof_can_be_recorded_for_audit(self):
        manifest,ready=self.make_forecast(station="KAUS")
        self.capture(manifest=manifest,ready=ready)
        label,first=self.make_label(station="KAUS")
        core.ingest_outcome(label,self.lroot,self.runtime,now=first+timedelta(hours=1))
        result=scoring.evaluate(self.runtime)
        self.assertEqual(result["event_quality_counts"]["EXACT_SETTLEMENT_CANDIDATE_FOR_AUDIT"],1)
        self.assertEqual(result["exact_settlement_preliminary"]["decisions"],1)

    def test_frozen_source_mutation_detected_after_delayed_label(self):
        self.capture()
        label,first=self.make_label()
        core.ingest_outcome(label,self.lroot,self.runtime,now=first+timedelta(hours=1))
        source=self.prod/"data/raw/test_metar.txt"
        source.write_bytes(b"changed after accepted event")
        with self.assertRaisesRegex(core.EvidenceError,"source evidence artifact missing or mutated"):
            scoring.evaluate(self.runtime)

    def test_missing_consumer_ready_certificate_is_not_qualified(self):
        p=core.capture(self.prod,self.manifest,self.runtime,mode="live",now=self.at)
        self.assertFalse(p["fresh_source_ready_claimed"])
        label,first=self.make_label()
        core.ingest_outcome(label,self.lroot,self.runtime,now=first+timedelta(hours=1))
        result=scoring.evaluate(self.runtime)
        self.assertEqual(result["event_quality_counts"]["SOURCE_READINESS_UNVERIFIED"],1)

    def test_invalid_label_publication_pre_climate_end_fails_closed(self):
        label,first=self.make_label(public=self.decision-timedelta(hours=1))
        with self.assertRaisesRegex(core.EvidenceError,"before full fixed-LST"):
            core.ingest_outcome(label,self.lroot,self.runtime,now=self.decision+timedelta(days=5))

    def test_conflict_on_same_source_version_is_rejected(self):
        a,first=self.make_label()
        core.ingest_outcome(a,self.lroot,self.runtime,now=first+timedelta(hours=1))
        changed,_=self.make_label(value=90)
        with self.assertRaisesRegex(core.EvidenceError,"revision or conflict"):
            core.ingest_outcome(changed,self.lroot,self.runtime,now=first+timedelta(hours=1))

    def test_75_date_prospective_metric_is_paired_and_not_auto_promoted(self):
        # Purely synthetic weather outcomes; not a valid fresh confirmation.
        rows=[]
        for station in core.STATIONS:
            for i in range(75):
                x=core.logistic(85,1.0)
                y=core.logistic(85,0.8)
                rows.append({
                    "station":station,"event_local_date":(self.decision.date()+timedelta(days=i)).isoformat(),
                    "decision_time_utc":core.timestamp(self.decision+timedelta(days=i)),
                    "band":"2","label_f":85.,"b_location_f":85.,
                    "b_scale_f":1.,"candidate_scale_f":.8,
                    "b_crps_f":float(np.square(x-(85>=core.GRID)).sum()),
                    "candidate_crps_f":float(np.square(y-(85>=core.GRID)).sum()),
                    "delta_crps_f":float(np.square(y-(85>=core.GRID)).sum()-np.square(x-(85>=core.GRID)).sum()),
                    "b_50pct_covered":True,"candidate_50pct_covered":True,
                    "b_90pct_covered":True,"candidate_90pct_covered":True,
                    "b_pit":.5,"candidate_pit":.5,
                    "b_abs_center_error_f":0.,"candidate_abs_center_error_f":0.
                })
        conf=scoring.final_metric(rows,core.load_policy()[0])
        self.assertEqual(conf["stations_improved"],8)
        self.assertTrue(conf["weather_score_gate_pass"])
        self.assertEqual(conf["verdict"],"METRIC_PASS_PENDING_INDEPENDENT_SOURCE_AUDIT")

    def test_full_75_date_confirmation_waits_for_horizon_and_requires_coverage(self):
        # The evaluation route itself must be exercised, not only final_metric.
        first=self.decision.date()
        forecasts=[]
        accepted={}
        labels=[]
        paired={}
        for i in range(76):
            day=(first+timedelta(days=i)).isoformat()
            for station in core.STATIONS:
                clock=core.timestamp(self.decision+timedelta(days=i))
                key=(station,day,clock)
                accepted[key]=True
                pred={"station":station,"event_local_date":day,
                      "decision_time_utc":clock,
                      "record_hash":core.hash_bytes(core.canonical(key)),
                      "mode":"LIVE_AT_CAPTURE","fresh_source_ready_claimed":True,
                      "candidate_status":"SUPPORTED"}
                forecasts.append(pred)
                if i==0:
                    continue
                label={"station":station,"event_local_date":day,"label_kind":"EXACT_SETTLEMENT",
                       "record_hash":core.hash_bytes(core.canonical(("label",*key)))}
                labels.append(label)
                paired[key]={
                    "station":station,"event_local_date":day,
                    "decision_time_utc":clock,"band":"1",
                    "b_crps_f":1.0,"candidate_crps_f":0.95,
                    "delta_crps_f":-.05,"b_90pct_covered":True,
                    "candidate_90pct_covered":True,
                    "b_50pct_covered":True,"candidate_50pct_covered":True,
                    "b_pit":.5,"candidate_pit":.5,
                    "b_abs_center_error_f":0.,"candidate_abs_center_error_f":0.
                    ,"capture_record_hash":pred["record_hash"],
                    "outcome_record_hash":label["record_hash"],
                    "outcome_source_received_time_utc":core.timestamp(
                        self.decision+timedelta(days=i+1)),
                    "outcome_first_public_time_utc":core.timestamp(
                        self.decision+timedelta(days=i+1,minutes=-5)),
                    "outcome_source_version":"synthetic-test"
                }
        def fake_load(_runtime,category):
            return forecasts if category=="predictions" else labels if category=="outcomes" else []
        def fake_classification(pred,source,_rules,index=None):
            return ("EXACT_SETTLEMENT_CANDIDATE_FOR_AUDIT",source[0]) if source else ("OUTCOME_MISSING",None)
        later=self.decision+timedelta(days=106)
        with patch.object(scoring,"load_records",side_effect=fake_load), \
             patch.object(scoring,"paired_classification",side_effect=fake_classification), \
             patch.object(scoring,"paired_scores",side_effect=lambda pred,label:paired[(pred["station"],pred["event_local_date"],pred["decision_time_utc"])]), \
             patch.object(scoring,"accepted_daytime_events",return_value=(accepted,sorted({r["event_local_date"] for r in forecasts}))):
            early=scoring.evaluate(self.runtime,now=self.decision+timedelta(days=40))
            self.assertEqual(early["status"],"ACCRUING_NOT_YET_CONFIRMABLE")
            self.assertIsNone(early["prospective_metric"])
            preview=scoring.evaluate(self.runtime,now=later,persist=False)
            self.assertEqual(preview["status"],"FINALIZATION_SNAPSHOT_REQUIRED")
            self.assertFalse((self.runtime/"control/final_cohort_lock.json").exists())
            result=scoring.evaluate(self.runtime,now=later)
            self.assertEqual(result["complete_date_count"],75)
            self.assertEqual(result["status"],"METRIC_PASS_REQUIRES_INDEPENDENT_SOURCE_CONFIRMATION")
            self.assertTrue(result["prospective_metric"]["weather_score_gate_pass"])
            self.assertTrue(result["independent_external_verification_pending"])
            # A source-accepted update with no R4 capture invalidates one day.
            forecasts.pop()
            incomplete=scoring.evaluate(self.runtime,now=later)
            self.assertEqual(incomplete["status"],"FROZEN_COHORT_CHANGED_AFTER_FINALIZATION_NO_GO")
            self.assertEqual(incomplete["complete_date_count"],74)
            self.assertTrue(incomplete["final_cohort_reselection_or_revision_conflict"])


if __name__=="__main__":
    unittest.main()
