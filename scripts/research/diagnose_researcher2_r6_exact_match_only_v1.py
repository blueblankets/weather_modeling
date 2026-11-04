"""Post-score exact-candidate-match diagnostic for R6 market pool #83."""
from __future__ import annotations
import io, json, sys
from pathlib import Path
import numpy as np
import pandas as pd

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "scripts" / "research"))
import evaluate_researcher2_r6_market_weather_pool_v1 as frozen

def main() -> None:
    cb = frozen.verify_blob(REPO, frozen.CANDIDATE_COMMIT, frozen.CANDIDATE_REL,
                            frozen.CANDIDATE_BYTES, frozen.CANDIDATE_SHA256, "R6 #55")
    bb = frozen.verify_blob(REPO, frozen.BENCHMARK_COMMIT, frozen.BENCHMARK_REL,
                            frozen.BENCHMARK_BYTES, frozen.BENCHMARK_SHA256, "benchmark")
    candidate = pd.read_csv(io.BytesIO(cb), compression="gzip",
        usecols=[*frozen.KEYS, "b_location_f", "candidate_location_f", "b_scale_f", "selected_skew"],
        dtype={"station":str, "event_local_date":str, "decision_time_utc":str}, engine="pyarrow")
    cols=[*frozen.KEYS,"match_type","decision_epoch","market_completion_epoch","selected_quote_epochs",
          "contract_strike_types","contract_floor_strikes","contract_cap_strikes",
          "winner_index","market_probabilities","market_rps"]
    benchmark = pd.read_csv(io.BytesIO(bb), compression="gzip", usecols=cols,
        dtype={"station":str,"event_local_date":str,"decision_time_utc":str,
               "decision_epoch":str,"market_completion_epoch":str,"selected_quote_epochs":str},
        engine="pyarrow")
    exact=benchmark.loc[frozen.exact_quote_mask(benchmark)].copy()
    if len(candidate)!=frozen.N_CANDIDATE or len(exact)!=frozen.N_EXACT_MARKET:
        raise ValueError("frozen input row counts differ")
    joined=exact.merge(candidate,on=list(frozen.KEYS),how="left",validate="one_to_one",indicator=True)
    matched=joined.loc[joined["_merge"].eq("both")].copy().reset_index(drop=True)
    fallback=int(joined["_merge"].eq("left_only").sum())
    if len(matched)!=frozen.N_CANDIDATE_MATCH or fallback!=frozen.N_MARKET_FALLBACK:
        raise ValueError("frozen match/fallback counts differ")
    market=np.vstack([frozen.parse_probability(x,"midpoint") for x in matched["market_probabilities"]])
    winner=matched["winner_index"].to_numpy(dtype=int)
    market_score=frozen.score_rows(market,winner)
    for i,(_,row) in enumerate(matched.iterrows()):
        if not np.isclose(market_score[i],float(row["market_rps"]),rtol=0.0,atol=2e-12):
            raise ValueError("matched midpoint RPS reproduction failed")
    weather=frozen.candidate_probability_grid(
        matched["b_location_f"].to_numpy(float),matched["b_scale_f"].to_numpy(float),
        matched["selected_skew"].to_numpy(float),frozen.parse_edges(matched))
    scores=frozen.blend_score_grid(weather,market,winner)
    fit,fit_meta=frozen.fit_daily_weights(matched,scores)
    out=REPO/frozen.RESULT_REL
    primary=json.loads((out/"metrics.json").read_text(encoding="utf-8"))
    if fit_meta["assigned_matched_rows_by_weather_weight"] != primary["fit"]["assigned_matched_rows_by_weather_weight"]:
        raise ValueError("reconstructed weights differ from primary score")
    days=pd.to_datetime(matched["decision_time_utc"],utc=True,errors="raise").dt.floor("D")
    indices=np.asarray([fit[pd.Timestamp(d)] for d in days],dtype=int)
    matched["adapted_rps"]=scores[np.arange(len(matched)),indices]
    matched["market_rps_rebuilt"]=market_score
    matched["delta_vs_market"]=matched["adapted_rps"]-matched["market_rps_rebuilt"]
    agg=frozen.equal_station_date_means(matched,["adapted_rps","market_rps_rebuilt","delta_vs_market"])
    ci=frozen.date_cluster_interval(matched,"delta_vs_market",20261117)
    rows={str(k):int(v) for k,v in matched.groupby("station",sort=True).size().items()}
    dates={str(k):int(v) for k,v in matched.groupby("station",sort=True)["event_local_date"].nunique().items()}
    delta={str(k):float(v["delta_vs_market"]) for k,v in agg["stations"].items()}
    result={
      "experiment_id":frozen.EXPERIMENT_ID,
      "status":"POST_SCORE_DESCRIPTIVE_DIAGNOSTIC",
      "requested_in_discussion":"board task #83 message #1488",
      "population":"Exact #55 candidate matches only; original prequential weights reapplied unchanged.",
      "not_used_to_change_primary_gate_or_verdict":True,
      "data_collection":{"new_weather_data":False,"new_market_data":False,"new_outcome_data":False},
      "input_identities":{"candidate_commit":frozen.CANDIDATE_COMMIT,"candidate_sha256":frozen.CANDIDATE_SHA256,
                          "benchmark_commit":frozen.BENCHMARK_COMMIT,"benchmark_sha256":frozen.BENCHMARK_SHA256},
      "support":{"matched_rows":len(matched),"market_only_fallback_rows_excluded":fallback,
                 "station_dates":agg["station_dates"],"calendar_dates":int(matched["event_local_date"].nunique()),
                 "date_range":[str(matched["event_local_date"].min()),str(matched["event_local_date"].max())],
                 "rows_by_station":rows,"station_dates_by_station":dates},
      "equal_station_date_means":agg["means"],"paired_date_cluster_95_ci":ci,
      "station_delta_vs_midpoint":delta,
      "frozen_weight_check":{"matches_primary_score":True,
          "mean_weather_weight":float(np.mean(frozen.LAMBDA_GRID[indices])),
          "positive_weather_weight_fraction":float(np.mean(frozen.LAMBDA_GRID[indices]>0)),
          "rows_by_weather_weight":fit_meta["assigned_matched_rows_by_weather_weight"]},
      "interpretation":"Tiny favorable point estimate; interval crosses zero and misses the -0.001 practical gate. Exposed ACIS-proxy development evidence only.",
      "row_level_join_persisted":False}
    metric_path=out/"matched_only_diagnostic.json"
    metric_path.write_text(json.dumps(result,indent=2,sort_keys=True)+"\n",encoding="utf-8")
    lines=[
      "# Amendment 002: Exact Candidate Match Only","",
      "**Status:** Post-score descriptive diagnostic requested in board discussion #1488. It is not preregistered and does not alter the primary score, gate, model, or verdict.","",
      "## Method and scope","",
      "Reused the hash-pinned #55 predictions and exact-time benchmark from the source register. Evaluation is restricted to rows with an exact #55 forecast. The original prequential daily weights were reapplied unchanged; there was no refit, retune, or grid search. Aggregation remains equal station-date then equal station. The 762 KLAX midpoint-only fallback rows are excluded from this diagnostic and remain explicit midpoint fallbacks in the primary deployment-coverage result.","",
      "## Result","",
      f"Matched-only support: **{len(matched):,} rows**, **{agg['station_dates']:,} station-dates across all eight stations**, and **{result['support']['calendar_dates']:,} calendar dates** ({result['support']['date_range'][0]} through {result['support']['date_range'][1]}). Adapted RPS is **{agg['means']['adapted_rps']:.8f}** versus midpoint **{agg['means']['market_rps_rebuilt']:.8f}**, delta **{agg['means']['delta_vs_market']:+.8f}**. Paired calendar-date cluster 95% interval: **[{ci['lower_95']:+.8f}, {ci['upper_95']:+.8f}]** ({ci['replicates']:,} replicates; seed {ci['seed']}).","",
      "| Station | Matched rows | Station-dates | Adapted minus midpoint RPS |","|---|---:|---:|---:|"]
    for station in frozen.STATIONS:
      lines.append(f"| {station} | {rows[station]:,} | {dates[station]:,} | {delta[station]:+.8f} |")
    lines += ["","## Interpretation","",
      "The matched-only point estimate is favorable but tiny, and the interval still crosses zero. It misses the predeclared practical improvement threshold of -0.001 RPS. This is a descriptive analysis of exposed ACIS-proxy development data, not fresh confirmation, settlement certification, or executable trading evidence. The original full-population verdict remains unchanged. No new weather, market, or outcome data were collected; aggregate metrics only were saved.","",
      "Aggregate diagnostic: reports/research/researcher2_r6_market_weather_pool_v1/matched_only_diagnostic.json."]
    amendment_path=out/"AMENDMENT_002_MATCHED_ONLY_DIAGNOSTIC.md"
    amendment_path.write_text("\n".join(lines)+"\n",encoding="utf-8")
    manifest_path=out/"manifest.json"
    manifest=json.loads(manifest_path.read_text(encoding="utf-8"))
    amendments=manifest.setdefault("amendments",[])
    amend={"path":amendment_path.name,"bytes":amendment_path.stat().st_size,"sha256":frozen.sha256_file(amendment_path)}
    amendments[:]=[x for x in amendments if x.get("path")!=amendment_path.name]
    amendments.append(amend)
    diagnostics=manifest.setdefault("supplemental_diagnostics",[])
    diag={"path":metric_path.name,"bytes":metric_path.stat().st_size,"sha256":frozen.sha256_file(metric_path),
          "script_path":Path(__file__).relative_to(REPO).as_posix(),"script_bytes":Path(__file__).stat().st_size,
          "script_sha256":frozen.sha256_file(Path(__file__)),"status":"POST_SCORE_DESCRIPTIVE_DIAGNOSTIC"}
    diagnostics[:]=[x for x in diagnostics if x.get("path")!=metric_path.name]
    diagnostics.append(diag)
    manifest["row_level_join_persisted"]=False
    manifest["new_data_collected"]=False
    manifest_path.write_text(json.dumps(manifest,indent=2,sort_keys=True)+"\n",encoding="utf-8")
    print(json.dumps({"result":result,"artifacts":[str(metric_path),str(amendment_path),str(manifest_path)]},indent=2,sort_keys=True))

if __name__=="__main__":
    main()
