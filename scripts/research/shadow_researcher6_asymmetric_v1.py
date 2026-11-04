"""Disabled #55 prospective adapter and deterministic synthetic-only diagnostics.

No raw source collection, ingestion, model fitting or trade execution.
Production path is intentionally fail-closed until #21 accepts a real
source-timed B event, #11 binds a future outcome, and an independent
reviewer authorizes a separately frozen prospective candidate.
"""
from __future__ import annotations

import hashlib
import json
from datetime import datetime
from pathlib import Path

import numpy as np

from score_researcher6_asymmetric_logistic_v1 import (
    GRID, ID, OUTPUT, REGISTRY, ROOT, SKEWS, local_band, skewed_survival,
)

STATE = ROOT / "reports/research" / ID / "EXPERIMENTAL_SHADOW_STATE.json"
BASE_MODEL = ROOT / "reports/research/full_history_c1_b_shadow_v1/FROZEN_MODEL.json"
BASE_SCHEMA = ROOT / "reports/research/full_history_c1_b_shadow_v1/SHADOW_INPUT_SCHEMA.json"
FROZEN = ROOT / "reports/research/full_history_c1_b_shadow_v1/FREEZE_MANIFEST.json"
LEDGER = ROOT / "reports/research/full_history_c1_b_shadow_v1/shadow/LEDGER.jsonl"


def sha(data:bytes)->str:
    return hashlib.sha256(data).hexdigest()


def exact_source(expected:dict,path:Path)->bool:
    raw=path.read_bytes()
    if sha(raw)==expected["sha256"] and len(raw)==int(expected["bytes"]):
        return True
    # Frozen JSON was published on Windows with CRLF, Git normalized LF.
    restored=raw.replace(b"\n",b"\r\n") if b"\r\n" not in raw else b""
    return (bool(restored) and sha(restored)==expected["sha256"] and
            len(restored)==int(expected["bytes"]))


def export_disabled_state():
    original=json.loads((OUTPUT/"coefficients.json").read_text(encoding="utf-8"))
    scored_manifest=json.loads((OUTPUT/"manifest.json").read_text(encoding="utf-8"))
    if len(original)!=28 or sha((OUTPUT/"coefficients.json").read_bytes()) != scored_manifest["artifacts"]["coefficients.json"]["sha256"]:
        raise ValueError("#55 historical calibration state not frozen")
    base=json.loads(FROZEN.read_text(encoding="utf-8"))
    if (base["verdict"]!="PASS" or
            not exact_source(base["output"],BASE_MODEL) or
            not exact_source(base["input_schema"],BASE_SCHEMA)):
        raise ValueError("frozen 29-feature B source identity failed")
    entries=[json.loads(line) for line in LEDGER.read_text(encoding="utf-8").splitlines() if line.strip()]
    if (len(entries)!=1 or entries[0].get("entry_type")!="FREEZE"
            or entries[0].get("entry_hash")!=base["ledger_genesis_entry_hash"]):
        raise ValueError("#21 B ledger advanced or frozen genesis changed; disabled-state 0-event assertion stale")
    schema=json.loads(BASE_SCHEMA.read_text(encoding="utf-8"))
    if len(schema["ordered_model_feature_columns"])!=29:
        raise ValueError("not the original B 29 features")
    stations={}
    for f in original:
        st=f["station"]
        if st not in stations or f["test_end"]>stations[st]["reference_test_end"]:
            stations[st]={
                "reference_original_fold_id":f["fold_id"],
                "reference_test_end":f["test_end"],
                "calibration_end":f["calibration_end"],
                "original_B_scale_f":f["baseline_original_scale_f"],
                "band_skews":{b:v["skew"] for b,v in f["bands"].items()},
                "training_mechanism":"frozen original 30-day calibration, no after-test refit",
            }
    if set(stations)!=set(schema["station_timezones"]):
        raise ValueError("eight frozen stations not matched")
    payload={
        "schema_version":1,"experiment_id":ID,
        "status":"DISABLED_RESEARCH_ONLY_NO_CERTIFIED_INPUT_OR_CONFIRMATION",
        "candidate_enabled_for_real_events":False,
        "training_refit_performed":False,
        "training_fold_selection_rule":"Last original test fold per station, date determined without consulting test labels; calibration coefficients only",
        "frozen_experiment_registry_SHA256":sha(REGISTRY.read_bytes()),
        "calibration_coefficients_SHA256":sha((OUTPUT/"coefficients.json").read_bytes()),
        "original_B_model_SHA256":base["output"]["sha256"],
        "original_B_schema_SHA256":base["input_schema"]["sha256"],
        "source_settlement_fully_verified":False,
        "producer_accepted_event_count":0,
        "fresh_complete_eight_station_dates":0,
        "required_complete_eight_station_dates":75,
        "eligibility_start":"2026-11-05 only after exact source/model hash freeze and genuine #21 accepted event",
        "station_timezones":schema["station_timezones"],
        "stations":stations,
    }
    STATE.write_text(json.dumps(payload,sort_keys=True,indent=2)+"\n",encoding="utf-8")
    return payload


def synthetic_shadow(event:dict,state:dict):
    """Pure unit-test-only shape transform of an *already computed* B score.

    Never call this with production events. It cannot attest trusted B
    source receipts, model freshness, outcomes or external available time.
    """
    if state.get("candidate_enabled_for_real_events") is not False:
        raise ValueError("mock evaluator is not a production runtime")
    st=event["station"]
    if st not in state["stations"]:
        raise ValueError("unsupported station")
    instant=datetime.fromisoformat(event["decision_time_utc"].replace("Z","+00:00"))
    if instant.tzinfo is None:
        raise ValueError("naive decision timestamp rejected")
    if event["event_local_date"] < "2026-11-05":
        raise ValueError("pre-freeze historical event ineligible for prospective test")
    time_values=[]
    for name in ("source_cycle_utc","first_received_utc","feature_ready_utc","consumer_ready_utc"):
        timestamp=datetime.fromisoformat(event[name].replace("Z","+00:00"))
        if timestamp.tzinfo is None or timestamp>instant:
            raise ValueError("source stage is after decision or missing timezone")
        time_values.append(timestamp)
    if time_values != sorted(time_values):
        raise ValueError("source stage timestamps noncausal")
    band=local_band(event["decision_time_utc"],state["station_timezones"][st])
    skew=state["stations"][st]["band_skews"][band]
    mu=float(event["b_location_f"]);scale=float(event["b_scale_f"])
    if (not np.isfinite([mu,scale]).all() or scale<=0 or
            skew not in SKEWS):
        raise ValueError("invalid location, width or frozen skew")
    baseline=skewed_survival(np.array([mu]),scale,0.)[0]
    candidate=skewed_survival(np.array([mu]),scale,skew)[0]
    return {
        "status":"SYNTHETIC_DIAGNOSTIC_NOT_ACCEPTED_NO_DEPLOYMENT",
        "station":st,"event_local_date":event["event_local_date"],
        "decision_time_utc":event["decision_time_utc"],"time_band":band,
        "selected_skew":skew,"baseline_survival_40_to_110":baseline.tolist(),
        "candidate_survival_40_to_110":candidate.tolist(),
        "source_receipt_certified":False,
        "weather_outcome_ingested":False,
        "model_refit_performed":False,
    }


def prospective_shadow(event:dict):
    """No live event may be scored by this code without external approval."""
    raise RuntimeError(
        "candidate disabled: #21 real source-certified accepted B event and "
        "#11 authoritative future outcome unavailable; an independently audited "
        "prospective runtime freeze is also required"
    )


if __name__=="__main__":
    p=export_disabled_state()
    print(json.dumps({"status":p["status"],"stations":len(p["stations"]),
                      "real_accepted_events":p["producer_accepted_event_count"]},indent=2))
