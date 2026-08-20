"""Independent stdlib-only validator for source-remediation V1 outputs."""

from __future__ import annotations

import argparse
import hashlib
import json
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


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


def read_jsonl(path):
    return [json.loads(line) for line in Path(path).read_text(encoding="utf-8").splitlines() if line]


def validate_input_evidence(config, errors):
    evidence_root = ROOT / config["evidence_root"]
    try:
        lock = read_json(ROOT / config["evidence_lock_path"])
        if sha_bytes(canonical(lock)) != config["evidence_lock_canonical_sha256"]:
            errors.append("committed evidence lock hash mismatch")
            return
        transfer = read_json(evidence_root / config["transfer_manifest_name"])
        body = dict(transfer)
        claimed = body.pop("manifest_sha256", None)
        if claimed != sha_bytes(canonical(body)) or lock.get("source_transfer_manifest_sha256") != claimed:
            errors.append("transfer manifest is not canonically bound to evidence lock")
            return
        expected = {(family, role) for family in config["families"] for role in ("progress", "terminal")}
        entries = {(item.get("family"), item.get("role")): item for item in transfer.get("entries", [])}
        locked = {(item.get("family"), item.get("role")): item for item in lock.get("objects", [])}
        if len(entries) != 8 or len(locked) != 8 or set(entries) != expected or set(locked) != expected:
            errors.append("input evidence is not an exact eight-object bijection")
            return
        fields = ("object_uri", "generation", "versioned_gs_uri", "size_bytes", "content_sha256", "metadata_sha256", "gcs_update_time")
        for key in expected:
            entry, bound = entries[key], locked[key]
            if any(entry.get(field) != bound.get(field) for field in fields):
                errors.append(f"input evidence drift: {key}")
                continue
            content = evidence_root / entry["relative_path"]
            metadata = evidence_root / entry["metadata_relative_path"]
            if not content.is_file() or not metadata.is_file() or content.stat().st_size != int(entry["size_bytes"]):
                errors.append(f"input evidence file missing/size drift: {key}")
                continue
            if sha_file(content) != entry["content_sha256"] or sha_file(metadata) != entry["metadata_sha256"]:
                errors.append(f"input evidence content/metadata hash drift: {key}")
                continue
            sidecar = read_json(metadata)
            if str(sidecar.get("generation")) != str(entry["generation"]) or sidecar.get("storage_url") != entry["versioned_gs_uri"]:
                errors.append(f"input evidence sidecar identity drift: {key}")
    except (OSError, ValueError, json.JSONDecodeError, KeyError) as exc:
        errors.append(f"input evidence unreadable: {exc}")


def validate(config_path, output_root):
    errors = []
    config, root = read_json(config_path), Path(output_root)
    validate_input_evidence(config, errors)
    required = ["final_non_ok_cycles.jsonl", "cross_family_cycle_summary.jsonl", "summary.json", "targeted_retry_package_specification.json", "build_manifest.json"]
    for name in required:
        if not (root / name).is_file():
            errors.append(f"missing output: {name}")
    if errors:
        return {"status": "FAIL", "errors": errors}
    manifest = read_json(root / "build_manifest.json")
    for name, digest in manifest.get("files", {}).items():
        if not (root / name).is_file() or sha_file(root / name) != digest:
            errors.append(f"build-manifest file hash mismatch: {name}")
    rows = read_jsonl(root / "final_non_ok_cycles.jsonl")
    transfer = read_json(ROOT / config["evidence_root"] / config["transfer_manifest_name"])
    terminal_bindings = {
        item.get("family"): item
        for item in transfer.get("entries", [])
        if item.get("role") == "terminal"
    }
    expected_counts = {family: int(spec["expected_final_non_ok"]) for family, spec in config["families"].items()}
    if Counter(row.get("family") for row in rows) != expected_counts:
        errors.append("final non-OK family counts disagree with locked config")
    keys = [(row.get("family"), row.get("cycle_utc")) for row in rows]
    if len(keys) != len(set(keys)):
        errors.append("duplicate family/cycle retry row")
    allowed = {"retry_candidate", "unresolved_pending_live_probe"}
    for row in rows:
        if row.get("retry_classification") not in allowed or not row.get("lineage") or not row.get("final_row_sha256"):
            errors.append("invalid retry row classification/lineage/hash")
            break
        terminal = terminal_bindings.get(row.get("family"))
        if not terminal or row.get("evidence_generation") != str(terminal.get("generation")) or row.get("evidence_content_sha256") != terminal.get("content_sha256"):
            errors.append("retry row is not bound to its terminal evidence object")
            break
    summaries = read_jsonl(root / "cross_family_cycle_summary.jsonl")
    cycle_map = defaultdict(set)
    for row in rows:
        cycle_map[row["cycle_utc"]].add(row["family"])
    if len(summaries) != len(cycle_map):
        errors.append("cross-family cycle summary cardinality mismatch")
    for item in summaries:
        families = set(item.get("required_families") or [])
        if families != cycle_map.get(item.get("cycle_utc"), set()) or item.get("required_job_count") != len(families):
            errors.append("cross-family cycle summary mismatch")
            break
        if {"hrrr_temp_v1", "hrrr_supp_v1"} <= families and not item.get("hrrr_pair_preserved"):
            errors.append("HRRR overlap not preserved as two jobs")
            break
    summary = read_json(root / "summary.json")
    if summary.get("final_non_ok_counts") != expected_counts or summary.get("permanent_gap_cycles") != []:
        errors.append("summary counts or permanent-gap policy invalid")
    if "source_coverage_NO_GO" not in str(summary.get("verdict")):
        errors.append("summary overclaims source coverage")
    probes = root / "live_probe_results.jsonl"
    if probes.is_file():
        items = read_jsonl(probes)
        if len(items) > int(config["live_probe"]["maximum_probe_limit"]) or sum(int(item.get("bytes_read", -1)) for item in items) > int(config["live_probe"]["maximum_total_bytes"]):
            errors.append("live-probe budget exceeded")
    return {"status": "PASS" if not errors else "FAIL", "errors": errors, "rows": len(rows)}


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", default=str(ROOT / "configs/intraday_probability_forecast_source_remediation_v1.json"))
    parser.add_argument("--output-root", default=str(ROOT / "reports/research/intraday_probability_forecast_adapter_v6/source_remediation_v1"))
    args = parser.parse_args(argv)
    try:
        result = validate(args.config, args.output_root)
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        result = {"status": "FAIL", "errors": [str(exc)]}
    print(json.dumps(result, sort_keys=True))
    return 0 if result["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
