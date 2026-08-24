"""Independent validator for the walk-forward KLAX probability model V1.

Standard-library-only (plus numpy), deliberately decoupled from the training
program: it does NOT import any function from
``train_intraday_probability_model_v1``. Every checkable invariant is
re-derived directly from the accepted causal panel, the model config, and the
model's own output artifacts, and every *probabilistic* number is recomputed
independently rather than trusted from strings.

**What the validator independently recomputes** (not hash-bound):

* Preprocessing statistics (per-feature train-fold median / mean / std and the
  resulting transforms) are recomputed from the panel's train-date rows only and
  compared to the fold-manifest state.
* Raw survival probabilities for calibration and test decisions are
  reconstructed from the panel's feature values plus the fold-manifest's stored
  ``beta``/``bias`` and standardization state.
* The calibration is re-fitted by a *local* PAV implementation using the
  calibration-fold rows only; the resulting centers/values/fallback flags are
  compared to the stored fold-manifest calibration state and then used to
  reconstruct the final test survival and bracket probabilities.
* Every ``y_ge_*`` label is re-derived from the accepted panel's
  ``label_max_temp_f``; the train-only climatology baseline is recomputed per
  fold/threshold; the deterministic consensus baseline is recomputed from each
  test decision's ``consensus_remaining_max_f``.
* The exact expected prediction key set ``(fold_id, station, event_local_date,
  decision_time_utc)`` is derived from the accepted panel plus the configured
  folds and required to equal the predictions CSV's keys exactly (no
  duplicates, no omissions, no reassigned decisions, exact row count, exact
  fold/date assignment).
* The fail-closed five-day scope gate (``current_scope_forces_no_go``) is
  enforced: this V1 config MUST emit NO-GO_FOR_STATISTICAL_EVALUATION
  regardless of the number of dates present, never GO.
* ``bracket_probs_sum`` must equal 1.0 AND the recomputed sum of the bracket
  probability columns on every row.

**What is only hash-bound (not independently re-derived)** — stated honestly:

* The model coefficients themselves: the validator does NOT re-run the
  trainer's gradient-descent optimizer, so it does not independently *prove*
  the model fit. It reconstructs the raw model probabilities from the bound
  stored ``beta``/``bias`` state and verifies the predictions are exactly those
  produced by that bound state; it does not claim to have re-derived the
  coefficients.

Exits 0 on PASS, 1 on FAIL (fail-nonzero for adversarial tampering).
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import os
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np

ROOT = Path(__file__).resolve().parent.parent.parent
SCRIPTS = ROOT / "scripts/research"
DEFAULT_CONFIG = ROOT / "configs/intraday_probability_model_v1.json"
DEFAULT_PANEL = (
    ROOT
    / "data/processed/intraday_probability_panel_v1/panel_KLAX_2026-06-15_2026-06-19.csv"
)
DEFAULT_OUT = ROOT / "reports/research/intraday_probability_model_v1"

# Survival/bracket values in the CSV are rounded to 6 dp by the trainer; the
# validator recomputes them from the bound stored state and tolerates the
# 6-dp rounding plus any last-bit float drift.
PROBA_ABS_TOL = 1e-5
STAT_ABS_TOL = 1e-6
SUM_ABS_TOL = 1e-4
_NAN_TOKENS = {"", "NaN", "nan", "None", "null"}


def raw_file_sha256(path: Path) -> str:
    if not path.is_file():
        return ""
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def object_sha256(value: Any) -> str:
    payload = (
        json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
        + "\n"
    ).encode("ascii")
    return hashlib.sha256(payload).hexdigest()


def load_json(path: Path):
    if not path.is_file():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def read_csv(path: Path) -> list[dict[str, str]]:
    with open(path, "r", encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def _to_float(value: Any) -> float | None:
    if value is None:
        return None
    text = str(value).strip()
    if text in _NAN_TOKENS:
        return None
    try:
        return float(text)
    except ValueError:
        return None


def _as_utc(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(timezone.utc)


def _round6(value: float) -> float:
    return round(float(value), 6)


# ---------------------------------------------------------------------------
# Decision-frame derivation from the accepted panel (identical grouping to the
# trainer: one record per (station, event_local_date, decision_time_utc), with
# threshold sub-rows collapsed onto a single feature vector).
# ---------------------------------------------------------------------------
def build_panel_decisions(
    panel: list[dict[str, Any]], feature_names: list[str]
) -> list[dict[str, Any]]:
    """Collapse the threshold-pivoted panel into one record per decision.

    Returns a list of dicts carrying station / event_local_date /
    decision_time_utc, the date's label_max_temp_f, and the (threshold-
    independent) feature values. Repeated threshold sub-rows for one decision
    are REQUIRED to carry identical features.
    """
    by_key: dict[tuple[str, str, str], dict[str, Any]] = {}
    for r in panel:
        key = (r["station"], r["event_local_date"], r["decision_time_utc"])
        rec = by_key.setdefault(
            key,
            {
                "station": r["station"],
                "event_local_date": r["event_local_date"],
                "decision_time_utc": r["decision_time_utc"],
            },
        )
        rec["label_max_temp_f"] = _to_float(r["label_max_temp_f"])
        for name in feature_names:
            val = _to_float(r.get(name))
            if name not in rec:
                rec[name] = val
            elif (rec[name] is None) != (val is None) or (
                rec[name] is not None and abs(float(rec[name]) - float(val)) > 1e-12
            ):
                raise ValueError(f"inconsistent repeated-threshold feature {name} at {key}")
    return [by_key[k] for k in sorted(by_key)]


# ---------------------------------------------------------------------------
# Independent preprocessing recomputation (train rows only)
# ---------------------------------------------------------------------------
def train_preprocessing(records: list[dict[str, Any]], features: list[str]) -> dict:
    """Recompute the fold's train-only standardization/median exactly as the
    trainer does (median of finite train values, mean, population std)."""
    mean: dict[str, float] = {}
    std: dict[str, float] = {}
    med: dict[str, float] = {}
    for f in features:
        finite = []
        for rec in records:
            v = rec.get(f)
            if v is not None and v == v:  # nan-safe
                finite.append(float(v))
        if not finite:
            med[f] = 0.0
            mean[f] = 0.0
            std[f] = 1.0
            continue
        arr = sorted(finite)
        n = len(arr)
        med_v = arr[n // 2] if n % 2 else 0.5 * (arr[n // 2 - 1] + arr[n // 2])
        mu = sum(finite) / n
        var = sum((v - mu) ** 2 for v in finite) / n
        sd = math.sqrt(var) if var > 0 else 1.0
        med[f] = med_v
        mean[f] = mu
        std[f] = sd if sd > 0 else 1.0
    rec_std = {}
    for f in features:
        rec_std[f] = 1.0 if std[f] == 1.0 else std[f]
    return {"features": list(features), "mean": mean, "std": rec_std, "med": med}


def transform_features(
    records: list[dict[str, Any]], features: list[str], pp: dict
) -> np.ndarray:
    """Standardize + median-impute using the bound preprocessor state."""
    n = len(records)
    X = np.zeros((n, len(features)), dtype=float)
    mean = pp["mean"]
    std = pp["std"]
    med = pp["med"]
    for i, rec in enumerate(records):
        for j, f in enumerate(features):
            v = rec.get(f)
            if v is None or v != v:
                v = med.get(f, 0.0)
            z = (float(v) - float(mean.get(f, 0.0))) / float(
                max(std.get(f, 1.0), 1e-300)
            )
            X[i, j] = z
    return X


# ---------------------------------------------------------------------------
# Independent raw-survival reconstruction from bound beta/bias
# ---------------------------------------------------------------------------
def predict_raw_survival(
    X: np.ndarray, beta: list[float], bias: float, thresholds: list[float], scale: float
) -> np.ndarray:
    """Reconstruct S(t) = 1 - sigmoid((t - m_i)/scale), m_i = X@beta + bias.

    Matches the trainer's monotone-threshold-logistic shared-location model.
    """
    b = np.asarray(beta, dtype=float)
    m = X @ b + bias
    thr = np.asarray(thresholds, dtype=float)
    z = np.clip((thr[None, :] - m[:, None]) / scale, -40.0, 40.0)
    S = 1.0 - 1.0 / (1.0 + np.exp(-z))
    return S


def survival_to_brackets(S: np.ndarray) -> np.ndarray:
    """Telescoping-difference bracket probabilities (row-normalized to 1)."""
    T = S.shape[1]
    out = np.zeros((S.shape[0], T + 1), dtype=float)
    for i in range(S.shape[0]):
        out[i, 0] = max(0.0, 1.0 - float(S[i, 0]))
        for j in range(1, T):
            out[i, j] = max(0.0, float(S[i, j - 1]) - float(S[i, j]))
        out[i, T] = max(0.0, float(S[i, T - 1]))
        total = float(out[i].sum())
        if total > 0:
            out[i] = out[i] / total
    return out


# ---------------------------------------------------------------------------
# Local PAV isotonic calibration (own implementation, trainer not imported)
# ---------------------------------------------------------------------------
def _fit_isotonic_1d(x_vals: list[float], y_vals: list[float]):
    """Pool-adjacent-violators isotonic regression.

    Returns (centers, step_values). Deterministic for a fixed input; mirrors the
    trainer's PAV so that refit state is comparable.
    """
    points = sorted(zip(x_vals, y_vals), key=lambda p: p[0])
    xs = [p[0] for p in points]
    ys = [p[1] for p in points]
    blocks_x: list[list[float]] = [[x] for x in xs]
    blocks_y: list[list[float]] = [[y] for y in ys]
    changed = True
    while changed:
        changed = False
        for i in range(len(blocks_x) - 1):
            m0 = sum(blocks_y[i]) / len(blocks_y[i])
            m1 = sum(blocks_y[i + 1]) / len(blocks_y[i + 1])
            if m0 > m1 + 1e-12:
                blocks_x[i] = blocks_x[i] + blocks_x[i + 1]
                blocks_y[i] = blocks_y[i] + blocks_y[i + 1]
                del blocks_x[i + 1]
                del blocks_y[i + 1]
                changed = True
                break
    centers = [sum(blkx) / len(blkx) for blkx in blocks_x]
    values = [sum(blky) / len(blky) for blky in blocks_y]
    return centers, values


def _apply_isotonic_1d(x: float, centers: list[float], values: list[float]) -> float:
    if not centers:
        return x
    if x <= centers[0]:
        return values[0]
    if x >= centers[-1]:
        return values[-1]
    for i in range(len(centers) - 1):
        if centers[i] <= x <= centers[i + 1]:
            c0, c1 = centers[i], centers[i + 1]
            v0, v1 = values[i], values[i + 1]
            if c1 == c0:
                return v0
            return v0 + (x - c0) / (c1 - c0) * (v1 - v0)
    return values[-1]


def refit_calibration(
    raw_S: np.ndarray, y: np.ndarray, thresholds: list[float]
) -> dict[str, Any]:
    """Re-fit per-threshold isotonic survival calibration from cal rows only.

    Mirrors the trainer's degenerate/insufficient-variance identity fallback:
    a threshold falls back to identity when raw survival has <2 distinct values
    (rounded to 6 dp) OR the label has <2 distinct values.
    """
    T = raw_S.shape[1]
    centers: list[list[float]] = []
    values: list[list[float]] = []
    fallback_used: list[bool] = []
    for t in range(T):
        xs = [float(raw_S[i, t]) for i in range(raw_S.shape[0])]
        ys = [float(y[i, t]) for i in range(raw_S.shape[0])]
        if len(set(round(v, 6) for v in xs)) < 2 or len(set(int(v) for v in ys)) < 2:
            centers.append([])
            values.append([])
            fallback_used.append(True)
            continue
        c, v = _fit_isotonic_1d(xs, ys)
        centers.append(c)
        values.append(v)
        fallback_used.append(False)
    return {"centers": centers, "values": values, "fallback_used": fallback_used}


def apply_calibration(raw_S: np.ndarray, cal: dict[str, Any]) -> np.ndarray:
    """Apply the (re)fitted calibration state, projecting to monotone survival."""
    out = np.zeros_like(raw_S)
    centers = cal["centers"]
    values = cal["values"]
    for t in range(raw_S.shape[1]):
        for i in range(raw_S.shape[0]):
            if t >= len(centers) or not centers[t]:
                out[i, t] = float(raw_S[i, t])
            else:
                out[i, t] = _apply_isotonic_1d(float(raw_S[i, t]), centers[t], values[t])
    out = np.clip(out, 0.0, 1.0)
    for i in range(out.shape[0]):
        for t in range(1, out.shape[1]):
            out[i, t] = min(out[i, t], out[i, t - 1])
    return out


def _close(a: float, b: float, tol: float) -> bool:
    return abs(float(a) - float(b)) <= tol


def _compare_fitted_calibration(
    refit: dict[str, Any],
    stored: dict[str, Any],
    errors: list[str],
    fold_id: Any,
    n_cal_samples: int,
) -> None:
    n_t = len(refit["fallback_used"])
    stored_centers = stored.get("centers")
    stored_values = stored.get("values")
    stored_fallbacks = stored.get("fallback_to_identity_per_threshold")
    if not isinstance(stored_centers, list) or len(stored_centers) != n_t:
        errors.append(
            f"fold {fold_id}: calibration centers threshold count mismatch"
        )
        return
    if not isinstance(stored_values, list) or len(stored_values) != n_t:
        errors.append(
            f"fold {fold_id}: calibration values threshold count mismatch"
        )
        return
    if not isinstance(stored_fallbacks, list) or len(stored_fallbacks) != n_t:
        errors.append(
            f"fold {fold_id}: calibration fallback threshold count mismatch"
        )
        return
    expected_any_fallback = any(refit["fallback_used"])
    if stored.get("any_fallback_to_identity") is not expected_any_fallback:
        errors.append(
            f"fold {fold_id}: calibration any_fallback_to_identity mismatch"
        )
    # n_cal_samples must equal the number of calibration-fold decisions used
    sto_n = stored.get("n_cal_samples")
    if sto_n is None:
        errors.append(f"fold {fold_id}: calibration missing n_cal_samples")
    elif int(sto_n) != n_cal_samples:
        errors.append(
            f"fold {fold_id}: calibration n_cal_samples {sto_n} != derived {n_cal_samples}"
        )
    for t in range(n_t):
        ref_fb = refit["fallback_used"][t]
        sto_fb = bool(stored_fallbacks[t])
        if ref_fb != sto_fb:
            errors.append(
                f"fold {fold_id} threshold {t}: validator fallback={ref_fb} "
                f"!= stored fallback={sto_fb}"
            )
        # Identity fallback has no fitted PAV payload. Reject hidden state even
        # though it is not used to construct predictions.
        if ref_fb:
            if stored_centers[t] or stored_values[t]:
                errors.append(
                    f"fold {fold_id} threshold {t}: identity fallback has non-empty PAV state"
                )
        elif not sto_fb:
            ref_c = refit["centers"][t]
            ref_v = refit["values"][t]
            sto_c = stored_centers[t]
            sto_v = stored_values[t]
            if len(ref_c) != len(sto_c) or len(ref_v) != len(sto_v):
                errors.append(
                    f"fold {fold_id} threshold {t}: PAV segment count mismatch "
                    f"({len(ref_c)} vs {len(sto_c)})"
                )
                continue
            for a, b in zip(ref_c, sto_c):
                if not _close(a, b, STAT_ABS_TOL):
                    errors.append(
                        f"fold {fold_id} threshold {t}: PAV center mismatch "
                        f"{a:.8f} vs {b:.8f}"
                    )
                    break
            for a, b in zip(ref_v, sto_v):
                if not _close(a, b, STAT_ABS_TOL):
                    errors.append(
                        f"fold {fold_id} threshold {t}: PAV value mismatch "
                        f"{a:.8f} vs {b:.8f}"
                    )
                    break


# ---------------------------------------------------------------------------
# Main validation
# ---------------------------------------------------------------------------
def run_validation(config_path: Path, panel_path: Path, out_dir: Path) -> dict[str, Any]:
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

    # ---- 2. Panel content sanity + feature allowlist ----
    threshold_fs = [float(t) for t in cfg["thresholds_f"]]
    panel = read_csv(panel_path)
    unique_dates = sorted({r["event_local_date"] for r in panel})
    if len(unique_dates) != len(cfg.get("event_dates_local", [])):
        errors.append("panel event-date count differs from config")
    group_cols = tuple(cfg["leakage_gate"]["group_cols"]) + ("threshold_f",)
    seen_keys: set[tuple] = set()
    n_dup = 0
    for r in panel:
        k = tuple(r.get(c, "") for c in group_cols)
        if k in seen_keys:
            n_dup += 1
        seen_keys.add(k)
    if n_dup:
        errors.append(f"{n_dup} duplicate (group_cols, threshold_f) panel keys")
    feature_names = [f for f in cfg["leakage_gate"]["feature_allowlist"]]
    if len(panel) != int(contract.get("accepted_panel_expected_rows", 855)):
        errors.append(f"panel row count {len(panel)} != expected {contract.get('accepted_panel_expected_rows')}")

    # ---- 3. Independent decision frame + exact prediction key set (finding 1) ----
    try:
        decisions = build_panel_decisions(panel, feature_names)
    except ValueError as e:
        decisions = []
        errors.append(f"panel decision-frame inconsistency: {e}")
    decision_labels = {d["event_local_date"]: float(d["label_max_temp_f"]) for d in decisions}
    # labeled per date must be consistent across the date's decisions
    per_date_labels: dict[str, set] = {}
    for d in decisions:
        per_date_labels.setdefault(d["event_local_date"], set()).add(float(d["label_max_temp_f"]))
    for date, vals in per_date_labels.items():
        if len(vals) != 1:
            errors.append(f"inconsistent label_max_temp_f across decisions for {date}: {vals}")
    n_panel_decisions = len(decisions)

    folds_cfg = cfg["walk_forward"]["folds"]

    # expected prediction keys: for each fold, every decision whose event date is
    # in that fold's test dates, tagged with the fold id.
    expected_keys: set[tuple] = set()
    fold_for_date: dict[str, int] = {}
    for fold in folds_cfg:
        for d in fold["test_dates"]:
            fold_for_date[d] = fold["fold_id"]
    for d in decisions:
        date = d["event_local_date"]
        if date not in fold_for_date:
            continue  # not a held-out test decision
        expected_keys.add((int(fold_for_date[date]), d["station"], d["event_local_date"], d["decision_time_utc"]))

    actual_keys: set[tuple] = set()
    actual_key_seen: set[tuple] = set()
    n_csv_duplicate_keys = 0
    for r in pred_rows:
        k = (
            _parse_fold_id(r["fold_id"]),
            r["station"],
            r["event_local_date"],
            r["decision_time_utc"],
        )
        actual_keys.add(k)
        if k in actual_key_seen:
            n_csv_duplicate_keys += 1
        actual_key_seen.add(k)
    if n_csv_duplicate_keys:
        errors.append(f"{n_csv_duplicate_keys} duplicate prediction-key rows in CSV")
    if actual_keys != expected_keys:
        missing = expected_keys - actual_keys
        extra = actual_keys - expected_keys
        errors.append(
            f"prediction key set mismatch: {len(missing)} missing, {len(extra)} extra"
        )
    expected_key_count = len(expected_keys)
    if len(actual_keys) != expected_key_count:
        errors.append(f"prediction row count {len(actual_keys)} != expected {expected_key_count}")
    # exact fold/date assignment: every (date,decision) must belong to the fold
    # whose test_dates contain it, and each date used in a test must appear.
    date_to_fold: dict[str, int] = {}
    for fold in folds_cfg:
        for d in fold["test_dates"]:
            if d in date_to_fold and date_to_fold[d] != fold["fold_id"]:
                errors.append(f"test date {d} assigned to >1 fold")
            date_to_fold[d] = fold["fold_id"]
    expected_test_dates = set(date_to_fold)
    used_test_dates = {r["event_local_date"] for r in pred_rows}
    if used_test_dates != expected_test_dates:
        errors.append(
            f"CSV test event dates {sorted(used_test_dates)} != configured {sorted(expected_test_dates)}"
        )
    # row-level fold/date assignment check
    for r in pred_rows:
        if date_to_fold.get(r["event_local_date"]) != _parse_fold_id(r["fold_id"]):
            errors.append(
                f"row {r['event_local_date']}/{r['decision_time_utc']}: fold {r['fold_id']} "
                f"does not match configured test-date fold"
            )

    # ---- 4. Independent y_ge / climatology / consensus baseline (finding 2) ----
    bracket_labels = cfg["brackets_f"]["labels"]
    bracket_cols = [f"prob_bracket_{b}" for b in bracket_labels]
    n_y_ge_mismatch = 0
    n_bracket_mismatch = 0
    n_bracket_sum_violation = 0
    n_baseline_clim_mismatch = 0
    n_baseline_cons_mismatch = 0
    n_monotone_broken = 0
    n_proba_oob = 0
    n_proba_reconstruct_mismatch = 0

    # Fold manifests keyed by fold id, with the precomputed climatology per fold.
    fm_by_id = {fm.get("fold_id"): fm for fm in fold_manifests}
    fold_climatology: dict[Any, list[float]] = {}

    # --- 4a. recompute per-fold climatology from train decisions only ---
    for fold in folds_cfg:
        tr_records = [d for d in decisions if d["event_local_date"] in fold["train_dates"]]
        n_tr = len(tr_records)
        if n_tr == 0:
            errors.append(f"fold {fold['fold_id']}: empty train set")
            fold_climatology[fold["fold_id"]] = [0.0] * len(threshold_fs)
            continue
        clim = []
        for thr in threshold_fs:
            cnt = sum(1 for d in tr_records if float(d["label_max_temp_f"]) >= thr)
            clim.append(cnt / n_tr)
        fold_climatology[fold["fold_id"]] = clim

    # --- 4b. per-fold independent model+calibration reconstruction (finding 3) ---
    scale = float(cfg["model"]["scale_degf"])
    reconstruct_failed = False
    for fold in folds_cfg:
        fid = fold["fold_id"]
        fm = fm_by_id.get(fid)
        if fm is None:
            errors.append(f"fold manifest {fid} missing")
            continue
        model_state = fm.get("model", {})
        stored_beta = model_state.get("beta")
        stored_bias = model_state.get("bias")
        stored_std = model_state.get("standardization", {})
        stored_features = model_state.get("features", [])
        if not stored_features:
            errors.append(f"fold {fid}: manifest missing feature list")
        if stored_beta is None or stored_bias is None or not stored_std:
            errors.append(f"fold {fid}: manifest missing model beta/bias/standardization")
            continue
        if set(stored_features) != set(feature_names):
            errors.append(f"fold {fid}: manifest features != config allowlist")
        cal_state = fm.get("calibration", {})

        tr_records = [d for d in decisions if d["event_local_date"] in fold["train_dates"]]
        ca_records = [d for d in decisions if d["event_local_date"] in fold["cal_dates"]]
        te_records = [d for d in decisions if d["event_local_date"] in fold["test_dates"]]

        # preprocessing recompute + compare
        pp = train_preprocessing(tr_records, list(stored_features))
        for f in stored_features:
            if not _close(pp["mean"][f], stored_std["mean"][f], STAT_ABS_TOL):
                errors.append(f"fold {fid} feature {f}: train mean mismatch {pp['mean'][f]:.9f} vs {stored_std['mean'][f]:.9f}")
            if not _close(pp["std"][f], stored_std["std"][f], STAT_ABS_TOL):
                errors.append(f"fold {fid} feature {f}: train std mismatch {pp['std'][f]:.9f} vs {stored_std['std'][f]:.9f}")
            if not _close(pp["med"][f], stored_std["med"][f], STAT_ABS_TOL):
                errors.append(f"fold {fid} feature {f}: train median mismatch {pp['med'][f]:.9f} vs {stored_std['med'][f]:.9f}")

        X_ca = transform_features(ca_records, list(stored_features), pp)
        X_te = transform_features(te_records, list(stored_features), pp)

        # raw survival from bound beta/bias
        S_ca_raw = predict_raw_survival(X_ca, stored_beta, float(stored_bias), threshold_fs, scale)
        S_te_raw = predict_raw_survival(X_te, stored_beta, float(stored_bias), threshold_fs, scale)

        # refit calibration from cal dates only (validator's own PAV)
        y_ca = np.array(
            [[1.0 if float(d["label_max_temp_f"]) >= t else 0.0 for t in threshold_fs] for d in ca_records],
            dtype=float,
        )
        refit = refit_calibration(S_ca_raw, y_ca, threshold_fs)
        _compare_fitted_calibration(refit, cal_state, errors, fid, n_cal_samples=len(ca_records))

        # final test survival from validator's refit calibration
        S_te = apply_calibration(S_te_raw, refit)
        brackets_te = survival_to_brackets(S_te)

        te_by_key = {(d["station"], d["event_local_date"], d["decision_time_utc"]): d for d in te_records}
        # map CSV rows of this fold to the reconstructed matrices
        rows_idx = [r for r in pred_rows if r["fold_id"] == str(fid)]
        for pos, r in enumerate(rows_idx):
            key = (r["station"], r["event_local_date"], r["decision_time_utc"])
            rec = te_by_key.get(key)
            rec_pos = next((i for i, d in enumerate(te_records) if (d["station"], d["event_local_date"], d["decision_time_utc"]) == key), None)
            if rec is None or rec_pos is None:
                reconstruct_failed = True
                continue
            # compare every s_proba_ge_* with the independently reconstructed value
            for t_idx, thr in enumerate(threshold_fs):
                recon = float(S_te[rec_pos, t_idx])
                csv_val = float(r[f"s_proba_ge_{int(thr)}"])
                if abs(recon - csv_val) > PROBA_ABS_TOL:
                    n_proba_reconstruct_mismatch += 1
                    if n_proba_reconstruct_mismatch <= 3:
                        errors.append(
                            f"fold {fid} {key}: reconstructed s_proba_ge_{int(thr)}={recon:.6f} "
                            f"!= CSV {csv_val:.6f}"
                        )
                # independently derived label
                y_derived = 1.0 if float(rec["label_max_temp_f"]) >= thr else 0.0
                y_csv = float(r[f"y_ge_{int(thr)}"])
                if abs(y_derived - y_csv) > 1e-12:
                    n_y_ge_mismatch += 1
                    if n_y_ge_mismatch <= 3:
                        errors.append(f"fold {fid} {key}: y_ge_{int(thr)} CSV={y_csv} != derived={y_derived}")
                # bounds on reconstructed survival
                if recon < -1e-9 or recon > 1.0 + 1e-9:
                    n_proba_oob += 1
            if n_proba_reconstruct_mismatch > 3:
                errors.append(f"fold {fid}: {n_proba_reconstruct_mismatch} reconstructed survival mismatches (truncated)")
            # monotonicity of reconstructed survival
            s_vals = [float(S_te[rec_pos, t]) for t in range(len(threshold_fs))]
            if any(s_vals[i] + 1e-9 < s_vals[i + 1] for i in range(len(s_vals) - 1)):
                n_monotone_broken += 1
            # brackets: compare every prob_bracket_* with reconstructed
            for b_idx, bcol in enumerate(bracket_cols):
                recon_b = float(brackets_te[rec_pos, b_idx])
                csv_b = float(r[bcol])
                if abs(recon_b - csv_b) > PROBA_ABS_TOL:
                    n_bracket_mismatch += 1
                    if n_bracket_mismatch <= 3:
                        errors.append(f"fold {fid} {key}: reconstructed {bcol}={recon_b:.6f} != CSV {csv_b:.6f}")
            # bracket_probs_sum (finding 7): ==1 and == sum of bracket columns
            csv_sum_col = float(r.get("bracket_probs_sum", "nan"))
            recomputed_sum = sum(float(r[b]) for b in bracket_cols)
            if abs(csv_sum_col - 1.0) > SUM_ABS_TOL or abs(recomputed_sum - 1.0) > SUM_ABS_TOL:
                n_bracket_sum_violation += 1
            if abs(csv_sum_col - recomputed_sum) > SUM_ABS_TOL:
                n_bracket_sum_violation += 1
            # climatology baseline
            clim = fold_climatology[fid]
            for t_idx, thr in enumerate(threshold_fs):
                exp_clim = round(clim[t_idx], 6)
                csv_clim = float(r[f"baseline_clim_s_{int(thr)}"])
                if abs(exp_clim - csv_clim) > SUM_ABS_TOL:
                    n_baseline_clim_mismatch += 1
                    if n_baseline_clim_mismatch <= 3:
                        errors.append(f"fold {fid} {key}: baseline_clim_s_{int(thr)} CSV={csv_clim} != derived={exp_clim}")
                # consensus baseline from this decision's consensus_remaining_max_f
                cons = float(rec.get("consensus_remaining_max_f"))
                exp_cons = 1.0 if cons >= thr else 0.0
                csv_cons = float(r[f"baseline_cons_s_{int(thr)}"])
                if abs(exp_cons - csv_cons) > 1e-12:
                    n_baseline_cons_mismatch += 1
                    if n_baseline_cons_mismatch <= 3:
                        errors.append(f"fold {fid} {key}: baseline_cons_s_{int(thr)} CSV={csv_cons} != derived={exp_cons}")

    summary_checks = {}
    if reconstruct_failed:
        summary_checks["reconstruct_failed_rows"] = True
        errors.append("some prediction rows could not be matched to a reconstructed fold matrix")
    if n_y_ge_mismatch:
        summary_checks["y_ge_mismatch"] = n_y_ge_mismatch
        errors.append(f"{n_y_ge_mismatch} y_ge label value mismatches vs panel labels")
    if n_proba_reconstruct_mismatch:
        summary_checks["proba_reconstruct_mismatch"] = n_proba_reconstruct_mismatch
        errors.append(f"{n_proba_reconstruct_mismatch} reconstructed survival mismatches vs CSV")
    if n_bracket_mismatch:
        summary_checks["bracket_reconstruct_mismatch"] = n_bracket_mismatch
        errors.append(f"{n_bracket_mismatch} reconstructed bracket mismatches vs CSV")
    if n_baseline_clim_mismatch:
        summary_checks["baseline_clim_mismatch"] = n_baseline_clim_mismatch
        errors.append(f"{n_baseline_clim_mismatch} climatology-baseline mismatches vs CSV")
    if n_baseline_cons_mismatch:
        summary_checks["baseline_cons_mismatch"] = n_baseline_cons_mismatch
        errors.append(f"{n_baseline_cons_mismatch} consensus-baseline mismatches vs CSV")
    if n_bracket_sum_violation:
        summary_checks["bracket_sum_violation"] = n_bracket_sum_violation
        errors.append(f"{n_bracket_sum_violation} bracket_probs_sum violations (must ==1 and == bracket sum)")
    if n_monotone_broken:
        errors.append(f"{n_monotone_broken} reconstructed rows non-monotone")
    if n_proba_oob:
        errors.append(f"{n_proba_oob} reconstructed survival out of [0,1]")

    # ---- 5. Fold-manifest split/lineage consistency ----
    used_test_dates_for_folds: set[str] = set()
    for fold in folds_cfg:
        tr = set(fold["train_dates"])
        ca = set(fold["cal_dates"])
        te = set(fold["test_dates"])
        if not (tr and ca and te):
            errors.append(f"fold {fold['fold_id']} has an empty train/cal/test set")
        disjoint = not (tr & ca or tr & te or ca & te)
        if not disjoint:
            errors.append(f"fold {fold['fold_id']} train/cal/test not disjoint")
        if tr and ca and te:
            mtr = max(unique_dates.index(d) for d in tr)
            mca = max(unique_dates.index(d) for d in ca)
            mnte = min(unique_dates.index(d) for d in te)
            if not (mtr < mca < mnte):
                errors.append(f"fold {fold['fold_id']} not strictly causal (train<cal<test)")
        for d in te:
            if d in used_test_dates_for_folds:
                errors.append(f"test date {d} appears in more than one fold")
            used_test_dates_for_folds.add(d)
        fm = fm_by_id.get(fold["fold_id"])
        if fm is None:
            errors.append(f"fold manifest {fold['fold_id']} missing")
            continue
        if sorted(fm.get("train_dates", [])) != sorted(list(tr)):
            errors.append(f"fold manifest {fold['fold_id']} train dates mismatch")
        if sorted(fm.get("cal_dates", [])) != sorted(list(ca)):
            errors.append(f"fold manifest {fold['fold_id']} cal dates mismatch")
        if sorted(fm.get("test_dates", [])) != sorted(list(te)):
            errors.append(f"fold manifest {fold['fold_id']} test dates mismatch")
        if fm.get("preprocessor_fit_on") != "train_only":
            errors.append(f"fold manifest {fold['fold_id']}: preprocessing not train_only")
        if fm.get("model_fit_on") != "train_only":
            errors.append(f"fold manifest {fold['fold_id']}: model not train_only")
        if fm.get("calibrator_fit_on") != "calibration_only":
            errors.append(f"fold manifest {fold['fold_id']}: calibrator not calibration_only")
        if fm.get("predictions_on") != "test_only":
            errors.append(f"fold manifest {fold['fold_id']}: predictions not test_only")
        if fm.get("calibration", {}).get("algorithm") != cfg["calibration"]["algorithm"]:
            errors.append(f"fold manifest {fold['fold_id']}: calibration algorithm mismatch")

    # ---- 6. Leakage / allowed columns in predictions ----
    allowed = set(cfg["leakage_gate"]["feature_allowlist"])
    label_col = cfg["leakage_gate"]["label_col"]
    pred_headers = set(pred_rows[0].keys()) if pred_rows else set()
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
    expected_value_cols = {f"y_ge_{int(t)}" for t in threshold_fs}
    missing_value_cols = expected_value_cols - pred_headers
    if missing_value_cols:
        errors.append(f"missing y_ge columns in predictions: {sorted(missing_value_cols)}")
    if label_col in pred_headers:
        errors.append("raw panel label column leaked into predictions")
    for fm in fold_manifests:
        feats = set(fm.get("model", {}).get("features", []))
        if not feats <= allowed:
            errors.append(f"fold manifest {fm.get('fold_id')} features not subset of allowlist")

    # ---- 7. Per-row distribution invariants (independent of reconstruction) ----
    n_rows = len(pred_rows)
    n_dist_violations = 0
    for r in pred_rows:
        s_vals = [float(r.get(f"s_proba_ge_{int(t)}")) for t in threshold_fs]
        if any(v < -1e-9 or v > 1.0 + 1e-9 for v in s_vals):
            n_dist_violations += 1
        if any(s_vals[i] + 1e-9 < s_vals[i + 1] for i in range(len(s_vals) - 1)):
            n_monotone_broken += 1
        b_vals = [float(r[b]) for b in bracket_cols]
        if any(v < -1e-9 for v in b_vals):
            n_dist_violations += 1
    if n_dist_violations:
        errors.append(f"{n_dist_violations} rows with probabilities out of [0,1] or negative brackets")
    if n_monotone_broken:
        errors.append(f"{n_monotone_broken} rows with non-monotone survival")

    # ---- 8. Model-manifest SHA-256 bindings (finding 4) ----
    expected_manifest_lineage = {
        "config_canonical_sha256": object_sha256(cfg),
        "program_raw_sha256": raw_file_sha256(
            SCRIPTS / "train_intraday_probability_model_v1.py"
        ),
        "panel_csv_sha256": actual,
    }
    for key, expected in expected_manifest_lineage.items():
        if manifest.get(key) != expected:
            errors.append(f"model manifest lineage mismatch for {key}")

    bind = manifest.get("sha256_bindings", {}) or {}
    bind_targets = {
        "predictions_csv": cfg["outputs"]["predictions_csv"],
        "fold_manifests_json": cfg["outputs"]["fold_manifest_json"],
        "metrics_json": cfg["outputs"]["metrics_json"],
        "verdict_json": cfg["outputs"]["verdict_json"],
    }
    for key, fname in bind_targets.items():
        pinned = bind.get(key)
        if not pinned:
            errors.append(f"model manifest missing sha256_binding for {key}")
            continue
        if raw_file_sha256(out_dir / fname) != pinned:
            errors.append(f"model manifest sha256 binding mismatch for {key}")

    # ---- 9. Verdict gate + fail-closed scope gate (finding 6) ----
    gate = cfg["statistical_evaluation_gate"]
    guardrails = cfg.get("scope_guardrails", {}) or {}
    scope_forces_no_go = bool(guardrails.get("current_scope_forces_no_go", False))
    label_constant = {}
    for thr in threshold_fs:
        vals = {1.0 if label >= thr else 0.0 for label in decision_labels.values()}
        label_constant[f"t{int(thr)}"] = len(vals) == 1
    varying_threshold_count = sum(not v for v in label_constant.values())
    variance_present = varying_threshold_count > 0
    min_dates = int(gate["min_unique_event_dates_for_statistical_evaluation"])
    meaningful = (len(unique_dates) >= min_dates) and variance_present
    if scope_forces_no_go or not meaningful:
        expected_verdict = gate["verdict_when_gate_fails"]
    else:
        expected_verdict = gate["verdict_when_gate_passes"]
    got_verdict = verdict.get("verdict")
    if got_verdict != expected_verdict:
        errors.append(f"verdict mismatch: expected {expected_verdict}, got {got_verdict}")
    if got_verdict != gate["verdict_when_gate_fails"]:
        errors.append("only the NO-GO_FOR_STATISTICAL_EVALUATION verdict is valid for this five-day scope")
    if scope_forces_no_go and manifest.get("verdict") != gate["verdict_when_gate_fails"]:
        errors.append("scope forces NO-GO but model manifest verdict is not NO-GO")
    if manifest.get("verdict") != got_verdict:
        errors.append("model manifest verdict differs from verdict.json")
    # manifest gate_probe must confirm scope-forces-no-go when config says so
    mgp = manifest.get("gate_probe", {}) or {}
    if mgp.get("current_scope_forces_no_go") is not None and mgp.get("current_scope_forces_no_go") != scope_forces_no_go:
        errors.append("model manifest gate_probe.current_scope_forces_no_go disagrees with config")
    if mgp.get("requires_historical_panel_acceptance") != bool(guardrails.get("requires_historical_panel_acceptance", False)):
        errors.append("model manifest gate_probe.requires_historical_panel_acceptance disagrees with config")
    if manifest.get("scope_guardrails", {}).get("current_scope_forces_no_go") != scope_forces_no_go:
        errors.append("model manifest scope_guardrails.current_scope_forces_no_go disagrees with config")

    # ---- 10. Metrics by held-out event date ----
    if not metrics:
        errors.append("no metrics_by_event_date entries")
    metric_dates = {m.get("event_local_date") for m in metrics}
    if metric_dates != expected_test_dates:
        errors.append(f"metrics event dates {sorted(metric_dates)} != expected {sorted(expected_test_dates)}")
    for m in metrics:
        if "brier_brackets_multiclass" not in m:
            errors.append("metric missing brier_brackets_multiclass")

    # ---- 11. Effective-sample-size reporting ----
    manifest_held_out = sorted(manifest.get("unique_held_out_dates") or [])
    if manifest_held_out != sorted(expected_test_dates):
        errors.append(f"model manifest unique_held_out_dates {manifest_held_out} != configured {sorted(expected_test_dates)}")
    if not manifest.get("repeated_measure_warning"):
        errors.append("model manifest missing repeated-measure warning")
    if not manifest.get("program_raw_sha256"):
        errors.append("model manifest missing program hash")
    if int(manifest.get("n_decision_states", 0) or 0) != n_panel_decisions:
        errors.append(f"model manifest n_decision_states {manifest.get('n_decision_states')} != panel {n_panel_decisions}")
    # fold_date_counts must equal the fold manifests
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
            "train": len([d for d in decisions if d["event_local_date"] in (fm.get("train_dates") or [])]),
            "cal": len([d for d in decisions if d["event_local_date"] in (fm.get("cal_dates") or [])]),
            "test": len([d for d in decisions if d["event_local_date"] in (fm.get("test_dates") or [])]),
        }
        for part, g, e in zip(("train", "cal", "test"), got.values(), exp.values()):
            if g != e:
                errors.append(f"manifest fold_date_counts {fid} {part} {g} != derived {e}")

    # ---- 12. Validator lock integrity ----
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
        "expected_prediction_key_count": expected_key_count,
        "prediction_keys_exact": actual_keys == expected_keys,
        "unique_event_dates": len(unique_dates),
        "prediction_distributions_checked": n_rows,
        "n_monotone_broken": n_monotone_broken,
        "n_proba_reconstruct_mismatch": n_proba_reconstruct_mismatch,
        "n_bracket_reconstruct_mismatch": n_bracket_mismatch,
        "n_y_ge_mismatch": n_y_ge_mismatch,
        "n_baseline_clim_mismatch": n_baseline_clim_mismatch,
        "n_baseline_cons_mismatch": n_baseline_cons_mismatch,
        "n_bracket_sum_violation": n_bracket_sum_violation,
        "label_constant_per_threshold": label_constant,
        "scope_forces_no_go": scope_forces_no_go,
        "expected_verdict": expected_verdict,
        "got_verdict": got_verdict,
        "lock_status": lock_status,
        "n_decision_states": n_panel_decisions,
        "unique_held_out_dates": manifest_held_out,
        "fold_date_counts_checked": len(manifest.get("fold_date_counts") or []),
    }


def _parse_fold_id(value: Any) -> int:
    try:
        return int(str(value))
    except (TypeError, ValueError):
        return -1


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
    with open(tmp, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(json.dumps(result, indent=2) + "\n")
    os.replace(tmp, result_path)
    print(json.dumps(result, indent=2))
    return 0 if result["status"] == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
