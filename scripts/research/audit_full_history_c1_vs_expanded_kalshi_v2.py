"""Independent audit of the expanded-v2 adopted-C1 benchmark.

Intentionally does not import the benchmark implementation.
"""
from __future__ import annotations
import argparse, hashlib, json, math
from pathlib import Path
import numpy as np
import pandas as pd

AGES=(0,5,10,15,30,60); STATIONS=("KATL","KAUS","KBOS","KDEN","KLAX","KMSY","KPHX","KSEA")
NBOOT=20_000; SEED=20260911; TOL=1e-12

def sha(p):
    h=hashlib.sha256()
    with Path(p).open("rb") as f:
        for b in iter(lambda:f.read(1<<20),b""): h.update(b)
    return h.hexdigest()

def vec(s):
    a=np.array([float(x) for x in str(s).split("|")],float)
    if len(a)!=6 or not np.isfinite(a).all() or (a<0).any() or (a>1).any() or abs(a.sum()-1)>1e-10:
        raise ValueError(f"invalid probability vector {s}")
    return a

def calc(v,w):
    o=np.zeros(6); o[w]=1
    return (float(np.mean((np.cumsum(v)[:-1]-np.cumsum(o)[:-1])**2)),
            float(np.mean((v-o)**2)), float(-math.log(max(1e-15,min(1.,v[w])))), float(v[w]))

def wm(d,c):
    sd=d.groupby(["station","event_local_date"],sort=True)[c].mean().reset_index()
    return float(sd.groupby("station",sort=True)[c].mean().mean())

def boot(d):
    sd=d.groupby(["station","event_local_date"],sort=True)["diff"].mean().reset_index()
    arr=[sd.loc[sd.station==s,"diff"].to_numpy() for s in STATIONS]
    assert all(len(a) for a in arr)
    rng=np.random.default_rng(SEED); z=np.empty(NBOOT)
    for i in range(NBOOT):
        z[i]=np.mean([np.mean(a[rng.integers(0,len(a),len(a))]) for a in arr])
    return wm(d,"diff"),float(np.quantile(z,.025)),float(np.quantile(z,.975))

def close(a,b,tol=TOL): return abs(float(a)-float(b))<=tol

def main():
    ap=argparse.ArgumentParser(); ap.add_argument("--report-dir",default="reports/research/full_history_c1_vs_expanded_kalshi_v2")
    a=ap.parse_args(); root=Path(a.report_dir).resolve()
    art=json.loads((root/"ARTIFACT_MANIFEST.json").read_text()); inp=json.loads((root/"INPUT_MANIFEST.json").read_text())
    met=json.loads((root/"METRICS.json").read_text()); cov=json.loads((root/"COVERAGE.json").read_text())
    checks={}
    def ck(name,cond,detail=None):
        checks[name]={"pass":bool(cond)}
        if detail is not None: checks[name]["detail"]=detail
        if not cond: raise AssertionError(name)
    # Exact benchmark artifact bindings.
    ck("input_manifest_hash",sha(root/"INPUT_MANIFEST.json")==art["input_manifest_sha256"])
    ck("metrics_hash",sha(root/"METRICS.json")==art["metrics_sha256"])
    ck("coverage_hash",sha(root/"COVERAGE.json")==art["coverage_sha256"])
    scores=Path(art["paired_scores"]["path"])
    ck("paired_scores_hash",sha(scores)==art["paired_scores"]["sha256"])
    ck("paired_scores_bytes",scores.stat().st_size==art["paired_scores"]["bytes"])
    # Every external input named by the manifest must still match its bound hash.
    for k in ("weather_predictions","weather_manifest","normalized_manifest","source_manifest","final_independent_audit","decision_detail","bracket_mapper"):
        ck("input_"+k+"_hash",sha(inp[k]["path"])==inp[k]["sha256"])
    nm=json.loads(Path(inp["normalized_manifest"]["path"]).read_text())
    parts={x["normalized_sha256"] for x in nm["normalized_partitions"]}
    ck("all_station_parquet_hashes_bound",all(h in parts for h in inp["station_parquet_sha256"].values()))
    ck("no_b",inp.get("b_model_used") is False)
    ck("no_market_weather_fit",inp.get("market_used_in_weather_fit") is False)

    d=pd.read_csv(scores)
    ck("row_count_60m",len(d)==39769)
    ck("no_duplicate_keys",not d.duplicated(["station","event_local_date","decision_time_utc"]).any())
    ck("all_stations",tuple(sorted(d.station.unique()))==STATIONS)
    ck("finite_age",np.isfinite(d.max_quote_age_min).all())
    ck("no_future_quote_age",(d.max_quote_age_min>=0).all())
    ck("max_age_60",(d.max_quote_age_min<=60+1e-12).all())
    ck("winner_range",d.winner_index.between(0,5).all() and np.allclose(d.winner_index,np.round(d.winner_index)))
    ck("finite_actual_temp",np.isfinite(d.actual_temp).all())
    ck("integer_actual_temp",np.allclose(d.actual_temp,np.round(d.actual_temp)))
    for c in ["c1_rps","c1_brier","c1_log_loss","c1_winning_probability","market_rps","market_brier","market_log_loss","market_winning_probability","c1_minus_market_rps"]:
        ck("finite_"+c,np.isfinite(d[c]).all())
    # Independently reconstruct all row metrics from stored vectors/winner.
    rebuilt=[]
    for r in d.itertuples(index=False):
        c=vec(r.c1_probabilities); m=vec(r.market_probabilities); w=int(r.winner_index)
        cm=calc(c,w); mm=calc(m,w)
        rebuilt.append((*cm,*mm,cm[0]-mm[0]))
    z=np.asarray(rebuilt)
    cols=["c1_rps","c1_brier","c1_log_loss","c1_winning_probability","market_rps","market_brier","market_log_loss","market_winning_probability","c1_minus_market_rps"]
    for i,c in enumerate(cols): ck("recompute_"+c,np.allclose(d[c].to_numpy(),z[:,i],rtol=0,atol=2e-15))
    d=d.copy(); d["diff"]=z[:,-1]
    counts={str(age):int((d.max_quote_age_min<=age+1e-9).sum()) for age in AGES}
    ck("all_age_gate_counts",counts==cov["age_gate_decisions"],counts)
    recomputed={}
    for age in AGES:
        q=d[d.max_quote_age_min<=age+1e-9].copy(); published=met["modes"][str(age)]
        vals={}
        for prefix in ("c1","market"):
            vals[prefix]={m:wm(q,f"{prefix}_{m}") for m in ("rps","brier","log_loss","winning_probability")}
            for m,v in vals[prefix].items(): ck(f"age{age}_{prefix}_{m}",close(v,published[prefix][m]))
        est,lo,hi=boot(q); bp=published["paired_c1_minus_market_rps"]
        ck(f"age{age}_bootstrap",close(est,bp["estimate"]) and close(lo,bp["ci95_low"]) and close(hi,bp["ci95_high"]))
        ck(f"age{age}_n",len(q)==published["eligible_decisions"])
        ck(f"age{age}_station_dates",q[["station","event_local_date"]].drop_duplicates().shape[0]==published["station_dates"])
        recomputed[str(age)]={"n":len(q),"station_dates":int(q[["station","event_local_date"]].drop_duplicates().shape[0]),
                              "c1":vals["c1"],"market":vals["market"],"diff":est,"ci95":[lo,hi]}
    ck("primary_declared",met["primary_age_gate_minutes"]==15)
    # Selected epochs themselves must not be later than decision.
    dec=pd.to_datetime(d.decision_time_utc,utc=True).astype("int64")//10**9
    epochs=d.selected_quote_epochs.map(lambda s:[int(x) for x in str(s).split("|")])
    ck("six_selected_quote_epochs",epochs.map(len).eq(6).all())
    ck("selected_epochs_not_future",all(max(e)<=int(t) for e,t in zip(epochs,dec)))
    out={"schema_version":1,"audit_id":"full_history_c1_vs_expanded_kalshi_v2_independent_audit",
         "overall_pass":all(x["pass"] for x in checks.values()),"independence":"does not import benchmark implementation",
         "checks":checks,"recomputed":recomputed,"audited_paired_scores_sha256":sha(scores),
         "market_source_reopen":"not needed; selected epochs and causal ages independently validated from frozen paired artifact; source/input hashes independently reverified"}
    path=root/"INDEPENDENT_AUDIT.json"; path.write_text(json.dumps(out,indent=2,sort_keys=True)+"\n")
    print(json.dumps({"overall_pass":out["overall_pass"],"checks":len(checks),"primary":recomputed["15"],"sha256":sha(path)},indent=2))
if __name__=="__main__": main()

