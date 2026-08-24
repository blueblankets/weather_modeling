"""Adversarial + determinism tests for the walk-forward KLAX probability model V1.

Two layers:

1. **Synthetic unit tests** exercise the trainer's internals directly
   (leakage gate, walk-forward fold construction, monotone-logistic
   monotonicity/bracket-sum, PAV correctness, identity fallback, the NO-GO/GO
   verdict gate, and the fail-closed panel gate).

2. **Real end-to-end adversarial tests** execute the PRODUCTION trainer CLI into
   a clean temp output directory, then mutate a specific output artifact and
   re-run the PRODUCTION independent validator to prove it FAILs on the exact
   semantic violation (not merely on a hash mismatch). For mutations inside an
   artifact's *content*, the corresponding outer SHA-256 binding in the model
   manifest is refreshed so the failure genuinely comes from the semantic check.

Covered high-order mutations (finding requirements):
* duplicate / missing / swapped prediction key (finding 1)
* wrong y_ge_* label and wrong train-only climatology and wrong consensus
  baseline (finding 2)
* wrong preprocessor state, wrong calibration state, wrong final probability,
  and a valid-looking monotone distribution NOT produced by the bound model
  state (finding 3)
* output-artifact SHA-256 hash mutation and manifest binding verification
  (finding 4)
* wrong bracket_probs_sum (finding 7)

Also retained: one real end-to-end trainer+validator smoke, and a run-twice
determinism proof that all opaque artifacts (excluding wall-clock fields) are
byte-identical.
"""

from __future__ import annotations

import csv
import hashlib
import json
import subprocess
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "scripts/research"
sys.path.insert(0, str(SCRIPTS))

CFG_PATH = ROOT / "configs/intraday_probability_model_v1.json"
PANEL_PATH = ROOT / "data/processed/intraday_probability_panel_v1/panel_KLAX_2026-06-15_2026-06-19.csv"
PY = sys.executable
TRAIN = SCRIPTS / "train_intraday_probability_model_v1.py"
VALIDATE = SCRIPTS / "validate_intraday_probability_model_v1.py"
TLOCK_SRC = ROOT / "reports/research/intraday_probability_model_v1/validator_lock_v1.json"


def _sha256(path: Path) -> str:
    d = hashlib.sha256()
    with open(path, "rb") as f:
        for c in iter(lambda: f.read(1 << 20), b""):
            d.update(c)
    return d.hexdigest()


def _write_json(path: Path, obj) -> None:
    path.write_text(json.dumps(obj, indent=2) + "\n", encoding="utf-8")


def _fresh_lock(out_dir: Path) -> None:
    """Write a validator lock bound to the CURRENT programs/config/test."""
    import validate_intraday_probability_model_v1 as val

    lock = {
        "schema_version": 1,
        "model_id": "intraday_probability_model_v1",
        "locked_at_utc": "2026-08-10T00:00:00Z",
        "repair_generation": 4,
        "validator_program": "scripts/research/validate_intraday_probability_model_v1.py",
        "validator_program_sha256": val.raw_file_sha256(VALIDATE),
        "validator_config": "configs/intraday_probability_model_v1.json",
        "validator_config_sha256": val.raw_file_sha256(CFG_PATH),
        "validator_test": "tests/test_intraday_probability_walkforward_v1.py",
        "validator_test_sha256": val.raw_file_sha256(ROOT / "tests/test_intraday_probability_walkforward_v1.py"),
        "train_program": "scripts/research/train_intraday_probability_model_v1.py",
        "train_program_sha256": val.raw_file_sha256(TRAIN),
        "note": "test-generated lock; any content change to validator/config/test/train invalidates it.",
    }
    _write_json(out_dir / "validator_lock_v1.json", lock)


def _run_real(out_dir: Path | None = None) -> Path:
    """Run the production trainer CLI into a clean output dir and lock it."""
    out_dir = out_dir or Path(tempfile.mkdtemp(prefix="c3real_"))
    cmd = [
        PY, str(TRAIN), "--config", str(CFG_PATH),
        "--panel", str(PANEL_PATH), "--output-dir", str(out_dir),
    ]
    ret = subprocess.run(cmd, capture_output=True, text=True)
    assert ret.returncode == 0, f"trainer failed: {ret.stdout}\n{ret.stderr}"
    # Lock binds current program/config/test so a mutation below cannot be
    # masked by a stale frozen lock hash.
    _fresh_lock(out_dir)
    return out_dir


def _run_validator(out_dir: Path):
    import validate_intraday_probability_model_v1 as val

    res = val.run_validation(CFG_PATH, PANEL_PATH, out_dir)
    (out_dir / "validation_result_v1.json").write_text(
        json.dumps(res, indent=2) + "\n", encoding="utf-8"
    )
    return res


def _read_csv(path: Path) -> list[dict[str, str]]:
    with open(path, "r", encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def _write_csv(path: Path, rows: list[dict[str, str]]) -> None:
    with open(path, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=rows[0].keys())
        w.writeheader()
        w.writerows(rows)


def _refresh_binding(out_dir: Path, manifest_key: str, fname: str) -> None:
    """Recompute the outer SHA-256 binding so the mutation reaches the semantic
    check rather than failing only on hash mismatch (finding 4 / testing req)."""
    mp = out_dir / "model_manifest.json"
    m = json.loads(mp.read_text(encoding="utf-8"))
    m["sha256_bindings"][manifest_key] = _sha256(out_dir / fname)
    _write_json(mp, m)


# ---------------------------------------------------------------------------
# Synthetic config / panel helpers (unit tests)
# ---------------------------------------------------------------------------
def _config() -> dict:
    return {
        "schema_version": 1,
        "model_id": "intraday_probability_model_v1",
        "thresholds_f": [65.0, 70.0, 75.0],
        "brackets_f": {
            "labels": ["lt65", "ge65_lt70", "ge70_lt75", "ge75"],
            "edges_f": [65.0, 70.0, 75.0],
        },
        "leakage_gate": {
            "feature_allowlist": [
                "consensus_remaining_max_f", "gefs_mean_max_f", "max_temp_so_far_f",
                "current_temp_f", "near_max_count_1f", "solar_elevation_deg",
                "is_missing_asos", "is_missing_gefs",
            ],
            "forbidden_suffixes": ["_selected_cycle_utc", "_obs_error_f", "y_ge_threshold"],
            "forbidden_exact": ["gradient_mean", "gradient_std", "gradient_materialized"],
            "label_col": "y_ge_threshold",
            "group_cols": ["station", "event_local_date", "decision_time_utc"],
            "date_col": "event_local_date",
        },
        "preprocessing": {
            "strategy": "fit_inside_each_training_fold",
            "standardize": True,
            "impute_numeric_with_train_median": True,
            "add_missing_indicator": True,
            "drop_feature_if_train_all_missing": True,
        },
        "model": {
            "family": "monotone_threshold_logistic_shared_location",
            "scale_degf": 1.0,
            "regularization_l2": 0.5,
            "grad_steps": 100,
            "learning_rate": 0.5,
            "random_seed": 2026,
        },
        "calibration": {
            "algorithm": "isotonic_regression_survival_pooled",
            "fallback_when_degenerate_or_too_small": "identity",
        },
        "walk_forward": {"folds": []},
        "statistical_evaluation_gate": {
            "min_unique_event_dates_for_statistical_evaluation": 6,
            "require_label_variance_in_train_and_test_per_threshold": True,
            "verdict_when_gate_fails": "NO-GO_FOR_STATISTICAL_EVALUATION",
            "verdict_when_gate_passes": "GO_FOR_BOUNDED_STATISTICAL_EVALUATION",
        },
        "outputs": {
            "predictions_csv": "walk_forward_predictions.csv",
            "fold_manifest_json": "fold_manifests.json",
            "metrics_json": "metrics_by_event_date.json",
            "model_manifest_json": "model_manifest.json",
            "verdict_json": "verdict.json",
            "validation_result_json": "validation_result_v1.json",
            "validator_lock_json": "validator_lock_v1.json",
        },
    }


def _make_synthetic_panel(n_dates: int = 8, seed: int = 7) -> list[dict]:
    rng = np.random.default_rng(seed)
    thresholds = [65.0, 70.0, 75.0]
    rows = []
    for d_idx in range(n_dates):
        date = f"2026-06-{15 + d_idx:02d}"
        label_available = (
            datetime.fromisoformat(date).replace(tzinfo=timezone.utc) + timedelta(days=2, hours=7)
        ).strftime("%Y-%m-%dT%H:%M:%SZ")
        day_latent = 62.0 + 2.5 * d_idx + float(rng.normal(0, 1.0))
        for h in range(5, 20):
            dec = (
                datetime.fromisoformat(date).replace(tzinfo=timezone.utc) + timedelta(hours=h + 7)
            ).strftime("%Y-%m-%dT%H:%M:%SZ")
            current = day_latent - 3.0 + float(rng.normal(0, 0.7))
            per_decision = {
                "consensus_remaining_max_f": day_latent + float(rng.normal(0, 0.8)),
                "gefs_mean_max_f": day_latent + float(rng.normal(0, 1.0)),
                "max_temp_so_far_f": current,
                "current_temp_f": current - 1.0,
                "near_max_count_1f": 2,
                "solar_elevation_deg": 50.0,
                "is_missing_asos": 0,
                "is_missing_gefs": 0,
            }
            for thr in thresholds:
                y = 1 if day_latent >= thr else 0
                rows.append({
                    "station": "KLAX", "event_local_date": date, "decision_time_utc": dec,
                    "threshold_f": thr, **per_decision,
                    "y_ge_threshold": y, "label_max_temp_f": day_latent,
                    "label_available_at_utc": label_available,
                    "label_authoritative_for_kalshi": "false",
                    "label_proxy_reason": "synthetic_test_proxy",
                    "label_settlement_source": "synthetic",
                })
    return rows


def _write_panel(rows: list[dict], path: Path) -> None:
    cols = list(rows[0].keys())
    with open(path, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols)
        w.writeheader()
        for r in rows:
            out = {k: ("" if v is None else v) for k, v in r.items()}
            w.writerow(out)


def _walker_config(n_dates: int) -> dict:
    cfg = _config()
    dates = [f"2026-06-{15 + i:02d}" for i in range(n_dates)]
    folds = []
    for cal_idx in range(1, n_dates - 2):
        folds.append({
            "fold_id": cal_idx,
            "train_dates": dates[:cal_idx],
            "cal_dates": [dates[cal_idx]],
            "test_dates": [dates[cal_idx + 2]],
        })
    cfg["walk_forward"]["folds"] = folds
    return cfg


# ---------------------------------------------------------------------------
# Synthetic unit tests (trainer internals)
# ---------------------------------------------------------------------------
def test_leakage_gate_forbids_label_and_forbidden_features():
    from train_intraday_probability_model_v1 import run_leakage_gate

    cfg = _config()
    cfg["leakage_gate"]["feature_allowlist"].append("y_ge_threshold")
    rows = _make_synthetic_panel(n_dates=3)
    errs: list[str] = []
    feats = run_leakage_gate(cfg, rows, errs)
    assert any("label column" in e for e in errs), errs
    assert "y_ge_threshold" not in feats


def test_walk_forward_splits_strictly_causal_disjoint_expanding():
    from train_intraday_probability_model_v1 import build_folds

    cfg = _walker_config(6)
    panel = _make_synthetic_panel(n_dates=6)
    dates = sorted({r["event_local_date"] for r in panel})
    folds = build_folds(cfg, dates)
    assert len(folds) == len(cfg["walk_forward"]["folds"])
    for f in folds:
        assert f["disjoint"]
        assert f["strictly_causal"]
    tr_sizes = [len(f["train_dates"]) for f in folds]
    assert tr_sizes == sorted(tr_sizes)
    assert len(tr_sizes) == len(set(tr_sizes))


def test_monotone_survival_monotonic_and_brackets_sum_one():
    from train_intraday_probability_model_v1 import (
        FoldPreprocessor, fit_monotone_logistic, predict_survival, survival_to_brackets,
    )

    cfg = _config()
    panel = _make_synthetic_panel(n_dates=8)
    dates = sorted({r["event_local_date"] for r in panel})
    rows = [r for r in panel if r["event_local_date"] in dates[:5]]
    feats = cfg["leakage_gate"]["feature_allowlist"]
    pp = FoldPreprocessor(feats, cfg).fit(rows)
    X = pp.vectorize(rows)
    thresholds = cfg["thresholds_f"]
    y = np.array([[r["y_ge_threshold"]] * len(thresholds) for r in rows], dtype=float)
    beta, bias = fit_monotone_logistic(X, y, thresholds, 1.0, 0.5, 200, 0.5, 2026)
    S = predict_survival(X, beta, bias, thresholds, 1.0)
    assert np.all(S[:, 0] + 1e-9 >= S[:, 1])
    assert np.all(S[:, 1] + 1e-9 >= S[:, 2])
    B = survival_to_brackets(S, thresholds)
    assert np.allclose(B.sum(axis=1), 1.0)
    assert np.all(B >= -1e-12)


def test_isotonic_pav_known_sequence():
    from train_intraday_probability_model_v1 import apply_isotonic_1d, fit_isotonic_1d

    xs = [0.1, 0.2, 0.3, 0.9, 1.0]
    ys = [0.2, 0.3, 0.8, 0.75, 0.9]
    centers, values = fit_isotonic_1d(xs, ys)
    assert values == sorted(values)
    for x, y in zip(xs, ys):
        pred = apply_isotonic_1d(x, centers, values)
        assert 0.0 <= pred <= 1.0


def test_calibration_identity_fallback_on_degenerate_labels():
    from train_intraday_probability_model_v1 import IsotonicSurvivalCalibrator

    raw = np.array([[0.99, 0.9, 0.1], [0.98, 0.88, 0.12]])
    y = np.array([[1, 1, 0], [1, 1, 0]])
    cal = IsotonicSurvivalCalibrator(fallback_is_identity=True)
    cal.fit(raw, y, [65.0, 70.0, 75.0])
    assert all(cal.fallback_used)
    out = cal.transform(raw)
    assert np.allclose(out, raw)


def test_pipeline_emits_go_with_variance_and_no_go_when_no_scope_gate():
    """Without a scope-forcing gate, variance on >=6 dates -> GO; constant -> NO-GO."""
    from train_intraday_probability_model_v1 import run_pipeline

    # synthetic config has no scope_guardrails -> current_scope_forces_no_go False
    tmpdir = Path(tempfile.mkdtemp())
    cfg_var = _walker_config(8)
    panel_var = _make_synthetic_panel(n_dates=8)
    res = run_pipeline(cfg_var, panel_var, tmpdir / "var", panel_path=PANEL_PATH)
    assert res["status"] == "OK", res
    assert res["verdict"] == "GO_FOR_BOUNDED_STATISTICAL_EVALUATION"

    rows5 = _make_synthetic_panel(n_dates=5)
    for r in rows5:
        r["y_ge_threshold"] = 1 if r["threshold_f"] < 75 else 0
        r["label_max_temp_f"] = 70.0
    cfg5 = _walker_config(5)
    res5 = run_pipeline(cfg5, rows5, tmpdir / "nog", panel_path=PANEL_PATH)
    assert res5["status"] == "OK", res5
    assert res5["verdict"] == "NO-GO_FOR_STATISTICAL_EVALUATION"


def test_scope_gate_forces_no_go_even_with_many_dates():
    """current_scope_forces_no_go=true pins GO to NO-GO regardless of dates (finding 6)."""
    from train_intraday_probability_model_v1 import run_pipeline

    cfg = _walker_config(8)
    cfg["scope_guardrails"] = {
        "current_scope_forces_no_go": True,
        "requires_historical_panel_acceptance": True,
    }
    panel = _make_synthetic_panel(n_dates=8)
    res = run_pipeline(cfg, panel, Path(tempfile.mkdtemp()) / "x", panel_path=PANEL_PATH)
    assert res["status"] == "OK", res
    assert res["verdict"] == "NO-GO_FOR_STATISTICAL_EVALUATION", res
    assert res["gate_probe"]["current_scope_forces_no_go"] is True


def test_panel_gate_refuses_on_tampered_hash():
    import train_intraday_probability_model_v1 as train

    cfg = _config()
    cfg["panel_contract"] = {
        "accepted_panel_status": "PASS",
        "accepted_panel_verdict": "GO_FOR_BOUNDED_CAUSAL_PANEL_USE",
        "accepted_panel_csv_sha256": "tampered" * 16,
    }
    errs: list[str] = []
    train.run_panel_gate(cfg, PANEL_PATH, errs)
    assert any("sha256" in e for e in errs), errs


def test_panel_gate_fails_closed_on_missing_or_non_pass_evidence(tmp_path: Path):
    import train_intraday_probability_model_v1 as train

    real_cfg = json.loads(CFG_PATH.read_text(encoding="utf-8"))
    cfg = _config()
    cfg["panel_contract"] = real_cfg["panel_contract"]
    real_manifest = ROOT / "data/processed/intraday_probability_panel_v1/panel_manifest.json"
    real_lock = ROOT / "reports/research/intraday_probability_panel_v1/validator_lock_v1.json"
    real_validation = ROOT / "reports/research/intraday_probability_panel_v1/validation_result_v1.json"
    bad_manifest = tmp_path / "panel_manifest.json"
    bad_lock = tmp_path / "validator_lock_v1.json"
    bad_validation = tmp_path / "validation_result_v1.json"
    bad_manifest.write_text('{"status": "SUCCESS", "row_count": 855}', encoding="utf-8")
    bad_lock.write_text('{"repair_generation": 4, "validator_program_sha256": "x", "validator_config_sha256": "y"}', encoding="utf-8")
    bad_validation.write_text('{"status": "FAIL", "error_count": 2}', encoding="utf-8")

    orig_load, orig_sha = train.load_json, train.raw_file_sha256

    def stub_load_json(path):
        p = Path(path)
        if p == real_manifest:
            return json.loads(bad_manifest.read_text())
        if p == real_lock:
            return json.loads(bad_lock.read_text())
        if p == real_validation:
            return json.loads(bad_validation.read_text())
        return orig_load(path)

    def stub_raw_sha(path):
        p = Path(path)
        if p == real_manifest:
            return "tampered-manifest"
        if p == real_lock:
            return "tampered-lock"
        if p == real_validation:
            return "tampered-validation"
        return orig_sha(path)

    g = train.run_panel_gate.__globals__
    g["load_json"], g["raw_file_sha256"] = stub_load_json, stub_raw_sha
    try:
        errs: list[str] = []
        train.run_panel_gate(cfg, PANEL_PATH, errs)
    finally:
        g["load_json"], g["raw_file_sha256"] = orig_load, orig_sha
    assert any("PASS" in e for e in errs), errs
    assert any("mismatch" in e or "disagrees" in e for e in errs), errs


def test_unavailable_label_rejected(tmp_path: Path):
    from train_intraday_probability_model_v1 import run_pipeline

    cfg = _walker_config(5)
    cfg["walk_forward"]["folds"] = [
        {"fold_id": 1, "train_dates": ["2026-06-15"], "cal_dates": ["2026-06-16"], "test_dates": ["2026-06-17"]}
    ]
    panel = _make_synthetic_panel(n_dates=5)
    res = run_pipeline(cfg, panel, tmp_path / "x", panel_path=PANEL_PATH)
    assert res["status"] == "REFUSED", res
    assert any("label" in e.lower() or "unpublished" in e.lower() for e in res.get("errors", [])), res


def test_fold_overlap_and_non_chronology_rejected(tmp_path: Path):
    from train_intraday_probability_model_v1 import run_pipeline

    cfg = _walker_config(6)
    cfg["walk_forward"]["folds"] = [
        {"fold_id": 1, "train_dates": ["2026-06-15", "2026-06-16"], "cal_dates": ["2026-06-17"], "test_dates": ["2026-06-16"]}
    ]
    panel = _make_synthetic_panel(n_dates=6)
    res = run_pipeline(cfg, panel, tmp_path / "x", panel_path=PANEL_PATH)
    assert res["status"] == "REFUSED", res
    assert any("causal" in e or "disjoint" in e for e in res.get("errors", [])), res


def test_inconsistent_repeated_threshold_rows_rejected(tmp_path: Path):
    from train_intraday_probability_model_v1 import run_pipeline

    cfg = _walker_config(6)
    panel = _make_synthetic_panel(n_dates=6)
    key = ("KLAX", "2026-06-15", "2026-06-15T12:00:00Z")
    for r in panel:
        if (r["station"], r["event_local_date"], r["decision_time_utc"]) == key and r["threshold_f"] == 70.0:
            r["current_temp_f"] = float(r["current_temp_f"]) + 5.0
            break
    try:
        run_pipeline(cfg, panel, tmp_path / "x", panel_path=PANEL_PATH)
        raised = False
    except ValueError:
        raised = True
    assert raised, "expected ValueError for inconsistent repeated threshold features"


# ---------------------------------------------------------------------------
# Real end-to-end adversarial mutation tests (production trainer + validator)
# ---------------------------------------------------------------------------
def test_real_end_to_end_smoke_passes():
    """One real trainer + independent-validator smoke: mechanics PASS, NO-GO."""
    out = _run_real()
    res = _run_validator(out)
    assert res["status"] == "PASS", res["errors"]
    assert res["got_verdict"] == "NO-GO_FOR_STATISTICAL_EVALUATION"
    assert res["error_count"] == 0
    # scope fail-closed
    verdict = json.loads((out / "verdict.json").read_text())
    assert verdict["verdict"] == "NO-GO_FOR_STATISTICAL_EVALUATION"


# --- finding 1: prediction key set ---
def test_reject_duplicate_prediction_key():
    out = _run_real()
    pred = out / "walk_forward_predictions.csv"
    rows = _read_csv(pred)
    rows.append(dict(rows[0]))
    _write_csv(pred, rows)
    _refresh_binding(out, "predictions_csv", "walk_forward_predictions.csv")
    res = _run_validator(out)
    assert res["status"] == "FAIL", res
    assert any("duplicate prediction-key" in e for e in res["errors"]), res["errors"]


def test_reject_missing_prediction_key():
    out = _run_real()
    pred = out / "walk_forward_predictions.csv"
    rows = _read_csv(pred)
    rows = rows[1:]  # drop one row
    _write_csv(pred, rows)
    _refresh_binding(out, "predictions_csv", "walk_forward_predictions.csv")
    res = _run_validator(out)
    assert res["status"] == "FAIL", res
    assert any("key set mismatch" in e or "row count" in e for e in res["errors"]), res["errors"]


def test_reject_swapped_prediction_key():
    out = _run_real()
    pred = out / "walk_forward_predictions.csv"
    rows = _read_csv(pred)
    # reassign the first row to the wrong fold (fold 1 -> fold 2)
    rows[0]["fold_id"] = "2"
    _write_csv(pred, rows)
    _refresh_binding(out, "predictions_csv", "walk_forward_predictions.csv")
    res = _run_validator(out)
    assert res["status"] == "FAIL", res
    assert any("key set mismatch" in e for e in res["errors"]), res["errors"]


# --- finding 2: y labels and baselines ---
def test_reject_wrong_y_label():
    out = _run_real()
    pred = out / "walk_forward_predictions.csv"
    rows = _read_csv(pred)
    # flip one y_ge_* label (semantically wrong vs the accepted panel label)
    ycol = [c for c in rows[0] if c.startswith("y_ge_")][0]
    rows[0][ycol] = "1" if rows[0][ycol] == "0" else "0"
    _write_csv(pred, rows)
    _refresh_binding(out, "predictions_csv", "walk_forward_predictions.csv")
    res = _run_validator(out)
    assert res["status"] == "FAIL", res
    assert res["n_y_ge_mismatch"] >= 1, res["errors"]


def test_reject_wrong_train_climatology():
    out = _run_real()
    pred = out / "walk_forward_predictions.csv"
    rows = _read_csv(pred)
    clim_col = [c for c in rows[0] if c.startswith("baseline_clim_s_")][0]
    rows[0][clim_col] = "0.123456"
    _write_csv(pred, rows)
    _refresh_binding(out, "predictions_csv", "walk_forward_predictions.csv")
    res = _run_validator(out)
    assert res["status"] == "FAIL", res
    assert res["n_baseline_clim_mismatch"] >= 1, res["errors"]


def test_reject_wrong_consensus_baseline():
    out = _run_real()
    pred = out / "walk_forward_predictions.csv"
    rows = _read_csv(pred)
    cons_col = [c for c in rows[0] if c.startswith("baseline_cons_s_")][0]
    rows[0][cons_col] = "1" if rows[0][cons_col] == "0" else "0"
    _write_csv(pred, rows)
    _refresh_binding(out, "predictions_csv", "walk_forward_predictions.csv")
    res = _run_validator(out)
    assert res["status"] == "FAIL", res
    assert res["n_baseline_cons_mismatch"] >= 1, res["errors"]


# --- finding 3: bound model state ---
def test_reject_wrong_preprocessor_state():
    out = _run_real()
    fm_path = out / "fold_manifests.json"
    fm = json.loads(fm_path.read_text(encoding="utf-8"))
    feat = fm[0]["model"]["standardization"]["features"][0]
    fm[0]["model"]["standardization"]["mean"][feat] += 100.0
    _write_json(fm_path, fm)
    _refresh_binding(out, "fold_manifests_json", "fold_manifests.json")
    res = _run_validator(out)
    assert res["status"] == "FAIL", res
    assert any("train mean mismatch" in e or "preprocess" in e.lower() for e in res["errors"]), res["errors"]


def test_reject_wrong_calibration_state():
    out = _run_real()
    fm_path = out / "fold_manifests.json"
    fm = json.loads(fm_path.read_text(encoding="utf-8"))
    # corrupt a stored calibration value on a non-fallback threshold if present,
    # otherwise corrupt the fit metadata (n_cal_samples) which must equal derived.
    cal = fm[0]["calibration"]
    if any(not fb for fb in cal["fallback_to_identity_per_threshold"]):
        for t, fb in enumerate(cal["fallback_to_identity_per_threshold"]):
            if not fb and cal["values"][t]:
                cal["values"][t][0] += 0.5
                break
    else:
        cal["n_cal_samples"] = cal.get("n_cal_samples", 57) + 1
    _write_json(fm_path, fm)
    _refresh_binding(out, "fold_manifests_json", "fold_manifests.json")
    res = _run_validator(out)
    assert res["status"] == "FAIL", res
    assert any(
        "calibration" in e.lower() or "PAV" in e or "fallback" in e.lower()
        for e in res["errors"]
    ), res["errors"]


def test_reject_hidden_pav_state_on_identity_fallback():
    out = _run_real()
    fm_path = out / "fold_manifests.json"
    fm = json.loads(fm_path.read_text(encoding="utf-8"))
    cal = fm[0]["calibration"]
    fallback_idx = cal["fallback_to_identity_per_threshold"].index(True)
    cal["centers"][fallback_idx] = [0.1, 0.9]
    cal["values"][fallback_idx] = [0.2, 0.8]
    _write_json(fm_path, fm)
    _refresh_binding(out, "fold_manifests_json", "fold_manifests.json")
    res = _run_validator(out)
    assert res["status"] == "FAIL", res
    assert any("non-empty PAV state" in e for e in res["errors"]), res["errors"]


def test_reject_wrong_final_probability():
    out = _run_real()
    pred = out / "walk_forward_predictions.csv"
    rows = _read_csv(pred)
    scol = [c for c in rows[0] if c.startswith("s_proba_ge_")][0]
    rows[0][scol] = str(round(1.0 - float(rows[0][scol]), 6))
    _write_csv(pred, rows)
    _refresh_binding(out, "predictions_csv", "walk_forward_predictions.csv")
    res = _run_validator(out)
    assert res["status"] == "FAIL", res
    assert res["n_proba_reconstruct_mismatch"] >= 1, res["errors"]


def test_reject_valid_monotone_distribution_not_from_bound_state():
    """A syntactically valid, monotone distribution that is NOT what the bound
    model state produces must FAIL on the reconstruction check (not on
    monotonicity/bracket-sum which still hold)."""
    out = _run_real()
    pred = out / "walk_forward_predictions.csv"
    rows = _read_csv(pred)
    scol = [c for c in rows[0] if c.startswith("s_proba_ge_")]
    # valid monotone non-increasing distribution (all 0.5) that the pipeline
    # state does not produce
    base = dict(rows[0])
    for c in scol:
        base[c] = "0.5"
    rows[0] = base
    _write_csv(pred, rows)
    _refresh_binding(out, "predictions_csv", "walk_forward_predictions.csv")
    res = _run_validator(out)
    assert res["status"] == "FAIL", res
    assert res["n_monotone_broken"] == 0, "mutation should remain monotone"
    assert res["n_proba_reconstruct_mismatch"] >= 1, res["errors"]


def test_reject_all_rows_valid_monotone_not_from_bound_state():
    """Apply the substitution to every row to prove global reconstruction power."""
    out = _run_real()
    pred = out / "walk_forward_predictions.csv"
    rows = _read_csv(pred)
    scol = [c for c in rows[0] if c.startswith("s_proba_ge_")]
    for r in rows:
        for c in scol:
            r[c] = "0.4"
    _write_csv(pred, rows)
    _refresh_binding(out, "predictions_csv", "walk_forward_predictions.csv")
    res = _run_validator(out)
    assert res["status"] == "FAIL", res
    assert res["n_proba_reconstruct_mismatch"] > 0, res["errors"]


# --- finding 7: bracket_probs_sum ---
def test_reject_wrong_bracket_probs_sum():
    out = _run_real()
    pred = out / "walk_forward_predictions.csv"
    rows = _read_csv(pred)
    # bracket columns stay (still reconstruct-matched), but the sum is wrong
    rows[0]["bracket_probs_sum"] = "0.900000"
    _write_csv(pred, rows)
    _refresh_binding(out, "predictions_csv", "walk_forward_predictions.csv")
    res = _run_validator(out)
    assert res["status"] == "FAIL", res
    assert res["n_bracket_sum_violation"] >= 1, res["errors"]
    assert any("bracket_probs_sum" in e for e in res["errors"]), res["errors"]


# --- finding 4: output artifact hash binding ---
def test_reject_output_artifact_hash_mutation():
    """Tamper an artifact but leave its outer bound hash stale -> validator must
    catch the binding mismatch without even reaching the semantic check."""
    out = _run_real()
    pred = out / "walk_forward_predictions.csv"
    rows = _read_csv(pred)
    scol = [c for c in rows[0] if c.startswith("s_proba_ge_")][0]
    rows[0][scol] = "0.123456"  # content change, but DO NOT refresh binding
    _write_csv(pred, rows)
    res = _run_validator(out)
    assert res["status"] == "FAIL", res
    assert any("sha256 binding mismatch" in e for e in res["errors"]), res["errors"]


def test_reject_model_manifest_lineage_mutation():
    out = _run_real()
    manifest_path = out / "model_manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["config_canonical_sha256"] = "0" * 64
    _write_json(manifest_path, manifest)
    res = _run_validator(out)
    assert res["status"] == "FAIL", res
    assert any(
        "lineage mismatch for config_canonical_sha256" in e
        for e in res["errors"]
    ), res["errors"]


# --- determinism (excluding wall-clock fields) ---
def test_run_twice_deterministic_artifacts():
    out1 = _run_real(out_dir=Path(tempfile.mkdtemp(prefix="c3d1_")))
    out2 = _run_real(out_dir=Path(tempfile.mkdtemp(prefix="c3d2_")))
    opaque = [
        "walk_forward_predictions.csv",
        "fold_manifests.json",
        "metrics_by_event_date.json",
        "verdict.json",
    ]
    for fname in opaque:
        assert (out1 / fname).read_bytes() == (out2 / fname).read_bytes(), fname
    # manifest differs only in wall-clock created_at_utc
    m1 = json.loads((out1 / "model_manifest.json").read_text())
    m2 = json.loads((out2 / "model_manifest.json").read_text())
    m1.pop("created_at_utc", None)
    m2.pop("created_at_utc", None)
    assert m1 == m2, "model_manifest should be byte-deterministic after stripping created_at_utc"
    # the predictions CSV must be fully byte-identical (no timestamp there)
    assert open(out1 / "walk_forward_predictions.csv", "rb").read() == open(out2 / "walk_forward_predictions.csv", "rb").read()
