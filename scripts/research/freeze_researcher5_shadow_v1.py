"""Freeze an experimental nonlinear shadow overlay on *unchanged* C1+B.

The only training labels are the previously exposed, ACIS-proxy historical
rows through 2026-06-29. No new data, quote/market inputs, or recent outcomes
are read. The model is NOT a production promotion.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import platform
from pathlib import Path

import joblib
import numpy as np
import sklearn
from sklearn.ensemble import HistGradientBoostingRegressor

import score_full_history_feature_family_v1 as family
from score_researcher5_nonlinear_c1b_v1 import strict_source_paths, sha
from recover_researcher5_frozen_source_v1 import ROOT, recover


BASE = ROOT / "reports/research/researcher5_nonlinear_c1b_v1"
PROTOCOL = BASE / "SHADOW_FREEZE_PROTOCOL.md"
METRICS = BASE / "scored/metrics.json"
OUTPUT = BASE / "shadow_model_v1"
MANIFEST = OUTPUT / "MANIFEST.json"
FROZEN_ROOT = ROOT / "reports/research/full_history_c1_b_shadow_v1"
CUTOFF = "2026-06-29"
START = "2026-11-05"


def load_parent():
    evidence = json.loads((FROZEN_ROOT / "FREEZE_MANIFEST.json").read_text())
    for name in ("config_sha256", "shadow_scorer_sha256"):
        if len(evidence[name]) != 64:
            raise RuntimeError("invalid original frozen parent contract")
    if sha(FROZEN_ROOT / "config.json") != evidence["config_sha256"]:
        raise RuntimeError("frozen C1+B config changed")
    if sha(ROOT / "scripts/research/score_full_history_c1_b_shadow_v1.py") != evidence["shadow_scorer_sha256"]:
        raise RuntimeError("frozen parent scorer changed")
    relative = "reports/research/full_history_c1_b_shadow_v1/FROZEN_MODEL.json"
    frozen_path, _ = recover(relative, evidence["output"]["sha256"], int(evidence["output"]["bytes"]))
    frozen = json.loads(frozen_path.read_text())
    if frozen["status"] != "FROZEN_NO_REFIT" or frozen["training_cutoff_event_local_date"] != CUTOFF:
        raise RuntimeError("parent freeze training boundary changed")
    schema_rel = "reports/research/full_history_c1_b_shadow_v1/SHADOW_INPUT_SCHEMA.json"
    schema_path, _ = recover(schema_rel, evidence["input_schema"]["sha256"], int(evidence["input_schema"]["bytes"]))
    schema = json.loads(schema_path.read_text())
    return evidence, frozen, schema


def selection() -> dict[str, dict]:
    metrics = json.loads(METRICS.read_text())
    if metrics["decision_count"] != 42657 or metrics["verdict"] != "ADVANCE_FRESH_CONFIRMATION_ONLY":
        raise RuntimeError("development record mismatch")
    selected = {}
    for fold in metrics["blend_by_fold"]:
        st = fold["station"]
        if st not in selected or fold["fold_id"] > selected[st]["fold_id"]:
            selected[st] = fold
    if len(selected) != 8 or any(x["selected_blend"] != .5 for x in selected.values()):
        raise RuntimeError("chronologically last development-calibration blend changed")
    return selected


def key_digest(st: str, rows: list[dict]) -> str:
    h = hashlib.sha256()
    for row in rows:
        h.update(f"{st}\t{row['date']}\t{row['time']}\n".encode())
    return h.hexdigest()


def freeze():
    if MANIFEST.is_file():
        old = json.loads(MANIFEST.read_text())
        if old["protocol_sha256"] != sha(PROTOCOL) or old["status"] != "FROZEN_EXPERIMENTAL_NO_PROMOTION":
            raise RuntimeError("existing nonlinear shadow freeze identity mismatched")
        for st, spec in old["stations"].items():
            if sha(OUTPUT / spec["booster_path"]) != spec["booster_sha256"]:
                raise RuntimeError(f"existing frozen booster corrupt {st}")
        return old

    parent_evidence, frozen, schema = load_parent()
    chosen = selection()
    source_cfg = strict_source_paths(family.load_config(family.CFG))
    base, _, _, _, _, rows, side, _, _, _, b_features = family.prepare(source_cfg, "B")
    v5 = base.V5
    from sklearn import __version__ as sklearn_version
    if sklearn_version != "1.8.0" or len(b_features) != 4:
        raise RuntimeError("deployment training runtime or feature source changed")

    OUTPUT.mkdir(parents=True, exist_ok=True)
    result = {
        "schema_version": 1, "status": "FROZEN_EXPERIMENTAL_NO_PROMOTION",
        "protocol_sha256": sha(PROTOCOL), "development_metrics_sha256": sha(METRICS),
        "registry_sha256": sha(ROOT / "experiments/registry/researcher5_nonlinear_c1b_v1.json"),
        "source_c1b_frozen_model_sha256": parent_evidence["output"]["sha256"],
        "source_c1b_schema_sha256": parent_evidence["input_schema"]["sha256"],
        "source_b_sidecar_sha256": sha(ROOT / "reports/research/full_history_feature_mechanisms_v1/sidecars/B.csv.gz"),
        "original_29_feature_names": schema["ordered_model_feature_columns"],
        "training_cutoff_event_local_date": CUTOFF,
        "minimum_new_confirmation_event_date": START,
        "historical_assumed_receipt_times_certified": False,
        "exact_market_settlement_labels_certified": False,
        "raw_data_or_market_prices_collected": False,
        "python_version": platform.python_version(),
        "sklearn_version": sklearn.__version__,
        "numpy_version": np.__version__, "joblib_version": joblib.__version__,
        "estimator": {"max_iter": 40, "learning_rate": .05, "max_leaf_nodes": 7,
                      "min_samples_leaf": 120, "l2_regularization": 100,
                      "early_stopping": False, "random_state": 20261103},
        "stations": {},
    }
    for st in sorted(frozen["stations"]):
        source = frozen["stations"][st]
        original = [r for r in rows[st] if r["date"] <= CUTOFF]
        training, _ = family.append_family(original, side, b_features)
        a = v5.arrays(training)
        expected = source["training"]
        if len(training) != expected["row_count"] or len(set(a["dates"])) != expected["date_count"]:
            raise RuntimeError(f"frozen {st} training row/date population changed")
        if key_digest(st, original) != expected["decision_key_sha256"]:
            raise RuntimeError(f"frozen {st} training decision identity changed")
        arm = source["B"]
        if arm["feature_names"] != schema["ordered_model_feature_columns"]:
            raise RuntimeError(f"{st} B feature order changed")
        ridge = v5.predict_ridge(a["features"], arm["ridge_model"])
        location = v5.candidate_location(a, ridge)
        target = a["labels"] - location
        if not np.all(np.isfinite(target)):
            raise RuntimeError("nonfinite training label residual")
        estimator = HistGradientBoostingRegressor(**result["estimator"])
        estimator.fit(a["features"], target, sample_weight=v5.date_weights(a["dates"]))
        path = OUTPUT / f"booster_{st}.joblib"
        if path.exists():
            raise RuntimeError("unmanifested booster would be overwritten")
        joblib.dump(estimator, path, compress=3)
        result["stations"][st] = {
            "booster_path": path.name, "booster_sha256": sha(path),
            "training_rows": len(training), "training_dates": len(set(a["dates"])),
            "training_key_sha256": key_digest(st, original),
            "training_first_event_date": min(a["dates"]),
            "training_last_event_date": max(a["dates"]),
            "blend_from_chronologically_last_development_calibration": float(chosen[st]["selected_blend"]),
            "selected_development_fold_id": int(chosen[st]["fold_id"]),
            "b_scale_f": float(arm["scale_f"]),
        }
        print(f"FREEZE {st}: {len(training)} existing historical rows / {len(set(a['dates']))} dates", flush=True)
    MANIFEST.write_bytes((json.dumps(result, sort_keys=True, indent=2) + "\n").encode("utf-8"))
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--freeze", action="store_true", required=True)
    parser.parse_args()
    result = freeze()
    print(json.dumps({"status": result["status"], "stations": len(result["stations"]),
                      "cutoff": result["training_cutoff_event_local_date"]}, indent=2))
