#!/usr/bin/env python3
"""Rebind retained NBM source-recheck paths after proving byte equivalence.

This is an assembly/provenance repair only.  It does not inspect forecast
values, alter source-recheck evidence, recollect data, or change the locked
NBM evaluator/config.  The output is emitted only when the supplied retained
NBM and comparator files hash exactly to the two inputs recorded by the
original source-recheck manifest.
"""

from __future__ import annotations

import argparse
import copy
import hashlib
import json
import re
from pathlib import Path
from typing import Any, Mapping


HASH_RE = re.compile(r"[0-9a-f]{64}")
EXPECTED_TOOL = "recheck_nbm_feature_sources"
EXPECTED_KINDS = {"nbm", "comparator"}


class IdentityRepairError(RuntimeError):
    """Raised when retained bytes cannot prove the requested identity rebind."""


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _validated_inputs(manifest: Mapping[str, Any]) -> dict[str, Mapping[str, Any]]:
    if manifest.get("tool") != EXPECTED_TOOL:
        raise IdentityRepairError("wrong source-recheck tool")
    if manifest.get("complete") is not True:
        raise IdentityRepairError("source recheck is incomplete")
    if manifest.get("errors") != [] or manifest.get("conflicted_sources") != []:
        raise IdentityRepairError("source recheck contains errors or conflicts")

    inputs = manifest.get("inputs")
    if not isinstance(inputs, list) or len(inputs) != 2:
        raise IdentityRepairError("source recheck must bind exactly two inputs")

    by_kind: dict[str, Mapping[str, Any]] = {}
    for item in inputs:
        if not isinstance(item, Mapping) or item.get("status") != "ok":
            raise IdentityRepairError("source-recheck input is not valid")
        kind = str(item.get("kind", ""))
        digest = str(item.get("sha256", "")).lower()
        path = str(item.get("path", ""))
        if kind not in EXPECTED_KINDS or kind in by_kind:
            raise IdentityRepairError(f"unexpected or duplicate input kind: {kind!r}")
        if not path:
            raise IdentityRepairError(f"missing original path for {kind}")
        if not HASH_RE.fullmatch(digest):
            raise IdentityRepairError(f"malformed recorded SHA-256 for {kind}")
        by_kind[kind] = item

    if set(by_kind) != EXPECTED_KINDS:
        raise IdentityRepairError("source recheck does not contain NBM and comparator")
    return by_kind


def build_rebound_manifest(
    source_manifest_path: Path,
    *,
    nbm_path: Path,
    comparator_path: Path,
) -> dict[str, Any]:
    try:
        source_bytes = source_manifest_path.read_bytes()
        manifest = json.loads(source_bytes)
    except (OSError, json.JSONDecodeError) as exc:
        raise IdentityRepairError(
            f"cannot read source-recheck manifest: {source_manifest_path}"
        ) from exc
    if not isinstance(manifest, Mapping):
        raise IdentityRepairError("source-recheck manifest must be an object")

    original_inputs = _validated_inputs(manifest)
    supplied = {"nbm": nbm_path, "comparator": comparator_path}
    proof: dict[str, dict[str, str]] = {}
    for kind, path in supplied.items():
        resolved = path.resolve()
        if not resolved.is_file():
            raise IdentityRepairError(f"retained {kind} file is missing: {resolved}")
        observed = file_sha256(resolved)
        expected = str(original_inputs[kind]["sha256"]).lower()
        if observed != expected:
            raise IdentityRepairError(
                f"retained {kind} SHA-256 mismatch: expected={expected} observed={observed}"
            )
        proof[kind] = {
            "original_path": str(original_inputs[kind]["path"]),
            "materialized_path": str(resolved),
            "sha256": observed,
        }

    rebound = copy.deepcopy(dict(manifest))
    for item in rebound["inputs"]:
        kind = str(item["kind"])
        item["path"] = proof[kind]["materialized_path"]

    rebound["identity_binding_repair"] = {
        "mode": "path_rebind_after_exact_sha256_equivalence",
        "original_source_recheck_manifest_path": str(source_manifest_path.resolve()),
        "original_source_recheck_manifest_sha256": hashlib.sha256(source_bytes).hexdigest(),
        "forecast_byte_equivalence": proof,
        "source_recheck_evidence_modified": False,
    }
    return rebound


def write_rebound_manifest(
    source_manifest_path: Path,
    *,
    nbm_path: Path,
    comparator_path: Path,
    output_path: Path,
) -> dict[str, Any]:
    rebound = build_rebound_manifest(
        source_manifest_path,
        nbm_path=nbm_path,
        comparator_path=comparator_path,
    )
    if output_path.exists():
        raise IdentityRepairError(f"refusing to overwrite output: {output_path}")
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(
        json.dumps(rebound, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return rebound


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--source-recheck-manifest", type=Path, required=True)
    parser.add_argument("--nbm-jsonl", type=Path, required=True)
    parser.add_argument("--comparator-jsonl", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()

    rebound = write_rebound_manifest(
        args.source_recheck_manifest,
        nbm_path=args.nbm_jsonl,
        comparator_path=args.comparator_jsonl,
        output_path=args.output,
    )
    print(json.dumps(rebound["identity_binding_repair"], indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
