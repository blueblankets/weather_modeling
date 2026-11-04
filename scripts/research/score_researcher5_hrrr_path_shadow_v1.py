"""Source-verified *interface* for #51's unconfirmed forward model transfer.

No fitting, no outcome reading, no production routing. Requires an independent
raw-to-29+B + HRRR-A accepted-event producer before any scientific evaluation.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

import score_full_history_c1_b_shadow_v1 as parent
import score_researcher5_shadow_v1 as original_proof
from recover_researcher5_frozen_source_v1 import ROOT, recover
from score_researcher5_hrrr_path_gate_v1 import feature_row
from freeze_researcher5_hrrr_path_shadow_v1 import BASE, DEST, PARENT_ROOT, sha

OUT = BASE / "shadow/batches"
ATTEST = BASE / "shadow/RUNTIME_ATTESTATION.json"
RULES = ROOT / "configs/intraday_settlement_window_rules_v1.json"
PROVENANCE_AMENDMENT = BASE / "SHADOW_INPUT_PROVENANCE_AMENDMENT_v2.md"


def canonical(obj) -> bytes:
    return (json.dumps(obj, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n").encode()


def validate_attestation():
    if not ATTEST.exists():
        raise RuntimeError("experimental transfer disabled: missing frozen scorer attestation")
    contract = json.loads(ATTEST.read_text(encoding="utf-8"))
    if (contract.get("status") != "NO_FIT_EXPERIMENTAL_TRANSFER_ONLY"
        or contract.get("transfer_sha256") != sha(DEST)
        or contract.get("shadow_scorer_sha256") != sha(Path(__file__))
        or contract.get("original_B_scorer_sha256") != sha(ROOT / "scripts/research/score_full_history_c1_b_shadow_v1.py")
        or contract.get("input_contract_amendment_sha256") != sha(PROVENANCE_AMENDMENT)):
        raise RuntimeError("experimental shadow runtime changed")
    return contract


def load_transfer():
    validate_attestation()
    spec = json.loads(DEST.read_text(encoding="utf-8"))
    evidence = json.loads((PARENT_ROOT / "FREEZE_MANIFEST.json").read_text())
    if (spec["status"] != "FROZEN_EXPERIMENTAL_TRANSFER_NOT_REGISTERED_CONFIRMATION"
        or evidence["output"]["sha256"] != spec["frozen_parent_B_model_sha256"]
        or evidence["input_schema"]["sha256"] != spec["frozen_parent_B_schema_sha256"]):
        raise RuntimeError("frozen B/C1 or transfer model identity changed")
    parent_path, _ = recover("reports/research/full_history_c1_b_shadow_v1/FROZEN_MODEL.json",
                             evidence["output"]["sha256"], evidence["output"]["bytes"])
    frozen = json.loads(parent_path.read_text(encoding="utf-8"))
    if spec["B_feature_order"] != next(iter(frozen["stations"].values()))["B"]["feature_names"]:
        raise RuntimeError("B feature source schema order mismatch")
    return spec, frozen


def score(input_path: Path, output_dir: Path = OUT):
    freeze, frozen = load_transfer()
    rules = json.loads(RULES.read_text(encoding="utf-8"))["rules"]
    raw_hash = sha(input_path)
    batch = output_dir / raw_hash[:20]
    summary_file = batch / "MANIFEST.json"
    out_file = batch / "predictions.jsonl"
    if summary_file.exists():
        prior = json.loads(summary_file.read_text())
        if (prior["input_sha256"] != raw_hash or prior["predictions_sha256"] != sha(out_file)
            or prior["transfer_SHA256"] != sha(DEST)
            or prior["scorer_sha256"] != sha(Path(__file__))):
            raise RuntimeError("existing immutable forecast batch was altered")
        return prior
    with input_path.open("rt", encoding="utf-8") as file:
        records = [json.loads(line) for line in file if line.strip()]
    if not records:
        raise RuntimeError("empty or missing immutable shadow event batch")
    result = []
    seen = set()
    source_cache = {}
    grid = np.arange(40., 111.)
    for x in records:
        st = x.get("station")
        if st not in frozen["stations"] or st not in freeze["stations"]:
            raise RuntimeError("unknown station")
        key = (st, x["event_local_date"], x["decision_time_utc"])
        if key in seen:
            raise RuntimeError("duplicate station-date-decision")
        seen.add(key)
        if x["event_local_date"] < freeze["future_confirmation_min_date"]:
            raise RuntimeError("no historical development row can be scored prospectively")
        arm = frozen["stations"][st]["B"]
        model_features = original_proof.validate_provenance(
            x, arm["feature_names"], int(rules[st]["standard_utc_offset_minutes"]),
            freeze["future_confirmation_min_date"], source_cache)
        a = x.get("a_features")
        if not isinstance(a, dict) or set(a) != set(freeze["A_feature_order"]):
            raise RuntimeError("exact 4-field HRRR A forecast path schema required")
        values = []
        for name in freeze["A_feature_order"]:
            v = a[name]
            if v is None:
                values.append(float("nan"))
            elif isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(float(v)):
                values.append(float(v))
            else:
                raise RuntimeError(f"invalid HRRR path forecast value {name}")
        hrrr = next((receipt for receipt in x["source_receipts"] if receipt["family"] == "hrrr"), None)
        if any(math.isfinite(v) for v in values):
            if not all(math.isfinite(v) for v in values) or hrrr is None:
                raise RuntimeError("A forecast path cannot use partial or unavailable HRRR cycle")
            if x.get("a_missing_reason"):
                raise RuntimeError("A input cannot be simultaneously present and missing")
            if x.get("a_forecast_cycle_utc") != hrrr["source_cycle_utc"]:
                raise RuntimeError("A forecast cycle does not equal B HRRR cycle")
            if x.get("a_raw_hrrr_sha256") != hrrr["artifact_sha256"]:
                raise RuntimeError("A HRRR feature does not bind cited raw source bytes")
            if not isinstance(x.get("a_feature_extractor_version"), str) or not x["a_feature_extractor_version"].strip():
                raise RuntimeError("A extraction code/version provenance is missing")
            ready = original_proof.parse_utc(x["a_feature_ready_utc"])
            # A is derived from the same HRRR cycle as B. It cannot be
            # available before that cycle's parsed/model-ready feature state.
            # A first-received alone is not sufficient causal evidence.
            if ready < original_proof.parse_utc(hrrr["feature_ready_utc"]) or ready > original_proof.parse_utc(x["decision_time_utc"]):
                raise RuntimeError("A feature ready timestamp fails as-of check")
        else:
            if hrrr is not None:
                # With a usable HRRR receipt, suppressing four A values must
                # be explicitly justified; otherwise the producer could
                # selectively disable a scored candidate after outcomes.
                if x.get("a_missing_reason") not in ("path_derivation_failed", "path_not_ready", "source_path_not_covered"):
                    raise RuntimeError("A unavailable despite HRRR source: explicit missing reason required")
                if x.get("a_forecast_cycle_utc") != hrrr["source_cycle_utc"] or x.get("a_raw_hrrr_sha256") != hrrr["artifact_sha256"]:
                    raise RuntimeError("missing A source must bind the same HRRR cycle and bytes")
            else:
                if x.get("a_missing_reason") not in (None, "no_hrrr_source"):
                    raise RuntimeError("A missing reason conflicts with absent HRRR source")
                if x.get("a_forecast_cycle_utc") or x.get("a_raw_hrrr_sha256"):
                    raise RuntimeError("A cannot cite an absent HRRR receipt")
        bmax = float(x["max_temp_so_far_f"])
        base = max(bmax, float(x["consensus_remaining_max_f"]))
        _, b_location = parent.predict(model_features, base, bmax, arm, float(frozen["residual_clip_degf"]))
        utc = original_proof.parse_utc(x["decision_time_utc"])
        from zoneinfo import ZoneInfo
        civil = utc.astimezone(ZoneInfo(frozen["stations"][st]["timezone"]))
        hour = civil.hour + civil.minute / 60.
        gate_row = feature_row(values, hour)
        beta = np.asarray(freeze["stations"][st]["beta"], dtype=float)
        addition = .5 * float(np.clip(gate_row @ beta, -2., 2.))
        candidate = max(bmax, b_location + addition)
        b_probs = parent.survival(b_location, grid, arm["scale_f"])
        c_probs = parent.survival(candidate, grid, arm["scale_f"])
        if not (np.all(np.diff(c_probs) <= 1e-8) and np.all((c_probs >= 0) & (c_probs <= 1))):
            raise RuntimeError("invalid weather threshold probability curve")
        result.append({
            "station": st, "event_local_date": x["event_local_date"],
            "decision_time_utc": x["decision_time_utc"],
            "b_location_f": b_location, "candidate_location_f": candidate,
            "b_scale_f": arm["scale_f"], "candidate_scale_f": arm["scale_f"],
            "A_correction_f": addition, "A_gate_active": bool(gate_row[0]),
            "A_missing_reason": x.get("a_missing_reason"),
            "A_extractor_identity_declared_not_independently_certified": bool(x.get("a_feature_extractor_version")),
            "b_survival_40_to_110_f": parent.enc(b_probs),
            "candidate_survival_40_to_110_f": parent.enc(c_probs),
            "source_receipt_hash": hashlib.sha256(canonical(x["source_receipts"])).hexdigest(),
            "source_hashes_and_declared_times_consistent": True,
            "feature_derivation_independently_certified": False,
            "is_original_51_OOF_model": False,
            "verified_market_or_settlement_skill": False,
        })
    batch.mkdir(parents=True, exist_ok=True)
    out_file.write_bytes(b"".join(canonical(r) for r in result))
    receipt = {"status": "SOURCE_INTERFACE_ONLY_NOT_CERTIFIED",
               "source_raw_to_feature_producer_certified": False,
               "input_sha256": raw_hash,
               "predictions_sha256": sha(out_file), "row_count": len(result),
               "station_count": len({r["station"] for r in result}),
               "gate_count": sum(r["A_gate_active"] for r in result),
               "scorer_sha256": sha(Path(__file__)), "transfer_SHA256": sha(DEST),
               "unchanged_original_frozen_B_SHA256": freeze["frozen_parent_B_model_sha256"],
               "fit_performed": False, "market_prices_or_labels_read": False,
               "original_development_or_fresh_confirmation": False}
    summary_file.write_bytes(canonical(receipt))
    return receipt


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--input", type=Path, required=True)
    p.add_argument("--output-dir", type=Path, default=OUT)
    args = p.parse_args()
    print(json.dumps(score(args.input, args.output_dir), indent=2))
