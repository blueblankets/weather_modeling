"""Fail-closed label-blind pre-scoring validation for residual-innovation V2."""

from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import json
import math
import os
import subprocess
import sys
from datetime import date, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
RESEARCH = ROOT / "scripts/research"
if str(RESEARCH) not in sys.path:
    sys.path.insert(0, str(RESEARCH))

import build_intraday_probability_residual_innovation_v2_fresh_surface as fresh  # noqa: E402
import train_intraday_probability_model_v5_operator_residual as v5  # noqa: E402


DEFAULT_CONFIG = ROOT / "configs/intraday_probability_residual_innovation_v2.json"
PREDECL = ROOT / "reports/research/intraday_probability_residual_innovation_v2/PREDECLARATION.md"
LABEL_CONFIG = ROOT / "configs/intraday_probability_residual_innovation_v2_labels.json"
SCORER = ROOT / "scripts/research/score_intraday_probability_residual_innovation_v2.py"
SCORED_VALIDATOR = ROOT / "scripts/research/validate_intraday_probability_residual_innovation_v2_scored.py"


class PreScoreValidationError(RuntimeError):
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
    report_root = ROOT / config["report_root"]
    label_manifest = ROOT / "data/raw/intraday_probability_residual_innovation_v2/acis_labels/manifest.json"
    if label_manifest.exists():
        raise PreScoreValidationError("fresh label manifest already exists before pre-score validation")
    scored_root = report_root / "fresh_scored_outputs"
    if scored_root.exists() and any(scored_root.iterdir()):
        raise PreScoreValidationError("fresh scored output exists before pre-score validation")

    source_path = report_root / "FRESH_SOURCE_COLLECTION.json"
    second_path = report_root / "SECOND_STAGE_MODEL.json"
    surface_manifest_path = report_root / "FRESH_LABEL_BLIND_SURFACE.json"
    historical_c0_path = report_root / "HISTORICAL_C0_REPRODUCTION.json"
    for path in (source_path, second_path, surface_manifest_path, historical_c0_path):
        if not path.is_file():
            raise PreScoreValidationError(f"required label-blind artifact absent: {path.name}")
    source_report = json.loads(source_path.read_text(encoding="ascii"))
    second = json.loads(second_path.read_text(encoding="ascii"))
    surface_manifest = json.loads(surface_manifest_path.read_text(encoding="ascii"))
    historical_c0 = json.loads(historical_c0_path.read_text(encoding="ascii"))
    if source_report.get("verdict") != "PASS" or source_report.get("fresh_labels_read") is not False:
        raise PreScoreValidationError("fresh source collection is not a label-blind PASS")
    if second.get("fresh_confirmation_labels_read") is not False or int(second.get("training_rows", -1)) != 791:
        raise PreScoreValidationError("second-stage model training scope mismatch")
    if surface_manifest.get("verdict") != "PASS" or surface_manifest.get("fresh_labels_read") is not False:
        raise PreScoreValidationError("fresh prediction surface is not label-blind PASS")
    if historical_c0.get("verdict") != "PASS" or historical_c0.get("fresh_labels_read") is not False:
        raise PreScoreValidationError("historical full-C0 reproduction is not a label-blind PASS")
    audit_rule = config["historical_c0_reproduction_audit"]
    expected_audit_rows = len(config["stations"]) * int(audit_rule["sample_dates_per_station"])
    if int(historical_c0.get("sample_rows", -1)) != expected_audit_rows:
        raise PreScoreValidationError("historical C0 reproduction sample size changed")
    if (
        float(historical_c0["max_raw_feature_abs_difference"])
        > float(audit_rule["maximum_other_numeric_feature_difference"])
        or float(historical_c0["max_v5_feature_abs_difference"])
        > float(audit_rule["maximum_other_numeric_feature_difference"])
        or float(historical_c0["max_fixed_c0_location_abs_difference_f"])
        > float(audit_rule["maximum_c0_location_difference_f"])
    ):
        raise PreScoreValidationError("historical full-C0 reproduction exceeds frozen tolerance")

    # Native archive reproduction must be tight enough to be source encoding,
    # rather than a material model/source substitution.  HRRR Zarr historical
    # fields can be half-float encoded, so 0.15 F is a conservative hard cap.
    reproduction = second["native_vs_frozen_source_reproduction"]
    for model in ("hrrr", "gfs"):
        observed = reproduction[model]
        if int(observed["comparisons"]) < 500:
            raise PreScoreValidationError(f"too few {model} native/frozen reproduction comparisons")
        if float(observed["max_abs_native_minus_frozen_f"]) > 0.15:
            raise PreScoreValidationError(f"{model} native source differs materially from frozen history")

    beta_h = float(second["primary"]["beta"])
    beta_g = float(second["secondary_gfs"]["beta"])
    beta_hg = [float(value) for value in second["secondary_hg"]["betas"]]
    if not all(math.isfinite(value) for value in [beta_h, beta_g, *beta_hg]):
        raise PreScoreValidationError("second-stage coefficient is nonfinite")

    surface_path = ROOT / surface_manifest["output"]["path"]
    if sha256(surface_path) != surface_manifest["output"]["sha256"]:
        raise PreScoreValidationError("fresh surface SHA-256 mismatch")
    fixed_models = fresh.fixed_c0_models(config)
    keys = set()
    rows = 0
    stations = {station: 0 for station in config["stations"]}
    with gzip.open(surface_path, "rt", encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        forbidden = {"label_max_temp_f", "target_survival", "c0_crps", "h_crps", "maxt"}
        if forbidden & set(reader.fieldnames or []):
            raise PreScoreValidationError("fresh label-blind surface contains outcome/score field")
        for raw in reader:
            station = raw["station"]
            if station not in config["stations"]:
                raise PreScoreValidationError("fresh surface station substitution")
            decision = v5.parse_utc(raw["decision_time_utc"])
            local = decision.astimezone(ZoneInfo(config["stations"][station]))
            if (local.hour, local.minute, local.second, local.microsecond) != (5, 0, 0, 0):
                raise PreScoreValidationError("non-exact-05 fresh row")
            if local.date().isoformat() != raw["event_local_date"]:
                raise PreScoreValidationError("fresh event date/timezone mismatch")
            if not (
                config["confirmation"]["local_date_start"]
                <= raw["event_local_date"]
                <= config["confirmation"]["local_date_end"]
            ):
                raise PreScoreValidationError("fresh row outside frozen date block")
            key = (station, raw["event_local_date"])
            if key in keys:
                raise PreScoreValidationError("duplicate fresh station/date")
            keys.add(key)
            stations[station] += 1
            rows += 1

            if int(float(raw["fixed_c0_fold_id"])) != fixed_models[station]["fold_id"]:
                raise PreScoreValidationError("fixed C0 fold changed")
            if abs(float(raw["c0_scale_f"]) - fixed_models[station]["scale_f"]) > 1e-12:
                raise PreScoreValidationError("fixed C0 scale changed")

            # Recompute exact parent 21-feature C0 prediction from the stored raw
            # weather fields; C1 features are not allowed to affect this path.
            features = np.asarray([v5.feature_values(raw, config["stations"][station])], dtype=float)
            correction = float(np.clip(v5.predict_ridge(features, fixed_models[station]["model"])[0], -8.0, 8.0))
            base = max(float(raw["consensus_remaining_max_f"]), float(raw["max_temp_so_far_f"]))
            location = max(float(raw["max_temp_so_far_f"]), base + correction)
            if abs(correction - float(raw["c0_residual_correction_f"])) > 1e-9:
                raise PreScoreValidationError("stored C0 correction does not reproduce fixed V5")
            if abs(location - float(raw["c0_location_f"])) > 1e-9:
                raise PreScoreValidationError("stored C0 location does not reproduce fixed V5")

            h_innov = float(raw["hrrr_innovation_f"])
            expected_delta = float(np.clip(beta_h * h_innov, -8.0, 8.0)) if math.isfinite(h_innov) else 0.0
            if abs(expected_delta - float(raw["h_delta_f"])) > 1e-9:
                raise PreScoreValidationError("primary H incremental correction formula changed")
            expected_h_location = max(float(raw["max_temp_so_far_f"]), location + expected_delta)
            if abs(expected_h_location - float(raw["h_location_f"])) > 1e-9:
                raise PreScoreValidationError("primary H location formula changed")

    if rows != int(surface_manifest["row_count"]):
        raise PreScoreValidationError("fresh surface row count mismatch")
    if any(count < 20 for count in stations.values()):
        raise PreScoreValidationError("fewer than 20 source-complete fresh rows for a station")

    ledger = source_report.get("inclusion_ledger")
    if not isinstance(ledger, list) or len(ledger) != int(config["confirmation"]["station_date_universe"]):
        raise PreScoreValidationError("fresh inclusion ledger does not cover the frozen 496-key universe")
    ledger_keys = set()
    included_keys = set()
    for item in ledger:
        key = (str(item.get("station", "")), str(item.get("event_local_date", "")))
        if key in ledger_keys or key[0] not in config["stations"]:
            raise PreScoreValidationError("fresh inclusion ledger key is duplicate or invalid")
        ledger_keys.add(key)
        if item.get("included_for_source_collection") is True:
            if item.get("exclusion_reason") is not None:
                raise PreScoreValidationError("included fresh ledger key has an exclusion reason")
            included_keys.add(key)
        elif not str(item.get("exclusion_reason") or ""):
            raise PreScoreValidationError("excluded fresh ledger key lacks a pre-outcome reason")
    if included_keys != keys:
        raise PreScoreValidationError("label-blind prediction keys differ from pre-outcome inclusion ledger")
    start = date.fromisoformat(config["confirmation"]["local_date_start"])
    end = date.fromisoformat(config["confirmation"]["local_date_end"])
    expected_universe = {
        (station, (start + timedelta(days=offset)).isoformat())
        for station in config["stations"]
        for offset in range((end - start).days + 1)
    }
    if ledger_keys != expected_universe:
        raise PreScoreValidationError("fresh inclusion ledger is not the exact station-by-date Cartesian universe")

    # Ensure the scorer cannot run without the explicit single-open flag.
    probe = subprocess.run(
        [sys.executable, str(SCORER), "--config", str(args.config)],
        cwd=ROOT,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    if probe.returncode == 0 or "fresh confirmation open flag was not supplied" not in (probe.stdout + probe.stderr):
        raise PreScoreValidationError("single-open score guard failed")

    report = {
        "schema_version": 1,
        "experiment_id": config["experiment_id"],
        "verdict": "PASS",
        "fresh_labels_read": False,
        "fresh_scores_calculated": False,
        "config_sha256": sha256(args.config),
        "predeclaration_sha256": sha256(PREDECL),
        "label_config_sha256": sha256(LABEL_CONFIG),
        "scorer_program_sha256": sha256(SCORER),
        "scored_validator_program_sha256": sha256(SCORED_VALIDATOR),
        "source_collection_sha256": sha256(source_path),
        "second_stage_model_sha256": sha256(second_path),
        "historical_c0_reproduction_sha256": sha256(historical_c0_path),
        "fresh_label_blind_surface_manifest_sha256": sha256(surface_manifest_path),
        "fresh_label_blind_surface_sha256": sha256(surface_path),
        "fresh_rows": rows,
        "station_rows": stations,
        "native_vs_frozen_source_reproduction": reproduction,
        "checks": [
            "fresh labels absent",
            "fresh scores absent",
            "native-vs-frozen source reproduction within 0.15 F",
            "full historical V5/C0 source reproduction within frozen tolerance",
            "496-key pre-outcome inclusion ledger exactly matches label-blind prediction subset",
            "exact-05 station/date uniqueness",
            "fixed C0 model/scale and exact parent transform reproduced",
            "primary H formula reproduced",
            "single-open score guard",
        ],
    }
    output = report_root / "PRE_SCORING_VALIDATION.json"
    temporary = output.with_suffix(".json.tmp")
    temporary.write_bytes(canonical(report))
    os.replace(temporary, output)
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
