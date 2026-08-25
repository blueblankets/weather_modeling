"""Build a fail-closed, exact retry plan from immutable V6 source ledgers.

The default command is offline. Optional live probes are deliberately bounded
to source indexes, HEAD metadata, or Zarr metadata and never collect forecasts.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import sys
import tempfile
import re
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CONFIG = ROOT / "configs/intraday_probability_forecast_source_remediation_v1.json"
UTC = timezone.utc


class RemediationError(ValueError):
    pass


def canonical(value):
    return (json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True) + "\n").encode("ascii")


def sha_bytes(data):
    return hashlib.sha256(data).hexdigest()


def sha_file(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def parse_utc(value):
    if not isinstance(value, str) or not value.endswith("Z"):
        raise RemediationError(f"malformed UTC timestamp: {value!r}")
    try:
        parsed = datetime.fromisoformat(value[:-1] + "+00:00")
    except ValueError as exc:
        raise RemediationError(f"malformed UTC timestamp: {value!r}") from exc
    if parsed.utcoffset() != timedelta(0) or any((parsed.minute, parsed.second, parsed.microsecond)):
        raise RemediationError(f"timestamp is not an exact UTC hour: {value!r}")
    return parsed.astimezone(UTC)


def iso_utc(value):
    return value.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def expected_cycles(spec):
    start, end = parse_utc(spec["start_utc"]), parse_utc(spec["end_utc"])
    step = timedelta(hours=int(spec["cadence_hours"]))
    if start > end or (start.hour % int(spec["cadence_hours"])):
        raise RemediationError("invalid independent cadence window")
    values = []
    cursor = start
    while cursor <= end:
        values.append(iso_utc(cursor))
        cursor += step
    if len(values) != int(spec["expected_cycles"]) or len(values) != len(set(values)):
        raise RemediationError("independent expected cadence/count mismatch")
    return values


def transfer_entries(config, evidence_root):
    lock_path = ROOT / config["evidence_lock_path"]
    lock = read_json(lock_path)
    if sha_bytes(canonical(lock)) != config["evidence_lock_canonical_sha256"]:
        raise RemediationError("committed evidence lock canonical hash mismatch")
    transfer = read_json(evidence_root / config["transfer_manifest_name"])
    claimed = transfer.get("manifest_sha256")
    body = dict(transfer)
    body.pop("manifest_sha256", None)
    # The transfer manifest is a capture receipt and may be regenerated from
    # the immutable GCS generations.  Object identity is anchored below by the
    # unchanged reviewed lock; requiring the historical receipt hash would
    # incorrectly make capture timestamps part of the source-data trust root.
    if claimed != sha_bytes(canonical(body)):
        raise RemediationError("transfer manifest canonical hash mismatch")
    entries = transfer.get("entries")
    locked = lock.get("objects")
    if not isinstance(entries, list) or not isinstance(locked, list):
        raise RemediationError("missing transfer or evidence-lock objects")
    expected_keys = {(family, role) for family in config["families"] for role in ("progress", "terminal")}
    by_key = {}
    lock_by_key = {}
    for entry in entries:
        key = (entry.get("family"), entry.get("role"))
        if key in by_key:
            raise RemediationError(f"duplicate transfer evidence object: {key}")
        by_key[key] = entry
    for entry in locked:
        key = (entry.get("family"), entry.get("role"))
        if key in lock_by_key:
            raise RemediationError(f"duplicate locked evidence object: {key}")
        lock_by_key[key] = entry
    if set(by_key) != expected_keys or set(lock_by_key) != expected_keys or len(entries) != 8:
        raise RemediationError("exact eight-object evidence bijection failed")
    for key in sorted(expected_keys):
        item, bound = by_key[key], lock_by_key[key]
        for field in ("family", "role", "object_uri", "generation", "size_bytes", "content_sha256", "metadata_sha256", "versioned_gs_uri", "gcs_update_time"):
            if item.get(field) != bound.get(field):
                raise RemediationError(f"evidence drift against committed lock: {key} {field}")
        content = evidence_root / item["relative_path"]
        metadata = evidence_root / item["metadata_relative_path"]
        if not content.is_file() or not metadata.is_file():
            raise RemediationError(f"missing evidence artifact: {key}")
        if content.stat().st_size != int(item["size_bytes"]) or sha_file(content) != item["content_sha256"]:
            raise RemediationError(f"content evidence hash/size mismatch: {key}")
        if sha_file(metadata) != item["metadata_sha256"]:
            raise RemediationError(f"metadata evidence hash mismatch: {key}")
        meta = read_json(metadata)
        if str(meta.get("generation")) != str(item["generation"]) or meta.get("storage_url") != item["versioned_gs_uri"]:
            raise RemediationError(f"metadata identity mismatch: {key}")
    return by_key, claimed


def classification(config, status):
    rules = config["retry_classification"]
    if status in rules["retry_candidate_statuses"]:
        return "retry_candidate"
    if status in rules["unresolved_pending_live_probe_statuses"]:
        return "unresolved_pending_live_probe"
    raise RemediationError(f"non-OK status is not classified: {status}")


def final_rows(config, evidence_root, entries):
    rows, family_stats = [], {}
    for family, spec in sorted(config["families"].items()):
        terminal = evidence_root / spec["terminal_relative_path"]
        evidence = entries[(family, "terminal")]
        finals, prior, attempts = {}, defaultdict(list), Counter()
        with terminal.open(encoding="utf-8") as handle:
            for line_number, line in enumerate(handle, 1):
                try:
                    record = json.loads(line)
                except json.JSONDecodeError as exc:
                    raise RemediationError(f"{family} malformed JSONL at line {line_number}") from exc
                cycle = record.get("model_cycle_utc")
                parsed = parse_utc(cycle)
                if parsed.hour % int(spec["cadence_hours"]):
                    raise RemediationError(f"{family} off-cadence cycle: {cycle}")
                status = record.get("status")
                if status not in spec["known_statuses"]:
                    raise RemediationError(f"{family} unknown status: {status!r}")
                for field in spec["required_lineage_fields"]:
                    if not record.get(field):
                        raise RemediationError(f"{family} missing lineage field {field} at {cycle}")
                attempts[cycle] += 1
                prior[cycle].append(status)
                finals[cycle] = (line_number, record)
        expected = set(expected_cycles(spec))
        in_scope = {cycle: value for cycle, value in finals.items() if cycle in expected}
        if set(in_scope) != expected:
            missing, extra = sorted(expected - set(in_scope)), sorted(set(in_scope) - expected)
            raise RemediationError(f"{family} final cycle reconciliation failed missing={missing[:3]} extra={extra[:3]}")
        if len(in_scope) != int(spec["expected_cycles"]):
            raise RemediationError(f"{family} duplicate expected-cycle identities")
        final_non_ok = 0
        for cycle, (line_number, record) in sorted(in_scope.items()):
            if record["status"] == "ok":
                continue
            final_non_ok += 1
            lineage = {field: record[field] for field in spec["required_lineage_fields"]}
            row = {
                "family": family,
                "cycle_utc": cycle,
                "final_status": record["status"],
                "final_row_line_number": line_number,
                "final_row_sha256": sha_bytes(canonical(record)),
                "attempt_count": attempts[cycle],
                "prior_statuses": prior[cycle],
                "missing_reason": record.get("missing_reason", ""),
                "lineage": lineage,
                "evidence_generation": str(evidence["generation"]),
                "evidence_content_sha256": evidence["content_sha256"],
                "retry_classification": classification(config, record["status"]),
            }
            rows.append(row)
        if final_non_ok != int(spec["expected_final_non_ok"]):
            raise RemediationError(f"{family} final non-OK count {final_non_ok} != locked expected {spec['expected_final_non_ok']}")
        family_stats[family] = {
            "raw_terminal_row_count": sum(attempts.values()),
            "final_expected_cycle_count": len(in_scope),
            "final_non_ok_count": final_non_ok,
            "final_status_counts": dict(sorted(Counter(record["status"] for _, record in in_scope.values()).items())),
            "out_of_shared_v6_scope_final_cycle_count": len(finals) - len(in_scope),
        }
    return rows, family_stats


def source_url(family, row):
    cycle = parse_utc(row["cycle_utc"])
    reason = row["missing_reason"]
    if family == "gefs_operational_v1":
        marker = reason.find("https://")
        candidate = reason[marker:] if marker >= 0 else ""
        if candidate.startswith("https://") and candidate.endswith(".idx"):
            return candidate, "GET", {"Range": "bytes=0-65535"}
        return None, None, None
    if family == "gfs_gdex_v1":
        # Probe the archive file-server object, never NCSS without its query.
        # The terminal reason is the only safe source for the selected lead.
        match = re.search(
            r"gfs\.0p25\.(\d{10})\.f(\d{3})\.grib2(?:\b|$)", reason
        )
        if match:
            cycle_token, lead = match.groups()
            cycle_path = f"{cycle_token[:4]}/{cycle_token[:8]}"
            filename = f"gfs.0p25.{cycle_token}.f{lead}.grib2"
            return (
                "https://thredds.rda.ucar.edu/thredds/fileServer/"
                f"files/g/d084001/{cycle_path}/{filename}",
                "HEAD",
                {},
            )
        return None, None, None
    root = f"https://hrrrzarr.s3.amazonaws.com/sfc/{cycle:%Y%m%d}/{cycle:%Y%m%d}_{cycle:%H}z_fcst.zarr/.zmetadata"
    return root, "GET", {"Range": "bytes=0-262143"}


def live_probes(config, rows, limit):
    if limit < 0 or limit > int(config["live_probe"]["maximum_probe_limit"]):
        raise RemediationError("probe limit exceeds bounded contract")
    selected = []
    for family in sorted(config["families"]):
        candidate = next((row for row in rows if row["family"] == family), None)
        if candidate:
            selected.append(candidate)
    selected = selected[:limit]
    result, total = [], 0
    for row in selected:
        url, method, headers = source_url(row["family"], row)
        requested = datetime.now(UTC)
        entry = {"family": row["family"], "cycle_utc": row["cycle_utc"], "requested_url": url, "method": method, "requested_at_utc": iso_utc(requested), "final_status": row["final_status"]}
        if not url:
            entry.update({"conclusion": "unresolved_pending_live_probe", "error": "no safe metadata URL derivable from final row", "bytes_read": 0, "response_status": None, "response_at_utc": iso_utc(datetime.now(UTC)), "identity_headers": {}})
            result.append(entry)
            continue
        request = Request(url, method=method, headers={**headers, "Accept-Encoding": "identity", "User-Agent": "kalshi-weather-research/source-remediation-v1"})
        try:
            with urlopen(request, timeout=30) as response:
                payload = response.read(int(config["live_probe"]["maximum_bytes_per_probe"]) + 1) if method == "GET" else b""
                if len(payload) > int(config["live_probe"]["maximum_bytes_per_probe"]):
                    raise RemediationError("probe response exceeds per-probe byte cap")
                status = getattr(response, "status", response.getcode())
                identities = {key: response.headers.get(key, "") for key in ("ETag", "Last-Modified", "Content-Length", "Accept-Ranges", "Content-Range")}
                conclusion = "metadata_endpoint_available" if int(status) in (200, 206) else "unresolved_pending_live_probe"
        except HTTPError as exc:
            payload, status = b"", exc.code
            identities = {key: exc.headers.get(key, "") for key in ("ETag", "Last-Modified", "Content-Length", "Accept-Ranges", "Content-Range")}
            conclusion = "unresolved_pending_live_probe"
        except (URLError, TimeoutError, OSError) as exc:
            payload, status, identities, conclusion = b"", None, {}, "unresolved_pending_live_probe"
            entry["error"] = f"{type(exc).__name__}:{exc}"
        total += len(payload)
        if total > int(config["live_probe"]["maximum_total_bytes"]):
            raise RemediationError("live probe total transfer cap exceeded")
        entry.update({"response_status": status, "response_at_utc": iso_utc(datetime.now(UTC)), "bytes_read": len(payload), "identity_headers": identities, "conclusion": conclusion})
        result.append(entry)
    return result


def write_json(path, value):
    Path(path).write_bytes(canonical(value))


def write_jsonl(path, rows):
    Path(path).write_bytes(b"".join(canonical(row) for row in rows))


def build(config_path, output_root=None, probe_limit=0, families=None):
    config = read_json(config_path)
    evidence_root = ROOT / config["evidence_root"]
    entries, transfer_hash = transfer_entries(config, evidence_root)
    rows, family_stats = final_rows(config, evidence_root, entries)
    if families:
        requested = set(families)
        if not requested <= set(config["families"]):
            raise RemediationError("unknown requested live-probe family")
        probe_rows = [row for row in rows if row["family"] in requested]
    else:
        probe_rows = rows
    target = Path(output_root) if output_root else ROOT / config["output_root"]
    target.parent.mkdir(parents=True, exist_ok=True)
    staging = Path(tempfile.mkdtemp(prefix="source-remediation-", dir=target.parent))
    try:
        write_jsonl(staging / "final_non_ok_cycles.jsonl", rows)
        by_family = defaultdict(list)
        for row in rows:
            by_family[row["family"]].append(row)
        for family, values in by_family.items():
            write_json(staging / f"retry_manifest_{family}.json", {"family": family, "job_count": len(values), "jobs": values, "resume_contract": "restore the immutable successful checkpoint, invalidate only these final non-OK cycles, and schedule only listed cycle UTCs"})
        summary_rows = []
        cycles = defaultdict(list)
        for row in rows:
            cycles[row["cycle_utc"]].append(row["family"])
        for cycle, cycle_families in sorted(cycles.items()):
            summary_rows.append({"cycle_utc": cycle, "required_families": sorted(cycle_families), "required_job_count": len(cycle_families), "hrrr_pair_preserved": set(cycle_families) >= {"hrrr_temp_v1", "hrrr_supp_v1"}})
        write_jsonl(staging / "cross_family_cycle_summary.jsonl", summary_rows)
        probe_results = live_probes(config, probe_rows, probe_limit) if probe_limit else []
        if probe_results:
            write_jsonl(staging / "live_probe_results.jsonl", probe_results)
        counts = Counter(row["family"] for row in rows)
        status_counts = {family: dict(sorted(Counter(row["final_status"] for row in rows if row["family"] == family).items())) for family in sorted(config["families"])}
        months = {family: dict(sorted(Counter(row["cycle_utc"][:7] for row in rows if row["family"] == family).items())) for family in sorted(config["families"])}
        package = {"package_id": config["package_id"], "execution": "NOT_EXECUTED", "family_retry_manifests": [f"retry_manifest_{family}.json" for family in sorted(config["families"])], "command_specification": "A future approved retry runner must restore the exact checkpoint lineage in each retry manifest and pass only its jobs[].cycle_utc values. It must not enumerate, overwrite, or recollect successful cycles.", "permanent_gap_cycles": []}
        write_json(staging / "targeted_retry_package_specification.json", package)
        summary = {"package_id": config["package_id"], "verdict": "retry_plan_engineering_GO; source_coverage_NO_GO_pending_targeted_retries_and_independent_post_retry_audit", "transfer_manifest_sha256": transfer_hash, "evidence_lock_canonical_sha256": config["evidence_lock_canonical_sha256"], "final_non_ok_counts": dict(sorted(counts.items())), "status_breakdown": status_counts, "year_month_distribution": months, "hrrr_shared_cycle_overlap": sum(1 for item in summary_rows if item["hrrr_pair_preserved"]), "family_stats": family_stats, "live_probe_count": len(probe_results), "live_probe_bytes": sum(item["bytes_read"] for item in probe_results), "permanent_gap_cycles": []}
        write_json(staging / "summary.json", summary)
        files = {path.name: sha_file(path) for path in sorted(staging.iterdir()) if path.is_file()}
        write_json(staging / "build_manifest.json", {"config_sha256": sha_file(config_path), "builder_sha256": sha_file(__file__), "files": files, "offline_deterministic": probe_limit == 0})
        if target.exists():
            shutil.rmtree(target)
        staging.replace(target)
    except Exception:
        shutil.rmtree(staging, ignore_errors=True)
        raise
    return read_json(target / "summary.json")


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", default=str(DEFAULT_CONFIG))
    parser.add_argument("--output-root")
    parser.add_argument("--probe-limit", type=int, default=0)
    parser.add_argument("--families", nargs="*")
    args = parser.parse_args(argv)
    try:
        summary = build(Path(args.config), args.output_root, args.probe_limit, args.families)
    except (RemediationError, OSError, json.JSONDecodeError) as exc:
        print(f"FAIL-CLOSED: {exc}", file=sys.stderr)
        return 1
    print(json.dumps({"status": "ok", "verdict": summary["verdict"], "final_non_ok_counts": summary["final_non_ok_counts"], "live_probe_bytes": summary["live_probe_bytes"]}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
