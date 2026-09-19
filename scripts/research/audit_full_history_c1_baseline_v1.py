"""Independent, non-model audit of frozen full-history C1 baseline scoring."""
from __future__ import annotations

import argparse, csv, gzip, hashlib, json, math
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any
import numpy as np

ROOT = Path(__file__).resolve().parents[2]
BASE = ROOT / "reports/research/full_history_c1_baseline_v1"
SCORED = BASE / "scored"
EXPECTED = {
    "config": (BASE / "config.json", 5237, "2cb35f1cf982786422c88819cc227234fb2f9b79d24b6ec330648f4273d9ce26"),
    "evaluator": (ROOT / "scripts/research/evaluate_full_history_c1_baseline_v1.py", 28099, "5b9b1246d09265ca5723e9b2e84e70bc8e8616f44928ffccb9e9a744f3af3263"),
    "preflight": (BASE / "ELIGIBILITY_PREFLIGHT.json", 12937, "9e7936e299ed75005046d8eb3c3fa7dbb5a9fc84cdcb61c7f54eaf510cbd2d1b"),
}
REQUIRED_FIELDS = ["station","fold_id","event_local_date","decision_time_utc","local_time","label_max_temp_f","short_location_f","full_location_f","short_scale_f","full_scale_f","short_crps_degf","full_crps_degf","full_minus_short_crps_degf","short_abs_error_degf","full_abs_error_degf","short_survival_bias","full_survival_bias"]

def sha(path: Path) -> str:
    h=hashlib.sha256()
    with path.open("rb") as f:
        for b in iter(lambda:f.read(1<<20),b""): h.update(b)
    return h.hexdigest()

def check_identity(path: Path, size: int, digest: str) -> bool:
    return path.is_file() and path.stat().st_size == size and sha(path) == digest

def close(a: float, b: float, tol: float=1e-12) -> bool:
    return math.isclose(float(a),float(b),rel_tol=tol,abs_tol=tol)

def station_date(rows, field):
    g=defaultdict(lambda:defaultdict(list))
    for r in rows:g[r["station"]][r["event_local_date"]].append(float(r[field]))
    return {s:{d:float(np.mean(v)) for d,v in ds.items()} for s,ds in g.items()}

def equal_station_date(rows, field):
    d=station_date(rows,field); return float(np.mean([np.mean(list(ds.values())) for ds in d.values()]))

def bootstrap(rows, seed, count):
    d=station_date(rows,"full_minus_short_crps_degf"); arrays=[np.asarray(list(d[s].values())) for s in sorted(d)]
    rng=np.random.default_rng(seed); out=np.empty(count)
    for i in range(count): out[i]=np.mean([np.mean(a[rng.integers(0,len(a),len(a))]) for a in arrays])
    return [float(x) for x in np.quantile(out,[.025,.975])]

def audit() -> dict[str,Any]:
    checks={}; details={}
    for name,(path,size,digest) in EXPECTED.items(): checks[f"frozen_{name}_identity"]=check_identity(path,size,digest)
    config=json.loads((BASE/"config.json").read_text()); manifest=json.loads((SCORED/"manifest.json").read_text()); metrics=json.loads((SCORED/"metrics.json").read_text()); folds=json.loads((SCORED/"folds.json").read_text())
    checks["manifest_config_hash"]=manifest["config_sha256"]==EXPECTED["config"][2]
    checks["manifest_evaluator_hash"]=manifest["trainer_sha256"]==EXPECTED["evaluator"][2]
    for n in ("predictions","folds","metrics"):
        p=SCORED/("predictions.csv.gz" if n=="predictions" else n+".json"); a=manifest["artifacts"][n]
        checks[f"scored_{n}_identity"]=check_identity(p,int(a["bytes"]),a["sha256"])
    stage=Path(config["stage1"]["root"]); stage=stage if stage.is_absolute() else (ROOT/stage).resolve(); sp=stage/"PANEL_MANIFEST.json"
    checks["stage1_source_unchanged"]=check_identity(sp,int(config["stage1"]["panel_manifest_bytes"]),config["stage1"]["panel_manifest_sha256"])
    checks["manifest_stage1_hash"]=manifest["stage1_panel_manifest_sha256"]==config["stage1"]["panel_manifest_sha256"]
    accepted=config["accepted_primary_lag"]
    for n in ("features","folds"):
        p=Path(accepted[f"{n}_path"]); p=p if p.is_absolute() else (ROOT/p).resolve()
        checks[f"accepted_{n}_source_unchanged"]=check_identity(p,int(accepted[f"{n}_bytes"]),accepted[f"{n}_sha256"])
        checks[f"manifest_accepted_{n}_hash"]=manifest[f"accepted_{n}_sha256"]==accepted[f"{n}_sha256"]
    with gzip.open(SCORED/"predictions.csv.gz","rt",newline="",encoding="utf-8") as f:
        reader=csv.DictReader(f); checks["prediction_schema_exact"]=reader.fieldnames==REQUIRED_FIELDS; rows=list(reader)
    checks["no_market_columns"]=not any(any(x in c.lower() for x in ("market","price","payout","outcome")) for c in REQUIRED_FIELDS)
    keys=[(r["station"],r["decision_time_utc"]) for r in rows]; checks["prediction_keys_unique"]=len(keys)==len(set(keys)); checks["prediction_row_count_matches_metrics"]=len(rows)==int(metrics["decisions"])
    paired=True
    for r in rows:
        vals=[float(r[x]) for x in REQUIRED_FIELDS[5:]]
        if not all(math.isfinite(x) for x in vals): paired=False; break
        if not close(float(r["full_minus_short_crps_degf"]),float(r["full_crps_degf"])-float(r["short_crps_degf"])): paired=False; break
    checks["paired_fields_finite_and_consistent"]=paired
    counts=Counter(r["station"] for r in rows); details["prediction_rows_by_station"]=dict(sorted(counts.items()))
    expected_counts={s:int(x["decisions"]) for s,x in metrics["stations"].items()}; checks["station_counts_match_metrics"]=dict(counts)==expected_counts
    primary=equal_station_date(rows,"full_minus_short_crps_degf"); details["recomputed_primary_crps_difference_degf"]=primary; checks["primary_crps_matches_metrics"]=close(primary,metrics["full_minus_short_equal_station_mean_date_crps_degf"])
    ci=bootstrap(rows,int(config["evaluation"]["bootstrap_seed"]),int(config["evaluation"]["bootstrap_resamples"])); details["recomputed_bootstrap_95pct_ci"]=ci; checks["bootstrap_matches_metrics"]=all(close(a,b) for a,b in zip(ci,metrics["station_stratified_date_bootstrap_95pct_ci"]))
    fold_ok=len(folds)==int(accepted["primary_fold_count"]); relation=True; unique=len({(x["station"],int(x["fold_id"])) for x in folds})==len(folds)
    for x in folds:
        if int(x["full_training_rows"])-int(x["short_training_rows"])!=int(x["added_training_rows"]): relation=False
        if int(x["full_training_dates"])-int(x["short_training_dates"])!=int(x["added_training_dates"]): relation=False
        # Canonical eligibility can remove every decision on an accepted date
        # (the frozen KLAX amendment).  Short dates therefore need only be a
        # nonempty eligible subset of accepted train dates, never more.
        if int(x["short_training_dates"])>len(set(x["accepted_train_dates"])): relation=False
        if int(x["calibration_rows"])<1 or int(x["test_rows"])<1: fold_ok=False
        parts=[set(x[n]) for n in ("accepted_train_dates","calibration_dates","embargo_dates","test_dates")]
        if any(parts[i]&parts[j] for i in range(4) for j in range(i+1,4)): fold_ok=False
    checks["fold_identities_unique"]=unique; checks["fold_counts_and_partitions_valid"]=fold_ok; checks["full_added_history_relation"]=relation
    sums={"short_training_rows_total_across_folds":sum(int(x["short_training_rows"]) for x in folds),"full_training_rows_total_across_folds":sum(int(x["full_training_rows"]) for x in folds),"added_training_rows_total_across_folds":sum(int(x["added_training_rows"]) for x in folds)}
    details["recomputed_training_history"]=sums; checks["training_history_matches_metrics"]=sums==metrics["training_history"]
    checks["manifest_market_guardrail_false"]=manifest.get("market_prices_or_payouts_used") is False
    return {"schema_version":1,"audit_id":"full_history_c1_baseline_v1_independent_audit_v1","verdict":"PASS" if all(checks.values()) else "FAIL","checks":checks,"details":details,"audited_artifacts":{"manifest_sha256":sha(SCORED/"manifest.json"),"predictions_sha256":sha(SCORED/"predictions.csv.gz"),"folds_sha256":sha(SCORED/"folds.json"),"metrics_sha256":sha(SCORED/"metrics.json")}}

def main():
    ap=argparse.ArgumentParser(); ap.add_argument("--output",type=Path,default=SCORED/"INDEPENDENT_AUDIT.json"); args=ap.parse_args(); result=audit(); args.output.write_text(json.dumps(result,sort_keys=True,indent=2)+"\n",encoding="utf-8"); print(result["verdict"]); return 0 if result["verdict"]=="PASS" else 2
if __name__=="__main__": raise SystemExit(main())
