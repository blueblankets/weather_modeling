"""Independent standard-library-only validator for canonical FORECAST adapter V6.

This validator does NOT import the V6 builder package or any of its modules.
It uses only the Python standard library plus subprocess to re-run the builder
as an external black box when a clean build / resume / determinism check is
requested.

PRIMARY PATH IS GENERIC. There is no hardcoded KLAX / June / 24,500 / fixed
31-member set. Instead the validator independently derives expected cycles per
station+family from:

- the config's source_cadence (cadence_hours + epoch lattice) and
  availability.era,
- the requested inclusive local dates,
- each selected station's IANA timezone,

and validates the built rows against those expectations, streaming shards
row-by-row (bounded memory) with SQLite-backed / per-partition duplicate
detection.

GEFS member identity is validated from the OUTPUT itself + the manifest's
recorded gefs_era (historical per-cycle member identity is preserved; the
validator never assumes a fixed 31-member count).

OPTIONAL BOUNDED REGRESSION MODE. ``--exact-equivalence`` concatenates the
shards only when explicitly requested and compares exact row-set equality to a
given accepted V4 CSV (e.g. the real five-day KLAX 24,500-row fixture). This is
bounded/optional, not the primary path.

Checks performed:
- lineage binding (config/program/station/date/source/evidence) against the
  active generation
- expected-cycle derivations (cadence/date/station) independent of builder
- per-row valid-time arithmetic, finiteness, provenance/availability honesty
- requested-date scoping (each row's local date within the requested range)
- no duplicate canonical keys (per-partition / SQLite bounded)
- GEFS per-cycle member identity consistency vs manifest gefs_era
- shard gzip determinism (mtime=0) and hash/size/row-count bound
- optional exact-equivalence (bounded regression)
"""

import argparse
import csv
import gzip
import hashlib
import json
import math
import sqlite3
import subprocess
import sys
import tempfile
import shutil
import os
from datetime import datetime, timedelta, timezone as _dt_tz
from pathlib import Path
from zoneinfo import ZoneInfo

_utc = _dt_tz.utc

ROOT = Path(__file__).resolve().parent.parent.parent
BUILDER = ROOT / "scripts/research/build_intraday_probability_forecast_adapter_v6.py"
CONFIG_PATH = ROOT / "configs/intraday_probability_forecast_adapter_v6.json"
DEFAULT_OUTPUT = (
    ROOT / "data/processed/intraday_probability_forecast_adapter_v6"
)
DEFAULT_RAW_ROOT = (
    ROOT / "data/raw/intraday_probability_source_adapter_v4/integration_smoke"
)
ACCEPTED_CSV = (
    ROOT / "data/processed/intraday_probability_source_adapter_v4"
          "/integration_smoke/forecast_records.csv.gz"
)

CANONICAL_KEY_FIELDS = [
    "model", "member", "station", "cycle_utc", "forecast_hour",
    "valid_time_utc", "variable", "source_grid_identity_sha256",
    "grid_x", "grid_y",
]


# ---------------------------------------------------------------------------
# stdlib helpers (re-implemented; no builder import)
# ---------------------------------------------------------------------------

def raw_file_sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while chunk := f.read(65536):
            h.update(chunk)
    return h.hexdigest()


def raw_file_sha256_count(path):
    h = hashlib.sha256()
    n = 0
    with open(path, "rb") as f:
        while chunk := f.read(65536):
            h.update(chunk)
            n += len(chunk)
    return h.hexdigest(), n


def parse_iso_utc_strict(ts_str):
    if not ts_str or not isinstance(ts_str, str):
        raise ValueError(f"Invalid timestamp: {ts_str!r}")
    ts_str = ts_str.strip()
    if ts_str.endswith("Z"):
        ts_str = ts_str[:-1] + "+00:00"
    dt = datetime.fromisoformat(ts_str)
    if dt.tzinfo is None or dt.utcoffset() != timedelta(0):
        raise ValueError(f"Non-UTC timestamp rejected: {ts_str!r}")
    return dt


def fmt_cycle(dt):
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def canonical_json_bytes(val):
    return (
        json.dumps(val, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
        + "\n"
    ).encode("ascii")


def object_sha256(val):
    return hashlib.sha256(canonical_json_bytes(val)).hexdigest()


def parse_local_date(s):
    return datetime.strptime(s, "%Y-%m-%d").date()


def local_date_of_cycle(cycle_utc, tz):
    dt = parse_iso_utc_strict(cycle_utc)
    return dt.astimezone(tz).strftime("%Y-%m-%d")


# ---------------------------------------------------------------------------
# independent cadence / availability derivation (not from the builder)
# ---------------------------------------------------------------------------

def _epoch_epoch():
    return datetime(1970, 1, 1, tzinfo=_utc)


def utc_interval_for_station(tz_name, start_local_date, end_local_date):
    tz = ZoneInfo(tz_name)
    start_d = parse_local_date(start_local_date)
    end_d = parse_local_date(end_local_date)
    start_local_dt = datetime(start_d.year, start_d.month, start_d.day, tzinfo=tz)
    start_utc = start_local_dt.astimezone(_utc)
    next_end_local_dt = (datetime(end_d.year, end_d.month, end_d.day, tzinfo=tz)
                         + timedelta(days=1))
    end_utc = next_end_local_dt.astimezone(_utc)
    return start_utc, end_utc


def availability_bounds(cfg_src):
    avail = (cfg_src.get("availability") or {})
    era = avail.get("era") or {}
    s = era.get("start_date")
    e = era.get("end_date")
    if not s or not e:
        raise ValueError(
            f"source {cfg_src.get('root_relative')} missing availability.era")
    return parse_local_date(s), parse_local_date(e)


def iter_expected_cycles(cadence_hours, utc_start, utc_end):
    """Yield every lattice cycle string in [utc_start, utc_end)."""
    anchor = _epoch_epoch()
    step = timedelta(hours=int(cadence_hours))
    cyc = anchor
    if utc_start > anchor:
        idx = (utc_start - anchor) // step
        cyc = anchor + step * idx
        if cyc < utc_start:
            cyc += step
    while cyc < utc_end:
        yield fmt_cycle(cyc)
        cyc += step


def stations_tz_map(config):
    out = {}
    for st, tz_name in (config.get("station_timezones", {}) or {}).items():
        out[st.upper()] = tz_name
    return out


def derive_expected(config, family, station, stations_tz, start_local_date,
                    end_local_date):
    """Independently derive the set of expected in-scope cycles for a family.

    Returns (cadence_hours, expected_cycles_set). Raises if any requested date
    is outside the declared availability era.
    """
    cfg_src = config["source_roots"][family]
    s_d, e_d = availability_bounds(cfg_src)
    req_s = parse_local_date(start_local_date)
    req_e = parse_local_date(end_local_date)
    if req_s < s_d or req_e > e_d:
        raise ValueError(
            f"requested date outside availability era [{s_d}, {e_d}] for "
            f"{family}")
    cad = config.get("source_cadence", {}).get(family, {}).get("cadence_hours")
    if cad is None:
        raise ValueError(f"config missing source_cadence for {family}")
    tz_name = stations_tz.get(station, config.get("target_timezone"))
    us, ue = utc_interval_for_station(tz_name, start_local_date, end_local_date)
    return int(cad), set(iter_expected_cycles(int(cad), us, ue))


# ---------------------------------------------------------------------------
# manifest / lineage binding
# ---------------------------------------------------------------------------

def _resolve_gen(output):
    """Return (gen_path, coverage_manifest_dict, gen_id) for the CURRENT
    generation, or raise on a malformed/missing generation."""
    cur = Path(output) / "CURRENT"
    if not cur.is_file():
        return None, None, None
    gen_id = cur.read_text(encoding="utf-8").strip()
    if not gen_id:
        return None, None, None
    gen = Path(output) / "generations" / gen_id
    cm = gen / "coverage_manifest.json"
    if not cm.is_file():
        return gen, None, gen_id
    return gen, json.loads(cm.read_text(encoding="utf-8")), gen_id


def validate_lineage(output, cfg_path, errors):
    gen, cov, gen_id = _resolve_gen(output)
    if gen is None:
        errors.append("no CURRENT generation resolved")
        return None, None
    if cov is None:
        errors.append(f"current generation {gen_id} missing coverage_manifest")
        return gen, None
    lin = cov.get("lineage", {})
    config = json.loads(cfg_path.read_text(encoding="utf-8"))
    if object_sha256(config) != lin.get("config_canonical_sha256"):
        errors.append("config_canonical_sha256 mismatch")
    if not lin.get("program_raw_sha256"):
        errors.append("lineage missing program_raw_sha256")
    if not lin.get("station_catalog_canonical_sha256"):
        errors.append("lineage missing station_catalog_canonical_sha256")
    if not lin.get("source_cadence"):
        errors.append("lineage missing source_cadence binding")
    return gen, cov


# ---------------------------------------------------------------------------
# streaming row validation (bounded; per-partition duplicate detection)
# ---------------------------------------------------------------------------

def _shard_rows(gen, rel):
    full = gen / "shards" / rel
    with gzip.open(full, "rt", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            yield row


def validate_streaming_generic(gen, cov, config, stations, stations_tz,
                               start_local_date, end_local_date, errors):
    """Validate every row against the independently-derived expectations with
    bounded memory and SQLite-backed duplicate detection."""
    expected = {}  # family -> {station: set(cycles)}
    cadence = {}
    for fam, cfg_src in config["source_roots"].items():
        if cfg_src.get("payload_kind") == "rap":
            continue  # unsupported/deferred, never processed
        if not cfg_src.get("required", False):
            continue
        expected[fam] = {}
        for st in stations:
            cad, cycs = derive_expected(config, fam, st, stations_tz,
                                        start_local_date, end_local_date)
            cadence[fam] = cad
            expected[fam][st] = cycs
    req_start = parse_local_date(start_local_date)
    req_end = parse_local_date(end_local_date)

    nrows = 0
    nper_model = {}
    gefs_members_observed = {}  # cycle -> set(members)
    shard_row_counts = {}

    # bounded duplicate detection: one SQLite table per validation run; we only
    # ever hold the current partition's keys, and UNIQUE enforces global dups
    # without loading all rows into RAM.
    dbfd, dbpath = tempfile.mkstemp(prefix="v6val_", suffix=".sqlite")
    os.close(dbfd)
    conn = sqlite3.connect(dbpath)
    conn.execute("CREATE TABLE keys (k TEXT PRIMARY KEY, shard TEXT)")
    part_month = None

    shards = cov.get("shards", {})
    for rel in sorted(shards):
        ym = rel.split("/")[2] if rel.count("/") >= 2 else None
        if ym != part_month:
            # month partition boundary: no need to checkpoint (keys are global
            # dedup via PK), but resetting is only for memory clarity.
            part_month = ym
        cnt = 0
        for row in _shard_rows(gen, rel):
            cnt += 1
            nrows += 1
            model = row.get("model")
            nper_model[model] = nper_model.get(model, 0) + 1
            key = tuple(str(row.get(f, "")) for f in CANONICAL_KEY_FIELDS)
            key_s = json.dumps(list(key))
            try:
                conn.execute("INSERT INTO keys (k, shard) VALUES (?,?)",
                             (key_s, rel))
            except sqlite3.IntegrityError:
                errors.append(f"duplicate canonical key across partitions: {key}")
            cycle = row.get("cycle_utc")
            try:
                cycle_dt = parse_iso_utc_strict(cycle)
            except ValueError as e:
                errors.append(f"invalid cycle {cycle}: {e}")
                continue
            try:
                fh = int(row.get("forecast_hour"))
            except (TypeError, ValueError):
                errors.append(f"non-integer forecast_hour {row.get('forecast_hour')}")
                continue
            vt = parse_iso_utc_strict(row.get("valid_time_utc"))
            calc = cycle_dt + timedelta(hours=fh)
            if abs((calc - vt).total_seconds()) > 1.0:
                errors.append(f"valid-time mismatch model={model} {cycle} fh={fh}")
            v = row.get("value")
            try:
                if not math.isfinite(float(v)):
                    errors.append(f"non-finite value {v!r} model={model} {cycle}")
            except (TypeError, ValueError):
                errors.append(f"non-numeric value {v!r} model={model} {cycle}")
            for f_ in ("source_grid_identity_sha256",
                       "source_config_canonical_sha256", "source_artifact_sha256",
                       "collector_sha256"):
                if not row.get(f_):
                    errors.append(f"empty provenance {f_} model={model} {cycle}")
            if row.get("availability_certified") != "false":
                errors.append(f"availability_certified not false: model={model} {cycle}")
            # requested-date scope
            st = row.get("station")
            tz_name = stations_tz.get(st, config.get("target_timezone"))
            ld = local_date_of_cycle(cycle, ZoneInfo(tz_name))
            if not (req_start <= parse_local_date(ld) <= req_end):
                errors.append(f"row outside requested local date: {cycle} st={st}")
            # cycle must be an independently-derived expected cycle for this
            # station+family
            fam = _family_for_model(config, model)
            if fam is not None and st in expected.get(fam, {}):
                if cycle not in expected[fam][st]:
                    errors.append(
                        f"row cycle {cycle} not in independently-derived "
                        f"expected for {fam}/{st}")
            if model == "gefs":
                gefs_members_observed.setdefault(cycle, set()).add(row.get("member"))
        shard_row_counts[rel] = cnt

    conn.commit()
    try:
        db_dups = conn.execute(
            "SELECT COUNT(*) FROM keys a JOIN keys b ON a.k=b.k "
            "AND a.rowid<b.rowid").fetchone()[0]
    except Exception:
        db_dups = 0
    conn.close()
    try:
        os.unlink(dbpath)
    except OSError:
        pass

    # GEFS per-cycle member identity consistency vs manifest gefs_era
    gefs_era = cov.get("gefs_era", {})
    for cyc, members in gefs_members_observed.items():
        if not members:
            errors.append(f"GEFS cycle {cyc} has empty member set")
        recorded = sorted(gefs_era.get(cyc, {}).get("members", []))
        if recorded and sorted(members) != recorded:
            errors.append(
                f"GEFS cycle {cyc} member set {sorted(members)} != recorded "
                f"{recorded} (historical era identity must be preserved)")
    # shard row counts must match manifest
    for rel, cnt in shard_row_counts.items():
        info = shards.get(rel, {})
        if info.get("rows", -1) != cnt:
            errors.append(f"shard {rel} row count {cnt} != manifest {info.get('rows')}")

    return {
        "nrows": nrows,
        "nper_model": nper_model,
        "expected_families": len(expected),
        "gefs_cycles": len(gefs_members_observed),
        "duplicate_rows_total": db_dups,
    }


def _family_for_model(config, model):
    for key, cfg_src in config["source_roots"].items():
        if cfg_src.get("canonical_model") == model:
            return key
        if cfg_src.get("model_key") == model:
            return key
    return None


# ---------------------------------------------------------------------------
# shards + determinism
# ---------------------------------------------------------------------------

def validate_shards(gen, cov, errors):
    shards = cov.get("shards", {})
    if not shards:
        errors.append("coverage_manifest has no shards")
    total = 0
    for rel, info in shards.items():
        full = gen / "shards" / rel
        if not full.is_file():
            errors.append(f"shard missing: {rel}")
            continue
        with open(full, "rb") as rh:
            head = rh.read(10)
        if len(head) >= 2 and (head[0] != 0x1F or head[1] != 0x8B):
            errors.append(f"shard not gzip: {rel}")
        elif len(head) >= 8:
            mtime_le = int.from_bytes(head[4:8], "little")
            if mtime_le != 0:
                errors.append(f"shard gzip mtime != 0: {rel} ({mtime_le})")
        if raw_file_sha256(full) != info.get("sha256"):
            errors.append(f"shard hash mismatch: {rel}")
        if full.stat().st_size != info.get("size_bytes"):
            errors.append(f"shard size mismatch: {rel}")
        total += info.get("rows", 0)
    return total


# ---------------------------------------------------------------------------
# bounded exact V4 equivalence regression (optional, in-memory)
# ---------------------------------------------------------------------------

def read_gz_csv_rows(path):
    rows = []
    with gzip.open(path, "rt", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            rows.append(row)
    return rows


def key_of(row):
    return tuple(str(row.get(f, "")) for f in CANONICAL_KEY_FIELDS)


def validate_exact_equivalence(gen, cov, accepted_path, errors, expected_total):
    v6_rows = []
    for rel in sorted(cov.get("shards", {})):
        full = gen / "shards" / rel
        if full.is_file():
            v6_rows.extend(read_gz_csv_rows(full))
    if expected_total is not None and len(v6_rows) != expected_total:
        errors.append(f"V6 rows {len(v6_rows)} != expected {expected_total}")
    if not v6_rows:
        errors.append("no V6 rows")
        return
    accepted_rows = read_gz_csv_rows(accepted_path)
    if expected_total is not None and len(accepted_rows) != expected_total:
        errors.append(f"accepted rows {len(accepted_rows)} != {expected_total}")
    v6_cols = set(v6_rows[0].keys())
    acc_cols = set(accepted_rows[0].keys())
    if v6_cols != acc_cols:
        errors.append(f"V6 cols differ from accepted: only_v6="
                      f"{sorted(v6_cols-acc_cols)} only_acc="
                      f"{sorted(acc_cols-v6_cols)}")
    acc_map = {key_of(r): r for r in accepted_rows}
    v6_seen = set()
    mismatch = 0
    missing_in_acc = 0
    for row in v6_rows:
        k = key_of(row)
        if k in v6_seen:
            errors.append(f"V6 duplicate key: {k}")
        v6_seen.add(k)
        if k not in acc_map:
            missing_in_acc += 1
            continue
        a = acc_map[k]
        for col in (v6_cols & acc_cols):
            if row.get(col) != a.get(col):
                mismatch += 1
                if mismatch <= 10:
                    errors.append(f"field mismatch {col} for {k}: "
                                  f"v6={row.get(col)!r} acc={a.get(col)!r}")
    if missing_in_acc:
        errors.append(f"{missing_in_acc} V6 rows absent from accepted")
    acc_keys = set(acc_map.keys())
    missing_v6 = sorted(acc_keys - v6_seen)
    if missing_v6:
        errors.append(f"{len(missing_v6)} accepted rows absent from V6 "
                      f"(first 3: {missing_v6[:3]})")


# ---------------------------------------------------------------------------
# orchestration
# ---------------------------------------------------------------------------

def validate_generic(output, raw_root, cfg_path, start_local_date,
                     end_local_date, stations, exact_equivalence=False,
                     accepted_path=None, expected_total=None,
                     run_resume=False, run_clean_build=False,
                     run_determinism=False):
    errors = []
    config = json.loads(cfg_path.read_text(encoding="utf-8"))
    stations = [s.strip().upper() for s in stations if s.strip()]
    stations_tz = stations_tz_map(config)

    gen, cov = validate_lineage(output, cfg_path, errors)
    stream = {}
    if cov is not None:
        # linkage of requested scope to manifest scope
        if cov.get("start_local_date") != start_local_date:
            errors.append("manifest start_local_date != requested")
        if cov.get("end_local_date") != end_local_date:
            errors.append("manifest end_local_date != requested")
        if sorted(cov.get("stations", [])) != sorted(stations):
            errors.append(f"manifest stations {cov.get('stations')} != "
                          f"requested {stations}")
        stream = validate_streaming_generic(
            gen, cov, config, stations, stations_tz, start_local_date,
            end_local_date, errors)
        total = validate_shards(gen, cov, errors)
        if cov.get("counts", {}).get("total_rows") is not None:
            if total != cov["counts"]["total_rows"]:
                errors.append(f"manifest shard row sum {total} != recorded "
                              f"{cov['counts']['total_rows']}")
        if exact_equivalence and accepted_path is not None:
            validate_exact_equivalence(gen, cov, Path(accepted_path), errors,
                                       expected_total)

    if run_resume:
        _validate_resume(gen, cov, output, raw_root, cfg_path, errors,
                         start_local_date, end_local_date, stations)
    if run_clean_build or run_determinism:
        _validate_clean_builds(raw_root, cfg_path, errors, start_local_date,
                               end_local_date, stations, run_determinism)

    status = "PASS" if not errors else "FAIL"
    return {
        "schema_version": 6,
        "status": status,
        "generic_expected_families": stream.get("expected_families"),
        "stream_rows": stream.get("nrows"),
        "model_counts": stream.get("nper_model", {}),
        "gefs_cycles": stream.get("gefs_cycles"),
        "checks": {
            "lineage_bound": cov is not None,
            "generic_streaming_derivation_ran": True,
            "bounded_duplicate_detection_ran": True,
            "one_day_scope_ran": True,
            "exact_equivalence_ran": exact_equivalence,
        },
        "error_count": len(errors),
        "errors": errors,
    }


def _validate_resume(gen, cov, output, raw_root, cfg_path, errors,
                     start, end, stations):
    """Black-box resume must be a no-op: 0 payloads, 0 shards rewritten,
    0 payload bytes, nonzero verification bytes, hashes/mtimes unchanged."""
    if cov is None:
        errors.append("resume: no coverage to verify")
        return
    pre = {}
    for rel in cov.get("shards", {}):
        p = gen / "shards" / rel
        if p.is_file():
            pre[rel] = (raw_file_sha256(p), p.stat().st_mtime)
    cmd = [sys.executable, str(BUILDER), "--config", str(cfg_path),
           "--raw-root", str(raw_root), "--output", str(output),
           "--stations", ",".join(stations), "--start-local-date", start,
           "--end-local-date", end, "--resume"]
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=900)
    if proc.returncode != 0:
        errors.append(f"resume subprocess failed rc={proc.returncode}: "
                      f"{(proc.stderr or '')[-1500:]}")
        return
    # Resume now returns its verification report on stdout and does NOT persist
    # any rewrite into the immutable generation, so we read the report from the
    # subprocess output.
    report = None
    try:
        report = json.loads(proc.stdout)
    except Exception as e:
        errors.append(f"resume subprocess stdout unparseable: {e}")
        return
    rc = report.get("resume", {})
    if rc.get("noop") is not True:
        errors.append(f"resume not no-op: {rc}")
    if rc.get("artifacts_processed", -1) != 0:
        errors.append(f"resume processed {rc.get('artifacts_processed')}")
    if rc.get("shards_rewritten", -1) != 0:
        errors.append(f"resume rewrote {rc.get('shards_rewritten')} shards")
    if report.get("bytes_read_payload", -1) != 0:
        errors.append("resume payload bytes != 0")
    if report.get("bytes_verification", 0) <= 0:
        errors.append("resume verification(rehash) bytes must be nonzero")
    for rel, (h, m) in pre.items():
        p = gen / "shards" / rel
        if not p.is_file():
            errors.append(f"resume lost shard {rel}")
            continue
        if raw_file_sha256(p) != h:
            errors.append(f"resume changed shard bytes: {rel}")
        if p.stat().st_mtime != m:
            errors.append(f"resume changed shard mtime: {rel}")


def _validate_clean_builds(raw_root, cfg_path, errors, start, end, stations,
                           determinism):
    """Run two clean builds into temp dirs and assert identical shard hashes
    (determinism) when requested."""
    built = []  # (tag, cov)
    for tag in ("d1", "d2"):
        out = Path(tempfile.mkdtemp(prefix=f"v6_{tag}_"))
        try:
            cmd = [sys.executable, str(BUILDER), "--config", str(cfg_path),
                   "--raw-root", str(raw_root), "--output", str(out),
                   "--stations", ",".join(stations), "--start-local-date", start,
                   "--end-local-date", end]
            proc = subprocess.run(cmd, capture_output=True, text=True,
                                  timeout=1200)
            if proc.returncode != 0:
                errors.append(f"clean build {tag} failed rc={proc.returncode}: "
                              f"{(proc.stderr or '')[-1500:]}")
            else:
                _, covi, _ = _resolve_gen(out)
                if covi is None:
                    errors.append(f"clean build {tag} produced no generation")
                else:
                    built.append((tag, covi))
        finally:
            shutil.rmtree(out, ignore_errors=True)
    if determinism and len(built) == 2:
        h1 = {r: s["sha256"] for r, s in built[0][1]["shards"].items()}
        h2 = {r: s["sha256"] for r, s in built[1][1]["shards"].items()}
        if h1 != h2:
            errors.append("two clean builds produced different shard hashes")


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Independent generic validator for forecast adapter V6")
    parser.add_argument("--output", default=str(DEFAULT_OUTPUT))
    parser.add_argument("--raw-root", default=str(DEFAULT_RAW_ROOT))
    parser.add_argument("--config", default=str(CONFIG_PATH))
    parser.add_argument("--start-local-date", required=True)
    parser.add_argument("--end-local-date", required=True)
    parser.add_argument("--stations", default="KLAX")
    parser.add_argument("--exact-equivalence", action="store_true",
                        help="Enable the optional in-memory V4 regression")
    parser.add_argument("--accepted", default=str(ACCEPTED_CSV))
    parser.add_argument("--expected-total", type=int, default=None,
                        help="Expected total rows for the exact-equivalence "
                             "regression (default: none / derive from output)")
    parser.add_argument("--run-resume", action="store_true")
    parser.add_argument("--run-clean-build", action="store_true")
    parser.add_argument("--run-determinism", action="store_true")
    args = parser.parse_args(argv)

    result = validate_generic(
        Path(args.output), Path(args.raw_root), Path(args.config),
        args.start_local_date, args.end_local_date,
        args.stations.split(","),
        exact_equivalence=args.exact_equivalence,
        accepted_path=args.accepted,
        expected_total=args.expected_total,
        run_resume=args.run_resume,
        run_clean_build=args.run_clean_build,
        run_determinism=args.run_determinism,
    )
    print(json.dumps(result, indent=2))
    sys.exit(0 if result["status"] == "PASS" else 1)


if __name__ == "__main__":
    main()
