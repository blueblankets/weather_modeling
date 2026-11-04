"""#71 no-label source: three consecutive issued-HRRR 2m forecast heating increments.

Use only locally frozen Stage1 station/month forecast caches, plus #56 source-only
original B selected-HRRR-cycle proofs. No new download, weather observation,
label, model fitting or score.
"""
from __future__ import annotations

import bisect
import csv
import gzip
import io
import json
import math
from collections import Counter,defaultdict
from datetime import timedelta
from pathlib import Path

import materialize_full_history_feature_mechanisms_v1 as orig
import prove_researcher5_signed_A_B_lineage_v1 as previous

ROOT=orig.ROOT
STAGE=previous.STAGE
EXPERIMENT="researcher5_hrrr_thermal_curvature_v1"
DIR=ROOT/"reports/research"/EXPERIMENT/"lineage"
DEST=DIR/"HRRR_ISSUED_THERMAL_HOURLY.csv.gz"
MANIFEST=DIR/"MANIFEST.json"
ORIGINAL=ROOT/"reports/research/researcher5_hrrr_signed_geometry_v1/lineage/A_B_SELECTED_CYCLES.csv.gz"
ORIGINAL_MANIFEST=ORIGINAL.parent/"MANIFEST.json"
ORIGINAL_SHA="f265ae3c227d9a2cd4e56bbb7c796a13cd83865f2f7ad5c92e7da380825ec420"
ORIGINAL_MANIFEST_SHA="5e80fcf58ccbc6c3a749ae05451c73dd4f6625684f092561c29f4b8c30d774bf"
STAGE_SHA="3c9f3d456b4a90efaae1867c2446cd7310f7b8d53c162cdf5c799095885b3325"
FIELDS=["station","event_local_date","decision_time_utc","hrrr_cycle_utc","hrrr_hourly_cycle_utc",
        "hourly_delta1_f","hourly_delta2_f","hourly_delta3_f","forecast_t0_utc","forecast_t3_utc",
        "forecast_source_sha256","missing_reason"]


def sha(p):return orig.sha(p)


def simple_forecast_features(selected,decision,day_end):
    if selected is None:return None,"no_assumed_issued_HRRR_cycle",None,None
    temp={}
    for valid,value in selected["series"]:
        if valid in temp and abs(temp[valid]-value)>1e-8:
            raise RuntimeError("ambiguous duplicate HRRR temperature valid time")
        if not math.isfinite(value):raise RuntimeError("invalid issued HRRR temperature")
        temp[valid]=value
    times=sorted(temp)
    idx=bisect.bisect_right(times,decision)
    if idx<1:return None,"missing_model_issued_temperature_at_decision",None,None
    t0=times[idx-1]
    if not timedelta(0)<=decision-t0<=timedelta(hours=1):
        return None,"issued_initial_temperature_stale",None,None
    future=[t for t in times[idx:] if decision<t<day_end and t<=decision+timedelta(hours=3)]
    if len(future)<3:return None,"missing_3_forward_HRRR_temperature_hours",None,None
    t1,t2,t3=future[:3]
    if not (t1-t0==t2-t1==t3-t2==timedelta(hours=1)):
        return None,"nonconsecutive_issued_temperature_hour_spacing",None,None
    vals=[temp[t1]-temp[t0],temp[t2]-temp[t1],temp[t3]-temp[t2]]
    return vals,"",t0,t3


def load_keys():
    if sha(ORIGINAL)!=ORIGINAL_SHA or sha(ORIGINAL_MANIFEST)!=ORIGINAL_MANIFEST_SHA:
        raise RuntimeError("historical label-free original A/B source proof changed")
    meta=json.loads(ORIGINAL_MANIFEST.read_text())
    if not (meta["all_keys_A_and_B_same_HRRR_selected_cycle"] is True and
            meta["all_signed_A_values_match_reconstruction"] is True and
            meta["labels_or_outcomes_read"] is False):
        raise RuntimeError("original A/B model source proof lost signed forecast provenance")
    by=defaultdict(lambda:defaultdict(list))
    with gzip.open(ORIGINAL,"rt",encoding="utf-8",newline="") as f:
        for r in csv.DictReader(f):
            if r["hrrr_selected_cycle_utc"]!=r["a_forecast_selected_cycle_utc"]:
                raise RuntimeError("original A vs B cycle disagreement")
            by[r["station"]][r["event_local_date"][:7]].append(r)
    if sum(len(rows) for months in by.values() for rows in months.values())!=62472:
        raise RuntimeError("wrong original frozen source-proof population")
    return by,meta


def generate():
    if DEST.exists() or MANIFEST.exists():
        raise RuntimeError("original thermal future forecast source is immutable once materialized")
    cfg_path=ROOT/"configs/full_history_feature_mechanisms_v1.json"
    cfg=json.loads(cfg_path.read_text())
    panel_path=STAGE/"PANEL_MANIFEST.json"
    if sha(panel_path)!=STAGE_SHA:
        raise RuntimeError("frozen Stage1 source identity changed")
    panel=json.loads(panel_path.read_text())
    wanted,original=load_keys()
    if set(wanted)!=set(panel["stations"]):raise RuntimeError("frozen eight station universe changed")
    rules=json.loads((ROOT/cfg["settlement_rules"]).read_text())["rules"]
    age=float(cfg["forecast_max_staleness_hours"]["hrrr"])
    if age!=6.:raise RuntimeError("frozen Stage1 HRRR staleness policy changed")
    DEST.parent.mkdir(parents=True,exist_ok=True)
    stats=Counter()
    used={}
    stations={}
    with DEST.open("wb") as raw:
        with gzip.GzipFile(filename="",fileobj=raw,mode="wb",mtime=0,compresslevel=7) as gz:
            with io.TextIOWrapper(gz,encoding="utf-8",newline="") as output:
                writer=csv.DictWriter(output,fieldnames=FIELDS,lineterminator="\n")
                writer.writeheader()
                for st in sorted(wanted):
                    prep=STAGE/"prepared"/st
                    cpath=prep/"forecast_records.csv.gz"
                    original_source=original["station_source_evidence"][st]["canonical_prepared_forecast_sha256"]
                    if sha(cpath)!=original_source:
                        raise RuntimeError("not the original canonical model forecast source")
                    cmanifest=prep/"forecast_cycle_month_cache/manifest.json"
                    expected=panel["merge_provenance"]["prepared_forecast_verification"][st]["cache_manifest_sha256"]
                    if sha(cmanifest)!=expected:raise RuntimeError("original station cache digest changed")
                    cm=json.loads(cmanifest.read_text())
                    if cm["canonical_forecast_sha256"]!=original_source:
                        raise RuntimeError("cache does not bind original B/HRRR issued source")
                    station_counts=Counter()
                    cache={}
                    for month in sorted(wanted[st]):
                        cycles=previous.loads_forecast_month(prep,month,cm,cache)
                        for mm in (orig.previous_month(month),month,orig.next_month(month)):
                            p=prep/f"forecast_cycle_month_cache/cycle_{mm}.forecast-shard.gz"
                            if p.exists():
                                if mm not in cm["shards"] or sha(p)!=cm["shards"][mm]["sha256"]:
                                    raise RuntimeError("forecast month cache changed after original Stage1 proof")
                                used[f"{st}:{mm}"]={"sha256":sha(p),"bytes":p.stat().st_size}
                        for row in sorted(wanted[st][month],key=lambda r:(r["event_local_date"],r["decision_time_utc"])):
                            date_s=row["event_local_date"]
                            decision_s=row["decision_time_utc"]
                            decision=orig.dt(decision_s)
                            _,end=orig.day_bounds(date_s,rules[st]["standard_utc_offset_minutes"])
                            selected=orig.select_cycle(cycles["hrrr"],decision,age)
                            original_cycle=row["hrrr_selected_cycle_utc"]
                            new_cycle=selected["cycle"].strftime("%Y-%m-%dT%H:%M:%SZ") if selected else ""
                            if original_cycle!=new_cycle:
                                raise RuntimeError(f"fresh source selection not same ORIGINAL B cycle: {st} {date_s} {decision_s}")
                            vals,reason,t0,t3=simple_forecast_features(selected,decision,end)
                            writer.writerow(dict(zip(FIELDS,[st,date_s,decision_s,original_cycle,new_cycle,
                                        *("" if vals is None else f"{x:.12g}" for x in (vals or (None,None,None))),
                                        t0.strftime("%Y-%m-%dT%H:%M:%SZ") if t0 else "",
                                        t3.strftime("%Y-%m-%dT%H:%M:%SZ") if t3 else "",
                                        original_source,reason])))
                            stats["rows"]+=1
                            stats["available"]+=int(vals is not None)
                            station_counts["rows"]+=1
                            station_counts["available"]+=int(vals is not None)
                            if reason:stats["missing_"+reason]+=1
                        print(f"HOURLY HRRR SOURCE ONLY {st} {month} rows={station_counts['rows']} available={station_counts['available']}",flush=True)
                    stations[st]={"forecast_source_sha256":original_source,
                                  "original_cache_manifest_sha256":sha(cmanifest),
                                  "rows":station_counts["rows"],"available":station_counts["available"]}
    if stats["rows"]!=62472:raise RuntimeError("original B original source key population incomplete")
    meta={"experiment_id":EXPERIMENT,
          "status":"LABEL_FREE_ISSUED_HRRR_HOURLY_TEMPERATURE_ONLY_ASSUMED_AVAILABLE_NOT_CERTIFIED",
          "source_stage1_manifest_sha256":STAGE_SHA,"source_config_sha256":sha(cfg_path),
          "original_A_B_source_proof_sha256":ORIGINAL_SHA,"original_A_B_source_manifest_sha256":ORIGINAL_MANIFEST_SHA,
          "script_sha256":sha(Path(__file__)),"output_file":DEST.name,"output_sha256":sha(DEST),
          "output_bytes":DEST.stat().st_size,"output_rows":stats["rows"],"fields":FIELDS,
          "source_counts":dict(stats),"stations":stations,"verified_shards":used,
          "no_observations_outcomes_or_market_read":True,"model_fitting_or_scoring_performed":False,
          "first_receipt_and_feature_ready_certified":False,"operational_model_changed":False}
    MANIFEST.write_bytes((json.dumps(meta,sort_keys=True,indent=2,allow_nan=False)+"\n").encode())
    return {"status":meta["status"],"rows":stats["rows"],"available":stats["available"],
            "csv_sha256":sha(DEST),"manifest_sha256":sha(MANIFEST)}


if __name__=="__main__":
    print(json.dumps(generate(),indent=2))
