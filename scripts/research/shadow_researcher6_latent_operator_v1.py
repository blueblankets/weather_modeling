"""#95 disabled, synthetic-only two-mode source/operator adapter.

Original frozen B 29 features, #55 signed skew, and original #70 as-of
source-max archived SHA must remain authentic. This never accepts a real
event or emits a live tradable probability. The candidate has NO_ADVANCE.
"""
from __future__ import annotations
import json
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo
import numpy as np

from score_researcher6_latent_operator_mixture_v1 import (
    ROOT,ID,REGISTRY,OUT,REF70,SHA70,prior,
    regime_feature,mix_survival
)
import shadow_researcher6_split_tail_v1 as frozen

BASE=ROOT/"reports/research/full_history_c1_b_shadow_v1"
DEST=ROOT/"reports/research"/ID/"DISABLED_PROSPECTIVE_READINESS.json"


def disabled_state():
    manifest=json.loads((OUT/"manifest.json").read_text(encoding="utf8"))
    metrics=json.loads((OUT/"metrics.json").read_text(encoding="utf8"))
    weekly=OUT/"weekly_parameters.json"
    if metrics["registered_verdict"]!="NO_ADVANCE":
        raise RuntimeError("this adapter is only certified as disabled NO_ADVANCE research")
    if (prior.sha(REGISTRY)!=manifest["registry_sha256"] or
        prior.sha(REF70)!=SHA70 or
        prior.sha(prior.REF55)!=manifest["original_55_sha256"] or
        prior.sha(prior.COEF55)!=manifest["original_55_coefficients_sha256"] or
        prior.sha(weekly)!=manifest["artifacts"]["weekly_parameters.json"]["sha256"]):
        raise RuntimeError("#95 registered input/coefficient/scored artifact hash drift")
    freeze=json.loads((BASE/"FREEZE_MANIFEST.json").read_text(encoding="utf8"))
    if not (freeze["verdict"]=="PASS" and
        frozen.frozen_asset_matches(BASE/"FROZEN_MODEL.json",freeze["output"]) and
        frozen.frozen_asset_matches(BASE/"SHADOW_INPUT_SCHEMA.json",freeze["input_schema"])):
        raise RuntimeError("original B model/schema hash drift")
    schema=json.loads((BASE/"SHADOW_INPUT_SCHEMA.json").read_text(encoding="utf8"))
    if (len(schema["ordered_model_feature_columns"])!=29 or
        "max_temp_so_far_f" not in schema["required_operator_columns"]):
        raise RuntimeError("original B 29 features/operator max field missing")
    ledger=[json.loads(x) for x in (BASE/"shadow/LEDGER.jsonl").read_text(encoding="utf8").splitlines() if x.strip()]
    if (len(ledger)!=1 or ledger[0].get("entry_type")!="FREEZE" or
        ledger[0].get("entry_hash")!=freeze["ledger_genesis_entry_hash"]):
        raise RuntimeError("original frozen B ledger advanced; no zero-event claim")
    states=json.loads(weekly.read_text(encoding="utf8"))
    last=max(x["week_monday"] for x in states)
    shape={x["band"]:float(x["selected_lambda"]) for x in states if x["week_monday"]==last}
    if set(shape)!={"morning","midday","late"}:
        raise RuntimeError("historical three original clock bands incomplete")
    out={
        "experiment_id":ID,
        "status":"DISABLED_NEGATIVE_DEVELOPMENT_ONLY",
        "real_inference_enabled":False,
        "independent_model_review_complete":False,
        "original_B_29feature_sha256":freeze["output"]["sha256"],
        "original_B_schema_sha256":freeze["input_schema"]["sha256"],
        "required_original_B_feature_count":29,
        "original_B_operator_columns":schema["required_operator_columns"],
        "original_B_genesis_hash":freeze["ledger_genesis_entry_hash"],
        "original_B_real_accepted_events_in_freeze_ledger":0,
        "original_55_coefficients_sha256":prior.SHACOEF,
        "original_source_asof_max_predictions_sha256":SHA70,
        "registered_model_sha256":prior.sha(REGISTRY),
        "historical_week_state_sha256":prior.sha(weekly),
        "historical_last_week_SYNTHETIC_ONLY":last,
        "historical_last_lambda_by_clock_SYNTHETIC_ONLY":shape,
        "source_first_public_receive_parser_ready_certified":False,
        "ACIS_plus7day_publication_certified":False,
        "Kalshi_settlement_station_operator_revision_bound":False,
        "source_station_timezones":schema["station_timezones"],
        "genuinely_future_complete_eight_station_dates":0,
        "required_future_complete_dates":75,
        "max_future_cohort_calendar_days":90,
        "next_gate":"An independent, preregistered prospective model after NO_ADVANCE; #21 receipt-certified original B event; #11 exact settlement and quote operator binding; 75 genuinely unseen complete station-dates"
    }
    DEST.write_text(json.dumps(out,sort_keys=True,indent=2)+"\n",encoding="utf8")
    return out


def synthetic_only(event,state):
    if state.get("real_inference_enabled") is not False:
        raise RuntimeError("disabled synthetic adapter refuses live enablement")
    st=event["station"]
    if st not in state["source_station_timezones"]:
        raise ValueError("not original source station")
    decision=datetime.fromisoformat(event["decision_time_utc"].replace("Z","+00:00"))
    if decision.tzinfo is None or event["event_local_date"]<"2026-11-05":
        raise ValueError("historically exposed or timezone-naive synthetic event")
    receipts=[]
    for key in ("source_cycle_utc","first_received_utc","parser_ready_utc","feature_ready_utc","consumer_ready_utc"):
        t=datetime.fromisoformat(event[key].replace("Z","+00:00"))
        if t.tzinfo is None or t>decision:
            raise ValueError("future or timezone-naive historical source receipt")
        receipts.append(t)
    if receipts!=sorted(receipts):
        raise ValueError("source receipt/ready chronology inverted")
    zone=state["source_station_timezones"][st]
    local=decision.astimezone(ZoneInfo(zone))
    clock=local.hour+local.minute/60
    band=next((n for n,l,r in (("morning",5,9),("midday",9,14),("late",14,19.001)) if l<=clock<r),None)
    if band is None:raise ValueError("decision outside original source clock band")
    mu=np.array([float(event["original_B_location_f"])])
    scale=np.array([float(event["original_B_scale_f"])])
    skew=np.array([float(event["original_55_skew"])])
    max_so_far=np.array([float(event["max_temp_so_far_f"])])
    h=regime_feature(mu,max_so_far,[event["decision_time_utc"]],zone)
    lam=state["historical_last_lambda_by_clock_SYNTHETIC_ONLY"][band]
    w=lam*h
    original=mix_survival(np.arange(40.,111.)[None,:],mu[:,None],scale[:,None],skew[:,None],np.array([0.])[:,None])[0]
    candidate=mix_survival(np.arange(40.,111.)[None,:],mu[:,None],scale[:,None],skew[:,None],w[:,None])[0]
    return {
        "status":"SYNTHETIC_ONLY_NO_REAL_SOURCE_EVENT",
        "station":st,"time_band":band,"historical_example_lambda":float(lam),
        "original_B_location_f":float(mu[0]),"source_max_so_far_f":float(max_so_far[0]),
        "original_55_survival_40_to_110":original.tolist(),
        "hypothetical_two_mode_survival_40_to_110":candidate.tolist(),
        "source_receipt_proven":False,"executable_market_output":False
    }


def real_inference(*args,**kwargs):
    raise RuntimeError("#95 DISABLED: registered NO_ADVANCE, no independently certified live source/operator or fresh confirmation")


if __name__=="__main__":
    result=disabled_state()
    print(json.dumps({"status":result["status"],"original_B_events":result["original_B_real_accepted_events_in_freeze_ledger"]},indent=2))
