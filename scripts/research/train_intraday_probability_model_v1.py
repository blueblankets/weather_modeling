"""Walk-forward KLAX probability model V1 (component 3 of the intraday pipeline).

Weather-only probability model over the daily maximum temperature at KLAX,
built ONLY from the accepted causal panel (``intraday_probability_panel_v1``)
and its manifest. Predicts a proper per-decision-time distribution over daily
max temperature, encoded as monotone survival probabilities
``S(t) = P(Tmax >= t)`` at every integer threshold from 40 through 110 degF
and equivalent one-degree temperature probabilities that sum exactly to one.

Honest-scope guardrails enforced here and re-checked by the independent
validator:

* **Panel refusal gate** -- the panel manifest, panel validator lock, and
  panel validation result are read and cross-checked. If the accepted panel
  status is not ``PASS``, or hashes do not match the pinned values in the
  config, the run refuses (nonzero exit) before any fitting.
* **Walk-forward splits** -- folds are grouped by event local date, disjoint
  across train / calibration / test within every fold, with train earlier
  than calibration earlier than test (strictly causal, expanding train).
  Split rules are never weakened.
* **No leakage** -- only the config allowlist of weather+observation features
  is used; every preprocessing transform (standardization mean/std, median
  impute, missing indicators) is fitted on the training rows of each fold
  only, then applied to calibration and test rows with the stored transform.
* **Proper distribution** -- a single shared latent location ``m_i`` drives a
  monotone threshold-logistic survival curve; bracket probabilities are
  telescoping differences of ``S`` and therefore sum to exactly one.
* **Calibration separation** -- an isotonic calibrator is fitted on the
  calibration fold only and applied to the test fold only.
* **Statistical-evaluation gate** -- with only 5 event dates and a label that
  is constant per threshold across the accepted sample, no disjoint split can
  expose label variance; the honest verdict ``NO-GO_FOR_STATISTICAL_EVALUATION``
  is emitted while the pipeline is still proven end-to-end on the strictly
  causal minimal folds above.
* **No market work** -- no PnL, EV, fees, quotes, or strategy. No Kalshi
  prices, contracts, or outcomes are read.

Run (from the repository root)::

    .\\.venv\\Scripts\\python.exe scripts/research/train_intraday_probability_model_v1.py \
        --config configs/intraday_probability_model_v1.json \
        --panel data/processed/intraday_probability_panel_v1/panel_KLAX_2026-06-15_2026-06-19.csv \
        --output-dir reports/research/intraday_probability_model_v1
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np

ROOT = Path(__file__).resolve().parent.parent.parent
DEFAULT_CONFIG = ROOT / "configs/intraday_probability_model_v1.json"
DEFAULT_PANEL = (
    ROOT
    / "data/processed/intraday_probability_panel_v1/panel_KLAX_2026-06-15_2026-06-19.csv"
)
DEFAULT_OUTPUT = ROOT / "reports/research/intraday_probability_model_v1"


# ---------------------------------------------------------------------------
# Hashing / atomic write helpers
# ---------------------------------------------------------------------------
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


def atomic_write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    with open(tmp, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)
    os.replace(tmp, path)


def atomic_write_json(path: Path, value: Any) -> None:
    atomic_write_text(path, json.dumps(value, indent=2) + "\n")


def utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_utc(value: str) -> datetime:
    text = value[:-1] + "+00:00" if value.endswith("Z") else value
    parsed = datetime.fromisoformat(text)
    if parsed.tzinfo is None:
        raise ValueError(f"timestamp lacks timezone: {value}")
    return parsed.astimezone(timezone.utc)


# ---------------------------------------------------------------------------
# Panel gate (refuse unless accepted panel hashes/status pass)
# ---------------------------------------------------------------------------
def load_json(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def run_panel_gate(cfg: dict[str, Any], panel_path: Path, errors: list[str]) -> None:
    """Refuse (collect errors) unless the accepted causal panel gate passes.

    Fails closed on: any mismatch between live bytes and the hash-bound contract
    (panel CSV, manifest, validation result, generation-4 validator lock), a
    missing / non-PASS validation or manifest status, wrong row/decision/date
    counts, or any mutation of the bound evidence.
    """
    ro = ROOT
    panel_contract = cfg.get("panel_contract", {})
    manifest_path = ro / "data/processed/intraday_probability_panel_v1/panel_manifest.json"
    lock_path = ro / "reports/research/intraday_probability_panel_v1/validator_lock_v1.json"
    validation_path = ro / "reports/research/intraday_probability_panel_v1/validation_result_v1.json"
    manifest = load_json(manifest_path)
    lock = load_json(lock_path)
    validation = load_json(validation_path)

    if not manifest:
        errors.append("panel manifest missing or unreadable")
    if validation.get("status") != "PASS":
        errors.append("panel validation_result.status != PASS")
    if validation.get("error_count") not in (0, "0"):
        errors.append("panel validation_result error_count != 0")
    if manifest.get("status") != "SUCCESS":
        errors.append("panel manifest status != SUCCESS")
    if panel_contract.get("accepted_panel_status") != "PASS":
        errors.append("config expects accepted_panel_status PASS but config disagrees")
    if panel_contract.get("accepted_panel_verdict") != "GO_FOR_BOUNDED_CAUSAL_PANEL_USE":
        errors.append("accepted panel verdict is not GO_FOR_BOUNDED_CAUSAL_PANEL_USE")

    # Bind exact panel bytes.
    pinned_csv = panel_contract.get("accepted_panel_csv_sha256")
    actual_csv = raw_file_sha256(panel_path)
    if not pinned_csv:
        errors.append("config missing accepted_panel_csv_sha256")
    elif actual_csv != pinned_csv:
        errors.append(f"panel CSV sha256 mismatch pinned={pinned_csv} actual={actual_csv}")
    manifest_csv = manifest.get("panel_csv_sha256") or ""
    if actual_csv and manifest_csv and manifest_csv != actual_csv:
        errors.append("panel CSV sha256 disagrees with panel manifest")

    # Bind manifest bytes.
    pinned_manifest = panel_contract.get("accepted_panel_manifest_sha256")
    actual_manifest = raw_file_sha256(manifest_path)
    if pinned_manifest and actual_manifest != pinned_manifest:
        errors.append("panel manifest sha256 mismatch vs config-bound hash")
    if not actual_manifest:
        errors.append("cannot hash panel manifest")

    # Bind validation-result bytes.
    pinned_validation = panel_contract.get("accepted_panel_validation_result_sha256")
    actual_validation = raw_file_sha256(validation_path)
    if pinned_validation and actual_validation != pinned_validation:
        errors.append("panel validation result sha256 mismatch vs config-bound hash")
    if not actual_validation:
        errors.append("cannot hash panel validation result")

    # Bind generation-4 validator lock bytes and require generation 4.
    must_gen = panel_contract.get("accepted_panel_lock_must_be_generation")
    if must_gen is not None and lock.get("repair_generation") != must_gen:
        errors.append(
            f"panel validator lock repair_generation={lock.get('repair_generation')} "
            f"!= required {must_gen}"
        )
    if lock.get("validator_program_sha256") is None:
        errors.append("panel validator lock missing validator_program_sha256")
    if lock.get("validator_config_sha256") is None:
        errors.append("panel validator lock missing validator_config_sha256")
    pinned_lock = panel_contract.get("accepted_panel_generation_4_lock_sha256")
    actual_lock = raw_file_sha256(lock_path)
    if pinned_lock and actual_lock != pinned_lock:
        errors.append("panel validator lock sha256 mismatch vs config-bound hash")
    if not actual_lock:
        errors.append("cannot hash panel validator lock")

    # Count/sanity checks: rows, decisions, event dates.
    expected_rows = panel_contract.get("accepted_panel_expected_rows")
    expected_decisions = panel_contract.get("accepted_panel_expected_decisions")
    expected_dates = panel_contract.get("accepted_panel_expected_event_dates")
    validation_rows = validation.get("row_count")
    manifest_rows = manifest.get("row_count")
    if expected_rows is not None and validation_rows != expected_rows:
        errors.append(f"panel validation row_count {validation_rows} != expected {expected_rows}")
    if expected_rows is not None and manifest_rows != expected_rows:
        errors.append(f"panel manifest row_count {manifest_rows} != expected {expected_rows}")
    manifest_decisions = None
    cov = manifest.get("coverage", {}) or {}
    if cov.get("n_decision_times_expected") is not None:
        manifest_decisions = cov.get("n_decision_times_expected")
    if expected_decisions is not None and manifest_decisions != expected_decisions:
        errors.append(
            f"panel manifest decision count {manifest_decisions} != expected {expected_decisions}"
        )
    manifest_dates = manifest.get("event_dates") or []
    if expected_dates and sorted(manifest_dates) != sorted(expected_dates):
        errors.append("panel manifest event dates differ from config-bound contract")


# ---------------------------------------------------------------------------
# Data loading (nan-aware)
# ---------------------------------------------------------------------------
_NAN_TOKENS = {"", "NaN", "nan", "None", "null"}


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


def load_panel(path: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    with open(path, "r", encoding="utf-8", newline="") as handle:
        import csv

        for raw in csv.DictReader(handle):
            row: dict[str, Any] = {}
            for key, value in raw.items():
                if key in (
                    "event_local_date",
                    "decision_time_utc",
                    "station",
                    "label_available_at_utc",
                    "label_authoritative_for_kalshi",
                    "label_proxy_reason",
                    "label_settlement_source",
                ):
                    row[key] = value
                elif key == "threshold_f":
                    row[key] = _to_float(value)
                elif key in ("y_ge_threshold",):
                    v = _to_float(value)
                    row[key] = 1 if v == 1 else (0 if v == 0 else None)
                else:
                    row[key] = _to_float(value)
            rows.append(row)
    return rows


# ---------------------------------------------------------------------------
# Leakage gate
# ---------------------------------------------------------------------------
def run_leakage_gate(
    cfg: dict[str, Any], panel: list[dict[str, Any]], errors: list[str]
) -> list[str]:
    """Return the allowlisted feature columns actually present in the panel."""
    gate = cfg["leakage_gate"]
    allowlist = list(gate["feature_allowlist"])
    if len(panel) == 0:
        errors.append("empty panel")
        return []

    colset = set(panel[0].keys())
    # reject forbidden exact
    for forbidden in gate["forbidden_exact"]:
        if forbidden in colset:
            # forbidden exact is about using them as features; not an error to exist
            pass
        if forbidden in allowlist:
            errors.append(f"forbidden feature {forbidden} appears in allowlist")
    # reject any allowlist entry that is actually a label or provenance
    label_col = gate["label_col"]
    for name in allowlist:
        if name == label_col:
            errors.append(f"label column {name} cannot be a feature")
        if any(name.endswith(suf) for suf in gate["forbidden_suffixes"]):
            errors.append(f"forbidden feature {name} (suffix match) in allowlist")

    # only keep allowed features that exist as columns
    features = [f for f in allowlist if f in colset and f != label_col]
    missing_feats = [f for f in allowlist if f not in colset and f != label_col]
    if missing_feats:
        # not fatal: skip absent allowlist features, but note them
        pass
    return features


# ---------------------------------------------------------------------------
# Duplicate / date-group checks
# ---------------------------------------------------------------------------
def run_duplicate_and_group_checks(
    cfg: dict[str, Any], panel: list[dict[str, Any]], errors: list[str]
) -> int:
    group_cols = tuple(cfg["leakage_gate"]["group_cols"]) + ("threshold_f",)
    seen: set[Any] = set()
    dup = 0
    for row in panel:
        key = tuple(row[c] for c in group_cols)
        if key in seen:
            dup += 1
        seen.add(key)
    if dup:
        errors.append(f"{dup} duplicate (group_cols, threshold_f) panel keys")
    unique_dates = sorted({row["event_local_date"] for row in panel})
    return len(unique_dates)


# ---------------------------------------------------------------------------
# Deterministic preprocessing fitted on a training fold only
# ---------------------------------------------------------------------------
class FoldPreprocessor:
    """Standardises + median-imputes numeric features using TRAIN rows only."""

    def __init__(self, features: list[str], cfg: dict[str, Any]) -> None:
        self.features = features
        self.cfg = cfg
        self.mean: dict[str, float] = {}
        self.std: dict[str, float] = {}
        self.med: dict[str, float] = {}

    def fit(self, df: list[dict[str, Any]]) -> "FoldPreprocessor":
        for f in self.features:
            values = [r[f] for r in df if r.get(f) is not None]
            finite = [v for v in values if v == v]  # nan-safe (v==v is False for nan)
            if not finite:
                self.med[f] = 0.0
                self.mean[f] = 0.0
                self.std[f] = 1.0
                continue
            arr = sorted(finite)
            n = len(arr)
            med = arr[n // 2] if n % 2 else 0.5 * (arr[n // 2 - 1] + arr[n // 2])
            self.med[f] = med
            mu = sum(finite) / n
            var = sum((v - mu) ** 2 for v in finite) / n
            sd = math.sqrt(var) if var > 0 else 1.0
            self.mean[f] = mu
            self.std[f] = sd if sd > 0 else 1.0
        return self

    def transform_row(self, row: dict[str, Any]) -> list[float]:
        vec = []
        for f in self.features:
            v = row.get(f)
            if v is None or v != v:  # missing
                v = self.med[f]
            z = (v - self.mean[f]) / self.std[f]
            vec.append(z)
        return vec

    def vectorize(self, rows: list[dict[str, Any]]) -> np.ndarray:
        n = len(rows)
        X = np.zeros((n, len(self.features)))
        for i, row in enumerate(rows):
            X[i] = np.array(self.transform_row(row), dtype=float)
        return X

    def to_dict(self) -> dict[str, Any]:
        return {
            "features": self.features,
            "mean": self.mean,
            "std": self.std,
            "med": self.med,
        }


# ---------------------------------------------------------------------------
# Monotone threshold-logistic shared-location model
# ---------------------------------------------------------------------------
def logistic(z: float) -> float:
    if z >= 0:
        return 1.0 / (1.0 + math.exp(-z))
    e = math.exp(z)
    return e / (1.0 + e)


def predict_survival(
    X: np.ndarray, beta: np.ndarray, bias: float, thresholds: list[float], scale: float
) -> np.ndarray:
    """Return S (n x T): survival at each threshold for each row.

    S(t) = 1 - sigmoid((t - m_i)/scale), with m_i = X@beta + bias.
    """
    m = X @ beta + bias
    out = np.zeros((X.shape[0], len(thresholds)))
    for i in range(X.shape[0]):
        mi = float(m[i])
        for t_idx, thr in enumerate(thresholds):
            z = (thr - mi) / scale
            out[i, t_idx] = 1.0 - logistic(z)
    return out


def fit_monotone_logistic(
    X: np.ndarray,
    y: np.ndarray,  # n x T binary matrix
    thresholds: list[float],
    scale: float,
    l2: float,
    grad_steps: int,
    lr: float,
    seed: int,
) -> tuple[np.ndarray, float]:
    """Full-batch GD on penalised BCE for the shared-location monotone model.

    Objective (convex in (beta,bias)):
        L = -mean_{i,t} [ y_it*log(S_t(x_i)) + (1-y_it)*log(1-S_t(x_i)) ] + (l2/2)||beta||^2
    No minibatch shuffling -> deterministic for a fixed seed (seed kept for the
    record and for any tie-breaking).
    """
    n_feat = X.shape[1]
    beta = np.zeros(n_feat, dtype=float)
    bias = 0.0
    labels = np.asarray(y, dtype=float)
    n = X.shape[0]
    thr = np.asarray(thresholds, dtype=float)

    for _ in range(grad_steps):
        m = X @ beta + bias  # (n,)
        # S_ij = 1 - sigmoid((t_j - m_i)/scale)
        z = np.clip((thr[None, :] - m[:, None]) / scale, -40.0, 40.0)
        S = 1.0 - 1.0 / (1.0 + np.exp(-z))
        S = np.clip(S, 1e-9, 1 - 1e-9)
        # dL/dz = (1 - y)*S - ... for S=1-sig(z): dS/dz = -sig'(z); d sig/dz = sig(1-sig)
        # dL/dS = -(y/S) + (1-y)/(1-S)
        # dL/dz = dL/dS * dS/dz = dL/dS * (-sig'(z))
        dsig = S * (1.0 - S)  # = derivative of sigmoid wrt z since S=1-sig
        dLdS = -(labels / S) + (1.0 - labels) / (1.0 - S)
        dLdz = dLdS * (-dsig)  # dS/dz = -dsig
        dLdm = np.sum(dLdz * (-1.0 / scale), axis=1)  # dz/dm = -1/scale
        denominator = n * len(thresholds)
        g_beta = (X.T @ dLdm) / denominator + l2 * beta
        g_bias = float(np.sum(dLdm) / denominator)
        beta -= lr * g_beta
        bias -= lr * g_bias
    return beta, bias


# ---------------------------------------------------------------------------
# Isotonic calibration (fit on calibration fold only)
# ---------------------------------------------------------------------------
def fit_isotonic_1d(x_vals: list[float], y_vals: list[float]) -> tuple[list[float], list[float]]:
    """PAV isotonic regression. Returns (train_x_sorted_centers, step_values)."""
    points = sorted(zip(x_vals, y_vals), key=lambda p: p[0])
    xs = [p[0] for p in points]
    ys = [p[1] for p in points]
    # pool adjacent violators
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


def apply_isotonic_1d(x: float, centers: list[float], values: list[float]) -> float:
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
            frac = (x - c0) / (c1 - c0)
            return v0 + frac * (v1 - v0)
    return values[-1]


class IsotonicSurvivalCalibrator:
    """Fits isotonic per-threshold on raw S using calibration-fold labels only."""

    def __init__(self, fallback_is_identity: bool) -> None:
        self.fallback_is_identity = fallback_is_identity
        self.centers: list[list[float]] = []
        self.values: list[list[float]] = []
        self.fallback_used: list[bool] = []

    def fit(self, raw_S: np.ndarray, y: np.ndarray, thresholds: list[float]) -> "IsotonicSurvivalCalibrator":
        T = raw_S.shape[1]
        self.centers, self.values, self.fallback_used = [], [], []
        for t in range(T):
            xs = [float(raw_S[i, t]) for i in range(raw_S.shape[0])]
            ys = [float(y[i, t]) for i in range(raw_S.shape[0])]
            # dedupe degenerate
            if len(set(round(v, 6) for v in xs)) < 2 or len(set(int(v) for v in ys)) < 2:
                # trivial: no variance -> identity fallback
                self.centers.append([])
                self.values.append([])
                self.fallback_used.append(True)
                continue
            c, v = fit_isotonic_1d(xs, ys)
            self.centers.append(c)
            self.values.append(v)
            self.fallback_used.append(False)
        return self

    def transform(self, raw_S: np.ndarray) -> np.ndarray:
        out = np.zeros_like(raw_S)
        for t in range(raw_S.shape[1]):
            for i in range(raw_S.shape[0]):
                if not self.centers or t >= len(self.centers) or not self.centers[t]:
                    out[i, t] = float(raw_S[i, t])  # identity fallback
                else:
                    out[i, t] = apply_isotonic_1d(
                        float(raw_S[i, t]), self.centers[t], self.values[t]
                    )
        # Independent threshold calibrators need not preserve survival order.
        # Project each row onto a non-increasing sequence before contract use.
        out = np.clip(out, 0.0, 1.0)
        for i in range(out.shape[0]):
            for t in range(1, out.shape[1]):
                out[i, t] = min(out[i, t], out[i, t - 1])
        return out


# ---------------------------------------------------------------------------
# Brackets (sum to one) and metrics
# ---------------------------------------------------------------------------
def survival_to_brackets(S: np.ndarray, thresholds: list[float]) -> np.ndarray:
    """Bracket probabilities via telescoping differences; rows sum to 1.

    brackets = [1 - S(t0), S(t0)-S(t1), ..., S(t_last), ] for thresholds ascending.
    Edges: (-inf, t0), [t0,t1), ..., [t_last, +inf).
    """
    T = S.shape[1]
    out = np.zeros((S.shape[0], T + 1))
    for i in range(S.shape[0]):
        out[i, 0] = max(0.0, 1.0 - float(S[i, 0]))
        for j in range(1, T):
            out[i, j] = max(0.0, float(S[i, j - 1]) - float(S[i, j]))
        out[i, T] = max(0.0, float(S[i, T - 1]))
        # renormalise to exactly 1 (guard against numeric drift)
        total = float(out[i].sum())
        if total > 0:
            out[i] = out[i] / total
    return out


def brier_multiclass(y_ohe: np.ndarray, p: np.ndarray) -> float:
    return float(np.mean(np.sum((p - y_ohe) ** 2, axis=1)))


def ece_binary(y: np.ndarray, p: np.ndarray, n_bins: int = 10) -> float:
    total = len(y)
    if total == 0:
        return 0.0
    bins = np.linspace(0.0, 1.0, n_bins + 1)
    ece = 0.0
    for i in range(n_bins):
        lo = bins[i]
        hi = bins[i + 1]
        if i < n_bins - 1:
            mask = (p >= lo) & (p < hi)
        else:
            mask = (p >= lo) & (p <= hi)
        if mask.sum() == 0:
            continue
        ece += (mask.sum() / total) * abs(float(np.mean(y[mask])) - float(np.mean(p[mask])))
    return float(ece)


def labels_to_ohe(y_mat: np.ndarray, thresholds: list[float]) -> np.ndarray:
    """Convert binary survival labels (n x T) to bracket one-hot (n x T+1)."""
    n, T = y_mat.shape
    out = np.zeros((n, T + 1))
    for i in range(n):
        # sequential: for threshold j, if y>=t_j then bracket index >= j
        k = 0
        for j in range(T):
            if y_mat[i, j] == 1:
                k = j + 1
        out[i, k] = 1.0
    return out


# ---------------------------------------------------------------------------
# Walk-forward split construction (strictly causal, disjoint, expanding)
# ---------------------------------------------------------------------------
def build_folds(cfg: dict[str, Any], unique_dates: list[str]) -> list[dict[str, Any]]:
    date_rank = {d: i for i, d in enumerate(unique_dates)}
    out = []
    for fold in cfg["walk_forward"]["folds"]:
        tr = fold["train_dates"]
        ca = fold["cal_dates"]
        te = fold["test_dates"]
        # strictly causal disjoint checks
        max_tr = max(date_rank[d] for d in tr)
        min_ca = min(date_rank[d] for d in ca)
        max_ca = max(date_rank[d] for d in ca)
        min_te = min(date_rank[d] for d in te)
        disjoint = (set(tr) & set(ca)) == set() and (set(tr) & set(te)) == set() and (
            set(ca) & set(te)
        ) == set()
        causal = max_tr < min_ca and max_ca < min_te
        out.append(
            {
                "fold_id": fold["fold_id"],
                "train_dates": tr,
                "cal_dates": ca,
                "test_dates": te,
                "disjoint": bool(disjoint),
                "strictly_causal": bool(causal),
            }
        )
    return out


def enforce_label_availability(
    folds: list[dict[str, Any]], panel: list[dict[str, Any]], errors: list[str]
) -> None:
    """Require every fitted label to have been published before test inference."""
    availability_by_date: dict[str, set[str]] = {}
    test_decisions_by_date: dict[str, list[datetime]] = {}
    for row in panel:
        date = row["event_local_date"]
        availability_by_date.setdefault(date, set()).add(row.get("label_available_at_utc", ""))
        test_decisions_by_date.setdefault(date, []).append(parse_utc(row["decision_time_utc"]))
    for date, values in availability_by_date.items():
        if len(values) != 1 or "" in values:
            errors.append(f"label availability is missing or inconsistent for {date}")
    for fold in folds:
        test_start = min(
            decision
            for date in fold["test_dates"]
            for decision in test_decisions_by_date.get(date, [])
        )
        for date in [*fold["train_dates"], *fold["cal_dates"]]:
            values = availability_by_date.get(date, set())
            if len(values) != 1 or "" in values:
                continue
            available_at = parse_utc(next(iter(values)))
            if available_at > test_start:
                errors.append(
                    f"fold {fold['fold_id']} uses {date} label at {available_at.isoformat()} "
                    f"after test begins {test_start.isoformat()}"
                )


# ---------------------------------------------------------------------------
# Metrics by held-out event date
# ---------------------------------------------------------------------------
def collect_event_metrics(
    date: str,
    y_mat: np.ndarray,
    S_cal: np.ndarray,
    brackets: np.ndarray,
    thresholds: list[float],
) -> dict[str, Any]:
    y_ohe = labels_to_ohe(y_mat, thresholds)
    n, T = y_mat.shape
    out: dict[str, Any] = {"event_local_date": date, "n_decisions": n}
    for t_idx, thr in enumerate(thresholds):
        out[f"brier_S{t_idx}_t{int(thr)}"] = float(
            np.mean((S_cal[:, t_idx] - y_mat[:, t_idx]) ** 2)
        )
        out[f"ece_S{t_idx}_t{int(thr)}"] = ece_binary(
            y_mat[:, t_idx], S_cal[:, t_idx]
        )
    out["brier_brackets_multiclass"] = brier_multiclass(y_ohe, brackets)
    return out


# ---------------------------------------------------------------------------
# Pipeline
# ---------------------------------------------------------------------------
def run_pipeline(
    cfg: dict[str, Any],
    panel: list[dict[str, Any]],
    out_dir: Path,
    panel_path: Path | None = None,
) -> dict[str, Any]:
    errors: list[str] = []
    if panel_path is None:
        panel_path = Path(DEFAULT_PANEL)

    # 1) leakage gate
    features = run_leakage_gate(cfg, panel, errors)

    # 2) duplicate / date-group checks
    _n_dates = run_duplicate_and_group_checks(cfg, panel, errors)
    unique_dates = sorted({row["event_local_date"] for row in panel})

    folds = build_folds(cfg, unique_dates)
    for fold in folds:
        if not fold["disjoint"] or not fold["strictly_causal"]:
            errors.append(f"fold {fold['fold_id']} not strictly causal/disjoint")
    enforce_label_availability(folds, panel, errors)

    if errors:
        return {"status": "REFUSED", "error_count": len(errors), "errors": errors}

    threshold_fs = [float(t) for t in cfg["thresholds_f"]]
    scale = float(cfg["model"]["scale_degf"])
    l2 = float(cfg["model"]["regularization_l2"])
    grad_steps = int(cfg["model"]["grad_steps"])
    lr = float(cfg["model"]["learning_rate"])
    seed = int(cfg["model"]["random_seed"])

    by_date: dict[str, list[dict[str, Any]]] = {}
    for row in panel:
        by_date.setdefault(row["event_local_date"], []).append(row)

    prediction_rows: list[dict[str, Any]] = []
    fold_manifests: list[dict[str, Any]] = []
    event_metrics: dict[str, list[dict[str, Any]]] = {}

    # Pivot the panel (one row per (decision, threshold)) into per-decision-time
    # records, each carrying a length-T label vector. Features do not depend on
    # the threshold, so any threshold sub-row supplies the feature values. The
    # repeated threshold rows for one decision are REQUIRED to carry identical
    # feature values (else the panel is inconsistent -> fatal).
    def build_decision_frame(dates: list[str]) -> list[dict[str, Any]]:
        by_key: dict[tuple[str, str, str], dict[str, Any]] = {}
        feature_names = [f for f in features if f != cfg["leakage_gate"]["label_col"]]
        for d in dates:
            for row in by_date[d]:
                key = (row["station"], d, row["decision_time_utc"])
                rec = by_key.setdefault(
                    key,
                    {"station": row["station"], "date": d, "decision": row["decision_time_utc"]},
                )
                if "feature_row" not in rec:
                    rec["feature_row"] = row
                else:
                    # every repeated threshold sub-row must have identical features
                    for name in feature_names:
                        if _to_float(rec["feature_row"].get(name)) != _to_float(row.get(name)):
                            raise ValueError(
                                f"inconsistent repeated threshold feature {name} for {key}"
                            )
                    for name in (
                        "label_authoritative_for_kalshi",
                        "label_proxy_reason",
                        "label_settlement_source",
                        "label_available_at_utc",
                    ):
                        if rec["feature_row"].get(name) != row.get(name):
                            raise ValueError(f"inconsistent repeated-threshold metadata {name} for {key}")
                label_max = float(row["label_max_temp_f"])
                if "label_max_temp_f" in rec and rec["label_max_temp_f"] != label_max:
                    raise ValueError(f"inconsistent label_max_temp_f for {key}")
                rec["label_max_temp_f"] = label_max
        out = []
        for key in sorted(by_key):
            rec = by_key[key]
            rec["y_vec"] = [
                1 if rec["label_max_temp_f"] >= threshold else 0
                for threshold in threshold_fs
            ]
            out.append(rec)
        return out

    def feature_matrix(records: list[dict[str, Any]], pp: FoldPreprocessor) -> np.ndarray:
        X = np.zeros((len(records), len(features)))
        for i, rec in enumerate(records):
            X[i] = np.array(pp.transform_row(rec["feature_row"]), dtype=float)
        return X

    def label_matrix(records: list[dict[str, Any]]) -> np.ndarray:
        return np.array([rec["y_vec"] for rec in records], dtype=float)

    for fold in folds:
        tr_dates = fold["train_dates"]
        ca_dates = fold["cal_dates"]
        te_dates = fold["test_dates"]

        tr_records = build_decision_frame(tr_dates)
        ca_records = build_decision_frame(ca_dates)
        te_records = build_decision_frame(te_dates)

        # preprocessing fit on TRAIN only
        pp = FoldPreprocessor(features, cfg).fit(
            [r["feature_row"] for r in tr_records]
        )
        X_tr = feature_matrix(tr_records, pp)
        X_ca = feature_matrix(ca_records, pp)
        X_te = feature_matrix(te_records, pp)

        y_tr = label_matrix(tr_records)
        y_ca = label_matrix(ca_records)
        y_te = label_matrix(te_records)

        # model fit on TRAIN only
        beta, bias = fit_monotone_logistic(
            X_tr, y_tr, threshold_fs, scale, l2, grad_steps, lr, seed
        )

        # Bind the model's *stored* state: beta/bias are persisted in the fold
        # manifest rounded to 6 dp. ALL downstream probabilities (calibration
        # fit, test survival, brackets) are recomputed from this stored rounded
        # state so the independent validator can bit-match the predictions by
        # recomputing purely from the manifest (standardization + beta/bias).
        stored_beta = [round(float(v), 6) for v in beta.tolist()]
        stored_bias = round(float(bias), 6)
        beta_r = np.array(stored_beta, dtype=float)
        bias_r = float(stored_bias)

        # calibration fit on CALIBRATION only, from the stored-model raw survival
        S_ca_raw = predict_survival(X_ca, beta_r, bias_r, threshold_fs, scale)
        calibrator = IsotonicSurvivalCalibrator(fallback_is_identity=True)
        calibrator.fit(S_ca_raw, y_ca, threshold_fs)

        # predict + calibrate on TEST only, from stored-model raw survival
        S_te_raw = predict_survival(X_te, beta_r, bias_r, threshold_fs, scale)
        S_te = calibrator.transform(S_te_raw)
        brackets_te = survival_to_brackets(S_te, threshold_fs)

        # baselines (fit on TRAIN, applied to TEST)
        clim = np.array([float(np.mean(y_tr[:, t])) for t in range(len(threshold_fs))])
        S_clim = np.tile(clim, (len(te_records), 1))

        consensus_te = np.array(
            [r["feature_row"]["consensus_remaining_max_f"] for r in te_records]
        )
        S_cons = np.array(
            [
                [1.0 if consensus_te[i] >= thr else 0.0 for thr in threshold_fs]
                for i in range(len(te_records))
            ]
        )

        # fold_manifest
        fold_manifests.append(
            {
                "fold_id": fold["fold_id"],
                "train_dates": tr_dates,
                "cal_dates": ca_dates,
                "test_dates": te_dates,
                "train_decisions": len(tr_records),
                "cal_decisions": len(ca_records),
                "test_decisions": len(te_records),
                "preprocessor_fit_on": "train_only",
                "model_fit_on": "train_only",
                "calibrator_fit_on": "calibration_only",
                "predictions_on": "test_only",
                "model": {
                    "beta": stored_beta,
                    "bias": stored_bias,
                    "features": features,
                    "standardization": pp.to_dict(),
                },
                "calibration": {
                    "algorithm": cfg["calibration"]["algorithm"],
                    "did_fit": True,
                    "fit_on": "calibration_only",
                    "n_cal_samples": len(ca_records),
                    "centers": [
                        [round(float(c), 8) for c in centers_for_t]
                        for centers_for_t in calibrator.centers
                    ],
                    "values": [
                        [round(float(v), 8) for v in values_for_t]
                        for values_for_t in calibrator.values
                    ],
                    "fallback_to_identity_per_threshold": calibrator.fallback_used,
                    "any_fallback_to_identity": any(calibrator.fallback_used),
                },
            }
        )

        # per-decision-time predictions (test only)
        for idx, rec in enumerate(te_records):
            pred = {
                "fold_id": fold["fold_id"],
                "station": rec["station"],
                "event_local_date": rec["date"],
                "decision_time_utc": rec["decision"],
            }
            for t_idx, thr in enumerate(threshold_fs):
                pred[f"s_proba_ge_{int(thr)}"] = round(float(S_te[idx, t_idx]), 6)
                pred[f"y_ge_{int(thr)}"] = int(rec["y_vec"][t_idx])
            for t_idx, thr in enumerate(threshold_fs):
                pred[f"baseline_clim_s_{int(thr)}"] = round(float(S_clim[idx, t_idx]), 6)
                pred[f"baseline_cons_s_{int(thr)}"] = round(float(S_cons[idx, t_idx]), 6)
            for b_idx, blabel in enumerate(cfg["brackets_f"]["labels"]):
                pred[f"prob_bracket_{blabel}"] = round(float(brackets_te[idx, b_idx]), 6)
            pred["bracket_probs_sum"] = round(float(brackets_te[idx].sum()), 6)
            prediction_rows.append(pred)

        # event metrics (grouped by held-out test date)
        for d in te_dates:
            sel = [i for i, r in enumerate(te_records) if r["date"] == d]
            if not sel:
                continue
            em = collect_event_metrics(
                d,
                y_te[sel],
                S_te[sel],
                brackets_te[sel],
                threshold_fs,
            )
            em["n_decisions"] = len(sel)
            em["fold_id"] = fold["fold_id"]
            event_metrics.setdefault(d, []).append(em)

    # ------------------------------------------------------------------
    # Statistical-evaluation gate (honest verdict)
    # ------------------------------------------------------------------
    gate = cfg["statistical_evaluation_gate"]
    min_dates = int(gate["min_unique_event_dates_for_statistical_evaluation"])
    # label variance probe (per threshold across the sample)
    label_constant: dict[str, bool] = {}
    label_by_date = {
        row["event_local_date"]: float(row["label_max_temp_f"]) for row in panel
    }
    for thr in threshold_fs:
        vals = {1 if label >= thr else 0 for label in label_by_date.values()}
        label_constant[f"t{int(thr)}"] = len(vals) == 1
    varying_threshold_count = sum(not value for value in label_constant.values())
    variance_present = varying_threshold_count > 0
    # honest gate: even though folds are causal, with constant labels the
    # test metrics are degenerate; we must NOT claim statistical validity.
    guardrails = cfg.get("scope_guardrails", {})
    # Fail-closed scope gate: this V1 config is a five-day mechanics smoke ONLY.
    # `current_scope_forces_no_go` pins the verdict to NO-GO regardless of the
    # number of dates present, so a future extra date can never silently flip
    # this smoke to GO. A later historical-model config will define the real
    # statistical gates with `current_scope_forces_no_go: false`.
    scope_forces_no_go = bool(guardrails.get("current_scope_forces_no_go", False))
    gate_probe = {
        "n_unique_event_dates": len(unique_dates),
        "min_dates_required": min_dates,
        "folds_all_strictly_causal": all(f["strictly_causal"] for f in folds),
        "label_constant_per_threshold": label_constant,
        "label_variance_present": variance_present,
        "varying_threshold_count": varying_threshold_count,
        "current_scope_forces_no_go": scope_forces_no_go,
        "requires_historical_panel_acceptance": bool(
            guardrails.get("requires_historical_panel_acceptance", False)
        ),
    }
    meaningful_split = (len(unique_dates) >= min_dates) and variance_present
    if scope_forces_no_go or not meaningful_split:
        verdict = gate["verdict_when_gate_fails"]
    else:
        verdict = gate["verdict_when_gate_passes"]

    # ------------------------------------------------------------------
    # Write outputs. Ordering matters: the model manifest must SHA-256-bind
    # the four sibling artifacts (predictions CSV, fold manifests JSON,
    # metrics JSON, verdict JSON), so they are all written first and then the
    # manifest records their exact hashes ('where ordering permits').
    # ------------------------------------------------------------------
    flat_event_metrics: list[dict[str, Any]] = []
    for d in sorted(event_metrics):
        flat_event_metrics.extend(event_metrics[d])

    predictions_csv = out_dir / cfg["outputs"]["predictions_csv"]
    fold_manifests_path = out_dir / cfg["outputs"]["fold_manifest_json"]
    metrics_path = out_dir / cfg["outputs"]["metrics_json"]
    verdict_path = out_dir / cfg["outputs"]["verdict_json"]
    manifest_path = out_dir / cfg["outputs"]["model_manifest_json"]

    writer_pred(predictions_csv, prediction_rows, threshold_fs, cfg)
    atomic_write_json(fold_manifests_path, fold_manifests)
    atomic_write_json(metrics_path, flat_event_metrics)

    # Verdict file: deterministic (no timestamp, no output-dir paths) so the
    # manifest's binding of it is reproducible across otherwise-identical runs.
    verdict_doc = {
        "status": "OK",
        "verdict": verdict,
        "n_event_dates": len(unique_dates),
        "n_folds": len(folds),
        "total_test_decisions": len(prediction_rows),
        "gate_probe": gate_probe,
    }
    atomic_write_json(verdict_path, verdict_doc)

    n_panel_decisions = len(
        {(r["station"], r["event_local_date"], r["decision_time_utc"]) for r in panel}
    )
    manifest = {
        "schema_version": 1,
        "model_id": cfg["model_id"],
        "created_at_utc": utc_now(),
        "config_canonical_sha256": object_sha256(cfg),
        "program_raw_sha256": raw_file_sha256(Path(__file__).resolve()),
        "panel_csv_sha256": raw_file_sha256(panel_path),
        "n_event_dates": len(unique_dates),
        "event_dates": unique_dates,
        "n_thresholds": len(threshold_fs),
        "n_decision_states": n_panel_decisions,
        "fold_date_counts": [
            {
                "fold_id": f["fold_id"],
                "train_dates": f["train_dates"],
                "cal_dates": f["cal_dates"],
                "test_dates": f["test_dates"],
                "n_train_decisions": len(build_decision_frame(f["train_dates"])),
                "n_cal_decisions": len(build_decision_frame(f["cal_dates"])),
                "n_test_decisions": len(build_decision_frame(f["test_dates"])),
            }
            for f in folds
        ],
        "unique_held_out_dates": sorted(
            {d for f in folds for d in f["test_dates"]}
        ),
        "folds": len(folds),
        "total_test_decisions": len(prediction_rows),
        "verdict": verdict,
        "gate_probe": gate_probe,
        "sha256_bindings": {
            "predictions_csv": raw_file_sha256(predictions_csv),
            "fold_manifests_json": raw_file_sha256(fold_manifests_path),
            "metrics_json": raw_file_sha256(metrics_path),
            "verdict_json": raw_file_sha256(verdict_path),
        },
        "scope_guardrails": {
            "current_scope_forces_no_go": scope_forces_no_go,
            "requires_historical_panel_acceptance": bool(
                guardrails.get("requires_historical_panel_acceptance", False)
            ),
            "no_go_reason": guardrails.get("no_go_reason", ""),
        },
        "repeated_measure_warning": (
            "Effective sample sizes are severely limited: 5 independent event "
            "dates, 57 decision times per date, 285 decision states total. Each "
            "event date's 57 decision states are repeated measures sharing one "
            "daily-max outcome, so they are NOT independent samples. Folds hold "
            "out whole dates (1 date per fold), so only the test date count "
            "(2 unique held-out dates) is the true out-of-sample sample size. "
            "This smoke exercises pipeline mechanics only."
        ),
        "no_pnl": True,
        "no_ev": True,
        "no_fees": True,
        "no_strategy": True,
    }
    atomic_write_json(manifest_path, manifest)

    return {
        "status": "OK",
        "verdict": verdict,
        "n_event_dates": len(unique_dates),
        "n_folds": len(folds),
        "total_test_decisions": len(prediction_rows),
        "gate_probe": gate_probe,
    }


def writer_pred(
    path: Path,
    rows: list[dict[str, Any]],
    threshold_fs: list[float],
    cfg: dict[str, Any],
) -> None:
    import csv

    scalar_cols = ["fold_id", "station", "event_local_date", "decision_time_utc"]
    threshold_cols: list[str] = []
    for thr in threshold_fs:
        threshold_cols.append(f"s_proba_ge_{int(thr)}")
        threshold_cols.append(f"y_ge_{int(thr)}")
    baseline_cols: list[str] = []
    for thr in threshold_fs:
        baseline_cols.append(f"baseline_clim_s_{int(thr)}")
        baseline_cols.append(f"baseline_cons_s_{int(thr)}")
    bracket_cols = [f"prob_bracket_{b}" for b in cfg["brackets_f"]["labels"]]
    header = scalar_cols + threshold_cols + baseline_cols + bracket_cols + ["bracket_probs_sum"]
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as handle:
        w = csv.DictWriter(handle, fieldnames=header, extrasaction="ignore")
        w.writeheader()
        for r in rows:
            w.writerow(r)
    # Force LF line endings for reproducible, checkout-stable CSV bytes
    # (matches the repo's *.csv eol=lf normalization).
    raw = path.read_bytes()
    if b"\r\n" in raw:
        path.write_bytes(raw.replace(b"\r\n", b"\n"))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument("--panel", type=Path, default=DEFAULT_PANEL)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()

    cfg = load_json(args.config)
    errors: list[str] = []
    run_panel_gate(cfg, args.panel, errors)
    if errors:
        print("PANEL GATE REFUSED:")
        for e in errors:
            print("  -", e)
        return 1

    panel = load_panel(args.panel)
    out_dir = args.output_dir
    out_dir.mkdir(parents=True, exist_ok=True)
    result = run_pipeline(cfg, panel, out_dir, panel_path=args.panel)
    print(json.dumps(result, indent=2))
    if result.get("status") == "REFUSED":
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
