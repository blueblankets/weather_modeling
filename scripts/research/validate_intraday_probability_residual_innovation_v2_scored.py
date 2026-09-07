"""Independent arithmetic/gate validation of the single fresh V2 score."""

from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import json
import os
import sys
from pathlib import Path
from typing import Any

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
RESEARCH = ROOT / "scripts/research"
if str(RESEARCH) not in sys.path:
    sys.path.insert(0, str(RESEARCH))

import train_intraday_probability_model_v5_operator_residual as v5  # noqa: E402
import train_intraday_probability_current_run_residual_augmentation_v1 as prior  # noqa: E402


DEFAULT_CONFIG = ROOT / "configs/intraday_probability_residual_innovation_v2.json"


class ScoredValidationError(RuntimeError):
    pass


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def canonical(value: Any) -> bytes:
    return (json.dumps(value, sort_keys=True, separators=(",", ":")) + "\n").encode("ascii")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    args = parser.parse_args()
    config = json.loads(args.config.read_text(encoding="utf-8"))
    root = ROOT / config["report_root"] / "fresh_scored_outputs"
    predictions = root / "fresh_scored_predictions.csv.gz"
    metrics_path = root / "metrics.json"
    manifest_path = root / "manifest.json"
    for path in (predictions, metrics_path, manifest_path):
        if not path.is_file():
            raise ScoredValidationError(f"missing fresh scored artifact {path.name}")
    metrics = json.loads(metrics_path.read_text(encoding="ascii"))
    manifest = json.loads(manifest_path.read_text(encoding="ascii"))
    if manifest.get("predictions_sha256") != sha256(predictions) or manifest.get("metrics_sha256") != sha256(metrics_path):
        raise ScoredValidationError("fresh scored manifest artifact hash mismatch")
    if manifest.get("market_inputs_used") is not False or manifest.get("secondary_arms_promotion_eligible") is not False:
        raise ScoredValidationError("fresh scored scope guard changed")

    differences: dict[str, list[float]] = {station: [] for station in config["stations"]}
    arm_scores: dict[str, dict[str, list[float]]] = {
        station: {arm: [] for arm in ("c0", "h", "g", "hg")} for station in config["stations"]
    }
    seen = set()
    with gzip.open(predictions, "rt", encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            key = (row["station"], row["event_local_date"])
            if key in seen:
                raise ScoredValidationError("duplicate scored station/date")
            seen.add(key)
            station = row["station"]
            c0 = float(row["c0_crps"])
            h = float(row["h_crps"])
            g = float(row["g_crps"])
            hg = float(row["hg_crps"])
            delta = float(row["h_minus_c0_crps"])
            if abs((h - c0) - delta) > 2e-9:
                raise ScoredValidationError("stored H-C0 row contrast does not reproduce")
            differences[station].append(delta)
            for arm, value in (("c0", c0), ("h", h), ("g", g), ("hg", hg)):
                arm_scores[station][arm].append(value)

    seed = int(config["evaluation"]["bootstrap_seed"])
    count = int(config["evaluation"]["bootstrap_resamples"])
    station_metrics = {}
    for station in sorted(config["stations"]):
        values = differences[station]
        if not values:
            raise ScoredValidationError(f"no scored rows for {station}")
        station_seed = seed + int(hashlib.sha256(station.encode("ascii")).hexdigest()[:8], 16)
        ci = v5.bootstrap(values, station_seed, count)
        means = {arm: float(np.mean(rows)) for arm, rows in arm_scores[station].items()}
        station_metrics[station] = {
            "rows": len(values),
            "c0_crps": means["c0"],
            "h_crps": means["h"],
            "h_minus_c0_crps": float(np.mean(values)),
            "h_minus_c0_bootstrap_95pct_ci": ci,
            "secondary_g_minus_c0_crps": means["g"] - means["c0"],
            "secondary_hg_minus_c0_crps": means["hg"] - means["c0"],
        }
        stored = metrics["stations"][station]
        for field in ("c0_crps", "h_crps", "h_minus_c0_crps", "secondary_g_minus_c0_crps", "secondary_hg_minus_c0_crps"):
            if abs(float(stored[field]) - float(station_metrics[station][field])) > 2e-9:
                raise ScoredValidationError(f"stored station metric does not reproduce: {station}/{field}")
        if any(abs(float(a) - float(b)) > 2e-9 for a, b in zip(stored["h_minus_c0_bootstrap_95pct_ci"], ci)):
            raise ScoredValidationError(f"stored station CI does not reproduce: {station}")

    pooled = float(np.mean([station_metrics[s]["h_minus_c0_crps"] for s in sorted(station_metrics)]))
    pooled_ci = prior._bootstrap_pooled(differences, seed, count)
    improvements = sum(station_metrics[s]["h_minus_c0_crps"] < 0 for s in station_metrics)
    degradations = sum(station_metrics[s]["h_minus_c0_crps"] > 0 for s in station_metrics)
    no_bad = all(station_metrics[s]["h_minus_c0_bootstrap_95pct_ci"][0] <= 0 for s in station_metrics)
    advance = pooled_ci[1] < 0 and improvements >= int(config["evaluation"]["advance_minimum_station_improvements"]) and no_bad
    reject = pooled_ci[0] >= 0 or degradations >= int(config["evaluation"]["reject_minimum_station_degradations"])
    verdict = "ADVANCE_PRIMARY_H" if advance else ("REJECT_PRIMARY_H" if reject else "INCONCLUSIVE_PRIMARY_H")
    stored_primary = metrics["primary"]
    if abs(float(stored_primary["c1_minus_c0_equal_station_mean_crps"]) - pooled) > 2e-9:
        raise ScoredValidationError("stored pooled point estimate does not reproduce")
    if any(abs(float(a) - float(b)) > 2e-9 for a, b in zip(stored_primary["station_stratified_event_date_bootstrap_95pct_ci"], pooled_ci)):
        raise ScoredValidationError("stored pooled CI does not reproduce")
    if metrics["verdict"] != verdict or manifest["verdict"] != verdict:
        raise ScoredValidationError("stored frozen gate verdict does not reproduce")

    report = {
        "schema_version": 1,
        "experiment_id": config["experiment_id"],
        "verdict": "PASS",
        "gate_verdict": verdict,
        "prediction_rows": len(seen),
        "predictions_sha256": sha256(predictions),
        "metrics_sha256": sha256(metrics_path),
        "manifest_sha256": sha256(manifest_path),
        "recomputed_primary_pooled_delta_crps": pooled,
        "recomputed_primary_pooled_bootstrap_95pct_ci": pooled_ci,
        "recomputed_station_point_improvements": improvements,
        "recomputed_station_point_degradations": degradations,
        "checks": [
            "unique scored station/date rows",
            "stored row CRPS contrasts",
            "station means and bootstrap intervals",
            "equal-station pooled contrast and station-stratified bootstrap",
            "frozen advance/reject/inconclusive gate",
            "secondary arms remain non-promotable",
        ],
    }
    output = root / "validation.json"
    temporary = output.with_suffix(".json.tmp")
    temporary.write_bytes(canonical(report))
    os.replace(temporary, output)
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
