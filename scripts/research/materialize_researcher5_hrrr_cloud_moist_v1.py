"""Label-free HRRR_supp cloud/moisture forecast future-path sidecar, #68.

Only reads existing SHA-pinned canonical Stage1 forecast month caches and the
already proven label-free #56 original A/B same-HRRR-cycle decision source.
No new weather data, test labels, model fitting, or future observations.
"""
from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import io
import json
import math
from collections import Counter, defaultdict
from datetime import timedelta
from pathlib import Path

import materialize_full_history_feature_mechanisms_v1 as orig
import prove_researcher5_signed_A_B_lineage_v1 as previous_proof

ROOT = orig.ROOT
EXPERIMENT = "researcher5_hrrr_cloud_moist_path_v1"
DEST = ROOT / "reports/research" / EXPERIMENT / "lineage"
SOURCE = ROOT / "reports/research/researcher5_hrrr_signed_geometry_v1/lineage/A_B_SELECTED_CYCLES.csv.gz"
SOURCE_MANIFEST = SOURCE.parent / "MANIFEST.json"
EXPECTED_SOURCE_SHA = "f265ae3c227d9a2cd4e56bbb7c796a13cd83865f2f7ad5c92e7da380825ec420"
EXPECTED_SOURCE_MANIFEST = "5e80fcf58ccbc6c3a749ae05451c73dd4f6625684f092561c29f4b8c30d774bf"
EXPECTED_STAGE = "3c9f3d456b4a90efaae1867c2446cd7310f7b8d53c162cdf5c799095885b3325"
FIELDS = ("station", "event_local_date", "decision_time_utc", "hrrr_cycle_utc", "hrrr_supp_cycle_utc",
          "cloud_end_minus_start_pct", "cloud_mean_minus_start_pct",
          "dewpoint_depression_end_minus_start_f", "forecast_first_valid_utc", "forecast_last_valid_utc",
          "forecast_source_sha256", "missing_reason")
MAX_AGE_HOURS = 6.  # use frozen HRRR supplemental family policy from original cfg; verify rather than assume


def sha(path: Path) -> str:
    return orig.sha(path)


def as_json(obj: dict) -> bytes:
    return (json.dumps(obj, sort_keys=True, indent=2, allow_nan=False) + "\n").encode("utf-8")


def read_original_proof():
    if sha(SOURCE) != EXPECTED_SOURCE_SHA or sha(SOURCE_MANIFEST) != EXPECTED_SOURCE_MANIFEST:
        raise RuntimeError("original label-free A/B issued source proof drift")
    proof = json.loads(SOURCE_MANIFEST.read_text(encoding="utf-8"))
    if not (proof["all_keys_A_and_B_same_HRRR_selected_cycle"] and
            proof["all_signed_A_values_match_reconstruction"] and
            proof["all_B_HRRR_remaining_max_match_canonical_A_issued_forecast_cycle"] and
            proof["labels_or_outcomes_read"] is False):
        raise RuntimeError("original label-free cycle proof failed its historical contract")
    by_station = defaultdict(lambda: defaultdict(list))
    with gzip.open(SOURCE,"rt",encoding="utf-8",newline="") as stream:
        for row in csv.DictReader(stream):
            if row["hrrr_selected_cycle_utc"] != row["a_forecast_selected_cycle_utc"]:
                raise RuntimeError("parent B and HRRR A selected different issued cycle")
            by_station[row["station"]][row["event_local_date"][:7]].append(row)
    if sum(len(x) for v in by_station.values() for x in v.values()) != 62472:
        raise RuntimeError("parent label-free source proof population changed")
    return by_station, proof


def load_shard(p: Path):
    """Only source-issued temp/cloud/dewpoint model forecasts, not observations."""
    result = {"hrrr": {}, "hrrr_supp": {}}
    with gzip.open(p,"rt",encoding="utf-8",newline="") as handle:
        reader=csv.DictReader(handle)
        required={"model","cycle_utc","valid_time_utc","variable","member","value","assumed_available_at_utc","availability_certified"}
        if not required.issubset(reader.fieldnames or []):
            raise RuntimeError("canonical forecast shard fields changed")
        for r in reader:
            name=r["model"]
            if name not in result or r["member"]!="":continue
            var=r["variable"]
            if (name=="hrrr" and var!="temperature_2m") or (name=="hrrr_supp" and var not in ("total_cloud_cover","dewpoint_2m")):
                continue
            cycle=r["cycle_utc"]
            stamp=orig.dt(cycle)
            available=orig.dt(r["assumed_available_at_utc"])
            entry=result[name].setdefault(cycle,{"cycle":stamp,"avail":available,"vars":defaultdict(dict)})
            if entry["avail"]!=available:
                raise RuntimeError("HRRR/supp issued-cycle availability varies across variables")
            if r["availability_certified"].lower() not in ("false","0",""):
                # Availability evidence is treated as historically assumed;
                # unexpected schema changes are not silently promoted.
                raise RuntimeError("unexpected certified historical source contract")
            val=float(r["value"])
            if not math.isfinite(val):raise RuntimeError("nonfinite issued forecast")
            valid=orig.dt(r["valid_time_utc"])
            series=entry["vars"][var]
            if valid in series and abs(series[valid]-val)>1e-8:
                raise RuntimeError("duplicated conflicting issued forecast valid time")
            series[valid]=val
    return result


def select_eligible(cycles, decision, max_age_hours):
    best=None
    for c in cycles.values():
        if c["avail"]<=decision and timedelta(0)<=decision-c["cycle"]<=timedelta(hours=max_age_hours):
            if best is None or c["cycle"]>best["cycle"]:best=c
    return best


def forecast_features(hrrr: dict | None, supp: dict | None, decision, day_end):
    """Use exact common forecast valid-times, strict issued future only."""
    if hrrr is None or supp is None:return None,"no_available_same_cycle_source",None,None
    if hrrr["cycle"]!=supp["cycle"]:return None,"different_selected_HRRR_supp_cycle",None,None
    temps=hrrr["vars"].get("temperature_2m",{})
    cloud=supp["vars"].get("total_cloud_cover",{})
    dew=supp["vars"].get("dewpoint_2m",{})
    common=sorted(t for t in set(temps)&set(cloud)&set(dew)
                  if decision<t<day_end and t<=decision+timedelta(hours=3))
    if len(common)<2 or common[-1]-common[0]<timedelta(hours=2):
        return None,"insufficient_issued_common_future_2h_span",None,None
    vcloud=[cloud[t] for t in common]
    if any(not 0<=v<=100 for v in vcloud):return None,"invalid_cloud_cover_0_to_100",None,None
    first,last=common[0],common[-1]
    dd0=temps[first]-dew[first]
    dd1=temps[last]-dew[last]
    if any(not math.isfinite(v) for v in (dd0,dd1)):
        return None,"invalid_dewpoint_depression",None,None
    # Raw (unscaled) signed values, all feature scaling is preregistered in scorer.
    return (vcloud[-1]-vcloud[0],sum(vcloud)/len(vcloud)-vcloud[0],dd1-dd0),"",first,last


def generate():
    out=DEST/"HRRR_SUPP_ISSUED_PATH.csv.gz"
    manifest=DEST/"MANIFEST.json"
    if out.exists() or manifest.exists():
        raise RuntimeError("pre-score issued supplemental sidecar is immutable; refuse reconstruction/overwrite")
    cfg_path=ROOT/"configs/full_history_feature_mechanisms_v1.json"
    cfg=json.loads(cfg_path.read_text())
    stage=Path(cfg["stage1_panel_root"])
    stage_manifest_path=stage/"PANEL_MANIFEST.json"
    if sha(stage_manifest_path)!=EXPECTED_STAGE:
        raise RuntimeError("original Stage1 source manifest drift")
    stage_manifest=json.loads(stage_manifest_path.read_text(encoding="utf-8"))
    if set(stage_manifest["stations"]) != {"KATL","KAUS","KBOS","KDEN","KLAX","KMSY","KPHX","KSEA"}:
        raise RuntimeError("original eight stations changed")
    wanted, proof=read_original_proof()
    if set(wanted)!=set(stage_manifest["stations"]):raise RuntimeError("station set mismatch in no-label HRRR path")
    rules=json.loads((ROOT/cfg["settlement_rules"]).read_text())["rules"]
    expected_hrrr_age=float(cfg["forecast_max_staleness_hours"]["hrrr"])
    if expected_hrrr_age <= 0 or expected_hrrr_age > 24:raise RuntimeError("invalid frozen HRRR age")
    out.parent.mkdir(parents=True,exist_ok=True)
    per_station={}
    used_shards={}
    counts=Counter()
    with out.open("wb") as raw:
        with gzip.GzipFile(filename="",fileobj=raw,mode="wb",mtime=0,compresslevel=7) as compressed:
            with io.TextIOWrapper(compressed,encoding="utf-8",newline="") as text:
                writer=csv.DictWriter(text,fieldnames=FIELDS,lineterminator="\n")
                writer.writeheader()
                for st in sorted(wanted):
                    prep=stage/"prepared"/st
                    cachepath=prep/"forecast_cycle_month_cache/manifest.json"
                    canonical_path=prep/"forecast_records.csv.gz"
                    bound_sha=stage_manifest["merge_provenance"]["prepared_forecast_verification"][st]["cache_manifest_sha256"]
                    if sha(cachepath)!=bound_sha:raise RuntimeError("station forecast cache manifest not pinned to Stage1")
                    meta=json.loads(cachepath.read_text())
                    station_sha=proof["station_source_evidence"][st]["canonical_prepared_forecast_sha256"]
                    if sha(canonical_path)!=station_sha or meta["canonical_forecast_sha256"]!=station_sha:
                        raise RuntimeError("station canonical source != proved #56 HRRR model source")
                    station_count=Counter()
                    loaded={}
                    for month in sorted(wanted[st]):
                        months=(orig.previous_month(month),month,orig.next_month(month))
                        for obsolete in list(loaded):
                            if obsolete not in months:del loaded[obsolete]
                        all_cycles={"hrrr":{},"hrrr_supp":{}}
                        for mm in months:
                            p=prep/f"forecast_cycle_month_cache/cycle_{mm}.forecast-shard.gz"
                            if not p.exists():continue
                            if mm not in meta["shards"] or sha(p)!=meta["shards"][mm]["sha256"]:
                                raise RuntimeError("used forecast month shard checksum drift")
                            used_shards[f"{st}:{mm}"]]={"sha256":sha(p),"bytes":p.stat().st_size}
                            if mm not in loaded:loaded[mm]=load_shard(p)
                            for family in all_cycles:all_cycles[family].update(loaded[mm][family])
                        for row in sorted(wanted[st][month],key=lambda r:(r["event_local_date"],r["decision_time_utc"])):
                            key=(st,row["event_local_date"],row["decision_time_utc"])
                            decision=orig.dt(row["decision_time_utc"])
                            _,end=orig.day_bounds(row["event_local_date"],rules[st]["standard_utc_offset_minutes"])
                            hrrr=select_eligible(all_cycles["hrrr"],decision,expected_hrrr_age)
                            supp=select_eligible(all_cycles["hrrr_supp"],decision,expected_hrrr_age)
                            old_cycle=row["hrrr_selected_cycle_utc"]
                            actual=hrrr["cycle"].strftime("%Y-%m-%dT%H:%M:%SZ") if hrrr else ""
                            if actual!=old_cycle:
                                raise RuntimeError(f"original accepted B same-HRRR cycle proof changed: {key}")
                            x,reason,first,last=forecast_features(hrrr,supp,decision,end)
                            cycle_s=supp["cycle"].strftime("%Y-%m-%dT%H:%M:%SZ") if supp else ""
                            writer.writerow(dict(zip(FIELDS, [st,row["event_local_date"],row["decision_time_utc"],actual,cycle_s,
                                                            *("" if x is None else f"{v:.12g}" for v in (x or (None,None,None))),
                                                            first.strftime("%Y-%m-%dT%H:%M:%SZ") if first else "",
                                                            last.strftime("%Y-%m-%dT%H:%M:%SZ") if last else "",
                                                            station_sha,reason])))
                            station_count["rows"]+=1
                            station_count["available"]+=int(x is not None)
                            counts["rows"]+=1
                            counts["available"]+=int(x is not None)
                            if reason:counts["missing_"+reason]+=1
                        print(f"SUPP SOURCE ONLY {st} month={month} done={station_count['rows']} available={station_count['available']}",flush=True)
                    per_station[st]={"forecast_source_sha256":station_sha,"canonical_cache_manifest_sha256":sha(cachepath),
                                     "all_original_A_B_decisions":station_count["rows"],
                                     "same_cycle_HRRR_supp_future_2h_complete":station_count["available"]}
    if counts["rows"]!=62472:
        raise RuntimeError("source-only decision key count drift")
    meta={"experiment_id":EXPERIMENT,"status":"LABEL_FREE_ISSUED_HRRR_CLOUD_MOIST_SOURCE_ONLY_ASSUMED_AVAILABLE_NOT_CERTIFIED",
          "schema_version":1,"source_stage1_sha256":EXPECTED_STAGE,
          "source_stage1_config_sha256":sha(cfg_path),
          "original_B_A_same_cycle_proof_sha256":EXPECTED_SOURCE_SHA,
          "original_B_A_same_cycle_proof_manifest_sha256":EXPECTED_SOURCE_MANIFEST,
          "script_sha256":sha(Path(__file__)),"output_file":out.name,"output_sha256":sha(out),
          "output_bytes":out.stat().st_size,"output_rows":counts["rows"],"fields":list(FIELDS),
          "source_counts":dict(counts),"per_station":per_station,"verified_used_canonical_cache_shards":used_shards,
          "labels_or_outcomes_read":False,"model_fitting_or_scoring_performed":False,
          "actual_collector_first_receipt_or_feature_ready_certified":False,"original_frozen_B_changed":False}
    manifest.write_bytes(as_json(meta))
    return {"status":meta["status"],"rows":counts["rows"],"available":counts["available"],
            "source_sha":sha(out),"manifest_sha":sha(manifest)}


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--build",action="store_true",required=True)
    args=parser.parse_args()
    print(json.dumps(generate(),indent=2))
