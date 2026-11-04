"""Researcher 4 downstream prospective shadow capture / outcome / monitor CLI.

All inputs are existing local files. The accepted C1+B producer (#21) and
settlement/market stream (#11) are independent and unchanged by this script.

Examples:
  python scripts/research/run_researcher4_width_prospective_v1.py inspect
  python scripts/research/run_researcher4_width_prospective_v1.py scan --producer-root /weather_markets/.worktrees/.../event-driven-c1b-shadow-producer-v1
  python scripts/research/run_researcher4_width_prospective_v1.py capture --producer-root ... --manifest ... --readiness-cert ...
  python scripts/research/run_researcher4_width_prospective_v1.py outcome --source-root ... --certificate ...
  python scripts/research/run_researcher4_width_prospective_v1.py evaluate

Use --mode replay for local, historical or synthetic plumbing diagnostics.
Replay never qualifies as prospective even if timestamps in files look recent.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

from researcher4_prospective_core_v1 import (
    DEFAULT_RUNTIME, EvidenceError, capture, hash_file, ingest_outcome, load_policy,
    load_records, record_ok,
)
from score_researcher4_width_prospective_v1 import evaluate


def report_state(runtime: Path) -> dict:
    spec, state, _ = load_policy()
    p=load_records(runtime, "predictions")
    y=load_records(runtime, "outcomes")
    ev=load_records(runtime, "evaluations")
    return {
        "status":"WAITING_FOR_ACCEPTED_EVENTS" if not p else "FROZEN_PROSPECTIVE_EVIDENCE",
        "experiment_id":spec["experiment_id"],"accepted_parent_model_unchanged":True,
        "parent_state_sha256":spec["parent_state_sha256"],
        "start_boundary":state["earliest_eligible_event_date"],
        "captured_prediction_events":len(p),
        "captured_prospective_with_source_ready":sum(x["mode"]=="LIVE_AT_CAPTURE" and x["fresh_source_ready_claimed"] for x in p),
        "replay_diagnostic_events":sum(x["mode"]=="REPLAY_DIAGNOSTIC" for x in p),
        "out_of_studied_support":sum(x["candidate_status"]!="SUPPORTED" for x in p),
        "certified_outcome_documents":len(y),
        "evaluation_snapshots":len(ev),
        "source_certificates":dict(Counter(yx["label_kind"] for yx in y)),
        "fresh_confirmation_complete":False
    }


def batch_scan(args) -> dict:
    if args.producer_root is None:
        raise EvidenceError("scan needs --producer-root")
    root=args.producer_root.resolve()
    directory=(root/"data/raw/full_history_c1_b_shadow_event_v1/manifests").resolve()
    if not directory.is_relative_to(root):
        raise EvidenceError("producer manifest folder escaped its root")
    if not directory.is_dir():
        return {"status":"WAITING_FOR_FIRST_ACCEPTED_PRODUCER_MANIFEST",
                "scanned":0,"results":{},"errors":[],"runtime":str(args.runtime)}
    results=Counter()
    failures=[]
    for path in sorted(directory.glob("*.json")):
        cert=args.cert_dir / f"{path.stem}.json" if args.cert_dir else None
        try:
            entry=capture(root,path,args.runtime,mode=args.mode,ready_cert=cert if cert and cert.is_file() else None)
            results[entry["candidate_status"]]+=1
            if not entry["fresh_source_ready_claimed"]:
                results["UNVERIFIED_CONSUMER_READY"]+=1
        except (EvidenceError,FileNotFoundError) as exc:
            results["REJECTED"]+=1
            failures.append({"manifest":str(path),"reason":str(exc)})
    return {"scanned":sum(results.values())-results["UNVERIFIED_CONSUMER_READY"],
            "results":dict(results), "errors":failures[:30], "runtime":str(args.runtime)}


def parse_args():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--runtime",type=Path,default=DEFAULT_RUNTIME,
                   help="append-once local evidence store, ignored by Git")
    commands=p.add_subparsers(dest="action",required=True)
    commands.add_parser("inspect")
    commands.add_parser("evaluate")
    cap=commands.add_parser("capture")
    cap.add_argument("--producer-root",type=Path,required=True)
    cap.add_argument("--manifest",type=Path,required=True)
    cap.add_argument("--readiness-cert",type=Path)
    cap.add_argument("--mode",choices=["live","replay"],default="live")
    label=commands.add_parser("outcome")
    label.add_argument("--certificate",type=Path,required=True)
    label.add_argument("--source-root",type=Path,required=True)
    label.add_argument("--mode",choices=["live","replay"],default="live")
    for name in ("scan","watch"):
        scan=commands.add_parser(name)
        scan.add_argument("--producer-root",type=Path,required=True)
        scan.add_argument("--cert-dir",type=Path,help="optional event-id keyed external consumer-ready certificate directory")
        scan.add_argument("--mode",choices=["live","replay"],default="live")
        scan.add_argument("--poll-seconds",type=float,default=5.,help="watch only, must be between 1 and 60")
    return p.parse_args()


def main() -> int:
    args=parse_args()
    try:
        if args.action=="inspect":
            result=report_state(args.runtime)
        elif args.action=="capture":
            result=capture(args.producer_root,args.manifest,args.runtime,mode=args.mode,
                           ready_cert=args.readiness_cert)
        elif args.action=="outcome":
            result=ingest_outcome(args.certificate,args.source_root,args.runtime,mode=args.mode)
        elif args.action=="evaluate":
            result=evaluate(args.runtime,now=datetime.now(timezone.utc))
        elif args.action=="scan":
            result=batch_scan(args)
        else:
            if not 1<=args.poll_seconds<=60:
                raise EvidenceError("--poll-seconds must be in [1,60]")
            while True:
                result=batch_scan(args)
                print(json.dumps(result,sort_keys=True,indent=2),flush=True)
                time.sleep(args.poll_seconds)
        if args.action!="watch":
            print(json.dumps(result,sort_keys=True,indent=2))
        return 0
    except (EvidenceError,KeyError,ValueError,FileNotFoundError,OverflowError) as exc:
        print(f"REJECTED: {exc}",file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        return 130


if __name__=="__main__":
    raise SystemExit(main())
