"""Strictly delayed source-bound weather-only scoring for R4 prospective shadow.

The scorer cannot fit/modify any forecast. Missing, replayed, unverified or
post-label predictions are tracked but never considered fresh confirmation.
"""
from __future__ import annotations

import hashlib
import json
import math
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import numpy as np

from researcher4_prospective_core_v1 import (
    GRID, PROTOCOL, RULES, STATIONS, EvidenceError, canonical, hash_bytes, hash_file,
    load_policy, load_records, load_runtime_producer, record_ok, put_immutable,
    strict_json, timestamp, utc,
    verify_artifact, chain_ledger, accepted_ledger_event, verified_ledger_index
)


def paired_scores(pred: dict, label: dict) -> dict:
    truth = (float(label["label_f"]) >= GRID).astype(float)
    b = np.asarray(pred["b_survival"], dtype=float)
    c = np.asarray(pred["candidate_survival"], dtype=float)
    if len(b) != 71 or len(c) != 71:
        raise EvidenceError("paired prediction has wrong survival grid")
    crps_b = float(np.square(b-truth).sum())
    crps_c = float(np.square(c-truth).sum())
    center = float(pred["b_location_f"])
    y = float(label["label_f"])
    bwidth = float(pred["b_scale_f"])
    cwidth = float(pred["candidate_scale_f"])
    def pit(width):
        x = max(-40., min(40., (y-center)/width))
        return float(1/(1+math.exp(-x)))
    return {
        "station":pred["station"],"event_local_date":pred["event_local_date"],
        "decision_time_utc":pred["decision_time_utc"],
        "band":str(pred["band"]), "label_f":y, "b_location_f":center,
        "b_scale_f":bwidth, "candidate_scale_f":cwidth,
        "b_crps_f":crps_b,"candidate_crps_f":crps_c,"delta_crps_f":crps_c-crps_b,
        "b_50pct_covered":bool(abs(y-center)<=math.log(3)*bwidth),
        "candidate_50pct_covered":bool(abs(y-center)<=math.log(3)*cwidth),
        "b_90pct_covered":bool(abs(y-center)<=math.log(19)*bwidth),
        "candidate_90pct_covered":bool(abs(y-center)<=math.log(19)*cwidth),
        "b_pit":pit(bwidth),"candidate_pit":pit(cwidth),
        "b_abs_center_error_f":abs(y-center),
        "candidate_abs_center_error_f":abs(y-center),
        "label_kind":label["label_kind"],
        "capture_record_hash":pred["record_hash"],
        "outcome_record_hash":label["record_hash"],
        "outcome_first_public_time_utc":label["first_public_time_utc"],
        "outcome_source_received_time_utc":label["source_received_time_utc"],
        "outcome_source_version":label["source_version"]
    }


def verify_saved_sources(pred: dict, label: dict, index:dict|None=None) -> None:
    for path_key, sha_key in (
        ("producer_manifest_path","producer_manifest_sha256"),
    ):
        path=Path(pred[path_key])
        if not path.is_file() or hash_file(path)!=pred[sha_key]:
            raise EvidenceError(f"recorded producer artifact changed: {path}")
    producer_root=Path(pred["producer_root"])
    manifest=strict_json(Path(pred["producer_manifest_path"]))
    if manifest.get("event_id") != pred["event_id"]:
        raise EvidenceError("recorded producer event identity drift")
    receipts=manifest.get("source_receipts")
    if hash_bytes(canonical(receipts)) != pred["source_receipts_sha256"]:
        raise EvidenceError("captured source receipt set differs from producer manifest")
    for receipt in receipts:
        verify_artifact(producer_root,receipt,"replayed source evidence")
    for field in ("canonical_model_input","shadow_batch_manifest","prediction_distribution"):
        verify_artifact(producer_root,manifest[field],field)
    accepted_ledger_event(producer_root,pred["event_id"],
          pred["producer_manifest_sha256"],pred["model_input_sha256"],
          pred["producer_prediction_sha256"],manifest["model_shadow_ledger_entry_hash"],
          index=index)
    readiness=pred["readiness_certificate"]
    if readiness:
        cert=Path(readiness["path"])
        if not cert.is_file() or hash_file(cert)!=readiness["sha256"]:
            raise EvidenceError("original source consumer-ready certificate changed")
    for path_key,sha_key in (
        ("certificate_path","certificate_sha256"),("source_artifact_path","source_artifact_sha256")
    ):
        source=Path(label[path_key])
        if not source.is_file() or hash_file(source)!=label[sha_key]:
            raise EvidenceError(f"outcome source evidence changed: {source}")
    for key_a,key_h in (("original_raw_source_path","original_raw_source_sha256"),):
        source=Path(label[key_a])
        if not source.is_file() or hash_file(source)!=label[key_h]:
            raise EvidenceError("original raw label evidence modified")
    proof=label.get("operator_proof")
    if label["label_kind"]=="EXACT_SETTLEMENT":
        if not proof:
            raise EvidenceError("exact label lacks bound final revision proof")
        for path_key,sha_key in (("path","sha256"),("revision_evidence_path","revision_evidence_sha256")):
            p=Path(proof[path_key])
            if not p.is_file() or hash_file(p)!=proof[sha_key]:
                raise EvidenceError("bound exact-label operator/revision evidence changed")


def paired_classification(pred: dict, outcomes: list[dict], rules: dict,
                          index:dict|None=None) -> tuple[str, dict | None]:
    if pred["mode"]!="LIVE_AT_CAPTURE":
        return "REPLAY_ONLY", None
    if pred["candidate_status"]!="SUPPORTED":
        return "OUT_OF_SUPPORT", None
    if not pred["fresh_source_ready_claimed"] or pred["readiness_certificate"] is None:
        return "SOURCE_READINESS_UNVERIFIED", None
    if not outcomes:
        return "OUTCOME_MISSING", None
    live=[x for x in outcomes if x["mode"]=="LIVE_LABEL_RECEIPT"]
    if not live:
        return "REPLAY_LABEL_PRESENT", None
    # Multiple final revisions are not silently selected by their values or dates.
    categories = defaultdict(list)
    for entry in live:
        categories[entry["label_kind"]].append(entry)
    for group in categories.values():
        if len(group)>1:
            return "OUTCOME_VERSION_CONFLICT", None
    label=categories.get("EXACT_SETTLEMENT",[None])[0] or categories.get("ACIS_PROXY",[None])[0]
    if label is None:
        return "OUTCOME_MISSING", None
    # All scored predictions must have preceded the first-public label time and
    # the later local receipt. A later source correction can never rewrite the score.
    capture=utc(pred["captured_at_utc"])
    if not capture < utc(label["first_public_time_utc"]):
        return "PREDICTION_NOT_FROZEN_BEFORE_FIRST_PUBLIC_LABEL", None
    if not capture < utc(label["source_received_time_utc"]):
        return "PREDICTION_NOT_FROZEN_BEFORE_LABEL_RECEIPT", None
    verify_saved_sources(pred,label,index=index)
    if label["label_kind"]=="ACIS_PROXY":
        return "ACIS_PROXY_DIAGNOSTIC", label
    rule=rules["rules"][pred["station"]]
    if rule["window_semantics_status"]!="PROVEN" or label.get("operator_proof") is None:
        return "EXACT_OPERATOR_OR_REVISION_UNCERTIFIED", None
    return "EXACT_SETTLEMENT_CANDIDATE_FOR_AUDIT",label


def daily(rows: list[dict], metric: str) -> dict[str,dict[str,float]]:
    groups=defaultdict(lambda:defaultdict(list))
    for item in rows:
        groups[item["station"]][item["event_local_date"]].append(float(item[metric]))
    return {station:{day:float(np.mean(v)) for day,v in sorted(daymap.items())}
            for station,daymap in sorted(groups.items())}


def station_bootstrap(values: dict[str,dict[str,float]], seed: int, resamples: int):
    rng=np.random.default_rng(seed)
    cis={}
    pooled=np.zeros(resamples)
    stations=sorted(values)
    for station in stations:
        v=np.asarray(list(values[station].values()))
        draws=v[rng.integers(0,len(v),(resamples,len(v)))].mean(axis=1)
        cis[station]=[float(x) for x in np.quantile(draws,[.025,.975])]
        pooled+=draws/len(stations)
    return [float(x) for x in np.quantile(pooled,[.025,.975])],cis


def shared_week_bootstrap(values: dict[str,dict[str,float]], n: int, seed: int):
    rng=np.random.default_rng(seed)
    all_dates=sorted({d for s in values.values() for d in s})
    if len(all_dates)<14:
        return None
    arr=np.full((len(values),len(all_dates)),np.nan)
    for i,station in enumerate(sorted(values)):
        for j,day in enumerate(all_dates):
            if day in values[station]:
                arr[i,j]=values[station][day]
    draws=[]
    for _ in range(n):
        choices=[]
        while len(choices)<len(all_dates):
            start=int(rng.integers(0,len(all_dates)))
            choices.extend((start+k)%len(all_dates) for k in range(7))
        with np.errstate(invalid="ignore"):
            means=np.nanmean(arr[:,choices[:len(all_dates)]],axis=1)
        if np.all(np.isfinite(means)):
            draws.append(float(np.mean(means)))
    return [float(x) for x in np.quantile(draws,[.025,.975])]


def descriptive(rows: list[dict], protocol: dict) -> dict:
    if not rows:
        return {"decisions":0, "station_dates":0, "message":"no qualified paired labels"}
    delta=daily(rows,"delta_crps_f")
    stats={
        "decisions":len(rows),
        "station_dates":sum(len(v) for v in delta.values()),
        "distinct_stations":len(delta),
        "mean_equal_available_station_date_delta_crps_f":float(np.mean([np.mean(list(v.values())) for v in delta.values()])),
        "pooled_by_band":{}, "pooled_by_month":{},
    }
    for band in ("0","1","2"):
        subset=[r["delta_crps_f"] for r in rows if r["band"]==band]
        stats["pooled_by_band"][band]={"decisions":len(subset),"mean_delta_crps_f":float(np.mean(subset)) if subset else None}
    for month in sorted({r["event_local_date"][:7] for r in rows}):
        subset=[r["delta_crps_f"] for r in rows if r["event_local_date"].startswith(month)]
        stats["pooled_by_month"][month]={"decisions":len(subset),"mean_delta_crps_f":float(np.mean(subset))}
    return stats


def final_metric(rows: list[dict], policy: dict) -> dict:
    if not rows:
        raise EvidenceError("cannot score a prospective horizon without rows")
    settings=policy["confirmation"]
    dd=daily(rows,"delta_crps_f")
    if sorted(dd)!=sorted(STATIONS):
        raise EvidenceError("prospective scoring omitted a station")
    bdays=daily(rows,"b_crps_f")
    cdays=daily(rows,"candidate_crps_f")
    pooled=float(np.mean([np.mean(list(dd[s].values())) for s in STATIONS]))
    baseline=float(np.mean([np.mean(list(bdays[s].values())) for s in STATIONS]))
    candidate=float(np.mean([np.mean(list(cdays[s].values())) for s in STATIONS]))
    interval,station_cis=station_bootstrap(dd,settings["bootstrap_seed"],settings["bootstrap_resamples"])
    stations={}
    for station in STATIONS:
        subset=[r for r in rows if r["station"]==station]
        baseline_90=float(np.mean([r["b_90pct_covered"] for r in subset]))
        candidate_90=float(np.mean([r["candidate_90pct_covered"] for r in subset]))
        stations[station]={
            "station_dates":len(dd[station]),"decisions":len(subset),
            "b_equal_date_crps_f":float(np.mean(list(bdays[station].values()))),
            "candidate_equal_date_crps_f":float(np.mean(list(cdays[station].values()))),
            "delta_crps_f":float(np.mean(list(dd[station].values()))),
            "95pct_station_date_ci_f":station_cis[station],
            "b_central_50pct_coverage":float(np.mean([r["b_50pct_covered"] for r in subset])),
            "candidate_central_50pct_coverage":float(np.mean([r["candidate_50pct_covered"] for r in subset])),
            "b_central_90pct_coverage":baseline_90,
            "candidate_central_90pct_coverage":candidate_90,
            "b_mean_pit":float(np.mean([r["b_pit"] for r in subset])),
            "candidate_mean_pit":float(np.mean([r["candidate_pit"] for r in subset])),
            "b_pit_outside_5_95":float(np.mean([(r["b_pit"]<.05 or r["b_pit"]>.95) for r in subset])),
            "candidate_pit_outside_5_95":float(np.mean([(r["candidate_pit"]<.05 or r["candidate_pit"]>.95) for r in subset])),
        }
    cb=np.asarray([r["candidate_crps_f"] for r in rows])
    pb=np.asarray([r["b_crps_f"] for r in rows])
    tail=float(np.quantile(cb,.99)-np.quantile(pb,.99))
    wins=sum(v["delta_crps_f"]<0 for v in stations.values())
    safety_station=all(v["95pct_station_date_ci_f"][0]<=0 for v in stations.values())
    safety_coverage=all(v["candidate_central_90pct_coverage"]-v["b_central_90pct_coverage"] >= -settings["maximum_station_central_90pct_coverage_drop"] for v in stations.values())
    weekly=shared_week_bootstrap(dd,settings["bootstrap_resamples"],settings["bootstrap_seed"]+1)
    pass_primary=(pooled <= -settings["practical_gain_minimum_f"] and interval[1]<0
                  and weekly is not None and weekly[1]<0
                  and wins>=settings["minimum_station_point_gains"]
                  and safety_station and tail<=settings["maximum_p99_crps_degradation_f"]
                  and safety_coverage)
    return {
        "equal_station_date_b_crps_f":baseline,
        "equal_station_date_candidate_crps_f":candidate,
        "delta_equal_station_date_crps_f":pooled,
        "station_stratified_date_bootstrap_95pct_ci_f":interval,
        "joint_station_seven_day_block_bootstrap_95pct_ci_f":weekly,
        "stations_improved":wins, "station_safety_pass":safety_station,
        "station_central_90pct_coverage_safety_pass":safety_coverage,
        "delta_p99_crps_f":tail,
        "delta_p95_absolute_center_error_f":0.0,
        "b_ge5f_center_error_rate":float(np.mean([r["b_abs_center_error_f"]>=5 for r in rows])),
        "candidate_ge5f_center_error_rate":float(np.mean([r["candidate_abs_center_error_f"]>=5 for r in rows])),
        "forecast_clocks":descriptive(rows,policy),
        "station_results":stations,"weather_score_gate_pass":pass_primary,
        "verdict":"METRIC_PASS_PENDING_INDEPENDENT_SOURCE_AUDIT" if pass_primary else "NO_GO_PROSPECTIVE_WEATHER_SKILL"
    }


def accepted_daytime_events(forecasts:list[dict], producer_root:Path|None=None,
                            *, index:dict|None=None) -> tuple[dict, list[str]]:
    """Enumerate the *whole* #21 accepted event ledger, including uncaptured keys."""
    from zoneinfo import ZoneInfo
    rules=strict_json(RULES)["rules"]
    roots={str(Path(x["producer_root"]).resolve()) for x in forecasts}
    if producer_root is not None:
        roots.add(str(producer_root.resolve()))
    if len(roots)>1:
        raise EvidenceError("multiple active #21 producer roots need a separately frozen source-version protocol")
    if not roots:
        return {},[]
    root=Path(next(iter(roots)))
    ledger=root/"data/raw/full_history_c1_b_shadow_event_v1/EVENT_LEDGER.jsonl"
    if not ledger.exists() and not forecasts:
        # The #21 producer has not emitted its first event. The immutable
        # runtime binding still exists so a later event will start the clock.
        return {},[]
    entries=index["events"] if index is not None else chain_ledger(
        ledger,expected_first="GENESIS")[1:]
    expected={}
    started=[]
    for e in entries:
        if e.get("entry_type")!="SHADOW_EVENT":
            raise EvidenceError("unexpected #21 event ledger record")
        station=e["station"]
        if station not in STATIONS:
            continue
        day=e["event_local_date"]
        started.append(day)
        if station not in rules:
            raise EvidenceError("unknown event station on frozen settlement rules")
        moment=utc(e["decision_time_utc"])
        civil=moment.astimezone(ZoneInfo(rules[station]["civil_timezone"]))
        minutes=civil.hour*60+civil.minute
        if 300<=minutes<=1140 and civil.date().isoformat()==day:
            entrykey=(station,day,timestamp(moment))
            if entrykey in expected:
                raise EvidenceError("duplicate accepted producer decision key")
            expected[entrykey] = (minutes%15==0)
    return expected,sorted(set(started))


def evaluate(runtime: Path, *, now=None, _verified_index:dict|None=None,
             persist:bool=True) -> dict:
    spec,_,rules=load_policy()
    forecasts=load_records(runtime,"predictions")
    outcomes=load_records(runtime,"outcomes")
    producer_root=load_runtime_producer(runtime)
    root=producer_root or (Path(forecasts[0]["producer_root"])
                           if forecasts and "producer_root" in forecasts[0] else None)
    ledger_index=(_verified_index if _verified_index is not None else
                  verified_ledger_index(root) if root is not None else None)
    linked=defaultdict(list)
    for x in outcomes:
        linked[(x["station"],x["event_local_date"])].append(x)
    strata=defaultdict(list)
    counts=Counter()
    for pred in forecasts:
        status,label=paired_classification(pred,linked.get((pred["station"],pred["event_local_date"]),[]),
                                            rules,index=ledger_index)
        counts[status]+=1
        if label is not None:
            strata[label["label_kind"]].append(paired_scores(pred,label))
    fresh=strata["EXACT_SETTLEMENT"]
    accepted, producer_dates=accepted_daytime_events(forecasts,producer_root,index=ledger_index)
    # The first producer-accepted event starts the clock, including out-of-grid
    # or missing-source-ready events. Missing captures cannot shift start later.
    first_event_dates=producer_dates
    settings=spec["confirmation"]
    start=(date.fromisoformat(first_event_dates[0])+timedelta(days=1)) if first_event_dates else None
    end=start+timedelta(days=settings["maximum_elapsed_calendar_days_from_first_full_day"]) if start else None
    paired_keys={(r["station"],r["event_local_date"],timestamp(utc(r["decision_time_utc"]))) for r in fresh}
    station_coverage=defaultdict(lambda:{"accepted_daytime_events":0,
                                         "on_grid_accepted":0,
                                         "supported_paired":0,
                                         "missing_supported":0})
    for (station,day,clock),is_supported in accepted.items():
        if start and start<=date.fromisoformat(day)<end:
            stats=station_coverage[(station,day)]
            stats["accepted_daytime_events"]+=1
            if is_supported:
                stats["on_grid_accepted"]+=1
                if (station,day,clock) in paired_keys:
                    stats["supported_paired"]+=1
                else:
                    stats["missing_supported"]+=1
    for k,stat in station_coverage.items():
        count=stat["accepted_daytime_events"]
        stat["supported_fraction"]=stat["on_grid_accepted"]/count if count else 0
        stat["complete"]=(count>0 and stat["on_grid_accepted"]>0 and
                          stat["supported_fraction"]>=settings["minimum_frozen_study_support_fraction"] and
                          stat["missing_supported"]==0)
    grouped=defaultdict(set)
    for (station,day),stat in station_coverage.items():
        if stat["complete"]:
            grouped[day].add(station)
    complete_dates=sorted(k for k,v in grouped.items() if v==set(STATIONS))
    required=settings["required_complete_8_station_dates"]
    selected=complete_dates[:required]
    metric=None
    # The publication grace must not end at 00:00 UTC while western stations
    # are still inside their fixed-LST calendar day.
    after_grace=(max(
        datetime.combine(end+timedelta(days=7),datetime.min.time(),tzinfo=timezone.utc)
        - timedelta(minutes=rule["standard_utc_offset_minutes"])
        for rule in rules["rules"].values()) if end else None)
    horizon_closed=bool(after_grace and now is not None and now>=after_grace)
    eligible_producer_hash=hash_bytes(canonical(sorted(
        (st,day,clock,on_grid) for (st,day,clock),on_grid in accepted.items()
        if start is not None and start<=date.fromisoformat(day)<end)))
    cohort_lock=None
    cohort_conflict=False
    # A full 75-date cohort must exist before fixing its identity. If the
    # owner exports a pre-cutoff source certificate after an outage, we must
    # not permanently lock an incomplete subset simply because the scanner
    # happened to run first. Labels whose *source receipt* was beyond the
    # seven-day grace cannot enter a confirmation cohort.
    final_rows=[r for r in fresh if (not horizon_closed or
                utc(r["outcome_source_received_time_utc"])<=after_grace)]
    if horizon_closed:
        grouped_final=defaultdict(set)
        final_keys={(r["station"],r["event_local_date"],timestamp(utc(r["decision_time_utc"])))
                    for r in final_rows}
        for (station,day),stats in station_coverage.items():
            expected_keys={(s,d,k) for (s,d,k),supported in accepted.items()
                           if s==station and d==day and supported}
            if (stats["supported_fraction"]>=settings["minimum_frozen_study_support_fraction"]
                and expected_keys and expected_keys.issubset(final_keys)):
                grouped_final[day].add(station)
        complete_dates=sorted(d for d,group in grouped_final.items() if group==set(STATIONS))
        selected=complete_dates[:required]
    selected_evidence_hash=hash_bytes(canonical(sorted(
        (r["station"],r["event_local_date"],r["decision_time_utc"],
         r["capture_record_hash"],r["outcome_record_hash"])
        for r in final_rows if r["event_local_date"] in selected)))
    lock_path=runtime/"control"/"final_cohort_lock.json"
    if horizon_closed and (lock_path.exists() or (persist and len(selected)>=required)):
        proposal={
            "schema_version":1,"type":"FINAL_PREDECLARED_75_DATE_COHORT",
            "first_full_day":start.isoformat(),"end_exclusive":end.isoformat(),
            "eligible_producer_event_universe_sha256":eligible_producer_hash,
            "selected_pair_evidence_sha256":selected_evidence_hash,
            "locked_first_complete_dates":selected,
            "complete_eight_station_dates_at_freeze":len(complete_dates),
            "protocol_sha256":hash_file(PROTOCOL),
            "not_an_automatic_promotion":True
        }
        if lock_path.exists():
            cohort_lock=record_ok(lock_path)
            if any(cohort_lock.get(k)!=proposal[k] for k in (
                    "first_full_day","end_exclusive","eligible_producer_event_universe_sha256",
                    "locked_first_complete_dates","selected_pair_evidence_sha256",
                    "protocol_sha256")):
                # A new final label/revision or backfilled #21 event must not
                # move the first-75-date sample after the score was revealed.
                # Retain the original cohort and fail closed instead.
                cohort_conflict=True
        else:
            cohort_lock=put_immutable(lock_path,proposal)
        selected=cohort_lock["locked_first_complete_dates"]
    # No confirmatory selection until the fixed full 90-day capture horizon
    # and seven-day publication grace have both expired. Otherwise a late label
    # could make an earlier date complete and revise the selected first 75.
    if cohort_conflict:
        status="FROZEN_COHORT_CHANGED_AFTER_FINALIZATION_NO_GO"
    elif horizon_closed and len(selected)>=required and cohort_lock is not None:
        subset=[r for r in final_rows if r["event_local_date"] in selected]
        metric=final_metric(subset,spec)
        status=("METRIC_PASS_REQUIRES_INDEPENDENT_SOURCE_CONFIRMATION"
                if metric["weather_score_gate_pass"] else "NO_GO_PROSPECTIVE_WEATHER_SKILL")
    elif horizon_closed and len(selected)>=required:
        status="FINALIZATION_SNAPSHOT_REQUIRED"
    elif not start:
        status="WAITING_FOR_FIRST_REAL_ACCEPTED_EVENT"
    elif horizon_closed:
        status="COVERAGE_NO_GO"
    elif end and (now is not None and now.date() >= end):
        status="PENDING_FINAL_LABEL_PUBLICATION_WINDOW"
    else:
        status="ACCRUING_NOT_YET_CONFIRMABLE"
    all_hashes=sorted(x["record_hash"] for x in [*forecasts,*outcomes])
    # A monitoring state changes after the horizon or label-receipt grace.
    # Freeze that phase into the snapshot identity so later status transitions
    # never rewrite/collide with previously immutable score snapshots.
    producer_hash=hash_bytes(canonical(sorted((st,day,clock,on_grid) for (st,day,clock),on_grid in accepted.items())))
    input_digest=hash_bytes(canonical({"protocol_sha256":hash_file(PROTOCOL),
                                       "inputs":all_hashes,"producer_universe":producer_hash,
                                       "monitor_phase":status}))
    result={
        "experiment_id":spec["experiment_id"],"status":status,
        "model_state_sha256":spec["parent_state_sha256"],
        "protocol_sha256":hash_file(PROTOCOL),
        "input_set_sha256":input_digest,
        "producer_accepted_event_universe_sha256":producer_hash,
        "all_producer_accepted_daytime_event_count":len(accepted),
        "raw_accepted_events":len(forecasts),"stored_outcome_certificates":len(outcomes),
        "event_quality_counts":dict(sorted(counts.items())),
        "source_segregation":"EXACT_SETTLEMENT can count only with bound sources, ACIS_PROXY always diagnostic",
        "proxy_diagnostic":descriptive(strata["ACIS_PROXY"],spec),
        "exact_settlement_preliminary":descriptive(fresh,spec),
        "confirmation_start_first_full_day":None if start is None else start.isoformat(),
        "confirmation_end_exclusive":None if end is None else end.isoformat(),
        "confirmation_final_scoring_after_utc":None if after_grace is None else timestamp(after_grace),
        "confirmatory_horizon_closed":horizon_closed,
        "eligible_horizon_event_universe_sha256":eligible_producer_hash,
        "final_cohort_lock_record_hash":None if cohort_lock is None else cohort_lock["record_hash"],
        "selected_pair_evidence_sha256":selected_evidence_hash,
        "final_cohort_reselection_or_revision_conflict":cohort_conflict,
        "required_complete_8_station_dates":required,
        "complete_date_count":len(complete_dates),
        "first_eligible_complete_dates":selected,
        "complete_dates_discovered_all":complete_dates,
        "station_date_coverage":{f"{station}/{day}":stat for (station,day),stat in sorted(station_coverage.items())},
        "prospective_metric":metric,
        "independent_external_verification_pending":True,
        "operational_c1_b_modified":False,
        "market_trades_or_prices_used":False
    }
    if not persist:
        # High-frequency monitoring has a replaceable status file in the
        # supervisor. Immutable daily/label/final score snapshots remain
        # available, but do not duplicate a growing date-coverage table for
        # every accepted minute-level update (tens of thousands of files).
        return result
    # The digest keys an immutable result snapshot. An updated label set writes
    # another snapshot; nothing rewrites the previous scored comparison.
    snapshot_path=runtime/"evaluations"/f"{input_digest}.json"
    if snapshot_path.exists():
        x=record_ok(snapshot_path)
        if canonical({k:v for k,v in x.items() if k!="record_hash"})!=canonical(result):
            raise EvidenceError("existing immutable evaluation snapshot differs")
        return x
    return put_immutable(snapshot_path,result)
