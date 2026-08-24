"""Per-artifact lineage streaming to deterministic JSONL.gz manifest shards.

Every input artifact gets one lineage record, streamed to a gzip JSONL shard so
we never accumulate all input metadata in RAM. A compact source_manifest.json
references and hashes these lineage shards, so the full input ledger is
reconstructible without loading everything at once.

Lineage records are written in artifact-processing order (stable because the
orchestrator iterates sorted artifact paths), so the JSONL shard bytes are
reproducible across identical builds.
"""

import gzip
import hashlib
import json
import os


def lineage_record(*, art_kind, family, rel, path, size_bytes, sha256,
                   cycle_utc=None, status="accepted", reason="",
                   station_ok=None, stations_in_artifact=None,
                   in_scope=False, month=None):
    return {
        "art_kind": art_kind,
        "family": family,
        "rel": rel,
        "path": path,
        "size_bytes": size_bytes,
        "sha256": sha256,
        "cycle_utc": cycle_utc,
        "status": status,
        "reason": reason,
        "station_ok": station_ok,
        "stations_in_artifact": stations_in_artifact,
        "in_scope": in_scope,
        "month": month,
    }


class LineageShardWriter:
    """Streams lineage records into one deterministic JSONL.gz shard."""

    def __init__(self, out_root: str, rel_name: str):
        self.rel = rel_name
        self.final = os.path.join(out_root, *rel_name.split("/"))
        os.makedirs(os.path.dirname(self.final), exist_ok=True)
        self.tmp = self.final + ".tmp"
        self.gz = gzip.GzipFile(filename=self.tmp, mode="wb", mtime=0,
                                compresslevel=6)
        self.count = 0

    def write(self, record: dict):
        line = json.dumps(record, sort_keys=True, separators=(",", ":")) + "\n"
        self.gz.write(line.encode("utf-8"))
        self.count += 1

    def finish(self):
        """Close and atomically finalize. Returns (rel, sha256, size_bytes)."""
        self.gz.flush()
        self.gz.close()
        os.replace(self.tmp, self.final)
        h = hashlib.sha256()
        n = 0
        with open(self.final, "rb") as f:
            while chunk := f.read(65536):
                h.update(chunk)
                n += len(chunk)
        return self.rel, h.hexdigest(), n

    def abandon(self):
        try:
            self.gz.close()
        except Exception:
            pass
        try:
            os.unlink(self.tmp)
        except OSError:
            pass


def read_lineage_shard(path):
    """Stream a lineage JSONL.gz shard back as an iterator of records."""
    import json
    with gzip.open(path, "rt", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            yield json.loads(line)


def hash_of_manifest_lines(records):
    """Deterministic hash over a list of manifest record dicts."""
    h = hashlib.sha256()
    for r in sorted(records, key=lambda x: json.dumps(x, sort_keys=True)):
        h.update((json.dumps(r, sort_keys=True, separators=(",", ":")) + "\n")
                 .encode("utf-8"))
    return h.hexdigest()
