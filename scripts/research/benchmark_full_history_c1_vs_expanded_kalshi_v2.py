"""Causal expanded-v2 Kalshi benchmark for the adopted full-history C1 baseline."""

from __future__ import annotations

import argparse
import gzip
import hashlib
import importlib.util
import json
import math
from collections import defaultdict
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd


AUDIT_ID = "full_history_c1_vs_expanded_kalshi_v2"
SEED = 20260911
BOOTSTRAPS = 20_000
AGE_GATES = (0, 5, 10, 15, 30, 60)
PRIMARY_AGE = 15
STATIONS = ("KATL", "KAUS", "KBOS", "KDEN", "KLAX", "KMSY", "KPHX", "KSEA")
SERIES = {
    "KATL": "KXHIGHTATL", "KAUS": "KXHIGHAUS", "KBOS": "KXHIGHTBOS",
    "KDEN": "KXHIGHDEN", "KLAX": "KXHIGHLAX", "KMSY": "KXHIGHTNOLA",
    "KPHX": "KXHIGHTPHX", "KSEA": "KXHIGHTSEA",
}
EXPECTED = {
    "weather": "3d067a6cea0da81163cf436423f52835c953de3b406254fd9c824c31fd91d489",
    "normalized_manifest": "e144eb7860e47fb4ab2fa05d7d3612953b28706b315634fcfca92d9c1d00ad5a",
    "source_manifest": "64e46f214736d1eb4ec9a3d92f27104d1ed71ef0040486fa481dc3e6663efffe",
    "final_audit": "03425e7287b8ac1fcefc799ea2c4036a68e52f3b0b91d42b1b8d5fa7b9bb2144",
    "decision_detail": "b3f14acf5b0b244373c77b3d40d2a629b6ad2b9a94280b89ffdfa7d44c6e4aab",
}


class BenchmarkError(RuntimeError):
    pass


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def require_hash(path: Path, expected: str) -> str:
    actual = sha256(path)
    if actual != expected:
        raise BenchmarkError(f"hash mismatch {path}: {actual} != {expected}")
    return actual


def load_mapper(repo: Path):
    path = repo / "scripts/research/kalshi_integer_bracket_mapping.py"
    spec = importlib.util.spec_from_file_location("kalshi_integer_bracket_mapping", path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader
    spec.loader.exec_module(module)
    return module, path


def validate_contracts(frame: pd.DataFrame) -> list[dict[str, Any]]:
    defs = frame[["bracket_ticker", "strike_type", "floor_strike", "cap_strike"]].drop_duplicates()
    if len(defs) != 6:
        raise BenchmarkError(f"expected six contract definitions, got {len(defs)}")
    out = []
    for row in defs.itertuples(index=False):
        kind = row.strike_type
        floor = None if pd.isna(row.floor_strike) else int(row.floor_strike)
        cap = None if pd.isna(row.cap_strike) else int(row.cap_strike)
        out.append({"ticker": row.bracket_ticker, "kind": kind, "floor": floor, "cap": cap})
    less = [x for x in out if x["kind"] == "less" and x["floor"] is None and x["cap"] is not None]
    between = sorted(
        [x for x in out if x["kind"] == "between" and x["floor"] is not None and x["cap"] is not None],
        key=lambda x: x["floor"],
    )
    greater = [x for x in out if x["kind"] == "greater" and x["floor"] is not None and x["cap"] is None]
    if len(less) != 1 or len(between) != 4 or len(greater) != 1:
        raise BenchmarkError("ladder must be one less, four between, one greater")
    if any(x["cap"] - x["floor"] != 1 for x in between):
        raise BenchmarkError("interior bracket is not a two-integer interval")
    if less[0]["cap"] != between[0]["floor"]:
        raise BenchmarkError("lower tail does not meet first interior")
    if any(a["cap"] + 1 != b["floor"] for a, b in zip(between, between[1:])):
        raise BenchmarkError("interior ladder gap/overlap")
    if greater[0]["floor"] != between[-1]["cap"]:
        raise BenchmarkError("upper tail does not meet last interior")
    return less + between + greater


def contains(contract: dict[str, Any], value: int) -> bool:
    if contract["kind"] == "less":
        return value < contract["cap"]
    if contract["kind"] == "between":
        return contract["floor"] <= value <= contract["cap"]
    return value > contract["floor"]


def rps(p: np.ndarray, winner: int) -> float:
    obs = np.zeros(6)
    obs[winner] = 1.0
    return float(np.mean((np.cumsum(p)[:-1] - np.cumsum(obs)[:-1]) ** 2))


def metrics(p: np.ndarray, winner: int) -> dict[str, float]:
    obs = np.zeros(6)
    obs[winner] = 1.0
    return {
        "rps": rps(p, winner),
        "brier": float(np.mean((p - obs) ** 2)),
        "log_loss": float(-math.log(max(1e-15, min(1.0, p[winner])))),
        "winning_probability": float(p[winner]),
    }


def weighted_mean(rows: pd.DataFrame, column: str) -> float:
    by_sd = rows.groupby(["station", "event_local_date"], sort=True)[column].mean().reset_index()
    return float(by_sd.groupby("station", sort=True)[column].mean().mean())


def bootstrap_diff(rows: pd.DataFrame) -> dict[str, float]:
    sd = rows.groupby(["station", "event_local_date"], sort=True)["c1_minus_market_rps"].mean().reset_index()
    arrays = [sd.loc[sd.station == s, "c1_minus_market_rps"].to_numpy() for s in STATIONS]
    if any(len(a) == 0 for a in arrays):
        raise BenchmarkError("bootstrap missing station")
    rng = np.random.default_rng(SEED)
    draws = np.empty(BOOTSTRAPS)
    for i in range(BOOTSTRAPS):
        draws[i] = np.mean([np.mean(a[rng.integers(0, len(a), len(a))]) for a in arrays])
    return {
        "estimate": weighted_mean(rows, "c1_minus_market_rps"),
        "ci95_low": float(np.quantile(draws, 0.025)),
        "ci95_high": float(np.quantile(draws, 0.975)),
        "replicates": BOOTSTRAPS,
        "seed": SEED,
    }


def calibration(rows: pd.DataFrame, prefix: str) -> list[dict[str, Any]]:
    counts = rows.groupby(["station", "event_local_date"]).size().to_dict()
    station_dates = rows[["station", "event_local_date"]].drop_duplicates().groupby("station").size().to_dict()
    bins: dict[int, list[tuple[float, float, float]]] = defaultdict(list)
    for row in rows.itertuples(index=False):
        vector = getattr(row, f"{prefix}_probabilities")
        winner = int(row.winner_index)
        weight = 1.0 / (len(STATIONS) * station_dates[row.station] * counts[(row.station, row.event_local_date)])
        for index, probability in enumerate(vector):
            bins[min(9, int(probability * 10))].append((probability, float(index == winner), weight))
    return [{
        "bin_low": b / 10, "bin_high": (b + 1) / 10,
        "contract_predictions": len(values),
        "weight": float(sum(x[2] for x in values)),
        "mean_probability": float(np.average([x[0] for x in values], weights=[x[2] for x in values])),
        "observed_frequency": float(np.average([x[1] for x in values], weights=[x[2] for x in values])),
    } for b, values in sorted(bins.items())]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--repo", default=".")
    ap.add_argument("--main-root", required=True)
    ap.add_argument("--full-history-root", required=True)
    args = ap.parse_args()
    repo = Path(args.repo).resolve()
    main = Path(args.main_root).resolve()
    full = Path(args.full_history_root).resolve()
    report = repo / "reports/research" / AUDIT_ID
    report.mkdir(parents=True, exist_ok=True)

    weather_path = full / "reports/research/full_history_c1_baseline_v1/scored/predictions.csv.gz"
    weather_manifest = full / "reports/research/full_history_c1_baseline_v1/scored/manifest.json"
    norm_manifest_path = repo / "reports/research/kalshi_calendar_coverage_expansion_v2/NORMALIZED_DATASET_MANIFEST.json"
    final_audit_path = repo / "reports/research/kalshi_calendar_coverage_expansion_v2/FINAL_INDEPENDENT_AUDIT.json"
    source_manifest_path = main / "data/external/kalshi_weather_calendar_expanded_v1/EXPANDED_SOURCE_MANIFEST.json"
    require_hash(weather_path, EXPECTED["weather"])
    require_hash(norm_manifest_path, EXPECTED["normalized_manifest"])
    require_hash(source_manifest_path, EXPECTED["source_manifest"])
    require_hash(final_audit_path, EXPECTED["final_audit"])
    norm_manifest = json.loads(norm_manifest_path.read_text())
    detail_info = norm_manifest["decision_bucket_match_detail"]
    detail_path = Path(detail_info["path"])
    require_hash(detail_path, EXPECTED["decision_detail"])
    mapper, mapper_path = load_mapper(repo)

    weather = pd.read_csv(weather_path)
    if len(weather) != 42657 or tuple(sorted(weather.station.unique())) != STATIONS:
        raise BenchmarkError("unexpected frozen weather population")
    weather["decision_ts"] = pd.to_datetime(weather["decision_time_utc"], utc=True)
    weather["key"] = list(zip(weather.station, weather.event_local_date, weather.local_time))

    detail = pd.read_parquet(detail_path)
    detail = detail[detail.station.isin(STATIONS)]
    dkey = list(zip(detail.station, detail.event_date, detail.local_time))
    detail = detail.assign(key=dkey)
    # The all-day diagnostic grid can repeat nonexistent DST spring-forward
    # wall-clock labels. C1 decisions are 05:00+; restrict to the frozen C1
    # key universe before asserting uniqueness.
    detail = detail[detail.key.isin(set(weather.key))].set_index("key", verify_integrity=True)
    if not set(weather.key).issubset(set(detail.index)):
        raise BenchmarkError("weather keys missing from decision detail")

    manifest_parts = {x["series_ticker"]: x for x in norm_manifest["normalized_partitions"]}
    station_hashes = {}
    selected_rows: list[dict[str, Any]] = []

    # PASS 1: quotes/contract definitions only. No settlement columns are read here.
    for station in STATIONS:
        part = manifest_parts[SERIES[station]]
        path = Path(part["normalized_path"])
        require_hash(path, part["normalized_sha256"])
        station_hashes[station] = part["normalized_sha256"]
        w = weather[weather.station == station].copy()
        dates = set(w.event_local_date)
        q = pd.read_parquet(path, columns=[
            "event_date", "event_ticker", "bracket_ticker", "strike_type",
            "floor_strike", "cap_strike", "candle_ts_utc", "yes_bid_close", "yes_ask_close",
        ])
        q = q[q.event_date.isin(dates)].copy()
        q["ts"] = pd.to_datetime(q.candle_ts_utc, utc=True)
        q = q[q.yes_bid_close.notna() & q.yes_ask_close.notna()]
        by_date = {}
        for d, event in q.groupby("event_date", sort=False):
            contracts = validate_contracts(event)
            quote_lists = {}
            for c in contracts:
                cg = event[event.bracket_ticker == c["ticker"]].sort_values("ts").reset_index(drop=True)
                quote_lists[c["ticker"]] = (cg, cg["ts"].astype("int64").to_numpy())
            by_date[d] = (contracts, quote_lists)
        for wr in w.itertuples(index=False):
            event_cache = by_date.get(wr.event_local_date)
            if event_cache is None:
                continue
            contracts, quote_lists = event_cache
            chosen = []
            ok = True
            decision_ns = int(wr.decision_ts.value)
            for c in contracts:
                cg, times = quote_lists[c["ticker"]]
                index = int(np.searchsorted(times, decision_ns, side="right")) - 1
                if index < 0:
                    ok = False
                    break
                chosen.append(cg.iloc[index])
            if not ok:
                continue
            ages = [(wr.decision_ts - x.ts).total_seconds() / 60.0 for x in chosen]
            if min(ages) < -1e-9:
                raise BenchmarkError("future quote selected")
            max_age = max(ages)
            det = detail.loc[[(station, wr.event_local_date, wr.local_time)]].iloc[0]
            if not int(det.causal_6c_any_age):
                raise BenchmarkError("independent causal selection disagrees with detail")
            if abs(float(det.causal_max_quote_age_min) - max_age) > 1e-8:
                raise BenchmarkError("causal max quote age disagrees with detail")
            mids = np.array([(float(x.yes_bid_close) + float(x.yes_ask_close)) / 2.0 for x in chosen])
            if np.any(~np.isfinite(mids)) or np.any((mids < 0) | (mids > 1)) or mids.sum() <= 0:
                raise BenchmarkError("invalid midpoint vector")
            market = mids / mids.sum()
            c1 = np.asarray(mapper.bracket_probabilities(float(wr.full_location_f), float(wr.full_scale_f), contracts))
            selected_rows.append({
                "station": station, "event_local_date": wr.event_local_date,
                "decision_time_utc": wr.decision_time_utc, "local_time": wr.local_time,
                "fold_id": int(wr.fold_id), "max_quote_age_min": max_age,
                "market_midpoint_sum": float(mids.sum()),
                "contracts": contracts, "market": market, "c1": c1,
                "selected_quote_epochs": [int(x.ts.timestamp()) for x in chosen],
            })

    # Freeze eligibility before PASS 2 reads any settlement fields.
    selected_rows = [x for x in selected_rows if x["max_quote_age_min"] <= 60 + 1e-9]
    frozen_quote_keys = {
        (x["station"], x["event_local_date"], x["decision_time_utc"]): x for x in selected_rows
    }
    if len(frozen_quote_keys) != len(selected_rows):
        raise BenchmarkError("duplicate selected decision key")

    # PASS 2: expanded-v2 settlement only, after quote inclusion is immutable in memory.
    settlements: dict[tuple[str, str], tuple[int, float]] = {}
    for station in STATIONS:
        needed_dates = {d for s, d, _ in frozen_quote_keys if s == station}
        if not needed_dates:
            continue
        path = Path(manifest_parts[SERIES[station]]["normalized_path"])
        out = pd.read_parquet(path, columns=[
            "event_date", "bracket_ticker", "actual_temp", "result",
        ])
        out = out[out.event_date.isin(needed_dates)]
        for date, g in out.groupby("event_date", sort=False):
            row = next(x for x in selected_rows if x["station"] == station and x["event_local_date"] == date)
            contracts = row["contracts"]
            actuals = sorted({float(x) for x in g.actual_temp.dropna().unique() if math.isfinite(float(x))})
            if len(actuals) != 1 or actuals[0] != round(actuals[0]):
                raise BenchmarkError(f"invalid expanded settlement actual {station}/{date}: {actuals}")
            actual = actuals[0]
            yes = []
            for i, c in enumerate(contracts):
                vals = set(g.loc[g.bracket_ticker == c["ticker"], "result"].dropna().astype(str).str.lower())
                if vals == {"yes"}:
                    yes.append(i)
                elif vals != {"no"}:
                    raise BenchmarkError(f"ambiguous result {station}/{date}/{c['ticker']}: {vals}")
            mapped = [i for i, c in enumerate(contracts) if contains(c, int(actual))]
            if len(yes) != 1 or mapped != yes:
                raise BenchmarkError(f"settlement/ladder mismatch {station}/{date}: yes={yes} mapped={mapped}")
            settlements[(station, date)] = (yes[0], actual)

    scored = []
    for x in selected_rows:
        outcome = settlements.get((x["station"], x["event_local_date"]))
        if outcome is None:
            continue
        winner, actual = outcome
        cm = metrics(x["c1"], winner)
        mm = metrics(x["market"], winner)
        scored.append({
            "station": x["station"], "event_local_date": x["event_local_date"],
            "decision_time_utc": x["decision_time_utc"], "local_time": x["local_time"],
            "fold_id": x["fold_id"], "max_quote_age_min": x["max_quote_age_min"],
            "market_midpoint_sum": x["market_midpoint_sum"], "winner_index": winner,
            "actual_temp": actual, "selected_quote_epochs": "|".join(map(str, x["selected_quote_epochs"])),
            "c1_probabilities": x["c1"], "market_probabilities": x["market"],
            **{f"c1_{k}": v for k, v in cm.items()},
            **{f"market_{k}": v for k, v in mm.items()},
            "c1_minus_market_rps": cm["rps"] - mm["rps"],
        })
    scores = pd.DataFrame(scored)
    if scores.empty:
        raise BenchmarkError("no scored rows")

    modes = {}
    for age in AGE_GATES:
        rows = scores[scores.max_quote_age_min <= age + 1e-9].copy()
        mode = {
            "eligible_decisions": int(len(rows)),
            "station_dates": int(rows[["station", "event_local_date"]].drop_duplicates().shape[0]),
            "stations": sorted(rows.station.unique().tolist()),
            "c1": {m: weighted_mean(rows, f"c1_{m}") for m in ("rps", "brier", "log_loss", "winning_probability")},
            "market": {m: weighted_mean(rows, f"market_{m}") for m in ("rps", "brier", "log_loss", "winning_probability")},
            "paired_c1_minus_market_rps": bootstrap_diff(rows),
            "calibration": {"c1": calibration(rows, "c1"), "market": calibration(rows, "market")},
        }
        modes[str(age)] = mode

    scores_out = report / "paired_scores.csv.gz"
    serial = scores.copy()
    for col in ("c1_probabilities", "market_probabilities"):
        serial[col] = serial[col].map(lambda v: "|".join(format(float(x), ".17g") for x in v))
    serial.sort_values(
        ["station", "event_local_date", "decision_time_utc"]
    ).to_csv(scores_out, index=False, compression={"method": "gzip", "mtime": 0})
    input_manifest = {
        "schema_version": 1, "audit_id": AUDIT_ID,
        "weather_predictions": {"path": str(weather_path), "sha256": sha256(weather_path)},
        "weather_manifest": {"path": str(weather_manifest), "sha256": sha256(weather_manifest)},
        "normalized_manifest": {"path": str(norm_manifest_path), "sha256": sha256(norm_manifest_path)},
        "source_manifest": {"path": str(source_manifest_path), "sha256": sha256(source_manifest_path)},
        "final_independent_audit": {"path": str(final_audit_path), "sha256": sha256(final_audit_path)},
        "decision_detail": {"path": str(detail_path), "sha256": sha256(detail_path)},
        "station_parquet_sha256": station_hashes,
        "bracket_mapper": {"path": str(mapper_path), "sha256": sha256(mapper_path)},
        "market_used_in_weather_fit": False, "b_model_used": False,
    }
    metrics_out = {
        "schema_version": 1, "audit_id": AUDIT_ID, "primary_age_gate_minutes": PRIMARY_AGE,
        "weighting": "mean decisions within station-date, then equal station weights",
        "bootstrap": {"replicates": BOOTSTRAPS, "seed": SEED, "unit": "station-date stratified by station"},
        "modes": modes,
    }
    coverage = {
        "weather_decisions": int(len(weather)),
        "causal_within_60m_reselected": int(sum(1 for x in frozen_quote_keys.values())),
        "scored_within_60m": int(len(scores)),
        "weather_date_min": str(weather.event_local_date.min()),
        "weather_date_max": str(weather.event_local_date.max()),
        "age_gate_decisions": {str(a): int((scores.max_quote_age_min <= a + 1e-9).sum()) for a in AGE_GATES},
        "quote_policy": "latest two-sided close <= exact decision independently per contract; no future/synthetic/interpolated quotes",
        "settlement_policy": "expanded-v2 only; loaded only after quote eligibility frozen",
    }
    for name, obj in (("INPUT_MANIFEST.json", input_manifest), ("METRICS.json", metrics_out), ("COVERAGE.json", coverage)):
        (report / name).write_text(json.dumps(obj, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    artifact = {
        "paired_scores": {"path": str(scores_out), "bytes": scores_out.stat().st_size, "sha256": sha256(scores_out)},
        "input_manifest_sha256": sha256(report / "INPUT_MANIFEST.json"),
        "metrics_sha256": sha256(report / "METRICS.json"),
        "coverage_sha256": sha256(report / "COVERAGE.json"),
    }
    (report / "ARTIFACT_MANIFEST.json").write_text(json.dumps(artifact, indent=2, sort_keys=True) + "\n")
    primary = modes[str(PRIMARY_AGE)]
    sensitivity_lines = [
        f"| {age} | {modes[str(age)]['eligible_decisions']:,} | "
        f"{modes[str(age)]['c1']['rps']:.10f} | {modes[str(age)]['market']['rps']:.10f} | "
        f"{modes[str(age)]['paired_c1_minus_market_rps']['estimate']:.10f} |"
        for age in AGE_GATES
    ]
    report_md = f"""# Full-history C1 vs expanded Kalshi v2

Status: COMPLETE. Informational probability benchmark; no execution claim.

Primary causal <=15 minute population: {primary['eligible_decisions']:,} decisions,
{primary['station_dates']:,} station-dates, all eight stations.

- C1 RPS: {primary['c1']['rps']:.10f}
- normalized-midpoint market RPS: {primary['market']['rps']:.10f}
- paired C1 - market RPS: {primary['paired_c1_minus_market_rps']['estimate']:.10f}
- 95% station-stratified station-date bootstrap CI:
  [{primary['paired_c1_minus_market_rps']['ci95_low']:.10f},
   {primary['paired_c1_minus_market_rps']['ci95_high']:.10f}]
- C1 / market Brier: {primary['c1']['brier']:.10f} / {primary['market']['brier']:.10f}
- C1 / market log loss: {primary['c1']['log_loss']:.10f} / {primary['market']['log_loss']:.10f}
- C1 / market winning-bracket probability:
  {primary['c1']['winning_probability']:.10f} / {primary['market']['winning_probability']:.10f}

| max quote age (min) | decisions | C1 RPS | market RPS | C1-market RPS |
|---:|---:|---:|---:|---:|
{chr(10).join(sensitivity_lines)}

Quote states are independently reselected from expanded-v2 normalized station
parquets using only two-sided close quotes timestamped at or before the exact
decision. Settlement is loaded only after quote eligibility is fixed. Detailed
equal-station/date-weighted 10-bin calibration tables are in `METRICS.json`.
"""
    (report / "REPORT.md").write_text(report_md, encoding="utf-8")
    print(json.dumps({"primary": primary, "coverage": coverage, "artifact": artifact}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
