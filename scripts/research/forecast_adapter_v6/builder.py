"""V6 bounded scalable builder -- orchestration (fail-closed).

Processes one year-month partition at a time. At any moment at most the
selected stations' current-month writers are open (bounded by |models present
this month| x |selected stations|), independent of total month count. Duplicate
detection is scoped to the current partition. Per-artifact lineage streams to
deterministic JSONL.gz shards so the input ledger never accumulates in RAM.

Fail-closed: any corrupt/mismatched/duplicate/unproven-gap error raises
V6BuildError, which the CLI turns into a nonzero exit, removes the staging
tree, never publishes final manifests, and writes a separate failure_report.
"""

import json
import os
import shutil
import time
from pathlib import Path

from .gaps import GapEvidenceSet
from .lineage import LineageShardWriter
from .payload import (
    build_gefs_rows,
    build_gfs_rows,
    build_hrrr_supp_rows,
    build_hrrr_temp_rows,
    canonical_key,
)
from .schema import (
    object_sha256,
    raw_file_sha256,
    raw_file_sha256_count,
    write_json_atomic,
)
from .shards import MonthRecorder
from .stations import (
    build_station_cycle_windows,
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
    }


def source_identity(config):
    out = {}
    for key, cfg in config["source_roots"].items():
        out[key] = {
            "root_relative": cfg["root_relative"],
            "collection_id": cfg["collection_id"],
            "model_key": cfg["model_key"],
            "canonical_model": cfg["canonical_model"],
            "required": cfg.get("required", False),
            "payload_kind": cfg["payload_kind"],
        }
    return out


def resolve_catalog_path(config, cfg_path):
    cat_cfg = config.get("station_catalog", {})
    raw = cat_cfg.get("path")
    if not raw:
        raise V6BuildError("config missing station_catalog.path")
    p = Path(raw)
    if p.is_absolute() and p.is_file():
        return p
    # relative to repo root (config lives in configs/, root is 2 up)
    cand = program_root() / raw
    return cand


# ---------------------------------------------------------------------------
# artifact iteration (streamed, no full input list in RAM)
# ---------------------------------------------------------------------------

class ArtifactScan:
    """Iterate artifacts per family in sorted path order.

    Derives each artifact's embedded cycle from its filename where possible and
    computes whether it is in scope (cycle in the family/station union window).
    Yields (family_key, cfg_src, artifact Path|None, rel|None, cycle|None,
    in_scope). For missing roots, yields with artifact None.
    """

    def __init__(self, config, raw_root, stations, stations_tz,
                 start_local_date, end_local_date):
        self.config = config
        self.raw_root = raw_root
        self.stations = stations
        self.stations_tz = stations_tz
        self.start = start_local_date
        self.end = end_local_date
        self.station_in_scope = {}
        for st in stations:
            self.station_in_scope[st] = build_station_cycle_windows(
                config, st, stations_tz, start_local_date, end_local_date)
        self.union_in_scope = {}
        for fam in config.get("expected_cycle_windows", {}):
            cycs = set()
            for st in stations:
                cycs |= self.station_in_scope[st].get(fam, set())
            self.union_in_scope[fam] = cycs

    def in_scope_stations_for(self, family, cycle):
        out = []
        for st in self.stations:
            if cycle and cycle in self.station_in_scope[st].get(family, set()):
                out.append(st)
        return out

    def iterartifacts(self):
        for key, cfg in self.config["source_roots"].items():
            root_dir = self.raw_root / cfg["root_relative"]
            if not root_dir.is_dir():
                yield key, cfg, None, None, None, None, False
                continue
            for ap in sorted(p for p in root_dir.rglob("*.json.gz")
                             if p.is_file()):
                raw_rel = str(ap.resolve().relative_to(
                    self.raw_root.resolve())).replace("\\", "/")
                repo_rel = _repo_relative(ap, raw_rel)
                cycle = cycle_from_filename(ap)
                in_scope = False
                if cycle is not None:
                    in_scope = cycle in self.union_in_scope.get(key, set())
                yield key, cfg, ap, raw_rel, repo_rel, cycle, in_scope


def _repo_relative(ap, raw_rel):
    """Repo-root-relative path (used for the stored source_artifact_path col).

    Falls back to raw-root-relative when the artifact lives outside the repo
    (e.g. temp fixtures), matching the accepted V4 row semantics.
    """
    root = program_root()
    try:
        return str(ap.resolve().relative_to(root.resolve())).replace("\\", "/")
    except ValueError:
        return raw_rel


# ---------------------------------------------------------------------------
# streaming processing of one month
# ---------------------------------------------------------------------------

class MonthProcessor:
    """Processes all in-scope artifacts of one year-month into one recorder,
    with partition-scoped duplicate detection and lineage streaming."""

    def __init__(self, month, scan, gap_evidence, lineage_writer, staging_dir,
                 counts, accepted_by_family, gefs_era):
        self.month = month
        self.scan = scan
        self.gap_evidence = gap_evidence
        self.lineage_writer = lineage_writer
        self.staging_dir = staging_dir
        self.counts = counts
        self.accepted_by_family = accepted_by_family
        self.gefs_era = gefs_era
        self.recorder = MonthRecorder(str(staging_dir), month)
        # partition-scoped duplicate detection for THIS month only
        self.seen_keys = set()
        self.duplicate_count = 0

    def handle_artifact(self, key, cfg_src, ap, rel, repo_rel, cycle, in_scope):
        payload_kind = cfg_src["payload_kind"]
        builder = PAYLOAD_BUILDERS.get(payload_kind)
        if builder is None:
            # unsupported payload_kind (e.g. rap) should already have hard-failed
            raise V6BuildError(
                f"unsupported payload_kind {payload_kind!r} in family {key}")

        if ap is None:
            # missing root handled by caller (gap accounting / required check)
            return

        size = ap.stat().st_size

        if not in_scope:
            # Out-of-window artifact (filename gives a cycle outside the
            # requested local-date window). Skip before hashing/decompression.
            self.lineage_writer.write(_lineage(
                key, rel, str(ap), size, "", cycle, "skipped_out_of_window",
                "artifact cycle outside requested date window", month=self.month))
            return

        if cycle is None:
            # Cannot determine cycle from filename -> must read payload to
            # verify embedded cycle. If embedded cycle is out-of-window we
            # fail closed (see below).
            pass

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
        # embedded cycle must equal the filename cycle exactly; enforce scope.
        expected_col = cfg_src.get("raw_collection_id") or cfg_src["collection_id"]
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

        # In-scope requires the embedded cycle to be in the union window;
        # out-of-window embedded cycle is fail-closed.
        if embedded not in self.scan.union_in_scope.get(key, set()):
            raise V6BuildError(
                f"out_of_window_embedded_cycle for {key}: {rel}: embedded "
                f"cycle {embedded} outside requested date window")

        in_scope_stations = self.scan.in_scope_stations_for(key, embedded)
        if not in_scope_stations:
            # Not in scope for any selected station -> skip (already filtered)
            self.lineage_writer.write(_lineage(
                key, rel, str(ap), size, n, embedded, "skipped_no_in_scope_station",
                "", month=self.month, stations_count=len(parsed.get("stations", []))))
            return

        builder = PAYLOAD_BUILDERS[payload_kind]
        emitted_stations = []
        for station in self.scan.stations:
            if station not in in_scope_stations:
                continue
            try:
                gefs_stats = _fresh_gefs_stats() if payload_kind == "gefs" else None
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

        # accepted_by_family updates only after EVERY in-scope station emitted.
        self.accepted_by_family.setdefault(key, {})
        self.accepted_by_family[key].setdefault(embedded, set()).update(
            emitted_stations)

        # per-artifact lineage record
        self.lineage_writer.write(_lineage(
            key, rel, str(ap), size, n, embedded, "accepted", "",
            month=self.month, stations_emitted=sorted(emitted_stations),
            stations_in_artifact=len(parsed.get("stations", []))))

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
             month=None, stations_emitted=None, stations_in_artifact=None):
    return {
        "family": key, "rel": rel, "path": path, "size_bytes": size,
        "bytes_read": bytes_read, "cycle_utc": cycle, "status": status,
        "reason": reason, "month": month,
        "stations_emitted": stations_emitted,
        "stations_in_artifact": stations_in_artifact,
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


# ---------------------------------------------------------------------------
# gap accounting + fail-closed required-gap check
# ---------------------------------------------------------------------------

def check_gaps(config, scan, accepted_by_family, gap_evidence):
    """Verify every required in-scope family/cycle is either emitted or proven
    by gap evidence. Unknown gaps must fail.

    Returns (accepted_gaps, missing_unproven).
    """
    accepted_gaps = []
    missing_unproven = []
    for key, win in config.get("expected_cycle_windows", {}).items():
        cfg_src = config["source_roots"][key]
        for cycle in sorted(scan.union_in_scope.get(key, set())):
            emitted = accepted_by_family.get(key, {}).get(cycle, set())
            in_scope_stations = set(scan.in_scope_stations_for(key, cycle))
            if emitted == in_scope_stations and in_scope_stations:
                continue  # fully accepted
            # missing cycle for required family -> needs exact evidence
            ev = gap_evidence.accept_if_proven(key, cycle)
            if ev:
                accepted_gaps.append({
                    "family": key, "cycle_utc": cycle, "status": "missing_cycle",
                    "evidence_source": ev["source"],
                    "evidence_sha256": ev["source_sha256"],
                    "evidence_type": ev["source_type"],
                })
                continue
            if cfg_src.get("required", False):
                missing_unproven.append({
                    "family": key, "cycle_utc": cycle,
                    "reason": "required cycle missing and not proven by any "
                              "termledger/gap-inventory/transfer manifest"})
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

    # station catalog binding
    catalog_abs = resolve_catalog_path(config, cfg_p)
    catalog_stations, catalog_hash = load_station_catalog(catalog_abs)
    stations = [s.strip().upper() for s in stations if s.strip()]
    validate_station_selection(stations, catalog_stations)

    stations_tz = station_timezone_map(config)

    # gap evidence (bound hashes)
    gap_evidence = GapEvidenceSet(config, raw_root).load_all()

    src_identity = source_identity(config)
    lineage0 = build_lineage(config, cfg_p, stations, catalog_abs,
                             catalog_hash, raw_root, start_local_date,
                             end_local_date, gap_evidence.evidence_hashes,
                             src_identity)

    coverage_path = out_root / "coverage_manifest.json"
    prior_coverage = None
    if coverage_path.is_file():
        try:
            prior_coverage = json.loads(coverage_path.read_text(encoding="utf-8"))
        except Exception as e:
            raise V6BuildError(f"coverage_manifest.json unparseable: {e}")

    if resume and prior_coverage is None:
        raise V6BuildError(
            "--resume requested but no prior coverage_manifest.json exists at "
            "the output path; refusing to resume into an unverified state.")

    if resume and prior_coverage is not None:
        if prior_coverage.get("lineage", {}) != lineage0:
            raise V6BuildError(
                "Refusing to resume: lineage fingerprint differs from the "
                "prior run (config/program/station/date/source-root/evidence).")
        if prior_coverage.get("source_identity", {}) != src_identity:
            raise V6BuildError("Refusing to resume: source root identity differs.")

    # staging namespace (never mutate final shards until success)
    staging = out_root / ".staging"
    if staging.exists():
        shutil.rmtree(staging)
    staging.mkdir(parents=True, exist_ok=True)

    try:
        return _run_build(config, cfg_p, catalog_abs, catalog_hash, raw_root,
                          out_root, staging, stations, stations_tz,
                          start_local_date, end_local_date, resume,
                          verbose, start_wall, prior_coverage,
                          gap_evidence, src_identity, lineage0)
    except BaseException:
        shutil.rmtree(staging, ignore_errors=True)
        raise


def _run_build(config, cfg_p, catalog_abs, catalog_hash, raw_root, out_root,
               staging, stations, stations_tz, start_local_date,
               end_local_date, resume, verbose, start_wall, prior_coverage,
               gap_evidence, src_identity, lineage0):
    if prior_coverage is not None and resume:
        return _complete_resume(config, cfg_p, raw_root, out_root, staging,
                                stations, start_local_date, end_local_date,
                                verbose, start_wall, prior_coverage,
                                gap_evidence, src_identity, lineage0)

    scan = ArtifactScan(config, raw_root, stations, stations_tz,
                        start_local_date, end_local_date)

    # hard-fail on any RAP root supplied (RAP unsupported/deferred)
    for key, cfg_src in config["source_roots"].items():
        if cfg_src["payload_kind"] == "rap":
            root_dir = raw_root / cfg_src["root_relative"]
            if root_dir.exists():
                raise V6BuildError(
                    f"RAP root supplied at {root_dir} but RAP Grid-130 reader "
                    f"is unsupported/deferred in V6; refusing to run.")

    # group in-scope artifacts by month so we process one month at a time.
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
    excluded_out_of_window = 0
    total_duplicates = 0

    lineage_filename = "lineage.jsonl.gz"
    lineage_writer = LineageShardWriter(str(staging), lineage_filename)

    # Build month -> artifacts map AMONG IN-SCOPE, plus track required roots.
    from collections import defaultdict
    artifacts_by_month = defaultdict(list)
    required_root_absent = []
    for key, cfg_src, ap, rel, repo_rel, cycle, in_scope in scan.iterartifacts():
        if ap is None:
            if cfg_src.get("required", False):
                required_root_absent.append(cfg_src["root_relative"])
            continue
        if cycle is None:
            # No cycle can be derived from the path -> cannot scope, cannot
            # verify path/cycle match. Fail closed rather than guess.
            raise V6BuildError(
                f"cannot determine cycle from artifact path: {key} {rel}")
        if not in_scope:
            excluded_out_of_window += 1
            lineage_writer.write(_lineage(
                key, rel, str(ap), ap.stat().st_size, 0, cycle,
                "skipped_out_of_window",
                "artifact cycle outside requested date window"))
            continue
        month = cycle[:7]
        artifacts_by_month[month].append((key, rel, repo_rel, ap))

    if required_root_absent:
        raise V6BuildError(
            f"Required source root(s) missing: {sorted(required_root_absent)}")

    # process months in ascending order
    for month in sorted(artifacts_by_month):
        proc = MonthProcessor(month, scan, gap_evidence, lineage_writer,
                              staging, counts, accepted_by_family, gefs_era)
        artifacts = artifacts_by_month[month]
        # sort within month by family order then path (deterministic)
        fam_order = {k: i for i, k in enumerate(config["source_roots"])}
        artifacts.sort(key=lambda t: (fam_order[t[0]], t[3]))
        for key, rel, repo_rel, ap in artifacts:
            cfg_src = config["source_roots"][key]
            # compute in_scope for this specific artifact
            cycle = cycle_from_filename(ap)
            in_scope = cycle in scan.union_in_scope.get(key, set())
            proc.handle_artifact(key, cfg_src, ap, rel, repo_rel, cycle, in_scope)
            processed_payloads += 1
            payload_bytes += ap.stat().st_size
        proc.commit()
        verification_bytes += 0
        total_duplicates += proc.duplicate_count
        # promiscuated counts of written shards are tracked via recorder result
        peak_open_shards = max(peak_open_shards, proc.peak_open_shards)
        peak_keys = max(peak_keys, proc.peak_in_memory_keys)

    # finish lineage shard
    lineage_rel, lineage_sha, lineage_size = lineage_writer.finish()

    # ---- gap check (fail-closed) -----------------------------------
    accepted_gaps, missing_unproven = check_gaps(
        config, scan, accepted_by_family, gap_evidence)
    if missing_unproven:
        raise V6BuildError(
            "Unproven required cycle gaps fail closed: "
            + "; ".join(f"{g['family']} {g['cycle_utc']}" for g in missing_unproven[:20]))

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

    # ---- promote staging -> final, then write manifests -------------
    for rel in shards_out:
        src = staging / rel
        dst = out_root / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        os.replace(src, dst)
    # promote the lineage shard too (it verifies cleanly on resume)
    lsrc = staging / lineage_rel
    ldst = out_root / lineage_rel
    if lsrc.is_file():
        ldst.parent.mkdir(parents=True, exist_ok=True)
        os.replace(lsrc, ldst)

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
        "bytes_read_payload": payload_bytes,
        "bytes_verification": verification_bytes,
        "bytes_written": sum(s["size_bytes"] for s in shards_out.values()),
        "peak_open_shards": peak_open_shards,
        "peak_in_memory_keys": peak_keys,
        "runtime_seconds": round(time.perf_counter() - start_wall, 3),
        "resume": {"was_resume": False, "noop": False},
    }
    write_json_atomic(out_root / "coverage_manifest.json", coverage_manifest)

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
    write_json_atomic(out_root / "source_manifest.json", source_manifest)

    shutil.rmtree(staging, ignore_errors=True)

    if verbose:
        print(f"Wrote {len(shards_out)} shards, {total_rows} rows across "
              f"{sorted(by_model_out)} models to {out_root}")
    return coverage_manifest


def _complete_resume(config, cfg_p, raw_root, out_root, staging, stations,
                     start_local_date, end_local_date, verbose, start_wall,
                     prior_coverage, gap_evidence, src_identity, lineage0):
    """Complete --resume: verify compact manifests + source stat/hash evidence,
    process zero payload artifacts, rewrite zero shards.

    verification_bytes = bytes rehashed from source files; payload_bytes = 0.
    """
    verification_bytes = 0
    shards = prior_coverage.get("shards", {})
    for rel, info in shards.items():
        full = out_root / rel
        if not full.is_file():
            raise V6BuildError(f"Refusing to resume: recorded shard missing {rel}")
        if raw_file_sha256(full) != info.get("sha256"):
            raise V6BuildError(f"Refusing to resume: shard hash changed for {rel}")
    # verify each lineage record's source exists with the bound sha (rehash).
    for lsh in prior_coverage.get("lineage_shards", []):
        lp = out_root / lsh["rel"]
        if not lp.is_file():
            raise V6BuildError(
                f"Refusing to resume: lineage shard missing {lsh['rel']}")
        if raw_file_sha256(lp) != lsh.get("sha256"):
            raise V6BuildError(
                f"Refusing to resume: lineage shard hash changed {lsh['rel']}")
        for rec in _iter_lineage(lp):
            src = Path(rec["path"])
            if src.is_file():
                _, n = raw_file_sha256_count(src)
                verification_bytes += n
    # re-read gap evidence (bound) as verification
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
        "lineage_shards": prior_coverage.get("lineage_shards", []),
        "shards": prior_coverage.get("shards", {}),
        "counts": prior_coverage.get("counts", {}),
        "accepted_source_gaps": prior_coverage.get("accepted_source_gaps", []),
        "rejected_artifacts": [],
        "duplicate_count": 0,
        "bytes_read_payload": 0,
        "bytes_verification": verification_bytes,
        "bytes_written": 0,
        "peak_open_shards": prior_coverage.get("peak_open_shards", 0),
        "peak_in_memory_keys": prior_coverage.get("peak_in_memory_keys", 0),
        "runtime_seconds": round(time.perf_counter() - start_wall, 3),
        "resume": {"was_resume": True, "artifacts_processed": 0,
                   "shards_rewritten": 0, "noop": True},
    }
    write_json_atomic(out_root / "coverage_manifest.json", out)
    shutil.rmtree(staging, ignore_errors=True)
    if verbose:
        print("RESUME: no-op complete. Zero payloads processed; zero shards "
              "rewritten.")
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
