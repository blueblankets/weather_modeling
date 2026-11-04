"""Rebuild byte-pinned historical JSON evidence from an immutable Git commit.

Git's `text eol=lf` rules normalize committed historical JSON that was
originally CRLF, invalidating the historical *raw-byte* SHA-256. This helper
recovers the original bytes from the original committed Git blob, without
opening or using any other worktree. Recovery is accepted only after the
original expected size and cryptographic hash are matched exactly.

Recovered files live under this experiment's ignored local data/interim area;
they are read-only source inputs, never substitutions in the canonical tree.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
SOURCE_COMMIT = "1efc109"
TARGET = ROOT / "data/interim/researcher5_frozen_source_release_v1"


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def recover(relative: str, expected_sha: str, expected_size: int | None = None) -> tuple[Path, dict]:
    path = Path(relative)
    if path.is_absolute() or ".." in path.parts or path.suffix.lower() != ".json":
        raise ValueError("only repository-relative, tracked JSON evidence can be recovered")
    if len(expected_sha) != 64:
        raise ValueError("expected sha256 must be specified")
    # Neither read nor access any other worktree, including the historic dirty
    # release tree. This commit is pinned by the research preregistration.
    result = subprocess.run(
        ["git", "show", f"{SOURCE_COMMIT}:{path.as_posix()}"],
        cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False,
    )
    if result.returncode:
        raise RuntimeError(f"immutable source blob unavailable: {path.as_posix()}")
    raw = result.stdout
    raw_sha = sha(raw)
    candidates = [("exact_blob", raw)]
    if b"\r" not in raw and b"\n" in raw:
        candidates.append(("git_eol_lf_to_historical_crlf", raw.replace(b"\n", b"\r\n")))
    match = next(((method, payload) for method, payload in candidates
                  if sha(payload) == expected_sha and
                  (expected_size is None or len(payload) == expected_size)), None)
    if match is None:
        raise RuntimeError(f"no byte-exact Git recovery for {relative}; expected sha256={expected_sha}")
    method, data = match
    destination = TARGET / path
    destination.parent.mkdir(parents=True, exist_ok=True)
    if destination.exists():
        if sha(destination.read_bytes()) != expected_sha:
            raise RuntimeError(f"cached source evidence was altered: {destination}")
    else:
        staging = destination.with_name(destination.name + ".tmp")
        staging.write_bytes(data)
        os.replace(staging, destination)
    receipt = {
        "path": relative, "git_revision": SOURCE_COMMIT,
        "git_blob_sha256": raw_sha, "recovery": method,
        "original_sha256": expected_sha, "original_bytes": len(data),
        "recovered_path": destination.relative_to(ROOT).as_posix(),
        "source_worktrees_accessed": False,
    }
    return destination, receipt


def release() -> list[dict]:
    cfg = json.loads((ROOT / "reports/research/full_history_feature_mechanisms_v1/config.json").read_text())
    objects = [(x["path"], x["sha256"], x.get("bytes"))
               for x in cfg["parent"]["artifacts"].values()
               if x["path"].endswith(".json")]
    objects.append((cfg["families"]["B"]["manifest_path"],
                    "22a2a90c45738f6bfbe978b853e1c0a9231c5fff0eb63c704c6bff045f91ad62", 3340))
    receipts = [recover(p, h, size)[1] for p, h, size in objects]
    return receipts


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    result = {"status": "EXACT_GIT_BLOB_RECOVERY_PASS", "sources": release(), "input_downloads": False}
    serialized = json.dumps(result, sort_keys=True, indent=2) + "\n"
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(serialized, encoding="utf-8")
    print(serialized)


if __name__ == "__main__":
    main()
