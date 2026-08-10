"""Adversarial tests for the walk-forward KLAX probability model V1.

These test the model *pipeline* (training + independent validation) directly by
feeding deterministic synthetic panels, so every invariant can be exercised
without depending on the accepted panel's degenerate five-day labels.

Coverage:
* leakage gate rejects forbidden features and never lets the label be a feature
* strictly causal / disjoint / expanding walk-forward fold construction
* survival monotonicity and bracket-sum-to-one for the monotone logistic model
* isotonic PAV correctness on a known sequence
* calibration identity fallback on degenerate calibration labels
* the independent validator / pipeline emit NO-GO when labels are constant
* the pipeline emits GO when the label has variance on >= 6 dates
* panel gate refuses on a tampered panel hash
* end-to-end determinism: two runs on an identical panel give identical CSV bytes
"""

from __future__ import annotations

import csv
import json
import subprocess
import sys
import tempfile
from pathlib import Path
from datetime import datetime, timedelta, timezone

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "scripts/research"
sys.path.insert(0, str(SCRIPTS))


def _config():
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
                "consensus_remaining_max_f",
                "gefs_mean_max_f",
                "max_temp_so_far_f",
                "current_temp_f",
                "near_max_count_1f",
                "solar_elevation_deg",
                "is_missing_asos",
                "is_missing_gefs",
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
        },
    }


def _make_synthetic_panel(n_dates: int = 8, seed: int = 7) -> list[dict]:
    """Deterministic synthetic panel with real label variance.

    Bias the latent daily max upward over dates so that P(Tmax>=65) and
    P(Tmax>=70) vary, and cross 75 on later dates -> non-degenerate labels.

    Features are generated ONCE per (date, decision) so that the panel matches
    the real causal-panel contract in which the weather/observation features do
    not depend on the threshold; the three threshold sub-rows of one decision
    must carry identical feature values (the trainer now enforces this).
    """
    rng = np.random.default_rng(seed)
    thresholds = [65.0, 70.0, 75.0]
    rows = []
    for d_idx in range(n_dates):
        date = f"2026-06-{15 + d_idx:02d}"
        label_available = (
            datetime.fromisoformat(date).replace(tzinfo=timezone.utc) + timedelta(days=2, hours=7)
        ).strftime("%Y-%m-%dT%H:%M:%SZ")
        # latent daily max drifts upward across 62..~80 so the 65/70/75
        # boundaries are all crossed => label variance at every threshold.
        day_latent = 62.0 + 2.5 * d_idx + float(rng.normal(0, 1.0))
        for h in range(5, 20):  # 15 decision times per date
            dec = (
                datetime.fromisoformat(date).replace(tzinfo=timezone.utc)
                + timedelta(hours=h + 7)
            ).strftime("%Y-%m-%dT%H:%M:%SZ")
            current = day_latent - 3.0 + float(rng.normal(0, 0.7))
            # per-decision features shared by all threshold sub-rows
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
            for t_idx, thr in enumerate(thresholds):
                y = 1 if day_latent >= thr else 0
                rows.append(
                    {
                        "station": "KLAX",
                        "event_local_date": date,
                        "decision_time_utc": dec,
                        "threshold_f": thr,
                        **per_decision,
                        "y_ge_threshold": y,
                        "label_max_temp_f": day_latent,
                        "label_available_at_utc": label_available,
                        "label_authoritative_for_kalshi": "false",
                        "label_proxy_reason": "synthetic_test_proxy",
                        "label_settlement_source": "synthetic",
                    }
                )
    return rows


def _write_panel(rows: list[dict], path: Path) -> None:
    cols = list(rows[0].keys())
    with open(path, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols)
        w.writeheader()
        for r in rows:
            out = dict(r)
            for k, v in out.items():
                if v is None:
                    out[k] = ""
            w.writerow(out)


def _walker_config(n_dates: int) -> dict:
    cfg = _config()
    dates = [f"2026-06-{15 + i:02d}" for i in range(n_dates)]
    folds = []
    # A label becomes available two days after its event. Leave a date between
    # calibration and test so every fitted label exists by test inference.
    for cal_idx in range(1, n_dates - 2):
        folds.append(
            {
                "fold_id": cal_idx,
                "train_dates": dates[:cal_idx],
                "cal_dates": [dates[cal_idx]],
                "test_dates": [dates[cal_idx + 2]],
            }
        )
    cfg["walk_forward"]["folds"] = folds
    return cfg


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
    # expanding: each subsequent fold's train strictly grows
    tr_sizes = [len(f["train_dates"]) for f in folds]
    assert tr_sizes == sorted(tr_sizes)
    assert len(tr_sizes) == len(set(tr_sizes))  # strictly growing


def test_monotone_survival_monotonic_and_brackets_sum_one():
    from train_intraday_probability_model_v1 import (
        fit_monotone_logistic,
        predict_survival,
        survival_to_brackets,
    )

    cfg = _config()
    n_dates = 8
    panel = _make_synthetic_panel(n_dates=n_dates)
    # build decision frame inline (reuse pipeline structures)
    from train_intraday_probability_model_v1 import FoldPreprocessor

    dates = sorted({r["event_local_date"] for r in panel})
    rows = [r for r in panel if r["event_local_date"] in dates[:5]]
    feats = cfg["leakage_gate"]["feature_allowlist"]
    pp = FoldPreprocessor(feats, cfg).fit(rows)
    X = pp.vectorize(rows)
    thresholds = cfg["thresholds_f"]
    y = np.array([[r["y_ge_threshold"]] * len(thresholds) for r in rows], dtype=float)
    beta, bias = fit_monotone_logistic(
        X, y, thresholds, 1.0, 0.5, 200, 0.5, 2026
    )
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
    assert values == sorted(values)  # monotone non-decreasing output
    for x, y in zip(xs, ys):
        pred = apply_isotonic_1d(x, centers, values)
        assert 0.0 <= pred <= 1.0


def test_calibration_identity_fallback_on_degenerate_labels():
    from train_intraday_probability_model_v1 import IsotonicSurvivalCalibrator

    raw = np.array([[0.99, 0.9, 0.1], [0.98, 0.88, 0.12]])
    y = np.array([[1, 1, 0], [1, 1, 0]])  # degenerate per threshold
    cal = IsotonicSurvivalCalibrator(fallback_is_identity=True)
    cal.fit(raw, y, [65.0, 70.0, 75.0])
    assert all(cal.fallback_used)
    out = cal.transform(raw)
    assert np.allclose(out, raw)


def test_pipeline_emits_go_with_variance_and_no_go_when_constant():
    from train_intraday_probability_model_v1 import run_pipeline

    tmpdir = Path(tempfile.mkdtemp())
    # variance case -> GO
    cfg_var = _walker_config(8)
    panel_var = _make_synthetic_panel(n_dates=8)
    res = run_pipeline(cfg_var, panel_var, tmpdir / "var")
    assert res["status"] == "OK", res
    assert res["verdict"] == "GO_FOR_BOUNDED_STATISTICAL_EVALUATION"

    # constant-label, 5-date case -> NO-GO (mirrors the accepted panel)
    rows5 = _make_synthetic_panel(n_dates=5)
    for r in rows5:
        r["y_ge_threshold"] = 1 if r["threshold_f"] < 75 else 0  # force constant-ish
        r["label_max_temp_f"] = 70.0
    cfg5 = _walker_config(5)
    res5 = run_pipeline(cfg5, rows5, tmpdir / "nog")
    assert res5["status"] == "OK", res5
    assert res5["verdict"] == "NO-GO_FOR_STATISTICAL_EVALUATION"


def test_panel_gate_refuses_on_tampered_hash():
    import train_intraday_probability_model_v1 as train

    src_panel = ROOT / "data/processed/intraday_probability_panel_v1/panel_KLAX_2026-06-15_2026-06-19.csv"
    # We test the gate function directly with the real panel but a tampered pinned hash.
    cfg = _config()
    cfg["panel_contract"] = {
        "accepted_panel_status": "PASS",
        "accepted_panel_verdict": "GO_FOR_BOUNDED_CAUSAL_PANEL_USE",
        "accepted_panel_csv_sha256": "tampered" * 16,
    }
    errs: list[str] = []
    train.run_panel_gate(cfg, src_panel, errs)
    assert any("sha256" in e for e in errs), errs


def test_panel_gate_fails_closed_on_missing_or_non_pass_evidence(tmp_path: Path):
    """FAIL closed when manifest/validation/lock evidence is absent or non-PASS.

    This verifies the fail-closed semantics demanded of the Component 3 gate:
    not just a CSV mismatch, but missing/mutated generation-4 evidence refuses.
    """
    import train_intraday_probability_model_v1 as train

    src_panel = ROOT / "data/processed/intraday_probability_panel_v1/panel_KLAX_2026-06-15_2026-06-19.csv"
    # Use the real config's hash-bound contract so ONLY the mutated evidence
    # (a non-PASS validation + tampered generation-4 lock) drives the refusal.
    real_cfg = json.loads(
        (ROOT / "configs/intraday_probability_model_v1.json").read_text(encoding="utf-8")
    )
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

    # Shadow the trainer's ROOT evidence globals with the mutated evidence files.
    orig_load = train.load_json
    orig_sha = train.raw_file_sha256

    def stub_load_json(path):
        if Path(path) == real_manifest:
            return json.loads(bad_manifest.read_text())
        if Path(path) == real_lock:
            return json.loads(bad_lock.read_text())
        if Path(path) == real_validation:
            return json.loads(bad_validation.read_text())
        return orig_load(path)

    def stub_raw_sha(path):
        if Path(path) == real_manifest:
            return "tampered-manifest"
        if Path(path) == real_lock:
            return "tampered-lock"
        if Path(path) == real_validation:
            return "tampered-validation"
        return orig_sha(path)

    g = train.run_panel_gate.__globals__
    g["load_json"], g["raw_file_sha256"] = stub_load_json, stub_raw_sha
    try:
        errs: list[str] = []
        train.run_panel_gate(cfg, src_panel, errs)
    finally:
        g["load_json"], g["raw_file_sha256"] = orig_load, orig_sha
    assert any("PASS" in e for e in errs), errs
    assert any("mismatch" in e or "disagrees" in e for e in errs), errs


def test_unavailable_label_rejected(tmp_path: Path):
    """A label not published before test inference must REFUSE the pipeline."""
    from train_intraday_probability_model_v1 import run_pipeline

    cfg = _walker_config(5)
    # Fold whose calibration label (06-16) is published 06-18T07Z but whose test
    # (06-17) decides from 06-17 -> the fit would use an unpublished label.
    cfg["walk_forward"]["folds"] = [
        {"fold_id": 1, "train_dates": ["2026-06-15"], "cal_dates": ["2026-06-16"], "test_dates": ["2026-06-17"]}
    ]
    panel = _make_synthetic_panel(n_dates=5)
    res = run_pipeline(cfg, panel, tmp_path / "x")
    assert res["status"] == "REFUSED", res
    assert any("label" in e.lower() or "unpublished" in e.lower() for e in res.get("errors", [])), res


def test_fold_overlap_and_non_chronology_rejected(tmp_path: Path):
    """Overlapping or non-chronological folds must REFUSE the pipeline."""
    from train_intraday_probability_model_v1 import run_pipeline

    cfg = _walker_config(6)
    # test overlaps train and is not later than cal -> disjoint & causal both fail
    cfg["walk_forward"]["folds"] = [
        {"fold_id": 1, "train_dates": ["2026-06-15", "2026-06-16"], "cal_dates": ["2026-06-17"], "test_dates": ["2026-06-16"]}
    ]
    panel = _make_synthetic_panel(n_dates=6)
    res = run_pipeline(cfg, panel, tmp_path / "x")
    assert res["status"] == "REFUSED", res
    assert any("causal" in e or "disjoint" in e for e in res.get("errors", [])), res


def test_inconsistent_repeated_threshold_rows_rejected(tmp_path: Path):
    """Repeated threshold rows for one decision with differing features must fail."""
    from train_intraday_probability_model_v1 import run_pipeline

    cfg = _walker_config(6)
    panel = _make_synthetic_panel(n_dates=6)
    # Mutate a single threshold sub-row's feature to differ from its peers.
    key = ("KLAX", "2026-06-15", "2026-06-15T12:00:00Z")
    for r in panel:
        if (r["station"], r["event_local_date"], r["decision_time_utc"]) == key and r["threshold_f"] == 70.0:
            r["current_temp_f"] = float(r["current_temp_f"]) + 5.0
            break
    try:
        run_pipeline(cfg, panel, tmp_path / "x")
        raised = False
    except ValueError:
        raised = True
    assert raised, "expected ValueError for inconsistent repeated threshold features"


def test_validator_rejects_invalid_bracket_output(tmp_path: Path):
    """Tampering a bracket so a row no longer sums to one must FAIL the validator.

    This exercises the valid-probability/bracket-output invariant directly (no
    lock-hash masking): the mutation is confined to the predictions CSV, so the
    only failure the validator can report is the bracket-sum violation.
    """
    python = sys.executable
    cfg_p = ROOT / "configs/intraday_probability_model_v1.json"
    panel_p = ROOT / "data/processed/intraday_probability_panel_v1/panel_KLAX_2026-06-15_2026-06-19.csv"
    out_dir = tmp_path / "model_out"
    train_ret = subprocess.run(
        [python, str(SCRIPTS / "train_intraday_probability_model_v1.py"),
         "--config", str(cfg_p), "--panel", str(panel_p), "--output-dir", str(out_dir)],
        capture_output=True, text=True,
    )
    assert train_ret.returncode == 0, train_ret.stderr

    import validate_intraday_probability_model_v1 as val
    # Use a lock whose hashes bind the CURRENT programs so the failure can only
    # come from the bracket tamper, not from a frozen stale lock.
    fresh_lock = {
        "schema_version": 1,
        "model_id": "intraday_probability_model_v1",
        "locked_at_utc": "2026-08-10T00:00:00Z",
        "repair_generation": 3,
        "validator_program": "scripts/research/validate_intraday_probability_model_v1.py",
        "validator_program_sha256": val.raw_file_sha256(SCRIPTS / "validate_intraday_probability_model_v1.py"),
        "validator_config": "configs/intraday_probability_model_v1.json",
        "validator_config_sha256": val.raw_file_sha256(cfg_p),
        "validator_test": "tests/test_intraday_probability_walkforward_v1.py",
        "validator_test_sha256": val.raw_file_sha256(ROOT / "tests/test_intraday_probability_walkforward_v1.py"),
        "train_program": "scripts/research/train_intraday_probability_model_v1.py",
        "train_program_sha256": val.raw_file_sha256(SCRIPTS / "train_intraday_probability_model_v1.py"),
    }
    (out_dir / "validator_lock_v1.json").write_text(json.dumps(fresh_lock, indent=2), encoding="utf-8")

    pred_path = out_dir / "walk_forward_predictions.csv"
    import csv as _csv
    with open(pred_path, "r", encoding="utf-8", newline="") as f:
        rows = list(_csv.DictReader(f))
    # corrupt a bracket on the first row so the row sum is no longer 1.0
    first_bracket = [c for c in rows[0] if c.startswith("prob_bracket_")][0]
    rows[0][first_bracket] = "0.999999"
    with open(pred_path, "w", encoding="utf-8", newline="") as f:
        w = _csv.DictWriter(f, fieldnames=rows[0].keys())
        w.writeheader()
        w.writerows(rows)

    res = val.run_validation(cfg_p, panel_p, out_dir)
    assert res["status"] == "FAIL", res
    assert res["n_bracket_sum_broken"] >= 1, res
    assert any("bracket" in e for e in res.get("errors", [])), res


def test_end_to_end_deterministic_bytes(tmp_path: Path):
    from train_intraday_probability_model_v1 import run_pipeline

    cfg = _walker_config(7)
    panel = _make_synthetic_panel(n_dates=7)
    # determinism verified by run bytes
    out1 = tmp_path / "a"
    out2 = tmp_path / "b"
    r1 = run_pipeline(cfg, panel, out1 / "x")
    r2 = run_pipeline(cfg, panel, out2 / "x")
    assert r1["status"] == "OK" and r2["status"] == "OK"
    p1 = (out1 / "x" / cfg["outputs"]["predictions_csv"]).read_bytes()
    p2 = (out2 / "x" / cfg["outputs"]["predictions_csv"]).read_bytes()
    assert p1 == p2


def test_subprocess_run_and_validate_on_real_panel(tmp_path: Path):
    """End-to-end smoke on the real accepted five-day panel.

    Because the accepted labels are constant per threshold, BOTH the trainer and
    the independent validator must exit 0 and report NO-GO_FOR_STATISTICAL_EVALUATION.
    """
    python = sys.executable
    cfg_p = ROOT / "configs/intraday_probability_model_v1.json"
    panel_p = ROOT / "data/processed/intraday_probability_panel_v1/panel_KLAX_2026-06-15_2026-06-19.csv"
    out_dir = tmp_path / "model_out"

    train_ret = subprocess.run(
        [python, str(SCRIPTS / "train_intraday_probability_model_v1.py"),
         "--config", str(cfg_p), "--panel", str(panel_p), "--output-dir", str(out_dir)],
        capture_output=True, text=True,
    )
    assert train_ret.returncode == 0, train_ret.stderr
    verdict = json.loads((out_dir / "verdict.json").read_text())
    assert verdict["verdict"] == "NO-GO_FOR_STATISTICAL_EVALUATION"

    # the independent validator also checks lock integrity; use the locked lock
    lock_src = ROOT / "reports/research/intraday_probability_model_v1/validator_lock_v1.json"
    (out_dir / "validator_lock_v1.json").write_text(lock_src.read_text())

    val_ret = subprocess.run(
        [python, str(SCRIPTS / "validate_intraday_probability_model_v1.py"),
         "--config", str(cfg_p), "--panel", str(panel_p), "--output-dir", str(out_dir)],
        capture_output=True, text=True,
    )
    assert val_ret.returncode == 0, val_ret.stdout
    result = json.loads((out_dir / "validation_result_v1.json").read_text())
    assert result["status"] == "PASS"
