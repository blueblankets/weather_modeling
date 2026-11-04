"""Optional, gated C1+B shadow width inference from frozen OOF calibration.

Uses no new source collection. Never modifies the accepted C1+B producer.
Build a fixed post-OOF state, then apply it only to future accepted B event
predictions. Neither mode authorizes live trading or silently enables a model.

Usage:
  python scripts/research/shadow_researcher4_online_width_v1.py --build-state
  python scripts/research/shadow_researcher4_online_width_v1.py --input events.csv --output trial.csv
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import importlib.util
import json
import math
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np

ROOT=Path(__file__).resolve().parents[2]
NAME="researcher4_online_width_v1"
SCORE=ROOT/"scripts/research/score_researcher4_online_width_v1.py"
REG=ROOT/"experiments/registry/researcher4_online_width_v1.json"
STATE=ROOT/"reports/research/researcher4_online_width_v1/shadow/CALIBRATION_STATE.json"
FROZEN_B_POLICY=ROOT/"reports/research/full_history_c1_b_shadow_v1/config.json"
ZONES={"KATL":"America/New_York","KAUS":"America/Chicago","KBOS":"America/New_York",
       "KDEN":"America/Denver","KLAX":"America/Los_Angeles","KMSY":"America/Chicago",
       "KPHX":"America/Phoenix","KSEA":"America/Los_Angeles"}
GRID=np.arange(40,111,dtype=float)
FORBIDDEN=("label","outcome","settlement","market","price","payout","result")


def sha(path):
    with path.open("rb") as f:return hashlib.file_digest(f,"sha256").hexdigest()


def canonical(x):return (json.dumps(x,sort_keys=True,separators=(",",":"))+"\n").encode("utf-8")


def calibrated_survival(location: float,scale: float)->np.ndarray:
    if not (math.isfinite(location) and math.isfinite(scale) and scale>0):
        raise ValueError("nonfinite or nonpositive B prediction")
    return 1/(1+np.exp(-np.clip((location-GRID)/scale,-40,40)))


def build_state()->dict:
    module=importlib.util.module_from_spec(spec:=importlib.util.spec_from_file_location("online_width_frozen",SCORE))
    assert spec.loader
    spec.loader.exec_module(module)
    reg=json.loads(REG.read_text(encoding="utf-8"))
    rows=module.read_parent(reg)
    m=np.asarray(reg["model"]["scale_multipliers"])
    per_day=module.aggregate_days(rows,module.scored_matrix(rows,m))
    final_date=max(r["event_local_date"] for r in rows)
    cutoff=(date.fromisoformat(final_date)+timedelta(days=1)).isoformat()
    last_label_embargo=(date.fromisoformat(final_date)+timedelta(days=8)).isoformat()
    frozen_b_start=json.loads(FROZEN_B_POLICY.read_text(encoding="utf-8"))["prospective_start_event_local_date"]
    earliest=max(last_label_embargo, frozen_b_start)
    factors={}
    diagnostics={}
    for station in sorted(ZONES):
        factors[station]={};diagnostics[station]={}
        for band in range(3):
            _,info=module.choose_multiplier(per_day,station,band,cutoff,reg["model"])
            factors[station][str(band)]=info["multiplier"]
            diagnostics[station][str(band)]=info
    result={"schema_version":1,"mode":"SHADOW_ONLY_NOT_APPROVED_FOR_LIVE_OR_SETTLEMENT",
            "fit_input_sha256":reg["parent_predictions_sha256"],"registry_sha256":sha(REG),
            "training_last_event_date":final_date,"earliest_eligible_event_date":earliest,
            "label_embargo_earliest_date":last_label_embargo,
            "frozen_b_prospective_start_date":frozen_b_start,
            "frozen_b_config_sha256":sha(FROZEN_B_POLICY),
            "time_bands_civil_local":["05:00-09:59","10:00-14:59","15:00-19:00"],
            "station_time_band_factors":factors,"training_support":diagnostics,
            "no_market_or_trade_data":True,"requires_accepted_b_event":True}
    STATE.parent.mkdir(parents=True,exist_ok=True)
    STATE.write_bytes(canonical(result))
    return result


def apply_one(row:dict,state:dict)->dict:
    if state.get("mode")!="SHADOW_ONLY_NOT_APPROVED_FOR_LIVE_OR_SETTLEMENT":
        raise RuntimeError("shadow state not explicitly gated")
    st=row["station"]
    if st not in ZONES:raise ValueError("unknown station")
    event=date.fromisoformat(row["event_local_date"])
    if event<date.fromisoformat(state["earliest_eligible_event_date"]):
        raise ValueError("event date precedes safe historical calibration cutoff")
    stamp=datetime.fromisoformat(row["decision_time_utc"].replace("Z","+00:00"))
    if stamp.utcoffset() is None:raise ValueError("timestamp must be UTC aware")
    clock=stamp.astimezone(ZoneInfo(ZONES[st]))
    if clock.date()!=event:raise ValueError("event local date differs from civil decision date")
    hour=clock.hour*60+clock.minute
    if hour<300 or hour>1140 or hour%15:raise ValueError("outside studied civil-local decision support")
    band="0" if hour<600 else "1" if hour<900 else "2"
    loc=float(row["b_location_f"]);scale=float(row["b_scale_f"])
    base=calibrated_survival(loc,scale)
    stored=np.asarray([float(x) for x in row["b_survival"].split("|")])
    if len(stored)!=71 or not np.allclose(base,stored,atol=1e-8,rtol=0):
        raise ValueError("upstream B probabilities do not match frozen center/scale")
    factor=float(state["station_time_band_factors"][st][band])
    post=calibrated_survival(loc,scale*factor)
    if np.any(np.diff(post)>1e-12):raise ValueError("nonmonotone candidate probabilities")
    return {"station":st,"event_local_date":str(event),"decision_time_utc":row["decision_time_utc"],
            "b_location_f":loc,"b_scale_f":scale,"candidate_scale_f":scale*factor,
            "width_multiplier":factor,"model_status":"SHADOW_UNCONFIRMED",
            "candidate_survival":"|".join(f"{v:.10f}" for v in post)}


def apply_file(input_path:Path,output_path:Path)->int:
    if not STATE.is_file():raise RuntimeError("no frozen shadow calibration state; run --build-state")
    state=json.loads(STATE.read_text(encoding="utf-8"))
    if state["registry_sha256"]!=sha(REG):raise RuntimeError("registry identity changed")
    if state.get("frozen_b_config_sha256")!=sha(FROZEN_B_POLICY):
        raise RuntimeError("frozen B prospective policy identity changed")
    with input_path.open("r",encoding="utf-8",newline="") as f:
        rd=csv.DictReader(f)
        names=rd.fieldnames or []
        if any(any(x in name.lower() for x in FORBIDDEN) for name in names):
            raise ValueError("prediction input must not contain outcome or market fields")
        required={"station","event_local_date","decision_time_utc","b_location_f","b_scale_f","b_survival"}
        if not required.issubset(names):raise ValueError("missing required accepted B probability columns")
        rows=[apply_one(r,state) for r in rd]
    if not rows:raise ValueError("empty prediction batch")
    output_path.parent.mkdir(parents=True,exist_ok=True)
    with output_path.open("w",encoding="utf-8",newline="") as f:
        writer=csv.DictWriter(f,fieldnames=list(rows[0]),lineterminator="\n")
        writer.writeheader();writer.writerows(rows)
    return len(rows)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--build-state",action="store_true")
    p.add_argument("--input",type=Path)
    p.add_argument("--output",type=Path)
    a=p.parse_args()
    if a.build_state and a.input is None and a.output is None:
        x=build_state();print(json.dumps({"mode":x["mode"],"training_last_event_date":x["training_last_event_date"],"earliest_eligible_event_date":x["earliest_eligible_event_date"],"stations":len(x["station_time_band_factors"]),"path":str(STATE)},indent=2))
    elif not a.build_state and a.input and a.output:
        print(f"shadow rows: {apply_file(a.input,a.output)}")
    else:raise SystemExit("choose --build-state or both --input and --output")
