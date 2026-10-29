"""Score the frozen exact-minute Kalshi market-prior experiment V1."""
from __future__ import annotations
import argparse, csv, gzip, hashlib, io, json, math, random, subprocess, sys
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path
from statistics import mean
from typing import Iterable, Sequence

EXPERIMENT_ID = "causal_market_prior_exact_minute_v1"
REGISTRY_PATH = "experiments/registry/causal_market_prior_exact_minute_v1.json"
CONFIG_PATH = "configs/causal_market_prior_exact_minute_v1.json"
SOURCE_COMMIT = "792759098c80caa6df2a959313e7c8d5c63fa64e"
SOURCE_PATH = "reports/research/weather_vs_kalshi_root_cause_audit_v1/decomposition_rows.csv.gz"
SOURCE_SHA256 = "0f6cf97fc4f069cf2d598253f0abe1a6fab0c1ae8e67950d9a828e8de1331f77"
CONFIG_SHA256 = "85744dd52c80a8d3f08c5912028a1874255a2115cd8621695ee4424241bfeb77"
FROZEN_DECLARATION_SHA256 = "1e121f2e2a84858f5111772c6aad7f63fab5d76fbf2ce795416bc708282ca514"
STATIONS = ("KATL", "KAUS", "KBOS", "KDEN", "KLAX", "KMSY", "KPHX", "KSEA")
EXPECTED_ROWS, EXPECTED_STATION_DATES = 10_652, 755
BOOTSTRAP_REPLICATES, BOOTSTRAP_SEED = 20_000, 20261029
LAMBDA_GRID = tuple(round(i * 0.05, 2) for i in range(21))

class ExperimentError(RuntimeError):
    """Frozen input or scoring invariant failed."""

@dataclass(frozen=True)
class Decision:
    station: str
    event_date: date
    decision_time_utc: str
    decision_epoch: int
    local_time_band: str
    winner_index: int
    winner_type: str
    market: tuple[float, ...]
    c1: tuple[float, ...]

@dataclass(frozen=True)
class Scored:
    row: Decision
    block: int
    lam: float
    candidate: tuple[float, ...]

def sha(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()

def canonical(value: object) -> bytes:
    return (json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False) + "\n").encode()

def git(root: Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=root, check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True).stdout.strip()

def committed(root: Path, path: str) -> bytes:
    return subprocess.run(["git", "show", f"HEAD:{path}"], cwd=root, check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE).stdout

def validate_registration(root: Path) -> tuple[dict, str]:
    reg_bytes = (root / REGISTRY_PATH).read_bytes()
    cfg_bytes = (root / CONFIG_PATH).read_bytes()
    reg, cfg = json.loads(reg_bytes), json.loads(cfg_bytes)
    reg_sha = sha(reg_bytes)
    if reg.get("experiment_id") != EXPERIMENT_ID or reg_sha != FROZEN_DECLARATION_SHA256:
        raise ExperimentError("registry identity differs from its frozen declaration")
    if committed(root, REGISTRY_PATH) != reg_bytes or committed(root, CONFIG_PATH) != cfg_bytes:
        raise ExperimentError("registry/config must match committed HEAD")
    if sha(cfg_bytes) != CONFIG_SHA256 or cfg.get("experiment_id") != EXPERIMENT_ID:
        raise ExperimentError("detailed config identity mismatch")
    return reg, reg_sha

def parse_pmf(raw: str, field: str) -> tuple[float, ...]:
    try:
        p = tuple(float(x) for x in raw.split("|"))
    except ValueError as exc:
        raise ExperimentError(f"invalid probability in {field}") from exc
    if len(p) != 6 or any(not math.isfinite(x) or x < -1e-12 for x in p) or not math.isclose(sum(p), 1.0, abs_tol=2e-9):
        raise ExperimentError(f"invalid six-bracket PMF in {field}")
    return p

def read_rows(root: Path) -> tuple[list[Decision], dict]:
    raw = subprocess.run(["git", "show", f"{SOURCE_COMMIT}:{SOURCE_PATH}"], cwd=root, check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE).stdout
    if sha(raw) != SOURCE_SHA256:
        raise ExperimentError("source artifact SHA-256 mismatch")
    required = {"station", "event_local_date", "decision_time_utc", "local_time_band", "match_type", "decision_epoch", "market_completion_epoch", "selected_quote_epochs", "winner_index", "winner_type", "market_probabilities", "c1_fixed_probabilities"}
    rows, seen = [], set()
    try:
        with gzip.open(io.BytesIO(raw), "rt", newline="", encoding="utf-8") as handle:
            reader = csv.DictReader(handle)
            if not required.issubset(reader.fieldnames or ()):
                raise ExperimentError("frozen source CSV schema mismatch")
            for r in reader:
                if r["match_type"] != "exact_minute":
                    continue
                key = (r["station"], r["event_local_date"], r["decision_time_utc"])
                if key in seen:
                    raise ExperimentError(f"duplicate exact-minute row: {key}")
                seen.add(key)
                epoch = int(r["decision_epoch"])
                quote_epochs = [int(x) for x in r["selected_quote_epochs"].split("|")]
                if len(quote_epochs) != 6 or any(x != epoch for x in quote_epochs) or int(r["market_completion_epoch"]) != epoch:
                    raise ExperimentError(f"a selected quote is not at the decision time: {key}")
                winner = int(r["winner_index"])
                if winner not in range(6) or r["winner_type"] not in ("tail", "interior"):
                    raise ExperimentError(f"invalid settlement category: {key}")
                rows.append(Decision(r["station"], date.fromisoformat(r["event_local_date"]), r["decision_time_utc"], epoch, r["local_time_band"], winner, r["winner_type"], parse_pmf(r["market_probabilities"], "market"), parse_pmf(r["c1_fixed_probabilities"], "C1")))
    except (OSError, ValueError, csv.Error) as exc:
        raise ExperimentError(f"could not read source rows: {exc}") from exc
    dates = sorted({r.event_date for r in rows})
    stations = tuple(sorted({r.station for r in rows}))
    station_dates = {(r.station, r.event_date) for r in rows}
    if len(rows) != EXPECTED_ROWS or len(station_dates) != EXPECTED_STATION_DATES or stations != tuple(sorted(STATIONS)):
        raise ExperimentError("exact-minute row, station-date, or station count differs from frozen population")
    if dates[0].isoformat() != "2026-01-31" or dates[-1].isoformat() != "2026-06-29":
        raise ExperimentError("event-date range differs from frozen population")
    summary = {"source_commit": SOURCE_COMMIT, "source_path": SOURCE_PATH, "source_sha256": SOURCE_SHA256, "rows": len(rows), "station_dates": len(station_dates), "stations": list(stations), "event_date_start": dates[0].isoformat(), "event_date_end": dates[-1].isoformat(), "unique_calendar_dates": len(dates)}
    return rows, summary
def linear_pool(market: Sequence[float], c1: Sequence[float], lam: float) -> tuple[float, ...]:
    if len(market) != 6 or len(c1) != 6 or not 0.0 <= lam <= 1.0:
        raise ValueError("linear pool needs six-category PMFs and lambda in [0,1]")
    p = tuple((1.0-lam)*a + lam*b for a,b in zip(market, c1, strict=True))
    if not math.isclose(sum(p), 1.0, rel_tol=0.0, abs_tol=2e-12) or any(x < -1e-12 or not math.isfinite(x) for x in p):
        raise ValueError("linear pool produced invalid probabilities")
    return p

def rps(p: Sequence[float], winner: int) -> float:
    if len(p) != 6 or winner not in range(6):
        raise ValueError("RPS needs a six-bracket PMF and winner index")
    cumulative = total = 0.0
    for index in range(5):
        cumulative += p[index]
        total += (cumulative - float(winner <= index))**2
    return total / 5.0

def entropy(p: Sequence[float]) -> float:
    return -sum(x*math.log(x) for x in p if x > 0.0)

def weighted_mean(values: Iterable[tuple[Decision, float]]) -> float:
    station_dates: dict[tuple[str,date],list[float]] = defaultdict(list)
    for row,value in values:
        station_dates[(row.station,row.event_date)].append(float(value))
    stations: dict[str,list[float]] = defaultdict(list)
    for (station,_),items in station_dates.items():
        stations[station].append(mean(items))
    if not stations:
        raise ExperimentError("cannot score empty population")
    return mean(mean(items) for items in stations.values())

def pmf_for(item: Scored, model: str) -> Sequence[float]:
    if model == "market": return item.row.market
    if model == "c1": return item.row.c1
    if model == "candidate": return item.candidate
    raise ValueError(model)

def summarize(items: Sequence[Scored], model: str) -> dict:
    loss, ent, winprob, topcorrect = [], [], [], []
    for item in items:
        p=pmf_for(item,model); y=item.row.winner_index
        loss.append((item.row,rps(p,y))); ent.append((item.row,entropy(p)))
        winprob.append((item.row,p[y])); topcorrect.append((item.row,float(max(range(6),key=p.__getitem__)==y)))
    return {"rps":weighted_mean(loss),"mean_entropy":weighted_mean(ent),"mean_winning_bracket_probability":weighted_mean(winprob),"top_bracket_accuracy":weighted_mean(topcorrect),"rows":len(items),"station_dates":len({(x.row.station,x.row.event_date) for x in items}),"stations":len({x.row.station for x in items})}

def fit_lambda(rows: Sequence[Decision]) -> tuple[float,float]:
    if not rows: raise ExperimentError("no training rows before the frozen label-age buffer")
    scores=[]
    for lam in LAMBDA_GRID:
        losses=((row,rps(linear_pool(row.market,row.c1,lam),row.winner_index)) for row in rows)
        scores.append((weighted_mean(losses),lam))
    value,lam=min(scores,key=lambda pair:(pair[0],pair[1]))
    return lam,value

def date_blocks(rows: Sequence[Decision], test_count: int=5) -> tuple[list[date],list[list[date]]]:
    dates=sorted({row.event_date for row in rows}); warm=int(math.floor(len(dates)*0.5)); test=dates[warm:]
    if warm<1 or len(test)<test_count: raise ExperimentError("not enough dates for frozen forward split")
    q,r=divmod(len(test),test_count); blocks=[]; start=0
    for i in range(test_count):
        size=q+(1 if i<r else 0); blocks.append(test[start:start+size]); start+=size
    if start!=len(test) or any(not block for block in blocks): raise ExperimentError("invalid contiguous date blocks")
    return dates[:warm],blocks

def score_block(rows: Sequence[Decision], dates: Sequence[date], index: int, lam: float) -> list[Scored]:
    selected=set(dates)
    return [Scored(row,index,lam,linear_pool(row.market,row.c1,lam)) for row in rows if row.event_date in selected]

def ci95(values: Sequence[float]) -> list[float]:
    ordered=sorted(values)
    if not ordered: raise ExperimentError("empty bootstrap distribution")
    return [ordered[int(math.floor(.025*(len(ordered)-1)))],ordered[int(math.ceil(.975*(len(ordered)-1)))]]

def paired_date_bootstrap(items: Sequence[Scored], replicates: int=BOOTSTRAP_REPLICATES, seed: int=BOOTSTRAP_SEED) -> dict:
    per_event: dict[tuple[str,date],list[float]]=defaultdict(list)
    for item in items:
        y=item.row.winner_index
        per_event[(item.row.station,item.row.event_date)].append(rps(item.candidate,y)-rps(item.row.market,y))
    by_date: dict[date,dict[str,float]]=defaultdict(dict)
    for (station,day),values in per_event.items(): by_date[day][station]=mean(values)
    dates=sorted(by_date); stations=sorted({s for d in by_date.values() for s in d})
    station_point={s:mean(by_date[d][s] for d in dates if s in by_date[d]) for s in stations}
    point=mean(station_point.values()); rng=random.Random(seed)
    total_draws=[]; station_draws={s:[] for s in stations}
    for _ in range(replicates):
        sampled=[dates[rng.randrange(len(dates))] for _ in dates]
        sample_station={}
        for station in stations:
            vals=[by_date[d][station] for d in sampled if station in by_date[d]]
            if vals:
                sample_station[station]=mean(vals); station_draws[station].append(sample_station[station])
        total_draws.append(mean(sample_station.values()))
    return {"point_difference":point,"ci95":ci95(total_draws),"calendar_dates":len(dates),"replicates":replicates,"seed":seed,"by_station":{s:{"point_difference":station_point[s],"ci95":ci95(station_draws[s]),"station_dates":sum(s in by_date[d] for d in dates)} for s in stations}}

def compare(items: Sequence[Scored]) -> dict:
    market=summarize(items,"market"); c1=summarize(items,"c1"); candidate=summarize(items,"candidate")
    return {"rows":len(items),"station_dates":len({(x.row.station,x.row.event_date) for x in items}),"market_rps":market["rps"],"c1_rps":c1["rps"],"candidate_rps":candidate["rps"],"candidate_minus_market_rps":candidate["rps"]-market["rps"]}

def reliability(items: Sequence[Scored], model: str) -> list[dict]:
    out=[]
    for b in range(10):
        lo,hi=b/10,(b+1)/10; selected=[]
        for item in items:
            p=pmf_for(item,model); confidence=max(p)
            if lo<=confidence<hi or (b==9 and confidence==1.0):
                selected.append((item,confidence,float(max(range(6),key=p.__getitem__)==item.row.winner_index)))
        if not selected: continue
        conf=weighted_mean((x.row,c) for x,c,_ in selected); acc=weighted_mean((x.row,a) for x,_,a in selected)
        out.append({"confidence_bin":f"[{lo:.1f},{hi:.1f}{']' if b==9 else ')'}","rows":len(selected),"station_dates":len({(x.row.station,x.row.event_date) for x,_,_ in selected}),"mean_top_probability":conf,"top_bracket_accuracy":acc})
    return out
def decision(primary: dict, tail_delta: float, positive_blocks: int) -> tuple[str,dict]:
    by_station=primary["bootstrap"]["by_station"]
    station_point=all(x["point_difference"]<=0.005 for x in by_station.values())
    station_ci=all(x["ci95"][0]<=0.0 for x in by_station.values())
    gates={"pooled_ci95_upper_below_zero":primary["bootstrap"]["ci95"][1]<0.0,"no_station_ci95_entirely_above_zero":station_ci,"no_station_point_degradation_above_0_005":station_point,"tail_point_degradation_at_most_0_005":tail_delta<=0.005,"positive_lambda_in_at_least_four_blocks":positive_blocks>=4}
    if all(gates.values()): verdict="ADVANCE_TO_FRESH_CONFIRMATION_ONLY"
    elif primary["bootstrap"]["ci95"][0]>=0.0 or positive_blocks==0 or not station_point or not station_ci or tail_delta>0.005: verdict="REJECT"
    else: verdict="INCONCLUSIVE"
    return verdict,gates

def report_text(metrics: dict, manifest: dict) -> str:
    p=metrics["primary"]; m=p["models"]
    lines=["# Causal exact-minute market prior plus frozen C1 update V1","",f"Verdict: **{metrics['verdict']}**","","Exposed historical development evidence only; informational probabilities, not a trading result.","","## Population and identities","",f"- Exact-minute decisions: {metrics['population']['rows']:,}",f"- Station-dates / stations: {metrics['population']['station_dates']:,} / {len(metrics['population']['stations'])}",f"- Event dates: {metrics['population']['event_date_start']} through {metrics['population']['event_date_end']}",f"- Input SHA-256: `{metrics['population']['source_sha256']}`",f"- Candidate code commit: `{manifest['code_commit']}`","","## Forward test results","","| Model | RPS | Mean entropy | Mean probability on winner | Top-bracket accuracy |","|---|---:|---:|---:|---:|"]
    for label,key in (("Market midpoint","market"),("Frozen C1","c1"),("Market + C1 pool","candidate")):
        x=m[key]; lines.append(f"| {label} | {x['rps']:.6f} | {x['mean_entropy']:.4f} | {x['mean_winning_bracket_probability']:.4f} | {x['top_bracket_accuracy']:.4f} |")
    b=p["bootstrap"]; lines += ["",f"Candidate minus market RPS: **{b['point_difference']:+.6f}**, calendar-date bootstrap 95% interval [{b['ci95'][0]:+.6f}, {b['ci95'][1]:+.6f}].","","### Block weights","","| Block | Test date range | Training dates | Lambda | Test rows | Candidate minus market RPS |","|---:|---|---:|---:|---:|---:|"]
    for x in metrics["outer_blocks"]: lines.append(f"| {x['block']} | {x['test_date_start']}–{x['test_date_end']} | {x['training_unique_dates']} | {x['lambda']:.2f} | {x['test_rows']:,} | {x['candidate_minus_market_rps']:+.6f} |")
    lines += ["","### Station safeguards","","| Station | Candidate minus market RPS | 95% date-bootstrap interval | Station-dates |","|---|---:|---:|---:|"]
    for station,x in b["by_station"].items(): lines.append(f"| {station} | {x['point_difference']:+.6f} | [{x['ci95'][0]:+.6f}, {x['ci95'][1]:+.6f}] | {x['station_dates']} |")
    lines += ["","### Frozen time and winner-type slices","","| Slice | Rows | Station-dates | Candidate minus market RPS |","|---|---:|---:|---:|"]
    for name,x in metrics["by_local_time_band"].items(): lines.append(f"| {name} | {x['rows']:,} | {x['station_dates']:,} | {x['candidate_minus_market_rps']:+.6f} |")
    for name,x in metrics["by_winner_type"].items(): lines.append(f"| {name} winners | {x['rows']:,} | {x['station_dates']:,} | {x['candidate_minus_market_rps']:+.6f} |")
    lines += ["","### Gates",""]
    for name,ok in metrics["gates"].items(): lines.append(f"- {'PASS' if ok else 'FAIL'}: `{name}`")
    lines += ["","## Limitations","","These historical dates have appeared in earlier benchmark and root-cause work, so this is development evidence and cannot confirm or promote a model. The weather PMFs inherit the 30-minute lag assumption; historical LAV first-receipt timing is not certified. Midpoint probabilities do not establish executable value, fills, or profit. Row-level predictions and labels are not included.",""]
    return "\n".join(lines)

def run(root: Path, validate_only: bool=False) -> dict:
    registry,registry_sha=validate_registration(root); rows,population=read_rows(root)
    if validate_only: return {"valid":True,"experiment_id":EXPERIMENT_ID,"population":population}
    if git(root,"branch","--show-current")!=registry["branch"]: raise ExperimentError("branch differs from frozen registration")
    base_check=subprocess.run(["git","merge-base","--is-ancestor",registry["base_commit"],"HEAD"],cwd=root)
    if base_check.returncode: raise ExperimentError("registered base commit is not an ancestor of HEAD")
    if git(root,"status","--porcelain"): raise ExperimentError("worktree must be clean before scoring")
    script_rel="scripts/research/evaluate_causal_market_prior_exact_minute_v1.py"
    code_commit=git(root,"log","-1","--format=%H","--",script_rel)
    warmup,blocks=date_blocks(rows); outputs=[]; block_results=[]
    for index,block in enumerate(blocks,1):
        cutoff=block[0]-timedelta(days=7); training=[r for r in rows if r.event_date<=cutoff]
        lam,training_rps=fit_lambda(training); current=score_block(rows,block,index,lam); outputs.extend(current)
        stats=compare(current); block_results.append({"block":index,"test_date_start":block[0].isoformat(),"test_date_end":block[-1].isoformat(),"training_cutoff_inclusive":cutoff.isoformat(),"training_unique_dates":len({r.event_date for r in training}),"training_rows":len(training),"training_rps_at_selected_lambda":training_rps,"lambda":lam,"test_rows":len(current),"test_station_dates":stats["station_dates"],"market_rps":stats["market_rps"],"c1_rps":stats["c1_rps"],"candidate_rps":stats["candidate_rps"],"candidate_minus_market_rps":stats["candidate_minus_market_rps"]})
    primary={"models":{name:summarize(outputs,name) for name in ("market","c1","candidate")},"bootstrap":paired_date_bootstrap(outputs)}
    by_type={name:compare([x for x in outputs if x.row.winner_type==name]) for name in ("interior","tail")}
    tail_delta=by_type["tail"]["candidate_minus_market_rps"]
    positive=sum(x["lambda"]>1e-12 for x in block_results); verdict,gates=decision(primary,tail_delta,positive)
    bands=sorted({x.row.local_time_band for x in outputs})
    metrics={"schema_version":1,"experiment_id":EXPERIMENT_ID,"exposure":"EXPOSED_DEVELOPMENT_ONLY","verdict":verdict,"population":population,"outer_split":{"warmup_dates":len(warmup),"warmup_start":warmup[0].isoformat(),"warmup_end":warmup[-1].isoformat(),"test_dates":sum(len(b) for b in blocks),"label_age_buffer_days":7,"test_block_count":len(blocks)},"primary":primary,"by_local_time_band":{name:compare([x for x in outputs if x.row.local_time_band==name]) for name in bands},"by_winner_type":by_type,"reliability":{name:reliability(outputs,name) for name in ("market","c1","candidate")},"outer_blocks":block_results,"positive_lambda_blocks":positive,"gates":gates}
    result_dir=root/"reports"/"research"/EXPERIMENT_ID; result_dir.mkdir(parents=True,exist_ok=True)
    metrics_bytes=canonical(metrics); (result_dir/"metrics.json").write_bytes(metrics_bytes)
    code_bytes=(root/script_rel).read_bytes()
    manifest={"experiment_id":EXPERIMENT_ID,"code_commit":code_commit,"scorer_sha256":sha(code_bytes),"registry_canonical_sha256":registry_sha,"config_sha256":CONFIG_SHA256,"source_commit":SOURCE_COMMIT,"source_artifact_path":SOURCE_PATH,"source_artifact_sha256":SOURCE_SHA256,"metrics_path":f"reports/research/{EXPERIMENT_ID}/metrics.json","metrics_sha256":sha(metrics_bytes),"row_level_predictions_committed":False}
    report=report_text(metrics,manifest).encode(); (result_dir/"REPORT.md").write_bytes(report)
    manifest.update({"report_path":f"reports/research/{EXPERIMENT_ID}/REPORT.md","report_sha256":sha(report)})
    (result_dir/"manifest.json").write_bytes(canonical(manifest))
    return {"verdict":verdict,"metrics_path":str(result_dir/"metrics.json"),"manifest_path":str(result_dir/"manifest.json"),"primary":primary,"gates":gates}

def main() -> int:
    parser=argparse.ArgumentParser(description=__doc__); parser.add_argument("--repo-root",type=Path,default=Path.cwd()); parser.add_argument("--validate-only",action="store_true",help="check identities and coverage without computing a score")
    args=parser.parse_args()
    try: result=run(args.repo_root.resolve(),args.validate_only)
    except (ExperimentError,OSError,subprocess.CalledProcessError,json.JSONDecodeError) as exc:
        print(json.dumps({"valid":False,"error":str(exc)},sort_keys=True),file=sys.stderr); return 2
    print(json.dumps(result,sort_keys=True,indent=2)); return 0

if __name__=="__main__": raise SystemExit(main())