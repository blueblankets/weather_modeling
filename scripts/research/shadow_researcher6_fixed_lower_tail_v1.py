"""Task #65 explicit DISABLED future shadow interface for source-time safety.

Reads SHA-pinned #55 original signed coefficient state and B 29-feature
freeze. It can transform synthetic test events only; actual live event
inference always fails closed until #21/#11 independent certification and
a separately approved pre-outcome model/inference freeze.
"""
from __future__ import annotations
import json
from datetime import datetime
from pathlib import Path
import numpy as np

from score_researcher6_fixed_lower_tail_v1 import (
    ROOT,ID,REGISTRY,OUT,COEF55,SHA,sha,survival,original_coefficients,r55
)
import shadow_researcher6_split_tail_v1 as oldshadow

BASE=ROOT/"reports/research/full_history_c1_b_shadow_v1"
STATE=ROOT/"reports/research"/ID/"DISABLED_PROSPECTIVE_READINESS.json"


def export_disabled_state():
    manifest=json.loads((OUT/"manifest.json").read_text(encoding="utf-8"))
    if (sha(REGISTRY)!=manifest["registration_sha256"] or
            sha(COEF55)!=SHA["55coeff"] or
            sha(OUT/"fixed_state.json")!=manifest["artifacts"]["fixed_state.json"]["sha256"]):
        raise RuntimeError("frozen lower-tail protocol or #55 coefficient state changed")
    base=json.loads((BASE/"FREEZE_MANIFEST.json").read_text(encoding="utf-8"))
    if not (base["verdict"]=="PASS" and
            oldshadow.frozen_asset_matches(BASE/"FROZEN_MODEL.json",base["output"]) and
            oldshadow.frozen_asset_matches(BASE/"SHADOW_INPUT_SCHEMA.json",base["input_schema"])):
        raise RuntimeError("original frozen B 29-feature model/schema not matched")
    schema=json.loads((BASE/"SHADOW_INPUT_SCHEMA.json").read_text(encoding="utf-8"))
    if len(schema["ordered_model_feature_columns"])!=29:
        raise RuntimeError("not original 29-feature B schema")
    ledger=[json.loads(x) for x in (BASE/"shadow/LEDGER.jsonl").read_text(encoding="utf-8").splitlines() if x.strip()]
    if len(ledger)!=1 or ledger[0].get("entry_type")!="FREEZE" or ledger[0].get("entry_hash")!=base["ledger_genesis_entry_hash"]:
        raise RuntimeError("original B immutable genesis ledger advanced; cannot assume zero original B accepted events")
    coeff,source=original_coefficients()
    stations={}
    for (st,fid),info in coeff.items():
        if st not in stations or info["test_end"]>stations[st]["historical_last_test"]:
            stations[st]={
                "historical_last_test":info["test_end"],"original_reference_fold":int(fid),
                "illustrative_last_fold_skew":{band:float(v["skew"]) for band,v in info["bands"].items()},
                "original_B_scale":float(info["baseline_original_scale_f"])
            }
    if set(stations)!=set(schema["station_timezones"]):
        raise RuntimeError("eight original B station references not matched")
    payload={
        "experiment_id":ID,
        "status":"DISABLED_SYNTHETIC_ONLY_NO_CERTIFIED_REAL_FORECAST_OR_SETTLEMENT",
        "real_inference_enabled":False,"prospective_model_transfer_approved":False,
        "original_B_model_sha256":base["output"]["sha256"],
        "original_B_schema_sha256":base["input_schema"]["sha256"],
        "original_B_feature_count":29,
        "original_B_genesis_sha256":base["ledger_genesis_entry_hash"],
        "original_B_accepted_events_in_freeze_ledger":0,
        "new_candidate_registration_sha256":sha(REGISTRY),
        "frozen_original_55_coefficient_sha256":SHA["55coeff"],
        "fixed_lower_multiplier_when_negative_skew":1.20,
        "fixed_lower_multiplier_otherwise":1.0,
        "fixed_upper_multiplier":1.0,
        "new_parameters_fitted":0,
        "source_first_public_ready_proven":False,
        "actual_exchange_operator_settlement_proven":False,
        "genuinely_future_complete_eight_station_dates":0,
        "required_prospective_complete_station_dates":75,
        "maximum_prospective_calendar_days":90,
        "station_timezones":schema["station_timezones"],
        "historical_last_fold_coefficients_synthetic_only":stations,
        "next_gate":"No real inference before an independent #55/#65 review, one authentic source-receipt-certified #21 accepted B event, #11 authoritative weather-settlement outcome binding, and a separate future immutable paired model freeze"
    }
    STATE.write_text(json.dumps(payload,sort_keys=True,indent=2)+"\n",encoding="utf-8")
    return payload


def synthetic_only(event,state):
    if state.get("real_inference_enabled") is not False:
        raise RuntimeError("synthetic-only scorer refuses a production-enabled state")
    station=event["station"]
    if station not in state["historical_last_fold_coefficients_synthetic_only"]:
        raise ValueError("station not in original B eight-airport support")
    time=datetime.fromisoformat(event["decision_time_utc"].replace("Z","+00:00"))
    if time.tzinfo is None or event["event_local_date"]<"2026-11-05":
        raise ValueError("retrospective/naive timestamp disallowed")
    times=[]
    for key in ("source_cycle_utc","first_received_utc","parser_ready_utc",
                "feature_ready_utc","consumer_ready_utc"):
        t=datetime.fromisoformat(event[key].replace("Z","+00:00"))
        if t.tzinfo is None or t>time:
            raise ValueError("source-ready timestamp after decision or without timezone")
        times.append(t)
    if times!=sorted(times):
        raise ValueError("source-cycle-to-consumer-ready stages out of order")
    clock=r55.local_band(event["decision_time_utc"],state["station_timezones"][station])
    e=state["historical_last_fold_coefficients_synthetic_only"][station]["illustrative_last_fold_skew"][clock]
    mu=np.array([float(event["original_B_location_f"])])
    scale=np.array([float(event["original_B_scale_f"])])
    baseline=survival(mu,scale,np.array([0.]))[0]
    new=survival(mu,scale,np.array([e]))[0]
    return {
        "status":"SYNTHETIC_ONLY_NOT_SOURCE_CERTIFIED",
        "station":station,"decision_time_utc":event["decision_time_utc"],
        "time_band":clock,"original_55_skew":e,
        "baseline_survival_40_to_110":baseline.tolist(),
        "candidate_survival_40_to_110":new.tolist(),
        "source_receipt_certified":False,"model_refit":False,
        "real_market_inference_enabled":False
    }


def real_inference(*args,**kwargs):
    raise RuntimeError("#65 fixed lower tail DISABLED for real forecasts until independent model/source/settlement approval and accepted #21/#11 events")


if __name__=="__main__":
    state=export_disabled_state()
    print(json.dumps({
        "status":state["status"],
        "stations":len(state["historical_last_fold_coefficients_synthetic_only"]),
        "eligible_future_dates":state["genuinely_future_complete_eight_station_dates"]
    },indent=2))
