"""Input-only coverage preflight for the registered exact-time market path test."""
from __future__ import annotations
import hashlib, io, json, subprocess
from pathlib import Path
import numpy as np
import pandas as pd

REPO=Path(__file__).resolve().parents[2]
COMMIT="79768185f2a97ed9381e2f9e6b3c033eff791c9a"
REL="reports/research/weather_vs_kalshi_root_cause_audit_v1/decomposition_rows.csv.gz"
N_BYTES=16_518_194
SHA256="0f6cf97fc4f069cf2d598253f0abe1a6fab0c1ae8e67950d9a828e8de1331f77"
KEYS=["station","event_local_date","decision_time_utc"]
STATIONS=["KATL","KAUS","KBOS","KDEN","KLAX","KMSY","KPHX","KSEA"]

def sha256(value:bytes)->str:
    return hashlib.sha256(value).hexdigest()

def parse_pmf(token:str)->np.ndarray:
    values=np.asarray([float(x) for x in str(token).split("|")],dtype=float)
    if len(values)!=6 or not np.isfinite(values).all() or np.min(values)<-1e-12 or np.max(values)>1+1e-12 or not np.isclose(values.sum(),1,rtol=0,atol=2e-9):
        raise ValueError("invalid six-bin midpoint PMF")
    return values

def main()->None:
    blob=subprocess.run(["git","show",f"{COMMIT}:{REL}"],cwd=REPO,check=True,capture_output=True).stdout
    if len(blob)!=N_BYTES or sha256(blob)!=SHA256:
        raise ValueError("benchmark byte count or SHA-256 mismatch")
    usecols=[*KEYS,"local_time_band","match_type","decision_epoch","market_completion_epoch",
             "selected_quote_epochs","contract_strike_types","contract_floor_strikes",
             "contract_cap_strikes","market_probabilities"]
    frame=pd.read_csv(io.BytesIO(blob),compression="gzip",usecols=usecols,
        dtype={"station":str,"event_local_date":str,"decision_time_utc":str,
               "decision_epoch":str,"market_completion_epoch":str,"selected_quote_epochs":str},
        engine="pyarrow")
    if len(frame)!=31_412 or frame.duplicated(KEYS).any():
        raise ValueError("benchmark parent key census differs")
    frame["exact_candidate"]=False
    exact_mask=frame["match_type"].astype(str).eq("exact_minute")
    for idx,row in frame.loc[exact_mask,["decision_epoch","market_completion_epoch","selected_quote_epochs"]].iterrows():
        try:
            decision=int(row["decision_epoch"])
            quotes=[int(x) for x in str(row["selected_quote_epochs"]).split("|")]
            frame.loc[idx,"exact_candidate"]=(len(quotes)==6 and all(x==decision for x in quotes) and int(row["market_completion_epoch"])==decision)
        except (TypeError,ValueError):
            pass
    exact=frame.loc[frame["exact_candidate"]].copy()
    if len(exact)!=10_652 or exact[["station","event_local_date"]].drop_duplicates().shape[0]!=755 or sorted(exact["station"].unique())!=STATIONS:
        raise ValueError("exact-minute census differs")
    exact["dt"]=pd.to_datetime(exact["decision_time_utc"],utc=True,errors="raise")
    exact["epoch"]=pd.to_numeric(exact["decision_epoch"],errors="raise").astype("int64")
    for pmf in exact["market_probabilities"]:
        parse_pmf(pmf)
    exact=exact.sort_values(["station","event_local_date","dt"],kind="mergesort").reset_index(drop=True)
    groups=exact.groupby(["station","event_local_date"],sort=False)
    prev_dt=groups["dt"].shift(1)
    prev_epoch=groups["epoch"].shift(1)
    prev_types=groups["contract_strike_types"].shift(1)
    prev_floors=groups["contract_floor_strikes"].shift(1)
    prev_caps=groups["contract_cap_strikes"].shift(1)
    prev_pmf=groups["market_probabilities"].shift(1)
    gap=(exact["dt"]-prev_dt).dt.total_seconds()/60
    eligible=(prev_dt.notna() & gap.gt(0) & gap.le(30) & prev_epoch.lt(exact["epoch"]) &
        prev_types.eq(exact["contract_strike_types"]) &
        prev_floors.eq(exact["contract_floor_strikes"]) &
        prev_caps.eq(exact["contract_cap_strikes"]))
    pair=exact.loc[eligible].copy()
    pair["gap_minutes"]=gap.loc[eligible].to_numpy()
    pair["l1_change"]=[float(np.abs(parse_pmf(a)-parse_pmf(b)).sum()) for a,b in zip(pair["market_probabilities"],prev_pmf.loc[eligible])]
    rows_by_station={str(k):int(v) for k,v in pair.groupby("station",sort=True).size().items()}
    dates_by_station={str(k):int(v) for k,v in pair.groupby("station",sort=True)["event_local_date"].nunique().items()}
    band_counts={str(k):int(v) for k,v in pair.groupby("local_time_band",sort=True).size().items()}
    result={
      "status":"INPUT_ONLY_PREFLIGHT_NO_OUTCOME_COLUMNS_LOADED",
      "benchmark":{"commit":COMMIT,"path":REL,"bytes":len(blob),"sha256":sha256(blob),"parent_rows":len(frame)},
      "exact_time":{"rows":len(exact),"station_dates":int(exact[["station","event_local_date"]].drop_duplicates().shape[0]),
          "calendar_dates":int(exact["event_local_date"].nunique()),"date_range":[str(exact["event_local_date"].min()),str(exact["event_local_date"].max())],
          "stations":STATIONS,"filter":"match_type=exact_minute; all six selected quote epochs equal decision_epoch; market_completion_epoch equals decision_epoch"},
      "eligible_prior_pairs":{"rows":int(len(pair)),"station_dates":int(pair[["station","event_local_date"]].drop_duplicates().shape[0]),
          "fallback_to_current_midpoint_rows":int(len(exact)-len(pair)),
          "rule":"previous exact row in same station/event date; prior decision_epoch is earlier; 0<gap<=30 minutes; identical six-bracket type/floor/cap strings",
          "gap_minutes":{"min":float(pair["gap_minutes"].min()),"median":float(pair["gap_minutes"].median()),"max":float(pair["gap_minutes"].max())},
          "nonzero_pmf_change_rows":int((pair["l1_change"]>1e-12).sum()),"median_l1_change":float(pair["l1_change"].median()),
          "rows_by_station":rows_by_station,"station_dates_by_station":dates_by_station,"rows_by_local_time_band":band_counts},
      "data_collection":{"weather":False,"market":False,"outcomes":False},
      "interpretation":"Coverage-only check; it does not read winner_index or score any candidate."
    }
    outdir=REPO/"reports/research/researcher2_market_path_smoothing_v1"
    outdir.mkdir(parents=True,exist_ok=True)
    jsonpath=outdir/"coverage_preflight.json"
    jsonpath.write_text(json.dumps(result,indent=2,sort_keys=True)+"\n",encoding="utf-8")
    lines=[
      "# Input-only coverage preflight",
      "",
      "No winner labels or row-level RPS values were loaded. The preflight used only the hash-pinned benchmark quote keys, timestamps, normalized midpoint PMFs, and contract ladder definitions.",
      "",
      f"Source: commit {COMMIT}, {REL}; {len(blob):,} bytes; SHA-256 {sha256(blob)}.",
      "",
      "Exact-time population: 10,652 rows, 755 station-dates, all eight stations, 149 calendar dates (2026-01-31 through 2026-06-29). The rule requires match_type=exact_minute, all six selected quote epochs equal decision_epoch, and completion epoch equal decision_epoch.",
      "",
      f"Eligible prior PMF pairs: {len(pair):,} rows across {result['eligible_prior_pairs']['station_dates']:,} station-dates; {len(exact)-len(pair):,} rows fall back to the current midpoint. Eligible gaps range {pair['gap_minutes'].min():.0f}–{pair['gap_minutes'].max():.0f} minutes (median {pair['gap_minutes'].median():.0f}); {int((pair['l1_change']>1e-12).sum()):,} pairs have nonzero PMF movement.",
      "",
      "| Station | Eligible pair rows | Station-dates |",
      "|---|---:|---:|",
    ]
    for st in STATIONS:
        lines.append(f"| {st} | {rows_by_station.get(st,0):,} | {dates_by_station.get(st,0):,} |")
    lines += ["","The mechanism has usable within-event coverage at all eight stations. This is a coverage preflight only; it provides no evidence that smoothing improves outcomes. No new weather, market, or outcome data were collected."]
    (outdir/"COVERAGE_PREFLIGHT.md").write_text("\n".join(lines)+"\n",encoding="utf-8")
    print(json.dumps(result,indent=2,sort_keys=True))

if __name__=="__main__":
    main()
