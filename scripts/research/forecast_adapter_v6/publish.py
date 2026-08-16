"""Dataset-level atomic publication (immutable generations + CURRENT pointer).

Fixes the former per-file-`os.replace` publication that could expose a mix of
generations / stale shards mid-build.

Design
------
- Every successful build materializes a complete, immutable generation under
  ``output/generations/<gen_id>/`` containing:
    shards/<rel>   deterministic gzip CSV shards
    lineage.jsonl.gz
    coverage_manifest.json
    source_manifest.json
- ``output/CURRENT`` is a tiny pointer file (the gen_id) that is flipped
  atomically with ``os.replace`` only AFTER the whole generation is on disk
  and hashed. Consumers (validator/resume/downstream readers) resolve the
  active generation by reading CURRENT.
- A failed build leaves CURRENT, the current generation's shard/manifest bytes
  and mtimes untouched (staging is discarded).
- A narrower successful rescope publishes a NEW generation; the old generation
  dir is retained (or only removed by an explicit prune) so stale prior shards
  are never exposed through CURRENT.

Deterministic gen_id: ``gen_<program>_<config_hash>_<start>_<end>_<UTCts>`` so
repeat builds of the same scope share a recognizable prefix but remain unique.
"""

import json
import os
from datetime import datetime, timezone
from pathlib import Path

GENERATIONS_DIR = "generations"
CURRENT_FILENAME = "CURRENT"


def gen_id_for(config_hash, start_local_date, end_local_date, utc_ts=None):
    utc_ts = utc_ts or datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    return f"gen_{config_hash[:10]}_{start_local_date}_{end_local_date}_{utc_ts}"


def resolve_current(output):
    """Return the resolved active-generation Path, or None if none published."""
    out = Path(output)
    cur = out / CURRENT_FILENAME
    if not cur.is_file():
        return None
    gen_id = cur.read_text(encoding="utf-8").strip()
    if not gen_id:
        return None
    gen = out / GENERATIONS_DIR / gen_id
    return gen if gen.is_dir() else None


def read_current_manifest(output):
    """Return the active generation's coverage manifest dict, or None."""
    gen = resolve_current(output)
    if gen is None:
        return None
    cm = gen / "coverage_manifest.json"
    if not cm.is_file():
        return None
    return json.loads(cm.read_text(encoding="utf-8"))


def current_gen_id(output):
    gen = resolve_current(output)
    return gen.name if gen is not None else None


def _atomic_write(path, content):
    tmp = str(path) + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(content)
    os.replace(tmp, str(path))


def publish_generation(output, gen_id, shards: dict, coverage_manifest: dict,
                       source_manifest: dict, lineage_writer_rel,
                       staging_dir: Path):
    """Move a fully-built generation into place and flip CURRENT atomically.

    `shards` maps rel -> {sha256,size_bytes,rows,...}. Coverage/source
    manifests are written inside the generation dir. CURRENT is flipped last.
    Returns the generation Path.
    """
    out = Path(output)
    gen = out / GENERATIONS_DIR / gen_id
    gen_shards = gen / "shards"
    gen_shards.mkdir(parents=True, exist_ok=False)
    # move each staged shard byte-for-byte into the immutable generation
    for rel in shards:
        src = staging_dir / rel
        if not src.is_file():
            raise FileNotFoundError(f"staged shard missing: {rel}")
        dst = gen_shards / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        os.replace(str(src), str(dst))
    # move the lineage shard
    lsrc = staging_dir / lineage_writer_rel
    if lsrc.is_file():
        ldst = gen / lineage_writer_rel
        ldst.parent.mkdir(parents=True, exist_ok=True)
        os.replace(str(lsrc), str(ldst))
    # write manifests INSIDE the generation (immutable)
    _atomic_write(gen / "coverage_manifest.json", json.dumps(coverage_manifest, indent=2) + "\n")
    _atomic_write(gen / "source_manifest.json", json.dumps(source_manifest, indent=2) + "\n")
    # flip CURRENT last
    _atomic_write(out / CURRENT_FILENAME, gen_id + "\n")
    return gen


def new_generation_dirs(output, config_hash, start_local_date, end_local_date):
    """Create a fresh staging namespace for one generation."""
    out = Path(output)
    out.mkdir(parents=True, exist_ok=True)
    gen_id = gen_id_for(config_hash, start_local_date, end_local_date)
    gen = out / GENERATIONS_DIR / gen_id
    if gen.exists():
        # same-scope rebuild within the same second: force uniqueness
        gen_id = gen_id_for(config_hash, start_local_date, end_local_date,
                            datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ.ffff"))
        gen = out / GENERATIONS_DIR / gen_id
    return gen_id, gen


def generation_manifest_for(output):
    return read_current_manifest(output)


def shard_path(output, rel):
    """Resolve a shard rel (from the manifest `shards` keys) to its absolute
    path under the active generation's shards/ directory."""
    gen = resolve_current(output)
    if gen is None:
        return None
    return gen / "shards" / rel


def generation_shard_root(output):
    """Absolute path of the active generation's shards/ dir, or None."""
    gen = resolve_current(output)
    if gen is None:
        return None
    return gen / "shards"
