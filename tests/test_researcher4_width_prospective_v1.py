"""Contract-level, synthetic-only tests of prospective forecast/outcome boundary.

Tests create disposable stand-in #21 manifests. They do not access the #21
collector, count as prospective observations, or change the frozen model.
"""
from __future__ import annotations

import csv
import gzip
import io
import json
import sys
import tempfile
import unittest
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
        f=io.StringIO(newline="")
        fields=["station","event_local_date","decision_time_utc","b_location_f","b_scale_f",
                "parent_survival","b_survival"]
        w=csv.DictWriter(f,fieldnames=fields,lineterminator="\n")
        w.writeheader()
        location=85.;scale=1.25
        w.writerow({
            "station":station,"event_local_date":event["event_local_date"],
            "decision_time_utc":event["decision_time_utc"],"b_location_f":location,"b_scale_f":scale,
            "parent_survival":"|".join(f"{v:.10f}" for v in core.logistic(location,1.4)),
            "b_survival":"|".join(f"{v:.10f}" for v in core.logistic(location,scale))
        })
        pred=self.prod/f"reports/research/full_history_c1_b_shadow_v1/shadow/batches/{eid}/predictions.csv.gz"
        pred.parent.mkdir(parents=True,exist_ok=True)
        with pred.open("wb") as raw:
            with gzip.GzipFile(fileobj=raw,filename="",mode="wb",mtime=0) as gz:
                gz.write(f.getvalue().encode())
        pred_ref={"path":pred.relative_to(self.prod).as_posix(),
                  "bytes":pred.stat().st_size,"sha256":core.hash_file(pred)}
        batch=saved(pred.parent/"manifest.json",{"predictions":{"sha256":pred_ref["sha256"],"path":str(pred)}})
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
        path=saved(self.prod/f"data/raw/full_history_c1_b_shadow_event_v1/manifests/{eid}.json",manifest)
        ready=saved(self.root/f"readiness/{eid}.json",{
            "schema_version":1,"producer_event_manifest_sha256":core.hash_file(path),
            "source_receipts_sha256":core.hash_bytes(core.canonical([receipt])),
            "consumer_ready_time_utc":at(-2),"builder_output_verified":True,
            "real_source_verified":True,"verified_by":"synthetic_test_fixture_only"
        })
        return path,ready

    def make_label(self,station="KATL",kind="EXACT_SETTLEMENT",source_version="v1",value=86,
                   public=None):
        e_date=self.decision.date().isoformat()
        sample=artifact(self.lroot,f"labels/{station}_{source_version}.txt",f"synthetic maximum {value}".encode())
        rules=core.strict_json(core.RULES)
        first=public or datetime(2026,11,7,1,0,tzinfo=timezone.utc)
        row={
            "schema_version":1,"station":station,"event_local_date":e_date,
            "label_f":value,"label_kind":kind,
            "source_artifact_path":sample["artifact_path"],
            "source_artifact_bytes":sample["artifact_bytes"],
            "source_artifact_sha256":sample["artifact_sha256"],
            "first_public_time_utc":core.timestamp(first),
            "source_received_time_utc":core.timestamp(first+timedelta(minutes=5)),
            "source_product":rules["rules"][station]["settlement_product"] if kind=="EXACT_SETTLEMENT" else "ACIS proxy",
            "source_version":source_version,
            "measurement_operator":"ASOS_CLI_DAILY_MAX" if kind=="EXACT_SETTLEMENT" else "ACIS_DAILY_MAX_PROXY",
            "source_final":True,"rules_sha256":core.hash_file(core.RULES),
            "independent_verifier":"synthetic test fixture"
        }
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

    def test_acis_is_diagnostic_and_never_exact_settlement(self):
        self.capture()
        label,first=self.make_label(kind="ACIS_PROXY")
        core.ingest_outcome(label,self.lroot,self.runtime,now=first+timedelta(hours=1))
        scored=scoring.evaluate(self.runtime)
        self.assertEqual(scored["event_quality_counts"]["ACIS_PROXY_DIAGNOSTIC"],1)
        self.assertEqual(scored["proxy_diagnostic"]["decisions"],1)
        self.assertEqual(scored["exact_settlement_preliminary"]["decisions"],0)

    def test_station_with_unresolved_revision_semantics_is_quarantined(self):
        manifest,ready=self.make_forecast(station="KAUS")
        self.capture(manifest=manifest,ready=ready)
        label,first=self.make_label(station="KAUS")
        core.ingest_outcome(label,self.lroot,self.runtime,now=first+timedelta(hours=1))
        result=scoring.evaluate(self.runtime)
        self.assertEqual(result["event_quality_counts"]["EXACT_OPERATOR_OR_REVISION_UNCERTIFIED"],1)
        self.assertEqual(result["exact_settlement_preliminary"]["decisions"],0)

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


if __name__=="__main__":
    unittest.main()
