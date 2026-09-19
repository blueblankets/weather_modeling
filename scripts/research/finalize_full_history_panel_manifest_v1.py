#!/usr/bin/env python3
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
from typing import Any

C1_STATIONS = ("KATL", "KAUS", "KBOS", "KDEN", "KLAX", "KMSY", "KPHX", "KSEA")
EXPECTED_MONTHS = tuple(f"{y:04d}-{m:02d}" for y in range(2018, 2027) for m in range(1, 13) if "2018-07" <= f"{y:04d}-{m:02d}" <= "2026-06")
DECISION_TIMES_PER_DATE = 57

class FinalizeError(RuntimeError):
    pass

def canonical_json_bytes(value: Any) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def materializer_contract_sha256(value: Any) -> str:
    """Match materialize_full_history_causal_training_panel_v1 canonical hashing exactly."""
    payload = (json.dumps(value, sort_keys=True, separators=(",", ":")) + "\n").encode("ascii")
    return hashlib.sha256(payload).hexdigest()

def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()

def read_json(path: Path) -> dict[str, Any]:
    if not path.is_file():
        raise FinalizeError(f"JSON input missing: {path}")
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise FinalizeError(f"JSON input is not an object: {path}")
    return value

def write_json_atomic(path: Path, value: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_bytes(canonical_json_bytes(value) + b"\n")
    os.replace(tmp, path)

def validate_source_manifest_common(name: str, manifest: dict[str, Any]) -> None:
    if manifest.get("schema_version") != 1 or manifest.get("panel_id") != "full_history_causal_training_panel_v1":
        raise FinalizeError(f"{name} manifest identity mismatch")
    if manifest.get("verdict") != "PASS" or manifest.get("stage") != 1:
        raise FinalizeError(f"{name} manifest is not Stage-1 PASS")
    if manifest.get("model_scoring_performed") is not False:
        raise FinalizeError(f"{name} manifest permits model scoring")
    if manifest.get("kalshi_prices_or_payouts_read") is not False:
        raise FinalizeError(f"{name} manifest permits Kalshi inputs")
    if manifest.get("event_date_start") != "2018-07-01" or manifest.get("event_date_end") != "2026-06-30":
        raise FinalizeError(f"{name} manifest date range mismatch")
    if manifest.get("page1_excluded") is not True or manifest.get("omitted_missing_label_decisions") is not True:
        raise FinalizeError(f"{name} manifest policy mismatch")

def validate_station_sets(katl: dict[str, Any], seven: dict[str, Any]) -> None:
    ks, ss = tuple(katl.get("stations", [])), tuple(seven.get("stations", []))
    if ks != ("KATL",):
        raise FinalizeError("preserved snapshot stations must be exactly ['KATL']")
    expected_other = set(C1_STATIONS) - {"KATL"}
    if len(ss) != len(expected_other) or set(ss) != expected_other:
        raise FinalizeError("seven-station manifest is not exact KATL complement")
    if set(ks) & set(ss):
        raise FinalizeError("source manifest station sets overlap")
    if set(ks) | set(ss) != set(C1_STATIONS):
        raise FinalizeError("source manifest station union mismatch")

def discover_partition_pairs(root: Path) -> dict[tuple[str, str], tuple[Path, Path]]:
    data: dict[tuple[str, str], Path] = {}
    manifests: dict[tuple[str, str], Path] = {}
    for path in root.rglob("training_view.csv.gz"):
        key = (path.parent.parent.name.removeprefix("station="), path.parent.name.removeprefix("month="))
        if key in data: raise FinalizeError(f"duplicate partition data for {key}")
        data[key] = path
    for path in root.rglob("manifest.json"):
        key = (path.parent.parent.name.removeprefix("station="), path.parent.name.removeprefix("month="))
        if key in manifests: raise FinalizeError(f"duplicate partition manifest for {key}")
        manifests[key] = path
    expected = {(s, m) for s in C1_STATIONS for m in EXPECTED_MONTHS}
    if set(data) != expected or set(manifests) != expected:
        raise FinalizeError(f"partition surface mismatch: expected={len(expected)} data={len(data)} manifests={len(manifests)}")
    return {k: (data[k], manifests[k]) for k in sorted(expected)}

def validate_partition_pair(station: str, month: str, data_path: Path, manifest_path: Path) -> dict[str, Any]:
    manifest = read_json(manifest_path)
    if manifest.get("verdict") != "PASS" or manifest.get("stage") != 1 or manifest.get("model_scoring_performed") is not False:
        raise FinalizeError(f"partition status mismatch: {station}/{month}")
    if manifest.get("partition_id") != f"{station}:{month}":
        raise FinalizeError(f"partition_id mismatch: {station}/{month}")
    contract = manifest.get("contract")
    if not isinstance(contract, dict) or manifest.get("contract_sha256") != materializer_contract_sha256(contract):
        raise FinalizeError(f"partition contract mismatch: {station}/{month}")
    if contract.get("station") not in (None, station) or contract.get("month") not in (None, month):
        raise FinalizeError(f"partition contract identity mismatch: {station}/{month}")
    output = manifest.get("output")
    if not isinstance(output, dict): raise FinalizeError(f"partition output identity missing: {station}/{month}")
    if data_path.stat().st_size != int(output.get("bytes", -1)):
        raise FinalizeError(f"partition output byte mismatch: {station}/{month}")
    data_sha = sha256_file(data_path)
    if data_sha != output.get("sha256"):
        raise FinalizeError(f"partition output SHA mismatch: {station}/{month}")
    rows = int(manifest.get("row_count", -1))
    if rows < 0: raise FinalizeError(f"partition row_count invalid: {station}/{month}")
    return {"manifest": manifest, "data_sha256": data_sha, "manifest_sha256": sha256_file(manifest_path), "rows": rows}

def validate_station_summary(station: str, summary: dict[str, Any], records: dict[tuple[str, str], dict[str, Any]]) -> dict[str, int]:
    parts = summary.get("partitions")
    if not isinstance(parts, list) or len(parts) != len(EXPECTED_MONTHS):
        raise FinalizeError(f"station summary partition count mismatch: {station}")
    by_month: dict[str, dict[str, Any]] = {}
    for item in parts:
        month = str(item.get("month", ""))
        if month in by_month: raise FinalizeError(f"duplicate station summary month: {station}/{month}")
        by_month[month] = item
    if set(by_month) != set(EXPECTED_MONTHS): raise FinalizeError(f"station summary month surface mismatch: {station}")
    total = 0
    for month in EXPECTED_MONTHS:
        rec, item = records[(station, month)], by_month[month]
        if int(item.get("rows", -1)) != rec["rows"]: raise FinalizeError(f"station summary rows mismatch: {station}/{month}")
        if str(item.get("sha256", "")) != rec["data_sha256"]: raise FinalizeError(f"station summary SHA mismatch: {station}/{month}")
        total += rec["rows"]
    if int(summary.get("materialized_decision_rows", -1)) != total: raise FinalizeError(f"station materialized row total mismatch: {station}")
    missing = summary.get("missing_label_dates", [])
    if not isinstance(missing, list) or len(set(missing)) != len(missing): raise FinalizeError(f"station missing-label dates invalid: {station}")
    if int(summary.get("missing_label_date_count", -1)) != len(missing): raise FinalizeError(f"station missing-label count mismatch: {station}")
    for d in missing:
        if not isinstance(d, str) or not ("2018-07-01" <= d <= "2026-06-30"): raise FinalizeError(f"station missing-label date out of range: {station}/{d}")
    obs = summary.get("observations")
    if not isinstance(obs, dict) or obs.get("verdict") != "PASS" or obs.get("station") != station: raise FinalizeError(f"station observation summary invalid: {station}")
    gaps = obs.get("source_gaps", [])
    if not isinstance(gaps, list): raise FinalizeError(f"station observation source_gaps invalid: {station}")
    for gap in gaps:
        if not isinstance(gap, dict) or gap.get("station") != station: raise FinalizeError(f"station observation gap identity mismatch: {station}")
    forecast = summary.get("forecast")
    if not isinstance(forecast, dict) or not all(forecast.get(k) not in (None, "") for k in ("sha256", "rows", "checkpoint_sha256")):
        raise FinalizeError(f"station forecast summary incomplete: {station}")
    return {"materialized_rows": total, "missing_dates": len(missing), "missing_decisions": len(missing) * DECISION_TIMES_PER_DATE, "observation_gaps": len(gaps)}

def verify_forecast_binding(station: str, summary: dict[str, Any], prepared_root: Path) -> dict[str, Any]:
    forecast = summary["forecast"]
    station_root = prepared_root / station
    canonical = station_root / "forecast_records.csv.gz"
    cache_path = station_root / "forecast_cycle_month_cache" / "MANIFEST.json"
    result = {"expected_sha256": str(forecast["sha256"]), "expected_rows": int(forecast["rows"]), "checkpoint_sha256": str(forecast["checkpoint_sha256"]), "canonical_file_verified": False, "cache_verified": False}
    if canonical.is_file():
        if sha256_file(canonical) != forecast["sha256"]: raise FinalizeError(f"prepared forecast SHA mismatch: {station}")
        result["canonical_file_verified"] = True
        result["canonical_file_bytes"] = canonical.stat().st_size
    if cache_path.is_file():
        cache = read_json(cache_path)
        if cache.get("station") != station or cache.get("canonical_forecast_sha256") != forecast["sha256"] or int(cache.get("canonical_forecast_row_count", -1)) != int(forecast["rows"]) or cache.get("checkpoint_sha256") != forecast["checkpoint_sha256"]:
            raise FinalizeError(f"forecast cache binding mismatch: {station}")
        shards = cache.get("shards")
        if not isinstance(shards, dict): raise FinalizeError(f"forecast cache shards missing: {station}")
        total = 0
        for month, item in sorted(shards.items()):
            path = cache_path.parent / str(item.get("file", ""))
            if not path.is_file() or path.stat().st_size != int(item.get("bytes", -1)) or sha256_file(path) != item.get("sha256"):
                raise FinalizeError(f"forecast cache shard identity mismatch: {station}/{month}")
            total += int(item.get("rows", -1))
        if total != int(forecast["rows"]): raise FinalizeError(f"forecast cache total rows mismatch: {station}")
        result["cache_verified"] = True
        result["cache_manifest_sha256"] = sha256_file(cache_path)
    if not result["canonical_file_verified"] and not result["cache_verified"]: raise FinalizeError(f"no verifiable prepared forecast evidence: {station}")
    return result

def combine_lav_diagnostics(katl: dict[str, Any], seven: dict[str, Any]) -> dict[str, int]:
    out: dict[str, int] = {}
    for source in (katl.get("lav_source_diagnostics", {}), seven.get("lav_source_diagnostics", {})):
        if not isinstance(source, dict): raise FinalizeError("lav_source_diagnostics must be object")
        for key, value in source.items():
            if isinstance(value, bool) or not isinstance(value, int) or value < 0: raise FinalizeError(f"invalid LAV diagnostic: {key}")
            out[key] = out.get(key, 0) + value
    return dict(sorted(out.items()))

def finalize(*, katl_snapshot: Path, seven_manifest: Path, partitions_root: Path, prepared_root: Path, output_root: Path) -> tuple[dict[str, Any], dict[str, Any]]:
    katl, seven = read_json(katl_snapshot), read_json(seven_manifest)
    validate_source_manifest_common("KATL", katl); validate_source_manifest_common("seven-station", seven); validate_station_sets(katl, seven)
    if katl.get("observation_gap_policy") != seven.get("observation_gap_policy") or katl.get("lav_legacy_record_policy") != seven.get("lav_legacy_record_policy"):
        raise FinalizeError("source policy mismatch")
    pairs = discover_partition_pairs(partitions_root)
    records: dict[tuple[str, str], dict[str, Any]] = {}; inventory: list[dict[str, Any]] = []
    for (station, month), (data_path, manifest_path) in pairs.items():
        rec = validate_partition_pair(station, month, data_path, manifest_path); records[(station, month)] = rec
        inventory.append({"station": station, "month": month, "data_sha256": rec["data_sha256"], "manifest_sha256": rec["manifest_sha256"], "rows": rec["rows"]})
    katl_summaries = katl.get("station_summaries")
    if not isinstance(katl_summaries, dict) or set(katl_summaries) != {"KATL"}:
        raise FinalizeError("KATL station_summaries mismatch")
    seven_summaries = seven.get("station_summaries")
    if not isinstance(seven_summaries, dict) or set(seven_summaries) != (set(C1_STATIONS)-{"KATL"}): raise FinalizeError("seven-station station_summaries mismatch")
    source_summaries = {"KATL": katl_summaries["KATL"], **{s: seven_summaries[s] for s in C1_STATIONS if s != "KATL"}}
    station_summaries: dict[str, Any] = {}; forecast_verification: dict[str, Any] = {}
    materialized = missing_dates = missing_decisions = gaps = 0
    for station in C1_STATIONS:
        summary = source_summaries[station]; stats = validate_station_summary(station, summary, records)
        materialized += stats["materialized_rows"]; missing_dates += stats["missing_dates"]; missing_decisions += stats["missing_decisions"]; gaps += stats["observation_gaps"]
        forecast_verification[station] = verify_forecast_binding(station, summary, prepared_root); station_summaries[station] = summary
    inventory_sha = hashlib.sha256(canonical_json_bytes(inventory)).hexdigest()
    manifest = {"schema_version":1,"panel_id":"full_history_causal_training_panel_v1","verdict":"PASS","stage":1,"model_scoring_performed":False,"kalshi_prices_or_payouts_read":False,"stations":list(C1_STATIONS),"event_date_start":"2018-07-01","event_date_end":"2026-06-30","partition_count":len(records),"materialized_row_count":materialized,"missing_label_station_date_count":missing_dates,"omitted_missing_label_decisions":True,"missing_label_decision_count":missing_decisions,"observation_source_gap_count":gaps,"observation_gap_policy":katl["observation_gap_policy"],"page1_excluded":True,"station_summaries":station_summaries,"lav_source_diagnostics":combine_lav_diagnostics(katl, seven),"lav_legacy_record_policy":katl["lav_legacy_record_policy"],"merge_provenance":{"katl_snapshot_sha256":sha256_file(katl_snapshot),"seven_station_manifest_sha256":sha256_file(seven_manifest),"partition_inventory_sha256":inventory_sha,"partition_inventory_count":len(inventory),"prepared_forecast_verification":forecast_verification}}
    if manifest["partition_count"] != len(C1_STATIONS)*len(EXPECTED_MONTHS): raise FinalizeError("final partition count is not 8x96")
    coverage = {"schema_version":1,"panel_id":manifest["panel_id"],"event_date_start":manifest["event_date_start"],"event_date_end":manifest["event_date_end"],"station_count":len(C1_STATIONS),"partition_count":manifest["partition_count"],"materialized_row_count":manifest["materialized_row_count"],"missing_label_station_date_count":manifest["missing_label_station_date_count"],"missing_label_decision_count":manifest["missing_label_decision_count"],"observation_source_gap_count":manifest["observation_source_gap_count"],"observation_gap_policy":manifest["observation_gap_policy"],"page2_station_month_authority_when_ok":True,"five_minute_station_month_fallback_only_when_page2_non_ok":True,"page1_excluded":True,"model_scoring_performed":False,"kalshi_prices_or_payouts_read":False,"partition_inventory_sha256":inventory_sha}
    coverage["panel_manifest_sha256"] = hashlib.sha256(canonical_json_bytes(manifest)+b"\n").hexdigest()
    write_json_atomic(output_root/"PANEL_MANIFEST.json", manifest); write_json_atomic(output_root/"COVERAGE_SUMMARY.json", coverage)
    return manifest, coverage

def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--katl-snapshot", required=True, type=Path); p.add_argument("--seven-station-manifest", required=True, type=Path); p.add_argument("--partitions-root", required=True, type=Path); p.add_argument("--prepared-root", required=True, type=Path); p.add_argument("--output-root", required=True, type=Path)
    a = p.parse_args(); finalize(katl_snapshot=a.katl_snapshot, seven_manifest=a.seven_station_manifest, partitions_root=a.partitions_root, prepared_root=a.prepared_root, output_root=a.output_root)

if __name__ == "__main__": main()
