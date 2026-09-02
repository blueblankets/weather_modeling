from __future__ import annotations

import hashlib
import importlib.util
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parent.parent
PROGRAM = ROOT / "scripts/research/evaluate_intraday_probability_model_v2_ablations.py"
SPEC = importlib.util.spec_from_file_location("model_v2_ablations", PROGRAM)
assert SPEC and SPEC.loader
ABLATION = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(ABLATION)


def test_ablation_contract_rejects_changed_bytes(tmp_path: Path) -> None:
    path = tmp_path / "accepted.json"
    path.write_bytes(b"accepted\n")
    contract = {
        "path": str(path),
        "bytes": path.stat().st_size,
        "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
    }
    assert ABLATION.verify_contract(contract, "fixture") == path

    path.write_bytes(path.read_bytes() + b"changed")
    with pytest.raises(ABLATION.AblationAuditError, match="size mismatch"):
        ABLATION.verify_contract(contract, "fixture")


@pytest.mark.parametrize(
    "features",
    [
        ["known", "unknown"],
        ["known", "known"],
    ],
)
def test_ablation_rejects_unknown_or_duplicate_features(features: list[str]) -> None:
    with pytest.raises(ABLATION.AblationAuditError, match="invalid feature list"):
        ABLATION.evaluate_variant(
            trainer=None,
            rows=[],
            folds=[],
            base_config={
                "feature_allowlist": ["known"],
                "thresholds_f": [65.0],
                "model": {},
            },
            variant={"name": "invalid", "features": features},
            bootstrap={"resamples": 10, "seed": 1},
        )
