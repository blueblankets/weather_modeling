#!/usr/bin/env python3
from __future__ import annotations
import argparse,bisect,csv,gzip,hashlib,io,json,statistics
from collections import Counter,defaultdict
from datetime import datetime,timedelta,timezone
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]; KEY=("station","event_local_date","decision_time_utc")
LINEAGE=("forecast_source_sha256","observation_source_sha256","stage1_panel_manifest_sha256","missing_reason")
def sha(p):
 h=hashlib.sha256()
 with p.open("rb") as f:
  for b in iter(lambda:f.read(1<<20),b""): h.update(b)
 return h.hexdigest()
def dt(s): return datetime.fromisoformat(s.replace("Z","+00:00"))
def fmt(x): return "" if x is None else format(float(x),".10g")
def dump(p,x): p.parent.mkdir(parents=True,exist_ok=True); p.write_text(json.dumps(x,sort_keys=True,separators=(",",":"))+"\n",encoding="utf-8")
def load_keys(root):
 out=[]
 for p in sorted((root/"partitions").glob("station=*/month=*/training_view.csv.gz")):
  with gzip.open(p,"rt",newline="",encoding="utf-8") as f:
   for r in csv.DictReader(f): out.append(tuple(r[k] for k in KEY))
 if len(out)!=len(set(out)): raise RuntimeError("duplicate Stage1 physical decision key")
 return sorted(out)
def load_forecast(path):
 cycles={"hrrr":{},"gfs":{}}
 with gzip.open(path,"rt",newline="",encoding="utf-8") as f:
  header=next(csv.reader(f)); ix={n:i for i,n in enumerate(header)}
  for line in f:
   # GEFS members and HRRR supplemental dominate row count; reject them before CSV parsing.
   if not (line.startswith("hrrr,") or line.startswith("gfs,")):continue
   r=next(csv.reader([line])); m=r[ix["model"]]
   if r[ix["variable"]]!="temperature_2m" or r[ix["member"]]!="":continue
   cycle=r[ix["cycle_utc"]]; c=cycles[m].setdefault(cycle,{"cycle":dt(cycle),"avail":dt(r[ix["assumed_available_at_utc"]]),"series":[]})
   c["series"].append((dt(r[ix["valid_time_utc"]]),float(r[ix["value"]])))
 for mm in cycles.values():
  for c in mm.values(): c["series"].sort()
 return cycles
def select_cycle(cycles,decision,max_age):
 ok=[c for c in cycles.values() if c["avail"]<=decision and (decision-c["cycle"]).total_seconds()/3600<=max_age]
 return max(ok,key=lambda c:c["cycle"]) if ok else None
def load_obs(path):
 rows=defaultdict(list)
 with gzip.open(path,"rt",newline="",encoding="utf-8") as f:
  for r in csv.DictReader(f):
   if r["variable"]=="temperature_2m": rows[r["local_standard_time"][:10]].append((dt(r["observation_time_utc"]),dt(r["assumed_available_at_utc"]),float(r["value"])))
 for x in rows.values():x.sort()
 return dict(rows)
def f_at(series,t):
 i=bisect.bisect_right(series,t,key=lambda x:x[0])-1
 return series[i][1] if i>=0 else None
def obs_asof(rows,target,decision,tolerance=None):
 i=bisect.bisect_right(rows,target,key=lambda x:x[0])-1
 while i>=0 and rows[i][1]>decision: i-=1
 if i<0:return None
 cand=rows[i]
 if tolerance is not None and target-cand[0]>tolerance:return None
 return cand
def apply_obs_quality(rows,policy):
 if not policy:return list(rows)
 if policy.get("policy_id")!="causal_isolated_spike_confirmation_v1":raise RuntimeError("unknown observation quality policy")
 lookback=timedelta(minutes=float(policy["lookback_minutes"])); confirm=timedelta(minutes=float(policy["confirmation_window_minutes"])); minimum=int(policy["minimum_prior_observations"]); dev=float(policy["deviation_from_prior_median_f"]); tol=float(policy["confirmation_tolerance_f"])
 accepted=[]
 for pos,cand in enumerate(rows):
  prior=[]; lower=cand[0]-lookback
  for j in range(pos-1,-1,-1):
   x=rows[j]
   if x[0]<lower:break
   prior.append(x[2])
  if len(prior)<minimum or abs(cand[2]-statistics.median(prior))<=dev:
   accepted.append(cand); continue
  upper=cand[0]+confirm; confirmed=False
  for j in range(pos+1,len(rows)):
   x=rows[j]
   if x[0]>upper:break
   if abs(x[2]-cand[2])<=tol:confirmed=True; break
  if confirmed:accepted.append(cand)
 return accepted
def day_bounds(date_s,offset_min):
 d=datetime.fromisoformat(date_s).replace(tzinfo=timezone.utc); start=d-timedelta(minutes=offset_min)
 return start,start+timedelta(days=1)
def features_for(key,fc,obs,rules,cfg,obs_policy):
 st,date_s,decision_s=key; decision=dt(decision_s); start,end=day_bounds(date_s,rules[st]["standard_utc_offset_minutes"])
 if isinstance(obs,dict):obs=obs.get(date_s,[])
 else:obs=[x for x in obs if start<=x[0]<end]
 available=[x for x in obs if x[0]<=decision and x[1]<=decision]
 quality=apply_obs_quality(available,obs_policy)
 fresh=[x for x in quality if (decision-x[0]).total_seconds()/3600<=float(cfg["observation_max_staleness_hours"])]
 h=select_cycle(fc["hrrr"],decision,cfg["forecast_max_staleness_hours"]["hrrr"]); g=select_cycle(fc["gfs"],decision,cfg["forecast_max_staleness_hours"]["gfs"]); reasons={m:[] for m in "ABC"}
 A={k:None for k in cfg["mechanisms"]["A"]}
 if h:
  future=[x for x in h["series"] if start<=x[0]<end and x[0]>decision]
  if future:
   peak=max(v for _,v in future); peak_t=next(t for t,v in future if v==peak)
   A["hrrr_path_peak_lead_minutes"]=(peak_t-decision).total_seconds()/60; A["hrrr_path_end_minus_peak_f"]=future[-1][1]-peak
   short=[x for x in future if x[0]<=min(decision+timedelta(hours=3),end)]
   if len(short)>=2: A["hrrr_path_next3h_change_f"]=short[-1][1]-short[0][1]; A["hrrr_path_next3h_range_f"]=max(v for _,v in short)-min(v for _,v in short)
   else: reasons["A"].append("insufficient_next3h_points")
  else: reasons["A"].append("no_future_in_day_hrrr_path")
 else: reasons["A"].append("no_eligible_hrrr_cycle")
 B={k:None for k in cfg["mechanisms"]["B"]}; current=fresh[-1] if fresh else None
 if current:
  lo=timedelta(minutes=cfg["innovation_prior_min_minutes"]); hi=timedelta(minutes=cfg["innovation_prior_max_minutes"])
  prior=None; i=bisect.bisect_left(quality,current[0],key=lambda x:x[0])-1
  while i>=0:
   gap=current[0]-quality[i][0]
   if gap>hi:break
   if gap>=lo:prior=quality[i]; break
   i-=1
  for model,cy in (("hrrr",h),("gfs",g)):
   if not cy: reasons["B"].append("no_eligible_"+model+"_cycle"); continue
   fv=f_at(cy["series"],current[0])
   if fv is None: reasons["B"].append("no_"+model+"_forecast_at_current_obs"); continue
   resid=current[2]-fv; B[model+"_obs_residual_f"]=resid
   if prior:
    pf=f_at(cy["series"],prior[0])
    if pf is not None:B[model+"_obs_residual_innovation_f"]=resid-(prior[2]-pf)
    else:reasons["B"].append("no_"+model+"_forecast_at_prior_obs")
   else:reasons["B"].append("no_prior_obs_15_60m")
 else:reasons["B"].append("no_causal_observation")
 C={k:None for k in cfg["mechanisms"]["C"]}; samples=[]
 if current:
  tol=timedelta(minutes=cfg["observation_history_asof_tolerance_minutes"])
  for off in cfg["observation_history_target_minutes"]:samples.append(obs_asof(quality,current[0]-timedelta(minutes=off),decision,tol))
  C["obs_5m_history_complete"]=1 if all(samples) else 0
  for i,n in enumerate(cfg["mechanisms"]["C"][:4]):
   if samples[i] and samples[i+1]:C[n]=samples[i][2]-samples[i+1][2]
  if not all(samples):reasons["C"].append("incomplete_5m_history")
 else:C["obs_5m_history_complete"]=0; reasons["C"].append("no_causal_observation")
 return A,B,C,{m:";".join(sorted(set(reasons[m]))) for m in "ABC"}
def previous_month(month):
 y,m=map(int,month.split("-")); m-=1
 if m==0:y-=1;m=12
 return f"{y:04d}-{m:02d}"
def next_month(month):
 y,m=map(int,month.split("-")); m+=1
 if m==13:y+=1;m=1
 return f"{y:04d}-{m:02d}"
def load_month_inputs(prep,month,fcm,ocm,forecast_cache=None,observation_cache=None):
 if forecast_cache is None:forecast_cache={}
 if observation_cache is None:observation_cache={}
 fc={"hrrr":{},"gfs":{}}; obs=defaultdict(list)
 needed=(previous_month(month),month,next_month(month))
 for stale in list(forecast_cache):
  if stale not in needed:del forecast_cache[stale]
 for mo in needed:
  p=prep/"forecast_cycle_month_cache"/("cycle_"+mo+".forecast-shard.gz")
  if p.exists():
   if mo not in fcm["shards"] or sha(p)!=fcm["shards"][mo]["sha256"]:raise RuntimeError("forecast month-cache hash drift "+str(p))
   if mo not in forecast_cache:forecast_cache[mo]=load_forecast(p)
   part=forecast_cache[mo]
   for model in fc:fc[model].update(part[model])
 p=prep/"observation_event_month_cache"/("event_"+month+".obs-month.gz")
 if p.exists():
  if month not in ocm["shards"] or sha(p)!=ocm["shards"][month]["sha256"]:raise RuntimeError("observation month-cache hash drift "+str(p))
  for stale in list(observation_cache):
   if stale!=month:del observation_cache[stale]
  if month not in observation_cache:observation_cache[month]=load_obs(p)
  for day,rows in observation_cache[month].items():obs[day].extend(rows)
 for rows in obs.values():rows.sort()
 return fc,dict(obs)
def gzip_writer(path):
 raw=path.open("wb"); gz=gzip.GzipFile(filename="",mode="wb",fileobj=raw,compresslevel=9,mtime=0)
 return raw,gz,io.TextIOWrapper(gz,encoding="utf-8",newline="")
def main(argv=None):
 ap=argparse.ArgumentParser(); ap.add_argument("--config",type=Path,default=ROOT/"configs/full_history_feature_mechanisms_v1.json"); ap.add_argument("--output-dir",type=Path,default=ROOT/"reports/research/full_history_feature_mechanisms_v1"); a=ap.parse_args(argv)
 cfg=json.loads(a.config.read_text()); stage=Path(cfg["stage1_panel_root"]); pm=stage/"PANEL_MANIFEST.json"
 if sha(pm)!=cfg["stage1_panel_manifest_sha256"]:raise RuntimeError("Stage1 PANEL_MANIFEST hash drift")
 manifest=json.loads(pm.read_text()); keys=load_keys(stage)
 if len(keys)!=manifest["materialized_row_count"]:raise RuntimeError("Stage1 key count mismatch")
 rules=json.loads((ROOT/cfg["settlement_rules"]).read_text())["rules"]; by_station=defaultdict(list)
 for k in keys:by_station[k[0]].append(k)
 coverage={m:Counter() for m in "ABC"}; lineage={}; out=a.output_dir; side=out/"sidecars"; side.mkdir(parents=True,exist_ok=True)
 handles={}; writers={}
 for m in "ABC":
  path=side/(m+".csv.gz"); raw,gz,txt=gzip_writer(path); handles[m]=(raw,gz,txt)
  fields=list(KEY)+cfg["mechanisms"][m]+list(LINEAGE); writers[m]=csv.DictWriter(txt,fieldnames=fields,lineterminator="\n"); writers[m].writeheader()
 for st in manifest["stations"]:
  sm=manifest["station_summaries"][st]; prep=stage/"prepared"/st; fp=prep/"forecast_records.csv.gz"; op=prep/"observation_records.csv.gz"; fsha=sha(fp); osha=sha(op)
  if fsha!=sm["forecast"]["sha256"] or osha!=sm["observations"]["output"]["sha256"]:raise RuntimeError("prepared source hash drift "+st)
  fcm_path=prep/"forecast_cycle_month_cache"/"manifest.json"; ocm_path=prep/"observation_event_month_cache"/"MANIFEST.json"
  fcm=json.loads(fcm_path.read_text()); ocm=json.loads(ocm_path.read_text())
  if fcm["canonical_forecast_sha256"]!=fsha or ocm["canonical_observation_sha256"]!=osha:raise RuntimeError("month-cache canonical binding drift "+st)
  expected_cache=manifest["merge_provenance"]["prepared_forecast_verification"][st]["cache_manifest_sha256"]
  if sha(fcm_path)!=expected_cache:raise RuntimeError("forecast month-cache manifest binding drift "+st)
  panel_cfg_path=ROOT/"reports/research/intraday_settlement_window_alignment_v1/corrected_panels"/st/"PANEL_CONFIG.json"
  if sha(panel_cfg_path)!=cfg["panel_config_sha256"][st]:raise RuntimeError("frozen panel config hash drift "+st)
  panel_cfg=json.loads(panel_cfg_path.read_text()); obs_policy=panel_cfg.get("observation_quality_policy")
  if float(panel_cfg["max_staleness_hours"]["asos"])!=float(cfg["observation_max_staleness_hours"]):raise RuntimeError("ASOS staleness contract drift "+st)
  lineage[st]={"forecast_source_sha256":fsha,"observation_source_sha256":osha}
  station_months=defaultdict(list)
  for key in by_station[st]:station_months[key[1][:7]].append(key)
  forecast_cache={}; observation_cache={}
  for month in sorted(station_months):
   fc,obs=load_month_inputs(prep,month,fcm,ocm,forecast_cache,observation_cache)
   for key in station_months[month]:
    A,B,C,reasons=features_for(key,fc,obs,rules,cfg,obs_policy)
    for m,vals in (("A",A),("B",B),("C",C)):
     row=dict(zip(KEY,key)); row.update({k:fmt(v) for k,v in vals.items()}); row.update({"forecast_source_sha256":fsha,"observation_source_sha256":osha,"stage1_panel_manifest_sha256":cfg["stage1_panel_manifest_sha256"],"missing_reason":reasons[m]}); writers[m].writerow(row); coverage[m]["rows"]+=1
     if all(row[x]!="" for x in cfg["mechanisms"][m]):coverage[m]["complete_rows"]+=1
 for raw,gz,txt in handles.values():txt.flush(); txt.detach(); gz.close(); raw.close()
 artifacts={}
 for m in "ABC":
  path=side/(m+".csv.gz"); fields=list(KEY)+cfg["mechanisms"][m]+list(LINEAGE)
  artifacts[m]={"path":path.as_posix(),"rows":coverage[m]["rows"],"bytes":path.stat().st_size,"sha256":sha(path),"fields":fields}
 cov={m:dict(coverage[m])|{"missing_or_partial_rows":coverage[m]["rows"]-coverage[m]["complete_rows"]} for m in "ABC"}
 dump(out/"coverage.json",{"schema_version":1,"physical_decision_keys":len(keys),"coverage":cov,"model_scoring_performed":False,"market_or_outcome_data_read":False})
 common={"schema_version":1,"feature_set_id":cfg["feature_set_id"],"stage1_panel_manifest":{"path":pm.as_posix(),"sha256":sha(pm)},"station_prepared_source_hashes":lineage,"config_sha256":sha(a.config),"materializer_sha256":sha(Path(__file__)),"physical_decision_keys":len(keys),"model_scoring_performed":False,"market_or_outcome_data_read":False,"labels_or_outcomes_read":False}
 dump(out/"manifest.json",common|{"artifacts":artifacts,"key_fields":list(KEY),"coverage":cov})
 for m in "ABC":
  if artifacts[m]["rows"]!=len(keys):raise RuntimeError("sidecar physical key parity failed "+m)
  dump(side/(m+".MANIFEST.json"),common|{"sidecar_id":cfg["feature_set_id"]+"_"+m,"verdict":"PASS","family":m,"key_columns":list(KEY),"feature_columns":cfg["mechanisms"][m],"output":artifacts[m],"coverage":cov[m],"checks":{"physical_key_parity":True,"deterministic_gzip_mtime_zero":True,"no_market_data":True,"no_labels_or_outcomes":True}})
 return 0
if __name__=="__main__":raise SystemExit(main())
