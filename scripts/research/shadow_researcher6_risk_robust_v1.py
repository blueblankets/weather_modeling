"""#61 disabled future interface: SHA-bound B and robust-skew state, no live use.

Read-only historical state audit plus synthetic-only probabilities. Does not
collect forecast data or certify receipt/settlement; real event inference
fails closed until independent model review, #21 and #11 producer contracts.
"""
from __future__ import annotations
import json
from datetime import datetime
from pathlib import Path
import numpy as np

from score_researcher6_risk_robust_skew_v1 import ROOT,EXPERIMENT,REGISTRY,OUTPUT,helper,old
import shadow_researcher6_split_tail_v1 as prior

BASE=ROOT/"reports/research/full_history_c1_b_shadow_v1"
STATE=ROOT/"reports/research"/EXPERIMENT/"DISABLED_PROSPECTIVE_READINESS.json"


def export_disabled_state():
    manifest=json.loads((OUTPUT/"manifest.json").read_text(encoding="utf-8"))
    coeff=OUTPUT/"coefficients.json"
    if (helper.sha(REGISTRY)!=manifest["registration_sha256"] or
            helper.sha(coeff)!=manifest["artifacts"]["coefficients.json"]["sha256"]):
        raise RuntimeError("frozen robust-shape calibration state changed")
    frozen=json.loads((BASE/"FREEZE_MANIFEST.json").read_text(encoding="utf-8"))
    if not (frozen["verdict"]=="PASS" and
            prior.frozen_asset_matches(BASE/"FROZEN_MODEL.json",frozen["output"]) and
            prior.frozen_asset_matches(BASE/"SHADOW_INPUT_SCHEMA.json",frozen["input_schema"])):
        raise RuntimeError("original baseline 29-feature model invalid")
    schema=json.loads((BASE/"SHADOW_INPUT_SCHEMA.json").read_text(encoding="utf-8"))
    if len(schema["ordered_model_feature_columns"])!=29:
        raise RuntimeError("not original C1+B 29 model-space features")
    ledger=[json.loads(line) for line in (BASE/"shadow/LEDGER.jsonl").read_text(encoding="utf-8").splitlines() if line.strip()]
    if (len(ledger)!=1 or ledger[0].get("entry_type")!="FREEZE" or
            ledger[0].get("entry_hash")!=frozen["ledger_genesis_entry_hash"]):
        raise RuntimeError("real accepted B event state changed: zero-event readiness assertion invalid")
    stations={}
    for f in json.loads(coeff.read_text(encoding="utf-8")):
        st=f["station"]
        if st not in stations or max(f["test_dates"])>stations[st]["historical_last_test"]:
            stations[st]={
                "historical_last_test":max(f["test_dates"]),"reference_fold":f["fold_id"],
                "last_original_B_scale_f":f["original_B_scale_f"],
                "band_skews":{band:v["skew"] for band,v in f["bands"].items()}
            }
    if set(stations)!=set(schema["station_timezones"]):
        raise RuntimeError("not original eight stations")
    state={
        "experiment_id":EXPERIMENT,
        "status":"DISABLED_MODEL_NO_REAL_SOURCE_CERTIFIED_EVENTS",
        "live_inference_enabled":False,"model_transfer_approved":False,
        "historical_last_fold_skew_illustrative_only":stations,
        "original_B_model_sha256":frozen["output"]["sha256"],
        "original_B_feature_schema_sha256":frozen["input_schema"]["sha256"],
        "original_B_feature_count":29,
        "original_B_genesis_hash":frozen["ledger_genesis_entry_hash"],
        "original_B_real_accepted_events":0,
        "authoritative_future_source_bound_station_dates":0,
        "minimum_complete_eight_station_dates_for_evaluation":75,
        "maximum_prospective_calendar_days":90,
        "candidate_registration_sha256":helper.sha(REGISTRY),
        "candidate_historical_coefficients_sha256":helper.sha(coeff),
        "source_receipt_consumer_ready_certified":False,
        "exact_TWC_weather_exchange_settlement_bound":False,
        "no_new_weather_data_downloaded":True,
        "station_timezones":schema["station_timezones"],
        "next_dependency":"Independent #61 training/shape review, one genuine #21 source-certified 29-feature event, #11 authoritative first-published outcome and stable revision/operator, 75 future complete dates, separately approved new model freeze"
    }
    STATE.write_text(json.dumps(state,indent=2,sort_keys=True)+"\n",encoding="utf-8")
    return state


def synthetic_diagnostic(event,state):
    if state.get("live_inference_enabled") is not False:
        raise RuntimeError("synthetic-only interface refuses production-enabled state")
    st=event["station"]
    if st not in state["historical_last_fold_skew_illustrative_only"]:
        raise ValueError("station not in original eight-station support")
    instant=datetime.fromisoformat(event["decision_time_utc"].replace("Z","+00:00"))
    if instant.tzinfo is None or event["event_local_date"]<"2026-11-05":
        raise ValueError("event has no timezone or is historically exposed")
    timestamps=[]
    for k in ("source_cycle_utc","first_received_utc","parser_ready_utc",
              "feature_ready_utc","consumer_ready_utc"):
        d=datetime.fromisoformat(event[k].replace("Z","+00:00"))
        if d.tzinfo is None or d>instant:
            raise ValueError("missing timezone or post-decision source availability")
        timestamps.append(d)
    if timestamps!=sorted(timestamps):
        raise ValueError("source-cycle and consumer-ready chronology inconsistent")
    band=old.local_band(event["decision_time_utc"],state["station_timezones"][st])
    e=state["historical_last_fold_skew_illustrative_only"][st]["band_skews"][band]
    center=float(event["original_B_location_f"]);scale=float(event["original_B_scale_f"])
    baseline=old.skewed_survival(np.array([center]),scale,0.)[0]
    candidate=old.skewed_survival(np.array([center]),scale,e)[0]
    return {
        "status":"SYNTHETIC_ONLY_NO_SOURCE_OR_OUTCOME_CERTIFICATION",
        "station":st,"time_band":band,"decision_time_utc":event["decision_time_utc"],
        "baseline_survival_40_to_110":baseline.tolist(),
        "candidate_survival_40_to_110":candidate.tolist(),
        "candidate_skew":e,"model_refit_performed":False,"market_input_used":False
    }


def real_inference(*args,**kwargs):
    raise RuntimeError("#61 robust shape is DISABLED: no independent approval, real #21 source-ready event or #11 authoritative future outcome")


if __name__=="__main__":
    state=export_disabled_state()
    print(json.dumps({"status":state["status"],
                      "stations":len(state["historical_last_fold_skew_illustrative_only"]),
                      "real_accepted_events":state["original_B_real_accepted_events"]},indent=2))
