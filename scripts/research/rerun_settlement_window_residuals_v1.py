"""Versioned local downstream replay; immutable originals are read-only inputs."""

from __future__ import annotations
import argparse
import csv
import gzip
import hashlib
import importlib.util
import json
import sys
from collections import defaultdict
from pathlib import Path
import numpy as np

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT.parent
sys.path.insert(0, str(ROOT))
from scripts import research  # noqa: E402
from scripts.research import train_intraday_probability_model_v5_operator_residual as v5  # noqa: E402

research.__path__.append(str(SOURCE / "scripts/research"))
REPORT = ROOT / "reports/research/intraday_settlement_window_alignment_v1"
INPUTS = {}


def bound(path, expected=None):
    path = path.resolve()
    sha = v5.digest(path)
    if expected:
        assert sha == expected, f"input hash mismatch: {path}"
    INPUTS[str(path)] = {"bytes": path.stat().st_size, "sha256": sha}
    return path


def read(path, expected=None):
    return json.loads(bound(path, expected).read_bytes())


def rows(path, expected=None):
    with gzip.open(bound(path, expected), "rt", newline="") as f:
        return list(csv.DictReader(f))


def save(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(v5.canonical(obj))


def write_rows(path, values):
    import io

    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("wb") as raw, gzip.GzipFile(filename="", fileobj=raw, mode="wb", mtime=0) as gz:
        with io.TextIOWrapper(gz, encoding="utf-8", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=list(values[0]), lineterminator="\n")
            writer.writeheader()
            writer.writerows(values)


def key(row):
    return tuple(row[k] for k in ("station", "event_local_date", "decision_time_utc"))


def cache_record_path(source_module, cache_root, request, request_key, recovery_root=None):
    """Resolve a frozen cache row without modifying the historical cache."""
    historical = source_module.cache_path(cache_root / request["kind"], request_key)
    if historical.exists() or recovery_root is None:
        return historical
    digest = hashlib.sha256(request_key.encode("ascii")).hexdigest()
    recovered = recovery_root / digest[:2] / f"{digest}.json.gz"
    return recovered if recovered.exists() else historical


def require_complete_requests(missing, expected_count):
    if expected_count != 29265:
        raise AssertionError(f"frozen request count changed: {expected_count}")
    if missing:
        raise AssertionError(
            f"complete Innovation V2 rerun requires 29265/29265 records; "
            f"missing {len(missing)}"
        )


def module(name):
    path = bound(SOURCE / "scripts/research" / (name + ".py"))
    spec = importlib.util.spec_from_file_location("settlement_replay_" + name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


def comparison(values, a, b, seed=20260905, count=10000):
    daily = defaultdict(lambda: defaultdict(list))
    for row in values:
        daily[row["station"]][row["event_local_date"]].append(float(row[b]) - float(row[a]))
    diffs = {
        s: [float(np.mean(v)) for _, v in sorted(ds.items())] for s, ds in sorted(daily.items())
    }
    rng = np.random.default_rng(seed)
    samples = [np.asarray(ds) for ds in diffs.values()]
    draws = np.asarray(
        [
            np.mean([np.mean(x[rng.integers(0, len(x), size=len(x))]) for x in samples])
            for _ in range(count)
        ]
    )
    stations = {}
    for s, ds in diffs.items():
        x = np.asarray(ds)
        stations[s] = {
            "dates": len(x),
            "difference": float(x.mean()),
            "ci95": v5.bootstrap(ds, seed, count),
        }
    means = {s: float(np.mean(ds)) for s, ds in diffs.items()}
    return {
        "difference": float(np.mean(list(means.values()))),
        "ci95": np.quantile(draws, [0.025, 0.975]).tolist(),
        "stations": stations,
        "leave_one_station_out": {
            s: float(np.mean([v for k, v in means.items() if k != s])) for s in means
        },
    }


def residual_v1():
    dest = REPORT / "residual_v1"
    assert not (dest / "manifest.json").exists(), "completed replay already exists"
    parent = read(REPORT / "model_configs/location.json")
    original = read(
        SOURCE / "configs/intraday_probability_current_run_residual_augmentation_v1.json"
    )
    old = module("train_intraday_probability_current_run_residual_augmentation_v1")
    old_parent = old.verify_parent(original)
    for field in (
        "location_residual_model",
        "uncertainty",
        "walk_forward",
        "evaluation",
        "threshold_grid",
    ):
        assert parent[field] == old_parent[field], field
    package_path = SOURCE / original["training_view_package_index_path"]
    innovation = read(SOURCE / "configs/intraday_probability_residual_innovation_v2.json")
    package = read(package_path, innovation["historical_residual_training_package"]["sha256"])
    bound(Path(old.view_builder.__file__))
    folds = read(
        REPORT / "v5_location/folds.json",
        read(REPORT / "model_configs/width.json")["parent_v5"]["folds_sha256"],
    )
    c0_preds = {key(r): r for r in rows(REPORT / "v5_location/predictions.csv.gz")}
    old_preds = rows(
        SOURCE
        / "reports/research/intraday_probability_current_run_residual_augmentation_v1/model_outputs/paired_predictions.csv.gz",
        innovation["second_stage_training_predictions"]["sha256"],
    )
    grid, scale_grid = v5.thresholds(parent), v5.scales(parent)
    results, new_folds = [], []
    for station in sorted(parent["stations"]):
        pc = parent["stations"][station]
        corrected = rows(ROOT / pc["path"], pc["sha256"])
        entry = package["stations"][station]
        original_rows = rows(SOURCE / entry["view_path"], entry["view_sha256"])
        assert [key(r) for r in corrected] == [key(r) for r in original_rows]
        data = v5.load_station_rows(parent, station)
        for row, new, prior in zip(data, corrected, original_rows):
            raw = {**prior, **new}
            c0, c1 = old.paired_features(raw, pc["timezone"])
            assert np.allclose(c0, row["features"], equal_nan=True)
            row.update(c0_features=c0, c1_features=c1, raw=raw)
        for fold in [f for f in folds if f["station"] == station]:
            parts = old.build_fold_rows(data, fold, pc["timezone"])
            train, cal, test = [
                old.arrays(parts[k], "c1") for k in ("training", "calibration", "test")
            ]
            model, scale, cal_score = v5.choose_candidate(
                train, cal, grid, scale_grid, parent["location_residual_model"]["ridge_alphas"]
            )
            correction = np.clip(v5.predict_ridge(test["features"], model), -8, 8)
            loc1 = v5.candidate_location(test, correction)
            c0_test = old.arrays(parts["test"], "c0")
            loc0 = v5.candidate_location(
                c0_test, np.clip(v5.predict_ridge(c0_test["features"], fold["ridge_model"]), -8, 8)
            )
            p0 = v5.logistic(loc0, grid, fold["v5_scale_f"])
            p1 = v5.logistic(loc1, grid, scale)
            target = v5.target_survival(test["labels"], grid)
            scores0, scores1 = v5.crps_rows(target, p0), v5.crps_rows(target, p1)
            for i, r in enumerate(parts["test"]):
                reference = c0_preds[(station, r["date"], r["time"])]
                assert abs(loc0[i] - float(reference["v5_location_f"])) < 1e-8
                assert (
                    np.max(
                        np.abs(
                            p0[i] - np.fromstring(reference["v5_probabilistic_survival"], sep="|")
                        )
                    )
                    < 1e-8
                )
                results.append(
                    {
                        "station": station,
                        "event_local_date": r["date"],
                        "decision_time_utc": r["time"],
                        "fold_id": fold["fold_id"],
                        "label_max_temp_f": r["label"],
                        "max_temp_so_far_f": r["maximum"],
                        "c0_location_f": loc0[i],
                        "c1_location_f": loc1[i],
                        "c0_scale_f": fold["v5_scale_f"],
                        "c1_scale_f": scale,
                        "c0_crps": scores0[i],
                        "c1_crps": scores1[i],
                        "c0_mae": abs(loc0[i] - r["label"]),
                        "c1_mae": abs(loc1[i] - r["label"]),
                        "c0_probabilistic_survival": old._encode(p0[i]),
                        "c1_probabilistic_survival": old._encode(p1[i]),
                    }
                )
            new_folds.append(
                {
                    **{
                        k: fold[k]
                        for k in (
                            "station",
                            "fold_id",
                            "train_dates",
                            "calibration_dates",
                            "embargo_dates",
                            "test_dates",
                        )
                    },
                    "c0_model": fold["ridge_model"],
                    "c0_scale_f": fold["v5_scale_f"],
                    "c1_model": old._json_model(model),
                    "c1_scale_f": scale,
                    "c1_calibration_crps": cal_score,
                    "exact_0500_inclusion_ledger": parts["exact_0500_ledger"],
                }
            )
        print("Residual V1 finished", station, flush=True)
    assert [key(r) for r in results] == [key(r) for r in old_preds]
    metrics = {
        "scope": "exposed_retrospective_repair",
        "rows": len(results),
        "c1_minus_c0": comparison(results, "c0_crps", "c1_crps"),
        "mae_c1_minus_c0": comparison(results, "c0_mae", "c1_mae"),
    }
    write_rows(dest / "predictions.csv.gz", results)
    save(dest / "folds.json", new_folds)
    save(dest / "metrics.json", metrics)
    save(
        dest / "manifest.json",
        {
            "verdict": "PASS_REPLAY_AND_C0_REPRODUCTION",
            "rows": len(results),
            "inputs": INPUTS,
            "protocol_sha256": v5.digest(REPORT / "DOWNSTREAM_RERUN_CONTRACT.md"),
            "program_sha256": v5.digest(Path(__file__)),
            "artifacts": {
                p.name: {"sha256": v5.digest(p), "bytes": p.stat().st_size}
                for p in dest.iterdir()
                if p.is_file() and p.name != "manifest.json"
            },
        },
    )
    print(json.dumps(metrics["c1_minus_c0"]))


def innovation_v2(output_dir=None, recovery_record_root=None, require_complete=False):
    from collections import Counter
    from scripts.research import build_intraday_probability_panel_v2 as panel
    from scripts.research.settlement_window import settlement_day_bounds

    dest = output_dir.resolve() if output_dir else REPORT / "innovation_v2"
    if (dest / "manifest.json").exists():
        previous = json.loads((dest / "manifest.json").read_bytes())
        assert previous["verdict"] == "BLOCKED_MISSING_LOCAL_FORECAST_HOURS", (
            "completed replay exists"
        )
        save(dest / "SOURCE_GAP_MANIFEST.json", previous)
        bound(dest / "SOURCE_GAP_MANIFEST.json")
    cfg = read(SOURCE / "configs/intraday_probability_residual_innovation_v2.json")
    oldreport = SOURCE / cfg["report_root"]
    second = read(oldreport / "SECOND_STAGE_MODEL.json")
    rows(
        SOURCE / second["historical_alignment_surface"]["path"],
        second["historical_alignment_surface"]["sha256"],
    )
    training = rows(
        SOURCE / second["training_surface"]["path"], second["training_surface"]["sha256"]
    )
    corrected_oof = {key(r): r for r in rows(REPORT / "residual_v1/predictions.csv.gz")}
    assert len(training) == len(corrected_oof) == 791
    for r in training:
        p = corrected_oof[key(r)]
        assert float(r["label_max_temp_f"]) == float(p["label_max_temp_f"])
        r["c0_location_f"] = float(p["c0_location_f"])
        r["second_stage_target_f"] = float(r["label_max_temp_f"]) - r["c0_location_f"]

    def fit(fields):
        finite = [r for r in training if all(np.isfinite(float(r[f])) for f in fields)]
        counts = Counter(r["station"] for r in finite)
        x = np.asarray([[float(r[f]) for f in fields] for r in finite])
        y = np.asarray([float(r["second_stage_target_f"]) for r in finite])
        w = np.sqrt(np.asarray([1 / counts[r["station"]] for r in finite]))
        if len(fields) == 1:
            beta = [float(np.sum(w * w * x[:, 0] * y) / np.sum(w * w * x[:, 0] ** 2))]
        else:
            beta = np.linalg.lstsq(x * w[:, None], y * w, rcond=None)[0].tolist()
        return {"betas": beta, "rows": len(finite)}

    fitted = {
        arm: fit(fields)
        for arm, fields in [
            ("h", ["hrrr_innovation_f"]),
            ("g", ["gfs_innovation_f"]),
            ("hg", ["hrrr_innovation_f", "gfs_innovation_f"]),
        ]
    }
    save(
        dest / "SECOND_STAGE_MODEL.json",
        {
            "scope": "corrected historical OOF targets, no July-August fit",
            "fits": fitted,
            "historical_alignment_sha256": second["historical_alignment_surface"]["sha256"],
        },
    )
    write_rows(dest / "training.csv.gz", training)
    surface_contract = read(oldreport / "FRESH_LABEL_BLIND_SURFACE.json")["output"]
    old_surface = rows(SOURCE / surface_contract["path"], surface_contract["sha256"])
    source = module("collect_intraday_probability_residual_innovation_v2_forecasts")
    source.panel = panel
    state_path = dest / "OBSERVATION_STATES.json"
    state_inputs = {}
    for station in cfg["stations"]:
        mp = oldreport / "fresh_observations" / f"{station}_PAGE2_NORMALIZATION.json"
        obs_manifest = read(mp)
        op = SOURCE / obs_manifest["output"]["relative_path"]
        bound(op, obs_manifest["output"]["sha256"])
        state_inputs[str(op)] = v5.digest(op)
        state_inputs[str(mp)] = v5.digest(mp)
    for p in [
        Path(panel.__file__),
        ROOT / "scripts/research/settlement_window.py",
        ROOT / "configs/intraday_settlement_window_rules_v1.json",
        Path(source.__file__),
    ]:
        bound(p)
        state_inputs[str(p)] = v5.digest(p)
    cached_states = read(state_path) if state_path.exists() else None
    if cached_states:
        assert cached_states["input_hashes"] == state_inputs
        old_states = cached_states["old"]
    else:
        old_states = {}
        for station in cfg["stations"]:
            old_states[station] = source.load_observation_state(cfg, station)
            print("V2 civil observations", station, flush=True)
    old_plan = source.plan(cfg, old_states)
    station_cfg = {
        s: read(REPORT / "corrected_panels" / s / "PANEL_CONFIG.json") for s in cfg["stations"]
    }
    original_loader = panel.load_observations

    def fixed_loader(path, station_config, expected):
        station_config = {
            **station_config,
            "settlement_window": station_cfg[station_config["station"]]["settlement_window"],
        }
        return original_loader(path, station_config, expected)

    panel.load_observations = fixed_loader

    def bounds(day, tz):
        s = next(s for s in cfg["stations"] if cfg["stations"][s] == tz)
        return settlement_day_bounds(day, station_cfg[s])

    source.event_bounds = bounds
    try:
        if cached_states:
            states = cached_states["corrected"]
        else:
            states = {}
            for station in cfg["stations"]:
                states[station] = source.load_observation_state(cfg, station)
                print("V2 LST observations", station, flush=True)
            save(state_path, {"input_hashes": state_inputs, "old": old_states, "corrected": states})
        planned = source.plan(cfg, states)
    finally:
        panel.load_observations = original_loader
    old_by_key = {key(r): r for r in old_plan["rows"]}
    by_key = {key(r): r for r in planned["rows"]}
    assert set(by_key) == set(old_by_key) == {key(r) for r in old_surface}
    invariant_fields = [
        "decision_time_utc",
        "observation_time_utc",
        "observation_temp_f",
        "temp_slope_30m",
        "temp_slope_60m",
        "source_product",
        "source_artifact_sha256",
        "hrrr_cycle_utc",
        "gfs_cycle_utc",
        "gefs_cycle_utc",
        "hrrr_alignment_hours",
        "gfs_alignment_hours",
    ]
    for k, r in by_key.items():
        for f in invariant_fields:
            assert r[f] == old_by_key[k][f], (k, f, r[f], old_by_key[k][f])
    cache_root = SOURCE / cfg["fresh_source_root"] / "native_forecast_cache"
    missing = []
    cache = {}
    for request_number, (request_key, req) in enumerate(planned["requests"].items(), 1):
        if request_number % 5000 == 0:
            print("V2 forecast records verified", request_number, flush=True)
        path = cache_record_path(
            source,
            cache_root,
            req,
            request_key,
            recovery_record_root.resolve() if recovery_record_root else None,
        )
        if not path.exists():
            missing.append({"request_key": request_key, "kind": req["kind"]})
            continue
        with gzip.open(bound(path), "rt") as f:
            record = json.load(f)
        assert record["status"] == "ok" and record["request_key"] == request_key
        payload = record["payload"]
        assert (
            payload["cycle_utc"] == source.utc_text(req["cycle"])
            and int(payload["forecast_hour"]) == req["hour"]
        )
        assert source.parse_utc(payload["valid_time_utc"]) == req["cycle"] + __import__(
            "datetime"
        ).timedelta(hours=req["hour"])
        cache[(req["kind"], source.utc_text(req["cycle"]), req["hour"], req.get("member", ""))] = (
            payload
        )
    changed_hours = {
        f: sum(r[f] != old_by_key[k][f] for k, r in by_key.items())
        for f in ["hrrr_future_hours", "gfs_parent_hours", "gefs_future_hours"]
    }
    save(
        dest / "SOURCE_WINDOW_AUDIT.json",
        {
            "rows": len(by_key),
            "invariants": "PASS",
            "changed_valid_hour_sets": changed_hours,
            "required_requests": len(planned["requests"]),
            "missing_requests": missing,
            "observation_changed_rows": sum(
                any(
                    r[f] != old_by_key[k][f]
                    for f in ["max_temp_so_far_f", "mins_since_max_temp", "near_max_count_1f"]
                )
                for k, r in by_key.items()
            ),
        },
    )
    ledger = []
    for old in old_surface:
        state = by_key[key(old)]
        required = [("hrrr", state["hrrr_cycle_utc"], h, "") for h in state["hrrr_future_hours"]]
        required += [("gfs", state["gfs_cycle_utc"], h, "") for h in state["gfs_parent_hours"]]
        required += [
            ("gefs", state["gefs_cycle_utc"], h, m)
            for h in state["gefs_future_hours"]
            for m in ["c00", *[f"p{i:02d}" for i in range(1, 31)]]
        ]
        absent = [list(k) for k in required if k not in cache]
        ledger.append(
            {
                **{f: old[f] for f in ("station", "event_local_date", "decision_time_utc")},
                "computed": not absent,
                "missing_requests": absent,
            }
        )
    save(
        dest / "ROW_LEDGER.json",
        {
            "universe_rows": len(old_surface),
            "computed_rows": sum(r["computed"] for r in ledger),
            "rows": ledger,
            "rule": "original393keys retained; incomplete rows unscored; matched complete subset descriptive only, full evaluation NO_GO",
        },
    )
    if require_complete:
        require_complete_requests(missing, len(planned["requests"]))
    included = {key(r) for r in ledger if r["computed"]}
    folds = read(REPORT / "residual_v1/folds.json")
    models = {
        s: max([f for f in folds if f["station"] == s], key=lambda f: f["fold_id"])
        for s in cfg["stations"]
    }
    out = []
    for old in old_surface:
        if key(old) not in included:
            continue
        r = dict(old)
        state = by_key[key(old)]
        s = r["station"]

        def maxima(state):
            hs = [
                float(
                    cache[("hrrr", state["hrrr_cycle_utc"], h, "")]["values"]["temperature_2m"][s]
                )
                for h in state["hrrr_future_hours"]
            ]
            gs = [
                float(cache[("gfs", state["gfs_cycle_utc"], h, "")]["values"][s])
                for h in state["gfs_parent_hours"]
            ]
            es = [
                max(
                    float(cache[("gefs", state["gefs_cycle_utc"], h, m)]["values"][s])
                    for h in state["gefs_future_hours"]
                )
                for m in ["c00", *[f"p{i:02d}" for i in range(1, 31)]]
            ]
            return [max(hs), max(gs), float(np.mean(es)), float(np.std(es))]

        old_maxima = maxima(old_by_key[key(old)])
        for f, value in zip(
            ["hrrr_remaining_max_f", "gfs_remaining_max_f", "gefs_mean_max_f", "gefs_std_max_f"],
            old_maxima,
        ):
            assert abs(float(old[f]) - value) < 1e-8, (key(old), f)
        for f, value in zip(
            ["hrrr_remaining_max_f", "gfs_remaining_max_f", "gefs_mean_max_f", "gefs_std_max_f"],
            maxima(state),
        ):
            r[f] = value
        r["consensus_remaining_max_f"] = float(
            np.mean(
                [r[f] for f in ["hrrr_remaining_max_f", "gfs_remaining_max_f", "gefs_mean_max_f"]]
            )
        )
        r["model_disagreement_std_f"] = float(
            np.std(
                [r[f] for f in ["hrrr_remaining_max_f", "gfs_remaining_max_f", "gefs_mean_max_f"]]
            )
        )
        for f in ["max_temp_so_far_f", "mins_since_max_temp", "near_max_count_1f"]:
            r[f] = state[f]
        r["near_max_duration_mins"] = r["near_max_count_1f"]
        r["current_minus_max_f"] = float(r["current_temp_f"]) - r["max_temp_so_far_f"]
        model = models[s]
        features = np.asarray(
            [v5.feature_values({k: str(v) for k, v in r.items()}, cfg["stations"][s])]
        )
        maximum = float(r["max_temp_so_far_f"])
        base = max(maximum, r["consensus_remaining_max_f"])
        correction = float(np.clip(v5.predict_ridge(features, model["c0_model"])[0], -8, 8))
        loc = max(maximum, base + correction)
        r.update(
            operator_base_location_f=base,
            c0_residual_correction_f=correction,
            c0_location_f=loc,
            c0_scale_f=model["c0_scale_f"],
        )
        h, g = float(r["hrrr_innovation_f"]), float(r["gfs_innovation_f"])
        dh = float(np.clip(fitted["h"]["betas"][0] * h, -8, 8)) if np.isfinite(h) else 0.0
        dg = float(np.clip(fitted["g"]["betas"][0] * g, -8, 8)) if np.isfinite(g) else 0.0
        dhg = (
            float(np.clip(np.dot(fitted["hg"]["betas"], [h, g]), -8, 8))
            if np.isfinite(h) and np.isfinite(g)
            else (dh if np.isfinite(h) else dg)
        )
        for arm, delta in [("h", dh), ("g", dg), ("hg", dhg)]:
            r[arm + "_delta_f"] = delta
            r[arm + "_location_f"] = max(maximum, loc + delta)
        out.append(r)
    write_rows(dest / "predictions.csv.gz", out)
    save(
        dest / "manifest.json",
        {
            "verdict": "NO_GO_SOURCE_COVERAGE_PARTIAL_REPLAY"
            if missing
            else "PASS_LOCAL_CORRECTED_FEATURE_REPLAY",
            "missing_requests": missing,
            "full_evaluation_rows": len(old_surface),
            "rows": len(out),
            "inputs": INPUTS,
            "program_sha256": v5.digest(Path(__file__)),
            "protocol_sha256": v5.digest(REPORT / "DOWNSTREAM_RERUN_CONTRACT.md"),
            "historical_current_features_unchanged": True,
            "current_cycle_availability_invariants": "PASS",
            "future_labels_used_for_fit": False,
            "artifacts": {
                p.name: {"sha256": v5.digest(p), "bytes": p.stat().st_size}
                for p in dest.iterdir()
                if p.is_file() and p.name != "manifest.json"
            },
        },
    )
    print("V2 feature replay complete", len(out), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("experiment", choices=["residual_v1", "innovation_v2"])
    parser.add_argument("--output-dir", type=Path)
    parser.add_argument("--recovery-record-root", type=Path)
    parser.add_argument("--require-complete", action="store_true")
    args = parser.parse_args()
    if args.experiment == "residual_v1":
        if args.output_dir or args.recovery_record_root or args.require_complete:
            parser.error("recovery options apply only to innovation_v2")
        residual_v1()
    else:
        innovation_v2(args.output_dir, args.recovery_record_root, args.require_complete)
