"""Independent, stdlib-only audit for the sealed LAV/Kalshi benchmark."""

from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import json
import math
import subprocess
from collections import Counter
from pathlib import Path
from statistics import mean
from typing import Any


REPORT_DIR = Path("reports/research/lav_vs_kalshi_benchmark_v1")
BASE_COMMIT = "b9ccf78fa2fded18f93a5b52b5745b8fbee17ed8"
SEAL_COMMIT = "08c25450b7f41be9dc1e441eab6d544bf1f7b7ed"
SCORING_COMMIT = "8079c62ed9b469a8e3c76c0a8e2eaf5b8228e2cb"
EXPECTED_SEAL_FILES = {
    "reports/research/lav_vs_kalshi_benchmark_v1/CONTRACT_MAPPING.json",
    "reports/research/lav_vs_kalshi_benchmark_v1/INPUT_MANIFEST.json",
    "reports/research/lav_vs_kalshi_benchmark_v1/PREDECLARATION.md",
}


class AuditError(RuntimeError):
    pass


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def git(repo: Path, *args: str) -> str:
    result = subprocess.run(
        ["git", *args], cwd=repo, check=True, capture_output=True, text=True
    )
    return result.stdout.strip()


def decode(value: str) -> list[float]:
    probability = [float(item) for item in value.split("|")]
    if len(probability) != 6 or any(not math.isfinite(p) or p < 0 or p > 1 for p in probability):
        raise AuditError("invalid encoded probability vector")
    if abs(sum(probability) - 1.0) > 5e-11:
        raise AuditError("probability vector does not sum to one")
    return probability


def rps(probability: list[float], winner: int) -> float:
    total = 0.0
    cumulative_p = 0.0
    cumulative_y = 0.0
    for index in range(5):
        cumulative_p += probability[index]
        cumulative_y += float(winner == index)
        total += (cumulative_p - cumulative_y) ** 2
    return total / 5.0


def brier(probability: list[float], winner: int) -> float:
    return sum((p - float(index == winner)) ** 2 for index, p in enumerate(probability)) / 6.0


def log_loss(probability: list[float], winner: int) -> float:
    return -math.log(min(1 - 1e-15, max(1e-15, probability[winner])))


def winner_from_temperature(value: float) -> int:
    if value <= 65:
        return 0
    if value <= 67:
        return 1
    if value <= 69:
        return 2
    if value <= 71:
        return 3
    if value <= 73:
        return 4
    return 5


def audit(repo: Path) -> dict[str, Any]:
    report_dir = repo / REPORT_DIR
    coverage = json.loads((report_dir / "COVERAGE.json").read_text(encoding="utf-8"))
    metrics = json.loads((report_dir / "METRICS.json").read_text(encoding="utf-8"))
    input_manifest = json.loads((report_dir / "INPUT_MANIFEST.json").read_text(encoding="utf-8"))
    paired_path = report_dir / "paired_scores.csv.gz"
    with gzip.open(paired_path, "rt", encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))

    checks: dict[str, str] = {}
    parent = git(repo, "show", "-s", "--format=%P", SEAL_COMMIT)
    if parent != BASE_COMMIT:
        raise AuditError("seal commit is not directly based on frozen LAV commit")
    scoring_parent = git(repo, "show", "-s", "--format=%P", SCORING_COMMIT)
    if scoring_parent != SEAL_COMMIT:
        raise AuditError("scoring commit does not directly follow seal")
    seal_files = set(git(repo, "diff-tree", "--no-commit-id", "--name-only", "-r", SEAL_COMMIT).splitlines())
    if seal_files != EXPECTED_SEAL_FILES:
        raise AuditError(f"unexpected seal files: {seal_files}")
    checks["predeclaration_committed_before_scoring"] = "PASS"

    for item in input_manifest["inputs"]:
        if "sha256" not in item:
            continue
        path = repo / Path(item["path"])
        if sha256(path) != item["sha256"]:
            raise AuditError(f"input hash mismatch: {path}")
        if "bytes" in item and path.stat().st_size != item["bytes"]:
            raise AuditError(f"input byte mismatch: {path}")
    checks["declared_input_hashes"] = "PASS"

    collection_path = repo / "data/raw/kalshi_klax_model_contract_evaluator_v4/collection_manifest_v4.json"
    collection = json.loads(collection_path.read_text(encoding="utf-8"))
    if len(collection["attempts"]) != 39:
        raise AuditError("unexpected nested input count")
    for attempt in collection["attempts"]:
        path = repo / Path(attempt["local_path"])
        if sha256(path) != attempt["raw_sha256"] or path.stat().st_size != int(attempt["response_bytes"]):
            raise AuditError(f"nested raw artifact mismatch: {path}")
    checks["all_39_collection_units_hash_and_size_match"] = "PASS"

    if len(rows) != 57 or sha256(paired_path) != coverage["paired_scores"]["sha256"]:
        raise AuditError("paired score artifact mismatch")
    lag_counts = Counter(int(row["availability_lag_minutes"]) for row in rows)
    if lag_counts != Counter({30: 19, 45: 19, 60: 19}):
        raise AuditError(f"unexpected eligible lag counts {lag_counts}")
    checks["paired_key_counts_and_hash"] = "PASS"

    for row in rows:
        winner = int(row["exact_winner_index"])
        expiration = float(row["expiration_value_f"])
        if winner_from_temperature(expiration) != winner:
            raise AuditError("exact payout bracket mismatch")
        if int(row["proxy_winner_index"]) != winner:
            raise AuditError("proxy/exact disagreement not reflected")
        vectors = {name: decode(row[f"{name}_probabilities"]) for name in ("c0", "c1", "market", "market_bid", "market_ask")}
        for name, probability in vectors.items():
            calculated = {
                "rps": rps(probability, winner),
                "brier": brier(probability, winner),
                "log_loss": log_loss(probability, winner),
            }
            for metric_name, value in calculated.items():
                if abs(value - float(row[f"{name}_{metric_name}"])) > 2e-10:
                    raise AuditError(f"{name} {metric_name} reconstruction mismatch")
        for left, right in (("c1", "c0"), ("c1", "market"), ("c0", "market")):
            calculated = float(row[f"{left}_rps"]) - float(row[f"{right}_rps"])
            if abs(calculated - float(row[f"{left}_minus_{right}_rps"])) > 1e-12:
                raise AuditError("paired difference mismatch")
    checks["probabilities_outcomes_and_row_scores_reconstructed"] = "PASS"

    primary = [row for row in rows if row["availability_lag_minutes"] == "30"]
    grouped: dict[str, list[dict[str, str]]] = {}
    for row in primary:
        grouped.setdefault(row["event_local_date"], []).append(row)
    for model in ("c0", "c1", "market"):
        reconstructed = mean(mean(float(row[f"{model}_rps"]) for row in event_rows) for event_rows in grouped.values())
        recorded = metrics["by_lag"]["30"]["models"][model]["rps"]["event_weighted"]
        if abs(reconstructed - recorded) > 1e-12:
            raise AuditError(f"primary {model} event-weighted metric mismatch")
    checks["event_weighted_primary_metrics_reconstructed"] = "PASS"

    expected_verdicts = {
        "WEATHER_VS_MARKET_INFORMATIONAL_BENCHMARK": "DESCRIPTIVE_ONLY_INSUFFICIENT_COVERAGE",
        "INCREMENTAL_INFORMATION": "NOT_TESTABLE_INSUFFICIENT_EVENT_COVERAGE",
        "EXECUTABLE_VALUE": "NOT_TESTABLE_NO_SEQUENCE_LEVEL_BOOK",
        "SOURCE_TIMING_READINESS": "HISTORICAL_TIMING_UNCERTIFIED",
        "OVERALL": "NOT_TESTABLE_FOR_PROMOTION",
    }
    if metrics["verdicts"] != expected_verdicts or coverage["comparative_coverage_gate_pass"]:
        raise AuditError("verdict/coverage inconsistency")
    checks["fail_closed_verdicts"] = "PASS"

    artifacts = {}
    for relative in (
        "PREDECLARATION.md",
        "INPUT_MANIFEST.json",
        "CONTRACT_MAPPING.json",
        "COVERAGE.json",
        "METRICS.json",
        "paired_scores.csv.gz",
        "REPORT.md",
        "HANDOFF.md",
    ):
        path = report_dir / relative
        if path.exists():
            artifacts[relative] = {"bytes": path.stat().st_size, "sha256": sha256(path)}
    artifacts["scripts/research/benchmark_lav_vs_kalshi_v1.py"] = {
        "sha256": sha256(repo / "scripts/research/benchmark_lav_vs_kalshi_v1.py")
    }
    artifacts["scripts/research/audit_lav_vs_kalshi_benchmark_v1.py"] = {
        "sha256": sha256(repo / "scripts/research/audit_lav_vs_kalshi_benchmark_v1.py")
    }
    artifacts["tests/test_benchmark_lav_vs_kalshi_v1.py"] = {
        "sha256": sha256(repo / "tests/test_benchmark_lav_vs_kalshi_v1.py")
    }
    return {
        "schema_version": 1,
        "audit_id": "lav_vs_kalshi_benchmark_v1_final_independent_audit",
        "verdict": "PASS",
        "claim_scope": "two-date one-station one-minute-candle informational benchmark only",
        "base_commit": BASE_COMMIT,
        "predeclaration_commit": SEAL_COMMIT,
        "scoring_commit": SCORING_COMMIT,
        "checks": checks,
        "paired_rows_reconstructed": len(rows),
        "primary_station_dates": len(grouped),
        "artifacts": artifacts,
        "benchmark_verdicts": expected_verdicts,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--repo", type=Path, default=Path.cwd())
    args = parser.parse_args()
    repo = args.repo.resolve()
    result = audit(repo)
    output = repo / REPORT_DIR / "FINAL_AUDIT.json"
    output.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({"verdict": result["verdict"], "checks": len(result["checks"])}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
