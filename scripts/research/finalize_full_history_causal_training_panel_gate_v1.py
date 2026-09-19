"""Finalize the Stage-1 causal-panel gate without fitting or scoring a model.

The frozen NCEI ledger is the observation-lineage authority.  A later change at
the live NCEI endpoint is useful diagnostic evidence, but it is not allowed to
invalidate an independently preserved, byte-identical copy of the frozen raw
objects.  This finalizer therefore proves the preserved archive first and keeps
current-upstream drift separate from the strict reconstruction verdict.
"""

from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import json
from collections import defaultdict
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[2]
C1_STATIONS = ("KATL", "KAUS", "KBOS", "KDEN", "KLAX", "KMSY", "KPHX", "KSEA")
PRODUCTS = ("page2", "five_minute")
FROZEN_START_MONTH = "2018-07"
FROZEN_END_MONTH = "2026-06"


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def latest_terminal(path: Path) -> dict[tuple[str, str, str], dict[str, Any]]:
    latest: dict[tuple[str, str, str], dict[str, Any]] = {}
    with path.open("r", encoding="utf-8") as handle:
        for line in handle:
            if not line.strip():
                continue
            row = json.loads(line)
            key = (str(row["station"]), str(row["target_month"]), str(row["product"]))
            latest[key] = row
    return latest


def frozen_statuses(audit: dict[str, Any]) -> dict[tuple[str, str, str], str]:
    gaps = {
        (str(row["station"]), str(row["target_month"]), str(row["product"])): str(row["status"])
        for row in audit["coverage"]["gaps"]
    }
    result: dict[tuple[str, str, str], str] = {}
    for station in C1_STATIONS:
        for year in range(2018, 2027):
            for month in range(1, 13):
                value = f"{year:04d}-{month:02d}"
                if value < FROZEN_START_MONTH or value > FROZEN_END_MONTH:
                    continue
                for product in PRODUCTS:
                    key = (station, value, product)
                    result[key] = gaps.get(key, "ok")
    return result


def _safe_stored_path(root: Path, relative: str) -> Path:
    if not relative:
        raise ValueError("accepted ok row is missing stored_object_path")
    root_resolved = root.resolve()
    candidate = (root / relative).resolve()
    try:
        candidate.relative_to(root_resolved)
    except ValueError as exc:
        raise ValueError(f"stored object escapes preserved archive: {relative}") from exc
    return candidate


def verify_preserved_archive(
    preserved_root: Path,
    frozen_audit: dict[str, Any],
) -> dict[str, Any]:
    """Fail closed unless the frozen C1 temperature surface is byte-identical.

    Verification is deliberately bounded to the accepted history window and to
    the Page-2/five-minute products consumed by the C1 temperature surface.  For
    every frozen ``ok`` key we re-read the physical compressed object and verify
    both its byte count and SHA-256 against the terminal ledger.
    """

    errors: list[str] = []
    terminal_path = preserved_root / "terminal_records.jsonl"
    manifest_path = preserved_root / "manifest.json"
    if not terminal_path.is_file():
        return {"passed": False, "errors": [f"missing preserved terminal ledger: {terminal_path}"]}
    if not manifest_path.is_file():
        return {"passed": False, "errors": [f"missing preserved recovery manifest: {manifest_path}"]}

    surface = frozen_audit.get("surface", {})
    if surface.get("history_start_month") != FROZEN_START_MONTH:
        errors.append("frozen audit history_start_month is not 2018-07")
    if surface.get("history_end_month") != FROZEN_END_MONTH:
        errors.append("frozen audit history_end_month is not 2026-06")

    actual_terminal_sha = sha256_file(terminal_path)
    recovery_manifest = load_json(manifest_path)
    manifest_terminal_sha = str(recovery_manifest.get("terminal_records_sha256", ""))
    frozen_terminal_sha = str(frozen_audit.get("ledger", {}).get("sha256", ""))
    if not manifest_terminal_sha:
        errors.append("recovery manifest lacks terminal_records_sha256")
    if not frozen_terminal_sha:
        errors.append("frozen audit lacks ledger.sha256")
    if not (
        actual_terminal_sha
        and actual_terminal_sha == manifest_terminal_sha == frozen_terminal_sha
    ):
        errors.append(
            "terminal ledger identity mismatch: "
            f"preserved={actual_terminal_sha} manifest={manifest_terminal_sha} frozen={frozen_terminal_sha}"
        )

    frozen = frozen_statuses(frozen_audit)
    preserved = latest_terminal(terminal_path)
    expected_key_count = len(C1_STATIONS) * 96 * len(PRODUCTS)
    if len(frozen) != expected_key_count:
        errors.append(f"frozen C1 surface key count {len(frozen)} != {expected_key_count}")

    ok_objects_verified = 0
    ok_stored_bytes_verified = 0
    explicit_gap_keys_verified = 0
    for key, frozen_status in sorted(frozen.items()):
        station, month, product = key
        if not (FROZEN_START_MONTH <= month <= FROZEN_END_MONTH):
            errors.append(f"frozen key escaped accepted history: {key}")
            continue
        row = preserved.get(key)
        if row is None:
            errors.append(f"preserved terminal ledger missing frozen C1 key: {key}")
            continue
        preserved_status = str(row.get("status", "unresolved"))
        if preserved_status != frozen_status:
            errors.append(
                f"preserved/frozen status mismatch {key}: preserved={preserved_status} frozen={frozen_status}"
            )
            continue
        if frozen_status != "ok":
            explicit_gap_keys_verified += 1
            continue

        try:
            stored = _safe_stored_path(preserved_root, str(row.get("stored_object_path", "")))
        except ValueError as exc:
            errors.append(f"{key}: {exc}")
            continue
        if not stored.is_file():
            errors.append(f"{key}: preserved stored object missing: {stored}")
            continue
        actual_bytes = stored.stat().st_size
        expected_bytes = int(row.get("stored_object_bytes", -1))
        if actual_bytes != expected_bytes:
            errors.append(f"{key}: stored bytes {actual_bytes} != ledger {expected_bytes}")
            continue
        actual_sha = sha256_file(stored)
        expected_sha = str(row.get("stored_object_sha256", ""))
        if not expected_sha or actual_sha != expected_sha:
            errors.append(f"{key}: stored SHA-256 {actual_sha} != ledger {expected_sha}")
            continue
        ok_objects_verified += 1
        ok_stored_bytes_verified += actual_bytes

    return {
        "passed": not errors,
        "errors": errors,
        "history_start_month": FROZEN_START_MONTH,
        "history_end_month": FROZEN_END_MONTH,
        "c1_stations": list(C1_STATIONS),
        "products": list(PRODUCTS),
        "expected_c1_station_product_month_keys": expected_key_count,
        "ok_objects_physically_verified": ok_objects_verified,
        "ok_stored_bytes_physically_verified": ok_stored_bytes_verified,
        "explicit_gap_keys_verified": explicit_gap_keys_verified,
        "terminal_records_sha256": actual_terminal_sha,
        "recovery_manifest_terminal_records_sha256": manifest_terminal_sha,
        "frozen_audit_terminal_records_sha256": frozen_terminal_sha,
        "manifest_sha256": sha256_file(manifest_path),
    }


def load_prerequisite_audits(paths: list[Path]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Return (evidence, blockers); only explicit PASS verdicts clear this input."""

    evidence: list[dict[str, Any]] = []
    blockers: list[dict[str, Any]] = []
    for path in paths:
        item: dict[str, Any] = {"path": path.as_posix()}
        try:
            payload = load_json(path)
            item["sha256"] = sha256_file(path)
            item["verdict"] = str(payload.get("verdict", "MISSING_VERDICT"))
        except (OSError, json.JSONDecodeError) as exc:
            item["verdict"] = "UNREADABLE"
            item["error"] = str(exc)
        evidence.append(item)
        if item["verdict"] != "PASS":
            blockers.append(item)
    return evidence, blockers


def accepted_overlap_counts(root: Path) -> dict[tuple[str, str], int]:
    counts: dict[tuple[str, str], int] = defaultdict(int)
    for station in C1_STATIONS:
        path = root / station / "training_view.csv.gz"
        if not path.is_file():
            raise FileNotFoundError(path)
        with gzip.open(path, "rt", encoding="utf-8", newline="") as handle:
            for row in csv.DictReader(handle):
                counts[(station, str(row["event_local_date"])[:7])] += 1
    return dict(counts)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--recovery-root",
        type=Path,
        required=True,
        help="preserved immutable NCEI archive whose manifest is bound to the frozen ledger",
    )
    parser.add_argument(
        "--current-upstream-root",
        type=Path,
        help="optional fresh/live recovery used only to report upstream drift; never substitutes for preserved bytes",
    )
    parser.add_argument("--frozen-observation-audit", type=Path, required=True)
    parser.add_argument("--accepted-overlap-root", type=Path, required=True)
    parser.add_argument("--accepted-overlap-index", type=Path, required=True)
    parser.add_argument(
        "--prerequisite-audit",
        type=Path,
        action="append",
        default=[],
        help="optional additional Stage-1 gate evidence; every supplied audit must have verdict PASS",
    )
    parser.add_argument("--report-dir", type=Path, default=ROOT / "reports/research/full_history_causal_training_panel_v1")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    frozen_audit = load_json(args.frozen_observation_audit)
    frozen = frozen_statuses(frozen_audit)
    overlap_counts = accepted_overlap_counts(args.accepted_overlap_root)
    preserved_lineage = verify_preserved_archive(args.recovery_root, frozen_audit)
    prerequisite_evidence, prerequisite_blockers = load_prerequisite_audits(args.prerequisite_audit)

    # Current/live upstream state is explicitly diagnostic.  It can explain why
    # a fresh download differs from the accepted experiment, but it cannot erase
    # byte-identical preserved evidence from the frozen run.
    diagnostic_root = args.current_upstream_root or args.recovery_root
    diagnostic_terminal_path = diagnostic_root / "terminal_records.jsonl"
    latest = latest_terminal(diagnostic_terminal_path)

    current_temp_gaps: list[dict[str, Any]] = []
    for station in C1_STATIONS:
        months = sorted({
            key[1]
            for key in latest
            if key[0] == station and FROZEN_START_MONTH <= key[1] <= FROZEN_END_MONTH
        })
        for month in months:
            statuses = {
                product: str(latest.get((station, month, product), {}).get("status", "unresolved"))
                for product in PRODUCTS
            }
            if all(status != "ok" for status in statuses.values()):
                current_temp_gaps.append({
                    "station": station,
                    "month": month,
                    "page2_status": statuses["page2"],
                    "five_minute_status": statuses["five_minute"],
                    "accepted_overlap_rows": overlap_counts.get((station, month), 0),
                })

    source_drift: list[dict[str, Any]] = []
    for key, row in sorted(latest.items()):
        station, month, product = key
        if (
            station not in C1_STATIONS
            or product not in PRODUCTS
            or month < FROZEN_START_MONTH
            or month > FROZEN_END_MONTH
        ):
            continue
        current = str(row.get("status", "unresolved"))
        before = frozen.get(key, "outside_frozen_surface")
        if current != before:
            source_drift.append({
                "station": station,
                "month": month,
                "product": product,
                "frozen_status": before,
                "current_status": current,
                "current_reason": str(row.get("missing_reason", "")),
                "accepted_overlap_rows": overlap_counts.get((station, month), 0),
            })

    current_upstream_overlap_drift = [
        row for row in source_drift
        if row["month"] >= "2025-09" and row["month"] <= "2026-06" and row["accepted_overlap_rows"] > 0
    ]
    current_upstream_drift_rows = sum(
        overlap_counts.get((station, month), 0)
        for station, month in sorted({(r["station"], r["month"]) for r in current_upstream_overlap_drift})
    )
    accepted_index_sha = sha256_file(args.accepted_overlap_index)
    strict_lineage_pass = bool(preserved_lineage["passed"])
    final_pass = strict_lineage_pass and not prerequisite_blockers

    overlap = {
        "schema_version": 1,
        "verdict": "PASS" if strict_lineage_pass else "BLOCKED_PRESERVED_LINEAGE",
        "accepted_overlap_index": {
            "path": args.accepted_overlap_index.as_posix(),
            "sha256": accepted_index_sha,
        },
        "accepted_c1_commit": "b9ccf78fa2fded18f93a5b52b5745b8fbee17ed8",
        "accepted_overlap_station_count": 8,
        "accepted_overlap_total_rows": sum(overlap_counts.values()),
        "preserved_strict_reconstruction": preserved_lineage,
        "current_upstream_diagnostic_root": diagnostic_root.as_posix(),
        "current_upstream_raw_source_drift_affecting_overlap": current_upstream_overlap_drift,
        "current_upstream_affected_station_month_count": len({
            (r["station"], r["month"]) for r in current_upstream_overlap_drift
        }),
        "current_upstream_accepted_rows_in_affected_station_months": current_upstream_drift_rows,
        "explanation": (
            "Current NCEI endpoint drift is retained as diagnostic evidence only. The strict C1 "
            "reconstruction is bound to the frozen terminal ledger and physically re-hashed preserved "
            "raw objects; current upstream state does not replace or invalidate byte-identical preserved lineage."
        ),
        "model_scoring_performed": False,
    }

    panel_manifest = {
        "schema_version": 1,
        "panel_id": "full_history_causal_training_panel_v1",
        "verdict": "PASS" if final_pass else "BLOCKED",
        "stage": 1,
        "model_scoring_performed": False,
        "kalshi_prices_or_payouts_read": False,
        "partitioning_contract": "station/month; resumable verify-before-skip implementation is outside this lineage finalizer",
        "preserved_observation_lineage": preserved_lineage,
        "prerequisite_audits": prerequisite_evidence,
        "prerequisite_blockers": prerequisite_blockers,
        "current_upstream_temperature_source_gap_station_months": current_temp_gaps,
        "current_upstream_source_status_drift_vs_frozen_audit": source_drift,
    }

    final_audit = {
        "schema_version": 1,
        "audit": "full_history_causal_training_panel_v1_stage1_gate",
        "verdict": "PASS" if final_pass else "BLOCKED",
        "stage": 1,
        "model_scoring_allowed": final_pass,
        "model_scoring_performed": False,
        "feature_ablation_allowed": final_pass,
        "kalshi_prices_or_payouts_read": False,
        "checks": {
            "preserved_observation_terminal_identity": "PASS" if strict_lineage_pass else "BLOCKED",
            "preserved_c1_raw_object_identity": "PASS" if strict_lineage_pass else "BLOCKED",
            "frozen_surface_bounds_2018_07_through_2026_06": "PASS" if strict_lineage_pass else "BLOCKED",
            "current_upstream_drift": "DIAGNOSTIC_ONLY",
            "passed_in_prerequisite_audits": "PASS" if not prerequisite_blockers else "BLOCKED",
        },
        "preserved_observation_lineage": preserved_lineage,
        "prerequisite_blockers": prerequisite_blockers,
        "current_upstream_temperature_source_gap_station_month_count": len(current_temp_gaps),
        "current_upstream_drift_station_month_count": len({
            (r["station"], r["month"]) for r in current_upstream_overlap_drift
        }),
        "current_upstream_drift_accepted_rows": current_upstream_drift_rows,
        "blocking_reasons": (
            (["preserved_observation_lineage_not_proven"] if not strict_lineage_pass else [])
            + (["passed_in_prerequisite_audit_not_pass"] if prerequisite_blockers else [])
        ),
    }

    args.report_dir.mkdir(parents=True, exist_ok=True)
    for name, value in (
        ("PANEL_MANIFEST.json", panel_manifest),
        ("OVERLAP_RECONSTRUCTION.json", overlap),
        ("FINAL_PANEL_AUDIT.json", final_audit),
    ):
        path = args.report_dir / name
        path.write_text(json.dumps(value, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    print(json.dumps({
        "verdict": final_audit["verdict"],
        "preserved_lineage_pass": strict_lineage_pass,
        "preserved_ok_objects_physically_verified": preserved_lineage.get("ok_objects_physically_verified", 0),
        "current_upstream_source_drift_count": len(source_drift),
        "current_upstream_drift_station_month_count": final_audit["current_upstream_drift_station_month_count"],
        "prerequisite_blocker_count": len(prerequisite_blockers),
    }, indent=2, sort_keys=True))
    return 0 if final_pass else 2


if __name__ == "__main__":
    raise SystemExit(main())
