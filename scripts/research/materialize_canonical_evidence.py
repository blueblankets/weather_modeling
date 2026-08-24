"""Fail-closed materializer for small, manifest-bound canonical evidence.

The evidence map is authoritative for destination paths, expected sizes, and
SHA-256 values. Sources must be inside the explicitly supplied read-only mirror;
destinations must be inside this repository's ignored evidence roots. The
complete map is staged before publication so a missing or mismatched object
cannot leave a partially materialized contract.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import tempfile
from pathlib import Path


ALLOWED_DEST_ROOTS = (
    Path("data/raw"),
    Path("data/external"),
    Path("data/processed"),
    Path("reports/research"),
    Path("data/market_candles"),
)


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def inside(path: Path, root: Path) -> bool:
    try:
        path.relative_to(root)
    except ValueError:
        return False
    return True


def load_entries(map_path: Path, mirror: Path, repo: Path) -> list[dict]:
    document = json.loads(map_path.read_text(encoding="utf-8"))
    entries = document.get("entries")
    if not isinstance(entries, list) or not entries:
        raise ValueError("evidence map must contain a non-empty entries list")
    checked: list[dict] = []
    for entry in entries:
        required = {"id", "destination", "expected_size_bytes", "expected_sha256"}
        if not required.issubset(entry):
            raise ValueError(f"entry missing fields: {entry!r}")
        source_rel = entry.get("candidate_relative_to_mirror")
        if not source_rel:
            raise ValueError(f"entry has no materializable candidate: {entry['id']}")
        source = (mirror / source_rel).resolve()
        destination = (repo / entry["destination"]).resolve()
        if not inside(source, mirror.resolve()):
            raise ValueError(f"source escapes mirror: {entry['id']}")
        if not any(inside(destination, (repo / root).resolve()) for root in ALLOWED_DEST_ROOTS):
            raise ValueError(f"destination is outside an ignored evidence root: {entry['id']}")
        checked.append({**entry, "source": source, "destination_path": destination})
    return checked


def verify(entries: list[dict]) -> None:
    errors: list[str] = []
    for entry in entries:
        source = entry["source"]
        if not source.is_file():
            errors.append(f"{entry['id']}: source absent: {source}")
            continue
        actual_size = source.stat().st_size
        actual_hash = sha256(source)
        if actual_size != int(entry["expected_size_bytes"]):
            errors.append(f"{entry['id']}: size {actual_size} != {entry['expected_size_bytes']}")
        if actual_hash != entry["expected_sha256"].lower():
            errors.append(f"{entry['id']}: sha256 {actual_hash} != {entry['expected_sha256']}")
    if errors:
        raise ValueError("evidence verification failed:\n" + "\n".join(errors))


def materialize(entries: list[dict], repo: Path, dry_run: bool) -> int:
    verify(entries)
    existing = []
    for entry in entries:
        destination = entry["destination_path"]
        if destination.exists():
            if not destination.is_file() or destination.stat().st_size != int(entry["expected_size_bytes"]) or sha256(destination) != entry["expected_sha256"].lower():
                raise ValueError(f"refusing to overwrite mismatched destination: {destination}")
            existing.append(destination)
    if dry_run:
        for entry in entries:
            state = "already exact" if entry["destination_path"] in existing else "would publish"
            print(f"{state}: {entry['id']} -> {entry['destination']}")
        return 0
    if len(existing) == len(entries):
        print("all destinations already exact; nothing to publish")
        return 0
    stage_parent = repo / ".evidence-materialize-staging"
    stage_parent.mkdir(exist_ok=True)
    stage = Path(tempfile.mkdtemp(prefix="bundle-", dir=stage_parent))
    try:
        for entry in entries:
            staged = stage / entry["destination"]
            staged.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(entry["source"], staged)
            if staged.stat().st_size != int(entry["expected_size_bytes"]) or sha256(staged) != entry["expected_sha256"].lower():
                raise ValueError(f"staged verification failed: {entry['id']}")
        for entry in entries:
            destination = entry["destination_path"]
            if destination.exists():
                continue
            staged = stage / entry["destination"]
            destination.parent.mkdir(parents=True, exist_ok=True)
            os.replace(staged, destination)
        print(f"published {len(entries) - len(existing)} exact evidence objects")
    finally:
        shutil.rmtree(stage, ignore_errors=True)
        try:
            stage_parent.rmdir()
        except OSError:
            pass
    return 0


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--map", dest="map_path", required=True, type=Path)
    parser.add_argument("--mirror", required=True, type=Path)
    parser.add_argument("--repo", type=Path, default=Path(__file__).resolve().parents[2])
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    try:
        entries = load_entries(args.map_path.resolve(), args.mirror.resolve(), args.repo.resolve())
        return materialize(entries, args.repo.resolve(), args.dry_run)
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        print(f"FAIL CLOSED: {exc}", flush=True)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
