"""Read-only future shadow gate. No model fitting, outcome ingestion or download.

Checks existing frozen C1+B provenance and current append-only ledger, then
reports an honest disabled state until both a new candidate model artifact
and real, source-verified accepted events/outcomes are provided by owners.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
EXP = "researcher6_prequential_residual_v1"
REPORT = ROOT / "reports/research" / EXP
BASE = ROOT / "reports/research/full_history_c1_b_shadow_v1"


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def verified_checkout_release(path: Path, expected_hash: str, expected_size: int):
    raw = path.read_bytes()
    if sha(raw) == expected_hash and len(raw) == expected_size:
        return {"relative_path": str(path.relative_to(ROOT)).replace("\\", "/"),
                "sha256": expected_hash, "release_bytes": len(raw),
                "checkout_recovery": "byte_exact"}
    restored = raw.replace(b"\n", b"\r\n") if raw.count(b"\r\n") == 0 else b""
    if restored and sha(restored) == expected_hash and len(restored) == expected_size:
        return {"relative_path": str(path.relative_to(ROOT)).replace("\\", "/"),
                "sha256": expected_hash, "release_bytes": len(restored),
                "checkout_recovery": "SHA_verified_CRLF_checkout_normalization"}
    raise RuntimeError("frozen C1+B source bytes not verified")


def run():
    contract = json.loads((REPORT / "PROSPECTIVE_SHADOW_CONTRACT.json").read_text(encoding="utf-8"))
    manifest = json.loads((BASE / "FREEZE_MANIFEST.json").read_text(encoding="utf-8"))
    if (contract["candidate_model_inference_enabled"]
            or contract["candidate_model_manifest"] is not None):
        raise RuntimeError("experiment contract improperly asserts deployable candidate")
    if manifest.get("verdict") != "PASS" or manifest.get("station_count") != 8:
        raise RuntimeError("frozen C1+B comparator manifest not accepted")
    m = verified_checkout_release(
        BASE / "FROZEN_MODEL.json", manifest["output"]["sha256"], int(manifest["output"]["bytes"])
    )
    schema = verified_checkout_release(
        BASE / "SHADOW_INPUT_SCHEMA.json",
        manifest["input_schema"]["sha256"], int(manifest["input_schema"]["bytes"])
    )
    parsed_schema = json.loads((BASE / "SHADOW_INPUT_SCHEMA.json").read_text(encoding="utf-8"))
    if len(parsed_schema["ordered_model_feature_columns"]) != 29:
        raise RuntimeError("C1+B schema is no longer exactly 29 source features")
    ledger = BASE / "shadow/LEDGER.jsonl"
    entries = [json.loads(line) for line in ledger.read_text(encoding="utf-8").splitlines() if line.strip()]
    if not entries or entries[0].get("entry_type") != "FREEZE":
        raise RuntimeError("C1+B shadow ledger lacks frozen genesis")
    if entries[0].get("entry_hash") != manifest["ledger_genesis_entry_hash"]:
        raise RuntimeError("C1+B frozen shadow ledger genesis identity mismatch")
    accepted = sum(r.get("entry_type") == "SHADOW_EVENT_ACCEPTED" for r in entries)
    readiness = {
        "experiment_id": EXP, "status": "BLOCKED_NO_PROSPECTIVE_MODEL_OR_CONFIRMED_FUTURE_PAIR",
        "candidate_inference_enabled": False,
        "candidate_model_frozen": False,
        "C1_B_comparator_verdict": "FROZEN_SOURCE_IDENTITY_PASS",
        "C1_B_baseline_model": m, "C1_B_model_input_schema": schema,
        "C1_B_required_features": 29,
        "C1_B_shadow_genesis_hash": manifest["ledger_genesis_entry_hash"],
        "existing_B_accepted_event_records": accepted,
        "eligible_confirmed_eight_station_dates": 0,
        "required_complete_dates": 75,
        "no_data_downloaded": True,
        "no_model_training_or_refit": True,
        "no_market_or_label_input": True,
        "outcome": "INSUFFICIENT_COVERAGE_NO_GO",
        "next_gate": "One model freeze before any real accepted future event; #21 source-certified 29-feature event and #11 source-bound outcome certificates",
    }
    (REPORT / "SHADOW_READINESS.json").write_text(
        json.dumps(readiness, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    print(json.dumps(readiness, indent=2, sort_keys=True))
    return readiness


if __name__ == "__main__":
    run()
