"""Fail-closed final audit/report for the expanded 2026 Kalshi weather archive."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from typing import Any


SCHEMA_VERSION = 1
BASELINE = {
    "raw_rows": 14_847_431,
    "raw_station_dates": 3_156,
    "raw_calendar_dates": 184,
    "evaluable_station_dates": 3_126,
    "evaluable_calendar_dates": 182,
    "latest_raw_date": "2026-07-03",
}
AGE_MINUTES = (0, 1, 2, 5, 10, 15, 30, 60)


def sha256_file(path: Path, block: int = 8 * 1024 * 1024) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while True:
            chunk = handle.read(block)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest()


def stable_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    temporary.replace(path)


def read_json(path: Path) -> dict[str, Any]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError(f"expected JSON object: {path}")
    return payload


def require_equal(label: str, left: Any, right: Any) -> None:
    if left != right:
        raise ValueError(f"{label} mismatch: {left!r} != {right!r}")


def verify_normalized_partitions(manifest: dict[str, Any]) -> dict[str, Any]:
    partitions = manifest.get("normalized_partitions")
    if not isinstance(partitions, list) or len(partitions) != 19:
        raise ValueError(f"expected 19 normalized partitions, got {len(partitions) if isinstance(partitions, list) else None}")
    verified: list[dict[str, Any]] = []
    total_bytes = 0
    total_rows = 0
    seen_series: set[str] = set()
    for item in partitions:
        if not isinstance(item, dict):
            raise ValueError("malformed normalized partition entry")
        series = str(item.get("series_ticker") or "")
        if not series or series in seen_series:
            raise ValueError(f"missing/duplicate normalized series: {series!r}")
        seen_series.add(series)
        path = Path(str(item.get("normalized_path") or "")).resolve()
        if not path.exists():
            raise FileNotFoundError(path)
        actual_bytes = path.stat().st_size
        actual_sha = sha256_file(path)
        require_equal(f"normalized bytes {series}", actual_bytes, int(item.get("normalized_bytes", -1)))
        require_equal(f"normalized SHA-256 {series}", actual_sha, str(item.get("normalized_sha256") or ""))
        rows = int(item.get("row_count", -1))
        if rows < 0:
            raise ValueError(f"invalid normalized row_count for {series}")
        total_bytes += actual_bytes
        total_rows += rows
        verified.append(
            {
                "series_ticker": series,
                "path": str(path),
                "rows": rows,
                "bytes": actual_bytes,
                "sha256": actual_sha,
            }
        )
    require_equal("normalized total_rows", total_rows, int(manifest.get("total_rows", -1)))
    detail = manifest.get("decision_bucket_match_detail")
    if not isinstance(detail, dict):
        raise ValueError("normalized manifest missing decision_bucket_match_detail")
    detail_path = Path(str(detail.get("path") or "")).resolve()
    if not detail_path.exists():
        raise FileNotFoundError(detail_path)
    detail_sha = sha256_file(detail_path)
    require_equal("decision detail SHA-256", detail_sha, str(detail.get("sha256") or ""))
    require_equal("decision detail bytes", detail_path.stat().st_size, int(detail.get("bytes", -1)))
    return {
        "partition_count": len(verified),
        "partitions": verified,
        "total_rows": total_rows,
        "total_bytes": total_bytes,
        "decision_bucket_match_detail": {
            "path": str(detail_path),
            "rows": int(detail.get("rows", -1)),
            "bytes": detail_path.stat().st_size,
            "sha256": detail_sha,
        },
    }


def raw_store_inventory(collector_dir: Path) -> dict[str, Any]:
    raw_root = collector_dir.resolve() / "raw" / "sha256"
    files = sorted(raw_root.glob("*.json")) if raw_root.exists() else []
    return {
        "path": str(raw_root),
        "canonical_json_payload_objects": len(files),
        "bytes": sum(path.stat().st_size for path in files),
        "hash_semantics": "SHA-256 of canonical JSON serialization of parsed API payload; not original HTTP wire bytes",
    }


def causal_coverage(missingness: dict[str, Any]) -> dict[str, Any]:
    evaluable = missingness.get("settlement_evaluable")
    if not isinstance(evaluable, dict):
        raise ValueError("missingness missing settlement_evaluable block")
    denominator = int(evaluable.get("decision_buckets", -1))
    if denominator <= 0:
        raise ValueError("invalid settlement-evaluable decision bucket count")
    totals = evaluable.get("causal_decision_bucket_totals")
    if not isinstance(totals, dict):
        raise ValueError("missing settlement-evaluable causal totals")
    out: dict[str, Any] = {}
    for minutes in AGE_MINUTES:
        key = f"causal_6c_age_le_{minutes}m_buckets"
        count = int(totals.get(key, -1))
        if count < 0 or count > denominator:
            raise ValueError(f"invalid causal count {key}={count} denominator={denominator}")
        out[f"le_{minutes}m"] = {
            "decision_buckets": count,
            "total_decision_buckets": denominator,
            "fraction": count / denominator,
            "percent": 100.0 * count / denominator,
        }
    return out


def write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(text.rstrip() + "\n", encoding="utf-8", newline="\n")
    temporary.replace(path)


def render_report(audit: dict[str, Any]) -> str:
    coverage = audit["expanded_coverage"]
    collection = audit["collection"]
    power = audit["power"]
    causal = audit["causal_coverage"]
    lines = [
        "# Kalshi Calendar Coverage Expansion V2 — Final Audit",
        "",
        f"**Verdict: {audit['verdict']}**",
        "",
        "## Expanded calendar",
        "",
        f"- Calendar scope: `{collection['start_date']}` through `{collection['end_date']}`.",
        f"- Terminal targets: **{collection['terminal_targets']:,} / {collection['expected_targets']:,}**; unexamined/retryable: **0**.",
        f"- Accepted station-dates: **{collection['accepted_targets']:,}**; genuine no-market: **{collection['genuine_no_market_targets']:,}**.",
        f"- Terminal conflict/failure counts: `{json.dumps(collection['terminal_conflict_or_failure_counts'], sort_keys=True)}`.",
        f"- Expanded raw station-dates: **{coverage['raw_station_dates']:,}** across **{coverage['raw_calendar_dates']:,}** calendar dates.",
        f"- Settlement-evaluable station-dates: **{coverage['evaluable_station_dates']:,}** across **{coverage['evaluable_calendar_dates']:,}** calendar dates.",
        f"- Latest expanded market date: **{coverage['latest_event_date']}**.",
        "",
        "## Causal six-contract quote coverage",
        "",
        "Coverage is computed only on settlement-evaluable station-dates over the full 96-bucket local-day diagnostic surface.",
        "",
        "| Max quote age | Complete buckets | Coverage |",
        "|---:|---:|---:|",
    ]
    for minutes in AGE_MINUTES:
        row = causal[f"le_{minutes}m"]
        label = "exact" if minutes == 0 else f"≤{minutes}m"
        lines.append(f"| {label} | {row['decision_buckets']:,} / {row['total_decision_buckets']:,} | {row['percent']:.2f}% |")
    lines.extend(
        [
            "",
            "## Planning-only power update",
            "",
            f"- Inferential N: **{power['effective_calendar_date_sample_size']} calendar dates**.",
            f"- Central absolute RPS MDE: **{power['central']['absolute_rps_mde']:.9f}**.",
            f"- Central relative RPS MDE: **{power['central']['relative_rps_mde_percent']:.2f}%**.",
            "- No predictive model was fit or rescored; the paired-loss SD, reference market RPS, alpha, and target power remain frozen from the prior no-fit feasibility audit.",
            "",
            "## Provenance and fail-closed gates",
            "",
            "- Terminal JSON files are canonically reconstructed and SHA-bound to `COLLECTION_MANIFEST.json` before summary/materialization/validation.",
            "- `EXPANDED_SOURCE_MANIFEST.json` is independently cross-bound to the 19 active CSV bytes, row counts, and source paths.",
            "- Every normalized Parquet partition and the exact decision-bucket detail artifact is rehashed from disk in this final audit.",
            "- Non-accepted settlement terminals are forced non-evaluable in the derived archive; genuine no-market targets are absent from coverage.",
            "- Collector raw-object hashes refer to canonical JSON payload bytes, not the original HTTP wire encoding.",
            "",
            "## Storage",
            "",
            f"- Expanded CSV rows: **{audit['storage']['expanded_source']['rows']:,}**, bytes: **{audit['storage']['expanded_source']['bytes']:,}**.",
            f"- Normalized rows: **{audit['storage']['normalized']['total_rows']:,}**, partition bytes: **{audit['storage']['normalized']['total_bytes']:,}**.",
            f"- Preserved API JSON payload objects: **{audit['storage']['collector_raw_store']['canonical_json_payload_objects']:,}**, bytes: **{audit['storage']['collector_raw_store']['bytes']:,}**.",
            "",
            "Machine-readable evidence is in `FINAL_AUDIT.json`; `OUTPUT_HASHES.json` binds the tracked report artifacts and source manifests.",
        ]
    )
    return "\n".join(lines)


def render_handoff(audit: dict[str, Any]) -> str:
    collection = audit["collection"]
    coverage = audit["expanded_coverage"]
    power = audit["power"]
    return "\n".join(
        [
            "# Kalshi Calendar Coverage Expansion V2 — Handoff",
            "",
            f"Final audit verdict: **{audit['verdict']}**.",
            "",
            "## Frozen result",
            "",
            f"- Scope: {collection['start_date']} through {collection['end_date']}.",
            f"- Terminal targets: {collection['terminal_targets']} / {collection['expected_targets']}.",
            f"- Raw station-dates: {coverage['raw_station_dates']}; evaluable station-dates: {coverage['evaluable_station_dates']}.",
            f"- Raw calendar dates: {coverage['raw_calendar_dates']}; evaluable calendar dates: {coverage['evaluable_calendar_dates']}.",
            f"- Latest expanded event date: {coverage['latest_event_date']}.",
            f"- Central planning MDE: {power['central']['absolute_rps_mde']:.12f} RPS ({power['central']['relative_rps_mde_percent']:.4f}% relative).",
            "",
            "## Reproduction order",
            "",
            "1. Run the resumable collector to a complete `COLLECTION_MANIFEST.json` with zero missing/unexamined targets.",
            "2. Run `summarize_kalshi_weather_calendar_backfill_v1.py` into this report directory.",
            "3. Run `materialize_expanded_kalshi_weather_archive_v1.py` into the external expanded CSV root.",
            "4. Run `kalshi_calendar_coverage_expansion_v1.py` against the expanded CSV root and its source manifest.",
            "5. Run `validate_expanded_kalshi_weather_archive_v1.py`; it must PASS.",
            "6. Run `update_kalshi_calendar_power_v1.py` with that PASS validation.",
            "7. Run `finalize_kalshi_calendar_coverage_expansion_v2.py` to independently rehash the final chain and write these artifacts.",
            "",
            "Do not substitute future candles for missing causal quotes, synthesize no-market dates, or use weather outcomes to alter market inclusion.",
        ]
    )


def run(collector_dir: Path, expanded_source_manifest: Path, report_dir: Path) -> dict[str, Any]:
    collector_dir = collector_dir.resolve()
    expanded_source_manifest = expanded_source_manifest.resolve()
    report_dir = report_dir.resolve()
    collection_summary_path = report_dir / "COLLECTION_SUMMARY.json"
    validation_path = report_dir / "EXPANDED_ARCHIVE_VALIDATION.json"
    power_path = report_dir / "POWER_UPDATE.json"
    missingness_path = report_dir / "MISSINGNESS_AND_CONFLICTS.json"
    source_inventory_path = report_dir / "SOURCE_INVENTORY.json"
    normalized_manifest_path = report_dir / "NORMALIZED_DATASET_MANIFEST.json"

    collection = read_json(collection_summary_path)
    validation = read_json(validation_path)
    power = read_json(power_path)
    missingness = read_json(missingness_path)
    source_inventory = read_json(source_inventory_path)
    normalized_manifest = read_json(normalized_manifest_path)
    expanded_manifest = read_json(expanded_source_manifest)

    if validation.get("verdict") != "PASS" or validation.get("errors"):
        raise ValueError("expanded archive validator must PASS with zero errors")
    if int(collection.get("unexamined_or_retryable_count", -1)) != 0:
        raise ValueError("collection summary contains unexamined/retryable targets")
    require_equal("collection terminal/expected", int(collection["terminal_target_count"]), int(collection["expected_target_count"]))
    require_equal(
        "collection manifest hash",
        collection.get("source_collection_manifest", {}).get("sha256"),
        validation.get("inputs", {}).get("collection_manifest_sha256"),
    )
    require_equal(
        "expanded source manifest hash",
        sha256_file(expanded_source_manifest),
        validation.get("inputs", {}).get("expanded_source_manifest_sha256"),
    )
    require_equal("power validation hash", power.get("input", {}).get("validation_sha256"), sha256_file(validation_path))
    require_equal("power missingness hash", power.get("input", {}).get("missingness_sha256"), sha256_file(missingness_path))
    require_equal(
        "power coverage hash",
        power.get("input", {}).get("validated_coverage_csv_sha256"),
        validation.get("inputs", {}).get("coverage_csv_sha256"),
    )
    require_equal(
        "power normalized manifest hash",
        power.get("input", {}).get("validated_normalized_dataset_manifest_sha256"),
        sha256_file(normalized_manifest_path),
    )

    validation_coverage = validation["expanded_coverage"]
    inventory_coverage = source_inventory["coverage"]
    evaluable = missingness["settlement_evaluable"]
    require_equal("raw station dates", int(inventory_coverage["unique_station_dates"]), int(validation_coverage["raw_station_dates"]))
    require_equal("raw calendar dates", int(inventory_coverage["unique_calendar_dates"]), int(validation_coverage["raw_calendar_dates"]))
    require_equal("evaluable station dates", int(evaluable["station_dates"]), int(validation_coverage["evaluable_station_dates"]))
    require_equal("evaluable calendar dates", int(evaluable["calendar_dates"]), int(validation_coverage["evaluable_calendar_dates"]))
    require_equal("power calendar N", int(power["effective_calendar_date_sample_size"]), int(evaluable["calendar_dates"]))
    require_equal("power station dates", int(power["settlement_evaluable_station_dates"]), int(evaluable["station_dates"]))

    normalized = verify_normalized_partitions(normalized_manifest)
    expanded_totals = expanded_manifest.get("totals")
    if not isinstance(expanded_totals, dict):
        raise ValueError("expanded source manifest missing totals")
    expanded_rows = int(expanded_totals.get("output_rows", -1))
    expanded_bytes = int(expanded_totals.get("output_bytes", -1))
    require_equal("expanded/normalized row total", expanded_rows, normalized["total_rows"])

    coverage = {
        "raw_station_dates": int(validation_coverage["raw_station_dates"]),
        "raw_calendar_dates": int(validation_coverage["raw_calendar_dates"]),
        "evaluable_station_dates": int(validation_coverage["evaluable_station_dates"]),
        "evaluable_calendar_dates": int(validation_coverage["evaluable_calendar_dates"]),
        "station_count": int(validation_coverage["station_count"]),
        "earliest_event_date": str(inventory_coverage["earliest_event_date"]),
        "latest_event_date": str(inventory_coverage["latest_event_date"]),
        "raw_station_date_delta_vs_baseline": int(validation_coverage["raw_station_dates"]) - BASELINE["raw_station_dates"],
        "raw_calendar_date_delta_vs_baseline": int(validation_coverage["raw_calendar_dates"]) - BASELINE["raw_calendar_dates"],
        "evaluable_station_date_delta_vs_baseline": int(validation_coverage["evaluable_station_dates"]) - BASELINE["evaluable_station_dates"],
        "evaluable_calendar_date_delta_vs_baseline": int(validation_coverage["evaluable_calendar_dates"]) - BASELINE["evaluable_calendar_dates"],
    }
    collection_audit = {
        "start_date": str(collection["start_date"]),
        "end_date": str(collection["end_date"]),
        "expected_targets": int(collection["expected_target_count"]),
        "terminal_targets": int(collection["terminal_target_count"]),
        "accepted_targets": int(collection["accepted_target_count"]),
        "genuine_no_market_targets": int(collection["genuine_no_market_target_count"]),
        "market_present_targets": int(collection["market_present_target_count"]),
        "terminal_status_counts": collection["terminal_status_counts"],
        "terminal_conflict_or_failure_counts": collection["terminal_conflict_or_failure_counts"],
        "api_candle_rows_acquired": int(collection["api_candle_rows_acquired"]),
        "api_chunk_count": int(collection["api_chunk_count"]),
    }
    causal = causal_coverage(missingness)
    audit = {
        "schema_version": SCHEMA_VERSION,
        "verdict": "PASS",
        "baseline": BASELINE,
        "collection": collection_audit,
        "expanded_coverage": coverage,
        "causal_coverage": causal,
        "power": power,
        "storage": {
            "collector_raw_store": raw_store_inventory(collector_dir),
            "expanded_source": {
                "path": str(Path(str(expanded_manifest["output_dir"])).resolve()),
                "rows": expanded_rows,
                "bytes": expanded_bytes,
                "manifest_path": str(expanded_source_manifest),
                "manifest_sha256": sha256_file(expanded_source_manifest),
            },
            "normalized": normalized,
        },
        "provenance": {
            "collection_summary": {"path": str(collection_summary_path), "sha256": sha256_file(collection_summary_path)},
            "validation": {"path": str(validation_path), "sha256": sha256_file(validation_path)},
            "missingness": {"path": str(missingness_path), "sha256": sha256_file(missingness_path)},
            "source_inventory": {"path": str(source_inventory_path), "sha256": sha256_file(source_inventory_path)},
            "normalized_manifest": {"path": str(normalized_manifest_path), "sha256": sha256_file(normalized_manifest_path)},
            "power_update": {"path": str(power_path), "sha256": sha256_file(power_path)},
        },
    }

    final_audit_path = report_dir / "FINAL_AUDIT.json"
    report_path = report_dir / "REPORT.md"
    handoff_path = report_dir / "HANDOFF.md"
    stable_json(final_audit_path, audit)
    write_text(report_path, render_report(audit))
    write_text(handoff_path, render_handoff(audit))

    hash_paths = [
        collection_summary_path,
        report_dir / "COLLECTION_LEDGER.csv",
        report_dir / "COVERAGE_BY_STATION_DATE.csv",
        report_dir / "COVERAGE_BY_LOCAL_DECISION_BUCKET.csv",
        report_dir / "FORWARD_DELAY_STRATA.csv",
        missingness_path,
        source_inventory_path,
        normalized_manifest_path,
        validation_path,
        power_path,
        final_audit_path,
        report_path,
        handoff_path,
        expanded_source_manifest,
    ]
    artifacts: dict[str, Any] = {}
    for path in hash_paths:
        if path.exists():
            artifacts[str(path)] = {"bytes": path.stat().st_size, "sha256": sha256_file(path)}
    hash_register = {
        "schema_version": SCHEMA_VERSION,
        "note": "Hash register excludes itself. Bulk normalized partitions are independently verified in FINAL_AUDIT.json.",
        "artifacts": dict(sorted(artifacts.items())),
    }
    stable_json(report_dir / "OUTPUT_HASHES.json", hash_register)
    return audit


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--collector-dir", type=Path, required=True)
    parser.add_argument("--expanded-source-manifest", type=Path, required=True)
    parser.add_argument("--report-dir", type=Path, required=True)
    return parser.parse_args()


if __name__ == "__main__":
    args = parse_args()
    print(
        json.dumps(
            run(args.collector_dir, args.expanded_source_manifest, args.report_dir),
            indent=2,
            sort_keys=True,
        )
    )
