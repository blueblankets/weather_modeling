"""Disabled synthetic-only adapter for R6 #72; never processes real events.

The saved #72 center bias is an exposed ACIS-proxy development experiment.
Require certified original B 29-feature freeze, as-of observed high operator,
hash-pinned #55 skew and source timestamps before displaying a synthetic
forecast. Real inference is explicitly forbidden until independently reviewed
and bound to a real #21/#11 forecast/outcome/market contract.
"""
from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
import numpy as np

from score_researcher6_operator_aware_center_v1 import (
    ROOT,ID,OUT,REGISTRY,REFERENCE,sha,operator_feature,skew_survival,
    archived,shape55
)
import shadow_researcher6_split_tail_v1 as previous

BASE=ROOT/"reports/research/full_history_c1_b_shadow_v1"
OUTPUT=ROOT/"reports/research"/ID/"DISABLED_PROSPECTIVE_READINESS.json"


def disabled_state():
    saved=json.loads((OUT/"manifest.json").read_text(encoding="utf-8"))
    coeffpath=OUT/"coefficients.json"
    if (sha(REGISTRY)!=saved["preregistered_protocol_sha256"] or
            sha(coeffpath)!=saved["scored_artifacts"]["coefficients.json"]["sha256"] or
            sha(REFERENCE["55"][0])!=saved["reference_sources"]["55"]):
        raise RuntimeError("frozen #72 or original #55 artifact hash changed")
    freeze=json.loads((BASE/"FREEZE_MANIFEST.json").read_text(encoding="utf-8"))
    if not (freeze["verdict"]=="PASS" and
            previous.frozen_asset_matches(BASE/"FROZEN_MODEL.json",freeze["output"]) and
            previous.frozen_asset_matches(BASE/"SHADOW_INPUT_SCHEMA.json",freeze["input_schema"])):
        raise RuntimeError("original frozen B model and schema bytes changed")
    schema=json.loads((BASE/"SHADOW_INPUT_SCHEMA.json").read_text(encoding="utf-8"))
    if (len(schema["ordered_model_feature_columns"])!=29 or
            "max_temp_so_far_f" not in schema["required_operator_columns"]):
        raise RuntimeError("missing original frozen B operator maximum field")
    ledger=[json.loads(x) for x in (BASE/"shadow/LEDGER.jsonl").read_text(encoding="utf-8").splitlines() if x.strip()]
    if (len(ledger)!=1 or ledger[0].get("entry_type")!="FREEZE" or
            ledger[0].get("entry_hash")!=freeze["ledger_genesis_entry_hash"]):
        raise RuntimeError("original B ledger moved beyond freeze; zero-event assertion invalid")
    foldstates=json.loads(coeffpath.read_text(encoding="utf-8"))
    stations={}
    for fold in foldstates:
        st=fold["station"]
        end=max(fold["original_test_dates"])
        if st not in stations or end>stations[st]["historical_last_test"]:
            stations[st]={
                "historical_last_test":end,
                "historical_last_fold":fold["fold_id"],
                "beta_f":fold["beta_f"],
                "attenuation":fold["selected_multiplier"],
                "skew_by_clock":fold["original_55_skew_by_clock_band"]
            }
    if set(stations)!=set(schema["station_timezones"]) or len(stations)!=8:
        raise RuntimeError("original eight station fold states incomplete")
    state={
        "experiment_id":ID,"status":"DISABLED_NO_CERTIFIED_ACCEPTED_EVENT",
        "real_inference_enabled":False,"independent_review_complete":False,
        "original_B_model_sha256":freeze["output"]["sha256"],
        "original_B_schema_sha256":freeze["input_schema"]["sha256"],
        "original_B_feature_count":29,
        "original_B_required_operator_columns":schema["required_operator_columns"],
        "original_B_ledger_genesis_hash":freeze["ledger_genesis_entry_hash"],
        "original_B_accepted_events_in_freeze_ledger":0,
        "frozen_candidate_registry_sha256":sha(REGISTRY),
        "frozen_candidate_coefficients_sha256":sha(coeffpath),
        "frozen_55_coefficients_sha256":archived.SHA["55coeff"],
        "station_timezones":schema["station_timezones"],
        "historical_fold_examples_SYNTHETIC_ONLY":stations,
        "source_first_receipt_ready_proven":False,
        "exact_settlement_operator_window_bound":False,
        "genuinely_fresh_complete_station_dates":0,
        "required_future_complete_station_dates":75,
        "max_prospective_calendar_days":90,
        "new_model_fitted_on_unseen_future_data":False,
        "next_gate":"Independent source/model review; #21 authentic accepted B event with publication, GET, receive, parser, feature and consumer-ready times; #11 operator/revision/fixed-LST settlement and quotes; prospective frozen model before first unseen outcome"
    }
    OUTPUT.write_text(json.dumps(state,sort_keys=True,indent=2)+"\n",encoding="utf-8")
    return state


def synthetic_only(event,state):
    if state.get("real_inference_enabled") is not False:
        raise RuntimeError("disabled research demonstration refuses live-enabled state")
    st=event["station"]
    if st not in state["historical_fold_examples_SYNTHETIC_ONLY"]:
        raise ValueError("not an original B station")
    timestamp=datetime.fromisoformat(event["decision_time_utc"].replace("Z","+00:00"))
    if timestamp.tzinfo is None or event["event_local_date"]<"2026-11-05":
        raise ValueError("historical or timezone-naive synthetic event disallowed")
    receipts=[]
    for key in ("source_cycle_utc","first_received_utc","parser_ready_utc",
                "feature_ready_utc","consumer_ready_utc"):
        t=datetime.fromisoformat(event[key].replace("Z","+00:00"))
        if t.tzinfo is None or t>timestamp:
            raise ValueError("future/naive source readiness not allowed")
        receipts.append(t)
    if receipts!=sorted(receipts):
        raise ValueError("out-of-order source ready chronology")
    band=shape55.local_band(event["decision_time_utc"],state["station_timezones"][st])
    model=state["historical_fold_examples_SYNTHETIC_ONLY"][st]
    original=float(event["original_B_center_f"]);maximum=float(event["max_temp_so_far_f"])
    scale=float(event["original_B_scale_f"])
    feature=operator_feature(np.array([original]),np.array([maximum]),
        [event["decision_time_utc"]],state["station_timezones"][st])[0]
    loc=original+float(model["beta_f"])*float(model["attenuation"])*feature
    skew=float(model["skew_by_clock"][band])
    base=skew_survival(np.array([original]),scale,np.array([skew]))[0]
    candidate=skew_survival(np.array([loc]),scale,np.array([skew]))[0]
    return {
        "status":"SYNTHETIC_ONLY_NOT_SOURCE_CERTIFIED",
        "station":st,"decision_time_utc":event["decision_time_utc"],
        "source_asof_running_max_f":maximum,"original_B_center_f":original,
        "original_frozen_55_skew":skew,
        "operator_discrepancy_feature":float(feature),
        "new_center_f":float(loc),
        "original_55_survival_40_to_110":base.tolist(),
        "candidate_survival_40_to_110":candidate.tolist(),
        "no_real_inference_or_market_order":True
    }


def real_inference(*args,**kwargs):
    raise RuntimeError("#72 real event inference DISABLED pending independent review, #21 source-ready accepted event, #11 exact verification/quote binding and fresh holdout")


if __name__=="__main__":
    state=disabled_state()
    print(json.dumps({"status":state["status"],"stations":len(state["historical_fold_examples_SYNTHETIC_ONLY"]),"real_accepted_events":state["original_B_accepted_events_in_freeze_ledger"]},indent=2))
