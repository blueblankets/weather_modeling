"""Fail-closed metadata preflight for the V6 full-history launch package.

Inputs are the byte-true transfer manifest and local checkpoint ledgers
created by ``capture_v6_full_history_gcs_evidence.py``. Forecast payloads are
never opened here.
"""

import argparse
import hashlib
import json
import os
import sys
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CONFIG = ROOT / "configs/intraday_probability_forecast_adapter_v6_full_history_launch.json"
UTC = timezone.utc

# This is deliberately a source-code trust root.  A transfer manifest can
# describe its own edits; it cannot make a reviewed GCS generation acceptable.
REVIEWED_EVIDENCE_LOCK_SHA256 = "fe76358a24cbf58f24910613431872d02cbb6f8630f8df19e98dddaa02fec06e"
REVIEWED_RECOVERY_OVERLAY_LOCK_SHA256 = "a35eeb517bb09eed19916894b281e7159423592c5bb2e29ff4956d58734fb3e7"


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


def reviewed_lock(config):
    """Return the reviewed lock; fixture substitution is pytest-only."""
    fixture = os.environ.get("V6_TEST_EVIDENCE_LOCK")
    if fixture:
        if not os.environ.get("PYTEST_CURRENT_TEST"):
            raise PreflightError("test evidence lock override is unavailable outside pytest")
        path = Path(fixture)
        value = load_json(path)
        return path, value, sha256_bytes(canonical(value))
    path = ROOT / config["evidence_contract"]["reviewed_lock_path"]
    return path, load_json(path), REVIEWED_EVIDENCE_LOCK_SHA256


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
    contract = config["evidence_contract"]
    lock_path, lock, expected_lock_sha = reviewed_lock(config)
    if sha256_bytes(canonical(lock)) != expected_lock_sha:
        raise PreflightError("reviewed evidence lock hash drift")
    if expected_lock_sha == REVIEWED_EVIDENCE_LOCK_SHA256 and (sha256_file(lock_path) != contract["reviewed_lock_sha256"] or contract["reviewed_lock_sha256"] != REVIEWED_EVIDENCE_LOCK_SHA256):
        raise PreflightError("reviewed evidence lock file/config drift")
    lock_by_key = {(item.get("family"), item.get("role")): item for item in lock.get("objects", [])}
    if len(lock_by_key) != 8:
        raise PreflightError("reviewed evidence lock must contain exactly eight unique objects")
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
        locked = lock_by_key.get(key)
        required_lock_fields = ("object_uri", "generation", "versioned_gs_uri", "size_bytes", "content_sha256", "metadata_sha256", "gcs_update_time")
        if not locked or any(entry.get(field) != locked.get(field) for field in required_lock_fields):
            raise PreflightError(f"{key}: transfer evidence differs from reviewed external lock")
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
    if set(lock_by_key) != set(expected):
        raise PreflightError("reviewed evidence lock key set drift")
    return transfer, by_key, lock, expected_lock_sha


def _locked_repo_json(path_value, expected_sha):
    path = ROOT / str(path_value)
    try:
        path.resolve().relative_to(ROOT.resolve())
    except ValueError as exc:
        raise PreflightError(f"recovery evidence path escapes repository: {path}") from exc
    if not path.is_file() or sha256_file(path) != expected_sha:
        raise PreflightError(f"recovery evidence hash drift: {path_value}")
    return load_json(path)


def verify_source_recovery_overlay(config):
    """Verify the generation-pinned targeted-retry overlay and its bijections."""
    contract = config.get("source_recovery_overlay")
    if contract is None:
        return None
    if not isinstance(contract, dict) or contract.get("schema_version") != 1:
        raise PreflightError("source recovery overlay contract is malformed")
    recovery_lock = load_json(ROOT / contract.get("reviewed_lock_path", ""))
    recovery_lock_sha = sha256_bytes(canonical(recovery_lock))
    if (
        recovery_lock_sha != REVIEWED_RECOVERY_OVERLAY_LOCK_SHA256
        or contract.get("reviewed_lock_sha256")
        != REVIEWED_RECOVERY_OVERLAY_LOCK_SHA256
    ):
        raise PreflightError("reviewed recovery overlay lock hash drift")
    for field in (
        "gcs_prefix",
        "receipt_file_sha256",
        "receipt_canonical_sha256",
        "recovered_cycles_sha256",
        "remaining_non_ok_cycles_sha256",
        "terminal_gap_evidence_sha256",
        "publication_manifest_sha256",
        "retry_attempts_sha256",
        "expected_object_count",
        "expected_recovered_cycle_count",
        "expected_remaining_non_ok_count",
    ):
        if contract.get(field) != recovery_lock.get(field):
            raise PreflightError(f"recovery overlay differs from reviewed lock: {field}")
    if contract.get("terminal_gap_evidence") != recovery_lock.get(
        "terminal_gap_evidence"
    ):
        raise PreflightError(
            "recovery overlay differs from reviewed lock: terminal_gap_evidence"
        )
    receipt = _locked_repo_json(
        contract.get("receipt_path"), contract.get("receipt_file_sha256")
    )
    recovered = _locked_repo_json(
        contract.get("recovered_cycles_path"),
        contract.get("recovered_cycles_sha256"),
    )
    remaining = _locked_repo_json(
        contract.get("remaining_non_ok_cycles_path"),
        contract.get("remaining_non_ok_cycles_sha256"),
    )
    if not isinstance(recovered, list) or not isinstance(remaining, list):
        raise PreflightError("recovery cycle inventories must be JSON arrays")
    body = dict(receipt)
    claimed_receipt_sha = body.pop("receipt_sha256", None)
    if (
        claimed_receipt_sha != sha256_bytes(canonical(body))
        or claimed_receipt_sha != contract.get("receipt_canonical_sha256")
    ):
        raise PreflightError("recovery receipt canonical hash mismatch")
    prefix = str(contract.get("gcs_prefix") or "").rstrip("/")
    if (
        receipt.get("package_id") != contract.get("package_id")
        or receipt.get("gcs_prefix") != prefix
        or receipt.get("publication_manifest_sha256")
        != contract.get("publication_manifest_sha256")
        or int(receipt.get("object_count", -1))
        != int(contract.get("expected_object_count", -2))
    ):
        raise PreflightError("recovery receipt contract mismatch")
    entries = receipt.get("entries")
    if not isinstance(entries, list):
        raise PreflightError("recovery receipt entries are missing")
    receipt_by_path = {}
    for entry in entries:
        relative = str(entry.get("relative_path") or "")
        rel_path = Path(relative)
        generation = str(entry.get("generation") or "")
        object_uri = f"{prefix}/{relative}"
        if (
            not relative
            or rel_path.is_absolute()
            or ".." in rel_path.parts
            or relative in receipt_by_path
            or not generation.isdigit()
            or entry.get("object_uri") != object_uri
            or entry.get("versioned_gs_uri") != f"{object_uri}#{generation}"
            or len(str(entry.get("content_sha256") or "")) != 64
            or int(entry.get("size_bytes", -1)) < 0
        ):
            raise PreflightError(f"malformed recovery receipt entry: {relative}")
        receipt_by_path[relative] = entry

    recovered_by_family = {family: {} for family in config["source_families"]}
    remaining_by_family = {family: {} for family in config["source_families"]}
    artifact_paths = set()
    for row in recovered:
        family, cycle = row.get("family"), row.get("cycle_utc")
        if family not in recovered_by_family:
            raise PreflightError(f"unknown recovered family: {family}")
        cycle = iso(parse_utc(cycle))
        if cycle in recovered_by_family[family]:
            raise PreflightError(f"duplicate recovered cycle: {family} {cycle}")
        relative = str(row.get("relative_path") or "")
        entry = receipt_by_path.get(relative)
        if (
            not entry
            or entry.get("content_sha256") != row.get("content_sha256")
            or int(entry.get("size_bytes", -1)) != int(row.get("size_bytes", -2))
            or not relative.startswith(f"{family}/runs/")
        ):
            raise PreflightError(f"recovered artifact is not receipt-exact: {family} {cycle}")
        recovered_by_family[family][cycle] = {**row, "receipt": entry}
        artifact_paths.add(relative)
    for row in remaining:
        family, cycle = row.get("family"), row.get("cycle_utc")
        if family not in remaining_by_family:
            raise PreflightError(f"unknown remaining family: {family}")
        cycle = iso(parse_utc(cycle))
        if cycle in remaining_by_family[family]:
            raise PreflightError(f"duplicate remaining cycle: {family} {cycle}")
        if cycle in recovered_by_family[family]:
            raise PreflightError(f"cycle is both recovered and remaining: {family} {cycle}")
        remaining_by_family[family][cycle] = row
    terminal_gap_by_family = {
        family: {} for family in config["source_families"]
    }
    auxiliary = {"publication_manifest.json", "retry_attempts.jsonl", "summary.json"}
    gap_contract = contract.get("terminal_gap_evidence") or {}
    if gap_contract:
        gap_doc = _locked_repo_json(
            gap_contract.get("repo_path"), gap_contract.get("expected_sha256")
        )
        gap_relative = str(gap_contract.get("receipt_relative_path") or "")
        gap_entry = receipt_by_path.get(gap_relative)
        audit_program = ROOT / str(gap_contract.get("audit_program_path") or "")
        if (
            gap_doc.get("schema_version") != 2
            or gap_doc.get("package_id")
            != "intraday_probability_terminal_source_gaps_v2"
            or gap_doc.get("review_required_count") != 0
            or gap_doc.get("review_required") not in ([], None)
            or not gap_entry
            or gap_entry.get("content_sha256")
            != gap_contract.get("expected_sha256")
            or not audit_program.is_file()
            or sha256_file(audit_program)
            != gap_doc.get("audit_program_sha256")
        ):
            raise PreflightError("terminal gap evidence contract mismatch")
        expected_lineages = gap_contract.get("expected_lineage_by_family") or {}
        for row in gap_doc.get("cycles", []):
            family, cycle = row.get("family"), iso(parse_utc(row.get("cycle_utc")))
            if (
                family not in terminal_gap_by_family
                or cycle in terminal_gap_by_family[family]
                or row.get("disposition") != "accepted_terminal_source_gap"
                or row.get("reviewed_lineage") != expected_lineages.get(family)
            ):
                raise PreflightError("terminal gap evidence row identity mismatch")
            remaining_row = remaining_by_family[family].get(cycle)
            if (
                not remaining_row
                or remaining_row.get("retry_job_sha256")
                != row.get("retry_job_sha256")
            ):
                raise PreflightError("terminal gap is not exact to remaining inventory")
            checks = row.get("source_checks") or {}
            if family.startswith("hrrr_"):
                probe = checks.get("reviewed_zarr_probe") or {}
                missing = checks.get("exact_missing_native_objects")
                if (
                    probe.get("available") is not False
                    or probe.get("response_status") not in (404, 410)
                    or not isinstance(missing, list)
                    or len(missing) != 2
                    or any(
                        item.get("response_status") not in (404, 410)
                        for item in missing
                    )
                ):
                    raise PreflightError("terminal HRRR gap proof is invalid")
            elif family == "gefs_operational_v1":
                exact = checks.get("noaa_aws_exact_index") or {}
                ncei = checks.get("noaa_ncei_exact_day_catalog") or {}
                if (
                    ncei.get("response_status") != 200
                    or ncei.get("key_count") != 0
                    or exact.get("response_status") not in (200, 206, 404, 410)
                ):
                    raise PreflightError("terminal GEFS gap proof is invalid")
            else:
                raise PreflightError("terminal gap family is unsupported")
            terminal_gap_by_family[family][cycle] = row
        claimed_counts = gap_doc.get("accepted_counts_by_family") or {}
        observed_counts = {
            family: len(rows)
            for family, rows in terminal_gap_by_family.items()
            if rows
        }
        if claimed_counts != observed_counts:
            raise PreflightError("terminal gap evidence count mismatch")
        for family in remaining_by_family:
            if set(terminal_gap_by_family[family]) != set(
                remaining_by_family[family]
            ):
                raise PreflightError(
                    f"{family}: terminal gaps do not exactly cover remaining cycles"
                )
        auxiliary.add(gap_relative)
    if set(receipt_by_path) != artifact_paths | auxiliary:
        raise PreflightError("recovery receipt/artifact object bijection failed")
    if (
        receipt_by_path["publication_manifest.json"]["content_sha256"]
        != contract.get("publication_manifest_sha256")
        or receipt_by_path["retry_attempts.jsonl"]["content_sha256"]
        != contract.get("retry_attempts_sha256")
    ):
        raise PreflightError("recovery auxiliary object hash drift")
    if len(recovered) != int(contract.get("expected_recovered_cycle_count", -1)):
        raise PreflightError("recovered cycle count drift")
    if len(remaining) != int(contract.get("expected_remaining_non_ok_count", -1)):
        raise PreflightError("remaining cycle count drift")
    for family, spec in config["source_families"].items():
        if spec.get("recovery_checkpoint_root") != f"{prefix}/{family}":
            raise PreflightError(f"{family}: recovery checkpoint root drift")
    return {
        "receipt_sha256": claimed_receipt_sha,
        "reviewed_lock_sha256": recovery_lock_sha,
        "receipt_file_sha256": contract["receipt_file_sha256"],
        "gcs_prefix": prefix,
        "object_count": len(entries),
        "recovered_cycle_count": len(recovered),
        "remaining_non_ok_count": len(remaining),
        "terminal_gap_evidence_sha256": gap_contract.get("expected_sha256"),
        "accepted_terminal_gap_count": sum(
            len(rows) for rows in terminal_gap_by_family.values()
        ),
        "recovered_by_family": recovered_by_family,
        "remaining_by_family": remaining_by_family,
        "terminal_gap_by_family": terminal_gap_by_family,
    }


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
    raw_status_counts = Counter()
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
            raw_status_counts[status] += 1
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
        "row_count": sum(raw_status_counts.values()),
        "raw_status_counts": dict(sorted(raw_status_counts.items())),
        "last_by_cycle": last_by_cycle,
        "unique_cycle_count": len(last_by_cycle),
        "final_status_counts": dict(sorted(Counter(row["status"] for row in last_by_cycle.values()).items())),
        "duplicate_jsonl_rows": duplicate_lines,
    }


def reconcile_family(
    family, spec, transfer_entries, window_start, window_end, recovery_overlay=None
):
    progress_entry = transfer_entries[(family, "progress")]
    terminal_entry = transfer_entries[(family, "terminal")]
    progress = load_json(progress_entry["absolute_path"])
    base_terminal = parse_terminal(terminal_entry["absolute_path"])
    terminal = base_terminal
    declared_start = parse_utc(spec["history_start_utc"])
    declared_end = parse_utc(spec["history_end_utc"])
    observed_start = parse_utc(progress.get("history_start_utc", progress.get("requested_start_utc")))
    observed_end = parse_utc(progress.get("history_end_utc", progress.get("requested_end_utc")))
    if observed_start != declared_start or observed_end != declared_end:
        raise PreflightError(f"{family}: progress availability disagrees with launch config")
    expected_full = expected_cycles_closed(declared_start, declared_end, int(spec["cadence_hours"]))
    expected_window = list(
        expected_cycles(window_start, window_end, int(spec["cadence_hours"]))
    )
    evidence_blockers = []
    base_evidence_advisories = []
    family_recovery = {}
    family_remaining = {}
    family_terminal_gaps = {}
    if recovery_overlay:
        family_recovery = recovery_overlay["recovered_by_family"][family]
        family_remaining = recovery_overlay["remaining_by_family"][family]
        family_terminal_gaps = recovery_overlay["terminal_gap_by_family"][family]
        expected_full_set = set(expected_full)
        expected_window_set = set(expected_window)
        base_non_ok = {
            cycle
            for cycle, row in base_terminal["last_by_cycle"].items()
            if cycle in expected_window_set and row["status"] != "ok"
        }
        overlay_partition = set(family_recovery) | set(family_remaining)
        if base_non_ok != overlay_partition:
            raise PreflightError(
                f"{family}: recovery overlay does not exactly partition the "
                f"base non-OK cycles (base={len(base_non_ok)} "
                f"overlay={len(overlay_partition)})"
            )
        effective_last = {
            cycle: row
            for cycle, row in base_terminal["last_by_cycle"].items()
            if cycle in expected_full_set
        }
        for cycle, recovered in family_recovery.items():
            receipt = recovered["receipt"]
            effective_last[cycle] = {
                "cycle_utc": cycle,
                "status": "ok",
                "line": None,
                "artifact_identity_sha256": sha256_bytes(
                    canonical(
                        {
                            "versioned_gs_uri": receipt["versioned_gs_uri"],
                            "content_sha256": receipt["content_sha256"],
                            "run_record_sha256": recovered["run_record_sha256"],
                        }
                    )
                ),
                "missing_reason": "",
            }
        for cycle, remaining in family_remaining.items():
            effective_last[cycle] = {
                **effective_last[cycle],
                "status": remaining.get("retry_terminal_status")
                or remaining.get("prior_status")
                or "retry_non_ok",
                "missing_reason": remaining.get("retry_missing_reason") or "",
            }
        effective_counts = Counter(
            row["status"] for row in effective_last.values()
        )
        terminal = {
            "row_count": len(effective_last),
            "raw_status_counts": dict(sorted(effective_counts.items())),
            "last_by_cycle": effective_last,
            "unique_cycle_count": len(effective_last),
            "final_status_counts": dict(sorted(effective_counts.items())),
            "duplicate_jsonl_rows": 0,
        }
    if progress_expected_count(progress) != len(expected_full):
        evidence_blockers.append({
            "type": "stale_progress_expected_count",
            "count": 1,
            "detail": f"progress expected {progress_expected_count(progress)} != lattice {len(expected_full)}",
        })
    if base_terminal["duplicate_jsonl_rows"]:
        duplicate_finding = {
            "type": "duplicate_terminal_jsonl_rows",
            "count": base_terminal["duplicate_jsonl_rows"],
            "detail": "base terminal ledger contains duplicate JSONL rows; the reviewed overlay reconciliation deterministically keeps the final row per cycle",
        }
        if recovery_overlay:
            base_evidence_advisories.append(duplicate_finding)
        else:
            evidence_blockers.append(duplicate_finding)
    final_ok_count = sum(1 for row in terminal["last_by_cycle"].values() if row["status"] == "ok")
    terminal_count = progress_terminal_count(progress)
    # Different collectors report either terminal cycles or final OK cycles.
    compatible_counts = {terminal["unique_cycle_count"], final_ok_count}
    if terminal_count not in compatible_counts:
        stale_terminal = {
            "type": "stale_progress_terminal_count",
            "count": 1,
            "detail": f"progress terminal {terminal_count} is neither final unique {terminal['unique_cycle_count']} nor final OK {final_ok_count}",
        }
        (base_evidence_advisories if recovery_overlay else evidence_blockers).append(
            stale_terminal
        )
    progress_counts = progress.get("terminal_status_counts")
    if isinstance(progress_counts, dict) and {
        str(k): int(v) for k, v in progress_counts.items()
    } != terminal["final_status_counts"]:
        stale_status = {
            "type": "stale_progress_status_counts",
            "count": 1,
            "detail": "progress terminal_status_counts disagree with terminal ledger",
        }
        (base_evidence_advisories if recovery_overlay else evidence_blockers).append(
            stale_status
        )
    progress_pending = {iso(parse_utc(x)) for x in progress.get("pending_cycles_utc", [])}
    progress_failed = {iso(parse_utc(x)) for x in progress.get("failed_cycles_utc", [])}
    if len(progress_pending) != len(progress.get("pending_cycles_utc", [])):
        raise PreflightError(f"{family}: duplicate pending cycle in progress summary")
    if len(progress_failed) != len(progress.get("failed_cycles_utc", [])):
        raise PreflightError(f"{family}: duplicate failed cycle in progress summary")
    missing_full = set(expected_full) - set(terminal["last_by_cycle"])
    # A failed-list item may be terminal non-OK.  Only missing cycles belong in
    # the progress missing partition; keeping these sets separate prevents
    # retry rows from being double-counted as market-data blockers.
    progress_missing = progress_pending | progress_failed
    if missing_full != progress_missing:
        stale_partition = {
            "type": "stale_progress_missing_partition",
            "count": 1,
            "detail": "missing terminal cycles are not exactly partitioned by progress pending/failed lists",
            "terminal_missing_count": len(missing_full),
            "progress_missing_count": len(progress_pending | progress_failed),
        }
        (base_evidence_advisories if recovery_overlay else evidence_blockers).append(
            stale_partition
        )
    expected_window_set = set(expected_window)
    last_in_window = {
        cycle: row for cycle, row in terminal["last_by_cycle"].items()
        if cycle in expected_window_set
    }
    pending_in_window = progress_pending & expected_window_set
    failed_in_window = progress_failed & expected_window_set
    allowed_gap_statuses = set(spec.get("allowed_terminal_gap_statuses", []))
    if allowed_gap_statuses:
        raise PreflightError(
            f"{family}: broad terminal gap status allowlists are prohibited"
        )
    exact_gap_cycles = set(family_terminal_gaps) & expected_window_set
    non_ok = {
        cycle: row for cycle, row in last_in_window.items()
        if row["status"] != "ok" and cycle not in exact_gap_cycles
    }
    allowed_gaps = {
        cycle: family_terminal_gaps[cycle] for cycle in exact_gap_cycles
    }
    unproved_missing = sorted(
        expected_window_set - set(last_in_window) - exact_gap_cycles
    )
    final_non_ok_cycles = set(non_ok)
    # Unique cycle categories are intentionally mutually exclusive.
    blocked_cycles = set(unproved_missing) | final_non_ok_cycles
    blockers = list(evidence_blockers)
    pending_without_terminal = pending_in_window & set(unproved_missing)
    if pending_without_terminal:
        blockers.append({
            "type": "pending_cycles",
            "count": len(pending_without_terminal),
            "sample": sorted(pending_without_terminal)[:10],
        })
    failed_without_terminal = failed_in_window & set(unproved_missing)
    if failed_without_terminal:
        blockers.append({
            "type": "failed_cycles",
            "count": len(failed_without_terminal),
            "sample": sorted(failed_without_terminal)[:10],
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
        elif cycle in exact_gap_cycles:
            months[month]["allowed_gap_cycles"] += 1
        else:
            months[month]["blocked_cycles"] += 1
    return {
        "checkpoint_root": spec["checkpoint_root"],
        "recovery_checkpoint_root": spec.get("recovery_checkpoint_root"),
        "cadence_hours": spec["cadence_hours"],
        "publication_delay_minutes": spec["publication_delay_minutes"],
        "availability": {"start_utc": iso(observed_start), "end_utc": iso(observed_end)},
        "progress_evidence": summarize_transfer_entry(progress_entry),
        "terminal_evidence": summarize_transfer_entry(terminal_entry),
        "full_source_expected_cycles": len(expected_full),
        "full_source_terminal_rows": terminal["row_count"],
        "full_source_unique_terminal_cycles": terminal["unique_cycle_count"],
        "full_source_duplicate_terminal_rows": terminal["duplicate_jsonl_rows"],
        "full_source_raw_status_counts": terminal["raw_status_counts"],
        "full_source_final_status_counts": terminal["final_status_counts"],
        "base_terminal_rows": base_terminal["row_count"],
        "base_unique_terminal_cycles": base_terminal["unique_cycle_count"],
        "base_final_status_counts": base_terminal["final_status_counts"],
        "base_evidence_advisories": base_evidence_advisories,
        "recovery_overlay": {
            "applied": bool(recovery_overlay),
            "recovered_cycle_count": len(family_recovery),
            "remaining_non_ok_count": len(family_remaining),
            "receipt_sha256": (
                recovery_overlay["receipt_sha256"] if recovery_overlay else None
            ),
        },
        "window_expected_cycles": len(expected_window),
        "window_ok_cycles": sum(1 for row in last_in_window.values() if row["status"] == "ok"),
        "window_allowed_gap_cycles": len(allowed_gaps),
        "window_blocked_cycle_count": len(blocked_cycles),
        "window_blocked_cycles": sorted(blocked_cycles),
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


def verified_repo_json(contract, path_key, sha_key):
    rel = contract.get(path_key)
    expected = contract.get(sha_key)
    if not rel or not expected:
        raise PreflightError(f"verified contract lacks {path_key}/{sha_key}")
    path = ROOT / rel
    if not path.is_file():
        raise PreflightError(f"verified evidence is absent: {rel}")
    actual = sha256_file(path)
    if actual != expected:
        raise PreflightError(
            f"verified evidence hash drift: {rel}: expected {expected}, got {actual}"
        )
    return load_json(path)


def verify_runtime_and_iam(config):
    blockers = []
    runtime = config.get("runtime_contract", {})
    image = runtime.get("vm_image", {})
    self_link = image.get("reviewed_immutable_self_link")
    if (
        not self_link
        or image.get("family") is not None
        or image.get("allow_latest_without_recorded_identity") is not False
        or image.get("required_identity") != self_link
        or "/global/images/" not in self_link
        or "/family/" in self_link
        or "latest" in self_link.lower()
    ):
        blockers.append("reviewed immutable runtime image is not supplied")
    else:
        image_evidence = verified_repo_json(
            image, "evidence_path", "evidence_sha256"
        )
        if (
            image.get("status") != "reviewed_ready"
            or image_evidence.get("status") != "READY"
            or image_evidence.get("selfLink") != self_link
        ):
            raise PreflightError("reviewed runtime image evidence mismatch")

    iam = config.get("iam_contract", {})
    email = iam.get("service_account_email")
    if iam.get("service_account_required") and not email:
        blockers.append("dedicated least-privilege service account is not supplied")
    if not iam.get("verified"):
        blockers.append("least-privilege IAM has not been independently verified")
        return blockers
    if not email:
        raise PreflightError("IAM verification claimed without a service account")

    verification = iam.get("verification") or {}
    canary_report = verification.get("canary_report_path")
    canary_hash = verification.get("canary_report_sha256")
    if not canary_report or not canary_hash:
        raise PreflightError("verified IAM contract lacks canary report identity")
    canary_path = ROOT / canary_report
    if not canary_path.is_file() or sha256_file(canary_path) != canary_hash:
        raise PreflightError("verified IAM canary report hash drift")

    live = verified_repo_json(
        verification, "iam_verification_path", "iam_verification_sha256"
    )
    absence = verified_repo_json(
        verification,
        "forbidden_probe_absence_path",
        "forbidden_probe_absence_sha256",
    )
    project_roles = verified_repo_json(
        verification, "project_role_check_path", "project_role_check_sha256"
    )
    bucket_policy = verified_repo_json(
        verification, "bucket_policy_path", "bucket_policy_sha256"
    )

    member = f"serviceAccount:{email}"
    derived_prefix = (
        f"gs://{config['gcs']['bucket']}/{config['gcs']['output_prefix']}/"
    )
    source_resource_prefix = (
        f"projects/_/buckets/{config['gcs']['bucket']}/objects/"
        f"{config['gcs']['raw_mount_only_dir']}/"
    )
    derived_resource_prefix = (
        f"projects/_/buckets/{config['gcs']['bucket']}/objects/"
        f"{config['gcs']['output_prefix']}/"
    )
    if (
        live.get("forbidden_raw_write_denied") is not True
        or live.get("allowed_derived_write_succeeded") is not True
        or not str(live.get("allowed_derived_write_uri", "")).startswith(
            derived_prefix
        )
        or absence.get("object_exists") is not False
        or absence.get("object_uri") != live.get("forbidden_raw_write_uri")
    ):
        raise PreflightError("live IAM negative/positive probe evidence mismatch")
    if (
        project_roles.get("member") != member
        or project_roles.get("project_level_roles") != []
    ):
        raise PreflightError("runtime identity has unexpected project-level roles")

    bindings = bucket_policy.get("bindings") or []

    def matching(role, expression=None):
        found = []
        for binding in bindings:
            if binding.get("role") != role or member not in (binding.get("members") or []):
                continue
            condition = binding.get("condition") or {}
            if expression is None or condition.get("expression") == expression:
                found.append(binding)
        return found

    source_expr = f"resource.name.startsWith('{source_resource_prefix}')"
    derived_expr = f"resource.name.startsWith('{derived_resource_prefix}')"
    if not matching("roles/storage.legacyBucketReader"):
        raise PreflightError("runtime identity lacks required bucket list binding")
    if not matching("roles/storage.objectViewer", source_expr):
        raise PreflightError("runtime identity lacks source-prefix viewer binding")
    if not matching("roles/storage.objectCreator", derived_expr):
        raise PreflightError("runtime identity lacks derived-prefix creator binding")
    broad_roles = {
        "roles/storage.admin",
        "roles/storage.objectAdmin",
        "roles/storage.objectUser",
        "roles/storage.legacyObjectOwner",
    }
    if any(
        binding.get("role") in broad_roles
        and member in (binding.get("members") or [])
        for binding in bindings
    ):
        raise PreflightError("runtime identity has a forbidden broad storage role")
    return blockers


def build_manifest(config_path, evidence_dir):
    config = load_json(config_path)
    if config.get("execution_contract", {}).get("full_history_execution_authorized"):
        raise PreflightError("launch config must not authorize full-history execution")
    if config.get("execution_contract", {}).get("execution_authorization_artifact", {}).get("status") != "not_supplied":
        raise PreflightError("execution authorization artifact must remain absent in readiness-only mode")
    if config.get("unsupported_families", {}).get("rap_grid130_v1") is None:
        raise PreflightError("RAP prohibition missing")
    transfer, transfer_entries, evidence_lock, evidence_lock_sha = verify_transfer_manifest(config, Path(evidence_dir))
    recovery_overlay = verify_source_recovery_overlay(config)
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
        name: reconcile_family(
            name,
            spec,
            transfer_entries,
            window_start,
            window_end,
            recovery_overlay,
        )
        for name, spec in sorted(config["source_families"].items())
    }
    source_blockers = []
    for name, item in sources.items():
        for blocker in item["blockers"]:
            source_blockers.append({"family": name, **blocker})
    days = (datetime.fromisoformat(requested_end) - datetime.fromisoformat(requested_start)).days + 1
    canary = config["preflight_contract"]["estimated_from_canary"]
    scale = (len(stations) * days) / canary["canary_station_days"]
    requested_months = month_count(requested_start, requested_end)
    base_shards = len(stations) * 4 * requested_months
    estimates = {
        "method": "linear_from_audited_april_2025_canary",
        "station_days": len(stations) * days,
        "estimated_rows": round(canary["canary_rows"] * scale),
        "estimated_output_bytes": round(canary["canary_output_bytes"] * scale),
        "estimated_runtime_seconds_single_e2_standard_4": round(canary["canary_runtime_seconds"] * scale, 1),
        "estimated_peak_rss_kib": canary["canary_peak_rss_kib"],
        "estimated_peak_open_fds": canary["canary_peak_open_fds"],
        "estimated_shards_range": {
            "lower_bound": base_shards,
            "upper_bound": base_shards * 2,
            "reason": "Each local-month job emits one shard per station/model and can emit one additional UTC-month shard per station/model at its boundary; exact full-history count requires materialization",
        },
    }
    iam_runtime_blockers = verify_runtime_and_iam(config)
    authorization_blockers = []
    auth = config.get("execution_contract", {}).get("execution_authorization_artifact", {})
    if auth.get("status") != "supplied_verified":
        authorization_blockers.append(
            "separate pinned execution authorization artifact is not supplied"
        )
    manifest = {
        "schema_version": 2,
        "package_id": config["package_id"],
        "verdicts": {
            "package_engineering": "GO",
            "source_data_readiness": "GO" if not source_blockers else "NO-GO",
            "iam_runtime_readiness": "GO" if not iam_runtime_blockers else "NO-GO",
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
        "reviewed_evidence_lock_sha256": evidence_lock_sha,
        "reviewed_evidence_lock_id": evidence_lock["lock_id"],
        "evidence_capture_program_sha256": transfer.get("capture_program_sha256"),
        "evidence_object_count": transfer["object_count"],
        "source_recovery_overlay": (
            {
                key: recovery_overlay[key]
                for key in (
                "receipt_sha256",
                "reviewed_lock_sha256",
                "receipt_file_sha256",
                    "gcs_prefix",
                    "object_count",
                    "recovered_cycle_count",
                    "remaining_non_ok_count",
                    "terminal_gap_evidence_sha256",
                    "accepted_terminal_gap_count",
                )
            }
            if recovery_overlay
            else None
        ),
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
        "iam_runtime_blockers": iam_runtime_blockers,
        "execution_authorization_blockers": authorization_blockers,
        "unresolved_blockers": source_blockers
        + [
            {"type": "readiness_blocker", "reason": blocker}
            for blocker in iam_runtime_blockers + authorization_blockers
        ],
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
