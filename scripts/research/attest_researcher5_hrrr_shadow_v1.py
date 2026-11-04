"""Pin #51 experimental transfer and no-fit scorer bytes, never fit/score."""
from __future__ import annotations

import json
from pathlib import Path

from recover_researcher5_frozen_source_v1 import ROOT
from freeze_researcher5_hrrr_path_shadow_v1 import DEST, BASE, sha

ATTEST = BASE / "shadow/RUNTIME_ATTESTATION.json"
SHADOW_SCORER = ROOT / "scripts/research/score_researcher5_hrrr_path_shadow_v1.py"
FROZEN_B_SCORER = ROOT / "scripts/research/score_full_history_c1_b_shadow_v1.py"
FEATURE_SCORER = ROOT / "scripts/research/score_researcher5_hrrr_path_gate_v1.py"
PROVENANCE_AMENDMENT = BASE / "SHADOW_INPUT_PROVENANCE_AMENDMENT_v2.md"


def create_or_verify():
    m = json.loads(DEST.read_text())
    if m["status"] != "FROZEN_EXPERIMENTAL_TRANSFER_NOT_REGISTERED_CONFIRMATION":
        raise RuntimeError("forward adapter must be explicitly experimental")
    data = {"status": "NO_FIT_EXPERIMENTAL_TRANSFER_ONLY",
            "transfer_sha256": sha(DEST),
            "shadow_scorer_sha256": sha(SHADOW_SCORER),
            "original_B_scorer_sha256": sha(FROZEN_B_SCORER),
            "A_feature_gate_scorer_sha256": sha(FEATURE_SCORER),
            "input_contract_amendment_sha256": sha(PROVENANCE_AMENDMENT),
            "historical_51_exposed_development_only": True,
            "real_source_producer_not_certified": True}
    blob = (json.dumps(data, indent=2, sort_keys=True) + "\n").encode("utf-8")
    ATTEST.parent.mkdir(parents=True, exist_ok=True)
    if ATTEST.exists():
        if ATTEST.read_bytes() != blob:
            raise RuntimeError("shadow scorer or frozen transfer changed")
    else:
        ATTEST.write_bytes(blob)
    return data


if __name__ == "__main__":
    receipt = create_or_verify()
    print(json.dumps({"status": receipt["status"], "SHA256": sha(ATTEST)}, indent=2))
