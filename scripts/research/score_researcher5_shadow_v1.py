"""No-fit, source-receipt-gated shadow scorer for experimental Researcher 5.

Every output is UNCONFIRMED_INTERFACE_ONLY until task #21 produces an audited
accepted-event 29-feature snapshot. Parent C1+B is never modified or refit.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import joblib
import numpy as np
import sklearn

import score_full_history_c1_b_shadow_v1 as parent
from recover_researcher5_frozen_source_v1 import ROOT
from freeze_researcher5_shadow_v1 import OUTPUT as MODEL_DIR, MANIFEST as MODEL_MANIFEST, load_parent


OUT = ROOT / "reports/research/researcher5_nonlinear_c1b_v1/shadow_batches"
RULES = ROOT / "configs/intraday_settlement_window_rules_v1.json"
FAMILIES = {"station_obs", "hrrr", "gfs", "gefs", "hrrr_supp", "lav"}
MISSING_FLAGS = {
    "hrrr": "is_missing_hrrr", "gfs": "is_missing_gfs",
    "gefs": "is_missing_gefs", "hrrr_supp": "is_missing_hrrr_supp",
    "lav": "is_missing_lav",
}


def digest(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def canonical(obj) -> bytes:
    return (json.dumps(obj, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n").encode()


def parse_utc(s: str) -> datetime:
    d = datetime.fromisoformat(s.replace("Z", "+00:00"))
    if d.tzinfo is None or d.utcoffset() is None:
        raise ValueError("receipt/decision timestamp must be timezone aware")
    return d.astimezone(timezone.utc)


def validated_source_path(value: str) -> Path:
    candidate = Path(value)
    if candidate.is_absolute() or ".." in candidate.parts:
        raise RuntimeError("source must be an existing repository-relative artifact")
    path = (ROOT / candidate).resolve()
    if not path.is_relative_to(ROOT.resolve()) or not path.is_file():
        raise RuntimeError("source path outside approved repository or missing")
    return path


def load_overlay():
    from attest_researcher5_shadow_v1 import CONTRACT, FILES, sha as attest_sha

    if not CONTRACT.is_file():
        raise RuntimeError("no immutable shadow runtime attestation: candidate disabled")
    code_contract = json.loads(CONTRACT.read_text(encoding="utf-8"))
    if code_contract.get("status") != "EXPERIMENTAL_SHADOW_RUNTIME_PINNED_NO_PROMOTION":
        raise RuntimeError("invalid runtime attestation status")
    for name, path in FILES.items():
        spec = code_contract["source_files_sha256"].get(name)
        if not spec or spec.get("path") != path or attest_sha(ROOT / path) != spec.get("sha256"):
            raise RuntimeError("frozen shadow code/runtime hash changed")
    if not MODEL_MANIFEST.is_file():
        raise RuntimeError("nonlinear shadow model has not been frozen")
    manifest = json.loads(MODEL_MANIFEST.read_text())
    _, frozen, schema = load_parent()
    if manifest["status"] != "FROZEN_EXPERIMENTAL_NO_PROMOTION":
        raise RuntimeError("unexpected nonlinear model status")
    if manifest["sklearn_version"] != sklearn.__version__ or manifest["joblib_version"] != joblib.__version__ or manifest["numpy_version"] != np.__version__:
        raise RuntimeError("frozen booster runtime changed; do not silently deserialize")
    from score_researcher5_nonlinear_c1b_v1 import sha
    protocol = ROOT / "reports/research/researcher5_nonlinear_c1b_v1/SHADOW_FREEZE_PROTOCOL.md"
    if sha(protocol) != manifest["protocol_sha256"]:
        raise RuntimeError("model freeze predeclaration has drifted")
    source_manifest = json.loads((ROOT / "reports/research/full_history_c1_b_shadow_v1/FREEZE_MANIFEST.json").read_text())
    if manifest["source_c1b_frozen_model_sha256"] != source_manifest["output"]["sha256"]:
        raise RuntimeError("model does not bind frozen C1+B parent")
    if list(manifest["stations"]) != sorted(frozen["stations"]):
        raise RuntimeError("model missing an original station")
    if code_contract["parent_frozen_sha256"] != manifest["source_c1b_frozen_model_sha256"]:
        raise RuntimeError("runtime attestation does not bind original C1+B")
    if {st: entry["sha256"] for st, entry in code_contract["stations"].items()} != {st: entry["booster_sha256"] for st, entry in manifest["stations"].items()}:
        raise RuntimeError("runtime attestation does not bind all eight boosters")
    if manifest["original_29_feature_names"] != schema["ordered_model_feature_columns"]:
        raise RuntimeError("model feature order drift")
    return manifest, frozen, schema


def load_trusted_model(st: str, spec: dict):
    name = f"booster_{st}.joblib"
    if spec["booster_path"] != name:
        raise RuntimeError("unexpected booster name")
    path = MODEL_DIR / name
    if digest(path) != spec["booster_sha256"]:
        raise RuntimeError("frozen model bytes changed")
    return joblib.load(path)  # trusted self-generated, SHA-verified local model only


def original_ridge_raw_correction(features: list[float], arm: dict) -> float:
    """Return the original B ridge *before* its ±8°F physical clipping.

    The frozen B prediction clips the ridge by itself, but the registered
    nonlinear architecture adds its booster to the un-clipped ridge and then
    clips the combined correction once. Using `parent.predict`'s already
    clipped return value would quietly change this frozen prediction rule.
    """
    ridge = arm["ridge_model"]
    x = np.asarray(features, dtype=float)
    medians = np.asarray(ridge["medians"], dtype=float)
    mean = np.asarray(ridge["means"], dtype=float)
    scale = np.asarray(ridge["scales"], dtype=float)
    coefficient = np.asarray(ridge["coefficients"], dtype=float)
    if x.shape != coefficient.shape or x.shape != medians.shape or not np.all(scale > 0):
        raise RuntimeError("invalid frozen B ridge feature/preprocessor shape")
    filled = np.where(np.isfinite(x), x, medians)
    return float(ridge["intercept"] + ((filled - mean) / scale) @ coefficient)


def validate_provenance(raw: dict, feature_names: list[str], fixed_standard_offset: int, frozen_start: str, hash_cache: dict):
    station = raw.get("station")
    event_date = raw.get("event_local_date")
    if not isinstance(event_date, str) or event_date < frozen_start:
        raise RuntimeError("historically exposed / pre-freeze decision not eligible")
    dt = parse_utc(raw["decision_time_utc"])
    lst_date = (dt + timedelta(minutes=fixed_standard_offset)).date().isoformat()
    if lst_date != event_date:
        raise RuntimeError("event date does not follow fixed local standard time")
    if not isinstance(raw.get("features"), dict) or set(raw["features"]) != set(feature_names):
        raise RuntimeError("complete exact frozen 29-feature set required")
    if any(any(bad in str(field).lower() for bad in ("label", "outcome", "settlement", "payout", "price", "market", "result")) for field in raw):
        raise RuntimeError("outcomes/market input prohibited")
    vals = []
    for key in feature_names:
        value = raw["features"][key]
        if value is None:
            vals.append(float("nan"))
        elif isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value):
            vals.append(float(value))
        else:
            raise RuntimeError(f"invalid feature {key}")
    for field in ("max_temp_so_far_f", "consensus_remaining_max_f"):
        x = raw[field]
        if not isinstance(x, (int, float)) or not math.isfinite(float(x)):
            raise RuntimeError(f"invalid mandatory operator field {field}")
    if not isinstance(raw.get("source_receipts"), list):
        raise RuntimeError("missing real raw-source receipt evidence")
    receipt_families = set()
    for source in raw["source_receipts"]:
        fam = source.get("family")
        if fam not in FAMILIES or fam in receipt_families:
            raise RuntimeError("duplicated/unknown receipt source family")
        if source.get("station") != station:
            raise RuntimeError("source receipt station identity mismatch")
        for field in ("product_id", "source_version"):
            if not isinstance(source.get(field), str) or not source[field].strip():
                raise RuntimeError(f"missing source provenance {field}")
        receipt_families.add(fam)
        stages = [parse_utc(source[name]) for name in ("first_received_utc", "parsed_ready_utc", "feature_ready_utc")]
        if not (stages[0] <= stages[1] <= stages[2] <= dt):
            raise RuntimeError("source not fully ready at model decision time")
        timestamp_field = "observed_at_utc" if fam == "station_obs" else "source_cycle_utc"
        if not source.get(timestamp_field) or parse_utc(source[timestamp_field]) > stages[0]:
            raise RuntimeError("source timestamp is absent or later than first receipt")
        sha256 = source.get("artifact_sha256")
        if not isinstance(sha256, str) or len(sha256) != 64:
            raise RuntimeError("missing raw source SHA256")
        path = validated_source_path(source["artifact_path"])
        if path not in hash_cache:
            hash_cache[path] = digest(path)
        if hash_cache[path] != sha256:
            raise RuntimeError("raw source byte hash mismatch")
    missing = raw.get("missing_sources", {})
    if not isinstance(missing, dict) or not set(missing).issubset(FAMILIES - {"station_obs"}):
        raise RuntimeError("invalid missing-source declarations")
    if any(not isinstance(reason, str) or not reason.strip() for reason in missing.values()):
        raise RuntimeError("missing source requires a nonempty explanation")
    if receipt_families.intersection(missing) or receipt_families.union(missing) != FAMILIES:
        raise RuntimeError("each source family needs a unique receipt or explicit missingness")
    for fam, flag in MISSING_FLAGS.items():
        expected = 1 if fam in missing else 0
        if raw["features"].get(flag) != expected:
            raise RuntimeError(f"missing-source flag disagrees with {fam} provenance")
    # The separate accepted raw-to-29-feature builder remains outstanding.
    # Locally supplied receipts cannot certify that *feature values* were
    # faithfully computed from the raw bytes, or that the cited receipts are
    # authenticated. These rows are plumbing tests until task #21 is audited.
    return vals


def score(input_path: Path, destination: Path = OUT):
    manifest, frozen, _ = load_overlay()
    rules = json.loads(RULES.read_text())["rules"]
    input_hash = digest(input_path)
    root = destination / input_hash[:20]
    if (root / "MANIFEST.json").exists():
        old = json.loads((root / "MANIFEST.json").read_text())
        pred = root / "predictions.jsonl"
        if old.get("input_sha256") != input_hash or digest(pred) != old["predictions_sha256"] or old["nonlinear_freeze_sha256"] != digest(MODEL_MANIFEST):
            raise RuntimeError("immutable prediction batch drift")
        return old
    with input_path.open(encoding="utf-8") as stream:
        records = [json.loads(line) for line in stream if line.strip()]
    if not records:
        raise RuntimeError("empty source-ready model decision batch")
    output = []
    seen = set()
    models = {}
    cache = {}
    grid = np.arange(40, 111, dtype=float)
    for raw in records:
        st = raw.get("station")
        if st not in frozen["stations"] or st not in rules:
            raise RuntimeError("unsupported station")
        key = (st, raw["event_local_date"], raw["decision_time_utc"])
        if key in seen:
            raise RuntimeError("duplicate decision key")
        seen.add(key)
        b = frozen["stations"][st]["B"]
        features = validate_provenance(raw, b["feature_names"], int(rules[st]["standard_utc_offset_minutes"]), manifest["minimum_new_confirmation_event_date"], cache)
        maximum = float(raw["max_temp_so_far_f"])
        base = max(maximum, float(raw["consensus_remaining_max_f"]))
        if st not in models:
            models[st] = load_trusted_model(st, manifest["stations"][st])
        _, b_location = parent.predict(features, base, maximum, b, float(frozen["residual_clip_degf"]))
        raw_ridge = original_ridge_raw_correction(features, b)
        nonlinear = float(models[st].predict(np.asarray(features, dtype=float).reshape(1, -1))[0])
        blend = float(manifest["stations"][st]["blend_from_chronologically_last_development_calibration"])
        candidate = max(maximum, base + float(np.clip(raw_ridge + blend * nonlinear, -8, 8)))
        b_survival = parent.survival(b_location, grid, b["scale_f"])
        candidate_survival = parent.survival(candidate, grid, b["scale_f"])
        if not (np.all((candidate_survival >= 0) & (candidate_survival <= 1)) and np.all(np.diff(candidate_survival) <= 0)):
            raise RuntimeError("invalid candidate distribution")
        output.append({
            "station": st, "event_local_date": raw["event_local_date"], "decision_time_utc": raw["decision_time_utc"],
            "source_receipts_sha256": hashlib.sha256(canonical({"source_receipts": raw["source_receipts"], "missing_sources": raw.get("missing_sources", {})})).hexdigest(),
            "source_ready_by_decision_verified": True,
            "producer_29_feature_derivation_independently_certified": False,
            "b_location_f": b_location, "candidate_location_f": candidate,
            "b_scale_f": b["scale_f"], "candidate_scale_f": b["scale_f"],
            "candidate_blend": blend,
            "b_survival_40_to_110": parent.enc(b_survival),
            "candidate_survival_40_to_110": parent.enc(candidate_survival),
        })
    root.mkdir(parents=True, exist_ok=True)
    pred = root / "predictions.jsonl"
    data = b"".join(canonical(r) for r in output)
    pred.write_bytes(data)
    result = {"status": "SOURCE_HASH_READY_INTERFACE_ONLY_NO_CONFIRMATION",
              "input_sha256": input_hash, "predictions_sha256": digest(pred),
              "nonlinear_freeze_sha256": digest(MODEL_MANIFEST),
              "parent_frozen_model_sha256": manifest["source_c1b_frozen_model_sha256"],
              "rows": len(output), "unique_keys": len(seen),
              "minimum_event_local_date": min(x["event_local_date"] for x in output),
              "maximum_event_local_date": max(x["event_local_date"] for x in output),
              "labels_market_or_outcomes_read": False, "fit_or_refit_performed": False,
              "producer_certified": False, "eligible_for_fresh_confirmation": False}
    (root / "MANIFEST.json").write_bytes(canonical(result))
    return result


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--input", required=True, type=Path)
    p.add_argument("--output-dir", type=Path, default=OUT)
    args = p.parse_args()
    print(json.dumps(score(args.input, args.output_dir), indent=2))
