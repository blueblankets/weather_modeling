"""Compare the full-history Stage-1 panel against the accepted corrected C1 overlap.

This is an engineering reconstruction audit only.  It reads no model scores and
does not use Kalshi prices/payouts.  The accepted overlap is defined as the
corrected fixed-LST C0 training views plus the primary (+30 minute) C1 LAV
feature artifact.
"""

from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import json
import os
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterable


C1_STATIONS = ("KATL", "KAUS", "KBOS", "KDEN", "KLAX", "KMSY", "KPHX", "KSEA")
ACCEPTED_C0_INDEX_SHA256 = "c4cf423c73a67d3cb27277984a06a185ab091545da7beb9ce1c5a0c6b5126182"
ACCEPTED_C1_LAV_FEATURE_SHA256 = "64e516bd3c8b794c063755e60c59f64012e6957397cb92af171fde49d6f4d9ad"
ACCEPTED_KLAX_LCD_FALLBACK_MANIFEST_SHA256 = "38d1309f9c91fb3a29cb6102be1b6f889f8a5f37e8218591f16628dd7f3f2c9b"
ACCEPTED_KLAX_LCD_FALLBACK_OUTPUT_SHA256 = "a3f4a636465af8cf808f9d2604a19d3629595c2502d339a317247810cf73b0b6"
ACCEPTED_NCEI_LEDGER_SHA256 = "c386333415bba77472960e45b8d70742adc8221f094e83129d2ac7caf0e9a85c"
NCEI_ONLY_SELECTION_POLICY = (
    "page2_is_station_month_authority_when_ok;"
    "five_minute_only_when_page2_month_non_ok_or_missing;page1_excluded"
)
KEY_FIELDS = ("station", "event_local_date", "decision_time_utc")
C0_FIELDS = (
    "consensus_remaining_max_f", "hrrr_remaining_max_f", "gfs_remaining_max_f",
    "gefs_mean_max_f", "gefs_std_max_f", "max_temp_so_far_f", "current_temp_f",
    "mins_since_max_temp", "current_minus_max_f", "near_max_count_1f",
    "near_max_duration_mins", "temp_slope_30m", "temp_slope_60m",
    "hrrr_supp_dewpoint_f", "hrrr_supp_u_wind_ms", "hrrr_supp_v_wind_ms",
    "hrrr_supp_cloud_pct", "model_disagreement_std_f", "solar_elevation_deg",
    "is_missing_hrrr", "is_missing_hrrr_supp", "is_missing_gfs", "is_missing_gefs",
)
LABEL_FIELDS = (
    "label_max_temp_f", "label_available_at_utc", "label_authoritative_for_kalshi",
    "label_proxy_reason", "label_settlement_source",
)
LAV_FIELDS = (
    "lav_remaining_max_minus_operator_base_f",
    "lav_first_remaining_minus_current_temp_f",
    "lav_forecast_age_minutes",
    "is_missing_lav",
)
ACCEPTED_LAV_FIELD_MAP = {
    "lav_remaining_max_minus_operator_base_f": "lav_remaining_max_minus_operator_base_f",
    "lav_first_remaining_minus_current_temp_f": "lav_first_remaining_minus_current_temp_f",
    "lav_forecast_age_minutes": "forecast_age_minutes",
    "is_missing_lav": "is_missing_lav",
}
NUMERIC_FIELDS = set(C0_FIELDS) | {
    "label_max_temp_f",
    "lav_remaining_max_minus_operator_base_f",
    "lav_first_remaining_minus_current_temp_f",
    "lav_forecast_age_minutes",
    "is_missing_lav",
}
DIRECT_FORECAST_FIELDS_BY_MODEL = {
    "hrrr": {"hrrr_remaining_max_f", "is_missing_hrrr"},
    "gfs": {"gfs_remaining_max_f", "is_missing_gfs"},
    "gefs": {"gefs_mean_max_f", "gefs_std_max_f", "is_missing_gefs"},
    "hrrr_supp": {
        "hrrr_supp_dewpoint_f", "hrrr_supp_u_wind_ms", "hrrr_supp_v_wind_ms",
        "hrrr_supp_cloud_pct", "is_missing_hrrr_supp",
    },
}
DERIVED_FORECAST_FIELDS = {
    "consensus_remaining_max_f",
    "model_disagreement_std_f",
}
FORECAST_DIFF_FIELDS = set().union(*DIRECT_FORECAST_FIELDS_BY_MODEL.values()) | DERIVED_FORECAST_FIELDS
DIRECT_OBSERVATION_FIELDS = {
    "max_temp_so_far_f",
    "current_temp_f",
    "mins_since_max_temp",
    "current_minus_max_f",
    "near_max_count_1f",
    "near_max_duration_mins",
    "temp_slope_30m",
    "temp_slope_60m",
}
DOWNSTREAM_LAV_FIELDS = {
    "lav_remaining_max_minus_operator_base_f",
    "lav_first_remaining_minus_current_temp_f",
}


class OverlapAuditError(RuntimeError):
    pass


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def key(row: dict[str, str]) -> tuple[str, str, str]:
    return tuple(row[name] for name in KEY_FIELDS)  # type: ignore[return-value]


def read_gzip_csv(path: Path) -> Iterable[dict[str, str]]:
    with gzip.open(path, "rt", encoding="utf-8", newline="") as f:
        yield from csv.DictReader(f)


def equal_value(field: str, accepted: str, rebuilt: str, tolerance: float) -> bool:
    if accepted == "" or rebuilt == "":
        return accepted == rebuilt
    if field in NUMERIC_FIELDS:
        try:
            return abs(float(accepted) - float(rebuilt)) <= tolerance
        except ValueError:
            return False
    return accepted == rebuilt


def parse_utc(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(timezone.utc)


def previous_month(value: str) -> str:
    current = datetime.strptime(value, "%Y-%m")
    previous = current.replace(day=1) - timedelta(days=1)
    return previous.strftime("%Y-%m")


def _resolve_manifest(root: Path, station: str, configured: str) -> Path:
    configured_path = Path(configured)
    if configured_path.is_file():
        return configured_path
    common_candidate = root / configured_path.name
    if common_candidate.is_file():
        return common_candidate
    candidate = root / station / configured_path.name
    if candidate.is_file():
        return candidate
    raise OverlapAuditError(f"accepted source manifest unresolved: {station}/{configured_path.name}")


def prove_klax_observation_source_divergence(
    *,
    station: str,
    differences: list[dict[str, Any]],
    index: dict[str, Any],
    corrected_report_root: Path,
    accepted_source_manifest_root: Path,
    rebuilt_prepared_root: Path,
) -> dict[str, Any] | None:
    """Prove the one known accepted-vs-canonical observation-source divergence.

    This is deliberately identity- and policy-bound rather than station/field
    whitelisting.  The accepted corrected panel must be the frozen KLAX LCD
    augmentation package, while the rebuilt prepared source must be the frozen
    NCEI-only full-history source with all 96 Page-2 months authoritative.
    """
    if not differences:
        return None
    if station != "KLAX":
        return None
    if any(item["field"] not in DIRECT_OBSERVATION_FIELDS for item in differences):
        return None

    report_dir = corrected_report_root / station
    panel_config_path = report_dir / "PANEL_CONFIG.json"
    if not panel_config_path.is_file():
        raise OverlapAuditError("accepted corrected PANEL_CONFIG missing: KLAX")
    panel_config_sha = sha256_file(panel_config_path)
    config_contract = index.get("stations", {}).get(station, {}).get("artifacts", {}).get("panel_config", {})
    if int(config_contract.get("bytes", -1)) != panel_config_path.stat().st_size or config_contract.get("sha256") != panel_config_sha:
        raise OverlapAuditError("accepted corrected PANEL_CONFIG identity mismatch: KLAX")
    panel_config = json.loads(panel_config_path.read_text(encoding="utf-8"))

    accepted_observation_contract = panel_config.get("inputs", {}).get("observations", {})
    accepted_manifest_path = _resolve_manifest(
        accepted_source_manifest_root,
        station,
        str(accepted_observation_contract.get("manifest_path", "")),
    )
    accepted_manifest_sha = sha256_file(accepted_manifest_path)
    if accepted_manifest_sha != ACCEPTED_KLAX_LCD_FALLBACK_MANIFEST_SHA256:
        return None
    if accepted_manifest_sha != str(accepted_observation_contract.get("manifest_sha256", "")):
        raise OverlapAuditError("accepted KLAX observation manifest identity mismatch")
    accepted_manifest = json.loads(accepted_manifest_path.read_text(encoding="utf-8"))
    accepted_output = accepted_manifest.get("output", {})
    selection = accepted_manifest.get("selection_policy", {})
    if (
        accepted_manifest.get("verdict") != "PASS"
        or accepted_manifest.get("station") != "KLAX"
        or str(accepted_output.get("sha256", "")) != ACCEPTED_KLAX_LCD_FALLBACK_OUTPUT_SHA256
        or str(accepted_observation_contract.get("sha256", "")) != ACCEPTED_KLAX_LCD_FALLBACK_OUTPUT_SHA256
        or selection.get("priority") != ["page2", "five_minute", "lcd_hourly"]
        or selection.get("cross_source_averaging_allowed") is not False
        or selection.get("interpolation_allowed") is not False
        or selection.get("station_substitution_allowed") is not False
        or int(accepted_manifest.get("lcd_fallback", {}).get("fallback_rows_added", -1)) != 3329
        or int(accepted_manifest.get("decision_coverage", {}).get("recovered", -1)) != 5076
    ):
        return None

    rebuilt_station_root = rebuilt_prepared_root / station
    rebuilt_manifest_path = rebuilt_station_root / "OBSERVATION_SOURCE_MANIFEST.json"
    rebuilt_output_path = rebuilt_station_root / "observation_records.csv.gz"
    if not rebuilt_manifest_path.is_file() or not rebuilt_output_path.is_file():
        raise OverlapAuditError("rebuilt KLAX prepared observation source package missing")
    rebuilt_manifest = json.loads(rebuilt_manifest_path.read_text(encoding="utf-8"))
    rebuilt_output = rebuilt_manifest.get("output", {})
    if (
        rebuilt_manifest.get("verdict") != "PASS"
        or rebuilt_manifest.get("station") != "KLAX"
        or rebuilt_manifest.get("terminal_ledger_sha256") != ACCEPTED_NCEI_LEDGER_SHA256
        or rebuilt_manifest.get("selection_policy") != NCEI_ONLY_SELECTION_POLICY
        or rebuilt_manifest.get("source_gaps") != []
        or int(rebuilt_manifest.get("counts", {}).get("page2_authoritative_months", -1)) != 96
        or int(rebuilt_manifest.get("counts", {}).get("five_minute_authoritative_months", 0)) != 0
        or rebuilt_output_path.stat().st_size != int(rebuilt_output.get("bytes", -1))
        or sha256_file(rebuilt_output_path) != str(rebuilt_output.get("sha256", ""))
    ):
        return None

    return {
        "station": station,
        "changed_fields": sorted({item["field"] for item in differences}),
        "changed_key_count": len({tuple(item["key"]) for item in differences}),
        "accepted_corrected_panel_config_sha256": panel_config_sha,
        "accepted_lcd_fallback_manifest_sha256": accepted_manifest_sha,
        "accepted_lcd_fallback_output_sha256": ACCEPTED_KLAX_LCD_FALLBACK_OUTPUT_SHA256,
        "accepted_lcd_priority": selection.get("priority"),
        "accepted_lcd_fallback_rows_added": 3329,
        "accepted_lcd_recovered_decisions": 5076,
        "rebuilt_observation_manifest_sha256": sha256_file(rebuilt_manifest_path),
        "rebuilt_terminal_ledger_sha256": ACCEPTED_NCEI_LEDGER_SHA256,
        "rebuilt_selection_policy": NCEI_ONLY_SELECTION_POLICY,
        "rebuilt_page2_authoritative_months": 96,
        "rebuilt_observation_output_sha256": sha256_file(rebuilt_output_path),
    }


def load_accepted_missing_asos_surface(
    panel_root: Path,
    index: dict[str, Any],
) -> tuple[set[tuple[str, str, str]], dict[str, str]]:
    surface: set[tuple[str, str, str]] = set()
    hashes: dict[str, str] = {}
    for station in C1_STATIONS:
        path = panel_root / station / "panel.csv.gz"
        if not path.is_file():
            raise OverlapAuditError(f"accepted corrected panel missing: {path}")
        actual_sha = sha256_file(path)
        contract = index.get("stations", {}).get(station, {}).get("artifacts", {}).get("panel", {})
        if int(contract.get("bytes", -1)) != path.stat().st_size or contract.get("sha256") != actual_sha:
            raise OverlapAuditError(f"accepted corrected panel identity mismatch: {station}")
        hashes[station] = actual_sha
        grouped: dict[tuple[str, str, str], set[str]] = {}
        for row in read_gzip_csv(path):
            k = key(row)
            grouped.setdefault(k, set()).add(str(row.get("is_missing_asos", "")))
        for k, flags in grouped.items():
            if len(flags) != 1:
                raise OverlapAuditError(f"threshold-dependent is_missing_asos in accepted panel: {k}")
            if flags == {"1"}:
                surface.add(k)
    return surface, hashes


def prove_left_edge_forecast_expansion(
    *,
    station: str,
    first_date: str,
    differences: list[dict[str, Any]],
    index: dict[str, Any],
    corrected_report_root: Path,
    accepted_source_manifest_root: Path,
    forecast_dataset_root: Path,
) -> dict[str, Any] | None:
    if not differences:
        return None
    if any(item["key"][1] != first_date for item in differences):
        return None
    if any(item["field"] not in FORECAST_DIFF_FIELDS for item in differences):
        return None

    diff_fields = {item["field"] for item in differences}
    direct_models = {
        model for model, fields in DIRECT_FORECAST_FIELDS_BY_MODEL.items() if fields & diff_fields
    }
    if not direct_models:
        return None
    if diff_fields & DERIVED_FORECAST_FIELDS:
        # A derived consensus/disagreement delta is accepted only alongside a
        # directly changed model feature on the same left-edge date.
        direct_fields = set().union(*(DIRECT_FORECAST_FIELDS_BY_MODEL[m] for m in direct_models))
        if not diff_fields & direct_fields:
            return None

    report_dir = corrected_report_root / station
    panel_config_path = report_dir / "PANEL_CONFIG.json"
    if not panel_config_path.is_file():
        raise OverlapAuditError(f"accepted corrected PANEL_CONFIG missing: {station}")
    panel_config_sha = sha256_file(panel_config_path)
    config_contract = index.get("stations", {}).get(station, {}).get("artifacts", {}).get("panel_config", {})
    if int(config_contract.get("bytes", -1)) != panel_config_path.stat().st_size or config_contract.get("sha256") != panel_config_sha:
        raise OverlapAuditError(f"accepted corrected PANEL_CONFIG identity mismatch: {station}")
    panel_config = json.loads(panel_config_path.read_text(encoding="utf-8"))

    forecast_contract = panel_config.get("inputs", {}).get("forecast", {})
    manifest_path = _resolve_manifest(
        accepted_source_manifest_root, station, str(forecast_contract.get("manifest_path", ""))
    )
    manifest_sha = sha256_file(manifest_path)
    if manifest_sha != str(forecast_contract.get("manifest_sha256", "")):
        raise OverlapAuditError(f"accepted forecast source manifest identity mismatch: {station}")
    source_manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    accepted_month = first_date[:7]
    if str(source_manifest.get("partition_start_month")) != accepted_month:
        return None
    checkpoint_sha = str(source_manifest.get("checkpoint_sha256", ""))
    checkpoint_path = forecast_dataset_root / "checkpoint" / "versions" / f"{checkpoint_sha}.json"
    if not checkpoint_path.is_file() or sha256_file(checkpoint_path) != checkpoint_sha:
        raise OverlapAuditError(f"frozen forecast checkpoint identity mismatch: {station}")
    checkpoint = json.loads(checkpoint_path.read_text(encoding="utf-8"))
    predecessor = previous_month(accepted_month)
    predecessor_state = checkpoint.get("months", {}).get(predecessor)
    if not isinstance(predecessor_state, dict):
        return None

    accepted_sources = source_manifest.get("sources", [])
    if any(str(item.get("partition")) < accepted_month for item in accepted_sources):
        return None

    decision_times_by_model: dict[str, list[datetime]] = {model: [] for model in direct_models}
    for item in differences:
        field = item["field"]
        for model in direct_models:
            if field in DIRECT_FORECAST_FIELDS_BY_MODEL[model] or field in DERIVED_FORECAST_FIELDS:
                decision_times_by_model[model].append(parse_utc(item["key"][2]))

    proof_objects: dict[str, dict[str, Any]] = {}
    for model in sorted(direct_models):
        suffix = f"model={model}/station={station}/{accepted_month}/forecast_{accepted_month}.csv.gz"
        matches = [
            (relative, identity)
            for relative, identity in predecessor_state.get("objects", {}).items()
            if str(relative).endswith(suffix)
        ]
        if len(matches) != 1:
            return None
        relative, identity = matches[0]
        local_path = forecast_dataset_root / "months" / predecessor / str(relative).removeprefix("shards/")
        if not local_path.is_file():
            local_path = forecast_dataset_root / "months" / predecessor / str(relative)
        if not local_path.is_file():
            raise OverlapAuditError(f"predecessor spillover shard missing: {station}/{model}")
        actual_sha = sha256_file(local_path)
        if actual_sha != str(identity.get("sha256")) or local_path.stat().st_size != int(identity.get("size_bytes", -1)):
            raise OverlapAuditError(f"predecessor spillover shard identity mismatch: {station}/{model}")

        needed = decision_times_by_model[model]
        eligible_decisions: set[str] = set()
        for row in read_gzip_csv(local_path):
            if row.get("station") != station or row.get("model") != model:
                raise OverlapAuditError(f"predecessor spillover station/model substitution: {station}/{model}")
            available = parse_utc(str(row["assumed_available_at_utc"]))
            valid = parse_utc(str(row["valid_time_utc"]))
            for decision in needed:
                if available <= decision <= valid <= decision + timedelta(hours=24):
                    eligible_decisions.add(decision.strftime("%Y-%m-%dT%H:%M:%SZ"))
        required = {d.strftime("%Y-%m-%dT%H:%M:%SZ") for d in needed}
        if not required.issubset(eligible_decisions):
            return None
        proof_objects[model] = {
            "checkpoint_partition": predecessor,
            "relative": str(relative),
            "bytes": local_path.stat().st_size,
            "sha256": actual_sha,
            "eligible_changed_decisions": sorted(required),
        }

    return {
        "station": station,
        "accepted_first_local_date": first_date,
        "accepted_partition_start_month": accepted_month,
        "predecessor_partition_month": predecessor,
        "checkpoint_sha256": checkpoint_sha,
        "accepted_source_manifest_sha256": manifest_sha,
        "corrected_panel_config_sha256": panel_config_sha,
        "changed_fields": sorted(diff_fields),
        "spillover_objects": proof_objects,
    }


def load_accepted_c0(
    root: Path, index_path: Path
) -> tuple[dict[tuple[str, str, str], dict[str, str]], dict[str, str], dict[str, Any]]:
    if sha256_file(index_path) != ACCEPTED_C0_INDEX_SHA256:
        raise OverlapAuditError("accepted corrected-C0 index identity mismatch")
    index = json.loads(index_path.read_text(encoding="utf-8"))
    if index.get("verdict") != "PASS":
        raise OverlapAuditError("accepted corrected-C0 index is not PASS")
    rows: dict[tuple[str, str, str], dict[str, str]] = {}
    hashes: dict[str, str] = {}
    for station in C1_STATIONS:
        path = root / station / "training_view.csv.gz"
        if not path.is_file():
            raise OverlapAuditError(f"accepted C0 training view missing: {path}")
        actual_sha = sha256_file(path)
        contract = index.get("stations", {}).get(station, {}).get("artifacts", {}).get("view", {})
        if int(contract.get("bytes", -1)) != path.stat().st_size or contract.get("sha256") != actual_sha:
            raise OverlapAuditError(f"accepted C0 training view identity mismatch: {station}")
        hashes[station] = actual_sha
        for row in read_gzip_csv(path):
            k = key(row)
            if k in rows:
                raise OverlapAuditError(f"duplicate accepted C0 key: {k}")
            rows[k] = row
    return rows, hashes, index


def load_accepted_lav(path: Path) -> tuple[dict[tuple[str, str, str], dict[str, str]], str]:
    if not path.is_file():
        raise OverlapAuditError(f"accepted C1 LAV artifact missing: {path}")
    artifact_sha = sha256_file(path)
    if artifact_sha != ACCEPTED_C1_LAV_FEATURE_SHA256:
        raise OverlapAuditError("accepted C1 LAV feature artifact identity mismatch")
    rows: dict[tuple[str, str, str], dict[str, str]] = {}
    for row in read_gzip_csv(path):
        if row.get("station") not in C1_STATIONS:
            continue
        if row.get("availability_lag_minutes") != "30":
            continue
        k = key(row)
        if k in rows:
            raise OverlapAuditError(f"duplicate accepted primary LAV key: {k}")
        rows[k] = row
    return rows, artifact_sha


def load_rebuilt(panel_root: Path) -> tuple[dict[tuple[str, str, str], dict[str, str]], int]:
    rows: dict[tuple[str, str, str], dict[str, str]] = {}
    overlap_extra = 0
    for path in sorted(panel_root.glob("station=*/month=*/training_view.csv.gz")):
        for row in read_gzip_csv(path):
            if row.get("station") not in C1_STATIONS:
                continue
            if not ("2025-09-01" <= row.get("event_local_date", "") <= "2026-06-29"):
                continue
            k = key(row)
            if k in rows:
                raise OverlapAuditError(f"duplicate rebuilt overlap key: {k}")
            rows[k] = row
    return rows, overlap_extra


def audit(
    panel_root: Path,
    accepted_c0_root: Path,
    accepted_c0_index: Path,
    accepted_lav: Path,
    accepted_panel_root: Path,
    accepted_corrected_report_root: Path,
    accepted_source_manifest_root: Path,
    forecast_dataset_root: Path,
    rebuilt_prepared_root: Path,
    tolerance: float = 1e-6,
) -> dict[str, Any]:
    accepted_c0, c0_hashes, index = load_accepted_c0(accepted_c0_root, accepted_c0_index)
    accepted_lav_rows, lav_hash = load_accepted_lav(accepted_lav)
    missing_asos_surface, accepted_panel_hashes = load_accepted_missing_asos_surface(accepted_panel_root, index)
    rebuilt, _ = load_rebuilt(panel_root)
    accepted_keys = set(accepted_c0)
    lav_keys = set(accepted_lav_rows)
    if lav_keys != accepted_keys:
        raise OverlapAuditError(
            f"accepted C0/C1 key mismatch: c0={len(accepted_keys)} lav={len(lav_keys)} "
            f"missing_lav={len(accepted_keys-lav_keys)} extra_lav={len(lav_keys-accepted_keys)}"
        )
    missing_keys = sorted(accepted_keys - set(rebuilt))
    extra_keys = sorted(set(rebuilt) - accepted_keys)
    differences: Counter[str] = Counter()
    examples: list[dict[str, Any]] = []
    all_differences: list[dict[str, Any]] = []
    fields = (*C0_FIELDS, *LABEL_FIELDS, *LAV_FIELDS)
    for k in sorted(accepted_keys & set(rebuilt)):
        expected = dict(accepted_c0[k])
        expected.update({
            field: accepted_lav_rows[k].get(ACCEPTED_LAV_FIELD_MAP[field], "")
            for field in LAV_FIELDS
        })
        actual = rebuilt[k]
        for field in fields:
            a = expected.get(field, "")
            b = actual.get(field, "")
            if not equal_value(field, a, b, tolerance):
                differences[field] += 1
                all_differences.append({"key": list(k), "field": field, "accepted": a, "rebuilt": b})
                if len(examples) < 50:
                    examples.append({"key": list(k), "field": field, "accepted": a, "rebuilt": b})

    proven_asos_extra_keys = sorted(set(extra_keys) & missing_asos_surface)
    unexpected_extra_keys = sorted(set(extra_keys) - missing_asos_surface)
    missing_expected_asos_extra_keys = sorted(missing_asos_surface - set(extra_keys))
    extra_keys_equal_missing_asos_surface = set(extra_keys) == missing_asos_surface
    first_date_by_station = {
        station: min(k[1] for k in accepted_keys if k[0] == station)
        for station in C1_STATIONS
    }
    left_edge_proofs: dict[str, Any] = {}
    observation_source_divergence_proofs: dict[str, Any] = {}
    unproven_differences: list[dict[str, Any]] = []
    for station in C1_STATIONS:
        station_diffs = [item for item in all_differences if item["key"][0] == station]
        if not station_diffs:
            continue
        direct_observation_diffs = [
            item for item in station_diffs if item["field"] in DIRECT_OBSERVATION_FIELDS
        ]
        forecast_diffs = [
            item for item in station_diffs if item["field"] in FORECAST_DIFF_FIELDS
        ]
        downstream_lav_diffs = [
            item for item in station_diffs if item["field"] in DOWNSTREAM_LAV_FIELDS
        ]
        classified_ids = {id(item) for item in (*direct_observation_diffs, *forecast_diffs, *downstream_lav_diffs)}
        unclassified = [item for item in station_diffs if id(item) not in classified_ids]

        observation_proof = prove_klax_observation_source_divergence(
            station=station,
            differences=direct_observation_diffs,
            index=index,
            corrected_report_root=accepted_corrected_report_root,
            accepted_source_manifest_root=accepted_source_manifest_root,
            rebuilt_prepared_root=rebuilt_prepared_root,
        )
        if observation_proof is not None:
            observation_source_divergence_proofs[station] = observation_proof

        forecast_proof = prove_left_edge_forecast_expansion(
            station=station,
            first_date=first_date_by_station[station],
            differences=forecast_diffs,
            index=index,
            corrected_report_root=accepted_corrected_report_root,
            accepted_source_manifest_root=accepted_source_manifest_root,
            forecast_dataset_root=forecast_dataset_root,
        )
        if forecast_proof is not None:
            left_edge_proofs[station] = forecast_proof

        proven_observation_fields_by_key: dict[tuple[str, str, str], set[str]] = {}
        if observation_proof is not None:
            for item in direct_observation_diffs:
                proven_observation_fields_by_key.setdefault(tuple(item["key"]), set()).add(item["field"])
        proven_forecast_fields_by_key: dict[tuple[str, str, str], set[str]] = {}
        if forecast_proof is not None:
            for item in forecast_diffs:
                proven_forecast_fields_by_key.setdefault(tuple(item["key"]), set()).add(item["field"])

        if direct_observation_diffs and observation_proof is None:
            unproven_differences.extend(direct_observation_diffs)
        if forecast_diffs and forecast_proof is None:
            unproven_differences.extend(forecast_diffs)
        unproven_differences.extend(unclassified)

        for item in downstream_lav_diffs:
            item_key = tuple(item["key"])
            observation_fields = proven_observation_fields_by_key.get(item_key, set())
            forecast_fields = proven_forecast_fields_by_key.get(item_key, set())
            if item["field"] == "lav_first_remaining_minus_current_temp_f":
                explained = "current_temp_f" in observation_fields
            elif item["field"] == "lav_remaining_max_minus_operator_base_f":
                explained = (
                    "max_temp_so_far_f" in observation_fields
                    or "consensus_remaining_max_f" in forecast_fields
                )
            else:
                explained = False
            if not explained:
                unproven_differences.append(item)
    verdict = (
        "PASS"
        if not missing_keys and extra_keys_equal_missing_asos_surface and not unproven_differences
        else "FAIL"
    )
    return {
        "schema_version": 1,
        "audit_id": "full_history_c1_overlap_reconstruction_v1",
        "verdict": verdict,
        "model_scoring_performed": False,
        "accepted_decision_count": len(accepted_keys),
        "rebuilt_overlap_decision_count": len(rebuilt),
        "accepted_keys_missing_from_rebuilt": len(missing_keys),
        "rebuilt_extra_overlap_keys": len(extra_keys),
        "proven_frozen_missing_asos_extra_keys": len(proven_asos_extra_keys),
        "extra_overlap_keys_equal_frozen_missing_asos_surface": extra_keys_equal_missing_asos_surface,
        "unexpected_extra_overlap_keys": len(unexpected_extra_keys),
        "unexpected_extra_overlap_key_examples": [list(k) for k in unexpected_extra_keys[:50]],
        "missing_expected_missing_asos_extra_keys": len(missing_expected_asos_extra_keys),
        "missing_expected_missing_asos_extra_key_examples": [list(k) for k in missing_expected_asos_extra_keys[:50]],
        "field_difference_counts": dict(sorted(differences.items())),
        "difference_examples": examples,
        "unproven_field_difference_count": len(unproven_differences),
        "unproven_field_difference_examples": unproven_differences[:50],
        "proven_left_edge_expansion_station_count": len(left_edge_proofs),
        "proven_left_edge_expansions": left_edge_proofs,
        "proven_observation_source_divergence_station_count": len(observation_source_divergence_proofs),
        "proven_observation_source_divergences": observation_source_divergence_proofs,
        "accepted_identities": {
            "c0_index_sha256": sha256_file(accepted_c0_index),
            "c0_training_view_sha256_by_station": c0_hashes,
            "corrected_panel_sha256_by_station": accepted_panel_hashes,
            "c1_lav_feature_artifact_sha256": lav_hash,
            "c1_primary_availability_lag_minutes": 30,
        },
    }


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--panel-root", type=Path, required=True)
    p.add_argument("--accepted-c0-root", type=Path, required=True)
    p.add_argument("--accepted-c0-index", type=Path, required=True)
    p.add_argument("--accepted-lav-features", type=Path, required=True)
    p.add_argument("--accepted-panel-root", type=Path, required=True)
    p.add_argument("--accepted-corrected-report-root", type=Path, required=True)
    p.add_argument("--accepted-source-manifest-root", type=Path, required=True)
    p.add_argument("--forecast-dataset-root", type=Path, required=True)
    p.add_argument("--rebuilt-prepared-root", type=Path, required=True)
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--numeric-tolerance", type=float, default=1e-6)
    args = p.parse_args()
    try:
        result = audit(
            args.panel_root,
            args.accepted_c0_root,
            args.accepted_c0_index,
            args.accepted_lav_features,
            args.accepted_panel_root,
            args.accepted_corrected_report_root,
            args.accepted_source_manifest_root,
            args.forecast_dataset_root,
            args.rebuilt_prepared_root,
            args.numeric_tolerance,
        )
        args.output.parent.mkdir(parents=True, exist_ok=True)
        tmp = args.output.with_name(args.output.name + ".tmp")
        tmp.write_text(json.dumps(result, sort_keys=True, indent=2) + "\n", encoding="utf-8")
        os.replace(tmp, args.output)
    except (OSError, ValueError, KeyError, json.JSONDecodeError, OverlapAuditError) as exc:
        print(f"ERROR: {exc}")
        return 2
    print(json.dumps({k: result[k] for k in ("verdict", "accepted_decision_count", "accepted_keys_missing_from_rebuilt", "field_difference_counts")}, sort_keys=True))
    return 0 if result["verdict"] == "PASS" else 2


if __name__ == "__main__":
    raise SystemExit(main())
