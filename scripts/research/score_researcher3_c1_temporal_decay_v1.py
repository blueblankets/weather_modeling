"""Researcher 3: full-history C1 temporal-decay training experiment."""
from __future__ import annotations
import argparse, csv, gzip, hashlib, importlib.util, json, math, subprocess, sys
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo
import numpy as np

ROOT=Path(__file__).resolve().parents[2]
EXPERIMENT_ID="researcher3_c1_temporal_decay_v1"
HALF_LIFE_DAYS=365.0
BOOTSTRAP_SEED=20261104
BOOTSTRAP_RESAMPLES=10_000
MIN_CALIBRATION_DATES=15
BASELINE_PATH=ROOT/"scripts/research/evaluate_full_history_c1_baseline_v1.py"
SPEC=importlib.util.spec_from_file_location("frozen_full_history_c1_baseline",BASELINE_PATH)
if SPEC is None or SPEC.loader is None: raise RuntimeError("cannot import frozen C1 baseline")
BASE=importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name]=BASE
SPEC.loader.exec_module(BASE)
V5=BASE.V5
EP=ROOT/"scripts/coordination/experiments.py"
ES=importlib.util.spec_from_file_location("coordination_experiments",EP)
if ES is None or ES.loader is None: raise RuntimeError("cannot import experiment registry")
EXPERIMENTS=importlib.util.module_from_spec(ES)
sys.modules[ES.name]=EXPERIMENTS
ES.loader.exec_module(EXPERIMENTS)
DECLARATION_PATH=ROOT/"experiments/registry"/f"{EXPERIMENT_ID}.json"
DECLARATION_REL=DECLARATION_PATH.relative_to(ROOT).as_posix()
OUTPUT_DIR=ROOT/"reports/research"/EXPERIMENT_ID/"scored"

class ExperimentError(RuntimeError): pass

def sha256(path:Path)->str:
    h=hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda:f.read(1024*1024),b""): h.update(block)
    return h.hexdigest()

def git(*args:str)->str:
    r=subprocess.run(["git",*args],cwd=ROOT,check=True,capture_output=True,text=True)
    return r.stdout.strip()

BASE_C1_ROW=BASE.c1_row
def c1_row_with_label_time(raw:dict[str,str],station:str,timezone_name:str):
    row=BASE_C1_ROW(raw,station,timezone_name)
    row["label_available_at_utc"]=raw["label_available_at_utc"]
    return row

def load_inputs():
    cfg=BASE.load_config(BASE.DEFAULT_CONFIG)
    accepted,folds=BASE.accepted_contract(cfg)
    BASE.c1_row=c1_row_with_label_time
    rows,eligibility=BASE.load_stage1(cfg,accepted)
    return cfg,accepted,folds,rows,eligibility

def saved_test_rows(cfg):
    path=BASE.resolve(cfg["outputs"]["directory"])/"predictions.csv.gz"
    with gzip.open(path,"rt",encoding="utf-8",newline="") as f:
        rows=list(csv.DictReader(f))
    result={(r["station"],r["decision_time_utc"]):r for r in rows}
    if len(result)!=len(rows): raise ExperimentError("saved baseline has duplicate keys")
    return result

def fold_plan(rows_by_station,folds):
    plans=[]; late_train_total=0; late_cal_total=0; train_total=0; cal_total=0
    for fold in sorted(folds,key=lambda x:(x["station"],int(x["fold_id"]))):
        rows=rows_by_station[fold["station"]]
        cds=set(fold["calibration_dates"]); tds=set(fold["test_dates"])
        if not cds or not tds: raise ExperimentError("empty calibration or test date set")
        all_cal=[r for r in rows if r["date"] in cds]
        test=[r for r in rows if r["date"] in tds]
        fit_cut=min(V5.parse_utc(r["time"]) for r in all_cal)
        test_cut=min(V5.parse_utc(r["time"]) for r in test)
        cal=[r for r in all_cal if V5.parse_utc(r["label_available_at_utc"])<=test_cut]
        train_cand=[r for r in rows if r["date"]<min(cds)]
        train=[r for r in train_cand if V5.parse_utc(r["label_available_at_utc"])<=fit_cut]
        late_train=len(train_cand)-len(train); late_cal=len(all_cal)-len(cal)
        if len({r["date"] for r in cal})<MIN_CALIBRATION_DATES:
            raise ExperimentError(f"{fold['station']} fold {fold['fold_id']} has <{MIN_CALIBRATION_DATES} calibration dates")
        if not train or not test: raise ExperimentError("empty training or test rows")
        plans.append({"station":fold["station"],"fold_id":int(fold["fold_id"]),
            "train":train,"calibration":cal,"test":test,"fit_cutoff":fit_cut,
            "calibration_cutoff":test_cut,"late_train_rows_excluded":late_train,
            "late_calibration_rows_excluded":late_cal})
        late_train_total+=late_train; late_cal_total+=late_cal
        train_total+=len(train); cal_total+=len(cal)
    chronology={"fold_count":len(plans),"label_available_train_rows":train_total,
        "label_unavailable_train_rows_excluded":late_train_total,
        "label_available_calibration_rows":cal_total,
        "label_unavailable_calibration_rows_excluded":late_cal_total}
    return plans,chronology
def expected_test_keys(cfg,rows_by_station,folds):
    start=cfg["history_policy"]["accepted_overlap_start_date"]
    accepted={s:{(r["date"],r["time"]) for r in rows if r["date"]>=start}
        for s,rows in rows_by_station.items()}
    return {(f["station"],r["time"]) for f in folds
        for r in rows_by_station[f["station"]]
        if r["date"] in set(f["test_dates"]) and (r["date"],r["time"]) in accepted[f["station"]]}

def verify_test_identity(cfg,rows_by_station,folds,plans):
    expected=expected_test_keys(cfg,rows_by_station,folds); saved=saved_test_rows(cfg)
    if set(saved)!=expected:
        raise ExperimentError(f"test-key mismatch: missing={len(expected-set(saved))}, extra={len(set(saved)-expected)}")
    planned={(p["station"],r["time"]) for p in plans for r in p["test"]}
    if planned!=expected: raise ExperimentError("planned test rows differ from exact C1 keys")
    labels={(p["station"],r["time"]):float(r["label"]) for p in plans for r in p["test"]}
    if any(abs(float(v["label_max_temp_f"])-labels[k])>1e-10 for k,v in saved.items()):
        raise ExperimentError("saved baseline and Stage-1 test labels differ")
    return len(expected)

def recency_weights(dates,label_available_times,fit_cutoff,half_life_days=HALF_LIFE_DAYS):
    if len(dates)!=len(label_available_times) or not dates:
        raise ValueError("dates and label times must be nonempty and matched")
    if not math.isfinite(half_life_days) or half_life_days<=0:
        raise ValueError("half-life must be positive and finite")
    base=V5.date_weights(dates)
    ages=np.asarray([(fit_cutoff-V5.parse_utc(v)).total_seconds()/86400.0
        for v in label_available_times],dtype=float)
    if np.any(ages < -1e-10): raise ValueError("training label after fit cutoff")
    weights=base*np.exp2(-np.maximum(ages,0.0)/half_life_days)
    if not np.isfinite(weights).all() or np.any(weights<=0): raise ValueError("invalid weights")
    weights*=len(set(dates))/float(weights.sum())
    return weights

def weighted_fit_ridge(train,alpha,fit_cutoff):
    values=V5.arrays(train)
    weights=recency_weights(values["dates"],[r["label_available_at_utc"] for r in train],fit_cutoff)
    prep=V5.preprocessing(values["features"],weights)
    x=V5.transform(values["features"],prep)
    residual=values["labels"]-values["base"]
    intercept=float(np.average(residual,weights=weights))
    gram=x.T@(x*weights[:,None])+float(alpha)*np.eye(x.shape[1])
    coef=np.linalg.solve(gram,x.T@(weights*(residual-intercept)))
    masses=defaultdict(float)
    for date,weight in zip(values["dates"],weights): masses[date]+=float(weight)
    eff=float(sum(masses.values())**2/sum(v**2 for v in masses.values()))
    model={"alpha":float(alpha),"medians":prep["medians"],"means":prep["means"],
        "scales":prep["scales"],"intercept":intercept,"coefficients":coef}
    return model,{"effective_training_dates":eff,"training_date_count":len(masses),"weight_sum":float(weights.sum())}

def choose_weighted_candidate(train,cal,grid,scales,alphas,fit_cutoff):
    c=V5.arrays(cal); target=V5.target_survival(c["labels"],grid); candidates=[]
    for alpha in alphas:
        model,details=weighted_fit_ridge(train,alpha,fit_cutoff)
        loc=V5.candidate_location(c,V5.predict_ridge(c["features"],model))
        for scale in scales:
            score=V5.equal_date_mean(V5.crps_rows(target,V5.logistic(loc,grid,float(scale))),c["dates"])
            candidates.append((score,-float(alpha),float(scale),model,details))
    score,neg_alpha,scale,model,details=min(candidates,key=lambda x:x[:3])
    if float(model["alpha"])!=-neg_alpha: raise ExperimentError("alpha selection inconsistency")
    return model,float(scale),float(score),details

def preflight():
    cfg,_,folds,rows,elig=load_inputs()
    plans,chronology=fold_plan(rows,folds)
    n=verify_test_identity(cfg,rows,folds,plans)
    return {"status":"PRE_SCORE_PREFLIGHT_PASS","experiment_id":EXPERIMENT_ID,
        "stage1_model_eligible_primary_keys":elig["model_eligible_primary_key_count"],
        "test_decision_count":n,"station_count":len(cfg["stations"]),
        "fold_chronology":chronology,
        "training_cutoff":"label_available_at_utc <= first calibration decision",
        "calibration_cutoff":"label_available_at_utc <= first test decision",
        "candidate_fits_or_scores_run":False}

def require_frozen_pushed_declaration():
    if not DECLARATION_PATH.is_file(): raise ExperimentError("declaration missing")
    declaration=json.loads(DECLARATION_PATH.read_text(encoding="utf-8"))
    if declaration.get("experiment_id")!=EXPERIMENT_ID: raise ExperimentError("declaration ID mismatch")
    if git("status","--porcelain"): raise ExperimentError("working tree must be clean before scoring")
    if git("branch","--show-current")!=declaration["branch"]: raise ExperimentError("branch mismatch")
    committed=subprocess.run(["git","show",f"HEAD:{DECLARATION_REL}"],cwd=ROOT,capture_output=True)
    if committed.returncode or committed.stdout!=DECLARATION_PATH.read_bytes():
        raise ExperimentError("declaration is not committed byte-for-byte")
    upstream=git("rev-parse","--abbrev-ref","--symbolic-full-name","@{u}")
    if git("rev-parse","HEAD")!=git("rev-parse",upstream):
        raise ExperimentError("implementation and registration must be pushed before scoring")
    declaration_hash=hashlib.sha256(committed.stdout).hexdigest()
    EXPERIMENTS.require_frozen_identity(ROOT,EXPERIMENT_ID,declaration_hash)
    return declaration_hash,git("rev-parse","HEAD")

def write_gzip_csv(path,rows):
    path.parent.mkdir(parents=True,exist_ok=True)
    with path.open("wb") as raw:
        with gzip.GzipFile(fileobj=raw,mode="wb",mtime=0) as zipped:
            import io
            with io.TextIOWrapper(zipped,encoding="utf-8",newline="") as text:
                writer=csv.DictWriter(text,fieldnames=list(rows[0]),lineterminator="\n")
                writer.writeheader(); writer.writerows(rows)
def score():
    declaration_hash,score_commit=require_frozen_pushed_declaration()
    cfg,_,folds,rows,elig=load_inputs()
    plans,chronology=fold_plan(rows,folds)
    test_count=verify_test_identity(cfg,rows,folds,plans)
    a,b,step=map(float,cfg["model"]["threshold_grid_degf"])
    grid=np.arange(a,b+step/2,step)
    a,b,step=map(float,cfg["model"]["scale_grid_degf"])
    scales=np.arange(a,b+step/2,step)
    alphas=[float(x) for x in cfg["model"]["ridge_alphas"]]
    output=[]; fold_output=[]; seen=set()
    for p in plans:
        train,cal,test=p["train"],p["calibration"],p["test"]
        uniform=BASE.fit_score(train,cal,test,grid,scales,alphas)
        model,scale,cal_score,details=choose_weighted_candidate(train,cal,grid,scales,alphas,p["fit_cutoff"])
        vals=V5.arrays(test); loc=V5.candidate_location(vals,V5.predict_ridge(vals["features"],model))
        prob=V5.logistic(loc,grid,scale); target=V5.target_survival(vals["labels"],grid)
        cand_crps=V5.crps_rows(target,prob)
        for i,row in enumerate(test):
            key=(p["station"],row["time"])
            if key in seen: raise ExperimentError("duplicate test key")
            seen.add(key)
            local=V5.parse_utc(row["time"]).astimezone(ZoneInfo(cfg["stations"][p["station"]]["timezone"]))
            uhalf=uniform["scale"]*math.log(19.0); chalf=scale*math.log(19.0)
            output.append({"station":p["station"],"fold_id":p["fold_id"],"event_local_date":row["date"],
                "decision_time_utc":row["time"],"local_time":local.strftime("%H:%M"),
                "label_max_temp_f":float(row["label"]),
                "uniform_location_f":float(uniform["location"][i]),"decay_location_f":float(loc[i]),
                "uniform_scale_f":float(uniform["scale"]),"decay_scale_f":float(scale),
                "uniform_crps_degf":float(uniform["crps"][i]),"decay_crps_degf":float(cand_crps[i]),
                "decay_minus_uniform_crps_degf":float(cand_crps[i]-uniform["crps"][i]),
                "uniform_central90_hit":int(abs(float(row["label"])-float(uniform["location"][i]))<=uhalf),
                "decay_central90_hit":int(abs(float(row["label"])-float(loc[i]))<=chalf)})
        fold_output.append({"station":p["station"],"fold_id":p["fold_id"],
            "fit_cutoff_utc":p["fit_cutoff"].isoformat(),"calibration_label_cutoff_utc":p["calibration_cutoff"].isoformat(),
            "training_rows":len(train),"training_dates":len({r["date"] for r in train}),
            "excluded_late_training_rows":p["late_train_rows_excluded"],
            "calibration_rows":len(cal),"calibration_dates":len({r["date"] for r in cal}),
            "excluded_late_calibration_rows":p["late_calibration_rows_excluded"],"test_rows":len(test),
            "uniform_alpha":float(uniform["model"]["alpha"]),"decay_alpha":float(model["alpha"]),
            "uniform_scale_f":float(uniform["scale"]),"decay_scale_f":float(scale),
            "uniform_calibration_crps_degf":float(uniform["calibration_score"]),
            "decay_calibration_crps_degf":float(cal_score),"decay_half_life_days":HALF_LIFE_DAYS,**details})
    if len(seen)!=test_count: raise ExperimentError("final test-key count mismatch")
    base_score=BASE.equal_station_date(output,"uniform_crps_degf")
    candidate=BASE.equal_station_date(output,"decay_crps_degf")
    delta=BASE.equal_station_date(output,"decay_minus_uniform_crps_degf")
    ci=BASE.stratified_bootstrap(output,"decay_minus_uniform_crps_degf",BOOTSTRAP_SEED,BOOTSTRAP_RESAMPLES)
    station_metrics={}
    for station in sorted({r["station"] for r in output}):
        sub=[r for r in output if r["station"]==station]
        station_metrics[station]={"decisions":len(sub),"event_dates":len({r["event_local_date"] for r in sub}),
            "uniform_crps_degf":BASE.equal_station_date(sub,"uniform_crps_degf"),
            "decay_crps_degf":BASE.equal_station_date(sub,"decay_crps_degf"),
            "candidate_minus_uniform_crps_degf":BASE.equal_station_date(sub,"decay_minus_uniform_crps_degf"),
            "uniform_central90_coverage":float(np.mean([r["uniform_central90_hit"] for r in sub])),
            "decay_central90_coverage":float(np.mean([r["decay_central90_hit"] for r in sub]))}
    by_time={}
    for name,pred in (("early_0500_1045",lambda x:x<="10:45"),
        ("midday_1100_1500",lambda x:"11:00"<=x<="15:00"),
        ("late_1515_1900",lambda x:x>="15:15")):
        sub=[r for r in output if pred(r["local_time"])]
        by_time[name]={"decisions":len(sub),"mean_candidate_minus_uniform_crps_degf":
            float(np.mean([r["decay_minus_uniform_crps_degf"] for r in sub])) if sub else None}
    deltas=[x["candidate_minus_uniform_crps_degf"] for x in station_metrics.values()]
    decision="ADVANCE_DEVELOPMENT_ONLY" if delta<=-0.01 and ci[1]<0 and sum(x<0 for x in deltas)>=6 and max(deltas)<=0.02 else "NO_ADVANCE"
    metrics={"status":"EXPOSED_DEVELOPMENT_SCORE","experiment_id":EXPERIMENT_ID,
        "decisions":len(output),"fold_count":len(fold_output),"station_count":len(station_metrics),
        "uniform_corrected_asof_equal_station_date_crps_degf":base_score,
        "decay_equal_station_date_crps_degf":candidate,
        "candidate_minus_uniform_equal_station_date_crps_degf":delta,
        "station_stratified_event_date_bootstrap_95pct_ci":ci,
        "stations_improved":sum(x<0 for x in deltas),"max_station_regression_degf":max(deltas),
        "station_metrics":station_metrics,"time_diagnostics":by_time,
        "uniform_central90_coverage":float(np.mean([r["uniform_central90_hit"] for r in output])),
        "decay_central90_coverage":float(np.mean([r["decay_central90_hit"] for r in output])),
        "label_availability_chronology":chronology,
        "source_and_label_scope":"frozen Stage-1 C1 inputs and ACIS proxy labels; historical retrospective only",
        "market_prices_or_payouts_used":False,"decision":decision}
    OUTPUT_DIR.mkdir(parents=True,exist_ok=True)
    pp=OUTPUT_DIR/"predictions.csv.gz"; fp=OUTPUT_DIR/"folds.json"; mp=OUTPUT_DIR/"metrics.json"; xp=OUTPUT_DIR/"manifest.json"
    write_gzip_csv(pp,output)
    fp.write_text(json.dumps(fold_output,sort_keys=True,separators=(",",":"))+"\n",encoding="utf-8")
    mp.write_text(json.dumps(metrics,sort_keys=True,separators=(",",":"))+"\n",encoding="utf-8")
    inputs={"baseline_config":BASE.DEFAULT_CONFIG,
        "baseline_predictions":BASE.resolve(cfg["outputs"]["directory"])/"predictions.csv.gz",
        "c1_features":BASE.resolve(cfg["accepted_primary_lag"]["features_path"]),
        "c1_folds":BASE.resolve(cfg["accepted_primary_lag"]["folds_path"]),
        "stage1_panel_manifest":BASE.resolve(cfg["stage1"]["root"])/"PANEL_MANIFEST.json",
        "baseline_evaluator":BASELINE_PATH,"v5_trainer":BASE.V5_PATH,"declaration":DECLARATION_PATH}
    manifest={"schema_version":1,"experiment_id":EXPERIMENT_ID,"status":"EXPOSED_DEVELOPMENT_SCORE",
        "decision":decision,"score_commit":score_commit,"declaration_sha256":declaration_hash,
        "half_life_days":HALF_LIFE_DAYS,
        "training_label_cutoff":"availability <= earliest calibration decision",
        "calibration_label_cutoff":"availability <= earliest test decision",
        "market_prices_or_payouts_used":False,
        "input_hashes":{n:{"sha256":sha256(p),"bytes":p.stat().st_size} for n,p in inputs.items()},
        "artifacts":{n:{"sha256":sha256(p),"bytes":p.stat().st_size}
            for n,p in (("predictions",pp),("folds",fp),("metrics",mp))}}
    xp.write_text(json.dumps(manifest,sort_keys=True,separators=(",",":"))+"\n",encoding="utf-8")
    print(json.dumps({"status":metrics["status"],"decision":decision,"decisions":len(output),
        "delta_crps_degf":delta,"ci95":ci,"stations_improved":metrics["stations_improved"],
        "manifest":str(xp)},sort_keys=True))
    return metrics

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    group=parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--preflight-only",action="store_true")
    group.add_argument("--score",action="store_true")
    args=parser.parse_args()
    try:
        if args.preflight_only: print(json.dumps(preflight(),sort_keys=True))
        else: score()
    except (OSError,KeyError,ValueError,json.JSONDecodeError,ExperimentError,
            BASE.BaselineHistoryError,V5.OperatorResidualV5Error) as exc:
        print(f"ERROR: {exc}",file=sys.stderr); return 2
    return 0

if __name__=="__main__": raise SystemExit(main())