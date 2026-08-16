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
import re
from datetime import timedelta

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
        self._full_config = config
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
            accepted = parser(config=self._full_config,
                              source_roots=self._source_roots,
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
    expected_station = entry.get("expected_target_station")
    if not expected_station or obj.get("target_station") != expected_station:
        raise GapProvenError(
            f"immutable_transfer_manifest {path_rel}: target_station "
            f"{obj.get('target_station')!r} != bound {expected_station!r}")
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
    if not ws or not we:
        raise GapProvenError(
            f"immutable_transfer_manifest {path_rel}: observation window "
            "must bind start_inclusive_utc and end_exclusive_utc")
    start = parse_iso_utc_strict(ws)
    end = parse_iso_utc_strict(we)
    cadence = ((config.get("source_cadence") or {}).get(fk) or {}).get(
        "cadence_hours")
    if not isinstance(cadence, int) or cadence <= 0:
        raise GapProvenError(
            f"immutable_transfer_manifest {path_rel}: missing positive cadence "
            f"for {fk}")
    expected_cycles = set()
    cycle = start
    while cycle < end:
        expected_cycles.add(cycle.strftime("%Y-%m-%dT%H:%M:%SZ"))
        cycle += timedelta(hours=cadence)

    missing_set = {str(c) for c in missing}
    if len(missing_set) != len(missing) or not missing_set <= expected_cycles:
        raise GapProvenError(
            f"immutable_transfer_manifest {path_rel}: missing_cycles are "
            "duplicated or outside the bound cadence window")

    prefix = entry.get("expected_gcs_uri_prefix")
    generation = entry.get("expected_gcs_generation")
    if not prefix or not generation:
        raise GapProvenError(
            f"immutable_transfer_manifest {path_rel}: URI prefix and GCS "
            "generation must be explicitly bound")
    found_cycles = set()
    for record in obj.get("records", []):
        if record.get("source_family_key") != ev_fam:
            continue
        cycle_text = str(record.get("model_cycle") or "")
        if cycle_text in found_cycles or cycle_text not in expected_cycles:
            raise GapProvenError(
                f"immutable_transfer_manifest {path_rel}: duplicate or "
                f"out-of-window record cycle {cycle_text!r}")
        if record.get("station") != expected_station:
            raise GapProvenError(
                f"immutable_transfer_manifest {path_rel}: record station "
                f"mismatch for {cycle_text}")
        if record.get("gcs_generation") != generation:
            raise GapProvenError(
                f"immutable_transfer_manifest {path_rel}: record generation "
                f"mismatch for {cycle_text}")
        uri = str(record.get("exact_gs_uri") or "")
        if not uri.startswith(prefix):
            raise GapProvenError(
                f"immutable_transfer_manifest {path_rel}: record URI is not "
                f"under the bound checkpoint for {cycle_text}")
        digest = str(record.get("local_compressed_sha256") or "")
        if not _is_sha256(digest):
            raise GapProvenError(
                f"immutable_transfer_manifest {path_rel}: invalid object hash "
                f"for {cycle_text}")
        gcs_size = record.get("gcs_size_bytes")
        local_size = record.get("local_size_bytes")
        if not isinstance(gcs_size, int) or gcs_size <= 0 or gcs_size != local_size:
            raise GapProvenError(
                f"immutable_transfer_manifest {path_rel}: object size mismatch "
                f"for {cycle_text}")
        found_cycles.add(cycle_text)

    if found_cycles & missing_set or found_cycles | missing_set != expected_cycles:
        raise GapProvenError(
            f"immutable_transfer_manifest {path_rel}: records + missing cycles "
            "do not exactly partition the expected cadence window")
    expected_count = len(expected_cycles)
    if (fam_summary.get("expected_cycles") != expected_count or
            fam_summary.get("found_objects_count") != len(found_cycles) or
            fam_summary.get("missing_cycles_count") != len(missing_set)):
        raise GapProvenError(
            f"immutable_transfer_manifest {path_rel}: summary counts do not "
            "match independently reconstructed inventory")
    return missing_set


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
    expected_lineage = entry.get("expected_lineage_hashes") or {}
    required_lineage = ("collector_sha256", "config_canonical_sha256",
                        "grid_map_canonical_sha256",
                        "selected_station_catalog_canonical_sha256")
    for key in required_lineage:
        expected_value = expected_lineage.get(key)
        if not _is_sha256(str(expected_value or "")):
            raise GapProvenError(
                f"terminal_gap_inventory {path_rel}: config does not bind "
                f"expected lineage field {key}")
        if lineage.get(key) != expected_value:
            raise GapProvenError(
                f"terminal_gap_inventory {path_rel}: lineage {key} does not "
                "match the configured immutable identity")
    failed = obj.get("failed_cycles_utc", [])
    if not isinstance(failed, list):
        raise GapProvenError(
            f"terminal_gap_inventory {path_rel}: failed_cycles_utc not a list")
    expected_cycles = [str(c) for c in obj.get("expected_cycles_utc", [])]
    if len(set(expected_cycles)) != len(expected_cycles):
        raise GapProvenError(
            f"terminal_gap_inventory {path_rel}: duplicate expected cycles")
    expected_count = obj.get("expected_cycles")
    if expected_count != len(expected_cycles):
        raise GapProvenError(
            f"terminal_gap_inventory {path_rel}: expected cycle count mismatch")
    failed_set = {str(c) for c in failed}
    if len(failed_set) != len(failed) or not failed_set <= set(expected_cycles):
        raise GapProvenError(
            f"terminal_gap_inventory {path_rel}: failed cycles are duplicated "
            "or absent from expected_cycles_utc")
    for count_field, list_field in (
            ("failed_cycles", "failed_cycles_utc"),
            ("pending_cycles", "pending_cycles_utc")):
        if obj.get(count_field) != len(obj.get(list_field, [])):
            raise GapProvenError(
                f"terminal_gap_inventory {path_rel}: {count_field} does not "
                f"match {list_field}")
    if (obj.get("ok_cycles", 0) + obj.get("failed_cycles", 0) +
            obj.get("pending_cycles", 0) != expected_count):
        raise GapProvenError(
            f"terminal_gap_inventory {path_rel}: terminal status counts do "
            "not partition expected cycles")
    grouped = obj.get("failure_reasons_grouped_by_status") or {}
    grouped_total = sum(v for v in grouped.values() if isinstance(v, int))
    if failed_set and grouped_total < len(failed_set):
        raise GapProvenError(
            f"terminal_gap_inventory {path_rel}: no complete recognized "
            "non-success status accounting")
    req_s = obj.get("requested_start_utc")
    req_e = obj.get("requested_end_utc")
    out = set()
    for c in failed_set:
        # recognized terminal non-success status: listed in failed_cycles_utc
        if _inside_window(c, req_s, req_e):
            out.add(c)
    if out != failed_set:
        raise GapProvenError(
            f"terminal_gap_inventory {path_rel}: failed cycle outside requested "
            "window")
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


def _is_sha256(value):
    return bool(re.fullmatch(r"[0-9a-f]{64}", value))
