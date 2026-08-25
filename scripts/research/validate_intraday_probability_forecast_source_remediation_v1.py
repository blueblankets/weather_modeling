"""Independent, stdlib-only validator for source-remediation V1."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BUILDER_PATH = ROOT / "scripts/research/build_intraday_probability_forecast_source_remediation_v1.py"
UTC = timezone.utc

# Committed trust roots. These are deliberately not read from the mutable config.
TRUSTED_CONFIG_SHA256 = "05dea6ebe4ab54f836819e72023d9d12e0893eb1fe40b3f6f6f6acfe262f2d68"
TRUSTED_EVIDENCE_LOCK_SHA256 = "fe76358a24cbf58f24910613431872d02cbb6f8630f8df19e98dddaa02fec06e"
TRUSTED_TRANSFER_SHA256 = "47d9e1b889a2c88f382c724a5cd8ffe15fb8e50c622eecead2bf7739721d5525"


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


def iter_jsonl(path):
    with Path(path).open(encoding="utf-8") as handle:
        for line_number, line in enumerate(handle, 1):
            if not line.strip():
                raise ValueError(f"blank JSONL line at {line_number}: {path}")
            try:
                yield line_number, json.loads(line)
            except json.JSONDecodeError as exc:
                raise ValueError(f"malformed JSONL at {path}:{line_number}") from exc


def read_jsonl(path):
    return [row for _, row in iter_jsonl(path)]


def parse_utc(value):
    if not isinstance(value, str) or not value.endswith("Z"):
        raise ValueError(f"malformed UTC timestamp: {value!r}")
    parsed = datetime.fromisoformat(value[:-1] + "+00:00")
    if parsed.utcoffset() != timedelta(0) or any((parsed.minute, parsed.second, parsed.microsecond)):
        raise ValueError(f"timestamp is not an exact UTC hour: {value!r}")
    return parsed.astimezone(UTC)


def iso_utc(value):
    return value.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def expected_cycles(spec):
    start, end = parse_utc(spec["start_utc"]), parse_utc(spec["end_utc"])
    cadence = int(spec["cadence_hours"])
    if cadence <= 0 or start > end or start.hour % cadence:
        raise ValueError("invalid independent cadence window")
    values = []
    cursor = start
    while cursor <= end:
        values.append(iso_utc(cursor))
        cursor += timedelta(hours=cadence)
    if len(values) != int(spec["expected_cycles"]) or len(values) != len(set(values)):
        raise ValueError("independent expected cadence/count mismatch")
    return values


def validate_evidence(config, errors):
    evidence_root = ROOT / config["evidence_root"]
    if sha_file(ROOT / "configs/intraday_probability_forecast_source_remediation_v1.json") != TRUSTED_CONFIG_SHA256:
        errors.append("evidence lock/config trust root mismatch")
    if config.get("evidence_lock_canonical_sha256") != TRUSTED_EVIDENCE_LOCK_SHA256:
        errors.append("evidence lock hash is not the committed trust root")
    try:
        lock = read_json(ROOT / config["evidence_lock_path"])
        if sha_bytes(canonical(lock)) != TRUSTED_EVIDENCE_LOCK_SHA256:
            errors.append("evidence lock canonical hash mismatch")
        transfer = read_json(evidence_root / config["transfer_manifest_name"])
        transfer_body = dict(transfer)
        claimed_transfer = transfer_body.pop("manifest_sha256", None)
        if claimed_transfer != TRUSTED_TRANSFER_SHA256 or sha_bytes(canonical(transfer_body)) != claimed_transfer:
            errors.append("transfer manifest is not the committed trust root")
        # The reviewed lock pins the immutable object identities below.  Its
        # historical source receipt remains provenance, not a requirement that
        # volatile capture timestamps be reproduced byte-for-byte.
        expected_keys = {(family, role) for family in config["families"] for role in ("progress", "terminal")}
        transfer_entries = {(item.get("family"), item.get("role")): item for item in transfer.get("entries", [])}
        lock_entries = {(item.get("family"), item.get("role")): item for item in lock.get("objects", [])}
        if len(transfer.get("entries", [])) != 8 or len(lock.get("objects", [])) != 8 or set(transfer_entries) != expected_keys or set(lock_entries) != expected_keys:
            errors.append("input evidence is not an exact eight-object bijection")
        fields = ("family", "role", "object_uri", "generation", "versioned_gs_uri", "size_bytes", "content_sha256", "metadata_sha256", "gcs_update_time")
        for key in sorted(expected_keys):
            if key not in transfer_entries or key not in lock_entries:
                continue
            item, bound = transfer_entries[key], lock_entries[key]
            if any(item.get(field) != bound.get(field) for field in fields):
                errors.append(f"input evidence drift: {key}")
                continue
            content = evidence_root / item["relative_path"]
            metadata = evidence_root / item["metadata_relative_path"]
            if not content.is_file() or not metadata.is_file() or content.stat().st_size != int(item["size_bytes"]):
                errors.append(f"input evidence file missing/size drift: {key}")
                continue
            if sha_file(content) != item["content_sha256"] or sha_file(metadata) != item["metadata_sha256"]:
                errors.append(f"input evidence content/metadata hash drift: {key}")
                continue
            sidecar = read_json(metadata)
            if str(sidecar.get("generation")) != str(item["generation"]) or sidecar.get("storage_url") != item["versioned_gs_uri"]:
                errors.append(f"input evidence sidecar identity drift: {key}")
        return evidence_root, transfer_entries
    except (OSError, ValueError, KeyError, TypeError, json.JSONDecodeError) as exc:
        errors.append(f"input evidence unreadable: {exc}")
        return evidence_root, {}


def reconstruct(config, evidence_root, entries, errors):
    expected_rows = []
    family_stats = {}
    for family, spec in sorted(config["families"].items()):
        finals, prior, attempts = {}, defaultdict(list), Counter()
        terminal = evidence_root / spec["terminal_relative_path"]
        try:
            for line_number, record in iter_jsonl(terminal):
                cycle = record.get("model_cycle_utc")
                parsed = parse_utc(cycle)
                cadence = int(spec["cadence_hours"])
                if parsed.hour % cadence:
                    raise ValueError(f"{family} off-cadence cycle: {cycle}")
                status = record.get("status")
                if status not in spec["known_statuses"]:
                    raise ValueError(f"{family} unknown status: {status!r}")
                for field in spec["required_lineage_fields"]:
                    if not record.get(field):
                        raise ValueError(f"{family} missing lineage field {field} at {cycle}")
                attempts[cycle] += 1
                prior[cycle].append(status)
                finals[cycle] = (line_number, record)
        except (OSError, ValueError, TypeError, KeyError) as exc:
            errors.append(str(exc))
            continue
        expected = expected_cycles(spec)
        expected_set = set(expected)
        if set(finals) & expected_set != expected_set:
            missing = sorted(expected_set - set(finals))
            errors.append(f"{family} missing or substituted expected cycles: {missing[:3]}")
        status_counts = Counter(finals[cycle][1]["status"] for cycle in expected if cycle in finals)
        non_ok = []
        for cycle in expected:
            if cycle not in finals:
                continue
            line_number, record = finals[cycle]
            if record["status"] == "ok":
                continue
            if record["status"] in config["retry_classification"]["retry_candidate_statuses"]:
                classification = "retry_candidate"
            elif record["status"] in config["retry_classification"]["unresolved_pending_live_probe_statuses"]:
                classification = "unresolved_pending_live_probe"
            else:
                errors.append(f"{family} non-OK status has no classification: {record['status']}")
                continue
            terminal_entry = entries.get((family, "terminal"), {})
            non_ok.append({
                "attempt_count": attempts[cycle],
                "cycle_utc": cycle,
                "evidence_content_sha256": terminal_entry.get("content_sha256"),
                "evidence_generation": str(terminal_entry.get("generation")),
                "family": family,
                "final_row_line_number": line_number,
                "final_row_sha256": sha_bytes(canonical(record)),
                "final_status": record["status"],
                "lineage": {field: record[field] for field in spec["required_lineage_fields"]},
                "missing_reason": record.get("missing_reason", ""),
                "prior_statuses": prior[cycle],
                "retry_classification": classification,
            })
        if len(non_ok) != int(spec["expected_final_non_ok"]):
            errors.append(f"{family} final non-OK count {len(non_ok)} != {spec['expected_final_non_ok']}")
        expected_rows.extend(non_ok)
        family_stats[family] = {
            "raw_terminal_row_count": sum(attempts.values()),
            "final_expected_cycle_count": len(expected),
            "final_non_ok_count": len(non_ok),
            "final_status_counts": dict(sorted(status_counts.items())),
            "out_of_shared_v6_scope_final_cycle_count": len(finals) - len(expected),
        }
    return expected_rows, family_stats


def expected_cycle_summary(rows):
    cycles = defaultdict(list)
    for row in rows:
        cycles[row["cycle_utc"]].append(row["family"])
    return [{
        "cycle_utc": cycle,
        "hrrr_pair_preserved": {"hrrr_temp_v1", "hrrr_supp_v1"} <= set(families),
        "required_families": sorted(families),
        "required_job_count": len(families),
    } for cycle, families in sorted(cycles.items())]


def expected_retry_manifest(family, rows):
    return {
        "family": family,
        "job_count": len(rows),
        "jobs": rows,
        "resume_contract": "restore the immutable successful checkpoint, invalidate only these final non-OK cycles, and schedule only listed cycle UTCs",
    }


def expected_package(config):
    families = sorted(config["families"])
    return {
        "package_id": config["package_id"],
        "execution": "NOT_EXECUTED",
        "family_retry_manifests": [f"retry_manifest_{family}.json" for family in families],
        "command_specification": "A future approved retry runner must restore the exact checkpoint lineage in each retry manifest and pass only its jobs[].cycle_utc values. It must not enumerate, overwrite, or recollect successful cycles.",
        "permanent_gap_cycles": [],
    }


def validate_probe_rows(config, root, errors):
    path = root / "live_probe_results.jsonl"
    if not path.is_file():
        return []
    rows = read_jsonl(path)
    if len(rows) > int(config["live_probe"]["maximum_probe_limit"]):
        errors.append("live-probe count exceeds budget")
    total = 0
    for row in rows:
        if row.get("method") not in config["live_probe"]["allowed_methods"]:
            errors.append("live-probe method is not allowed")
        amount = int(row.get("bytes_read", -1))
        if amount < 0 or amount > int(config["live_probe"]["maximum_bytes_per_probe"]):
            errors.append("live-probe per-request byte budget invalid")
        total += amount
        if row.get("family") == "gfs_gdex_v1" and row.get("requested_url"):
            url = row["requested_url"]
            if "/ncss/" in url or not re.search(r"/fileServer/files/g/d084001/\d{4}/\d{8}/gfs\.0p25\.\d{10}\.f\d{3}\.grib2$", url):
                errors.append("GFS live probe is not a safe file-server identity URL")
    if total > int(config["live_probe"]["maximum_total_bytes"]):
        errors.append("live-probe total byte budget exceeded")
    return rows


def validate(config_path, output_root):
    errors = []
    config_path = Path(config_path)
    root = Path(output_root)
    if sha_file(config_path) != TRUSTED_CONFIG_SHA256:
        errors.append("evidence lock/config trust root mismatch")
    config = read_json(config_path)
    evidence_root, entries = validate_evidence(config, errors)
    required = ["final_non_ok_cycles.jsonl", "cross_family_cycle_summary.jsonl", "summary.json", "targeted_retry_package_specification.json", "build_manifest.json"]
    for name in required:
        if not (root / name).is_file():
            errors.append(f"missing output: {name}")
    if errors:
        return {"status": "FAIL", "errors": sorted(set(errors))}
    try:
        expected_rows, family_stats = reconstruct(config, evidence_root, entries, errors)
        actual_rows = read_jsonl(root / "final_non_ok_cycles.jsonl")
        if actual_rows != expected_rows:
            errors.append("final_non_ok_cycles.jsonl differs from independent terminal-ledger reconstruction")
        by_family = defaultdict(list)
        for row in expected_rows:
            by_family[row["family"]].append(row)
        if read_jsonl(root / "cross_family_cycle_summary.jsonl") != expected_cycle_summary(expected_rows):
            errors.append("cross-family cycle summary differs from independent reconstruction")
        for family in sorted(config["families"]):
            path = root / f"retry_manifest_{family}.json"
            if not path.is_file() or read_json(path) != expected_retry_manifest(family, by_family[family]):
                errors.append(f"retry manifest differs from independent reconstruction: {family}")
        if read_json(root / "targeted_retry_package_specification.json") != expected_package(config):
            errors.append("targeted retry package specification differs from independent reconstruction")
        live_rows = validate_probe_rows(config, root, errors)
        counts = dict(sorted(Counter(row["family"] for row in expected_rows).items()))
        status_breakdown = {family: dict(sorted(Counter(row["final_status"] for row in expected_rows if row["family"] == family).items())) for family in sorted(config["families"])}
        months = {family: dict(sorted(Counter(row["cycle_utc"][:7] for row in expected_rows if row["family"] == family).items())) for family in sorted(config["families"])}
        cycles = defaultdict(set)
        for row in expected_rows:
            cycles[row["cycle_utc"]].add(row["family"])
        expected_summary = {
            "package_id": config["package_id"],
            "verdict": "retry_plan_engineering_GO; source_coverage_NO_GO_pending_targeted_retries_and_independent_post_retry_audit",
            "transfer_manifest_sha256": TRUSTED_TRANSFER_SHA256,
            "evidence_lock_canonical_sha256": TRUSTED_EVIDENCE_LOCK_SHA256,
            "final_non_ok_counts": counts,
            "status_breakdown": status_breakdown,
            "year_month_distribution": months,
            "hrrr_shared_cycle_overlap": sum(1 for families in cycles.values() if {"hrrr_temp_v1", "hrrr_supp_v1"} <= families),
            "family_stats": family_stats,
            "live_probe_count": len(live_rows),
            "live_probe_bytes": sum(int(row.get("bytes_read", -1)) for row in live_rows),
            "permanent_gap_cycles": [],
        }
        if read_json(root / "summary.json") != expected_summary:
            errors.append("summary.json differs from independent reconstruction")
        manifest = read_json(root / "build_manifest.json")
        # REPORT.md is the human audit record colocated with the generated
        # artifacts; it is intentionally outside the machine manifest.
        actual_files = {
            path.name
            for path in root.iterdir()
            if path.is_file() and path.name not in {"build_manifest.json", "REPORT.md"}
        }
        manifest_files = set(manifest.get("files", {}))
        if actual_files != manifest_files:
            errors.append("build manifest file set mismatch")
        allowed = {"cross_family_cycle_summary.jsonl", "final_non_ok_cycles.jsonl", "summary.json", "targeted_retry_package_specification.json", "live_probe_results.jsonl"} | {f"retry_manifest_{family}.json" for family in config["families"]}
        for name in sorted(manifest_files):
            if name not in allowed:
                errors.append(f"unexpected build-manifest file: {name}")
            elif sha_file(root / name) != manifest["files"].get(name):
                errors.append(f"build-manifest file hash mismatch: {name}")
        if manifest.get("config_sha256") != TRUSTED_CONFIG_SHA256 or manifest.get("builder_sha256") != sha_file(BUILDER_PATH):
            errors.append("build manifest lineage hashes mismatch")
        if manifest.get("offline_deterministic") != ("live_probe_results.jsonl" not in actual_files):
            errors.append("build manifest offline/live semantics mismatch")
    except (OSError, ValueError, TypeError, KeyError, json.JSONDecodeError) as exc:
        errors.append(f"independent validation exception: {exc}")
    return {"status": "PASS" if not errors else "FAIL", "errors": sorted(set(errors)), "rows": len(expected_rows) if 'expected_rows' in locals() else 0}


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", default=str(ROOT / "configs/intraday_probability_forecast_source_remediation_v1.json"))
    parser.add_argument("--output-root", default=str(ROOT / "reports/research/intraday_probability_forecast_adapter_v6/source_remediation_v1"))
    args = parser.parse_args(argv)
    try:
        result = validate(args.config, args.output_root)
    except (OSError, ValueError, TypeError, KeyError, json.JSONDecodeError) as exc:
        result = {"status": "FAIL", "errors": [str(exc)]}
    print(json.dumps(result, sort_keys=True))
    return 0 if result["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
