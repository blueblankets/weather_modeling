"""Audit immutable NCEI ASOS coverage for the full-history panel V2 surface.

The input terminal ledger is append-only and can contain repeated attempts.
This audit requires exactly one terminal *status* per expected
product/station/month key, verifies every accepted raw object's path, size, and
SHA-256, and publishes explicit source gaps. It never substitutes a station,
product, or month.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path
from typing import Any, Iterable


ROOT = Path(__file__).resolve().parent.parent.parent
DEFAULT_CONFIG = ROOT / "configs/intraday_observation_coverage_v2.json"
DEFAULT_OUTPUT = (
    ROOT
    / "reports/research/intraday_probability_full_history_panel_v2"
    / "OBSERVATION_COVERAGE_AUDIT_V1.json"
)


class AuditError(RuntimeError):
    """Raised when observation coverage or source identity fails closed."""


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()


def canonical_json_bytes(value: Any) -> bytes:
    return (
        json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
        + "\n"
    ).encode("ascii")


def month_values(start: str, end: str) -> list[str]:
    first = datetime.strptime(start, "%Y-%m")
    last = datetime.strptime(end, "%Y-%m")
    if last < first:
        raise AuditError("history_end_month precedes history_start_month")
    values: list[str] = []
    current = first
    while current <= last:
        values.append(current.strftime("%Y-%m"))
        year = current.year + int(current.month == 12)
        month = 1 if current.month == 12 else current.month + 1
        current = current.replace(year=year, month=month)
    return values


def load_jsonl(path: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    with path.open("r", encoding="utf-8") as handle:
        for line_number, line in enumerate(handle, start=1):
            if not line.strip():
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError as exc:
                raise AuditError(f"invalid ledger JSON at line {line_number}") from exc
            if not isinstance(row, dict):
                raise AuditError(f"ledger line {line_number} is not an object")
            rows.append(row)
    return rows


def expected_keys(config: dict[str, Any]) -> list[tuple[str, str, str]]:
    return [
        (product, station, month)
        for product in config["products"]
        for station in config["stations"]
        for month in month_values(
            config["history_start_month"], config["history_end_month"]
        )
    ]


def safe_source_path(root: Path, relative: str) -> Path:
    if not relative:
        raise AuditError("accepted object lacks stored_object_path")
    candidate = (root / relative).resolve()
    try:
        candidate.relative_to(root.resolve())
    except ValueError as exc:
        raise AuditError(f"stored object escapes observation root: {relative}") from exc
    return candidate


def status_count_object(
    selected: Iterable[dict[str, Any]], products: list[str]
) -> dict[str, dict[str, int]]:
    counters: dict[str, Counter[str]] = {product: Counter() for product in products}
    for row in selected:
        counters[str(row["product"])][str(row["status"])] += 1
    return {
        product: dict(sorted(counters[product].items()))
        for product in products
    }


def audit(
    config: dict[str, Any], observation_root: Path, *, verify_bytes: bool = True
) -> dict[str, Any]:
    observation_root = observation_root.resolve()
    ledger_path = observation_root / "terminal_records.jsonl"
    if not ledger_path.is_file():
        raise AuditError(f"terminal ledger not found: {ledger_path}")

    observed_ledger_sha = file_sha256(ledger_path)
    expected_ledger_sha = str(config["accepted_terminal_ledger_sha256"])
    if observed_ledger_sha != expected_ledger_sha:
        raise AuditError(
            "terminal ledger SHA-256 mismatch: "
            f"expected={expected_ledger_sha} observed={observed_ledger_sha}"
        )

    products = [str(item) for item in config["products"]]
    stations = [str(item) for item in config["stations"]]
    months = month_values(
        str(config["history_start_month"]), str(config["history_end_month"])
    )
    product_set = set(products)
    station_set = set(stations)
    month_set = set(months)
    allowed_statuses = set(config["allowed_terminal_statuses"])

    records = load_jsonl(ledger_path)
    grouped: dict[tuple[str, str, str], list[dict[str, Any]]] = defaultdict(list)
    for row in records:
        key = (
            str(row.get("product", "")),
            str(row.get("station", "")),
            str(row.get("target_month", "")),
        )
        if key[0] in product_set and key[1] in station_set and key[2] in month_set:
            grouped[key].append(row)

    keys = expected_keys(config)
    if len(keys) != int(config["expected_unique_key_count"]):
        raise AuditError("configured expected_unique_key_count is inconsistent")

    selected: list[dict[str, Any]] = []
    duplicate_keys: list[dict[str, Any]] = []
    raw_bytes = 0
    verified_objects = 0
    for key in keys:
        candidates = grouped.get(key, [])
        if not candidates:
            raise AuditError(f"terminal ledger lacks expected key: {key}")
        statuses = {str(row.get("status", "")) for row in candidates}
        if len(statuses) != 1:
            raise AuditError(f"conflicting terminal statuses for {key}: {sorted(statuses)}")
        status = next(iter(statuses))
        if status not in allowed_statuses:
            raise AuditError(f"unaccepted terminal status for {key}: {status}")
        if len(candidates) > 1:
            duplicate_keys.append(
                {
                    "product": key[0],
                    "station": key[1],
                    "target_month": key[2],
                    "record_count": len(candidates),
                    "status": status,
                }
            )
        row = sorted(candidates, key=lambda item: str(item.get("recorded_at_utc", "")))[-1]
        if status != "ok" and not str(row.get("missing_reason", "")):
            raise AuditError(f"non-ok terminal row lacks missing_reason for {key}")
        if status == "ok":
            source_path = safe_source_path(
                observation_root, str(row.get("stored_object_path", ""))
            )
            if not source_path.is_file():
                raise AuditError(f"accepted raw object is absent for {key}: {source_path}")
            expected_size = int(row.get("stored_object_bytes", -1))
            if source_path.stat().st_size != expected_size:
                raise AuditError(f"accepted raw object size mismatch for {key}")
            if verify_bytes:
                expected_sha = str(row.get("stored_object_sha256", ""))
                observed_sha = file_sha256(source_path)
                if observed_sha != expected_sha:
                    raise AuditError(f"accepted raw object SHA-256 mismatch for {key}")
            raw_bytes += expected_size
            verified_objects += 1
        selected.append(row)

    observed_counts = status_count_object(selected, products)
    expected_counts = {
        str(product): {str(status): int(count) for status, count in counts.items()}
        for product, counts in config["expected_status_counts"].items()
    }
    if observed_counts != expected_counts:
        raise AuditError(
            f"terminal status counts differ: expected={expected_counts} "
            f"observed={observed_counts}"
        )

    gaps = [
        {
            "product": str(row["product"]),
            "station": str(row["station"]),
            "target_month": str(row["target_month"]),
            "status": str(row["status"]),
            "missing_reason": str(row.get("missing_reason", "")),
        }
        for row in selected
        if row["status"] != "ok"
    ]
    gaps.sort(key=lambda row: (row["station"], row["product"], row["target_month"]))
    duplicate_keys.sort(
        key=lambda row: (row["station"], row["product"], row["target_month"])
    )

    return {
        "schema_version": 1,
        "audit_id": str(config["audit_id"]),
        "verdict": "PASS",
        "surface": {
            "history_start_month": months[0],
            "history_end_month": months[-1],
            "month_count": len(months),
            "station_count": len(stations),
            "product_count": len(products),
            "expected_unique_key_count": len(keys),
        },
        "ledger": {
            "sha256": observed_ledger_sha,
            "records_in_surface": sum(len(grouped[key]) for key in keys),
            "unique_keys": len(grouped),
            "duplicate_key_count": len(duplicate_keys),
            "duplicate_keys": duplicate_keys,
        },
        "coverage": {
            "status_counts": observed_counts,
            "ok_key_count": sum(
                counts.get("ok", 0) for counts in observed_counts.values()
            ),
            "gap_key_count": len(gaps),
            "gaps": gaps,
        },
        "raw_object_audit": {
            "content_hash_verification_performed": verify_bytes,
            "verified_object_count": verified_objects,
            "verified_stored_bytes": raw_bytes,
        },
        "policies": {
            "station_substitution_allowed": False,
            "silent_month_fallback_allowed": False,
            "conflicting_duplicate_status_allowed": False,
        },
    }


def write_json_atomic(path: Path, value: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_bytes(canonical_json_bytes(value))
    os.replace(temporary, path)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument("--observation-root", type=Path, required=True)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument(
        "--skip-content-hash-verification",
        action="store_true",
        help="Inventory-only diagnostic; never use its output as acceptance evidence.",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    config = json.loads(args.config.read_text(encoding="utf-8"))
    report = audit(
        config,
        args.observation_root,
        verify_bytes=not args.skip_content_hash_verification,
    )
    write_json_atomic(args.output, report)
    print(json.dumps({key: report[key] for key in ("audit_id", "verdict")}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
