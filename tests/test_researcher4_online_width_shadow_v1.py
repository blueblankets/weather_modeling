"""Fail-closed application gates for unconfirmed live shadow component."""
import importlib.util
import csv
import hashlib
import json
import pathlib
import tempfile
import unittest

import numpy as np

P=pathlib.Path(__file__).resolve().parents[1]/"scripts/research/shadow_researcher4_online_width_v1.py"
S=importlib.util.spec_from_file_location("shadow_width",P)
MOD=importlib.util.module_from_spec(S)
S.loader.exec_module(MOD)


class ShadowTests(unittest.TestCase):
    def setUp(self):
        self.state={"mode":"SHADOW_ONLY_NOT_APPROVED_FOR_LIVE_OR_SETTLEMENT","earliest_eligible_event_date":"2026-07-07",
                    "station_time_band_factors":{"KATL":{"0":1.2,"1":1,"2":.8}}}
        base=MOD.calibrated_survival(85,1.)
        self.row={"station":"KATL","event_local_date":"2026-11-03",
                  "decision_time_utc":"2026-11-03T16:00:00Z", "b_location_f":"85", "b_scale_f":"1.0",
                  "b_survival":"|".join(f"{p:.10f}" for p in base)}

    def test_realistic_row_is_a_normalized_monotone_shadow_forecast(self):
        result=MOD.apply_one(self.row,self.state)
        self.assertEqual(result["model_status"],"SHADOW_UNCONFIRMED")
        self.assertEqual(result["candidate_scale_f"],1.)
        z=[float(v) for v in result["candidate_survival"].split("|")]
        self.assertEqual(len(z),71)
        self.assertTrue(all(z[i]>=z[i+1] for i in range(70)))

    def test_future_trained_state_rejected_for_earlier_event(self):
        self.row["event_local_date"]="2026-03-01"
        with self.assertRaises(ValueError):MOD.apply_one(self.row,self.state)

    def test_shadow_model_cannot_start_before_frozen_b_start(self):
        parent_policy=json.loads(MOD.FROZEN_B_POLICY.read_text(encoding="utf-8"))
        self.assertEqual(parent_policy["prospective_start_event_local_date"],"2026-09-21")
        state=dict(self.state)
        state["earliest_eligible_event_date"]="2026-09-21"
        row={**self.row,"event_local_date":"2026-09-20","decision_time_utc":"2026-09-20T16:00:00Z"}
        with self.assertRaises(ValueError):MOD.apply_one(row,state)

    def test_wrong_upstream_probability_or_clock_rejected(self):
        self.row["b_survival"]="0"*71
        with self.assertRaises(ValueError):MOD.apply_one(self.row,self.state)

    def test_prediction_batch_prohibits_labels_and_runs_without_lookahead(self):
        with tempfile.TemporaryDirectory() as temp:
            target=pathlib.Path(temp)
            cfg=dict(self.state)
            with MOD.REG.open("rb") as f:
                cfg["registry_sha256"]=hashlib.file_digest(f,"sha256").hexdigest()
            with MOD.FROZEN_B_POLICY.open("rb") as f:
                cfg["frozen_b_config_sha256"]=hashlib.file_digest(f,"sha256").hexdigest()
            saved=MOD.STATE
            try:
                MOD.STATE=target/"CALIBRATION_STATE.json"
                MOD.STATE.write_text(json.dumps(cfg),encoding="utf-8")
                path=target/"input.csv"
                with path.open("w",encoding="utf-8",newline="") as f:
                    writer=csv.DictWriter(f,fieldnames=list(self.row))
                    writer.writeheader(); writer.writerow(self.row)
                self.assertEqual(MOD.apply_file(path,target/"output.csv"),1)
                self.assertEqual(len(list(csv.DictReader((target/"output.csv").open(encoding="utf-8")))),1)
                with path.open("w",encoding="utf-8",newline="") as f:
                    writer=csv.DictWriter(f,fieldnames=[*self.row,"label_max_temp_f"])
                    writer.writeheader();writer.writerow({**self.row,"label_max_temp_f":"90"})
                with self.assertRaisesRegex(ValueError,"must not contain"):
                    MOD.apply_file(path,target/"should_not_exist.csv")
            finally:
                MOD.STATE=saved
        self.row["b_survival"]="|".join(f"{p:.10f}" for p in MOD.calibrated_survival(85,1))
        self.row["decision_time_utc"]="2026-11-03T00:00:00Z"
        with self.assertRaises(ValueError):MOD.apply_one(self.row,self.state)


if __name__=="__main__":unittest.main()
