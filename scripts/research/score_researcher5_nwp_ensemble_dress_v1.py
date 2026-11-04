"""One registered, no-fit NWP forecast-geometry mixture vs original frozen B.

This constructs weather survival distributions ONLY from already-issued NWP
forecast values and frozen B location/scale. It reads outcomes solely for the
separate, exposed retrospective evaluation. No source collections, model fits,
market inputs or prospective claims.
"""
from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import json
import math
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np

import score_researcher5_nonlinear_c1b_v1 as frozen

ROOT = Path(__file__).resolve().parents[2]
EXP = "researcher5_nwp_ensemble_dress_v1"
REG = ROOT / "experiments/registry" / f"{EXP}.json"
OUT = ROOT / "reports/research" / EXP / "scored"
SOURCE = ROOT / "reports/research/researcher5_hrrr_signed_geometry_v1/lineage/A_B_SELECTED_CYCLES.csv.gz"
SOURCE_MANIFEST = ROOT / "reports/research/researcher5_hrrr_signed_geometry_v1/lineage/MANIFEST.json"
MODEL_SHA = "1f1cb3b930ff6312bb1ac38926b5b65fd0b7c9def9a52e6d0e9b3c1c7cc7660c"
SOURCE_SHA = "f265ae3c227d9a2cd4e56bbb7c796a13cd83865f2f7ad5c92e7da380825ec420"
SOURCE_MANIFEST_SHA = "5e80fcf58ccbc6c3a749ae05451c73dd4f6625684f092561c29f4b8c30d774bf"
REG_SHA = "d5ecca42d55e7dd0e999b3380e0c2f0769cb87ce1a50d81ce54f3a3275e88f8a"
GRID = np.arange(40., 111.)
HALF = 0.5
MAX_ABS_DEV_F = 20.0
MIN_MEMBERS = 2
FORECAST_KEYS = ("hrrr_remaining_max_f", "gfs_remaining_max_f", "gefs_mean_max_f")


def sha(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as s:
        for block in iter(lambda: s.read(1<<20), b""):
            h.update(block)
    return h.hexdigest()


def baseline_survival(location: float, scale: float) -> np.ndarray:
    return 1 / (1 + np.exp(-np.clip((location - GRID) / scale, -40., 40.)))


def candidate_survival(location: float, scale: float, forecasts: list[float | None]) -> tuple[np.ndarray, int, str, list[float]]:
    """OUTCOME-FREE. Arithmetic mean of component centers is exactly B.

    Freeze: <=1 available forecast, unrealistic >20F member deviation, or
    indistinguishable members returns exact original B probability vector.
    """
    if not math.isfinite(location) or not math.isfinite(scale) or scale <= 0:
        raise RuntimeError("non-finite B model center/scale")
    values = [float(x) for x in forecasts if x is not None and math.isfinite(float(x))]
    b = baseline_survival(location, scale)
    if len(values) < MIN_MEMBERS:
        return b, len(values), "INSUFFICIENT_NWP_MEMBERS_B_FALLBACK", []
    deviations = np.asarray(values, dtype=float) - float(np.mean(values))
    if np.max(np.abs(deviations)) > MAX_ABS_DEV_F:
        return b, len(values), "IMPLAUSIBLE_MEMBER_DIVERGENCE_B_FALLBACK", [float(v) for v in deviations]
    if np.all(deviations == 0):
        return b, len(values), "IDENTICAL_NWP_MEMBERS_B_FALLBACK", [float(v) for v in deviations]
    components = location + HALF * deviations
    if abs(float(np.mean(components)) - location) > 1e-10:
        raise RuntimeError("mixture arithmetic component-center mean drift")
    distribution = np.mean(1 / (1 + np.exp(-np.clip((components[:, None] - GRID[None, :]) / scale, -40., 40.))), axis=0)
    if (distribution.shape != GRID.shape or not np.all(np.isfinite(distribution))
        or np.any(distribution < 0) or np.any(distribution > 1)
        or np.any(np.diff(distribution) > 1e-12)):
        raise RuntimeError("NWP dressed probability function is not monotone and valid")
    return distribution, len(values), "ENSEMBLE_GEOMETRY_MIXTURE", [float(v) for v in deviations]


def load_inputs():
    if sha(REG) != REG_SHA:
        raise RuntimeError("precommitted original hypothesis altered")
    registry = json.loads(REG.read_text(encoding="utf-8"))
    if registry["experiment_id"] != EXP or registry["search_limit"] != 1:
        raise RuntimeError("wrong registered experiment or search budget")
    if sha(frozen.B_PREDICTIONS) != MODEL_SHA:
        raise RuntimeError("original frozen B comparator bytes do not match")
    if sha(SOURCE) != SOURCE_SHA or sha(SOURCE_MANIFEST) != SOURCE_MANIFEST_SHA:
        raise RuntimeError("pinned no-label Stage1 NWP forecast source proof changed")
    meta = json.loads(SOURCE_MANIFEST.read_text(encoding="utf-8"))
    if (meta.get("status") != "HISTORIC_ASSUMED_CYCLE_AND_SIGNED_PATH_SOURCE_MATCH_NOT_REAL_RECEIPT_CERTIFICATION"
        or meta.get("cycle_file_sha256") != SOURCE_SHA or meta.get("cycle_file_rows") != 62472
        or meta.get("labels_or_outcomes_read") is not False
        or meta.get("all_keys_A_and_B_same_HRRR_selected_cycle") is not True
        or meta.get("all_B_HRRR_remaining_max_match_canonical_A_issued_forecast_cycle") is not True
        or meta.get("actual_collector_receipt_timing_certified") is not False):
        raise RuntimeError("historical source-only cycle proof contract changed")
    return meta


def source_forecasts(needed: set[tuple]) -> dict[tuple, list[float | None]]:
    found: dict[tuple, list[float | None]] = {}
    with gzip.open(SOURCE, "rt", encoding="utf-8", newline="") as stream:
        reader = csv.DictReader(stream)
        if not set(FORECAST_KEYS).issubset(reader.fieldnames or []):
            raise RuntimeError("source proof NWP forecast schema drift")
        for x in reader:
            key = (x["station"], x["event_local_date"], x["decision_time_utc"])
            if key not in needed:
                continue
            if key in found:
                raise RuntimeError("duplicate historical forecast source key")
            floats = []
            for name in FORECAST_KEYS:
                if x[name] == "":
                    floats.append(None)
                else:
                    number = float(x[name])
                    if not math.isfinite(number):
                        raise RuntimeError("invalid NWP forecast source number")
                    floats.append(number)
            found[key] = floats
    if set(found) != needed:
        raise RuntimeError(f"source NWP forecast proof missing {len(needed-set(found))} original B keys")
    return found


def row_crps(survival: np.ndarray, truth: float) -> float:
    return float(np.sum((survival - (truth >= GRID).astype(float))**2))


def run(preflight: bool = False):
    if not preflight and (OUT / "manifest.json").exists():
        raise RuntimeError("registered one-score development artifact already exists; do not rescore")
    source_meta = load_inputs()
    originals = frozen.read_original()
    if len(originals) != 42657:
        raise RuntimeError("original accepted B scored population not 42657")
    needed = {(k[0],k[2],k[3]) for k in originals}
    if len(needed) != len(originals):
        raise RuntimeError("original B station-date-decision shared by multiple folds")
    forecasts = source_forecasts(needed)
    proof = {"input_legacy_original_B_SHA256": sha(frozen.B_PREDICTIONS),
             "source_provenance_SHA256": sha(SOURCE),
             "source_proof_manifest_SHA256": sha(SOURCE_MANIFEST),
             "original_B_test_rows": len(originals), "exact_forecast_proof_joins": len(forecasts),
             "source_receipt_availability_certified": False,
             "source_issued_forecast_cycle_consistency": source_meta["all_keys_A_and_B_same_HRRR_selected_cycle"],
             "model_fitting_performed": False}
    if preflight:
        return {"status": "NO_FIT_SOURCE_KEY_PREFLIGHT_PASS", **proof}
    rows = []
    fold_delta = defaultdict(list)
    status = Counter()
    original_diffs = []
    for key, ref in sorted(originals.items()):
        st, fid, day, decision = key
        forecast = forecasts[(st, day, decision)]
        loc, scale, label = float(ref["candidate_location_f"]), float(ref["candidate_scale_f"]), float(ref["label_max_temp_f"])
        b = baseline_survival(loc, scale)
        original_score = row_crps(b, label)
        error = abs(original_score - float(ref["candidate_crps_degf"]))
        original_diffs.append(error)
        if error > 1e-7:
            raise RuntimeError(f"frozen B CRPS failed before mixture evaluation: {key} {error}")
        candidate, count, reason, deviation = candidate_survival(loc, scale, forecast)
        if reason != "ENSEMBLE_GEOMETRY_MIXTURE" and not np.array_equal(candidate, b):
            raise RuntimeError("NWP member-missing/quality source did not exactly fall back to B")
        status[reason] += 1
        diff = row_crps(candidate, label) - original_score
        fold_delta[(st,fid)].append(diff)
        rows.append({"station":st, "fold_id":fid, "event_local_date":day,
                     "decision_time_utc":decision,"local_time":ref["local_time"],
                     "label_max_temp_f":label,"available_member_count":count,
                     "candidate_mode":reason,"member_deviation_span_f":(max(deviation)-min(deviation)) if deviation else 0.,
                     "b_location_f":loc,"candidate_location_f":loc,
                     "b_scale_f":scale,"candidate_scale_f":scale,
                     "b_crps_f":original_score,"candidate_crps_f":row_crps(candidate,label),
                     "delta_crps_f":diff,
                     "b_absolute_error_f":abs(loc-label),"candidate_absolute_error_f":abs(loc-label),
                     "candidate_survival_40_to_110_f":"|".join(f"{float(v):.9f}" for v in candidate)})
    if len(rows) != 42657 or len(fold_delta) != 28:
        raise RuntimeError("not all 28 original B folds or decisions were scored")
    fold_reports=[]
    for (st,fid), diffs in sorted(fold_delta.items()):
        sample=[r for r in rows if r["station"]==st and r["fold_id"]==fid]
        fold_reports.append({"station":st,"fold_id":fid,"decisions":len(sample),
                             "delta_crps_f":frozen.mean_station_date(sample,"delta_crps_f"),
                             "mode_counts":dict(Counter(r["candidate_mode"] for r in sample))})
        print(f"SCORE {st} fold={fid} n={len(sample)} delta={fold_reports[-1]['delta_crps_f']:+.6f}F",flush=True)
    result=frozen.summarize(rows,fold_reports)
    result.update({"experiment_id":EXP,"status":"EXPOSED_RETROSPECTIVE_DEVELOPMENT_ONLY",
                   "model_family":"NO_FIT_NWP_WITHIN_ROW_EQ_WEIGHT_SHRUNK_LOGISTIC_MIXTURE",
                   "original_B_max_CRPS_reconstruction_error_f":max(original_diffs),
                   "candidate_mode_counts":dict(status),
                   "no_candidate_fit_or_calibration":True,
                   "fresh_confirmation_dates":0,
                   "market_or_exact_settlement_certified":False,
                   "advancement_only_numeric_no_promotion":result["verdict"]=="ADVANCE_FRESH_CONFIRMATION_ONLY",
                   "adverse_folds":[x for x in fold_reports if x["delta_crps_f"]>1e-9]})
    for band,lo,hi in (("early_05_09",5,10),("mid_10_13",10,14),("late_14_19",14,20)):
        sub=[r for r in rows if lo<=int(r["local_time"][:2])<hi]
        result.setdefault("time_bands",{})[band]={"decisions":len(sub),
            "delta_CRPS_f":frozen.mean_station_date(sub,"delta_crps_f"),
            "candidate_mixture_fraction":sum(r["candidate_mode"]=="ENSEMBLE_GEOMETRY_MIXTURE" for r in sub)/len(sub)}
    for st in sorted(result["stations"]):
        sub=[r for r in rows if r["station"]==st]
        result["stations"][st]["station_dates"]=len({r["event_local_date"] for r in sub})
        result["stations"][st]["candidate_mixture_fraction"]=sum(r["candidate_mode"]=="ENSEMBLE_GEOMETRY_MIXTURE" for r in sub)/len(sub)
    for thr in (65,75,85,95):
        target=np.asarray([float(float(r["label_max_temp_f"])>=thr) for r in rows])
        b=np.asarray([1/(1+np.exp(-np.clip((float(r["b_location_f"])-thr)/float(r["b_scale_f"]),-40.,40.))) for r in rows])
        c=np.asarray([float(r["candidate_survival_40_to_110_f"].split("|")[thr-40]) for r in rows])
        result.setdefault("threshold_brier_diagnostics",{})[str(thr)]={
            "b_brier":float(np.mean((b-target)**2)),"candidate_brier":float(np.mean((c-target)**2)),
            "b_mean_forecast":float(np.mean(b)),"candidate_mean_forecast":float(np.mean(c)),
            "observed_fraction":float(np.mean(target))}
    OUT.mkdir(parents=True,exist_ok=True)
    scored_rows=OUT/"scored_rows.csv.gz"
    frozen.write_gzip(scored_rows,rows)
    metrics=OUT/"metrics.json"
    metrics.write_bytes((json.dumps(result,indent=2,sort_keys=True)+"\n").encode("utf-8"))
    manifest={"status":"EXPOSED_DEVELOPMENT_NO_PRODUCTION_PROMOTION","experiment_id":EXP,
              "verdict":result["verdict"],"preregistration_sha256":sha(REG),
              "scorer_sha256":sha(Path(__file__)),"original_B_sha256":MODEL_SHA,
              "source_receipts":proof,"scored_rows_sha256":sha(scored_rows),
              "scored_rows_count":len(rows),"metrics_sha256":sha(metrics),
              "weather_outcomes_for_model_fitting":False,"uses_market_data":False,
              "fresh_independent_confirmation":False}
    (OUT/"manifest.json").write_bytes((json.dumps(manifest,indent=2,sort_keys=True)+"\n").encode("utf-8"))
    print(json.dumps({"verdict":result["verdict"],"B_crps":result["equal_station_date_b_crps_f"],
      "candidate_crps":result["equal_station_date_candidate_crps_f"],
      "delta_crps":result["equal_station_date_candidate_minus_b_crps_f"],
      "bootstrap_95":result["station_date_bootstrap_95pct_ci"],
      "stations_improve":result["station_point_improvement_count"],
      "tails_pass":result["tail_safety_pass"],"mode_counts":dict(status)},indent=2))
    return result


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    mode=parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--preflight-only",action="store_true")
    mode.add_argument("--score",action="store_true")
    args=parser.parse_args()
    result=run(preflight=args.preflight_only)
    if args.preflight_only:
        print(json.dumps(result,indent=2))
