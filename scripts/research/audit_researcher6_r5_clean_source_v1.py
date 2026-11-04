"""Independent clean-source replay of the frozen Researcher 5 nonlinear model.

This is an audit adapter, not a new training algorithm. It imports the exact
committed R5 scorer and preserves its model, fold, data and evaluation logic.
The only adaptation reconstructs SHA-identical metadata into a NEW audit
scratch directory when Git converted CRLF to LF in a JSON artifact.

Never traverses or opens the unhanded full-history builder worktree.
No network calls, data downloads, raw source modification or model retuning.
"""
from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
AUDIT_ROOT = ROOT / "reports/research/researcher6_r5_clean_source_audit_v1"
SCRATCH = AUDIT_ROOT / "reconstructed_source_metadata"
SCORED = AUDIT_ROOT / "independently_scored"
REPORT = AUDIT_ROOT / "REPRODUCTION.json"
COMMITTED = AUDIT_ROOT / "committed_reference"
R5_COMMIT = "3b63cf6"
R5_SCRIPT_REL = "scripts/research/score_researcher5_nonlinear_c1b_v1.py"
R5_SCRIPT = COMMITTED / R5_SCRIPT_REL
R5_SCRIPT_SHA = "7577a4e3a183793895c5428163d9ecc012b4cfb4eca72fe1413add110b8b4495"
REGISTRY_REL = "experiments/registry/researcher5_nonlinear_c1b_v1.json"
REGISTRY_SHA = "e1205b3946867ad38ee4a12d59d51b0730edce149dc86398408f19ca8436e683"
B_PRED_SHA = "1f1cb3b930ff6312bb1ac38926b5b65fd0b7c9def9a52e6d0e9b3c1c7cc7660c"
B_SIDECAR_SHA = "4c6cb42ab2a35b5b0a6863c32034444065c2555e94626e17397bf2f75ae88375"
FAMILY_CFG_SHA = "79c0f8c688db8086d97d4a8018b10ba368c5058bd91363f84c5d489a00515e3f"
PARENT_CFG_SHA = "2cb35f1cf982786422c88819cc227234fb2f9b79d24b6ec330648f4273d9ce26"
ORIGINAL_SCORED = COMMITTED / "reports/research/researcher5_nonlinear_c1b_v1/scored"
ORIGINAL_SCORED_SHA = "55a48f98607743df6f3e034fa1d2ceafae1fa41c9b7540d82c19a39d41cd35ca"

reconstructed: dict[str, dict] = {}
source_redirects: dict[str, dict] = {}


def sha_bytes(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def sha_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as file:
        for block in iter(lambda: file.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def committed_file(relative_path: str, expected_sha: str | None = None) -> Path:
    """Stage exact bytes of R5's public committed Git object, never its checkout."""
    result = subprocess.run(
        ["git", "show", f"{R5_COMMIT}:{relative_path}"],
        cwd=ROOT, capture_output=True, check=True,
    )
    raw = result.stdout
    if expected_sha is not None and sha_bytes(raw) != expected_sha:
        raise ValueError(f"published Git object hash differs: {relative_path}")
    dest = COMMITTED / relative_path
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists() and dest.read_bytes() != raw:
        raise ValueError(f"staged committed object changed: {dest}")
    dest.write_bytes(raw)
    return dest


def frozen_metadata(
    clean: Path,
    expected_sha: str,
    expected_bytes: int | None = None,
) -> Path:
    """Recover *exact* pinned bytes from a known CRLF-to-LF conversion.

    Refuse mutation, ambiguous repairs, unexpected content/size and files
    sourced outside a clean approved checkout. No silent hash bypass.
    """
    clean = clean.resolve()
    clean.relative_to(ROOT.resolve())  # reject any other tree
    if not clean.is_file():
        raise FileNotFoundError(f"missing clean tracked source: {clean}")
    raw = clean.read_bytes()
    if sha_bytes(raw) == expected_sha and (expected_bytes is None or len(raw) == expected_bytes):
        return clean
    if clean.suffix != ".json":
        raise ValueError(f"source mismatch is not JSON: {clean}")
    repaired = raw.replace(b"\n", b"\r\n") if b"\n" in raw and b"\r\n" not in raw else b""
    if (not repaired or sha_bytes(repaired) != expected_sha
            or (expected_bytes is not None and len(repaired) != expected_bytes)):
        raise ValueError(f"source differs by more than CRLF-to-LF normalization: {clean}")
    relative = clean.relative_to(ROOT.resolve())
    staged = SCRATCH / relative
    staged.parent.mkdir(parents=True, exist_ok=True)
    if staged.exists() and staged.read_bytes() != repaired:
        raise ValueError(f"staging path already contains conflicting bytes: {staged}")
    staged.write_bytes(repaired)
    assert sha_file(staged) == expected_sha
    reconstructed[str(relative).replace("\\", "/")] = {
        "clean_checkout_sha256": sha_bytes(raw),
        "restored_sha256": expected_sha,
        "original_bytes": len(raw),
        "canonical_bytes": len(repaired),
        "sole_difference": "CRLF normalized to LF by Git checkout",
        "restored_crlf_count": raw.count(b"\n"),
    }
    return staged


def load_r5_scorer():
    committed_file(R5_SCRIPT_REL, R5_SCRIPT_SHA)
    committed_file(REGISTRY_REL, REGISTRY_SHA)
    committed_file(
        "reports/research/researcher5_nonlinear_c1b_v1/scored/scored_rows.csv.gz",
        ORIGINAL_SCORED_SHA,
    )
    committed_file("reports/research/researcher5_nonlinear_c1b_v1/scored/metrics.json")
    if sha_file(R5_SCRIPT) != R5_SCRIPT_SHA:
        raise RuntimeError("published R5 scorer code not verified")
    script_dir = ROOT / "scripts/research"
    sys.path.insert(0, str(script_dir))
    spec = importlib.util.spec_from_file_location("clean_researcher5_scorer", R5_SCRIPT)
    assert spec is not None and spec.loader is not None
    r5 = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(r5)
    r5.ROOT = ROOT
    r5.REGISTRY = COMMITTED / REGISTRY_REL
    r5.B_PREDICTIONS = ROOT / "reports/research/full_history_feature_mechanisms_v1/scored/B/predictions.csv.gz"
    if sha_file(r5.REGISTRY) != REGISTRY_SHA:
        raise RuntimeError("R5 frozen experiment registry changed")
    if sha_file(r5.B_PREDICTIONS) != B_PRED_SHA:
        raise RuntimeError("R5 frozen B weather predictions changed")
    r5.family.ROOT = ROOT
    r5.family.CFG = ROOT / "reports/research/full_history_feature_mechanisms_v1/config.json"
    if sha_file(r5.family.CFG) not in {FAMILY_CFG_SHA}:
        # Original config may have had CRLF converted to LF by Git.
        r5.family.CFG = frozen_metadata(r5.family.CFG, FAMILY_CFG_SHA)
    assert sha_file(r5.family.CFG) == FAMILY_CFG_SHA
    # R5's original resolver may inspect the dirty, unhanded upstream worktree.
    # Replace it unconditionally with this fail-closed clean-only resolver.
    def strictly_clean_reference(relative_path: str, expected_sha: str, expected_bytes: int | None = None) -> Path:
        requested = Path(relative_path)
        if requested.is_absolute():
            requested.resolve().relative_to(ROOT.resolve())
            actual = requested
        else:
            actual = ROOT / requested
        return frozen_metadata(actual, expected_sha, expected_bytes)

    r5.verified_reference = strictly_clean_reference
    original_resolve = r5.family.resolve
    def resolve_parent_config(value: str) -> Path:
        path = Path(value)
        if str(path).replace("\\", "/") == "reports/research/full_history_c1_baseline_v1/config.json":
            return frozen_metadata(ROOT / path, PARENT_CFG_SHA)
        # B.MANIFEST.json embeds an absolute source-worktree output path.
        # Intercept it *before* any I/O can occur on the foreign worktree.
        normalized = str(value).replace("\\", "/")
        suffix = "/reports/research/full_history_feature_mechanisms_v1/sidecars/B.csv.gz"
        if path.is_absolute() and normalized.endswith(suffix):
            clean_sidecar = ROOT / "reports/research/full_history_feature_mechanisms_v1/sidecars/B.csv.gz"
            if sha_file(clean_sidecar) != B_SIDECAR_SHA:
                raise RuntimeError("clean local B sidecar does not match source manifest")
            source_redirects["B_sidecar"] = {
                "source_manifest_reference": "external_absolute_path" + suffix,
                "actual_read_relative_path": str(clean_sidecar.relative_to(ROOT)).replace("\\", "/"),
                "actual_sha256": B_SIDECAR_SHA,
                "foreign_source_path_opened": False,
            }
            return clean_sidecar
        if path.is_absolute():
            # An unknown absolute source would break the clean-only boundary.
            path.resolve().relative_to(ROOT.resolve())
        return original_resolve(value)

    r5.family.resolve = resolve_parent_config
    r5.OUTPUT = SCORED
    return r5


def compare_replay(r5, result: dict) -> dict:
    """Compare independently trained row outputs to R5 published scored rows."""
    original = ORIGINAL_SCORED / "scored_rows.csv.gz"
    fresh = SCORED / "scored_rows.csv.gz"
    original_rows = {}
    with gzip.open(original, "rt", encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            key = tuple(row[x] for x in ("station", "fold_id", "event_local_date", "decision_time_utc"))
            if key in original_rows:
                raise ValueError("duplicate R5 saved prediction key")
            original_rows[key] = row
    count = 0
    errors = {"b_location_f": 0.0, "candidate_location_f": 0.0, "candidate_crps_f": 0.0}
    folds = set()
    with gzip.open(fresh, "rt", encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            key = tuple(row[x] for x in ("station", "fold_id", "event_local_date", "decision_time_utc"))
            if key not in original_rows:
                raise ValueError(f"extra or missing scorer key: {key}")
            ref = original_rows.pop(key)
            for field in errors:
                errors[field] = max(errors[field], abs(float(row[field]) - float(ref[field])))
            if (row["selected_blend"] != ref["selected_blend"]
                    or float(row["label_max_temp_f"]) != float(ref["label_max_temp_f"])):
                raise ValueError(f"different blend or label at {key}")
            folds.add(key[:2])
            count += 1
    if original_rows or count != 42657 or len(folds) != 28:
        raise ValueError("saved prediction count, keys or folds differ")
    if any(value > 1e-7 for value in errors.values()):
        raise ValueError(f"independently trained model differs from saved R5 predictions: {errors}")
    r5_metrics = json.loads((ORIGINAL_SCORED / "metrics.json").read_text(encoding="utf-8"))
    delta = abs(result["equal_station_date_candidate_minus_b_crps_f"] -
                r5_metrics["equal_station_date_candidate_minus_b_crps_f"])
    if delta > 1e-9:
        raise ValueError(f"pooled score changed on replay: {delta}")
    return {
        "matched_scored_decisions": count,
        "matched_station_folds": len(folds),
        "max_saved_row_absolute_difference": errors,
        "pooled_score_absolute_difference": delta,
        "original_scored_sha256": sha_file(original),
        "clean_replay_scored_sha256": sha_file(fresh),
    }


def run(*, score: bool) -> dict:
    r5 = load_r5_scorer()
    # No new candidate, search or tuning: call R5's already-frozen scorer.
    result = r5.run(preflight_only=not score)
    if "B_sidecar" not in source_redirects:
        raise RuntimeError("absolute B sidecar path was not intercepted; cannot claim isolation")
    output = {
        "audit_id": "researcher6_r5_clean_source_audit_v1",
        "r5_code_sha256": sha_file(R5_SCRIPT),
        "r5_published_git_commit": R5_COMMIT,
        "r5_registry_sha256": sha_file(r5.REGISTRY),
        "frozen_B_sha256": sha_file(r5.B_PREDICTIONS),
        "canonical_stage1_manifest_sha256": "3c9f3d456b4a90efaae1867c2446cd7310f7b8d53c162cdf5c799095885b3325",
        "metadata_reconstruction": reconstructed,
        "source_resolution": source_redirects,
        "no_dirty_builder_access": True,
        "no_external_data_downloads": True,
        "score_reproduced": score,
        "original_baseline_reproduction": json.loads(
            (SCORED / "PARENT_REPRODUCTION.json").read_text(encoding="utf-8")
        ),
    }
    if score:
        output["candidate"] = {
            "verdict": result["verdict"],
            "pooled_delta_crps_f": result["equal_station_date_candidate_minus_b_crps_f"],
            "date_bootstrap_ci95": result["station_date_bootstrap_95pct_ci"],
        }
        output["output_comparison"] = compare_replay(r5, result)
    AUDIT_ROOT.mkdir(parents=True, exist_ok=True)
    REPORT.write_text(json.dumps(output, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps(output, indent=2, sort_keys=True), flush=True)
    return output


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    group = p.add_mutually_exclusive_group(required=True)
    group.add_argument("--preflight-only", action="store_true")
    group.add_argument("--score", action="store_true")
    args = p.parse_args()
    run(score=args.score)
