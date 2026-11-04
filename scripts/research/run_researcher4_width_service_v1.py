"""Operational, read-only-to-upstream Researcher 4 #47 shadow supervisor.

One foreground invocation services *both* #21 accepted forecasts and delayed
#11 exported local outcome certificates, then evaluates the frozen paired
weather-score cohort. Never collects source data or modifies C1+B.

    python scripts/research/run_researcher4_width_service_v1.py once \
       --producer-root <clean #21 checkout> --ready-dir <reviewed receipts> \
       --outcome-cert-dir <#11 local export> --outcome-source-root <#11 sources>

    python scripts/research/run_researcher4_width_service_v1.py watch \
       --producer-root ... --ready-dir ... --outcome-cert-dir ... \
       --outcome-source-root ... --poll-seconds 30

Missing #21/#11 events are ordinary WAITING states, not synthetic success.
The supervisor never changes or repairs an upstream producer/source file.
"""
from __future__ import annotations

import argparse
import contextlib
import json
import os
import sys
import time
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path

from researcher4_prospective_core_v1 import (
    DEFAULT_RUNTIME, EvidenceError, bind_runtime_producer, capture, chain_ledger,
    event_key, hash_file, ingest_outcome, load_policy, load_records,
    load_runtime_producer, record_ok, strict_json, timestamp, utc, within,
    verified_ledger_index, put_immutable,
)
from score_researcher4_width_prospective_v1 import evaluate


@contextlib.contextmanager
def single_writer(runtime: Path):
    """OS advisory lock, automatically released on crash or forced shutdown.

    A persistent lockfile is *not* a lease: its existence cannot strand a
    restarted supervisor. The lock is held through prediction, label and
    evaluation operations, including operator commands using this runner.
    """
    runtime.mkdir(parents=True, exist_ok=True)
    path=runtime/"control"/"operational.lock"
    path.parent.mkdir(parents=True,exist_ok=True)
    with path.open("a+b") as handle:
        if path.stat().st_size==0:
            handle.write(b"\0");handle.flush();os.fsync(handle.fileno())
        handle.seek(0)
        if os.name=="nt":
            import msvcrt
            try:
                msvcrt.locking(handle.fileno(),msvcrt.LK_NBLCK,1)
            except OSError as exc:
                raise EvidenceError("another #47 writer holds this runtime lock") from exc
        else:
            import fcntl
            try:
                fcntl.flock(handle.fileno(),fcntl.LOCK_EX|fcntl.LOCK_NB)
            except OSError as exc:
                raise EvidenceError("another #47 writer holds this runtime lock") from exc
        try:
            yield
        finally:
            handle.seek(0)
            if os.name=="nt":
                msvcrt.locking(handle.fileno(),msvcrt.LK_UNLCK,1)
            else:
                fcntl.flock(handle.fileno(),fcntl.LOCK_UN)


def atomic_operational_status(path: Path, status: dict) -> None:
    """Replaceable dashboard/cache only; NEVER evidentiary capture."""
    path.parent.mkdir(parents=True,exist_ok=True)
    temporary=path.with_suffix(f".{os.getpid()}.tmp")
    try:
        with temporary.open("xb") as f:
            f.write((json.dumps(status,sort_keys=True,indent=2,allow_nan=False)+"\n").encode())
            f.flush();os.fsync(f.fileno())
        os.replace(temporary,path)
    finally:
        if temporary.exists():
            temporary.unlink()


def read_accepted(root: Path, index:dict|None=None) -> list[dict]:
    index=index or verified_ledger_index(root)
    events=[]
    for item in index["events"]:
        if item.get("entry_type")!="SHADOW_EVENT":
            raise EvidenceError("non-event entry in #21 producer ledger")
        path=within(root,item["event_manifest_path"])
        if not path.is_file() or hash_file(path)!=item["event_manifest_sha256"]:
            raise EvidenceError(f"durably accepted #21 event manifest missing or mutated: {path}")
        events.append({"ledger":item,"path":path})
    return events


def witness_append_only_ledger(runtime:Path, index:dict) -> dict|None:
    """Persist and verify a monotone producer prefix across service restarts."""
    entries=index["ledger_entries"]
    directory=runtime/"ledger_witness"
    older=sorted(directory.glob("*.json")) if directory.is_dir() else []
    if older:
        previous=record_ok(older[-1])
        sequence=previous["last_sequence"]
        if len(entries)<=sequence or entries[sequence]["entry_hash"]!=previous["last_entry_hash"]:
            raise EvidenceError("producer event ledger rolled back or forked after a prior R4 observation")
        if previous["producer_root"]!=index["producer_root"]:
            raise EvidenceError("ledger witness belongs to another producer")
    if not entries:
        return None
    last=entries[-1]
    if older and record_ok(older[-1])["last_sequence"]==last["sequence"]:
        return record_ok(older[-1])
    return put_immutable(directory/f"{last['sequence']:012d}_{last['entry_hash']}.json",{
        "schema_version":1,"type":"PRODUCER_APPEND_ONLY_PREFIX_WITNESS",
        "producer_root":index["producer_root"],
        "last_sequence":last["sequence"],
        "last_entry_hash":last["entry_hash"],
        "checked_event_ledger_sha256":index["event_ledger_sha256"],
        "checked_model_ledger_sha256":index["model_ledger_sha256"],
        "not_a_source_publication_time_certificate":True
    })


def collect_tick(*, runtime: Path, producer_root: Path, ready_dir:Path|None,
                 outcome_cert_dir:Path|None, outcome_source_root:Path|None,
                 now:datetime|None=None, replay_only:bool=False) -> dict:
    """One complete transaction-like cycle, with strict forecast-before-label order.

    A single-writer OS lock prevents racing writers; immutable files survive
    crashes independently. On restart re-enumerate the whole #21 event ledger
    and #11 export, rather than trusting any mutable checkpoint.
    """
    injected_clock = now is not None
    now=now or datetime.now(timezone.utc)
    if now.tzinfo is None or now.utcoffset()!=timedelta(0):
        raise EvidenceError("service clock must be UTC-aware")
    now=now.astimezone(timezone.utc)
    with single_writer(runtime):
        binding=bind_runtime_producer(runtime,producer_root)
        root=load_runtime_producer(runtime)
        spec,_,_=load_policy()
        last_status_path=runtime/"control"/"last_operational_status.json"
        last_status=strict_json(last_status_path) if last_status_path.is_file() else None
        daily_boundary=(last_status is None or
                        last_status.get("asof_utc","")[:10] != timestamp(now)[:10])
        existing_outcomes=len(list((runtime/"outcomes").glob("*.json"))) if (runtime/"outcomes").is_dir() else 0
        for attempt in range(3):
            try:
                verified=verified_ledger_index(root)
                break
            except EvidenceError as exc:
                if ("changed during hash-chain verification" not in str(exc)
                    and "truncated producer ledger JSON" not in str(exc)) or attempt==2:
                    raise
                time.sleep(0.15)
        ledger_witness=witness_append_only_ledger(runtime,verified)
        accepted=read_accepted(root,index=verified)
        counts=Counter()
        problems=[]
        max_delay=timedelta(seconds=spec["capture_policy"]["maximum_live_capture_delay_seconds"])
        for envelope in accepted:
            row=envelope["ledger"]; event_id=row["event_id"]
            key=event_key(row["station"],row["event_local_date"],row["decision_time_utc"])
            target=runtime/"predictions"/f"{key}.json"
            if target.exists():
                prev=record_ok(target)
                if (prev["event_id"]!=event_id or
                    prev["producer_manifest_sha256"]!=row["event_manifest_sha256"]):
                    raise EvidenceError(f"saved forecast conflicts with durable #21 ledger: {event_id}")
                if not (runtime/"calibration_state"/f"{prev['candidate_state_sha256']}.json").is_file():
                    raise EvidenceError("restart recovery discovered missing calibration snapshot")
                if daily_boundary:
                    old_certificate=prev.get("readiness_certificate")
                    # Full source, model, scorer and prediction byte audit once
                    # per day and always when a paired score is computed.
                    capture(root,envelope["path"],runtime,mode="live",
                            ready_cert=Path(old_certificate["path"]) if old_certificate else None,
                            now=now if injected_clock else None,
                            _verified_index=verified)
                counts["ALREADY_FROZEN"]+=1
                continue
            readiness=ready_dir/f"{event_id}.json" if ready_dir else None
            if readiness is not None and not readiness.is_file():
                readiness=None
            event_now=now if injected_clock else datetime.now(timezone.utc)
            decision=utc(row["decision_time_utc"])
            if replay_only:
                mode="replay"
            elif event_now > decision+max_delay:
                mode="late_recovery"
            elif event_now < decision:
                counts["WAITING_FOR_DECISION_CLOCK"]+=1
                continue
            elif readiness is None:
                # Do not permanently freeze an unverified source-ready status
                # while #11's proof might arrive within the live capture limit.
                counts["WAITING_FOR_READINESS_CERTIFICATE"]+=1
                continue
            else:
                mode="live"
            try:
                saved=capture(root,envelope["path"],runtime,mode=mode,
                              ready_cert=readiness,now=now if injected_clock else None,
                              _verified_index=verified)
                counts[{"live":"LIVE_FROZEN","late_recovery":"LATE_CAPTURE_UNCONFIRMED",
                        "replay":"REPLAY_DIAGNOSTIC"}[mode]]+=1
                if saved["candidate_status"]!="SUPPORTED":
                    counts["OUT_OF_STUDIED_TIME_GRID"]+=1
            except (EvidenceError,ValueError,KeyError,FileNotFoundError) as exc:
                counts["REJECTED_CAPTURE"]+=1
                problems.append({"type":"capture","event_id":event_id,"detail":str(exc)})
        # Source outcomes are never read until AFTER all capture attempts.
        if outcome_cert_dir is not None:
            if outcome_source_root is None:
                raise EvidenceError("--outcome-cert-dir requires --outcome-source-root")
            if not outcome_cert_dir.is_dir():
                counts["WAITING_FOR_OUTCOME_CERT_EXPORT"]+=1
            else:
                for cert_path in sorted(outcome_cert_dir.glob("*.json")):
                    try:
                        body=strict_json(cert_path)
                        key=(body["station"],body["event_local_date"],
                             body["label_kind"],str(body["source_version"]))
                        # A source version cannot be silently replaced by a
                        # different certificate; ingest_outcome is idempotent.
                        digest=hash_file(cert_path)
                        output=ingest_outcome(cert_path,outcome_source_root,runtime,
                                              mode="replay" if replay_only else "live",
                                              now=now if injected_clock else None)
                        if output["certificate_sha256"]!=digest:
                            raise EvidenceError("source certificate hash disagrees with stored outcome")
                        counts["LABEL_CERTIFICATES_PRESENT"]+=1
                    except (EvidenceError,KeyError,TypeError,ValueError,FileNotFoundError) as exc:
                        counts["REJECTED_OUTCOME"]+=1
                        problems.append({"type":"outcome","certificate":str(cert_path),"detail":str(exc)})
        outcome_total=len(list((runtime/"outcomes").glob("*.json"))) if (runtime/"outcomes").is_dir() else 0
        new_outcomes=outcome_total-existing_outcomes
        try:
            # Forecast evidence is already immutable at each update. Persist
            # full scoring snapshots only at daily checkpoints, new labels,
            # or terminal horizon transitions; transient per-tick monitoring
            # lives in a single replaceable non-evidence control record.
            save_snapshot=bool(daily_boundary or new_outcomes or
                               (last_status and last_status.get("score_status","").startswith("PENDING_FINAL_LABEL")))
            score=evaluate(runtime,now=now,_verified_index=verified,
                           persist=save_snapshot)
            if score["status"]=="FINALIZATION_SNAPSHOT_REQUIRED":
                # Status-only monitoring cannot freeze an evidentiary cohort.
                # Explicitly write the immutable finalized comparison under
                # the same single-writer lock once the source window closes.
                score=evaluate(runtime,now=now,_verified_index=verified,
                               persist=True)
                save_snapshot=True
            score_status=score["status"]
            snapshot_id=score["input_set_sha256"]
        except (EvidenceError,KeyError,TypeError,ValueError,FileNotFoundError) as exc:
            # Integrity failures must be visible as failures, not silently
            # interpreted as no-data or successful historical confirmation.
            score_status="EVALUATION_INTEGRITY_BLOCKED"
            snapshot_id=None
            counts["EVALUATION_FAILED"]+=1
            problems.append({"type":"evaluation","detail":str(exc)})
        output={
            "schema_version":1,
            "type":"R4_OPERATIONAL_MONITOR_NOT_PROSPECTIVE_EVIDENCE",
            "asof_utc":timestamp(now),
            "producer_binding_hash":binding["record_hash"],
            "producer_ledger_witness_hash":None if ledger_witness is None else ledger_witness["record_hash"],
            "accepted_producer_event_count":len(accepted),
            "counts":dict(sorted(counts.items())),
            "rejected_or_pending_details":problems[:50],
            "rejected_or_pending_truncated":max(0,len(problems)-50),
            "score_status":score_status,
            "score_input_set_sha256":snapshot_id,
            "new_outcome_certificates":new_outcomes,
            "full_evaluation_snapshot_persisted":bool(
                score_status!="EVALUATION_INTEGRITY_BLOCKED" and save_snapshot),
            "replay_only":replay_only,
            "default_C1_B_unchanged":True,
            "independent_source_audit_required":True
        }
        atomic_operational_status(runtime/"control"/"last_operational_status.json",output)
        return output


def terminal_integrity_failure(result:dict)->bool:
    return (result["score_status"] in (
                "EVALUATION_INTEGRITY_BLOCKED",
                "FROZEN_COHORT_CHANGED_AFTER_FINALIZATION_NO_GO")
            or result["counts"].get("REJECTED_CAPTURE",0)>0
            or result["counts"].get("REJECTED_OUTCOME",0)>0)


def parse_args():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("action",choices=["once","watch","status"])
    p.add_argument("--runtime",type=Path,default=DEFAULT_RUNTIME)
    p.add_argument("--producer-root",type=Path)
    p.add_argument("--ready-dir",type=Path)
    p.add_argument("--outcome-cert-dir",type=Path)
    p.add_argument("--outcome-source-root",type=Path)
    p.add_argument("--poll-seconds",type=float,default=30.0)
    p.add_argument("--replay-only",action="store_true",
                   help="permanently mark any new replayed event and outcome as diagnostic")
    return p.parse_args()


def main() ->int:
    args=parse_args()
    try:
        if args.action=="status":
            path=args.runtime/"control"/"last_operational_status.json"
            print(json.dumps(strict_json(path) if path.exists() else
                             {"status":"NOT_INITIALIZED"},indent=2,sort_keys=True))
            return 0
        if args.producer_root is None:
            raise EvidenceError("once/watch requires --producer-root")
        if args.outcome_cert_dir is not None and args.outcome_source_root is None:
            raise EvidenceError("outcome cert source root required")
        if args.action=="watch" and not 1<=args.poll_seconds<=300:
            raise EvidenceError("watch poll must be 1-300 seconds")
        if (args.action=="watch" and not args.replay_only and
            (args.outcome_cert_dir is None or args.outcome_source_root is None)):
            raise EvidenceError("live watch requires both --outcome-cert-dir and --outcome-source-root; run once without them only as a readiness check")
        while True:
            result=collect_tick(
                runtime=args.runtime,producer_root=args.producer_root,
                ready_dir=args.ready_dir,outcome_cert_dir=args.outcome_cert_dir,
                outcome_source_root=args.outcome_source_root,
                replay_only=args.replay_only)
            print(json.dumps(result,indent=2,sort_keys=True),flush=True)
            if terminal_integrity_failure(result):
                # An operator must review mutated evidence / cohort conflict.
                # Never keep running an apparently healthy infinite watcher.
                return 2
            if args.action=="once":
                return 0
            time.sleep(args.poll_seconds)
    except KeyboardInterrupt:
        return 130
    except (EvidenceError,KeyError,TypeError,ValueError,FileNotFoundError,PermissionError,OSError) as exc:
        print(f"REJECTED: {exc}",file=sys.stderr)
        return 2


if __name__=="__main__":
    raise SystemExit(main())
