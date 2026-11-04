"""Read-only, deterministic local readiness inventory for Researcher 4 #47.

Checks existing repository artifacts only; never requests weather data.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from researcher4_prospective_core_v1 import (
    DEFAULT_RUNTIME, ROOT, PROTOCOL, STATE, B_MANIFEST, EvidenceError,
    canonical, hash_file, load_records, strict_json,
)

LOCAL_LEDGER=ROOT/"reports/research/full_history_c1_b_shadow_v1/shadow/LEDGER.jsonl"
ACIS_REPORT=ROOT/"reports/research/intraday_daily_outcomes_full_history_v1/REPORT.md"
JULY_REPORT=ROOT/"reports/research/market_prior_correction/holdout_2026_07_01_25/analysis_report.md"


def inventory(producer_root:Path|None,runtime:Path) -> dict:
    policy=strict_json(PROTOCOL)
    rows=[]
    if LOCAL_LEDGER.is_file():
        rows=[json.loads(x) for x in LOCAL_LEDGER.read_text(encoding="utf-8").splitlines() if x.strip()]
    accepted=[]
    producer_status="NOT_CONNECTED"
    if producer_root is not None:
        root=producer_root.resolve()
        target=root/"data/raw/full_history_c1_b_shadow_event_v1/manifests"
        if target.exists() and target.is_dir():
            accepted=list(target.glob("*.json"))
        producer_status="HAS_ACCEPTED_MANIFESTS" if accepted else "NO_ACCEPTED_MANIFESTS"
    predictions=load_records(runtime,"predictions")
    outcomes=load_records(runtime,"outcomes")
    source_report=ACIS_REPORT.read_text(encoding="utf-8") if ACIS_REPORT.is_file() else ""
    july_report=JULY_REPORT.read_text(encoding="utf-8") if JULY_REPORT.is_file() else ""
    return {
        "experiment_id":policy["experiment_id"],
        "audit_status":"NO_FRESH_CONFIRMATION" if not predictions else "CHECK_PROSPECTIVE_EVENT_LEDGER",
        "protocol_sha256":hash_file(PROTOCOL),"parent_calibration_state_sha256":hash_file(STATE),
        "frozen_b_freeze_manifest_sha256":hash_file(B_MANIFEST),
        "frozen_b_ledger":{"path":"reports/research/full_history_c1_b_shadow_v1/shadow/LEDGER.jsonl",
                           "sha256":hash_file(LOCAL_LEDGER) if LOCAL_LEDGER.is_file() else None,
                           "entries":len(rows),
                           "entry_types":[r.get("entry_type") for r in rows],
                           "model_predictions":sum(r.get("entry_type")=="SHADOW_RUN" for r in rows)},
        "task21_producer":{"status":producer_status,"accepted_event_manifests_visible":len(accepted),
                           "producer_worktree_is_read_only":True},
        "researcher4_runtime":{"prediction_records":len(predictions),
                               "source_ready_live_captures":sum(x.get("fresh_source_ready_claimed") and x.get("mode")=="LIVE_AT_CAPTURE" for x in predictions),
                               "label_certificates":len(outcomes),
                               "eligible_exact_final_source_labels":sum(x.get("label_kind")=="EXACT_SETTLEMENT" for x in outcomes)},
        "prior_outcome_sources":[
            {"source":"full_history_ACIS_proxy","end":"2026-06-30",
             "source_report_sha256":hash_file(ACIS_REPORT) if source_report else None,
             "historical_fresh_confirmation":False,
             "reason":"ACIS proxy responses were archived in Sep 2026; receipt did not preserve historical first availability"},
            {"source":"market_prior_2026_07_01_25_consumed_holdout",
             "source_report_sha256":hash_file(JULY_REPORT) if july_report else None,
             "historical_fresh_confirmation":False,
             "reason":"previously evaluated holdout with lineage failure and synthetic outcome-availability assumptions"}
        ],
        "promotion_gate_status":"BLOCKED_ON_REAL_ACCEPTED_EVENT_AND_SOURCE_BOUND_PROSPECTIVE_OUTCOMES",
        "no_external_downloads":True
    }


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--producer-root",type=Path)
    parser.add_argument("--runtime",type=Path,default=DEFAULT_RUNTIME)
    parser.add_argument("--output",type=Path)
    args=parser.parse_args()
    output=inventory(args.producer_root,args.runtime)
    if args.output:
        args.output.parent.mkdir(parents=True,exist_ok=True)
        args.output.write_bytes(canonical(output))
    print(json.dumps(output,sort_keys=True,indent=2))
