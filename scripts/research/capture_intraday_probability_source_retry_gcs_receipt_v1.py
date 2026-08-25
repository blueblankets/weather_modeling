"""Capture a generation-pinned receipt for a published targeted retry package."""

from __future__ import annotations

import argparse
import base64
import hashlib
import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[2]
UTC = timezone.utc
DEFAULT_LOCAL_ROOT = (
    ROOT / "data/raw/intraday_probability_source_gap_retries_v1"
)
DEFAULT_OUTPUT = (
    ROOT
    / "reports/research/intraday_probability_forecast_adapter_v6/"
    "source_gap_retry_v1/gcs_publication_receipt.json"
)


class CaptureError(ValueError):
    pass


def canonical(value: Any) -> bytes:
    return (
        json.dumps(value, sort_keys=True, separators=(",", ":")) + "\n"
    ).encode("ascii")


def sha_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def md5_file_b64(path: Path) -> str:
    digest = hashlib.md5(usedforsecurity=False)
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return base64.b64encode(digest.digest()).decode("ascii")


def list_objects(gcloud: str, prefix: str) -> list[dict[str, Any]]:
    command = [
        gcloud,
        "storage",
        "objects",
        "list",
        f"{prefix}/**",
        "--raw",
        "--format=json(name,generation,size,md5Hash,crc32c,updated)",
    ]
    completed = subprocess.run(
        command, capture_output=True, text=True, check=False
    )
    if completed.returncode:
        raise CaptureError(
            f"gcloud object listing failed: {completed.stderr.strip()}"
        )
    try:
        values = json.loads(completed.stdout)
    except json.JSONDecodeError as exc:
        raise CaptureError("gcloud object listing is not JSON") from exc
    if not isinstance(values, list):
        raise CaptureError("gcloud object listing is not a list")
    return values


def capture(
    gcloud: str, local_root: Path, prefix: str, output: Path
) -> dict[str, Any]:
    if not prefix.startswith("gs://") or prefix.endswith("/"):
        raise CaptureError("GCS prefix must be a normalized gs:// URI")
    manifest_path = local_root / "publication_manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    expected = {
        row["relative_path"]: row for row in manifest.get("files", [])
    }
    expected["publication_manifest.json"] = {
        "relative_path": "publication_manifest.json",
        "size_bytes": manifest_path.stat().st_size,
        "content_sha256": sha_file(manifest_path),
    }
    prefix_without_scheme = prefix.removeprefix("gs://")
    bucket, object_prefix = prefix_without_scheme.split("/", 1)
    observed = {}
    for item in list_objects(gcloud, prefix):
        name = item.get("name")
        marker = object_prefix + "/"
        if not isinstance(name, str) or not name.startswith(marker):
            raise CaptureError("cloud object escaped the requested prefix")
        relative = name[len(marker) :]
        if relative in observed:
            raise CaptureError(f"duplicate live cloud object: {relative}")
        observed[relative] = item
    if set(observed) != set(expected):
        raise CaptureError(
            f"cloud/local object bijection failed: cloud={len(observed)} "
            f"local={len(expected)}"
        )

    entries = []
    for relative in sorted(expected):
        local = local_root / relative
        locked, cloud = expected[relative], observed[relative]
        if not local.is_file():
            raise CaptureError(f"missing local publication object: {relative}")
        if int(cloud.get("size", -1)) != int(locked["size_bytes"]):
            raise CaptureError(f"cloud size mismatch: {relative}")
        if cloud.get("md5Hash") != md5_file_b64(local):
            raise CaptureError(f"cloud MD5 mismatch: {relative}")
        generation = str(cloud.get("generation") or "")
        if not generation.isdigit():
            raise CaptureError(f"missing cloud generation: {relative}")
        object_uri = f"gs://{bucket}/{object_prefix}/{relative}"
        entries.append(
            {
                "relative_path": relative,
                "object_uri": object_uri,
                "generation": generation,
                "versioned_gs_uri": f"{object_uri}#{generation}",
                "size_bytes": int(cloud["size"]),
                "content_sha256": locked["content_sha256"],
                "md5_b64": cloud["md5Hash"],
                "crc32c_b64": cloud.get("crc32c", ""),
                "gcs_updated": cloud.get("updated", ""),
            }
        )
    receipt = {
        "schema_version": 1,
        "package_id": "intraday_probability_source_gap_retries_v1",
        "captured_at_utc": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "gcs_prefix": prefix,
        "publication_manifest_sha256": sha_file(manifest_path),
        "object_count": len(entries),
        "total_size_bytes": sum(row["size_bytes"] for row in entries),
        "entries": entries,
    }
    receipt["receipt_sha256"] = hashlib.sha256(canonical(receipt)).hexdigest()
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_bytes(canonical(receipt))
    return receipt


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--gcloud", default="gcloud")
    parser.add_argument("--local-root", type=Path, default=DEFAULT_LOCAL_ROOT)
    parser.add_argument("--gcs-prefix", required=True)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args(argv)
    try:
        receipt = capture(
            args.gcloud,
            args.local_root.resolve(),
            args.gcs_prefix,
            args.output.resolve(),
        )
    except (CaptureError, OSError, json.JSONDecodeError) as exc:
        print(f"FAIL-CLOSED: {exc}", file=sys.stderr)
        return 1
    print(
        json.dumps(
            {
                "status": "PASS",
                "object_count": receipt["object_count"],
                "total_size_bytes": receipt["total_size_bytes"],
                "receipt_sha256": receipt["receipt_sha256"],
            },
            sort_keys=True,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
