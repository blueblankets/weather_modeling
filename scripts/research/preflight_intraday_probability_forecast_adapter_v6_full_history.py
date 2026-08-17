"""Fail-closed metadata preflight for the V6 full-history launch package.

Inputs are the byte-true transfer manifest and local checkpoint ledgers
created by ``capture_v6_full_history_gcs_evidence.py``. Forecast payloads are
never opened here.
"""

import argparse
import hashlib
import json
import sys
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CONFIG = ROOT / "configs/intraday_probability_forecast_adapter_v6_full_history_launch.json"
UTC = timezone.utc


class PreflightError(ValueError):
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
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except Exception as exc:
        raise PreflightError(f"invalid JSON {path}: {exc}") from exc


def parse_utc(value):
    text = str(value)
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError as exc:
        raise PreflightError(f"invalid UTC timestamp: {value}") from exc
    if parsed.tzinfo is None or parsed.utcoffset() != timedelta(0):
        raise PreflightError(f"timestamp is not UTC: {value}")
    return parsed.astimezone(UTC)


def iso(value):
    return value.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def station_window(tz_name, start_date, end_date):
    tz = ZoneInfo(tz_name)
    start = datetime.fromisoformat(start_date).replace(tzinfo=tz).astimezone(UTC)
    end = (datetime.fromisoformat(end_date).replace(tzinfo=tz) + timedelta(days=1)).astimezone(UTC)
    return start, end


def all_station_interval(canonical_cfg, stations, family_cfgs):
    tzs = canonical_cfg.get("station_timezones", {})
    missing = set(stations) - set(tzs)
    if missing:
        raise PreflightError(f"unknown station timezone(s): {sorted(missing)}")
    starts = [parse_utc(src["history_start_utc"]) for src in family_cfgs.values()]
    ends = [parse_utc(src["history_end_utc"]) for src in family_cfgs.values()]
    raw_start, raw_end = max(starts), min(ends)
    candidate_start = raw_start.date()
    candidate_end = raw_end.date()
    while True:
        if all(station_window(tzs[station], candidate_start.isoformat(), candidate_start.isoformat())[0] >= raw_start for station in stations):
            break
        candidate_start += timedelta(days=1)
    while True:
        if all(station_window(tzs[station], candidate_end.isoformat(), candidate_end.isoformat())[1] <= raw_end + timedelta(seconds=1) for station in stations):
            break
        candidate_end -= timedelta(days=1)
    if candidate_start > candidate_end:
        raise PreflightError("no all-station local-date overlap across required sources")
    return candidate_start.isoformat(), candidate_end.isoformat(), iso(raw_start), iso(raw_end)


def expected_cycles(start, end, cadence_hours):
    anchor = datetime(1970, 1, 1, tzinfo=UTC)
    step = timedelta(hours=cadence_hours)
    current = anchor + ((start - anchor) // step) * step
    if current < start:
        current += step
    while current < end:
        yield iso(current)
        current += step


def expected_cycles_closed(start, end, cadence_hours):
    return list(expected_cycles(start, end + timedelta(hours=cadence_hours), cadence_hours))


def month_count(start_date, end_date):
    start = date.fromisoformat(start_date)
    end = date.fromisoformat(end_date)
    return (end.year - start.year) * 12 + end.month - start.month + 1


def expected_transfer_entries(config):
    expected = {}
    for family, spec in sorted(config["source_families"].items()):
        root = spec["checkpoint_root"].rstrip("/")
        expected[(family, "progress")] = f"{root}/{spec['progress_object']}"
        expected[(family, "terminal")] = f"{root}/{spec['terminal_object']}"
    return expected


def verify_transfer_manifest(config, evidence_dir):
    manifest_name = config["evidence_contract"]["transfer_manifest_name"]
    manifest_path = evidence_dir / manifest_name
    transfer = load_json(manifest_path)
    claimed = transfer.get("manifest_sha256")
    body = dict(transfer)
    body.pop("manifest_sha256", None)
    if claimed != sha256_bytes(canonical(body)):
        raise PreflightError("transfer manifest canonical hash mismatch")
    expected = expected_transfer_entries(config)
    entries = transfer.get("entries")
    if not isinstance(entries, list) or len(entries) != len(expected):
        raise PreflightError("transfer manifest must contain exactly the configured progress/terminal objects")
    seen = set()
    allowed_files = {manifest_name}
    by_key = {}
    for entry in entries:
        key = (entry.get("family"), entry.get("role"))
        if key in seen:
            raise PreflightError(f"duplicate transfer entry: {key}")
        seen.add(key)
        if key not in expected:
            raise PreflightError(f"unknown transfer entry: {key}")
        if entry.get("object_uri") != expected[key]:
            raise PreflightError(f"{key}: object URI drift")
        generation = str(entry.get("generation") or "")
        versioned = entry.get("versioned_gs_uri")
        if not generation or versioned != f"{expected[key]}#{generation}":
            raise PreflightError(f"{key}: missing immutable generation URI")
        rel = Path(entry.get("relative_path", ""))
        meta_rel = Path(entry.get("metadata_relative_path", ""))
        if rel.is_absolute() or meta_rel.is_absolute() or ".." in rel.parts or ".." in meta_rel.parts:
            raise PreflightError(f"{key}: unsafe evidence path")
        content_path = evidence_dir / rel
        metadata_path = evidence_dir / meta_rel
        if not content_path.is_file() or not metadata_path.is_file():
            raise PreflightError(f"{key}: missing captured evidence file or GCS metadata sidecar")
        if content_path.stat().st_size != int(entry.get("size_bytes", -1)):
            raise PreflightError(f"{key}: evidence file size mismatch")
        if sha256_file(content_path) != entry.get("content_sha256"):
            raise PreflightError(f"{key}: evidence file SHA drift")
        if sha256_file(metadata_path) != entry.get("metadata_sha256"):
            raise PreflightError(f"{key}: metadata sidecar SHA drift")
        metadata = load_json(metadata_path)
        if str(metadata.get("generation") or "") != generation:
            raise PreflightError(f"{key}: metadata sidecar generation drift")
        if metadata.get("storage_url") != versioned:
            raise PreflightError(f"{key}: metadata sidecar storage_url drift")
        if int(metadata.get("size", -1)) != int(entry.get("size_bytes", -1)):
            raise PreflightError(f"{key}: metadata sidecar size drift")
        allowed_files.add(str(rel).replace("\\", "/"))
        allowed_files.add(str(meta_rel).replace("\\", "/"))
        by_key[key] = {**entry, "absolute_path": str(content_path)}
    if seen != set(expected):
        raise PreflightError("transfer manifest omitted a required object")
    actual_files = {
        str(path.relative_to(evidence_dir)).replace("\\", "/")
        for path in evidence_dir.rglob("*")
        if path.is_file()
    }
    extras = sorted(actual_files - allowed_files)
    if extras:
        raise PreflightError(f"unknown extra evidence files: {extras[:5]}")
    return transfer, by_key


def progress_expected_count(progress):
    for key in ("expected_run_count", "expected_cycle_count", "expected_cycles"):
        if key in progress:
            return int(progress[key])
    raise PreflightError("progress summary missing expected cycle count")


def progress_terminal_count(progress):
    for key in ("terminal_run_count", "terminal_cycle_count", "ok_cycles"):
        if key in progress:
            return int(progress[key])
    counts = progress.get("terminal_status_counts")
    if isinstance(counts, dict):
        return sum(int(v) for v in counts.values())
    raise PreflightError("progress summary missing terminal cycle count")


def record_cycle(record):
    for key in ("model_cycle_utc", "cycle_utc", "run_cycle_utc", "run_utc", "forecast_cycle_utc"):
        if record.get(key):
            return iso(parse_utc(record[key]))
    return None


def artifact_identity(record):
    identity = {}
    for key in (
        "stored_object", "stored_object_uri", "stored_object_path",
        "artifact_path", "object_uri", "output_path", "run_record_sha256",
        "stored_object_sha256", "content_sha256",
    ):
        if record.get(key):
            identity[key] = record[key]
    return identity


def parse_terminal(path):
    last_by_cycle = {}
    status_counts = Counter()
    duplicate_lines = 0
    seen_line_hashes = set()
    malformed_rows = []
    with open(path, "rb") as handle:
        for line_no, raw in enumerate(handle, 1):
            stripped = raw.strip()
            if not stripped:
                continue
            line_hash = sha256_bytes(stripped)
            if line_hash in seen_line_hashes:
                duplicate_lines += 1
            seen_line_hashes.add(line_hash)
            try:
                record = json.loads(stripped.decode("utf-8"))
            except Exception as exc:
                malformed_rows.append({"line": line_no, "error": str(exc)})
                continue
            cycle = record_cycle(record)
            status = str(record.get("status") or "").strip()
            if not cycle or not status:
                malformed_rows.append({"line": line_no, "error": "missing cycle/status"})
                continue
            identity = artifact_identity(record)
            if status == "ok" and not identity:
                malformed_rows.append({"line": line_no, "error": "ok row lacks artifact identity"})
                continue
            status_counts[status] += 1
            last_by_cycle[cycle] = {
                "cycle_utc": cycle,
                "status": status,
                "line": line_no,
                "artifact_identity_sha256": sha256_bytes(canonical(identity)) if identity else None,
                "missing_reason": record.get("missing_reason") or record.get("error") or "",
            }
    if malformed_rows:
        raise PreflightError(f"terminal ledger contains malformed rows: {malformed_rows[:3]}")
    return {
        "row_count": sum(status_counts.values()),
        "status_counts": dict(sorted(status_counts.items())),
        "last_by_cycle": last_by_cycle,
        "unique_cycle_count": len(last_by_cycle),
        "duplicate_jsonl_rows": duplicate_lines,
    }


def reconcile_family(family, spec, transfer_entries, window_start, window_end):
    progress_entry = transfer_entries[(family, "progress")]
    terminal_entry = transfer_entries[(family, "terminal")]
    progress = load_json(progress_entry["absolute_path"])
    terminal = parse_terminal(terminal_entry["absolute_path"])
    declared_start = parse_utc(spec["history_start_utc"])
    declared_end = parse_utc(spec["history_end_utc"])
    observed_start = parse_utc(progress.get("history_start_utc", progress.get("requested_start_utc")))
    observed_end = parse_utc(progress.get("history_end_utc", progress.get("requested_end_utc")))
    if observed_start != declared_start or observed_end != declared_end:
        raise PreflightError(f"{family}: progress availability disagrees with launch config")
    expected_full = expected_cycles_closed(declared_start, declared_end, int(spec["cadence_hours"]))
    evidence_blockers = []
    if progress_expected_count(progress) != len(expected_full):
        evidence_blockers.append({
            "type": "stale_progress_expected_count",
            "count": 1,
            "detail": f"progress expected {progress_expected_count(progress)} != lattice {len(expected_full)}",
        })
    if terminal["duplicate_jsonl_rows"]:
        evidence_blockers.append({
            "type": "duplicate_terminal_jsonl_rows",
            "count": terminal["duplicate_jsonl_rows"],
            "detail": "terminal ledger contains duplicate JSONL rows; last-status derivation remains deterministic but launch is blocked",
        })
    if progress_terminal_count(progress) != terminal["row_count"]:
        evidence_blockers.append({
            "type": "stale_progress_terminal_count",
            "count": 1,
            "detail": f"progress terminal {progress_terminal_count(progress)} != terminal rows {terminal['row_count']}",
        })
    progress_counts = progress.get("terminal_status_counts")
    if isinstance(progress_counts, dict) and {
        str(k): int(v) for k, v in progress_counts.items()
    } != terminal["status_counts"]:
        evidence_blockers.append({
            "type": "stale_progress_status_counts",
            "count": 1,
            "detail": "progress terminal_status_counts disagree with terminal ledger",
        })
    progress_pending = {iso(parse_utc(x)) for x in progress.get("pending_cycles_utc", [])}
    progress_failed = {iso(parse_utc(x)) for x in progress.get("failed_cycles_utc", [])}
    if len(progress_pending) != len(progress.get("pending_cycles_utc", [])):
        raise PreflightError(f"{family}: duplicate pending cycle in progress summary")
    if len(progress_failed) != len(progress.get("failed_cycles_utc", [])):
        raise PreflightError(f"{family}: duplicate failed cycle in progress summary")
    missing_full = set(expected_full) - set(terminal["last_by_cycle"])
    if missing_full != progress_pending | progress_failed:
        evidence_blockers.append({
            "type": "stale_progress_missing_partition",
            "count": 1,
            "detail": "missing terminal cycles are not exactly partitioned by progress pending/failed lists",
            "terminal_missing_count": len(missing_full),
            "progress_missing_count": len(progress_pending | progress_failed),
        })
    expected_window = list(expected_cycles(window_start, window_end, int(spec["cadence_hours"])))
    expected_window_set = set(expected_window)
    last_in_window = {
        cycle: row for cycle, row in terminal["last_by_cycle"].items()
        if cycle in expected_window_set
    }
    pending_in_window = progress_pending & expected_window_set
    failed_in_window = progress_failed & expected_window_set
    allowed_gap_statuses = set(spec.get("allowed_terminal_gap_statuses", []))
    non_ok = {
        cycle: row for cycle, row in last_in_window.items()
        if row["status"] != "ok" and row["status"] not in allowed_gap_statuses
    }
    allowed_gaps = {
        cycle: row for cycle, row in last_in_window.items()
        if row["status"] in allowed_gap_statuses
    }
    unproved_missing = sorted((expected_window_set - set(last_in_window)) - set(allowed_gaps))
    blockers = list(evidence_blockers)
    if pending_in_window:
        blockers.append({
            "type": "pending_cycles",
            "count": len(pending_in_window),
            "sample": sorted(pending_in_window)[:10],
        })
    if failed_in_window:
        blockers.append({
            "type": "failed_cycles",
            "count": len(failed_in_window),
            "sample": sorted(failed_in_window)[:10],
        })
    if non_ok:
        by_status = Counter(row["status"] for row in non_ok.values())
        blockers.append({
            "type": "terminal_non_ok_statuses",
            "count": len(non_ok),
            "by_status": dict(sorted(by_status.items())),
            "sample": sorted(non_ok)[:10],
        })
    if unproved_missing:
        blockers.append({
            "type": "unproved_missing_cycles",
            "count": len(unproved_missing),
            "sample": unproved_missing[:10],
        })
    months = {}
    for cycle in expected_window:
        month = cycle[:7]
        months.setdefault(month, {"expected_cycles": 0, "ok_cycles": 0, "blocked_cycles": 0, "allowed_gap_cycles": 0})
        months[month]["expected_cycles"] += 1
        row = last_in_window.get(cycle)
        if row and row["status"] == "ok":
            months[month]["ok_cycles"] += 1
        elif row and row["status"] in allowed_gap_statuses:
            months[month]["allowed_gap_cycles"] += 1
        else:
            months[month]["blocked_cycles"] += 1
    return {
        "checkpoint_root": spec["checkpoint_root"],
        "cadence_hours": spec["cadence_hours"],
        "publication_delay_minutes": spec["publication_delay_minutes"],
        "availability": {"start_utc": iso(observed_start), "end_utc": iso(observed_end)},
        "progress_evidence": summarize_transfer_entry(progress_entry),
        "terminal_evidence": summarize_transfer_entry(terminal_entry),
        "full_source_expected_cycles": len(expected_full),
        "full_source_terminal_rows": terminal["row_count"],
        "full_source_unique_terminal_cycles": terminal["unique_cycle_count"],
        "full_source_duplicate_terminal_rows": terminal["duplicate_jsonl_rows"],
        "full_source_status_counts": terminal["status_counts"],
        "window_expected_cycles": len(expected_window),
        "window_ok_cycles": sum(1 for row in last_in_window.values() if row["status"] == "ok"),
        "window_allowed_gap_cycles": len(allowed_gaps),
        "window_blocked_cycle_count": sum(item["count"] for item in blockers),
        "blockers": blockers,
        "months": dict(sorted(months.items())),
        "status": "GO" if not blockers else "NO-GO",
    }


def summarize_transfer_entry(entry):
    return {
        "object_uri": entry["object_uri"],
        "versioned_gs_uri": entry["versioned_gs_uri"],
        "generation": entry["generation"],
        "size_bytes": entry["size_bytes"],
        "content_sha256": entry["content_sha256"],
        "metadata_sha256": entry["metadata_sha256"],
        "relative_path": entry["relative_path"],
        "metadata_relative_path": entry["metadata_relative_path"],
        "retrieved_at_utc": entry.get("retrieved_at_utc"),
    }


def build_manifest(config_path, evidence_dir):
    config = load_json(config_path)
    if config.get("execution_contract", {}).get("full_history_execution_authorized"):
        raise PreflightError("launch config must not authorize full-history execution")
    if config.get("execution_contract", {}).get("execution_authorization_artifact", {}).get("status") != "not_supplied":
        raise PreflightError("execution authorization artifact must remain absent in readiness-only mode")
    if config.get("iam_contract", {}).get("verified") is True:
        raise PreflightError("IAM verification cannot be claimed by this preparation-only task")
    if config.get("unsupported_families", {}).get("rap_grid130_v1") is None:
        raise PreflightError("RAP prohibition missing")
    transfer, transfer_entries = verify_transfer_manifest(config, Path(evidence_dir))
    canonical_path = ROOT / config["canonical_v6_config"]["path"]
    catalog_path = ROOT / config["station_catalog"]["path"]
    if sha256_file(canonical_path) != config["canonical_v6_config"]["expected_sha256"]:
        raise PreflightError("canonical V6 config hash drift")
    if sha256_file(catalog_path) != config["station_catalog"]["expected_sha256"]:
        raise PreflightError("station catalog hash drift")
    canonical_cfg = load_json(canonical_path)
    stations = [x.strip() for x in catalog_path.read_text(encoding="ascii").strip().split(",") if x.strip()]
    if stations != config["station_catalog"]["stations"] or len(stations) != len(set(stations)):
        raise PreflightError("station catalog identities do not exactly match launch config")
    for family, spec in config["source_families"].items():
        canonical_source = (canonical_cfg.get("source_roots") or {}).get(family)
        if not canonical_source:
            raise PreflightError(f"{family}: not present in canonical V6 config")
        if canonical_source.get("publication_delay_minutes") != spec.get("publication_delay_minutes"):
            raise PreflightError(f"{family}: publication-delay policy drift")
    requested_start, requested_end, raw_start, raw_end = all_station_interval(
        canonical_cfg, stations, config["source_families"])
    tzs = canonical_cfg["station_timezones"]
    starts = [station_window(tzs[s], requested_start, requested_end)[0] for s in stations]
    ends = [station_window(tzs[s], requested_start, requested_end)[1] for s in stations]
    window_start, window_end = min(starts), max(ends)
    sources = {
        name: reconcile_family(name, spec, transfer_entries, window_start, window_end)
        for name, spec in sorted(config["source_families"].items())
    }
    source_blockers = []
    for name, item in sources.items():
        for blocker in item["blockers"]:
            source_blockers.append({"family": name, **blocker})
    days = (datetime.fromisoformat(requested_end) - datetime.fromisoformat(requested_start)).days + 1
    canary = config["preflight_contract"]["estimated_from_canary"]
    scale = (len(stations) * days) / canary["canary_station_days"]
    estimates = {
        "method": "linear_from_audited_april_2025_canary",
        "station_days": len(stations) * days,
        "estimated_rows": round(canary["canary_rows"] * scale),
        "estimated_output_bytes": round(canary["canary_output_bytes"] * scale),
        "estimated_runtime_seconds_single_e2_standard_4": round(canary["canary_runtime_seconds"] * scale, 1),
        "estimated_peak_rss_kib": canary["canary_peak_rss_kib"],
        "estimated_peak_open_fds": canary["canary_peak_open_fds"],
        "estimated_shards": len(stations) * 4 * month_count(requested_start, requested_end),
    }
    package_blockers = []
    iam = config.get("iam_contract", {})
    if iam.get("service_account_required") and not iam.get("service_account_email"):
        package_blockers.append("dedicated least-privilege service account is not supplied")
    if not iam.get("verified"):
        package_blockers.append("least-privilege IAM has not been independently verified")
    auth = config.get("execution_contract", {}).get("execution_authorization_artifact", {})
    if auth.get("status") != "supplied_verified":
        package_blockers.append("separate pinned execution authorization artifact is not supplied")
    manifest = {
        "schema_version": 2,
        "package_id": config["package_id"],
        "verdicts": {
            "package_engineering": "GO",
            "source_data_readiness": "GO" if not source_blockers else "NO-GO",
            "iam_runtime_readiness": "GO" if not package_blockers[:2] else "NO-GO",
            "execution_authorization": "NO-GO",
        },
        "launch_readiness": "NO-GO",
        "execution_started": False,
        "payload_reads": 0,
        "config_sha256": sha256_file(config_path),
        "preflight_program_sha256": sha256_file(Path(__file__)),
        "canonical_v6_config_sha256": sha256_file(canonical_path),
        "station_catalog_sha256": sha256_file(catalog_path),
        "evidence_transfer_manifest_sha256": transfer["manifest_sha256"],
        "evidence_capture_program_sha256": transfer.get("capture_program_sha256"),
        "evidence_object_count": transfer["object_count"],
        "stations": stations,
        "station_count": len(stations),
        "availability": {
            "local_start_date": requested_start,
            "local_end_date": requested_end,
            "raw_overlap_start_utc": raw_start,
            "raw_overlap_end_utc": raw_end,
            "union_utc_start": iso(window_start),
            "union_utc_end": iso(window_end),
        },
        "source_families": sources,
        "estimates": estimates,
        "output_namespace": config["gcs"]["output_prefix"],
        "source_data_blockers": source_blockers,
        "iam_runtime_blockers": package_blockers[:2],
        "execution_authorization_blockers": package_blockers[2:],
        "unresolved_blockers": source_blockers + [{"type": "readiness_blocker", "reason": b} for b in package_blockers],
    }
    body = dict(manifest)
    manifest["manifest_sha256"] = sha256_bytes(canonical(body))
    return manifest


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", default=str(DEFAULT_CONFIG))
    parser.add_argument("--evidence-dir", required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args(argv)
    try:
        manifest = build_manifest(Path(args.config), Path(args.evidence_dir))
    except PreflightError as exc:
        print(f"FAIL-CLOSED: {exc}", file=sys.stderr)
        return 1
    Path(args.output).parent.mkdir(parents=True, exist_ok=True)
    Path(args.output).write_bytes(canonical(manifest))
    print(json.dumps({
        "launch_readiness": manifest["launch_readiness"],
        "source_data_readiness": manifest["verdicts"]["source_data_readiness"],
        "manifest_sha256": manifest["manifest_sha256"],
        "payload_reads": 0,
    }, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
