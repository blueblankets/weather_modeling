"""No-fit extraction of last-development-fold HRRR-path head for shadow testing.

Warning: joining this head to the existing all-history C1+B is explicitly an
unconfirmed model TRANSFER, not the model tested on the original 28 folds.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

from recover_researcher5_frozen_source_v1 import ROOT, recover

BASE = ROOT / "reports/research/researcher5_hrrr_path_gate_v1"
METRICS = BASE / "scored/metrics.json"
SCORED_MANIFEST = BASE / "scored/manifest.json"
PROTOCOL = BASE / "SHADOW_TRANSFER_PROTOCOL.md"
DEST = BASE / "shadow/TRANSFER_FROZEN.json"
PARENT_ROOT = ROOT / "reports/research/full_history_c1_b_shadow_v1"


def sha(path: Path):
    h = hashlib.sha256()
    with path.open("rb") as src:
        for block in iter(lambda: src.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def make():
    scored = json.loads(SCORED_MANIFEST.read_text())
    if scored.get("verdict") != "ADVANCE_FRESH_CONFIRMATION_ONLY" or scored.get("metrics_sha256") != sha(METRICS):
        raise RuntimeError("historical score identity changed")
    metrics = json.loads(METRICS.read_text())
    orig = json.loads((PARENT_ROOT / "FREEZE_MANIFEST.json").read_text())
    parent, _ = recover("reports/research/full_history_c1_b_shadow_v1/FROZEN_MODEL.json",
                        orig["output"]["sha256"], int(orig["output"]["bytes"]))
    frozen = json.loads(parent.read_text())
    schema, _ = recover("reports/research/full_history_c1_b_shadow_v1/SHADOW_INPUT_SCHEMA.json",
                        orig["input_schema"]["sha256"], int(orig["input_schema"]["bytes"]))
    schema_obj = json.loads(schema.read_text())
    if frozen["status"] != "FROZEN_NO_REFIT" or frozen["training_cutoff_event_local_date"] != "2026-06-29":
        raise RuntimeError("original frozen C1+B no longer matches transfer")
    selected = {}
    for f in metrics["blend_by_fold"]:
        st = f["station"]
        if st not in selected or f["fold_id"] > selected[st]["fold_id"]:
            selected[st] = f
    if len(selected) != 8 or set(selected) != set(frozen["stations"]):
        raise RuntimeError("last chronological fold missing for a station")
    stations = {}
    for st, f in sorted(selected.items()):
        beta = f["beta_calibration_only"]
        if len(beta) != 5 or f["calibration_labels_rejected_late"] < 0:
            raise RuntimeError("invalid development-calibration head coefficient contract")
        stations[st] = {"last_development_fold_id": f["fold_id"],
                        "beta": [float(x) for x in beta],
                        "last_fold_test_decision_utc": f["first_test_decision_utc"],
                        "frozen_parent_B_scale_f": frozen["stations"][st]["B"]["scale_f"],
                        "frozen_parent_B_training_cutoff": frozen["training_cutoff_event_local_date"]}
    output = {
        "status": "FROZEN_EXPERIMENTAL_TRANSFER_NOT_REGISTERED_CONFIRMATION",
        "version": 1, "forecast_head_source": "original_51_last_fold_calibration_coefficients_only",
        "forward_model_matches_original_OOF_coefficient_training": False,
        "frozen_parent_B_model_sha256": orig["output"]["sha256"],
        "frozen_parent_B_schema_sha256": orig["input_schema"]["sha256"],
        "B_feature_order": schema_obj["ordered_model_feature_columns"],
        "A_feature_order": ["hrrr_path_peak_lead_minutes", "hrrr_path_end_minus_peak_f",
                            "hrrr_path_next3h_change_f", "hrrr_path_next3h_range_f"],
        "original_51_scorer_sha256": scored["scorer_sha256"],
        "original_51_manifest_sha256": sha(SCORED_MANIFEST),
        "original_51_metrics_sha256": sha(METRICS),
        "protocol_sha256": sha(PROTOCOL),
        "future_confirmation_min_date": "2026-11-05",
        "external_A_producer_certified": False,
        "training_future_dates_or_outcomes_read": False,
        "stations": stations,
    }
    payload = (json.dumps(output, sort_keys=True, indent=2) + "\n").encode()
    DEST.parent.mkdir(parents=True, exist_ok=True)
    if DEST.exists():
        if DEST.read_bytes() != payload:
            raise RuntimeError("immutable transfer model already exists with different bytes")
    else:
        DEST.write_bytes(payload)
    return output


if __name__ == "__main__":
    m = make()
    print(json.dumps({"status": m["status"], "stations": len(m["stations"]),
                      "transfer_sha256": sha(DEST)}, indent=2))
