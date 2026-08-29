"""V6 bounded scalable builder -- orchestration (fail-closed).

Processes one year-month partition at a time. At any moment at most the
selected stations' current-month writers are open (bounded by |models present
this month| x |selected stations|), independent of total month count. Duplicate
detection is scoped to the current partition. The artifact ledger lives in a
disk-backed SQLite inventory (not a whole-range in-memory dict), and expected
cycles are generated month-at-a-time from source cadence + availability bounds.
Per-artifact lineage streams to deterministic JSONL.gz shards so the input
ledger never accumulates in RAM.

Publication is dataset-level atomic: a fully-built immutable generation is
materialized under ``output/generations/<gen_id>/`` and the ``CURRENT`` pointer
is flipped only after the generation is complete and hashed. A failed build
never touches the current generation.

Fail-closed: any corrupt/mismatched/duplicate/unproven-gap/outside-availability
error raises V6BuildError, which the CLI turns into a nonzero exit, removes the
staging tree, never publishes, and writes a separate failure_report.
"""

import json
import shutil
import time
from pathlib import Path

from .cadence import (
    family_union_interval,
    iter_range_cycles,
    station_intervals,
    stations_for_cycle,
)
from .gaps import GapEvidenceSet
from .inventory import ArtifactInventory
from .lineage import LineageShardWriter
from .partitioning import (
    PartitionConfigError,
    is_partitioned,
    partition_prefixes_for_interval,
    runs_subdir,
)
from .payload import (
    build_gefs_rows,
    build_gfs_rows,
    build_hrrr_supp_rows,
    build_hrrr_temp_rows,
    canonical_key,
)
from .publish import (
    new_generation_dirs,
    publish_generation,
    read_current_manifest,
    resolve_current,
)
from .schema import (
    object_sha256,
    raw_file_sha256,
    raw_file_sha256_count,
)
from .shards import MonthRecorder
from .stations import (
    cycle_from_filename,
    load_station_catalog,
    station_timezone_map,
    validate_station_selection,
)

SCHEMA_VERSION = 6
CANONICAL_TABLE = "forecast_records"

PAYLOAD_BUILDERS = {
    "hrrr_temp": build_hrrr_temp_rows,
    "hrrr_supp": build_hrrr_supp_rows,
    "gfs": build_gfs_rows,
    "gefs": build_gefs_rows,
}


class V6BuildError(Exception):
    """Fail-closed build rejection with an explicit reason."""


def program_root():
    return Path(__file__).resolve().parent.parent.parent.parent


def program_sha():
    return raw_file_sha256(Path(__file__).resolve())


def build_lineage(config, cfg_path, stations, catalog_abs, catalog_hash,
                  raw_root, start_local_date, end_local_date,
                  gap_hashes, src_identity):
    return {
        "config_path": str(cfg_path),
        "config_canonical_sha256": object_sha256(config),
        "program_raw_sha256": program_sha(),
        "stations": sorted(stations),
        "station_catalog_path": str(catalog_abs),
        "station_catalog_canonical_sha256": catalog_hash,
        "start_local_date": start_local_date,
        "end_local_date": end_local_date,
        "raw_root": str(raw_root),
        "gap_evidence_sha256s": dict(sorted(gap_hashes.items())),
        "source_identity_canonical_sha256": object_sha256(src_identity),
        "source_cadence": config.get("source_cadence", {}),
    }


def source_identity(config):
    out = {}
    for key, cfg in config["source_roots"].items():
        out[key] = {
            "root_relative": cfg["root_relative"],
            "overlay_root_relatives": list(cfg.get("overlay_root_relatives", [])),
            "collection_id": cfg["collection_id"],
            "model_key": cfg["model_key"],
            "canonical_model": cfg["canonical_model"],
            "required": cfg.get("required", False),
            "payload_kind": cfg["payload_kind"],
            "availability": cfg.get("availability", {}),
        }
    return out


def source_relative_roots(cfg_src):
    """Return ordered base + recovery roots after strict path validation."""
    values = [
        cfg_src.get("root_relative"),
        *cfg_src.get("overlay_root_relatives", []),
    ]
    roots = []
    for value in values:
        if not isinstance(value, str) or not value.strip():
            raise V6BuildError("source root must be a non-empty relative path")
        normalized = value.replace("\\", "/").strip("/")
        if (
            not normalized
            or value.startswith(("/", "\\"))
            or ".." in normalized.split("/")
        ):
            raise V6BuildError(f"unsafe source root: {value!r}")
        if normalized in roots:
            raise V6BuildError(f"duplicate source root: {normalized}")
        roots.append(normalized)
    return roots


def resolve_catalog_path(config, cfg_path):
    cat_cfg = config.get("station_catalog", {})
    raw = cat_cfg.get("path")
    if not raw:
        raise V6BuildError("config missing station_catalog.path")
    p = Path(raw)
    if p.is_absolute() and p.is_file():
        return p
    return program_root() / raw


# ---------------------------------------------------------------------------
# artifact scanning -> disk-backed SQLite inventory (no whole-range RAM)
# ---------------------------------------------------------------------------

def _repo_relative(ap, raw_rel):
    root = program_root()
    try:
        return str(ap.resolve().relative_to(root.resolve())).replace("\\", "/")
    except ValueError:
        return raw_rel


def _scan_family_artifacts(config, key, cfg_src, root_dir, union_s, union_e,
                           partition_stats, raw_root):
    """Yield (ap, raw_rel) artifact paths for one family.

    For a partitioned source, only the YYYY/MM/DD (or YYYY/MM) directories
    intersecting [union_s, union_e) are enumerated (bounded scan, never a
    whole-root rglob). A flat source keeps the legacy whole-root rglob.
    Returns an iterable; never falls back to whole-root rglob for a
    partitioned source.
    """
    refined = is_partitioned(cfg_src)
    if refined:
        gran = (cfg_src.get("source_partitioning") or {}).get("granularity", "day")
        prefixes = partition_prefixes_for_interval(gran, union_s, union_e)
        partition_stats[key] = {
            "layout": "partitioned",
            "granularity": gran,
            "runs_subdir": runs_subdir(cfg_src),
            "requested_prefixes": prefixes,
        }
        sub = runs_subdir(cfg_src)
        # Hard-fail if flat artifacts sit directly under the family root: a
        # partitioned declaration would silently skip them otherwise (never mix
        # layouts / never silently fall back to whole-root rglob).
        dangling = [p.name for p in root_dir.iterdir()
                    if p.is_file() and p.name.endswith(".json.gz")]
        if dangling:
            raise PartitionConfigError(
                f"source declared partitioned but flat artifacts found directly "
                f"under {root_dir}: {sorted(dangling)[:5]}; refuse to guess layout")
        for prefix in prefixes:
            d = root_dir / sub
            for comp in prefix.split("/"):
                d = d / comp
            if not d.is_dir():
                # absent bucket -> nothing to enumerate here (required-cycle
                # completeness is enforced by the fail-closed gap check).
                continue
            for ap in sorted(d.glob("*.json.gz")):
                if not ap.is_file():
                    continue
                raw_rel = str(ap.resolve().relative_to(
                    raw_root.resolve())).replace("\\", "/")
                yield ap, raw_rel
        return
    # flat / legacy: preserve exact prior behavior (rglob from the family root)
    partition_stats[key] = {"layout": "flat"}
    for ap in sorted(p for p in root_dir.rglob("*.json.gz") if p.is_file()):
        raw_rel = str(ap.resolve().relative_to(
            raw_root.resolve())).replace("\\", "/")
        yield ap, raw_rel


def build_inventory(config, raw_root, stations, stations_tz,
                    start_local_date, end_local_date, inventory, lineage_writer):
    """Scan the raw root, classifying artifacts, filling the SQLite inventory.

    Also validates availability for every required family (fail-closed on
    outside-era requests) and hard-fails on any RAP root supplied.
    Returns (excluded_out_of_window, required_root_absent, required_families).
    """
    excluded_out_of_window = 0
    required_root_absent = []
    required_families = {}
    partition_stats = {}

    # fail-closed RAP check
    for key, cfg_src in config["source_roots"].items():
        if cfg_src["payload_kind"] == "rap":
            root_dirs = [raw_root / rel for rel in source_relative_roots(cfg_src)]
            if any(root_dir.exists() for root_dir in root_dirs):
                raise V6BuildError(
                    f"RAP root supplied at {root_dirs} but RAP Grid-130 reader "
                    f"is unsupported/deferred in V6; refusing to run.")

    # Precompute per-family station UTC intervals (validates availability era)
    # for PROCESSABLE families only (payload_kind has a builder). RAP is
    # unsupported/deferred and excluded here (its root existence is a hard fail
    # above); it therefore never contributes expected cycles or gap checks.
    intervals_by_family = {}
    for key, cfg_src in config["source_roots"].items():
        if cfg_src["payload_kind"] not in PAYLOAD_BUILDERS:
            continue
        try:
            iv = station_intervals(config, key, stations, stations_tz,
                                   start_local_date, end_local_date)
        except ValueError as e:
            raise V6BuildError(f"availability check failed for {key}: {e}")
        intervals_by_family[key] = iv
        required_families[key] = cfg_src.get("required", False)

    for key, cfg_src in config["source_roots"].items():
        if cfg_src["payload_kind"] not in PAYLOAD_BUILDERS:
            continue
        relative_roots = source_relative_roots(cfg_src)
        present_roots = [
            (relative, raw_root / relative)
            for relative in relative_roots
            if (raw_root / relative).is_dir()
        ]
        if not present_roots:
            if cfg_src.get("required", False):
                required_root_absent.append(" | ".join(relative_roots))
            continue
        intervals = intervals_by_family[key]
        union_s, union_e = family_union_interval(intervals)
        root_stats = {}
        try:
            for root_relative, root_dir in present_roots:
                one_root_stats = {}
                artifacts = _scan_family_artifacts(
                    config, key, cfg_src, root_dir, union_s, union_e,
                    one_root_stats, raw_root)
                for ap, raw_rel in artifacts:
                    repo_rel = _repo_relative(ap, raw_rel)
                    cycle = cycle_from_filename(ap)
                    if cycle is None:
                        raise V6BuildError(
                            f"cannot determine cycle from artifact path: {key} {raw_rel}")
                    if not (union_s is not None and cycle_in_window(cycle, union_s, union_e)
                            and any(us <= parse_ts(cycle) < ue for _, us, ue in intervals)):
                        # out-of-window (not in scope for any station this request)
                        excluded_out_of_window += 1
                        lineage_writer.write(_lineage(
                            key, raw_rel, str(ap), ap.stat().st_size, 0, cycle,
                            "skipped_out_of_window",
                            "artifact cycle outside requested date window"))
                        continue
                    month = cycle[:7]
                    inventory.add(key, month, raw_rel, repo_rel, ap, cycle)
                    # lineage record streams; the inventory row is the path ledger.
                root_stats[root_relative] = one_root_stats.get(key, {})
        except PartitionConfigError as e:
            raise V6BuildError(str(e))
        if len(relative_roots) == 1:
            # Preserve the established coverage-manifest shape when no overlay
            # is configured; overlay runs record each scanned root explicitly.
            partition_stats[key] = root_stats.get(relative_roots[0], {})
        else:
            partition_stats[key] = {
                "ordered_roots": relative_roots,
                "roots": root_stats,
            }
    if required_root_absent:
        raise V6BuildError(
            f"Required source root(s) missing: {sorted(required_root_absent)}")
    inventory.commit()
    return excluded_out_of_window, required_root_absent, required_families, \
        partition_stats


def parse_ts(s):
    from .cadence import parse_iso_utc_strict
    return parse_iso_utc_strict(s)


def cycle_in_window(cycle, us, ue):
    dt = parse_ts(cycle)
    return us <= dt < ue


# ---------------------------------------------------------------------------
# month-at-a-time in-scope cycle derivation
# ---------------------------------------------------------------------------

def month_scope_sets(config, stations, stations_tz, start_local_date,
                     end_local_date, month):
    """Return ({family: set(cycles in month, union across stations)},
    {family: {station: set(cycles)}}) for ONE month, bounded to that month.

    Does not materialize whole-range station cycle sets.
    """
    union_scope = {}
    station_scope = {}
    from .stations import iter_station_month_in_scope
    for family in config["source_roots"]:
        if config["source_roots"][family]["payload_kind"] not in PAYLOAD_BUILDERS:
            continue
        union_scope[family] = set()
        station_scope[family] = {}
        for st in stations:
            s = set(iter_station_month_in_scope(
                config, family, st, stations_tz, start_local_date,
                end_local_date, month))
            station_scope[family][st] = s
            union_scope[family] |= s
    return union_scope, station_scope


# ---------------------------------------------------------------------------
# streaming processing of one month
# ---------------------------------------------------------------------------

class MonthProcessor:
    """Processes all in-scope artifacts of one year-month into one recorder,
    with partition-scoped duplicate detection and lineage streaming."""

    def __init__(self, month, union_scope, station_scope, gap_evidence,
                 lineage_writer, staging_dir, counts, accepted_by_family,
                 gefs_era):
        self.month = month
        self.union_scope = union_scope
        self.station_scope = station_scope
        self.gap_evidence = gap_evidence
        self.lineage_writer = lineage_writer
        self.staging_dir = staging_dir
        self.counts = counts
        self.accepted_by_family = accepted_by_family
        self.gefs_era = gefs_era
        self.recorder = MonthRecorder(str(staging_dir), month)
        self.seen_keys = set()
        self.duplicate_count = 0
        self.semantic_retry_duplicate_count = 0
        self.accepted_semantic_cycles = {}

    def handle_artifact(self, key, cfg_src, ap, rel, repo_rel, cycle):
        payload_kind = cfg_src["payload_kind"]
        builder = PAYLOAD_BUILDERS.get(payload_kind)
        if builder is None:
            raise V6BuildError(
                f"unsupported payload_kind {payload_kind!r} in family {key}")

        if ap is None:
            return

        size = ap.stat().st_size

        union = self.union_scope.get(key, set())
        if not (cycle and cycle in union):
            # Out-of-window for this month -> skip (already excluded during scan,
            # but guard for safety).
            self.lineage_writer.write(_lineage(
                key, rel, str(ap), size, 0, cycle, "skipped_out_of_window",
                "artifact cycle outside requested date window", month=self.month))
            return

        payload_bytes, n = _read_bytes(ap)
        artifact_sha = raw_file_sha256(ap)

        parsed = None
        try:
            parsed = _parse_payload(payload_bytes)
        except Exception as e:
            raise V6BuildError(
                f"corrupt_gzip_or_json for required family {key}: {rel}: "
                f"{type(e).__name__}: {e}")

        embedded = parsed.get("model_cycle_utc") or ""
        if not embedded:
            raise V6BuildError(
                f"missing_model_cycle_utc for required family {key}: {rel}")
        if cycle is not None and embedded != cycle:
            raise V6BuildError(
                f"artifact cycle/path mismatch {key}: {rel}: filename cycle "
                f"{cycle} != embedded {embedded}")
        expected_col = (cfg_src.get("raw_collection_id")
                        or cfg_src["collection_id"])
        actual_col = parsed.get("collection_id", "")
        if actual_col != expected_col:
            raise V6BuildError(
                f"wrong_collection for required family {key}: {rel}: got "
                f"{actual_col!r} expected {expected_col!r}")
        expected_key = cfg_src.get("raw_model_key") or cfg_src["model_key"]
        actual_key = parsed.get("model_key", "")
        if actual_key != expected_key:
            raise V6BuildError(
                f"wrong_model_key for required family {key}: {rel}: got "
                f"{actual_key!r} expected {expected_key!r}")

        # embedded cycle must be in the month's union scope (fail-closed)
        if embedded not in union:
            raise V6BuildError(
                f"out_of_window_embedded_cycle for {key}: {rel}: embedded "
                f"cycle {embedded} outside requested date window")

        in_scope_stations = []
        for st in self.station_scope.get(key, {}):
            if embedded in self.station_scope[key][st]:
                in_scope_stations.append(st)
        if not in_scope_stations:
            self.lineage_writer.write(_lineage(
                key, rel, str(ap), size, n, embedded, "skipped_no_in_scope_station",
                "", month=self.month,
                sha256=artifact_sha,
                stations_count=len(parsed.get("stations", []))))
            return

        semantic_fingerprint = None
        semantic_cycle_key = (key, embedded)
        if payload_kind == "hrrr_supp":
            semantic_fingerprint = _semantic_retry_fingerprint(parsed)
            prior = self.accepted_semantic_cycles.get(semantic_cycle_key)
            if prior is not None:
                if artifact_sha == prior["artifact_sha256"]:
                    self.duplicate_count += 1
                    raise V6BuildError(
                        f"duplicate canonical key for required family {key}: "
                        f"{rel}: exact artifact bytes repeat accepted cycle "
                        f"{embedded}")
                if semantic_fingerprint != prior["semantic_fingerprint_sha256"]:
                    self.duplicate_count += 1
                    raise V6BuildError(
                        f"conflicting semantic retry duplicate for required "
                        f"family {key}: {rel}: cycle {embedded} differs from "
                        f"accepted artifact {prior['rel']}")
                self.semantic_retry_duplicate_count += 1
                record = _lineage(
                    key, rel, str(ap), size, n, embedded,
                    "skipped_semantic_retry_duplicate",
                    "same HRRR supplemental source payload as an accepted "
                    "collector retry after excluding only recorded_at_utc and "
                    "source_lineage[].source_accessed_at_utc",
                    month=self.month,
                    stations_emitted=[],
                    stations_in_artifact=len(parsed.get("stations", [])),
                    sha256=artifact_sha)
                record.update({
                    "semantic_fingerprint_sha256": semantic_fingerprint,
                    "accepted_artifact_rel": prior["rel"],
                    "accepted_artifact_sha256": prior["artifact_sha256"],
                })
                self.lineage_writer.write(record)
                return

        emitted_stations = []
        for station in in_scope_stations:
            gefs_stats = None
            if payload_kind == "gefs":
                gefs_stats = _fresh_gefs_stats()
            try:
                rows = builder(parsed, cfg_src, station, repo_rel, artifact_sha,
                               gefs_stats)
            except ValueError as e:
                raise V6BuildError(
                    f"payload validation failed for required family {key}: "
                    f"{rel}: {e}")
            if payload_kind == "gefs":
                self._record_gefs(embedded, gefs_stats)
            emitted = 0
            for row in rows:
                k = canonical_key(row)
                if k in self.seen_keys:
                    self.duplicate_count += 1
                    raise V6BuildError(
                        f"duplicate canonical key for required family {key}: "
                        f"{rel}: {k}")
                self.seen_keys.add(k)
                ym = self.month
                self.recorder.add(row["model"], row["station"], row)
                self._count_row(row, ym)
                emitted += 1
            if emitted == 0:
                raise V6BuildError(
                    f"missing requested station {station} emitted no rows in "
                    f"{key} {rel}")
            emitted_stations.append(station)

        self.accepted_by_family.setdefault(key, {})
        self.accepted_by_family[key].setdefault(embedded, set()).update(
            emitted_stations)
        if semantic_fingerprint is not None:
            self.accepted_semantic_cycles[semantic_cycle_key] = {
                "semantic_fingerprint_sha256": semantic_fingerprint,
                "artifact_sha256": artifact_sha,
                "rel": rel,
            }
        self.lineage_writer.write(_lineage(
            key, rel, str(ap), size, n, embedded, "accepted", "",
            month=self.month, stations_emitted=sorted(emitted_stations),
            stations_in_artifact=len(parsed.get("stations", [])),
            sha256=artifact_sha))

    def _record_gefs(self, cycle_str, gefs_stats):
        gs = gefs_stats["gefs"]
        if not gs["per_cycle_members"]:
            return
        all_members = set()
        for m in gs["per_cycle_members"].values():
            all_members.update(m)
        self.gefs_era.setdefault(cycle_str, {
            "members": sorted(all_members),
            "generation": sorted(gs["generations"]),
        })

    def _count_row(self, row, ym):
        c = self.counts
        c["total"] += 1
        c["by_model"][row["model"]] = c["by_model"].get(row["model"], 0) + 1
        c["by_month"][ym] = c["by_month"].get(ym, 0) + 1
        c["by_variable"][row["variable"]] = (
            c["by_variable"].get(row["variable"], 0) + 1)
        msm = c["by_model_station_month"].setdefault(
            (row["model"], row["station"].upper()), {})
        msm[ym] = msm.get(ym, 0) + 1

    def commit(self):
        return self.recorder.commit()

    def abandon(self):
        self.recorder.abandon()

    @property
    def peak_open_shards(self):
        return self.recorder.peak_open_shards

    @property
    def peak_in_memory_keys(self):
        return len(self.seen_keys)


def _fresh_gefs_stats():
    return {"gefs": {"cycles": [], "per_cycle_members": {},
                     "members_seen": set(), "generations": set()}}


def _lineage(key, rel, path, size, bytes_read, cycle, status, reason,
             month=None, stations_emitted=None, stations_in_artifact=None,
             sha256=None):
    return {
        "family": key, "rel": rel, "path": path, "size_bytes": size,
        "bytes_read": bytes_read, "cycle_utc": cycle, "status": status,
        "reason": reason, "month": month,
        "stations_emitted": stations_emitted,
        "stations_in_artifact": stations_in_artifact,
        "sha256": sha256,
    }


def _read_bytes(path):
    with open(path, "rb") as f:
        data = f.read()
    return data, len(data)


def _parse_payload(payload_bytes):
    import gzip
    import io
    with gzip.open(io.BytesIO(payload_bytes), "rt", encoding="utf-8") as gz:
        return json.load(gz)


def _semantic_retry_fingerprint(parsed):
    """Hash HRRR supplemental source semantics, excluding retry timestamps only.

    Collector retries can reproduce the exact station values and source object
    identities while changing the top-level recording timestamp and each
    source-access timestamp.  No other field is excluded: any changed value,
    source URI/generation/hash, schema field, or station payload remains a hard
    conflict.
    """
    normalized = dict(parsed)
    normalized.pop("recorded_at_utc", None)
    source_lineage = normalized.get("source_lineage")
    if isinstance(source_lineage, list):
        normalized["source_lineage"] = [
            ({k: v for k, v in entry.items()
              if k != "source_accessed_at_utc"}
             if isinstance(entry, dict) else entry)
            for entry in source_lineage
        ]
    return object_sha256(normalized)


# ---------------------------------------------------------------------------
# gap accounting + fail-closed required-gap check (streaming per family)
# ---------------------------------------------------------------------------

def check_gaps(config, stations, stations_tz, start_local_date, end_local_date,
               accepted_by_family, gap_evidence):
    """Verify every required in-scope family/cycle is either emitted or proven
    by gap evidence. Unknown gaps must fail.

    Expected cycles are iterated per family (streaming, not a whole-range set),
    using the cadence + per-station UTC intervals. Returns
    (accepted_gaps, missing_unproven)."""
    accepted_gaps = []
    missing_unproven = []
    for key, cfg_src in config["source_roots"].items():
        if not cfg_src.get("required", False):
            continue
        if cfg_src["payload_kind"] not in PAYLOAD_BUILDERS:
            continue
        cadence = config.get("source_cadence", {}).get(key, {})
        cad = int(cadence.get("cadence_hours"))
        intervals = station_intervals(config, key, stations, stations_tz,
                                      start_local_date, end_local_date)
        union_s, union_e = family_union_interval(intervals)
        if union_s is None:
            continue
        for cycle in iter_range_cycles(cad, union_s, union_e):
            req_stations = stations_for_cycle(cycle, intervals)
            if not req_stations:
                continue
            emitted = accepted_by_family.get(key, {}).get(cycle, set())
            if emitted == set(req_stations):
                continue
            ev = gap_evidence.accept_if_proven(key, cycle)
            if ev:
                accepted_gaps.append({
                    "family": key, "cycle_utc": cycle, "status": "missing_cycle",
                    "evidence_source": ev["source"],
                    "evidence_sha256": ev["source_sha256"],
                    "evidence_type": ev["source_type"],
                })
                continue
            missing_unproven.append({
                "family": key, "cycle_utc": cycle,
                "reason": "required cycle missing and not proven by any "
                          "immutable transfer manifest or terminal gap "
                          "inventory"})
    return accepted_gaps, missing_unproven


# ---------------------------------------------------------------------------
# orchestrator
# ---------------------------------------------------------------------------

def build_all(config_path, raw_root, output, stations, start_local_date,
              end_local_date, resume, verbose):
    config_path = str(config_path)
    cfg_p = Path(config_path)
    with open(cfg_p, "r", encoding="utf-8") as f:
        config = json.load(f)

    raw_root = Path(raw_root)
    out_root = Path(output)
    out_root.mkdir(parents=True, exist_ok=True)
    start_wall = time.perf_counter()

    catalog_abs = resolve_catalog_path(config, cfg_p)
    catalog_stations, catalog_hash = load_station_catalog(catalog_abs)
    stations = [s.strip().upper() for s in stations if s.strip()]
    validate_station_selection(stations, catalog_stations)
    stations_tz = station_timezone_map(config)

    gap_evidence = GapEvidenceSet(config, raw_root).load_all()

    src_identity = source_identity(config)
    lineage0 = build_lineage(config, cfg_p, stations, catalog_abs,
                             catalog_hash, raw_root, start_local_date,
                             end_local_date, gap_evidence.evidence_hashes,
                             src_identity)

    prior = read_current_manifest(out_root)

    if resume and prior is None:
        raise V6BuildError(
            "--resume requested but no CURRENT generation exists at "
            "the output path; refusing to resume into an unverified state.")

    if resume and prior is not None:
        if prior.get("lineage", {}) != lineage0:
            raise V6BuildError(
                "Refusing to resume: lineage fingerprint differs from the "
                "prior run (config/program/station/date/source-root/evidence).")
        if prior.get("source_identity", {}) != src_identity:
            raise V6BuildError("Refusing to resume: source root identity differs.")

    # staging namespace (never mutate final generation until success)
    staging = out_root / ".staging"
    if staging.exists():
        shutil.rmtree(staging)
    staging.mkdir(parents=True, exist_ok=True)

    try:
        if resume and prior is not None:
            return _complete_resume(config, cfg_p, raw_root, out_root,
                                    staging, stations, stations_tz,
                                    start_local_date, end_local_date,
                                    verbose, start_wall, prior,
                                    gap_evidence, src_identity, lineage0,
                                    catalog_hash)
        return _run_build(config, cfg_p, catalog_abs, catalog_hash, raw_root,
                          out_root, staging, stations, stations_tz,
                          start_local_date, end_local_date, verbose,
                          start_wall, gap_evidence, src_identity, lineage0)
    except BaseException:
        shutil.rmtree(staging, ignore_errors=True)
        raise


def _run_build(config, cfg_p, catalog_abs, catalog_hash, raw_root, out_root,
               staging, stations, stations_tz, start_local_date,
               end_local_date, verbose, start_wall, gap_evidence,
               src_identity, lineage0):
    counts = {
        "total": 0, "by_model": {}, "by_month": {},
        "by_variable": {}, "by_model_station_month": {}, "by_member_era": {},
    }
    accepted_by_family = {}
    gefs_era = {}
    peak_open_shards = 0
    peak_keys = 0
    processed_payloads = 0
    payload_bytes = 0
    verification_bytes = 0
    total_duplicates = 0
    total_semantic_retry_duplicates = 0

    lineage_filename = "lineage.jsonl.gz"
    lineage_writer = LineageShardWriter(str(staging), lineage_filename)

    # build disk-backed inventory
    inv_path = staging / "artifact_inventory.sqlite"
    inventory = ArtifactInventory(inv_path).open()
    excluded_out_of_window, _, _, partition_stats = build_inventory(
        config, raw_root, stations, stations_tz, start_local_date,
        end_local_date, inventory, lineage_writer)

    # process one month at a time
    months = inventory.months()
    fam_order = {k: i for i, k in enumerate(config["source_roots"])}
    inv_rows = inventory.total_rows()

    for month in months:
        union_scope, station_scope = month_scope_sets(
            config, stations, stations_tz, start_local_date, end_local_date,
            month)
        proc = MonthProcessor(month, union_scope, station_scope, gap_evidence,
                              lineage_writer, staging, counts,
                              accepted_by_family, gefs_era)
        artifacts = list(inventory.artifacts_for_month(month))
        artifacts.sort(key=lambda t: (fam_order[t[0]], t[2]))
        for key, rel, repo_rel, ap, cycle in artifacts:
            cfg_src = config["source_roots"][key]
            proc.handle_artifact(key, cfg_src, ap, rel, repo_rel, cycle)
            processed_payloads += 1
            payload_bytes += ap.stat().st_size
        proc.commit()
        total_duplicates += proc.duplicate_count
        total_semantic_retry_duplicates += proc.semantic_retry_duplicate_count
        peak_open_shards = max(peak_open_shards, proc.peak_open_shards)
        peak_keys = max(peak_keys, proc.peak_in_memory_keys)
    inventory.close()

    lineage_rel, lineage_sha, lineage_size = lineage_writer.finish()

    # ---- gap check (fail-closed) -----------------------------------
    accepted_gaps, missing_unproven = check_gaps(
        config, stations, stations_tz, start_local_date, end_local_date,
        accepted_by_family, gap_evidence)
    if missing_unproven:
        raise V6BuildError(
            "Unproven required cycle gaps fail closed: "
            + "; ".join(f"{g['family']} {g['cycle_utc']}"
                        for g in missing_unproven[:20]))

    # ---- assemble shard manifest from staging ----------------------
    shards_out = {}
    for p in sorted(staging.rglob("forecast_*.csv.gz")):
        if ".tmp" in p.name:
            continue
        rel = str(p.relative_to(staging)).replace("\\", "/")
        sha = raw_file_sha256(p)
        try:
            rows = _count_rows(p)
        except Exception:
            rows = 0
        shards_out[rel] = {
            "sha256": sha, "rows": rows,
            "size_bytes": p.stat().st_size,
            "model": rel.split("/")[0][len("model="):],
            "station": rel.split("/")[1][len("station="):],
            "year_month": rel.split("/")[2],
        }

    total_rows = sum(s["rows"] for s in shards_out.values())
    by_model_out, by_month_out = {}, {}
    for s in shards_out.values():
        by_model_out[s["model"]] = by_model_out.get(s["model"], 0) + s["rows"]
        by_month_out[s["year_month"]] = by_month_out.get(s["year_month"], 0) + s["rows"]

    coverage_manifest = {
        "schema_version": SCHEMA_VERSION,
        "canonical_table": CANONICAL_TABLE,
        "lineage": lineage0,
        "source_identity": src_identity,
        "start_local_date": start_local_date,
        "end_local_date": end_local_date,
        "stations": sorted(stations),
        "lineage_shards": [{"rel": lineage_rel, "sha256": lineage_sha,
                            "size_bytes": lineage_size}],
        "input_artifact_count_excluded_out_of_window": excluded_out_of_window,
        "shards": shards_out,
        "counts": {
            "total_rows": total_rows,
            "by_model": by_model_out,
            "by_month": by_month_out,
            "by_variable": counts["by_variable"],
            "by_model_station_month": {
                f"{m}|{s}": v for (m, s), v in counts["by_model_station_month"].items()},
            "by_member_era": dict(counts["by_member_era"]),
        },
        "gefs_era": gefs_era,
        "accepted_source_gaps": accepted_gaps,
        "rejected_artifacts": [],
        "duplicate_count": total_duplicates,
        "semantic_retry_duplicate_count": total_semantic_retry_duplicates,
        "bytes_read_payload": payload_bytes,
        "bytes_verification": verification_bytes,
        "bytes_written": sum(s["size_bytes"] for s in shards_out.values()),
        "peak_open_shards": peak_open_shards,
        "peak_in_memory_keys": peak_keys,
        "runtime_seconds": round(time.perf_counter() - start_wall, 3),
        "resume": {"was_resume": False, "noop": False},
        "inventory_db_rows": inv_rows,
        "partition_source_discovery": partition_stats,
    }
    source_manifest = {
        "schema_version": SCHEMA_VERSION,
        "canonical_table": CANONICAL_TABLE,
        "config_path": str(cfg_p),
        "config_canonical_sha256": lineage0["config_canonical_sha256"],
        "program_raw_sha256": lineage0["program_raw_sha256"],
        "raw_root": str(raw_root),
        "output_root": str(out_root),
        "lineage_shards": [{"rel": lineage_rel, "sha256": lineage_sha,
                            "size_bytes": lineage_size}],
        "output_shards": {
            rel: {"size_bytes": s["size_bytes"], "rows": s["rows"]}
            for rel, s in shards_out.items()
        },
    }

    # ---- atomic generation publication -----------------------------
    config_hash = lineage0["config_canonical_sha256"]
    gen_id, _ = new_generation_dirs(out_root, config_hash, start_local_date,
                                    end_local_date)
    gen = publish_generation(
        out_root, gen_id, shards_out, coverage_manifest, source_manifest,
        lineage_rel, staging)
    shutil.rmtree(staging, ignore_errors=True)

    if verbose:
        print(f"Published gen {gen_id}: {len(shards_out)} shards, "
              f"{total_rows} rows across {sorted(by_model_out)} models to {gen}")
    coverage_manifest["generation"] = gen_id
    return coverage_manifest


def _complete_resume(config, cfg_p, raw_root, out_root, staging, stations,
                     stations_tz, start_local_date, end_local_date, verbose,
                     start_wall, prior, gap_evidence, src_identity, lineage0,
                     catalog_hash):
    """Complete --resume: verify compact manifests + source stat/hash evidence,
    process zero payload artifacts, rewrite zero shards."""
    verification_bytes = 0
    gen = resolve_current(out_root)
    if gen is None:
        raise V6BuildError("Resume: no CURRENT generation to verify.")
    gen_id = gen.name
    shards = prior.get("shards", {})
    gen_shards = gen / "shards"
    for rel, info in shards.items():
        full = gen_shards / rel
        if not full.is_file():
            raise V6BuildError(f"Refusing to resume: recorded shard missing {rel}")
        if raw_file_sha256(full) != info.get("sha256"):
            raise V6BuildError(f"Refusing to resume: shard hash changed for {rel}")
    for lsh in prior.get("lineage_shards", []):
        lp = gen / lsh["rel"]
        if not lp.is_file():
            raise V6BuildError(
                f"Refusing to resume: lineage shard missing {lsh['rel']}")
        if raw_file_sha256(lp) != lsh.get("sha256"):
            raise V6BuildError(
                f"Refusing to resume: lineage shard hash changed {lsh['rel']}")
        for rec in _iter_lineage(lp):
            src = Path(rec["path"])
            if src.is_file():
                sha, n = raw_file_sha256_count(src)
                verification_bytes += n
                if rec.get("sha256") and sha != rec.get("sha256"):
                    raise V6BuildError(
                        f"Refusing to resume: source artifact hash changed "
                        f"for {rec.get('rel')} ({rec.get('path')}): current "
                        f"{sha} != recorded {rec.get('sha256')}")
    for p in gap_evidence.evidence_hashes:
        ep = raw_root / p
        if ep.is_file():
            _, n = raw_file_sha256_count(ep)
            verification_bytes += n

    out = {
        "schema_version": SCHEMA_VERSION,
        "canonical_table": CANONICAL_TABLE,
        "lineage": lineage0,
        "source_identity": src_identity,
        "start_local_date": start_local_date,
        "end_local_date": end_local_date,
        "stations": sorted(stations),
        "lineage_shards": prior.get("lineage_shards", []),
        "shards": prior.get("shards", {}),
        "counts": prior.get("counts", {}),
        "accepted_source_gaps": prior.get("accepted_source_gaps", []),
        "rejected_artifacts": [],
        "duplicate_count": 0,
        "semantic_retry_duplicate_count": prior.get(
            "semantic_retry_duplicate_count", 0),
        "bytes_read_payload": 0,
        "bytes_verification": verification_bytes,
        "bytes_written": 0,
        "peak_open_shards": prior.get("peak_open_shards", 0),
        "peak_in_memory_keys": prior.get("peak_in_memory_keys", 0),
        "runtime_seconds": round(time.perf_counter() - start_wall, 3),
        "resume": {"was_resume": True, "artifacts_processed": 0,
                   "shards_rewritten": 0, "noop": True},
        "generation": gen_id,
    }
    # Resume is a TRUE no-op: the generation's coverage_manifest.json, CURRENT
    # pointer, and all shards are left byte-for-byte and mtime-for-mtime
    # untouched. The verification report is returned (and printed by the CLI)
    # without persisting any rewrite into the immutable generation.
    shutil.rmtree(staging, ignore_errors=True)
    if verbose:
        print("RESUME: no-op complete. Zero payloads processed; zero shards "
              "rewritten; generation manifest/pointer untouched.")
    return out


def _iter_lineage(path):
    from .lineage import read_lineage_shard
    return read_lineage_shard(path)


def _count_rows(path):
    import gzip
    n = -1
    with gzip.open(path, "rt", encoding="utf-8") as f:
        for _ in f:
            n += 1
    return n
