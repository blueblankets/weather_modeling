"""No-label prescore A-to-B HRRR selected-cycle proof for experiment #56.

Uses ONLY existing local, SHA-pinned Stage1/C1 corrected panels and prepared
forecast cycle caches. This can establish historical *assumed* cycle identity,
not actual UTC collector receipt timing or exact Kalshi outcome provenance.
"""
from __future__ import annotations

import csv
import gzip
import hashlib
import io
import json
import math
from collections import defaultdict
from datetime import timezone
from pathlib import Path

import materialize_full_history_feature_mechanisms_v1 as original_A
import score_researcher5_hrrr_signed_geometry_v1 as trial

ROOT = trial.ROOT
# Canonical 90+GB local historical Stage1 is shared outside Git worktrees.
# The frozen A materializer already pins this path and its manifest SHA.
STAGE = Path(json.loads((ROOT / "configs/full_history_feature_mechanisms_v1.json").read_text())["stage1_panel_root"])
PROJECT_ROOT = STAGE.parents[2]
REPORT = ROOT / "reports/research/researcher5_hrrr_signed_geometry_v1"
PROOF = REPORT / "lineage/A_B_SELECTED_CYCLES.csv.gz"
MANIFEST = REPORT / "lineage/MANIFEST.json"
FOLDS = ROOT / "reports/research/full_history_c1_baseline_v1/scored/folds.json"
EXPECTED_FOLDS_SHA = "760fb9e8077b61c7f37dad94dcf646a02e0fd734d6329a28b65e8b406544d095"
EXPECTED_STAGE_SHA = "3c9f3d456b4a90efaae1867c2446cd7310f7b8d53c162cdf5c799095885b3325"
FIELDS = ("station", "event_local_date", "decision_time_utc", "hrrr_selected_cycle_utc",
          "a_forecast_selected_cycle_utc", "a_path_peak_lead_minutes", "a_path_end_minus_peak_f",
          "a_path_next3h_change_f", "a_path_next3h_range_f",
          "hrrr_remaining_max_f", "gfs_remaining_max_f", "gefs_mean_max_f", "operator_base_f")


def digest(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def float_equal(a, b, tolerance: float = 1e-7) -> bool:
    if a in ("", None) or b in ("", None):
        return a in ("", None) and b in ("", None)
    return math.isfinite(float(a)) and math.isfinite(float(b)) and abs(float(a)-float(b)) <= tolerance


def read_panel(contract: dict, station: str, wanted: set[tuple]) -> tuple[dict, dict]:
    cfg_path = ROOT / f"reports/research/intraday_settlement_window_alignment_v1/corrected_panels/{station}/PANEL_CONFIG.json"
    if digest(cfg_path) != contract["panel_config_sha256"][station]:
        raise RuntimeError("original corrected panel station config changed")
    conf = json.loads(cfg_path.read_text(encoding="utf-8"))
    manifest_path = ROOT / conf["output"]["manifest_path"]
    meta = json.loads(manifest_path.read_text(encoding="utf-8"))
    panel_path = PROJECT_ROOT / conf["output"]["panel_path"]
    if digest(panel_path) != meta["output"]["sha256"] or panel_path.stat().st_size != meta["output"]["bytes"]:
        raise RuntimeError("original corrected panel source bytes modified")
    rows = {}
    with gzip.open(panel_path, "rt", encoding="utf-8", newline="") as f:
        for r in csv.DictReader(f):
            key = (r["station"], r["event_local_date"], r["decision_time_utc"])
            if key in wanted:
                if key in rows:
                    # Historic corrected panels repeat each decision for
                    # multiple Kalshi threshold rows. Every source field
                    # relevant to the signed geometry MUST agree across them.
                    for field in ("hrrr_selected_cycle_utc", "hrrr_remaining_max_f", "gfs_remaining_max_f",
                                  "gefs_mean_max_f", "consensus_remaining_max_f", "max_temp_so_far_f"):
                        if r[field] != rows[key][field]:
                            raise RuntimeError(f"corrected threshold rows disagree on forecast source: {key} {field}")
                    continue
                rows[key] = r
    return rows, {"corrected_panel_sha256": digest(panel_path), "corrected_panel_manifest_sha256": digest(manifest_path)}


def stage1_wanted(folds: list[dict]) -> tuple[dict, dict]:
    dates = defaultdict(set)
    for f in folds:
        dates[f["station"]].update(f["calibration_dates"])
        dates[f["station"]].update(f["test_dates"])
    wanted = defaultdict(dict)
    for station, target_dates in dates.items():
        for month in sorted({d[:7] for d in target_dates}):
            p = STAGE / f"partitions/station={station}/month={month}/training_view.csv.gz"
            if not p.is_file():
                raise RuntimeError(f"missing original Stage1 station-month {p}")
            with gzip.open(p, "rt", encoding="utf-8", newline="") as f:
                for r in csv.DictReader(f):
                    if r["event_local_date"] not in target_dates:
                        continue
                    key = (r["station"], r["event_local_date"], r["decision_time_utc"])
                    if key in wanted[station]:
                        raise RuntimeError("duplicate Stage1 station-date-decision key")
                    wanted[station][key] = r
    return wanted, dates


def loads_forecast_month(prep: Path, month: str, cache_spec: dict, cache: dict):
    months = (original_A.previous_month(month), month, original_A.next_month(month))
    for old in list(cache):
        if old not in months:
            del cache[old]
    out = {"hrrr": {}, "gfs": {}}
    for m in months:
        p = prep / f"forecast_cycle_month_cache/cycle_{m}.forecast-shard.gz"
        if not p.exists():
            continue
        if m not in cache_spec["shards"] or digest(p) != cache_spec["shards"][m]["sha256"]:
            raise RuntimeError("verified local forecast month-cache bytes changed")
        if m not in cache:
            cache[m] = original_A.load_forecast(p)
        for model in out:
            out[model].update(cache[m][model])
    return out


def write_rows(path: Path, rows: list[dict]):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("wb") as raw:
        with gzip.GzipFile(filename="", fileobj=raw, mode="wb", compresslevel=9, mtime=0) as gz:
            with io.TextIOWrapper(gz, encoding="utf-8", newline="") as text:
                writer = csv.DictWriter(text, fieldnames=FIELDS, lineterminator="\n")
                writer.writeheader()
                writer.writerows(rows)


def prove():
    if MANIFEST.exists():
        raise RuntimeError("immutable prescore A/B lineage already exists; no overwriting")
    if digest(FOLDS) != EXPECTED_FOLDS_SHA:
        raise RuntimeError("original B fold schedule hash mismatched")
    stage_manifest_path = STAGE / "PANEL_MANIFEST.json"
    if digest(stage_manifest_path) != EXPECTED_STAGE_SHA:
        raise RuntimeError("canonical Stage1 manifest changed")
    stage_manifest = json.loads(stage_manifest_path.read_text(encoding="utf-8"))
    cfg = json.loads((ROOT / "configs/full_history_feature_mechanisms_v1.json").read_text())
    a_meta = json.loads(trial.A_MANIFEST.read_text())
    if (digest(ROOT / "configs/full_history_feature_mechanisms_v1.json") != a_meta["config_sha256"]
        or digest(trial.A_CSV) != trial.EXPECTED_A
        or a_meta["materializer_sha256"] != digest(ROOT / "scripts/research/materialize_full_history_feature_mechanisms_v1.py")):
        raise RuntimeError("original A source materializer/config/source bytes drift")
    rules = json.loads((ROOT / cfg["settlement_rules"]).read_text())["rules"]
    folds = json.loads(FOLDS.read_text())
    wanted_by_st, wanted_dates = stage1_wanted(folds)
    if not wanted_by_st or set(wanted_by_st) != set(stage_manifest["stations"]):
        raise RuntimeError("wrong station population for cycle proof")
    all_needed = set().union(*(set(v) for v in wanted_by_st.values()))
    a_values = trial.collect_a(all_needed, a_meta["output"]["fields"])
    output = []
    station_proof = {}
    for st in sorted(wanted_by_st):
        station_wanted = wanted_by_st[st]
        panel, panel_hashes = read_panel(cfg, st, set(station_wanted))
        if set(panel) != set(station_wanted):
            raise RuntimeError(f"corrected panel missing selected original Stage1 decisions at {st}")
        prep = STAGE / "prepared" / st
        canonical_fc = prep / "forecast_records.csv.gz"
        if digest(canonical_fc) != a_meta["station_prepared_source_hashes"][st]["forecast_source_sha256"]:
            raise RuntimeError("station prepared HRRR/GFS raw forecast source changed")
        cache_manifest_path = prep / "forecast_cycle_month_cache/manifest.json"
        if digest(cache_manifest_path) != stage_manifest["merge_provenance"]["prepared_forecast_verification"][st]["cache_manifest_sha256"]:
            raise RuntimeError("forecast-cache metadata not pinned to Stage1")
        cache_spec = json.loads(cache_manifest_path.read_text(encoding="utf-8"))
        if cache_spec["canonical_forecast_sha256"] != digest(canonical_fc):
            raise RuntimeError("forecast-cache source does not match original canonical forecast")
        forecast_cache = {}
        observation_floor_differences = 0
        observation_floor_examples = []
        older_corrected_forecast_value_differences = defaultdict(int)
        for month in sorted({key[1][:7] for key in station_wanted}):
            fc = loads_forecast_month(prep, month, cache_spec, forecast_cache)
            keys = sorted(k for k in station_wanted if k[1][:7] == month)
            for key in keys:
                row = station_wanted[key]
                original = panel[key]
                decision = original_A.dt(key[2])
                hrrr = original_A.select_cycle(fc["hrrr"], decision, cfg["forecast_max_staleness_hours"]["hrrr"])
                selected = hrrr["cycle"].strftime("%Y-%m-%dT%H:%M:%SZ") if hrrr is not None else ""
                panel_selected = original["hrrr_selected_cycle_utc"]
                if selected != panel_selected:
                    raise RuntimeError(f"A vs B selected HRRR cycle mismatch at {key}: A={selected}, B={panel_selected}")
                A, _, _, _ = original_A.features_for(key, fc, {}, rules, cfg, None)
                recorded = a_values[key]
                for i, f in enumerate(cfg["mechanisms"]["A"]):
                    v = A[f]
                    if v is None and math.isfinite(recorded[i]):
                        raise RuntimeError(f"A sidecar fabricated available path feature at {key} {f}")
                    if v is not None and (not math.isfinite(recorded[i]) or abs(float(v) - recorded[i]) > 1e-6):
                        raise RuntimeError(f"A sidecar forecast path values do not match issued forecast at {key} {f}")
                if math.isfinite(recorded[1]) and recorded[1] > 1e-7:
                    raise RuntimeError("A end-minus-peak signed cooling direction invalid")
                if math.isfinite(recorded[3]) and recorded[3] < -1e-7:
                    raise RuntimeError("A future path temperature range cannot be negative")
                # The original accepted corrected panel can retain an older
                # value of a forecast maximum even with the same selected
                # cycle, because frozen Stage1's prepared inputs are a later
                # checksum-pinned historical source revision. #56's B model
                # uses STAGE1, while A uses that same canonical Stage1 cache.
                # Verify THIS actual operative A vs B numeric source tie.
                start, end = original_A.day_bounds(key[1], rules[st]["standard_utc_offset_minutes"])
                future = [v for valid, v in hrrr["series"] if start <= valid < end and valid > decision] if hrrr else []
                selected_remaining_max = max(future) if future else None
                if not float_equal(row["hrrr_remaining_max_f"], selected_remaining_max):
                    raise RuntimeError(f"B HRRR remaining maximum does not match the same pinned A issued cycle: {key}")
                for field in ("hrrr_remaining_max_f", "gfs_remaining_max_f", "gefs_mean_max_f", "consensus_remaining_max_f"):
                    if not float_equal(row[field], original[field]):
                        older_corrected_forecast_value_differences[field] += 1
                # The Stage1 reprocessed observation-QC history can have a
                # different *observed max-so-far* from the older corrected
                # panel, even though issued NWP forecast cycle/values agree.
                # This experiment never takes observed max from the earlier
                # corrected source; it uses frozen Stage1/B floor unchanged.
                if not float_equal(row["max_temp_so_far_f"], original["max_temp_so_far_f"]):
                    observation_floor_differences += 1
                    if len(observation_floor_examples) < 3:
                        observation_floor_examples.append({"key": list(key), "frozen_B_max_so_far_f": row["max_temp_so_far_f"],
                                                           "original_corrected_max_so_far_f": original["max_temp_so_far_f"]})
                base = (max(float(row["consensus_remaining_max_f"]), float(row["max_temp_so_far_f"]))
                        if row["consensus_remaining_max_f"] not in ("", None) and row["max_temp_so_far_f"] not in ("", None)
                        else None)
                output.append(dict(zip(FIELDS, [key[0], key[1], key[2], panel_selected, selected,
                                                    *("" if not math.isfinite(v) else format(v, ".10g") for v in recorded),
                                                    row["hrrr_remaining_max_f"], row["gfs_remaining_max_f"],
                                                    row["gefs_mean_max_f"], format(base,".12g") if base is not None else ""])))
        station_proof[st] = {"key_count": len(station_wanted),
                             "corrected_panel": panel_hashes,
                             "canonical_prepared_forecast_sha256": digest(canonical_fc),
                             "month_cache_manifest_sha256": digest(cache_manifest_path),
                             "A_vs_B_selected_HRRR_cycles_match": True,
                             "A_signed_forecast_path_reconstructed": True,
                             "B_HRRR_future_max_matches_canonical_A_issued_cycle": True,
                             "older_corrected_panel_forecast_field_differences": dict(older_corrected_forecast_value_differences),
                             "observed_max_so_far_difference_from_older_corrected_panel_rows": observation_floor_differences,
                             "observation_QC_difference_examples": observation_floor_examples}
        print(f"CYCLE+SIGNED PATH VERIFIED {st} keys={len(station_wanted)}", flush=True)
    if len(output) != len(all_needed):
        raise RuntimeError("lineage proof did not cover all original cal/test station keys")
    output.sort(key=lambda r: (r["station"], r["event_local_date"], r["decision_time_utc"]))
    write_rows(PROOF, output)
    receipt = {
        "status": "HISTORIC_ASSUMED_CYCLE_AND_SIGNED_PATH_SOURCE_MATCH_NOT_REAL_RECEIPT_CERTIFICATION",
        "experiment_id": trial.EXPERIMENT,
        "labels_or_outcomes_read": False,
        "model_fitting_or_scoring_performed": False,
        "original_stage1_manifest_sha256": digest(stage_manifest_path),
        "original_A_sidecar_sha256": digest(trial.A_CSV),
        "original_B_predictions_sha256": digest(trial.previous.B_PREDICTIONS),
        "original_folds_sha256": digest(FOLDS),
        "A_materializer_sha256": digest(ROOT / "scripts/research/materialize_full_history_feature_mechanisms_v1.py"),
        "cycle_file_sha256": digest(PROOF),
        "cycle_file_bytes": PROOF.stat().st_size,
        "cycle_file_rows": len(output),
        "all_keys_A_and_B_same_HRRR_selected_cycle": True,
        "all_signed_A_values_match_reconstruction": True,
        "all_B_HRRR_remaining_max_match_canonical_A_issued_forecast_cycle": True,
        "GFS_GEFS_offsets_are_used_only_from_the_original_SHA_pinned_B_Stage1": True,
        "older_corrected_panel_model_forecast_values_may_differ_from_revised_Stage1": True,
        "older_corrected_panel_observation_max_may_differ_from_frozen_stage1_B": True,
        "station_source_evidence": station_proof,
        "actual_collector_receipt_timing_certified": False,
        "producer_feature_ready_and_exact_settlement_certified": False,
    }
    MANIFEST.write_bytes((json.dumps(receipt, indent=2, sort_keys=True)+"\n").encode("utf-8"))
    return receipt


if __name__ == "__main__":
    m = prove()
    print(json.dumps({"verdict": m["status"], "keys": m["cycle_file_rows"], "sha256": digest(PROOF)}, indent=2))
