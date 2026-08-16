"""Gap-evidence binding and acceptance.

A missing required cycle for a family is ACCEPTABLE only when an exact terminal
ledger / gap inventory / immutable transfer manifest records that family/cycle/
status with bound source identity. Gaps are NEVER inferred from directory
absence.

Evidence sources for the bounded V4 smoke:
- hrrr_temp gaps: gcs_transfer_manifest_partial.json  (summary.hrrr_v1.missing_cycles)
- hrrr_supp gaps: hrrr_supp_v1/progress_manifest.json  (failed_cycles_utc)

Unknown/unsupported gaps must fail the build.
"""

import json
import hashlib


class GapEvidenceSet:
    """A set of accepted proven gap records keyed by (family, cycle_utc)."""

    def __init__(self, config, raw_root):
        cfg = config.get("gap_evidence") or {}
        self._config = cfg
        self._root = raw_root
        self._accepted = {}  # (family, cycle_utc) -> evidence record
        self._loaded_hashes = {}

    def _load(self, path_rel):
        import os
        p = os.path.join(str(self._root), *path_rel.split("/"))
        with open(p, "rb") as f:
            data = f.read()
        sha = hashlib.sha256(data).hexdigest()
        return data, sha, json.loads(data.decode("utf-8"))

    def load_all(self):
        """Load every configured evidence source and register proven gaps."""
        for fam, entry in self._config.items():
            path_rel = entry["path"]
            source_type = entry.get("type", "transfer_manifest")
            expected_hash = entry.get("expected_sha256")
            data, sha, obj = self._load(path_rel)
            if expected_hash and sha != expected_hash:
                raise ValueError(
                    f"Gap evidence {path_rel} hash {sha} != bound "
                    f"{expected_hash}; refusing to trust modified evidence."
                )
            self._loaded_hashes[path_rel] = sha
            for cycle in entry.get("cycles_field", []):
                cycles = _walk_field(obj, cycle)
                for c in cycles:
                    self._accepted[(fam, c)] = {
                        "source": path_rel,
                        "source_sha256": sha,
                        "source_type": source_type,
                    }
            # Optional: whole-family gap list (e.g. all missing cycles).
            for cycle in entry.get("all_cycles_field", []):
                cycles = _walk_field(obj, cycle)
                for c in cycles:
                    self._accepted[(fam, c)] = {
                        "source": path_rel,
                        "source_sha256": sha,
                        "source_type": source_type,
                    }
        self._family_sources = {
            fam: e for fam, e in self._config.items()
        }
        return self

    @property
    def evidence_hashes(self):
        return dict(self._loaded_hashes)

    def is_accepted(self, family, cycle_utc):
        return (family, cycle_utc) in self._accepted

    def accept_if_proven(self, family, cycle_utc):
        """Return an evidence record if proven, else None."""
        return self._accepted.get((family, cycle_utc))


def _walk_field(obj, path_expr):
    """Walk a dotted field path; returns a list (or [value] for scalar)."""
    parts = path_expr.split(".")
    cur = obj
    for part in parts:
        if isinstance(cur, dict):
            cur = cur.get(part)
        else:
            return []
    if cur is None:
        return []
    if isinstance(cur, list):
        return [str(x) for x in cur]
    return [str(cur)]
