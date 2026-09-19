from __future__ import annotations
import hashlib, importlib.util, json
from pathlib import Path
import pytest

ROOT = Path(__file__).resolve().parents[1]; SCRIPT = ROOT/"scripts"/"research"/"finalize_full_history_panel_manifest_v1.py"
SPEC = importlib.util.spec_from_file_location("finalize_panel", SCRIPT); assert SPEC and SPEC.loader
mod = importlib.util.module_from_spec(SPEC); SPEC.loader.exec_module(mod)

@pytest.fixture(autouse=True)
def tiny(monkeypatch):
    monkeypatch.setattr(mod,"C1_STATIONS",("KATL","KAUS")); monkeypatch.setattr(mod,"EXPECTED_MONTHS",("2025-01","2025-02")); monkeypatch.setattr(mod,"DECISION_TIMES_PER_DATE",2)

def wj(path: Path, value: dict):
    path.parent.mkdir(parents=True, exist_ok=True); path.write_text(json.dumps(value, sort_keys=True, separators=(",", ":"))+"\n", encoding="utf-8")

def make(tmp_path: Path):
    output=tmp_path/"panel"; partitions=output/"partitions"; prepared=output/"prepared"; summaries={}
    for station in mod.C1_STATIONS:
        parts=[]; total=0
        for month in mod.EXPECTED_MONTHS:
            d=partitions/f"station={station}"/f"month={month}"; d.mkdir(parents=True, exist_ok=True)
            data=d/"training_view.csv.gz"; data.write_bytes(f"{station},{month}\n".encode()); sha=mod.sha256_file(data); rows=3; contract={"station":station,"month":month}
            wj(d/"manifest.json",{"verdict":"PASS","stage":1,"model_scoring_performed":False,"partition_id":f"{station}:{month}","row_count":rows,"contract":contract,"contract_sha256":mod.materializer_contract_sha256(contract),"output":{"bytes":data.stat().st_size,"sha256":sha}})
            parts.append({"month":month,"rows":rows,"sha256":sha,"resume_skip":False}); total+=rows
        fdir=prepared/station; fdir.mkdir(parents=True,exist_ok=True); f=fdir/"forecast_records.csv.gz"; f.write_bytes((station+"-forecast").encode())
        summaries[station]={"forecast":{"sha256":mod.sha256_file(f),"rows":10,"checkpoint_sha256":"c"*64},"observations":{"verdict":"PASS","station":station,"source_gaps":[]},"outcome_station_file_sha256":"o"*64,"missing_label_date_count":0,"missing_label_dates":[],"materialized_decision_rows":total,"partitions":parts}
    common={"schema_version":1,"panel_id":"full_history_causal_training_panel_v1","verdict":"PASS","stage":1,"model_scoring_performed":False,"kalshi_prices_or_payouts_read":False,"event_date_start":"2018-07-01","event_date_end":"2026-06-30","omitted_missing_label_decisions":True,"observation_gap_policy":"explicit_no_imputation","page1_excluded":True,"lav_legacy_record_policy":"policy"}
    kp=tmp_path/"katl.json"; sp=tmp_path/"seven.json"; wj(kp,{**common,"stations":["KATL"],"station_summaries":{"KATL":summaries["KATL"]},"lav_source_diagnostics":{"x":2}}); wj(sp,{**common,"stations":["KAUS"],"station_summaries":{"KAUS":summaries["KAUS"]},"lav_source_diagnostics":{"x":3}})
    return {"output":output,"partitions":partitions,"prepared":prepared,"katl":kp,"seven":sp}

def run(p): return mod.finalize(katl_snapshot=p["katl"],seven_manifest=p["seven"],partitions_root=p["partitions"],prepared_root=p["prepared"],output_root=p["output"])

def test_happy_deterministic(tmp_path):
    p=make(tmp_path); m,c=run(p); b1=(p["output"]/"PANEL_MANIFEST.json").read_bytes(); c1=(p["output"]/"COVERAGE_SUMMARY.json").read_bytes(); m2,c2=run(p)
    assert m==m2 and c==c2 and b1==(p["output"]/"PANEL_MANIFEST.json").read_bytes() and c1==(p["output"]/"COVERAGE_SUMMARY.json").read_bytes(); assert m["partition_count"]==4 and m["materialized_row_count"]==12 and m["lav_source_diagnostics"]=={"x":5}

def test_missing_partition_fails(tmp_path):
    p=make(tmp_path); (p["partitions"]/"station=KAUS"/"month=2025-02"/"training_view.csv.gz").unlink()
    with pytest.raises(mod.FinalizeError, match="partition surface mismatch"): run(p)

def test_hash_mismatch_fails(tmp_path):
    p=make(tmp_path); (p["partitions"]/"station=KAUS"/"month=2025-01"/"training_view.csv.gz").write_bytes(b"tampered")
    with pytest.raises(mod.FinalizeError, match="partition output byte mismatch|partition output SHA mismatch"): run(p)

def test_station_overlap_fails(tmp_path):
    p=make(tmp_path); s=json.loads(p["seven"].read_text()); s["stations"]=["KATL"]; s["station_summaries"]={"KATL":json.loads(p["katl"].read_text())["station_summaries"]["KATL"]}; wj(p["seven"],s)
    with pytest.raises(mod.FinalizeError, match="complement|overlap"): run(p)

def test_bad_summary_fails(tmp_path):
    p=make(tmp_path); s=json.loads(p["seven"].read_text()); s["station_summaries"]["KAUS"]["partitions"][0]["rows"]=999; wj(p["seven"],s)
    with pytest.raises(mod.FinalizeError, match="station summary rows mismatch"): run(p)

def test_prepared_forecast_sha_fails(tmp_path):
    p=make(tmp_path); (p["prepared"]/"KAUS"/"forecast_records.csv.gz").write_bytes(b"wrong")
    with pytest.raises(mod.FinalizeError, match="prepared forecast SHA mismatch"): run(p)
