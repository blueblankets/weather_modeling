"""Capture immutable metadata evidence for the V6 full-history launch gate.

This command fetches exactly the configured checkpoint progress and terminal
ledger objects. It never lists or downloads forecast payload objects.
"""

import argparse
import hashlib
import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CONFIG = ROOT / "configs/intraday_probability_forecast_adapter_v6_full_history_launch.json"


class CaptureError(ValueError):
    pass


def canonical(value):
    return (json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True) + "\n").encode("ascii")


def sha256_bytes(data):
    return hashlib.sha256(data).hexdigest()


def sha256_file(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def load_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def run_json(command):
    proc = subprocess.run(command, text=True, capture_output=True, check=False)
    if proc.returncode != 0:
        raise CaptureError(proc.stderr.strip() or f"command failed: {command}")
    return json.loads(proc.stdout)


def run_bytes(command):
    proc = subprocess.run(command, capture_output=True, check=False)
    if proc.returncode != 0:
        stderr = proc.stderr.decode("utf-8", errors="replace").strip()
        raise CaptureError(stderr or f"command failed: {command}")
    return proc.stdout


def expected_objects(config):
    objects = []
    for family, spec in sorted(config["source_families"].items()):
        root = spec["checkpoint_root"].rstrip("/")
        if not root.startswith("gs://") or "/checkpoints/" not in root:
            raise CaptureError(f"{family}: checkpoint root is not a pinned GCS checkpoint root")
        if family.lower().startswith("rap") or "rap" in root.lower():
            raise CaptureError("RAP evidence is forbidden in the V6 launch gate")
        objects.append((family, "progress", f"{root}/{spec['progress_object']}"))
        objects.append((family, "terminal", f"{root}/{spec['terminal_object']}"))
    return objects


def ensure_metadata_object(uri):
    lowered = uri.lower()
    if lowered.endswith(".json.gz") or "/runs/" in lowered or "/shards/" in lowered:
        raise CaptureError(f"forecast payload object is forbidden: {uri}")


def capture(config_path, output_dir, gcloud, verify_reviewed_lock=False):
    config = load_json(config_path)
    reviewed_lock = None
    lock_path = config.get("evidence_contract", {}).get("reviewed_lock_path")
    if verify_reviewed_lock and lock_path:
        candidate = ROOT / lock_path
        if candidate.is_file():
            reviewed_lock = {(item.get("family"), item.get("role")): item for item in load_json(candidate).get("objects", [])}
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)
    entries = []
    retrieval_started = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    for family, role, uri in expected_objects(config):
        ensure_metadata_object(uri)
        # Reviewed-lock mode pins retrieval to the lock's immutable generation:
        # describe and download the exact versioned URI so a silently rotated
        # current object can never substitute for reviewed evidence.
        retrieve_uri = uri
        if reviewed_lock is not None:
            locked_precheck = reviewed_lock.get((family, role))
            if not locked_precheck or locked_precheck.get("object_uri") != uri:
                raise CaptureError(f"{family}/{role}: config URI is not the reviewed lock URI")
            retrieve_uri = locked_precheck.get("versioned_gs_uri") or ""
            if "#" not in retrieve_uri or not retrieve_uri.startswith(f"{uri}#"):
                raise CaptureError(f"{family}/{role}: reviewed lock lacks a versioned GS URI")
        described = run_json([gcloud, "storage", "objects", "describe", retrieve_uri, "--format=json"])
        generation = str(described.get("generation") or "")
        size = int(described.get("size", -1))
        storage_url = described.get("storage_url") or f"{uri}#{generation}"
        if not generation or "#" not in storage_url or not storage_url.endswith(f"#{generation}"):
            raise CaptureError(f"{family}/{role}: object metadata is not generation-versioned")
        if reviewed_lock is not None:
            locked = reviewed_lock.get((family, role))
            observed = {
                "object_uri": uri, "generation": generation, "versioned_gs_uri": storage_url,
                "size_bytes": size, "gcs_update_time": described.get("update_time"),
            }
            if not locked or any(observed[key] != locked.get(key) for key in observed):
                raise CaptureError(f"{family}/{role}: live GCS object drifted from reviewed evidence lock")
        payload = run_bytes([gcloud, "storage", "cat", storage_url])
        if len(payload) != size:
            raise CaptureError(f"{family}/{role}: downloaded size {len(payload)} != metadata size {size}")
        rel_dir = Path(family)
        file_name = "progress.json" if role == "progress" else "terminal_records.jsonl"
        rel_path = rel_dir / file_name
        metadata_rel = rel_dir / f"{file_name}.gcs_metadata.json"
        full_path = out / rel_path
        metadata_path = out / metadata_rel
        full_path.parent.mkdir(parents=True, exist_ok=True)
        full_path.write_bytes(payload)
        metadata_bytes = canonical(described)
        metadata_path.write_bytes(metadata_bytes)
        entry = {
            "family": family,
            "role": role,
            "object_uri": uri,
            "versioned_gs_uri": storage_url,
            "generation": generation,
            "size_bytes": size,
            "gcs_update_time": described.get("update_time"),
            "gcs_creation_time": described.get("creation_time"),
            "retrieved_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "content_sha256": sha256_bytes(payload),
            "relative_path": str(rel_path).replace("\\", "/"),
            "metadata_relative_path": str(metadata_rel).replace("\\", "/"),
            "metadata_sha256": sha256_bytes(metadata_bytes),
            "metadata_storage_url": storage_url,
        }
        if reviewed_lock is not None:
            locked = reviewed_lock[(family, role)]
            fields = ("object_uri", "generation", "versioned_gs_uri", "size_bytes", "content_sha256", "metadata_sha256", "gcs_update_time")
            if any(entry.get(field) != locked.get(field) for field in fields):
                raise CaptureError(f"{family}/{role}: captured bytes differ from reviewed evidence lock")
        entries.append(entry)
    manifest = {
        "schema_version": 1,
        "capture_id": "v6_full_history_metadata_evidence_v1",
        "config_path": str(Path(config_path).resolve()),
        "config_sha256": sha256_file(config_path),
        "capture_program_sha256": sha256_file(Path(__file__)),
        "retrieval_started_utc": retrieval_started,
        "retrieval_completed_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "object_count": len(entries),
        "entries": entries,
        "payload_object_reads": 0,
    }
    manifest["manifest_sha256"] = sha256_bytes(canonical({k: v for k, v in manifest.items() if k != "manifest_sha256"}))
    manifest_path = out / config["evidence_contract"]["transfer_manifest_name"]
    manifest_path.write_bytes(canonical(manifest))
    return manifest


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", default=str(DEFAULT_CONFIG))
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--gcloud", default="gcloud")
    parser.add_argument("--verify-reviewed-lock", action="store_true", help="fail when live objects differ from the committed reviewed lock")
    args = parser.parse_args(argv)
    try:
        manifest = capture(Path(args.config), Path(args.output_dir), args.gcloud, args.verify_reviewed_lock)
    except (CaptureError, OSError, json.JSONDecodeError) as exc:
        print(f"FAIL-CLOSED: {exc}", file=sys.stderr)
        return 1
    print(json.dumps({
        "status": "ok",
        "object_count": manifest["object_count"],
        "payload_object_reads": manifest["payload_object_reads"],
        "manifest_sha256": manifest["manifest_sha256"],
    }, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
