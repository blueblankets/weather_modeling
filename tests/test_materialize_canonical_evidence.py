"""Focused fail-closed behavior tests for the canonical evidence materializer.

Covers exactly the four behaviors not exercised by higher-order acceptance
flows: embedded-hash rejection, all-or-nothing staging (atomicity),
idempotent re-publication, and repository/path-safety enforcement.
"""

from __future__ import annotations

import hashlib
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MATERIALIZER = ROOT / "scripts/research/materialize_canonical_evidence.py"


def canon(value) -> bytes:
    return (json.dumps(value, sort_keys=True, separators=(",", ":")) + "\n").encode()


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def build_fixture(tmp_path: Path, *, corrupt: bool = False,
                  bad_entry: str | None = None) -> tuple[Path, Path, Path]:
    mirror = tmp_path / "mirror"
    repo = tmp_path / "repo"
    (mirror / "src").mkdir(parents=True)
    (repo / "data" / "processed").mkdir(parents=True)

    good_payload = b'{"ok": true}\n'
    (mirror / "src" / "good.json").write_bytes(good_payload)
    bad_payload = b'{"bad": true}\n'
    (mirror / "src" / "bad.json").write_bytes(bad_payload)

    entries = [
        {
            "id": "good.object",
            "destination": "data/processed/evidence/good.json",
            "expected_size_bytes": len(good_payload),
            "expected_sha256": sha(good_payload),
            "candidate_relative_to_mirror": "src/good.json",
        }
    ]
    if bad_entry == "hash":
        entries.append(
            {
                "id": "corrupt.object",
                "destination": "data/processed/evidence/bad.json",
                "expected_size_bytes": len(bad_payload),
                # claim a different hash than the staged bytes carry
                "expected_sha256": sha(b"tampered"),
                "candidate_relative_to_mirror": "src/bad.json",
            }
        )
    elif bad_entry == "escape":
        entries.append(
            {
                "id": "escaping.object",
                "destination": "../../outside.json",
                "expected_size_bytes": len(bad_payload),
                "expected_sha256": sha(bad_payload),
                "candidate_relative_to_mirror": "src/bad.json",
            }
        )
    elif bad_entry == "size":
        entries.append(
            {
                "id": "wrong.size",
                "destination": "data/processed/evidence/bad.json",
                "expected_size_bytes": len(bad_payload) + 1,
                "expected_sha256": sha(bad_payload),
                "candidate_relative_to_mirror": "src/bad.json",
            }
        )
    elif corrupt:
        (mirror / "src" / "good.json").write_bytes(b'{"mutated": true}\n')

    map_path = tmp_path / "map.json"
    map_path.write_bytes(canon({"schema_version": 1, "entries": entries}))
    return map_path, mirror, repo


def run_materializer(map_path: Path, mirror: Path, repo: Path, *extra: str):
    return subprocess.run(
        [sys.executable, str(MATERIALIZER), "--map", str(map_path),
         "--mirror", str(mirror), "--repo", str(repo), *extra],
        capture_output=True, text=True, check=False,
    )


def test_mismatched_source_hash_fails_closed_and_publishes_nothing(tmp_path):
    map_path, mirror, repo = build_fixture(tmp_path, bad_entry="hash")
    proc = run_materializer(map_path, mirror, repo)
    assert proc.returncode == 2
    assert "FAIL CLOSED" in proc.stdout
    assert not (repo / "data/processed/evidence/good.json").exists()
    assert not (repo / "data/processed/evidence/bad.json").exists()


def test_single_bad_entry_blocks_whole_bundle_atomicity(tmp_path):
    map_path, mirror, repo = build_fixture(tmp_path, bad_entry="size")
    proc = run_materializer(map_path, mirror, repo)
    assert proc.returncode == 2
    assert "size" in proc.stdout
    assert not (repo / "data/processed/evidence").exists() or not any(
        (repo / "data/processed/evidence").iterdir()
    )


def test_successful_publication_is_idempotent(tmp_path):
    map_path, mirror, repo = build_fixture(tmp_path)
    first = run_materializer(map_path, mirror, repo)
    assert first.returncode == 0, first.stdout + first.stderr
    target = repo / "data/processed/evidence/good.json"
    assert target.is_file()
    assert sha(target.read_bytes()) == sha(b'{"ok": true}\n')
    second = run_materializer(map_path, mirror, repo)
    assert second.returncode == 0
    assert "nothing to publish" in second.stdout


def test_destination_escape_outside_allowed_roots_rejected(tmp_path):
    map_path, mirror, repo = build_fixture(tmp_path, bad_entry="escape")
    proc = run_materializer(map_path, mirror, repo)
    assert proc.returncode == 2
    assert "ignored evidence root" in proc.stdout
