"""#94 disabled research-only beta-CDF interface; no authentic live inference.

Sourced only from hash-pinned original #55 scored distributions and original
frozen B 29-feature schema, with illustrative last historical weekly state.
The future model cannot be approved by this file. A new source-certified
pre-event freeze, accepted #21 event, #11 settlement and 75 future complete
station dates are mandatory before any real scoring or price/trade action.
"""
from __future__ import annotations
import json
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo
import numpy as np
from scipy.special import betainc,expit

from score_researcher6_prequential_beta_cdf_v1 import (
    ROOT,ID,OUT,REGISTRY,REF55,SHA55,COEF55,SHACOEF,GRID,sha,
    original_survival,BANDS
)
import shadow_researcher6_split_tail_v1 as legacy

BASE=ROOT/"reports/research/full_history_c1_b_shadow_v1"
DEST=ROOT/"reports/research"/ID/"DISABLED_PROSPECTIVE_READINESS.json"


def disabled_state():
    result=json.loads((OUT/"manifest.json").read_text(encoding="utf8"))
    if (sha(REGISTRY)!=result["registered_sha256"] or
            sha(REF55)!=result["original_55_predictions_sha256"] or
            sha(COEF55)!=SHACOEF):
        raise RuntimeError("original #55 source or #94 preregistered contract altered")
    params=OUT/"weekly_parameters.json"
    if sha(params)!=result["artifacts"]["weekly_parameters.json"]["sha256"]:
        raise RuntimeError("weekly beta training state hash not scored artifact")
    freeze=json.loads((BASE/"FREEZE_MANIFEST.json").read_text(encoding="utf8"))
    if not (freeze["verdict"]=="PASS" and
            legacy.frozen_asset_matches(BASE/"FROZEN_MODEL.json",freeze["output"]) and
            legacy.frozen_asset_matches(BASE/"SHADOW_INPUT_SCHEMA.json",freeze["input_schema"])):
        raise RuntimeError("original B frozen 29-feature model/schema no longer verified")
    schema=json.loads((BASE/"SHADOW_INPUT_SCHEMA.json").read_text(encoding="utf8"))
    if len(schema["ordered_model_feature_columns"])!=29:
        raise RuntimeError("not original 29-feature B schema")
    ledger=[json.loads(s) for s in (BASE/"shadow/LEDGER.jsonl").read_text(encoding="utf8").splitlines() if s.strip()]
    if len(ledger)!=1 or ledger[0].get("entry_type")!="FREEZE" or ledger[0].get("entry_hash")!=freeze["ledger_genesis_entry_hash"]:
        raise RuntimeError("original B producer accepted event status changed; cannot assert zero")
    notes=json.loads(params.read_text(encoding="utf8"))
    last_week=max(x["week_monday"] for x in notes)
    latest={x["band"]:{"alpha":x["selected_alpha"],"beta":x["selected_beta"]}
            for x in notes if x["week_monday"]==last_week}
    if set(latest)!=set(BANDS):
        raise RuntimeError("three original band beta states not present")
    payload={
        "experiment_id":ID,
        "status":"DISABLED_SYNTHETIC_ONLY_NO_FRESH_ACCEPTED_EVENT",
        "real_inference_enabled":False,
        "independent_model_review_completed":False,
        "original_B_model_sha256":freeze["output"]["sha256"],
        "original_B_input_schema_sha256":freeze["input_schema"]["sha256"],
        "original_B_feature_count":29,
        "original_B_ledger_genesis_sha256":freeze["ledger_genesis_entry_hash"],
        "original_B_real_accepted_events_in_freeze_ledger":0,
        "original_55_coefficients_sha256":SHACOEF,
        "new_model_registration_sha256":sha(REGISTRY),
        "frozen_weekly_parameter_sha256":sha(params),
        "illustrative_historical_last_week":last_week,
        "illustrative_historical_beta_by_time_band_SYNTHETIC_ONLY":latest,
        "source_issued_received_and_consumer_ready_certified":False,
        "historical_ACIS_plus7_label_availability_certified":False,
        "authoritative_exchange_settlement_operator_bound":False,
        "future_complete_eight_station_dates":0,
        "required_future_complete_dates":75,
        "maximum_calendar_days":90,
        "source_timezones":schema["station_timezones"],
        "next_gate":"Independent #94 source and model review, #21 real accepted source-ready 29-feature B event, #11 exact source/operator/revision-bound settlement and quote certificate, separately approved future model freeze and 75 unseen complete station dates"
    }
    DEST.write_text(json.dumps(payload,indent=2,sort_keys=True)+"\n",encoding="utf8")
    return payload


def synthetic_only(event,state):
    if state.get("real_inference_enabled") is not False:
        raise RuntimeError("disabled synthetic beta renderer refuses live state")
    st=event["station"]
    if st not in state["source_timezones"]:
        raise ValueError("unsupported station")
    decision=datetime.fromisoformat(event["decision_time_utc"].replace("Z","+00:00"))
    if decision.tzinfo is None or event["event_local_date"]<"2026-11-05":
        raise ValueError("old exposed event or non-UTC timestamp")
    dates=[]
    for col in ("source_cycle_utc","first_received_utc","parser_ready_utc",
                "feature_ready_utc","consumer_ready_utc"):
        t=datetime.fromisoformat(event[col].replace("Z","+00:00"))
        if t.tzinfo is None or t>decision:raise ValueError("future/naive source availability")
        dates.append(t)
    if dates!=sorted(dates):
        raise ValueError("source receipt/parser/consumer-ready sequence invalid")
    dt=decision.astimezone(ZoneInfo(state["source_timezones"][st]))
    hour=dt.hour+dt.minute/60.
    band=next((b for b,l,r in (("morning",5,9),("midday",9,14),("late",14,19.001)) if l<=hour<r),None)
    if band is None:raise ValueError("source clock outside registered bands")
    params=state["illustrative_historical_beta_by_time_band_SYNTHETIC_ONLY"][band]
    mu=np.array([float(event["frozen_B_location_f"])])
    s=np.array([float(event["frozen_B_scale_f"])])
    skew=np.array([float(event["original_55_skew"])])
    original=original_survival(mu,s,skew)[0]
    a,bb=params["alpha"],params["beta"]
    new=original if (a,bb)==(1.,1.) else 1-betainc(a,bb,1-original)
    return {
        "status":"SYNTHETIC_ONLY_NO_ACTUAL_PRODUCER_EVENT",
        "station":st,"time_band":band,
        "illustrative_beta_shape":params,
        "original_55_survival_40_to_110":original.tolist(),
        "hypothetical_beta_survival_40_to_110":new.tolist(),
        "source_certified":False,"real_inference_enabled":False,
        "market_orders_enabled":False
    }


def real_inference(*args,**kwargs):
    raise RuntimeError("#94 DISABLED: no independent review, original #21 source-ready accepted event, #11 operator-bound settlement or unseen validation")


if __name__=="__main__":
    d=disabled_state()
    print(json.dumps({"status":d["status"],"registered_bands":len(d["illustrative_historical_beta_by_time_band_SYNTHETIC_ONLY"]),"real_accepted_events":d["original_B_real_accepted_events_in_freeze_ledger"]},indent=2))
