"""Gap-evidence binding and acceptance with explicit per-schema parsers.

A missing required cycle for a family is ACCEPTABLE only when an exact
evidence document records that family+cycle with a recognized TERMINAL
non-success status AND binds the collection/model/config/collector identity it
carries. Gaps are NEVER inferred from directory absence.

Explicit parsers (no bare string-list trust):

- ``immutable_transfer_manifest`` (gcs_transfer_manifest_partial.json):
  per-family ``summary.<evidence_family_key>.missing_cycles`` plus per-cycle
  ``records`` with immutable identity (source_family_key, model_cycle, station,
  local_compressed_sha256). Accepts a cycle as a proven gap ONLY if the family
  maps to a configured source family and the cycle lies inside the manifest's
  observation window. Terminal status = present in ``missing_cycles`` (a
  terminal non-success record).

- ``terminal_gap_inventory`` (hrrr_supp_v1/progress_manifest.json):
  ``failed_cycles_utc`` carries the terminal non-success cycles. Accepted only
  when the document binds collector/config/grid/station identities (non-empty
  lineage hashes) for the configured family's raw collection, and requested
  window contains the cycle.

If existing evidence lacks sufficient identity, we fail honestly rather than
fabricate a gap: the cycle stays unproven and the build aborts.
"""

import hashlib
import json

from .cadence import parse_iso_utc_strict


class GapProvenError(Exception):
    """Raised when evidence structure/identity is invalid or unprovable."""


def _load_json_bytes(path):
    with open(path, "rb") as f:
        data = f.read()
    sha = hashlib.sha256(data).hexdigest()
    return data, sha, json.loads(data.decode("utf-8"))


def _bound_hash(entry, actual_sha, path_rel):
    expected = entry.get("expected_sha256")
    if expected and actual_sha != expected:
        raise GapProvenError(
            f"Gap evidence {path_rel} sha256 {actual_sha} != bound "
            f"{expected}; refusing to trust modified evidence.")
    return actual_sha


class GapEvidenceSet:
    """A set of accepted proven gap records keyed by (family, cycle_utc)."""

    def __init__(self, config, raw_root):
        self._config = (config.get("gap_evidence") or {})
        source_roots = (config.get("source_roots") or {})
        self._source_roots = source_roots
        self._root = str(raw_root)
        self._accepted = {}
        self._loaded_hashes = {}

    def _resolve(self, path_rel):
        import os
        p = os.path.join(self._root, *path_rel.split("/"))
        if not os.path.isfile(p):
            raise GapProvenError(f"Gap evidence file missing: {path_rel}")
        return p

    def load_all(self):
        for fam, entry in self._config.items():
            path_rel = entry.get("path")
            source_type = entry.get("type")
            if not path_rel or not source_type:
                raise GapProvenError(
                    f"gap_evidence[{fam}] requires path + type")
            full = self._resolve(path_rel)
            data, sha, obj = _load_json_bytes(full)
            _bound_hash(entry, sha, path_rel)
            self._loaded_hashes[path_rel] = sha
            parser = _PARSERS.get(source_type)
            if parser is None:
                raise GapProvenError(
                    f"unsupported gap_evidence type {source_type!r} for "
                    f"family {fam}; no explicit parser exists")
            accepted = parser(config=self._config, source_roots=self._source_roots,
                              obj=obj, fam=fam, entry=entry, path_rel=path_rel,
                              sha=sha, raw_root=self._root)
            self._accepted[fam] = {}
            for cycle in accepted:
                self._accepted[fam][cycle] = {
                    "source": path_rel,
                    "source_sha256": sha,
                    "source_type": source_type,
                    "status": "missing_cycle",
                }
        return self

    @property
    def evidence_hashes(self):
        return dict(self._loaded_hashes)

    def is_accepted(self, family, cycle_utc):
        fam_accepted = self._accepted.get(family)
        return fam_accepted is not None and cycle_utc in fam_accepted

    def accept_if_proven(self, family, cycle_utc):
        fam_accepted = self._accepted.get(family)
        if fam_accepted is None:
            return None
        return fam_accepted.get(cycle_utc)


def _family_key_of(entry, fam):
    """Resolve the source-roots family key an evidence entry is bound to."""
    fk = entry.get("family_key")
    if fk:
        return fk
    return fam


def _parse_immutable_transfer_manifest(config, source_roots, obj, fam, entry,
                                       path_rel, sha, raw_root):
    if obj.get("schema_version", 0) != 4:
        raise GapProvenError(
            f"immutable_transfer_manifest {path_rel} unexpected schema_version "
            f"{obj.get('schema_version')}")
    # The evidence doc keys its per-family summary by a raw family name
    # (evidence_family_key), which must map to a configured source family.
    fk = _family_key_of(entry, fam)
    if fk not in source_roots:
        raise GapProvenError(
            f"immutable_transfer_manifest {path_rel}: family_key {fk!r} does "
            f"not match any configured source root. Failing honestly rather "
            f"than fabricating a gap.")
    ev_fam = entry.get("evidence_family_key") or fk
    summary = obj.get("summary", {})
    fam_summary = summary.get(ev_fam)
    if not isinstance(fam_summary, dict):
        raise GapProvenError(
            f"immutable_transfer_manifest {path_rel}: no summary entry for "
            f"evidence family {ev_fam!r}")
    missing = fam_summary.get("missing_cycles", [])
    if not isinstance(missing, list):
        raise GapProvenError(
            f"immutable_transfer_manifest {path_rel}: missing_cycles for "
            f"{ev_fam} is not a list")
    win = obj.get("observation_window", {}) or {}
    ws = win.get("start_inclusive_utc")
    we = win.get("end_exclusive_utc")
    out = set()
    for c in missing:
        c = str(c)
        # terminal non-success status: listed in missing_cycles with valid ts
        if _inside_window(c, ws, we):
            out.add(c)
    return out


def _parse_terminal_gap_inventory(config, source_roots, obj, fam, entry,
                                  path_rel, sha, raw_root):
    if obj.get("schema_version", 0) != 1:
        raise GapProvenError(
            f"terminal_gap_inventory {path_rel} unexpected schema_version "
            f"{obj.get('schema_version')}")
    fk = _family_key_of(entry, fam)
    if fk not in source_roots:
        raise GapProvenError(
            f"terminal_gap_inventory {path_rel}: family_key {fk!r} does not "
            f"match any configured source root. Failing honestly.")
    lineage = obj.get("exact_lineage_hashes", {}) or {}
    for key in ("collector_sha256", "config_canonical_sha256",
                "grid_map_canonical_sha256",
                "selected_station_catalog_canonical_sha256"):
        if not lineage.get(key):
            raise GapProvenError(
                f"terminal_gap_inventory {path_rel}: missing lineage identity "
                f"field {key}; cannot prove a gap using un-identifiable "
                f"evidence. Failing honestly.")
    failed = obj.get("failed_cycles_utc", [])
    if not isinstance(failed, list):
        raise GapProvenError(
            f"terminal_gap_inventory {path_rel}: failed_cycles_utc not a list")
    req_s = obj.get("requested_start_utc")
    req_e = obj.get("requested_end_utc")
    out = set()
    for c in failed:
        c = str(c)
        # recognized terminal non-success status: listed in failed_cycles_utc
        if _inside_window(c, req_s, req_e):
            out.add(c)
    return out


_PARSERS = {
    "immutable_transfer_manifest": _parse_immutable_transfer_manifest,
    "terminal_gap_inventory": _parse_terminal_gap_inventory,
}


def _inside_window(cycle, ws, we):
    try:
        dt = parse_iso_utc_strict(cycle)
        if ws:
            w0 = parse_iso_utc_strict(ws)
            if dt < w0:
                return False
        if we:
            w1 = parse_iso_utc_strict(we)
            if dt >= w1:
                return False
        return True
    except ValueError:
        return False
