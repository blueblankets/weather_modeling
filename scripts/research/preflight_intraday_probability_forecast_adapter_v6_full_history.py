"""Metadata-only, fail-closed V6 full-history launch preflight.

The program deliberately never opens a forecast payload.  It consumes small
checkpoint progress/terminal summaries captured from immutable GCS roots and
produces a deterministic manifest for a later, separately authorized runner.
"""

import argparse
import hashlib
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[2]
UTC = timezone.utc


class PreflightError(ValueError):
    pass


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(65536), b""):
            h.update(block)
    return h.hexdigest()


def canonical(value):
    return (json.dumps(value, sort_keys=True, separators=(",", ":"),
                       ensure_ascii=True) + "\n").encode("ascii")


def load_json(path):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except Exception as exc:
        raise PreflightError(f"invalid JSON {path}: {exc}") from exc


def parse_utc(text):
    text = str(text)
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    value = datetime.fromisoformat(text)
    if value.tzinfo is None or value.utcoffset() != timedelta(0):
        raise PreflightError(f"timestamp is not UTC: {text}")
    return value


def iso(value):
    return value.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def station_window(timezone_name, start_date, end_date):
    tz = ZoneInfo(timezone_name)
    start = datetime.fromisoformat(start_date).replace(tzinfo=tz).astimezone(UTC)
    end = (datetime.fromisoformat(end_date).replace(tzinfo=tz) + timedelta(days=1)).astimezone(UTC)
    return start, end


def all_station_interval(canonical_cfg, stations, family_cfgs):
    tzs = canonical_cfg.get("station_timezones", {})
    if set(stations) - set(tzs):
        raise PreflightError("unknown station timezone in requested catalog")
    starts = [parse_utc(src["history_start_utc"]) for src in family_cfgs.values()]
    ends = [parse_utc(src["history_end_utc"]) for src in family_cfgs.values()]
    raw_start, raw_end = max(starts), min(ends)
    # A local date is eligible only if its entire per-station UTC day lies
    # inside the simultaneous source availability window.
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
    """Count epoch-lattice cycles in a half-open UTC interval."""
    epoch = datetime(1970, 1, 1, tzinfo=UTC)
    step = timedelta(hours=cadence_hours)
    current = epoch + ((start - epoch) // step) * step
    if current < start:
        current += step
    result = []
    while current < end:
        result.append(iso(current))
        current += step
    return result


def source_manifest(family, spec, evidence_dir, window_start, window_end):
    root = spec["checkpoint_root"]
    if not root.startswith("gs://") or "/checkpoints/" not in root or ".." in root:
        raise PreflightError(f"{family}: source root is not immutable GCS checkpoint URI")
    if "rap" in root.lower() or family.startswith("rap"):
        raise PreflightError("RAP is unsupported and must not be included")
    progress_path = evidence_dir / f"{family}.progress.json"
    if not progress_path.is_file():
        raise PreflightError(f"{family}: missing metadata evidence {progress_path.name}")
    progress = load_json(progress_path)
    observed_start = parse_utc(progress.get("history_start_utc", progress.get("requested_start_utc")))
    observed_end = parse_utc(progress.get("history_end_utc", progress.get("requested_end_utc")))
    declared_start = parse_utc(spec["history_start_utc"])
    declared_end = parse_utc(spec["history_end_utc"])
    if observed_start != declared_start or observed_end != declared_end:
        raise PreflightError(f"{family}: checkpoint availability disagrees with pinned launch config")
    expected = expected_cycles(window_start, window_end, int(spec["cadence_hours"]))
    pending = [str(x) for x in progress.get("pending_cycles_utc", [])]
    failed = [str(x) for x in progress.get("failed_cycles_utc", [])]
    if len(pending) != len(set(pending)) or len(failed) != len(set(failed)):
        raise PreflightError(f"{family}: duplicate cycle in checkpoint evidence")
    known_gaps = set(pending) | set(failed)
    expected_set = set(expected)
    outside = known_gaps - expected_set
    in_window = sorted(known_gaps & expected_set)
    # Existing legacy progress formats report source_not_listed only in status
    # counts. That is evidence of incompleteness, not acceptable proof of a
    # safe omission; the preflight therefore reports it as a blocker.
    counts = progress.get("terminal_status_counts", {})
    status_missing = sum(int(v) for key, v in counts.items() if key != "ok")
    declared_expected = progress.get("expected_run_count", progress.get("expected_cycle_count", progress.get("expected_cycles")))
    declared_ok = progress.get("terminal_run_count", progress.get("terminal_cycle_count", progress.get("ok_cycles", 0)))
    if declared_expected is None or declared_ok is None:
        raise PreflightError(f"{family}: missing expected/terminal count in checkpoint evidence")
    declared_missing = int(declared_expected) - int(declared_ok)
    listed_missing = len(known_gaps)
    if declared_missing < 0 or declared_missing != listed_missing:
        raise PreflightError(
            f"{family}: checkpoint count difference ({declared_missing}) is not "
            f"exactly partitioned by pending/failed cycle evidence ({listed_missing})")
    unresolved = len(in_window) + status_missing
    months = {}
    for cycle in expected:
        month = cycle[:7]
        months.setdefault(month, {"expected_cycles": 0, "evidence_backed_gap_cycles": 0})["expected_cycles"] += 1
    for cycle in in_window:
        months[cycle[:7]]["evidence_backed_gap_cycles"] += 1
    return {
        "checkpoint_root": root,
        "progress_evidence": {
            "path": progress_path.name,
            "object_uri": root.rstrip("/") + "/" + spec["progress_object"],
            "sha256": sha256_file(progress_path),
        },
        "availability": {"start_utc": iso(observed_start), "end_utc": iso(observed_end)},
        "cadence_hours": spec["cadence_hours"],
        "publication_delay_minutes": spec["publication_delay_minutes"],
        "expected_cycles": len(expected),
        "checkpoint_declared_expected_cycles": declared_expected,
        "checkpoint_terminal_or_ok_cycles": declared_ok,
        "evidence_backed_gap_cycles": len(in_window),
        "legacy_non_ok_terminal_rows": status_missing,
        "outside_window_evidence_cycles": len(outside),
        "months": dict(sorted(months.items())),
        "unresolved": unresolved > 0,
        "unresolved_reason": "checkpoint contains pending/failed or non-ok terminal cycles" if unresolved else None,
    }


def build_manifest(config_path, evidence_dir):
    config = load_json(config_path)
    if config.get("execution_contract", {}).get("full_history_execution_authorized"):
        raise PreflightError("launch config must not authorize full-history execution")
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
    requested_start, requested_end, raw_start, raw_end = all_station_interval(canonical_cfg, stations, config["source_families"])
    tzs = canonical_cfg["station_timezones"]
    starts = [station_window(tzs[s], requested_start, requested_end)[0] for s in stations]
    ends = [station_window(tzs[s], requested_start, requested_end)[1] for s in stations]
    window_start, window_end = min(starts), max(ends)
    sources = {name: source_manifest(name, spec, evidence_dir, window_start, window_end)
               for name, spec in sorted(config["source_families"].items())}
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
        "estimated_shards": len(stations) * 4 * ((datetime.fromisoformat(requested_end).year - datetime.fromisoformat(requested_start).year) * 12 + datetime.fromisoformat(requested_end).month - datetime.fromisoformat(requested_start).month + 1),
    }
    blockers = [f"{name}: {item['unresolved_reason']} ({item['evidence_backed_gap_cycles']} listed gaps, {item['legacy_non_ok_terminal_rows']} non-ok terminal rows)" for name, item in sources.items() if item["unresolved"]]
    manifest = {
        "schema_version": 1,
        "package_id": config["package_id"],
        "launch_readiness": "GO" if not blockers else "NO-GO",
        "execution_started": False,
        "payload_reads": 0,
        "config_sha256": sha256_file(config_path),
        "preflight_program_sha256": sha256_file(Path(__file__)),
        "canonical_v6_config_sha256": sha256_file(canonical_path),
        "station_catalog_sha256": sha256_file(catalog_path),
        "stations": stations,
        "station_count": len(stations),
        "availability": {"local_start_date": requested_start, "local_end_date": requested_end, "raw_overlap_start_utc": raw_start, "raw_overlap_end_utc": raw_end, "union_utc_start": iso(window_start), "union_utc_end": iso(window_end)},
        "source_families": sources,
        "estimates": estimates,
        "output_namespace": config["gcs"]["output_prefix"],
        "unresolved_blockers": blockers,
    }
    manifest["manifest_sha256"] = hashlib.sha256(canonical(manifest)).hexdigest()
    return manifest


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", default=str(ROOT / "configs/intraday_probability_forecast_adapter_v6_full_history_launch.json"))
    parser.add_argument("--evidence-dir", required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args(argv)
    try:
        manifest = build_manifest(Path(args.config), Path(args.evidence_dir))
    except PreflightError as exc:
        print(f"FAIL-CLOSED: {exc}", file=sys.stderr)
        return 1
    Path(args.output).write_bytes(canonical(manifest))
    print(json.dumps({"launch_readiness": manifest["launch_readiness"], "manifest_sha256": manifest["manifest_sha256"], "payload_reads": 0}, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
