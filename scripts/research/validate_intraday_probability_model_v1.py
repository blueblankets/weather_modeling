"""Independent validator for the walk-forward KLAX probability model V1.

Standard-library-only, deliberately decoupled from the training program (it
does NOT import ``train_intraday_probability_model_v1``). It re-derives every
checkable invariant directly from the accepted causal panel, the model config,
and the model's own output artifacts:

* Panel gate: the accepted panel validator status must be PASS, the pinned
  panel CSV hash (config) must match the panel file, and the panel manifest's
  ``panel_csv_sha256`` must match.
* Splits: every fold's train / calibration / test event-date sets must be
  disjoint, and strictly causal (train earlier than cal earlier than test)
  under the panel's date order; folds must be the configured ones; no date may
  appear in both a "calibration of an earlier fold" and "test of a later fold"
  in a leaking way (each test date must be held out exactly once).
* Leakage: the model may only use features from the config allowlist; the
  predictions CSV must contain no price / outcome / strategy columns; only
  weather+observation features and survival/baseline/bracket columns.
* Distribution invariants per prediction row: survival probabilities must be
  monotone non-increasing in threshold; bracket probabilities must sum to one;
  every bracket probability must be non-negative; survival probabilities must
  lie in [0,1].
* Calibration separation: fold manifests must report the calibrator was fit on
  the calibration fold only and applied to the test fold only; any identity
  fallback is explicit.
* Preprocessing separation: fold manifests must report preprocessing fitted on
  train only.
* Per-threshold label constancy probe and the required verdict: with a label
  constant per threshold and fewer event dates than the gate minimum, the
  honest verdict must be ``NO-GO_FOR_STATISTICAL_EVALUATION``; otherwise the
  pipeline is refused-by-validator.
* Metrics by held-out event date present.

Exits 0 on PASS, 1 on FAIL (fail-nonzero for adversarial tampering).
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent.parent
SCRIPTS = ROOT / "scripts/research"
DEFAULT_CONFIG = ROOT / "configs/intraday_probability_model_v1.json"
DEFAULT_PANEL = (
    ROOT
    / "data/processed/intraday_probability_panel_v1/panel_KLAX_2026-06-15_2026-06-19.csv"
)
DEFAULT_OUT = ROOT / "reports/research/intraday_probability_model_v1"


def raw_file_sha256(path: Path) -> str:
    if not path.is_file():
        return ""
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def load_json(path: Path):
    if not path.is_file():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def read_csv(path: Path) -> list[dict[str, str]]:
    with open(path, "r", encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def run_validation(
    config_path: Path, panel_path: Path, out_dir: Path
) -> dict[str, Any]:
    cfg = load_json(config_path)
    errors: list[str] = []

    manifest = load_json(out_dir / cfg["outputs"]["model_manifest_json"])
    verdict = load_json(out_dir / cfg["outputs"]["verdict_json"])
    fold_manifests = load_json(out_dir / cfg["outputs"]["fold_manifest_json"])
    metrics = load_json(out_dir / cfg["outputs"]["metrics_json"])
    pred_rows = read_csv(out_dir / cfg["outputs"]["predictions_csv"])

    # ---- 1. Panel gate: fail closed on hash-bound evidence, generation-4 lock ----
    panel_manifest_path = ROOT / "data/processed/intraday_probability_panel_v1/panel_manifest.json"
    panel_validation_path = ROOT / "reports/research/intraday_probability_panel_v1/validation_result_v1.json"
    panel_lock_path = ROOT / "reports/research/intraday_probability_panel_v1/validator_lock_v1.json"
    panel_manifest = load_json(panel_manifest_path)
    panel_validation = load_json(panel_validation_path)
    panel_lock = load_json(panel_lock_path)
    contract = cfg.get("panel_contract", {})
    if not panel_manifest:
        errors.append("accepted panel manifest missing or unreadable")
    if not panel_validation:
        errors.append("accepted panel validation_result missing or unreadable")
    if not panel_lock:
        errors.append("accepted panel validator lock missing or unreadable")
    if panel_validation.get("status") != "PASS":
        errors.append("accepted panel validation_result_v1.status != PASS")
    if panel_validation.get("error_count") not in (0, "0"):
        errors.append("accepted panel validation_result_v1.error_count != 0")
    if panel_manifest.get("status") != "SUCCESS":
        errors.append("accepted panel manifest.status != SUCCESS")
    if contract.get("accepted_panel_verdict") != "GO_FOR_BOUNDED_CAUSAL_PANEL_USE":
        errors.append("accepted panel verdict is not GO_FOR_BOUNDED_CAUSAL_PANEL_USE")
    if contract.get("accepted_panel_status") != "PASS":
        errors.append("config does not require accepted panel PASS")
    pinned = contract.get("accepted_panel_csv_sha256")
    actual = raw_file_sha256(panel_path)
    if not pinned or actual != pinned:
        errors.append("panel CSV sha256 does not match config pinned hash")
    if actual and panel_manifest.get("panel_csv_sha256") and panel_manifest["panel_csv_sha256"] != actual:
        errors.append("panel CSV sha256 disagrees with accepted panel manifest")
    pinned_manifest = contract.get("accepted_panel_manifest_sha256")
    if pinned_manifest and raw_file_sha256(panel_manifest_path) != pinned_manifest:
        errors.append("panel manifest sha256 differs from config-bound hash")
    pinned_valres = contract.get("accepted_panel_validation_result_sha256")
    if pinned_valres and raw_file_sha256(panel_validation_path) != pinned_valres:
        errors.append("panel validation result sha256 differs from config-bound hash")
    pinned_lock = contract.get("accepted_panel_generation_4_lock_sha256")
    if pinned_lock and raw_file_sha256(panel_lock_path) != pinned_lock:
        errors.append("panel validator lock sha256 differs from config-bound hash")
    must_gen = contract.get("accepted_panel_lock_must_be_generation")
    if must_gen is not None and panel_lock.get("repair_generation") != must_gen:
        errors.append(
            f"panel validator lock generation {panel_lock.get('repair_generation')} != {must_gen}"
        )
    if panel_lock.get("validator_program_sha256") is None:
        errors.append("accepted panel validator lock missing validator_program_sha256")
    if panel_lock.get("validator_config_sha256") is None:
        errors.append("accepted panel validator lock missing validator_config_sha256")
    # count contracts
    expected_rows = contract.get("accepted_panel_expected_rows")
    expected_decisions = contract.get("accepted_panel_expected_decisions")
    if expected_rows is not None and panel_validation.get("row_count") != expected_rows:
        errors.append(
            f"panel validation row_count {panel_validation.get('row_count')} != expected {expected_rows}"
        )
    if expected_rows is not None and panel_manifest.get("row_count") != expected_rows:
        errors.append(
            f"panel manifest row_count {panel_manifest.get('row_count')} != expected {expected_rows}"
        )
    cov = panel_manifest.get("coverage", {}) or {}
    if expected_decisions is not None and cov.get("n_decision_times_expected") != expected_decisions:
        errors.append(
            f"panel decision count {cov.get('n_decision_times_expected')} != expected {expected_decisions}"
        )
    expected_dates = contract.get("accepted_panel_expected_event_dates")
    if expected_dates and sorted(panel_manifest.get("event_dates") or []) != sorted(expected_dates):
        errors.append("panel manifest event dates differ from config-bound contract")

    # ---- 2. Panel content sanity: thresholds, dates, labels ----
    threshold_fs = [float(t) for t in cfg["thresholds_f"]]
    panel = read_csv(panel_path)
    unique_dates = sorted({r["event_local_date"] for r in panel})
    if len(unique_dates) != len(cfg.get("event_dates_local", [])):
        errors.append("panel event-date count differs from config")
    label_max_by_date = {
        row["event_local_date"]: float(row["label_max_temp_f"]) for row in panel
    }
    # Per-threshold label constancy, derived from the continuous label rather
    # than the panel's three materialized diagnostic thresholds.
    label_constant = {}
    for thr in threshold_fs:
        vals = {1 if label >= thr else 0 for label in label_max_by_date.values()}
        label_constant[f"t{int(thr)}"] = (len(vals) == 1)

    # ---- 2b. Deduplication + repeated-threshold row consistency ----
    # Each (station, event_local_date, decision_time_utc, threshold_f) key must
    # be unique, and the threshold sub-rows of one decision must carry identical
    # features (no outcome metadata in X).
    group_cols = (
        tuple(cfg["leakage_gate"]["group_cols"]) + ("threshold_f",)
    )
    seen_keys: set[tuple] = set()
    n_dup = 0
    for r in panel:
        k = tuple(r.get(c, "") for c in group_cols)
        if k in seen_keys:
            n_dup += 1
        seen_keys.add(k)
    if n_dup:
        errors.append(f"{n_dup} duplicate (group_cols, threshold_f) panel keys")
    if len(panel) != 855:
        errors.append(f"panel row count {len(panel)} != expected 855")
    feature_names = [f for f in cfg["leakage_gate"]["feature_allowlist"]]
    decision_feats: dict[tuple, dict] = {}
    for r in panel:
        dkey = tuple(r.get(c, "") for c in cfg["leakage_gate"]["group_cols"])
        snap = decision_feats.setdefault(dkey, {})
        for name in feature_names:
            snap.setdefault(name, r.get(name, ""))
            if snap[name] != r.get(name, ""):
                errors.append(f"inconsistent repeated threshold feature {name} at {dkey}")
                break
        lab = r.get("label_max_temp_f", "")
        if "label_max" in snap and float(snap["label_max"]) != float(lab):
            errors.append(f"inconsistent label_max_temp_f at {dkey}")
        snap["label_max"] = lab

    # ---- 3. Splits: disjoint + strictly causal + expanding + holdout-once ----
    folds_cfg = cfg["walk_forward"]["folds"]
    date_rank = {d: i for i, d in enumerate(unique_dates)}
    used_test_dates: set[str] = set()
    for fold in folds_cfg:
        tr = set(fold["train_dates"])
        ca = set(fold["cal_dates"])
        te = set(fold["test_dates"])
        disjoint = not (tr & ca or tr & te or ca & te)
        if not disjoint:
            errors.append(f"fold {fold['fold_id']} train/cal/test not disjoint")
        # strictly causal by date order
        if tr and ca and te:
            mtr = max(date_rank[d] for d in tr)
            mca = max(date_rank[d] for d in ca)
            mnte = min(date_rank[d] for d in te)
            if not (mtr < mca < mnte):
                errors.append(f"fold {fold['fold_id']} not strictly causal (train<cal<test)")
        # expanding train across folds
        for d in te:
            if d in used_test_dates:
                errors.append(f"test date {d} appears in more than one fold")
            used_test_dates.add(d)
        # each fold must have non-empty train/cal/test
        if not (tr and ca and te):
            errors.append(f"fold {fold['fold_id']} has an empty train/cal/test set")
        test_start = min(
            datetime.fromisoformat(
                row["decision_time_utc"].replace("Z", "+00:00")
            ).astimezone(timezone.utc)
            for row in panel
            if row["event_local_date"] in te
        )
        for date in tr | ca:
            values = {
                row.get("label_available_at_utc", "")
                for row in panel
                if row["event_local_date"] == date
            }
            if len(values) != 1 or "" in values:
                errors.append(f"label availability missing/inconsistent for {date}")
                continue
            available = datetime.fromisoformat(
                next(iter(values)).replace("Z", "+00:00")
            ).astimezone(timezone.utc)
            if available > test_start:
                errors.append(f"fold {fold['fold_id']} uses unpublished label {date}")
    # read back fold manifests to confirm the same folds were materialised
    fm_folds = {fm.get("fold_id"): fm for fm in fold_manifests}
    for fold in folds_cfg:
        fm = fm_folds.get(fold["fold_id"])
        if fm is None:
            errors.append(f"fold manifest {fold['fold_id']} missing")
            continue
        if sorted(fm.get("train_dates", [])) != sorted(fold["train_dates"]):
            errors.append(f"fold manifest {fold['fold_id']} train dates mismatch")
        if sorted(fm.get("cal_dates", [])) != sorted(fold["cal_dates"]):
            errors.append(f"fold manifest {fold['fold_id']} cal dates mismatch")
        if sorted(fm.get("test_dates", [])) != sorted(fold["test_dates"]):
            errors.append(f"fold manifest {fold['fold_id']} test dates mismatch")
        if fm.get("preprocessor_fit_on") != "train_only":
            errors.append(f"fold manifest {fold['fold_id']}: preprocessing not train_only")
        if fm.get("model_fit_on") != "train_only":
            errors.append(f"fold manifest {fold['fold_id']}: model not train_only")
        if fm.get("calibrator_fit_on") != "calibration_only":
            errors.append(f"fold manifest {fold['fold_id']}: calibrator not calibration_only")
        if fm.get("predictions_on") != "test_only":
            errors.append(f"fold manifest {fold['fold_id']}: predictions not test_only")
        cal = fm.get("calibration", {})
        if cal.get("algorithm") != cfg["calibration"]["algorithm"]:
            errors.append(f"fold manifest {fold['fold_id']}: calibration algorithm mismatch")

    # ---- 4. Leakage / allowed columns in predictions ----
    allowed = set(cfg["leakage_gate"]["feature_allowlist"])
    label_col = cfg["leakage_gate"]["label_col"]
    pred_headers = set(pred_rows[0].keys()) if pred_rows else set()
    # forbidden: any column that is a raw price/outcome/strategy symbol.
    # Matching is on word boundaries (e.g. "ev" must not flag "event_local_date")
    # and explicit group/decision identifier columns are always permitted.
    forbidden_terms = (
        "price", "payout", "ev", "fee", "quote", "bid", "ask", "pnl",
        "contract", "ticker", "mid", "outcome", "strategy", "kalshi",
    )
    allowed_id_columns = {"station", "event_local_date", "decision_time_utc", "fold_id"}
    for col in pred_headers:
        if col in allowed_id_columns:
            continue
        if re.search(rf"\b(?:{'|'.join(forbidden_terms)})\b", col.lower()):
            errors.append(f"unauthorised column in predictions: {col}")
    # every survival label value column must be one of the declared threshold labels
    expected_value_cols = {f"y_ge_{int(t)}" for t in threshold_fs}
    missing_value_cols = expected_value_cols - pred_headers
    if missing_value_cols:
        errors.append(f"missing y_ge columns in predictions: {sorted(missing_value_cols)}")
    if label_col in pred_headers:
        errors.append("raw panel label column leaked into predictions")
    # ensure the model used no forbidden feature: fold-manifest feature list must be inside allowlist
    for fm in fold_manifests:
        feats = set(fm.get("model", {}).get("features", []))
        if not feats <= allowed:
            errors.append(
                f"fold manifest {fm.get('fold_id')} features not subset of allowlist"
            )

    # ---- 5. Distribution invariants per prediction row ----
    bracket_labels = cfg["brackets_f"]["labels"]
    bracket_cols = [f"prob_bracket_{b}" for b in bracket_labels]
    n_rows = len(pred_rows)
    n_valid_distributions = 0
    n_monotone_broken = 0
    n_bracket_sum_broken = 0
    for r in pred_rows:
        s_vals = [float(r.get(f"s_proba_ge_{int(t)}")) for t in threshold_fs]
        if any(v < 0.0 or v > 1.0 for v in s_vals):
            errors.append("survival probability out of [0,1]")
        if any(s_vals[index] + 1e-9 < s_vals[index + 1] for index in range(len(s_vals) - 1)):
            n_monotone_broken += 1
        b_vals = [float(r[b]) for b in bracket_cols]
        s = sum(b_vals)
        if abs(s - 1.0) > 1e-4:
            n_bracket_sum_broken += 1
        if any(v < 0.0 for v in b_vals):
            errors.append("negative bracket probability")
        n_valid_distributions += 1
    if n_monotone_broken or n_bracket_sum_broken:
        errors.append(
            f"{n_monotone_broken} monotone broken, {n_bracket_sum_broken} bracket-sum broken"
        )

    # ---- 6. Verdict gate ----
    gate = cfg["statistical_evaluation_gate"]
    min_dates = int(gate["min_unique_event_dates_for_statistical_evaluation"])
    variance_present = any(not v for v in label_constant.values())
    meaningful = (len(unique_dates) >= min_dates) and variance_present
    expected_verdict = (
        gate["verdict_when_gate_passes"] if meaningful else gate["verdict_when_gate_fails"]
    )
    got_verdict = verdict.get("verdict")
    if got_verdict != expected_verdict:
        errors.append(
            f"verdict mismatch: expected {expected_verdict}, got {got_verdict}"
        )
    if got_verdict != gate["verdict_when_gate_fails"]:
        errors.append("only the NO-GO_FOR_STATISTICAL_EVALUATION verdict is valid for this five-day sample")
    # model manifest status should not claim statistical support
    if manifest.get("verdict") != got_verdict:
        errors.append("model manifest verdict differs from verdict.json")

    # ---- 7. Metrics by held-out event date ----
    if not metrics:
        errors.append("no metrics_by_event_date entries")
    metric_dates = {m.get("event_local_date") for m in metrics}
    expected_test_dates = {d for fold in folds_cfg for d in fold["test_dates"]}
    if metric_dates != expected_test_dates:
        errors.append(f"metrics event dates {sorted(metric_dates)} != expected {sorted(expected_test_dates)}")
    for m in metrics:
        if "brier_brackets_multiclass" not in m:
            errors.append("metric missing brier_brackets_multiclass")

    # ---- 8. Determinism: model manifest program hash present ----
    if not manifest.get("program_raw_sha256"):
        errors.append("model manifest missing program hash")

    # ---- 8b. Effective-sample-size reporting (requirement 5) ----
    if manifest.get("n_decision_states") != 285:
        errors.append(f"model manifest n_decision_states != 285 (got {manifest.get('n_decision_states')})")
    if manifest.get("n_event_dates") != 5:
        errors.append("model manifest n_event_dates != 5")
    # unique held-out dates must exactly equal the configured test dates
    cfg_held_out = sorted({d for f in folds_cfg for d in f["test_dates"]})
    manifest_held_out = sorted(manifest.get("unique_held_out_dates") or [])
    if manifest_held_out != cfg_held_out:
        errors.append(f"model manifest unique_held_out_dates {manifest_held_out} != configured {cfg_held_out}")
    if manifest_held_out and len(manifest_held_out) != 2:
        errors.append(f"expected exactly 2 unique held-out dates, got {manifest_held_out}")
    if not manifest.get("repeated_measure_warning"):
        errors.append("model manifest missing repeated-measure warning")
    # fold_date_counts must equal the fold manifests
    fm_by_id = {fm.get("fold_id"): fm for fm in fold_manifests}
    for entry in manifest.get("fold_date_counts") or []:
        fid = entry.get("fold_id")
        fm = fm_by_id.get(fid)
        if fm is None:
            errors.append(f"manifest fold_date_counts references unknown fold {fid}")
            continue
        got = {
            "train": entry.get("n_train_decisions"),
            "cal": entry.get("n_cal_decisions"),
            "test": entry.get("n_test_decisions"),
        }
        exp = {
            "train": fm.get("train_decisions"),
            "cal": fm.get("cal_decisions"),
            "test": fm.get("test_decisions"),
        }
        for part, g, e in zip(("train", "cal", "test"), got.values(), exp.values()):
            if g != e:
                errors.append(f"manifest fold_date_counts {fid} {part} {g} != fold_manifest {e}")

    # ---- 9. Validator lock integrity ----
    lock_path = out_dir / cfg["outputs"]["validator_lock_json"]
    lock = load_json(lock_path)
    lock_status = "absent"
    if not lock:
        errors.append("validator lock absent")
    else:
        lock_status = "checked"
        checks = [
            ("validator_program_sha256", SCRIPTS / "validate_intraday_probability_model_v1.py"),
            ("validator_config_sha256", config_path),
            ("validator_test_sha256", ROOT / "tests/test_intraday_probability_walkforward_v1.py"),
            ("train_program_sha256", SCRIPTS / "train_intraday_probability_model_v1.py"),
        ]
        for key, path in checks:
            pinned = lock.get(key)
            if not pinned:
                errors.append(f"lock missing {key}")
                continue
            if raw_file_sha256(path) != pinned:
                errors.append(f"lock hash mismatch for {key} ({path.name})")

    return {
        "schema_version": 1,
        "model_id": cfg.get("model_id"),
        "status": "PASS" if not errors else "FAIL",
        "error_count": len(errors),
        "errors": errors,
        "row_count": n_rows,
        "unique_event_dates": len(unique_dates),
        "prediction_distributions_checked": n_valid_distributions,
        "n_monotone_broken": n_monotone_broken,
        "n_bracket_sum_broken": n_bracket_sum_broken,
        "label_constant_per_threshold": label_constant,
        "expected_verdict": expected_verdict,
        "got_verdict": got_verdict,
        "lock_status": lock_status,
        "n_decision_states": 285,
        "unique_held_out_dates": manifest_held_out,
        "fold_date_counts_checked": len(manifest.get("fold_date_counts") or []),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument("--panel", type=Path, default=DEFAULT_PANEL)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUT)
    args = parser.parse_args()
    result = run_validation(args.config, args.panel, args.output_dir)
    result_path = args.output_dir / "validation_result_v1.json"
    result_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = result_path.with_name(result_path.name + ".tmp")
    tmp.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    import os

    os.replace(tmp, result_path)
    print(json.dumps(result, indent=2))
    return 0 if result["status"] == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
