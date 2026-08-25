"""Audit and inventory the completed V6 targeted source retry execution."""

from __future__ import annotations

import argparse
import gzip
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts/research"))

import run_intraday_probability_source_targeted_retries_v1 as runner  # noqa: E402


DEFAULT_RETRY_ROOT = (
    ROOT / "data/raw/intraday_probability_source_gap_retries_v1"
)
DEFAULT_REPORT_ROOT = (
    ROOT
    / "reports/research/intraday_probability_forecast_adapter_v6/"
    "source_gap_retry_v1"
)


class AuditError(ValueError):
    pass


def validate_probe(outcome: str, probe: Any) -> None:
    if outcome == "source_still_unavailable":
        if not isinstance(probe, dict):
            raise AuditError("unavailable outcome lacks probe evidence")
        if probe.get("available") is not False or probe.get(
            "response_status"
        ) not in (404, 410):
            raise AuditError("unavailable outcome lacks terminal HTTP evidence")
    elif probe is not None:
        if not isinstance(probe, dict) or not isinstance(
            probe.get("available"), bool
        ):
            raise AuditError("malformed source probe evidence")
        if probe.get("payload_sha256") and len(probe["payload_sha256"]) != 64:
            raise AuditError("malformed probe payload hash")


def probe_identity(probe: dict[str, Any] | None) -> Any:
    if probe is None:
        return None
    return {
        key: value
        for key, value in probe.items()
        if key not in ("requested_at_utc", "response_at_utc")
    }


def validate_terminal(
    retry_root: Path,
    job: dict[str, Any],
    attempt: dict[str, Any],
) -> dict[str, Any] | None:
    outcome = attempt["outcome"]
    validate_probe(outcome, attempt.get("probe"))
    terminal = attempt.get("collector_terminal")
    if outcome in ("source_still_unavailable", "probe_failed"):
        if terminal is not None:
            raise AuditError("probe-only outcome unexpectedly has terminal row")
        return None
    if outcome == "collector_exception":
        if terminal is not None or not attempt.get("error"):
            raise AuditError("collector exception is not fail-closed")
        return None
    if outcome == "source_available_collection_deferred":
        raise AuditError("retry execution is incomplete")
    if not isinstance(terminal, dict):
        raise AuditError("collector outcome lacks terminal row")
    if terminal.get("model_cycle_utc") != job["cycle_utc"]:
        raise AuditError("collector terminal cycle mismatch")
    for field, expected in job["lineage"].items():
        observed = terminal.get(field)
        if (
            field == "collector_sha256"
            and terminal.get("metadata_mode")
            == "unconsolidated_direct_objects_v2"
        ):
            observed = terminal.get("base_collector_sha256")
        if observed != expected:
            raise AuditError(f"collector terminal lineage drift: {field}")
    if outcome == "collector_ok" and terminal.get("status") != "ok":
        raise AuditError("collector_ok outcome lacks OK terminal")
    if outcome == "collector_non_ok" and terminal.get("status") == "ok":
        raise AuditError("collector_non_ok outcome has OK terminal")
    if terminal.get("status") != "ok":
        return None
    relative = terminal.get("stored_object_path")
    artifact = retry_root / job["family"] / str(relative)
    if not relative or not artifact.is_file():
        raise AuditError(f"missing successful retry artifact: {artifact}")
    payload = artifact.read_bytes()
    if len(payload) != int(terminal["stored_object_bytes"]):
        raise AuditError(f"successful retry artifact size mismatch: {artifact}")
    if runner.sha_bytes(payload) != terminal["stored_object_sha256"]:
        raise AuditError(f"successful retry artifact hash mismatch: {artifact}")
    try:
        record_bytes = gzip.decompress(payload)
        record = json.loads(record_bytes)
    except (OSError, json.JSONDecodeError) as exc:
        raise AuditError(f"invalid successful retry artifact: {artifact}") from exc
    if runner.sha_bytes(record_bytes) != terminal["run_record_sha256"]:
        raise AuditError(f"successful retry run-record hash mismatch: {artifact}")
    if record.get("model_cycle_utc") != job["cycle_utc"]:
        raise AuditError(f"successful retry run-record cycle mismatch: {artifact}")
    return {
        "family": job["family"],
        "cycle_utc": job["cycle_utc"],
        "relative_path": artifact.relative_to(retry_root).as_posix(),
        "size_bytes": len(payload),
        "content_sha256": runner.sha_bytes(payload),
        "run_record_sha256": terminal["run_record_sha256"],
    }


def write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(runner.canonical(value))


def build(retry_root: Path, report_root: Path) -> dict[str, Any]:
    runner.validate_reviewed_package(runner.DEFAULT_REMEDIATION)
    jobs = runner.load_jobs(
        runner.DEFAULT_REMEDIATION, sorted(runner.FAMILY_SPECS)
    )
    attempts_path = retry_root / "retry_attempts.jsonl"
    attempts = runner.latest_attempts(attempts_path)
    expected = {(row["family"], row["cycle_utc"]): row for row in jobs}
    if set(attempts) != set(expected):
        raise AuditError(
            f"retry identity reconciliation failed: expected={len(expected)} "
            f"observed={len(attempts)}"
        )
    recovered = []
    outcomes: dict[str, Counter] = defaultdict(Counter)
    terminal_statuses: dict[str, Counter] = defaultdict(Counter)
    remaining_rows = []
    for identity in sorted(expected):
        job, attempt = expected[identity], attempts[identity]
        if attempt.get("retry_job_sha256") != runner.sha_bytes(
            runner.canonical(job)
        ):
            raise AuditError(f"retry job hash mismatch: {identity}")
        recovered_item = validate_terminal(retry_root, job, attempt)
        outcome = attempt["outcome"]
        outcomes[job["family"]][outcome] += 1
        terminal = attempt.get("collector_terminal") or {}
        if terminal:
            terminal_statuses[job["family"]][terminal["status"]] += 1
        if recovered_item:
            recovered.append(recovered_item)
        else:
            remaining_rows.append(
                {
                    "family": job["family"],
                    "cycle_utc": job["cycle_utc"],
                    "prior_status": job["final_status"],
                    "retry_outcome": outcome,
                    "retry_terminal_status": terminal.get("status"),
                    "retry_missing_reason": terminal.get("missing_reason", ""),
                    "probe_response_status": (
                        attempt.get("probe") or {}
                    ).get("response_status"),
                    "retry_job_sha256": attempt["retry_job_sha256"],
                }
            )

    for cycle in sorted(
        {
            cycle
            for family, cycle in expected
            if family.startswith("hrrr_")
        }
    ):
        temp = attempts.get(("hrrr_temp_v1", cycle))
        supp = attempts.get(("hrrr_supp_v1", cycle))
        if temp and supp and probe_identity(temp.get("probe")) != probe_identity(
            supp.get("probe")
        ):
            raise AuditError(f"shared HRRR probe evidence differs: {cycle}")

    files = []
    for path in sorted(retry_root.rglob("*")):
        if (
            path.is_file()
            and not path.name.endswith(".tmp")
            and path.name != "publication_manifest.json"
        ):
            files.append(
                {
                    "relative_path": path.relative_to(retry_root).as_posix(),
                    "size_bytes": path.stat().st_size,
                    "content_sha256": runner.sha_file(path),
                }
            )
    inventory = {
        "schema_version": 1,
        "package_id": "intraday_probability_source_gap_retries_v1",
        "source_remediation_build_manifest_sha256": runner.sha_file(
            runner.DEFAULT_REMEDIATION / "build_manifest.json"
        ),
        "retry_runner_sha256": runner.sha_file(
            ROOT
            / "scripts/research/"
            "run_intraday_probability_source_targeted_retries_v1.py"
        ),
        "retry_attempt_count": len(attempts),
        "recovered_cycle_count": len(recovered),
        "remaining_non_ok_count": len(remaining_rows),
        "files": files,
    }
    inventory["inventory_sha256"] = runner.sha_bytes(runner.canonical(inventory))
    write_json(retry_root / "publication_manifest.json", inventory)

    report_root.mkdir(parents=True, exist_ok=True)
    write_json(report_root / "recovered_cycles.json", recovered)
    write_json(report_root / "remaining_non_ok_cycles.json", remaining_rows)
    receipt_path = report_root / "gcs_publication_receipt.json"
    receipt = (
        json.loads(receipt_path.read_text(encoding="utf-8"))
        if receipt_path.is_file()
        else None
    )
    publication_sha = runner.sha_file(retry_root / "publication_manifest.json")
    if receipt and receipt.get("publication_manifest_sha256") != publication_sha:
        raise AuditError("GCS publication receipt binds a different manifest")
    summary = {
        "schema_version": 1,
        "verdict": (
            "targeted_retry_execution_complete_and_generation_pinned; "
            "canonical_checkpoint_integration_and_remaining_source_gaps_keep_launch_NO_GO"
            if receipt
            else "targeted_retry_execution_complete; recovered_outputs_require_immutable_cloud_publication_before_launch_use"
        ),
        "reviewed_job_count": len(jobs),
        "recovered_cycle_count": len(recovered),
        "remaining_non_ok_count": len(remaining_rows),
        "outcomes_by_family": {
            family: dict(sorted(counts.items()))
            for family, counts in sorted(outcomes.items())
        },
        "retry_terminal_statuses_by_family": {
            family: dict(sorted(counts.items()))
            for family, counts in sorted(terminal_statuses.items())
        },
        "retry_attempts_size_bytes": attempts_path.stat().st_size,
        "retry_attempts_sha256": runner.sha_file(attempts_path),
        "publication_manifest_size_bytes": (
            retry_root / "publication_manifest.json"
        ).stat().st_size,
        "publication_manifest_sha256": publication_sha,
        "gcs_publication_receipt_sha256": (
            runner.sha_file(receipt_path) if receipt else None
        ),
        "gcs_prefix": receipt.get("gcs_prefix") if receipt else None,
        "hrrr_shared_probe_count": len(
            {
                cycle
                for family, cycle in expected
                if family == "hrrr_temp_v1"
                and ("hrrr_supp_v1", cycle) in attempts
            }
        ),
    }
    write_json(report_root / "summary.json", summary)
    return summary


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--retry-root", type=Path, default=DEFAULT_RETRY_ROOT)
    parser.add_argument("--report-root", type=Path, default=DEFAULT_REPORT_ROOT)
    args = parser.parse_args(argv)
    try:
        summary = build(args.retry_root.resolve(), args.report_root.resolve())
    except (AuditError, runner.RetryError, OSError, json.JSONDecodeError) as exc:
        print(f"FAIL-CLOSED: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(summary, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
