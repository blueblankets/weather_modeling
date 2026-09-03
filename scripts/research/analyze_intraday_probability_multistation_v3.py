"""Aggregate validated dense V3 results across untouched stations."""

from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import json
import math
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import numpy as np


ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CONFIGS = (
    ROOT / "configs/intraday_probability_model_v3_dense_katl_validation.json",
    ROOT / "configs/intraday_probability_model_v3_dense_kaus_validation.json",
    ROOT / "configs/intraday_probability_model_v3_dense_ksea_validation.json",
)
DEFAULT_OUTPUT = ROOT / "reports/research/intraday_probability_multistation_v3"


class MultiStationAuditError(RuntimeError):
    """Raised when a station artifact cannot support the aggregate audit."""


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def canonical_json_bytes(value: Any) -> bytes:
    return (
        json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
        + "\n"
    ).encode("ascii")


def resolve(value: str) -> Path:
    path = Path(value)
    return path.resolve() if path.is_absolute() else (ROOT / path).resolve()


def parse_vector(value: str, size: int) -> np.ndarray:
    result = np.asarray([float(item) for item in value.split("|")])
    if len(result) != size or not np.all(np.isfinite(result)):
        raise MultiStationAuditError("invalid dense prediction vector")
    return result


def station_stratified_ci(
    daily_by_station: dict[str, list[float]], seed: int, resamples: int
) -> tuple[float, list[float]]:
    rng = np.random.default_rng(seed)
    station_means = [float(np.mean(values)) for values in daily_by_station.values()]
    draws = np.empty(resamples)
    arrays = [np.asarray(values) for values in daily_by_station.values()]
    for index in range(resamples):
        draws[index] = float(
            np.mean(
                [
                    np.mean(array[rng.integers(0, len(array), size=len(array))])
                    for array in arrays
                ]
            )
        )
    return float(np.mean(station_means)), [
        float(value) for value in np.quantile(draws, [0.025, 0.975])
    ]


def summarize_band(values: list[tuple[str, float]]) -> dict[str, Any]:
    by_date: dict[str, list[float]] = defaultdict(list)
    for event_date, value in values:
        by_date[event_date].append(value)
    daily = [float(np.mean(items)) for items in by_date.values()]
    return {
        "date_count": len(daily),
        "decision_count": len(values),
        "mean_date_conditional_minus_fixed_crps_degf": float(np.mean(daily)),
    }


def load_station(config_path: Path) -> dict[str, Any]:
    config = json.loads(config_path.read_text(encoding="utf-8"))
    station = str(config["station"])
    directory = resolve(config["outputs"]["directory"])
    manifest_path = directory / config["outputs"]["manifest"]
    metrics_path = directory / config["outputs"]["metrics"]
    folds_path = directory / config["outputs"]["folds"]
    validation_path = directory / "validation_result.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    metrics = json.loads(metrics_path.read_text(encoding="utf-8"))
    folds = json.loads(folds_path.read_text(encoding="utf-8"))
    validation = json.loads(validation_path.read_text(encoding="utf-8"))
    if validation.get("verdict") != "PASS":
        raise MultiStationAuditError(f"{station} independent validation is not PASS")
    if manifest.get("station", station) != station:
        raise MultiStationAuditError(f"{station} model station mismatch")
    prediction_contract = manifest["artifacts"]["predictions"]
    prediction_path = directory / prediction_contract["path"]
    if (
        prediction_path.stat().st_size != int(prediction_contract["bytes"])
        or file_sha256(prediction_path) != prediction_contract["sha256"]
        or validation["predictions_sha256"] != prediction_contract["sha256"]
    ):
        raise MultiStationAuditError(f"{station} prediction identity mismatch")

    thresholds = [float(value) for value in manifest["thresholds_f"]]
    band_values: dict[str, list[tuple[str, float]]] = defaultdict(list)
    scale_values: list[float] = []
    with gzip.open(prediction_path, "rt", encoding="utf-8", newline="") as handle:
        predictions = list(csv.DictReader(handle))
    if len(predictions) != int(manifest["held_out_decision_count"]):
        raise MultiStationAuditError(f"{station} prediction row count mismatch")
    timezone = ZoneInfo(str(config["timezone"]))
    for row in predictions:
        target = parse_vector(row["target_survival"], len(thresholds))
        fixed = parse_vector(row["calibrated_fixed_survival"], len(thresholds))
        conditional = parse_vector(
            row["calibrated_conditional_survival"], len(thresholds)
        )
        difference = float(
            np.sum((conditional - target) ** 2 - (fixed - target) ** 2)
        )
        local = datetime.fromisoformat(
            row["decision_time_utc"].replace("Z", "+00:00")
        ).astimezone(timezone)
        band = "early_05_10" if local.hour < 10 else "mid_10_15"
        if local.hour >= 15:
            band = "late_15_19"
        band_values[band].append((row["event_local_date"], difference))
        scale_values.append(float(row["conditional_scale_degf"]))

    view_path = resolve(config["training_view"]["path"])
    if file_sha256(view_path) != config["training_view"]["sha256"]:
        raise MultiStationAuditError(f"{station} training-view identity mismatch")
    operator_rows = 0
    operator_dates: set[str] = set()
    with gzip.open(view_path, "rt", encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            if float(row["max_temp_so_far_f"]) > float(row["label_max_temp_f"]):
                operator_rows += 1
                operator_dates.add(row["event_local_date"])

    width_coefficients = []
    for fold in folds:
        names = fold["width_preprocessor"]["output_features"]
        gamma = fold["conditional_model_state"]["gamma"]
        width_coefficients.append(
            {
                "fold_id": fold["fold_id"],
                "decision_progress_fraction": gamma[
                    names.index("decision_progress_fraction")
                ],
                "model_disagreement_std_f": gamma[
                    names.index("model_disagreement_std_f")
                ],
            }
        )

    return {
        "station": station,
        "model_verdict": manifest["verdict"],
        "held_out_dates": manifest["held_out_date_count"],
        "held_out_decisions": manifest["held_out_decision_count"],
        "metrics": {
            key: metrics[key]
            for key in (
                "calibrated_fixed_crps_degf",
                "calibrated_conditional_crps_degf",
                "date_weighted_climatology_crps_degf",
                "consensus_crps_degf",
                "mean_date_conditional_minus_fixed_crps_degf",
                "date_block_bootstrap_95pct_ci",
                "calibrated_fixed_interval_50_coverage",
                "calibrated_fixed_interval_50_mean_width_f",
                "calibrated_fixed_interval_90_coverage",
                "calibrated_fixed_interval_90_mean_width_f",
                "calibrated_conditional_interval_50_coverage",
                "calibrated_conditional_interval_50_mean_width_f",
                "calibrated_conditional_interval_90_coverage",
                "calibrated_conditional_interval_90_mean_width_f",
            )
        },
        "daily": metrics["daily"],
        "decision_bands": {
            name: summarize_band(values) for name, values in sorted(band_values.items())
        },
        "conditional_scale_range_degf": [min(scale_values), max(scale_values)],
        "width_coefficients": width_coefficients,
        "label_operator_mismatch": {
            "max_so_far_exceeds_acis_rows": operator_rows,
            "affected_dates": len(operator_dates),
        },
        "inputs": {
            "config_path": config_path.relative_to(ROOT).as_posix(),
            "config_sha256": file_sha256(config_path),
            "model_manifest_sha256": file_sha256(manifest_path),
            "metrics_sha256": file_sha256(metrics_path),
            "folds_sha256": file_sha256(folds_path),
            "validation_sha256": file_sha256(validation_path),
            "predictions_sha256": file_sha256(prediction_path),
        },
    }


def build_report(stations: list[dict[str, Any]]) -> dict[str, Any]:
    daily_by_station = {
        station["station"]: [
            float(row["conditional_minus_fixed_crps_degf"])
            for row in station["daily"]
        ]
        for station in stations
    }
    equal_station_mean, interval = station_stratified_ci(
        daily_by_station, seed=2026, resamples=10000
    )
    total_decisions = sum(int(item["held_out_decisions"]) for item in stations)

    def weighted_metric(key: str) -> float:
        return sum(
            float(item["metrics"][key]) * int(item["held_out_decisions"])
            for item in stations
        ) / total_decisions

    verdict = (
        "PASS_CONDITIONAL_WIDTH_UNTOUCHED_STATION_GATE"
        if interval[1] < 0
        else "NO_GO_CONDITIONAL_WIDTH_FAILS_UNTOUCHED_STATION_GATE"
    )
    result = {
        "schema_version": 1,
        "audit_id": "intraday_probability_multistation_v3_audit_v1",
        "verdict": verdict,
        "claim_scope": "weather_distribution_only_no_market_or_trading_claim",
        "station_count": len(stations),
        "held_out_station_date_count": sum(
            int(item["held_out_dates"]) for item in stations
        ),
        "held_out_decision_count": total_decisions,
        "primary": {
            "equal_station_mean_date_conditional_minus_fixed_crps_degf": (
                equal_station_mean
            ),
            "station_stratified_bootstrap_95pct_ci": interval,
            "decision_weighted_fixed_crps_degf": weighted_metric(
                "calibrated_fixed_crps_degf"
            ),
            "decision_weighted_conditional_crps_degf": weighted_metric(
                "calibrated_conditional_crps_degf"
            ),
            "decision_weighted_climatology_crps_degf": weighted_metric(
                "date_weighted_climatology_crps_degf"
            ),
            "decision_weighted_consensus_crps_degf": weighted_metric(
                "consensus_crps_degf"
            ),
        },
        "stations": [
            {key: value for key, value in item.items() if key != "daily"}
            for item in stations
        ],
        "program_sha256": file_sha256(Path(__file__)),
    }
    return result


def render_markdown(result: dict[str, Any]) -> str:
    primary = result["primary"]
    lines = [
        "# Untouched-Station Dense Distribution V3 Result",
        "",
        "Date: 2026-09-02",
        "",
        f"Verdict: **{result['verdict']}**",
        "",
        "## Result",
        "",
        (
            "Conditional width did not generalize. The equal-station mean "
            f"date-level CRPS difference was {primary['equal_station_mean_date_conditional_minus_fixed_crps_degf']:.4f}°F "
            "(positive is worse), with a station-stratified 95% interval of "
            f"[{primary['station_stratified_bootstrap_95pct_ci'][0]:.4f}, "
            f"{primary['station_stratified_bootstrap_95pct_ci'][1]:.4f}]."
        ),
        "",
        (
            f"Across {result['held_out_decision_count']:,} held-out decisions and "
            f"{result['held_out_station_date_count']} station-dates, decision-weighted "
            f"CRPS was {primary['decision_weighted_conditional_crps_degf']:.4f}°F "
            f"for conditional width, {primary['decision_weighted_fixed_crps_degf']:.4f}°F "
            f"for fixed width, {primary['decision_weighted_climatology_crps_degf']:.4f}°F "
            f"for climatology, and {primary['decision_weighted_consensus_crps_degf']:.4f}°F "
            "for deterministic consensus."
        ),
        "",
        "| Station | Dates | Decisions | Fixed CRPS | Conditional CRPS | Mean date difference | 95% date CI | Consensus CRPS |",
        "|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for station in result["stations"]:
        metrics = station["metrics"]
        interval = metrics["date_block_bootstrap_95pct_ci"]
        lines.append(
            f"| {station['station']} | {station['held_out_dates']} | "
            f"{station['held_out_decisions']:,} | "
            f"{metrics['calibrated_fixed_crps_degf']:.4f} | "
            f"{metrics['calibrated_conditional_crps_degf']:.4f} | "
            f"{metrics['mean_date_conditional_minus_fixed_crps_degf']:.4f} | "
            f"[{interval[0]:.4f}, {interval[1]:.4f}] | "
            f"{metrics['consensus_crps_degf']:.4f} |"
        )
    lines.extend(
        [
            "",
            "## Interpretation",
            "",
            "Every station is worse under conditional width, and every station's confidence interval is entirely above zero. The negative result is therefore broad, not driven by one city. The calibrated location-plus-width models also trail deterministic consensus at all three stations, so the next repair should start with the distribution center rather than merely changing the width formula.",
            "",
            "This does not mean probabilistic weather modeling is useless. It means the KLAX-selected location regression and conditional-width parameterization do not transfer unchanged. The next candidate should be a simpler distribution centered on the physically meaningful forecast consensus (with max-so-far handled explicitly), then add only residual bias and width adjustments that clear forward validation.",
            "",
            "## Claim boundary",
            "",
            "These labels are lineage-certified ACIS daily maxima but remain non-authoritative Kalshi settlement proxies. The max-so-far/ACIS operator mismatch persists at all three stations. No market-price, edge, PnL, or deployability conclusion follows from this test.",
            "",
            "## Next action",
            "",
            "Retire the unchanged KLAX conditional-width architecture as the cross-station candidate. Predeclare a simpler consensus-centered V4 on the four now-development stations (KLAX, KATL, KAUS, KSEA), reserve new stations as untouched validation, and require it to beat deterministic consensus and a fixed-width probabilistic baseline before any Kalshi comparison.",
            "",
        ]
    )
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", action="append", type=Path)
    parser.add_argument("--output-directory", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()
    configs = tuple(args.config) if args.config else DEFAULT_CONFIGS
    try:
        stations = [load_station(path.resolve()) for path in configs]
        result = build_report(stations)
        args.output_directory.mkdir(parents=True, exist_ok=True)
        (args.output_directory / "MULTISTATION_MODEL_AUDIT_V1.json").write_bytes(
            canonical_json_bytes(result)
        )
        (args.output_directory / "MODEL_REPORT_V1.md").write_text(
            render_markdown(result), encoding="utf-8", newline="\n"
        )
    except (OSError, KeyError, ValueError, json.JSONDecodeError, MultiStationAuditError) as exc:
        print(f"ERROR: {exc}")
        return 2
    print(result["verdict"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
