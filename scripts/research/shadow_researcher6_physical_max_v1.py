"""Disabled #70 source-observed physical-support future inference contract.

Research-only synthetic demonstration. Original frozen B 29-vector source
plus REQUIRED operator max_temp_so_far_f, original #55 signed coefficient
and both source receipt and consumer-ready timestamps required. No real
event accepted or production model transfer authorized; real_inference
raises unconditionally pending #21/#11 and independent training review.
"""
from __future__ import annotations
import json
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo
import numpy as np

from score_researcher6_physical_max_censor_v1 import (
    ROOT,ID,REGISTRY,OUT,REFERENCE,sha,censored_survival,GRID,prior65
)
import shadow_researcher6_split_tail_v1 as prior_shadow

FROZEN=ROOT/"reports/research/full_history_c1_b_shadow_v1"
DEST=ROOT/"reports/research"/ID/"DISABLED_PROSPECTIVE_READINESS.json"


def disabled_state():
    saved=json.loads((OUT/"manifest.json").read_text(encoding="utf-8"))
    if (sha(REGISTRY)!=saved["registered_protocol_sha256"] or
            sha(REFERENCE["55"][0])!=saved["original_55_sha256"]):
        raise RuntimeError("frozen source or #55 model no longer matches scored experiment")
    baseline=json.loads((FROZEN/"FREEZE_MANIFEST.json").read_text(encoding="utf-8"))
    if not (baseline["verdict"]=="PASS" and
            prior_shadow.frozen_asset_matches(FROZEN/"FROZEN_MODEL.json",baseline["output"]) and
            prior_shadow.frozen_asset_matches(FROZEN/"SHADOW_INPUT_SCHEMA.json",baseline["input_schema"])):
        raise RuntimeError("original B model/schema freeze does not match")
    schema=json.loads((FROZEN/"SHADOW_INPUT_SCHEMA.json").read_text(encoding="utf-8"))
    if len(schema["ordered_model_feature_columns"])!=29 or "max_temp_so_far_f" not in schema["required_operator_columns"]:
        raise RuntimeError("original 29-feature model missing required observed maximum")
    entries=[json.loads(r) for r in (FROZEN/"shadow/LEDGER.jsonl").read_text(encoding="utf-8").splitlines() if r.strip()]
    if (len(entries)!=1 or entries[0].get("entry_type")!="FREEZE" or
            entries[0].get("entry_hash")!=baseline["ledger_genesis_entry_hash"]):
        raise RuntimeError("original B real event ledger advanced, zero-event readiness claim invalid")
    coeff,_=prior65.original_coefficients()
    chosen={}
    for (st,fid),f in coeff.items():
        if st not in chosen or f["test_end"]>chosen[st]["historical_last_test"]:
            chosen[st]={
                "historical_last_test":f["test_end"],
                "original_reference_fold":int(fid),
                "historical_B_scale_f":f["baseline_original_scale_f"],
                "signed_skew_by_civil_time_band":{
                    band:float(v["skew"]) for band,v in f["bands"].items()
                }
            }
    if len(chosen)!=8 or set(chosen)!=set(schema["station_timezones"]):
        raise RuntimeError("not original eight stations")
    state={
        "experiment_id":ID,
        "status":"DISABLED_SOURCE_OPERATOR_AND_FUTURE_EVENT_UNCERTIFIED",
        "live_inference_enabled":False,
        "independent_model_review_completed":False,
        "original_B_model_sha256":baseline["output"]["sha256"],
        "original_B_feature_schema_sha256":baseline["input_schema"]["sha256"],
        "original_B_model_feature_count":29,
        "original_B_required_operator_columns":schema["required_operator_columns"],
        "original_B_ledger_genesis_sha256":baseline["ledger_genesis_entry_hash"],
        "original_B_real_accepted_events_in_freeze_ledger":0,
        "original_55_fitted_coefficients_sha256":prior65.SHA["55coeff"],
        "historical_last_fold_skew_synthetic_only":chosen,
        "original_B_operator_asof_receipt_certified":False,
        "authoritative_Kalshi_observation_operator_bound":False,
        "new_candidate_registry_sha256":sha(REGISTRY),
        "source_maximum_support_transform":"S(t)=1 when t<=max_temp_so_far_f, else original #55 S(t)",
        "station_timezones":schema["station_timezones"],
        "fresh_complete_eight_station_dates":0,
        "minimum_fresh_complete_dates":75,
        "maximum_calendar_days":90,
        "model_output_publication_enabled":False,
        "next_dependency":"Independent #70 same-operator chronology review, genuine #21 source-ready operator maximum and 29-feature accepted event, #11 authoritative operator/revision-bound future daily-high label and quote evidence, approved immutable model contract before first event"
    }
    DEST.write_text(json.dumps(state,indent=2,sort_keys=True)+"\n",encoding="utf-8")
    return state


def synthetic_only(event,state):
    if state.get("live_inference_enabled") is not False:
        raise RuntimeError("disabled synthetic renderer refuses live enabled state")
    st=event["station"]
    if st not in state["historical_last_fold_skew_synthetic_only"]:
        raise ValueError("not original eight station support")
    clock=datetime.fromisoformat(event["decision_time_utc"].replace("Z","+00:00"))
    if clock.tzinfo is None or event["event_local_date"]<"2026-11-05":
        raise ValueError("no naive timestamp or historically exposed event allowed")
    ready=[]
    for col in ("source_cycle_utc","first_received_utc","parser_ready_utc",
                "feature_ready_utc","consumer_ready_utc"):
        timestamp=datetime.fromisoformat(event[col].replace("Z","+00:00"))
        if timestamp.tzinfo is None or timestamp>clock:
            raise ValueError("future/unverified source readiness in mock event")
        ready.append(timestamp)
    if ready!=sorted(ready):
        raise ValueError("source->consumer-ready provenance sequence invalid")
    civil=clock.astimezone(ZoneInfo(state["station_timezones"][st])).strftime("%H:%M")
    band=next((b for b,lo,hi in (("morning","05:00","09:00"),
                                  ("midday","09:00","14:00"),
                                  ("late","14:00","19:01")) if lo<=civil<hi),None)
    if band is None:
        raise ValueError("mock decision outside original 3 local bands")
    original=state["historical_last_fold_skew_synthetic_only"][st]
    e=float(original["signed_skew_by_civil_time_band"][band])
    mu=float(event["original_B_location_f"]);s=float(event["original_B_scale_f"])
    m=float(event["max_temp_so_far_f"])
    candidate=censored_survival(np.array([mu]),np.array([s]),np.array([e]),np.array([m]))[0]
    original55=censored_survival(np.array([mu]),np.array([s]),np.array([e]),np.array([-1e6]))[0]
    return {
        "status":"SYNTHETIC_ONLY_NOT_ACCEPTED",
        "station":st,"decision_time_utc":event["decision_time_utc"],
        "time_band":band,"observed_operator_maximum_f":m,
        "frozen_original_55_skew":e,
        "original_55_survival_40_to_110":original55.tolist(),
        "physical_max_censored_survival_40_to_110":candidate.tolist(),
        "operator_source_ready_certified":False,
        "forecast/outcome_paired":False,
        "model_refit":False
    }


def real_inference(*args,**kwargs):
    raise RuntimeError("#70 DISABLED for real events: independent review, source operator/receipt #21 and exact target/settlement #11 absent")


if __name__=="__main__":
    st=disabled_state()
    print(json.dumps({"status":st["status"],
                      "original_stations":len(st["historical_last_fold_skew_synthetic_only"]),
                      "real_accepted_events":st["original_B_real_accepted_events_in_freeze_ledger"]},indent=2))
