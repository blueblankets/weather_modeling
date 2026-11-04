"""Pin the final no-fit Researcher 5 shadow runtime to trusted local source.

The final nonlinear models are already frozen. This attestation binds those
model bytes to the concrete scoring/evaluation interface code, avoiding a
mutable scorer silently reinterpreting a fixed model manifest.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
BASE = ROOT / "reports/research/researcher5_nonlinear_c1b_v1"
MODEL = BASE / "shadow_model_v1/MANIFEST.json"
CONTRACT = BASE / "shadow_model_v1/RUNTIME_ATTESTATION.json"
FILES = {
    "model_freezer": "scripts/research/freeze_researcher5_shadow_v1.py",
    "shadow_scorer": "scripts/research/score_researcher5_shadow_v1.py",
    "coverage_evaluator": "scripts/research/evaluate_researcher5_shadow_v1.py",
    "original_b_scorer": "scripts/research/score_full_history_c1_b_shadow_v1.py",
    "frozen_model_manifest": "reports/research/researcher5_nonlinear_c1b_v1/shadow_model_v1/MANIFEST.json",
}


def sha(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def expected_contract() -> dict:
    manifest = json.loads(MODEL.read_text(encoding="utf-8"))
    if manifest.get("status") != "FROZEN_EXPERIMENTAL_NO_PROMOTION":
        raise RuntimeError("cannot attest nonexperimental or nonfrozen model")
    return {
        "status": "EXPERIMENTAL_SHADOW_RUNTIME_PINNED_NO_PROMOTION",
        "schema_version": 1,
        "source_files_sha256": {name: {"path": path, "sha256": sha(ROOT / path)}
                                for name, path in FILES.items()},
        "stations": {st: {
            "path": f"reports/research/researcher5_nonlinear_c1b_v1/shadow_model_v1/{entry['booster_path']}",
            "sha256": entry["booster_sha256"],
        } for st, entry in manifest["stations"].items()},
        "parent_frozen_sha256": manifest["source_c1b_frozen_model_sha256"],
        "source_receipt_and_producer_certification_pending": True,
    }


def create_or_verify():
    new = expected_contract()
    if CONTRACT.exists():
        old = json.loads(CONTRACT.read_text(encoding="utf-8"))
        if old != new:
            raise RuntimeError("runtime/source/model code changed after immutable attestation")
        return old
    CONTRACT.write_bytes((json.dumps(new, sort_keys=True, indent=2) + "\n").encode("utf-8"))
    return new


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--create-or-verify", action="store_true", required=True)
    p.parse_args()
    result = create_or_verify()
    print(json.dumps({"status": result["status"], "source_code_entries": len(result["source_files_sha256"]),
                      "model_entries": len(result["stations"]), "sha256": sha(CONTRACT)}, indent=2))
