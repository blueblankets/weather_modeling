"""Disabled, hash-pinned #60 shadow readiness and synthetic-only probability demo.

The candidate cannot be used on actual producer events until separately
reviewed and frozen against #21 accepted source-ready inputs and #11
source-bound outcome certificates. Never collects new weather or labels.
"""
from __future__ import annotations

import hashlib
import json
from datetime import datetime
from pathlib import Path
import numpy as np

from score_researcher6_split_tail_coverage_v1 import (
    ROOT,ID,OUT,REGISTRY,sha,survival,GRID,old
)

DEST=ROOT/"reports/research"/ID/"DISABLED_PROSPECTIVE_READINESS.json"
BASE=ROOT/"reports/research/full_history_c1_b_shadow_v1"


def frozen_asset_matches(path,original):
    raw=path.read_bytes()
    if hashlib.sha256(raw).hexdigest()==original["sha256"] and len(raw)==original["bytes"]:
        return True
    restored=raw.replace(b"\n",b"\r\n") if b"\r\n" not in raw else b""
    return bool(restored) and hashlib.sha256(restored).hexdigest()==original["sha256"] and len(restored)==original["bytes"]


def export_disabled_state():
    manifest=json.loads((OUT/"manifest.json").read_text(encoding="utf-8"))
    if sha(REGISTRY)!=manifest["frozen_registry_sha256"]:
        raise RuntimeError("#60 frozen registration mismatched")
    coefficients=OUT/"coefficients.json"
    if sha(coefficients)!=manifest["artifacts"]["coefficients.json"]["sha256"]:
        raise RuntimeError("candidate coefficient bytes are not frozen")
    baseline=json.loads((BASE/"FREEZE_MANIFEST.json").read_text(encoding="utf-8"))
    if not (baseline["verdict"]=="PASS" and
            frozen_asset_matches(BASE/"FROZEN_MODEL.json",baseline["output"]) and
            frozen_asset_matches(BASE/"SHADOW_INPUT_SCHEMA.json",baseline["input_schema"])):
        raise RuntimeError("original frozen B model input/output identity failure")
    schema=json.loads((BASE/"SHADOW_INPUT_SCHEMA.json").read_text(encoding="utf-8"))
    if len(schema["ordered_model_feature_columns"])!=29:
        raise RuntimeError("original B not 29 features")
    ledger=BASE/"shadow/LEDGER.jsonl"
    entries=[json.loads(line) for line in ledger.read_text(encoding="utf-8").splitlines() if line.strip()]
    if (len(entries)!=1 or entries[0].get("entry_type")!="FREEZE"
            or entries[0].get("entry_hash")!=baseline["ledger_genesis_entry_hash"]):
        raise RuntimeError("B event producer state changed; cannot assert zero real accepted events")
    stations={}
    for fold in json.loads(coefficients.read_text(encoding="utf-8")):
        st=fold["station"]
        if st not in stations or max(fold["test_dates"])>stations[st]["last_historical_test_date"]:
            stations[st]={
                "last_historical_test_date":max(fold["test_dates"]),
                "reference_fold":fold["fold_id"],
                "reference_original_B_scale_f":fold["original_B_scale_f"],
                "bands":{band:{"skew":v["skew"],"lower_factor":v["lower_factor"],
                               "upper_factor":v["upper_factor"]} for band,v in fold["bands"].items()},
            }
    if set(stations)!=set(schema["station_timezones"]):
        raise RuntimeError("not exactly eight configured original B stations")
    status={
        "experiment_id":ID,"status":"DISABLED_NO_REAL_PROSPECTIVE_INPUT_OR_MODEL_FREEZE",
        "real_inference_enabled":False,"synthetic_only":True,
        "final_architecture_model_frozen":False,
        "frozen_registration_sha256":sha(REGISTRY),
        "historical_coefficient_sha256":sha(coefficients),
        "original_B_frozen_model_sha256":baseline["output"]["sha256"],
        "original_B_feature_schema_sha256":baseline["input_schema"]["sha256"],
        "original_B_feature_count":29,"original_B_event_ledger_genesis_hash":baseline["ledger_genesis_entry_hash"],
        "real_producer_accepted_events":0,
        "fresh_authoritative_confirmed_station_dates":0,
        "required_complete_dates":75,"max_calendar_days":90,
        "reference_coefficients_illustrative_not_approved_for_live":stations,
        "station_timezones":schema["station_timezones"],
        "source_receipt_time_certified":False,"exact_Kalshi_settlement_operator_bound":False,
        "output_scored_on_exposed_history_only":True,
        "next_requires":"Independent model/calibration review plus #21 genuine source-ready 29-feature accepted event, #11 source/operator/revision-certified later outcome and immutable pre-outcome paired forecast proof"
    }
    DEST.write_text(json.dumps(status,sort_keys=True,indent=2)+"\n",encoding="utf-8")
    return status


def synthetic_only(event,state):
    if state["real_inference_enabled"] is not False:
        raise RuntimeError("synthetic demo refuses a state that claims production approval")
    st=event["station"]
    if st not in state["reference_coefficients_illustrative_not_approved_for_live"]:
        raise ValueError("unsupported station")
    timestamp=datetime.fromisoformat(event["decision_time_utc"].replace("Z","+00:00"))
    if timestamp.tzinfo is None or event["event_local_date"]<"2026-11-05":
        raise ValueError("invalid/retrospective synthetic event")
    order=[]
    for field in ("source_cycle_utc","first_received_utc","parser_ready_utc",
                  "feature_ready_utc","consumer_ready_utc"):
        d=datetime.fromisoformat(event[field].replace("Z","+00:00"))
        if d.tzinfo is None or d>timestamp:
            raise ValueError("future/unverified timestamp in mock event")
        order.append(d)
    if order!=sorted(order):
        raise ValueError("noncausal source receipt/feature-ready stage ordering")
    band=old.local_band(event["decision_time_utc"],state["station_timezones"][st])
    params=state["reference_coefficients_illustrative_not_approved_for_live"][st]["bands"][band]
    loc=float(event["frozen_B_location_f"]);s=float(event["frozen_B_scale_f"])
    b=survival(np.array([loc]),s,0.,1.,1.)[0]
    candidate=survival(np.array([loc]),s,params["skew"],params["lower_factor"],params["upper_factor"])[0]
    return {
        "state":"SYNTHETIC_ONLY_NOT_ACCEPTED",
        "station":st,"event_local_date":event["event_local_date"],
        "decision_time_utc":event["decision_time_utc"],"time_band":band,
        "baseline_survival_40_to_110":b.tolist(),
        "candidate_survival_40_to_110":candidate.tolist(),
        "source_proof_certified":False,"outcome_bound":False,
        "model_refit_performed":False
    }


def live_inference(*args,**kwargs):
    raise RuntimeError(
        "#60 candidate disabled: no independent model approval, accepted #21 "
        "source-timed 29-feature event, or certified #11 future outcome"
    )


if __name__=="__main__":
    state=export_disabled_state()
    print(json.dumps({"status":state["status"],
                      "stations":len(state["reference_coefficients_illustrative_not_approved_for_live"]),
                      "accepted_live_events":state["real_producer_accepted_events"]},indent=2))
