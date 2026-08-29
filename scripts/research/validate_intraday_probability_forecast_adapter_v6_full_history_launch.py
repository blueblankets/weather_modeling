"""Independent stdlib-only validator for V6 full-history launch readiness."""

import argparse
import hashlib
import json
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
UTC = timezone.utc

# An intentionally source-pinned reviewed tuple set.  Updating a local
# transfer manifest, metadata sidecar, and its hashes cannot update this.
REVIEWED_EVIDENCE_LOCK_SHA256 = "fe76358a24cbf58f24910613431872d02cbb6f8630f8df19e98dddaa02fec06e"
REVIEWED_RECOVERY_OVERLAY_LOCK_SHA256 = "a35eeb517bb09eed19916894b281e7159423592c5bb2e29ff4956d58734fb3e7"

EXPECTED_ROOTS = {
    "hrrr_temp_v1": "gs://kalshi-weather-research-noaa-native-20260712/intraday-data-foundation-v1/hrrr-zarr-every-cycle-v1/checkpoints/be3897fb5554cab1f31b0c8e35abc31fe2ef076eb9b7aa0626d08d149746bcc7-34452665627672a201486e87206c6a3ddbf8b9be568eab4efb27b5f645837d4f/hrrr_zarr",
    "hrrr_supp_v1": "gs://kalshi-weather-research-noaa-native-20260712/intraday-data-foundation-v1/hrrr-zarr-supplemental-variables-v1-97944a73/checkpoints/97944a73-7644baf7-0cae249e",
    "gfs_gdex_v1": "gs://kalshi-weather-research-noaa-native-20260712/intraday-data-foundation-v1/gfs-gdex-every-cycle-v1/checkpoints/da3a7bf6d851393939412e1a90b16bc33fa466c1d451b9789bf0b48218d81eb9-3eb7638563f288fc6f593ba727b7400cb0e70abc8916ee0c58fe96154758073c/gfs_gdex",
    "gefs_operational_v1": "gs://kalshi-weather-research-noaa-native-20260712/intraday-data-foundation-v1/gefs-operational-every-cycle-v1/checkpoints/09d1976437f3f64e59b6f3f25c4385bbab00ee930d2294bcf8f4ae7dd0f40de0-3eb7638563f288fc6f593ba727b7400cb0e70abc8916ee0c58fe96154758073c/gefs_operational",
}
EXPECTED_OBJECTS = {
    "hrrr_temp_v1": {"progress": "progress.json", "terminal": "terminal_records.jsonl"},
    "hrrr_supp_v1": {"progress": "progress_manifest.json", "terminal": "terminal_records.jsonl"},
    "gfs_gdex_v1": {"progress": "progress.json", "terminal": "terminal_records.jsonl"},
    "gefs_operational_v1": {"progress": "progress.json", "terminal": "terminal_records.jsonl"},
}
EXPECTED_STATIONS = [
    "KATL", "KAUS", "KBOS", "KDCA", "KDEN", "KDFW", "KHOU", "KLAS",
    "KLAX", "KMDW", "KMIA", "KMSP", "KMSY", "KNYC", "KOKC", "KPHL",
    "KPHX", "KSAT", "KSEA", "KSFO",
]
EXPECTED_DELAYS = {
    "hrrr_temp_v1": 45,
    "hrrr_supp_v1": 45,
    "gfs_gdex_v1": 210,
    "gefs_operational_v1": 240,
}
EXPECTED_RECOVERY_PREFIX = (
    "gs://kalshi-weather-research-noaa-native-20260712/"
    "intraday-data-foundation-v1/source-gap-retries-v3/"
    "20260828T195254Z-3fd7765"
)
EXPECTED_SERVICE_ACCOUNT = (
    "v6-full-history-runtime@kalshi-weather-research.iam.gserviceaccount.com"
)
EXPECTED_RUNTIME_IMAGE = (
    "https://www.googleapis.com/compute/v1/projects/kalshi-weather-research/"
    "global/images/v6-full-history-runtime-debian12-gcsfuse-20260828"
)
EXPECTED_IAM_EVIDENCE = {
    "canary_report": (
        "reports/research/intraday_probability_forecast_adapter_v6/"
        "GCP_IAM_CANARY_20260828.md",
        "e5c5b73c2cf965a068bad5786767a405303eae2b9f496c0d60bbc270cd356672",
    ),
    "iam_verification": (
        "reports/research/intraday_probability_forecast_adapter_v6/"
        "gcp_canary_20260828/iam-verification.json",
        "01a20f24abf8f8b463bb92617c10539c2e9a05b677821573427eac5c8ce97f29",
    ),
    "bucket_policy": (
        "reports/research/intraday_probability_forecast_adapter_v6/"
        "gcp_canary_20260828/bucket_iam_policy.json",
        "3379861b2d6ec6b8d93470ddc194218f79466fefba6d773a5b4ae93abacb5f46",
    ),
    "project_role_check": (
        "reports/research/intraday_probability_forecast_adapter_v6/"
        "gcp_canary_20260828/project_role_check.json",
        "f37d4c26c0445ae909dce6b52187e1b79d76b00ac1af178e75cfd7e4e1a618a1",
    ),
    "forbidden_probe_absence": (
        "reports/research/intraday_probability_forecast_adapter_v6/"
        "gcp_canary_20260828/forbidden_probe_absence.json",
        "82eec2c1a2543531af2bb87afd999719f4da1fba2578a121457e3e3f99531835",
    ),
    "runtime_image": (
        "reports/research/intraday_probability_forecast_adapter_v6/"
        "gcp_canary_20260828/runtime_image.json",
        "0596e3e6f60546cd1460bfe80067a75cbe7c76f9b3425245287f7ccebac08430",
    ),
}


def canon(value):
    return (json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True) + "\n").encode("ascii")


def sha_bytes(data):
    return hashlib.sha256(data).hexdigest()


def sha_file(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def reviewed_lock(config):
    fixture = os.environ.get("V6_TEST_EVIDENCE_LOCK")
    if fixture:
        if not os.environ.get("PYTEST_CURRENT_TEST"):
            raise ValueError("test evidence lock override is unavailable outside pytest")
        value = read_json(fixture)
        return value, sha_bytes(canon(value)), True
    value = read_json(ROOT / config["evidence_contract"]["reviewed_lock_path"])
    return value, REVIEWED_EVIDENCE_LOCK_SHA256, False


def parse_utc(value):
    text = str(value)
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    parsed = datetime.fromisoformat(text).astimezone(UTC)
    if parsed.utcoffset() != timedelta(0):
        raise ValueError(f"not UTC: {value}")
    return parsed


def validate_runtime_iam(config, manifest, errors):
    iam = config.get("iam_contract") or {}
    verification = iam.get("verification") or {}
    if (
        iam.get("service_account_required") is not True
        or iam.get("verified") is not True
        or iam.get("service_account_email") != EXPECTED_SERVICE_ACCOUNT
    ):
        errors.append("independently reviewed IAM identity mismatch")

    evidence = {}
    for name, (expected_path, expected_hash) in EXPECTED_IAM_EVIDENCE.items():
        if name == "runtime_image":
            image = (config.get("runtime_contract") or {}).get("vm_image") or {}
            path = image.get("evidence_path")
            claimed_hash = image.get("evidence_sha256")
        else:
            path = verification.get(f"{name}_path")
            claimed_hash = verification.get(f"{name}_sha256")
        if path != expected_path or claimed_hash != expected_hash:
            errors.append(f"reviewed {name} evidence identity mismatch")
            continue
        full = ROOT / expected_path
        if not full.is_file() or sha_file(full) != expected_hash:
            errors.append(f"reviewed {name} evidence bytes mismatch")
            continue
        if full.suffix == ".json":
            try:
                evidence[name] = read_json(full)
            except Exception as exc:
                errors.append(f"reviewed {name} evidence unreadable: {exc}")

    image = (config.get("runtime_contract") or {}).get("vm_image") or {}
    if (
        image.get("reviewed_immutable_self_link") != EXPECTED_RUNTIME_IMAGE
        or image.get("required_identity") != EXPECTED_RUNTIME_IMAGE
        or image.get("family") is not None
        or image.get("allow_latest_without_recorded_identity") is not False
        or image.get("status") != "reviewed_ready"
    ):
        errors.append("reviewed immutable runtime image contract mismatch")
    if evidence.get("runtime_image", {}).get("selfLink") != EXPECTED_RUNTIME_IMAGE:
        errors.append("runtime image evidence selfLink mismatch")
    if evidence.get("runtime_image", {}).get("status") != "READY":
        errors.append("runtime image evidence is not READY")

    member = f"serviceAccount:{EXPECTED_SERVICE_ACCOUNT}"
    live = evidence.get("iam_verification") or {}
    absence = evidence.get("forbidden_probe_absence") or {}
    roles = evidence.get("project_role_check") or {}
    if (
        live.get("forbidden_raw_write_denied") is not True
        or live.get("allowed_derived_write_succeeded") is not True
        or absence.get("object_exists") is not False
        or absence.get("object_uri") != live.get("forbidden_raw_write_uri")
    ):
        errors.append("live IAM probe evidence mismatch")
    if roles.get("member") != member or roles.get("project_level_roles") != []:
        errors.append("runtime identity has unexpected project-level roles")

    bindings = (evidence.get("bucket_policy") or {}).get("bindings") or []
    source_prefix = (
        "projects/_/buckets/kalshi-weather-research-noaa-native-20260712/"
        "objects/intraday-data-foundation-v1/"
    )
    derived_prefix = source_prefix + "v6-full-history-forecast-v1/"

    def bound(role, expression=None):
        for binding in bindings:
            if binding.get("role") != role or member not in (binding.get("members") or []):
                continue
            if expression is None:
                return True
            if (binding.get("condition") or {}).get("expression") == expression:
                return True
        return False

    if not bound("roles/storage.legacyBucketReader"):
        errors.append("runtime identity lacks bucket list binding")
    if not bound(
        "roles/storage.objectViewer",
        f"resource.name.startsWith('{source_prefix}')",
    ):
        errors.append("runtime identity lacks source viewer binding")
    if not bound(
        "roles/storage.objectCreator",
        f"resource.name.startsWith('{derived_prefix}')",
    ):
        errors.append("runtime identity lacks derived creator binding")
    if (manifest.get("verdicts") or {}).get("iam_runtime_readiness") != "GO":
        errors.append("launch manifest IAM/runtime readiness is not GO")
    if manifest.get("iam_runtime_blockers") != []:
        errors.append("launch manifest retains IAM/runtime blockers")


def validate_transfer(config, evidence_dir, manifest, errors):
    contract = config.get("evidence_contract") or {}
    try:
        lock, expected_lock_sha, test_override = reviewed_lock(config)
        if sha_bytes(canon(lock)) != expected_lock_sha:
            errors.append("reviewed evidence lock hash mismatch")
        if not test_override and contract.get("reviewed_lock_sha256") != REVIEWED_EVIDENCE_LOCK_SHA256:
            errors.append("launch config reviewed evidence lock mismatch")
        lock_by_key = {(entry.get("family"), entry.get("role")): entry for entry in lock.get("objects", [])}
        if len(lock_by_key) != 8:
            errors.append("reviewed evidence lock has wrong object count")
    except Exception as exc:
        errors.append(f"reviewed evidence lock unreadable: {exc}")
        return
    path = Path(evidence_dir) / config["evidence_contract"]["transfer_manifest_name"]
    try:
        transfer = read_json(path)
    except Exception as exc:
        errors.append(f"transfer manifest unreadable: {exc}")
        return
    claimed = transfer.get("manifest_sha256")
    body = dict(transfer)
    body.pop("manifest_sha256", None)
    if claimed != sha_bytes(canon(body)):
        errors.append("transfer manifest canonical hash mismatch")
    if manifest.get("evidence_transfer_manifest_sha256") != claimed:
        errors.append("launch manifest is not bound to this transfer manifest")
    entries = transfer.get("entries")
    if not isinstance(entries, list):
        errors.append("transfer entries missing")
        return
    expected_keys = {(family, role) for family in EXPECTED_ROOTS for role in ("progress", "terminal")}
    seen = set()
    allowed_files = {config["evidence_contract"]["transfer_manifest_name"]}
    for entry in entries:
        key = (entry.get("family"), entry.get("role"))
        if key in seen:
            errors.append(f"duplicate transfer entry: {key}")
            continue
        seen.add(key)
        family, role = key
        expected_object = EXPECTED_ROOTS.get(family, "") + "/" + EXPECTED_OBJECTS.get(family, {}).get(role, "")
        if key not in expected_keys or entry.get("object_uri") != expected_object:
            errors.append(f"unexpected transfer entry or URI drift: {key}")
            continue
        locked = lock_by_key.get(key)
        lock_fields = ("object_uri", "generation", "versioned_gs_uri", "size_bytes", "content_sha256", "metadata_sha256", "gcs_update_time")
        if not locked or any(entry.get(field) != locked.get(field) for field in lock_fields):
            errors.append(f"{key}: transfer differs from externally reviewed evidence lock")
        generation = str(entry.get("generation") or "")
        if not generation or entry.get("versioned_gs_uri") != f"{expected_object}#{generation}":
            errors.append(f"{key}: missing versioned immutable GCS URI")
        if "/runs/" in expected_object or expected_object.endswith(".json.gz"):
            errors.append(f"{key}: payload object forbidden")
        rel = Path(str(entry.get("relative_path", "")))
        meta = Path(str(entry.get("metadata_relative_path", "")))
        if rel.is_absolute() or meta.is_absolute() or ".." in rel.parts or ".." in meta.parts:
            errors.append(f"{key}: unsafe evidence relative path")
            continue
        content_path = Path(evidence_dir) / rel
        metadata_path = Path(evidence_dir) / meta
        if not content_path.is_file() or not metadata_path.is_file():
            errors.append(f"{key}: missing evidence file or metadata sidecar")
            continue
        allowed_files.add(str(rel).replace("\\", "/"))
        allowed_files.add(str(meta).replace("\\", "/"))
        try:
            if content_path.stat().st_size != int(entry.get("size_bytes", -1)):
                errors.append(f"{key}: size mismatch")
            if sha_file(content_path) != entry.get("content_sha256"):
                errors.append(f"{key}: content SHA mismatch")
            if sha_file(metadata_path) != entry.get("metadata_sha256"):
                errors.append(f"{key}: metadata sidecar SHA mismatch")
            metadata = read_json(metadata_path)
            if metadata.get("storage_url") != entry.get("versioned_gs_uri"):
                errors.append(f"{key}: metadata storage_url mismatch")
            if str(metadata.get("generation") or "") != generation:
                errors.append(f"{key}: metadata generation mismatch")
            if int(metadata.get("size", -1)) != int(entry.get("size_bytes", -1)):
                errors.append(f"{key}: metadata size mismatch")
        except Exception as exc:
            errors.append(f"{key}: evidence validation exception: {exc}")
    if seen != expected_keys:
        errors.append(f"transfer entry set mismatch: missing={sorted(expected_keys - seen)} extra={sorted(seen - expected_keys)}")
    actual_files = {
        str(p.relative_to(evidence_dir)).replace("\\", "/")
        for p in Path(evidence_dir).rglob("*")
        if p.is_file()
    }
    extras = sorted(actual_files - allowed_files)
    if extras:
        errors.append(f"unknown extra evidence files: {extras[:5]}")
    if set(lock_by_key) != expected_keys:
        errors.append("reviewed evidence lock key set mismatch")


def validate_recovery_overlay(config, manifest, errors):
    """Independently validate the exact-cycle recovery receipt and inventories."""
    contract = config.get("source_recovery_overlay") or {}
    try:
        recovery_lock = read_json(ROOT / contract["reviewed_lock_path"])
        receipt_path = ROOT / contract["receipt_path"]
        recovered_path = ROOT / contract["recovered_cycles_path"]
        remaining_path = ROOT / contract["remaining_non_ok_cycles_path"]
        if sha_file(receipt_path) != contract.get("receipt_file_sha256"):
            errors.append("recovery receipt file hash mismatch")
        if sha_file(recovered_path) != contract.get("recovered_cycles_sha256"):
            errors.append("recovered-cycle inventory hash mismatch")
        if sha_file(remaining_path) != contract.get("remaining_non_ok_cycles_sha256"):
            errors.append("remaining-cycle inventory hash mismatch")
        receipt = read_json(receipt_path)
        recovered = read_json(recovered_path)
        remaining = read_json(remaining_path)
    except Exception as exc:
        errors.append(f"recovery overlay unreadable: {exc}")
        return
    recovery_lock_sha = sha_bytes(canon(recovery_lock))
    if (
        recovery_lock_sha != REVIEWED_RECOVERY_OVERLAY_LOCK_SHA256
        or contract.get("reviewed_lock_sha256")
        != REVIEWED_RECOVERY_OVERLAY_LOCK_SHA256
    ):
        errors.append("reviewed recovery overlay lock hash mismatch")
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
            errors.append(f"recovery overlay reviewed-lock mismatch: {field}")
    if contract.get("terminal_gap_evidence") != recovery_lock.get(
        "terminal_gap_evidence"
    ):
        errors.append(
            "recovery overlay reviewed-lock mismatch: terminal_gap_evidence"
        )
    receipt_body = dict(receipt)
    claimed = receipt_body.pop("receipt_sha256", None)
    if claimed != sha_bytes(canon(receipt_body)) or claimed != contract.get(
        "receipt_canonical_sha256"
    ):
        errors.append("recovery receipt canonical hash mismatch")
    if (
        contract.get("gcs_prefix") != EXPECTED_RECOVERY_PREFIX
        or receipt.get("gcs_prefix") != EXPECTED_RECOVERY_PREFIX
        or receipt.get("publication_manifest_sha256")
        != contract.get("publication_manifest_sha256")
    ):
        errors.append("recovery prefix/publication identity mismatch")
    entries = receipt.get("entries") or []
    by_path = {}
    for entry in entries:
        relative = str(entry.get("relative_path") or "")
        generation = str(entry.get("generation") or "")
        expected_uri = f"{EXPECTED_RECOVERY_PREFIX}/{relative}"
        if (
            not relative
            or relative in by_path
            or not generation.isdigit()
            or entry.get("object_uri") != expected_uri
            or entry.get("versioned_gs_uri") != f"{expected_uri}#{generation}"
        ):
            errors.append(f"malformed recovery receipt entry: {relative}")
        by_path[relative] = entry
    artifact_paths = set()
    recovered_ids = set()
    remaining_ids = set()
    for row in recovered:
        identity = (row.get("family"), row.get("cycle_utc"))
        relative = str(row.get("relative_path") or "")
        entry = by_path.get(relative) or {}
        if identity in recovered_ids:
            errors.append(f"duplicate recovered identity: {identity}")
        recovered_ids.add(identity)
        artifact_paths.add(relative)
        if (
            identity[0] not in EXPECTED_ROOTS
            or not relative.startswith(f"{identity[0]}/runs/")
            or entry.get("content_sha256") != row.get("content_sha256")
            or int(entry.get("size_bytes", -1)) != int(row.get("size_bytes", -2))
        ):
            errors.append(f"recovered artifact/receipt mismatch: {identity}")
    for row in remaining:
        identity = (row.get("family"), row.get("cycle_utc"))
        if identity in remaining_ids or identity in recovered_ids:
            errors.append(f"duplicate/overlapping remaining identity: {identity}")
        remaining_ids.add(identity)
    auxiliary = {"publication_manifest.json", "retry_attempts.jsonl", "summary.json"}
    gap_contract = contract.get("terminal_gap_evidence") or {}
    terminal_gap_ids = set()
    if gap_contract:
        try:
            gap_path = ROOT / gap_contract["repo_path"]
            gap_doc = read_json(gap_path)
            gap_relative = gap_contract["receipt_relative_path"]
            gap_entry = by_path.get(gap_relative) or {}
            audit_program = ROOT / gap_contract["audit_program_path"]
            if (
                sha_file(gap_path) != gap_contract.get("expected_sha256")
                or gap_entry.get("content_sha256")
                != gap_contract.get("expected_sha256")
                or gap_doc.get("schema_version") != 2
                or gap_doc.get("package_id")
                != "intraday_probability_terminal_source_gaps_v2"
                or gap_doc.get("review_required_count") != 0
                or gap_doc.get("review_required") not in ([], None)
                or sha_file(audit_program)
                != gap_doc.get("audit_program_sha256")
            ):
                errors.append("terminal gap evidence contract mismatch")
            expected_lineages = (
                gap_contract.get("expected_lineage_by_family") or {}
            )
            for row in gap_doc.get("cycles", []):
                identity = (row.get("family"), row.get("cycle_utc"))
                if (
                    identity in terminal_gap_ids
                    or identity not in remaining_ids
                    or row.get("disposition")
                    != "accepted_terminal_source_gap"
                    or row.get("reviewed_lineage")
                    != expected_lineages.get(identity[0])
                ):
                    errors.append(f"terminal gap identity mismatch: {identity}")
                checks = row.get("source_checks") or {}
                if str(identity[0]).startswith("hrrr_"):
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
                        errors.append(f"terminal HRRR proof invalid: {identity}")
                elif identity[0] == "gefs_operational_v1":
                    exact = checks.get("noaa_aws_exact_index") or {}
                    ncei = checks.get("noaa_ncei_exact_day_catalog") or {}
                    if (
                        ncei.get("response_status") != 200
                        or ncei.get("key_count") != 0
                        or exact.get("response_status")
                        not in (200, 206, 404, 410)
                    ):
                        errors.append(f"terminal GEFS proof invalid: {identity}")
                else:
                    errors.append(f"terminal gap family unsupported: {identity}")
                terminal_gap_ids.add(identity)
            if terminal_gap_ids != remaining_ids:
                errors.append("terminal gaps do not exactly cover remaining inventory")
            claimed_counts = gap_doc.get("accepted_counts_by_family") or {}
            observed = {}
            for family, _ in terminal_gap_ids:
                observed[family] = observed.get(family, 0) + 1
            if claimed_counts != observed:
                errors.append("terminal gap accepted counts mismatch")
            auxiliary.add(gap_relative)
        except Exception as exc:
            errors.append(f"terminal gap evidence unreadable: {exc}")
    if set(by_path) != artifact_paths | auxiliary:
        errors.append("recovery receipt object bijection mismatch")
    if len(entries) != int(contract.get("expected_object_count", -1)):
        errors.append("recovery receipt object count mismatch")
    if len(recovered_ids) != int(contract.get("expected_recovered_cycle_count", -1)):
        errors.append("recovered cycle count mismatch")
    if len(remaining_ids) != int(contract.get("expected_remaining_non_ok_count", -1)):
        errors.append("remaining cycle count mismatch")
    if (by_path.get("publication_manifest.json") or {}).get(
        "content_sha256"
    ) != contract.get("publication_manifest_sha256"):
        errors.append("recovery publication manifest hash mismatch")
    if (by_path.get("retry_attempts.jsonl") or {}).get(
        "content_sha256"
    ) != contract.get("retry_attempts_sha256"):
        errors.append("recovery attempts hash mismatch")
    expected_manifest_overlay = {
        "receipt_sha256": claimed,
        "reviewed_lock_sha256": recovery_lock_sha,
        "receipt_file_sha256": contract.get("receipt_file_sha256"),
        "gcs_prefix": EXPECTED_RECOVERY_PREFIX,
        "object_count": len(entries),
        "recovered_cycle_count": len(recovered_ids),
        "remaining_non_ok_count": len(remaining_ids),
        "terminal_gap_evidence_sha256": gap_contract.get("expected_sha256"),
        "accepted_terminal_gap_count": len(terminal_gap_ids),
    }
    if manifest.get("source_recovery_overlay") != expected_manifest_overlay:
        errors.append("launch manifest recovery overlay mismatch")


def validate(config_path, manifest_path, evidence_dir=None, bundle_manifest_path=None):
    errors = []
    try:
        config = read_json(config_path)
        manifest = read_json(manifest_path)
    except Exception as exc:
        return {"status": "FAIL", "errors": [str(exc)]}
    if config.get("execution_contract", {}).get("full_history_execution_authorized"):
        errors.append("launch config improperly authorizes execution")
    auth = config.get("execution_contract", {}).get("execution_authorization_artifact", {})
    if auth.get("status") != "not_supplied":
        errors.append("execution authorization is not separated from readiness")
    validate_runtime_iam(config, manifest, errors)
    if config.get("unsupported_families", {}).get("rap_grid130_v1") is None:
        errors.append("RAP prohibition missing")
    for family, root in EXPECTED_ROOTS.items():
        spec = (config.get("source_families") or {}).get(family) or {}
        if spec.get("checkpoint_root") != root:
            errors.append(f"external checkpoint root mismatch: {family}")
        if spec.get("recovery_checkpoint_root") != f"{EXPECTED_RECOVERY_PREFIX}/{family}":
            errors.append(f"recovery checkpoint root mismatch: {family}")
        if spec.get("progress_object") != EXPECTED_OBJECTS[family]["progress"]:
            errors.append(f"progress object mismatch: {family}")
        if spec.get("terminal_object") != EXPECTED_OBJECTS[family]["terminal"]:
            errors.append(f"terminal object mismatch: {family}")
        if spec.get("publication_delay_minutes") != EXPECTED_DELAYS[family]:
            errors.append(f"publication delay mismatch: {family}")
        if spec.get("allowed_terminal_gap_statuses") != []:
            errors.append(f"unfrozen terminal gap exclusions: {family}")
    if config.get("station_catalog", {}).get("stations") != EXPECTED_STATIONS:
        errors.append("station identity mismatch")
    claimed_hash = manifest.get("manifest_sha256")
    recalculated = dict(manifest)
    recalculated.pop("manifest_sha256", None)
    if claimed_hash != sha_bytes(canon(recalculated)):
        errors.append("launch manifest canonical hash mismatch")
    if manifest.get("config_sha256") != sha_file(config_path):
        errors.append("launch manifest config hash mismatch")
    if manifest.get("preflight_program_sha256") != sha_file(ROOT / "scripts/research/preflight_intraday_probability_forecast_adapter_v6_full_history.py"):
        errors.append("preflight program hash mismatch")
    if manifest.get("execution_started") is not False or manifest.get("payload_reads") != 0:
        errors.append("manifest claims payload/full-history execution")
    _, expected_lock_sha, _ = reviewed_lock(config)
    if manifest.get("reviewed_evidence_lock_sha256") != expected_lock_sha:
        errors.append("launch manifest reviewed evidence lock mismatch")
    if manifest.get("stations") != EXPECTED_STATIONS:
        errors.append("manifest station identities mismatch")
    if manifest.get("availability", {}).get("local_start_date") != "2018-07-13":
        errors.append("first local date is not clamped to 2018-07-13")
    if manifest.get("availability", {}).get("local_end_date") != "2026-06-29":
        errors.append("last local date is not clamped to 2026-06-29")
    if manifest.get("availability", {}).get("union_utc_end") != "2026-06-30T07:00:00Z":
        errors.append("missing final UTC boundary through Pacific local day")
    verdicts = manifest.get("verdicts") or {}
    if verdicts.get("execution_authorization") != "NO-GO":
        errors.append("execution authorization verdict must remain NO-GO")
    if manifest.get("launch_readiness") != "NO-GO":
        errors.append("overall launch readiness must remain NO-GO without separate authorization")
    if not manifest.get("execution_authorization_blockers"):
        errors.append("missing execution authorization blocker")
    if evidence_dir:
        validate_transfer(config, Path(evidence_dir), manifest, errors)
    else:
        errors.append("evidence-dir is required for launch-package validation")
    validate_recovery_overlay(config, manifest, errors)
    for family, item in (manifest.get("source_families") or {}).items():
        if family not in EXPECTED_ROOTS:
            errors.append(f"unknown manifest source family: {family}")
            continue
        if item.get("checkpoint_root") != EXPECTED_ROOTS[family]:
            errors.append(f"manifest source root mismatch: {family}")
        if item.get("recovery_checkpoint_root") != f"{EXPECTED_RECOVERY_PREFIX}/{family}":
            errors.append(f"manifest recovery root mismatch: {family}")
        for role in ("progress_evidence", "terminal_evidence"):
            ev = item.get(role) or {}
            if ev.get("object_uri") != EXPECTED_ROOTS[family] + "/" + EXPECTED_OBJECTS[family]["progress" if role == "progress_evidence" else "terminal"]:
                errors.append(f"{family}: {role} URI mismatch")
            if "#" not in str(ev.get("versioned_gs_uri", "")) or not ev.get("generation"):
                errors.append(f"{family}: {role} lacks immutable generation")
        if item.get("window_expected_cycles", 0) < item.get("window_ok_cycles", 0):
            errors.append(f"{family}: impossible cycle counts")
    if bundle_manifest_path:
        try:
            bundle = read_json(bundle_manifest_path)
            files = bundle.get("files") or {}
            if bundle.get("contains_raw_payloads") is not False:
                errors.append("bundle must not contain raw payloads")
            if bundle.get("launch_manifest_sha256") != sha_file(manifest_path):
                errors.append("bundle launch manifest hash mismatch")
            for rel, rec in files.items():
                if rel.endswith(".json.gz") or "/runs/" in rel or rel.startswith("data/"):
                    errors.append(f"bundle contains raw/data payload path: {rel}")
                p = ROOT / rel
                if p.is_file():
                    if rec.get("sha256") != sha_file(p):
                        errors.append(f"bundle file hash mismatch: {rel}")
                    if int(rec.get("size_bytes", -1)) != p.stat().st_size:
                        errors.append(f"bundle file size mismatch: {rel}")
        except Exception as exc:
            errors.append(f"bundle manifest unreadable: {exc}")
    return {
        "status": "PASS" if not errors else "FAIL",
        "errors": errors,
        "launch_readiness": manifest.get("launch_readiness"),
        "verdicts": manifest.get("verdicts"),
        "manifest_sha256": claimed_hash,
    }


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", default=str(ROOT / "configs/intraday_probability_forecast_adapter_v6_full_history_launch.json"))
    parser.add_argument("--manifest", required=True)
    parser.add_argument("--evidence-dir", required=True)
    parser.add_argument("--bundle-manifest")
    args = parser.parse_args(argv)
    result = validate(args.config, args.manifest, args.evidence_dir, args.bundle_manifest)
    print(json.dumps(result, sort_keys=True))
    return 0 if result["status"] == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
