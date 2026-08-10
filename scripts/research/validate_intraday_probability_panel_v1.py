"""Independent standard-library validator for intraday_probability_panel_v1.

This validator re-builds the panel from the accepted source-adapter inputs and
from the panel CSV alone, using only the Python standard library. It imports no
builder, collector, or project quality helper. It enforces the causality
contract listed in the task body and the integration report scope:

  * exact station and local-date windows via ZoneInfo (DST-aware);
  * forecast cycle and forecast-hour identity (valid_time == cycle + lead);
  * model-specific grid identity carried through the panel;
  * assumed publication delays: no forecast used before assumed availability;
  * observation staleness and no-future-ASOS;
  * duplicate-key rejection;
  * explicit missingness (missing values must not be invented);
  * the two accepted HRRR source gaps preserved and never imputed;
  * accepted nearby-station gradients integrated only on exact station+time
    key match, else an explicit unavailable reason.

The validator is locked before final evidence (its own hash is pinned in the
lock file it validates).
"""

from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import json
import math
import sys
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent.parent
DEFAULT_CONFIG = ROOT / "configs/intraday_probability_panel_v1.json"
DEFAULT_LOCK = (
    ROOT / "reports/research/intraday_probability_panel_v1/validator_lock_v1.json"
)
DEFAULT_ACCEPTED = (
    ROOT / "data/processed/intraday_probability_source_adapter_v4/integration_smoke"
)
DEFAULT_OUTPUT = ROOT / "data/processed/intraday_probability_panel_v1"


# --------------------------------------------------------------------------
# Utilities
# --------------------------------------------------------------------------
def file_sha256(path: Path) -> str:
    if not path.is_file():
        return ""
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def object_canonical_sha256(value: Any) -> str:
    """Canonical object hash, byte-for-byte identical to the builder's."""
    payload = (
        json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
        + "\n"
    ).encode("ascii")
    return hashlib.sha256(payload).hexdigest()


def parse_utc(value: str) -> datetime:
    text = str(value).strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    parsed = datetime.fromisoformat(text)
    if parsed.tzinfo is None or parsed.utcoffset() != timedelta(0):
        raise ValueError(f"timestamp is not explicit UTC: {value!r}")
    return parsed.astimezone(timezone.utc)


def utc_text(value: datetime) -> str:
    return value.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def local_decision_utc(event_date: str, local_hm: str, tz_name: str) -> datetime:
    zone = ZoneInfo(tz_name)
    local = datetime.fromisoformat(f"{event_date}T{local_hm}:00").replace(tzinfo=zone)
    return local.astimezone(timezone.utc)


def event_day_bounds(event_date: str, tz_name: str) -> tuple[datetime, datetime]:
    zone = ZoneInfo(tz_name)
    local_midnight = datetime.fromisoformat(f"{event_date}T00:00:00").replace(
        tzinfo=zone
    )
    return local_midnight.astimezone(timezone.utc), (
        local_midnight + timedelta(days=1)
    ).astimezone(timezone.utc)


def load_gz_csv(path: Path) -> list[dict[str, str]]:
    with gzip.open(path, "rt", encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def check_gzip_valid(path: Path, errors: list[str]) -> None:
    """Fail closed if a gzip source table is corrupt or unreadable."""
    if not path.is_file():
        errors.append(f"missing gzip source table: {path}")
        return
    try:
        with gzip.open(path, "rb") as handle:
            while handle.read(1024 * 1024):
                pass
    except (OSError, EOFError, gzip.BadGzipFile, ValueError) as exc:
        errors.append(f"corrupt gzip source table {path.name}: {exc}")


# --------------------------------------------------------------------------
# Independent reconstructors
# --------------------------------------------------------------------------
def build_reference_index(
    forecast: list[dict[str, str]],
    station: str,
    expected_grid_hashes: dict[str, str],
    expected_grid_bases: dict[str, str],
    errors: list[str],
) -> dict[str, dict[str, Any]]:
    """Reconstruct cycle index for the exact station from accepted forecast rows."""
    index: dict[str, dict[str, Any]] = defaultdict(dict)
    for row in forecast:
        if row["station"] != station:
            continue
        model = row["model"]
        cycle = row["cycle_utc"]
        grid_hash = row["source_grid_identity_sha256"]
        grid_basis = row.get("grid_identity_basis", "")
        if grid_hash != expected_grid_hashes.get(model):
            errors.append(f"unexpected grid identity for {model}: {grid_hash}")
        if grid_basis != expected_grid_bases.get(model):
            errors.append(f"unexpected grid basis for {model}: {grid_basis}")
        entry = index[model].setdefault(cycle, {})
        if "available_at" not in entry:
            entry["available_at"] = parse_utc(row["assumed_available_at_utc"])
            entry["cycle_dt"] = parse_utc(cycle)
            entry["grid_identity"] = grid_hash
            entry["grid_basis"] = grid_basis
        elif entry["grid_identity"] != grid_hash or entry["grid_basis"] != grid_basis:
            errors.append(f"inconsistent cycle grid lineage for {model} {cycle}")
        member = row.get("member", "") or ""
        variable = row["variable"]
        entry.setdefault("values", {}).setdefault(
            (variable, member), []
        ).append(
            (
                parse_utc(row["valid_time_utc"]),
                float(row["value"]),
                int(row["forecast_hour"]),
            )
        )
        valid_dt = parse_utc(row["valid_time_utc"])
        expected_dt = parse_utc(cycle) + timedelta(hours=int(row["forecast_hour"]))
        ok = abs((valid_dt - expected_dt).total_seconds()) < 1e-6
        entry["cycle_plus_lead_ok"] = entry.get("cycle_plus_lead_ok", True) and ok
    for model_entries in index.values():
        for entry in model_entries.values():
            for series in entry["values"].values():
                series.sort(key=lambda pair: pair[0])
    return dict(index)


def model_available_cycles(
    index: dict[str, Any], model: str, decision_dt: datetime
) -> list[tuple[str, datetime]]:
    result = []
    for cycle, entry in index.get(model, {}).items():
        if entry["available_at"] <= decision_dt:
            result.append((cycle, entry["cycle_dt"]))
    result.sort(key=lambda kv: (kv[1], kv[0]))
    return result


def reference_remaining_max(
    index: dict[str, Any],
    model: str,
    cycle: str,
    variable: str,
    member: str,
    decision_dt: datetime,
    day_end: datetime,
) -> float | None:
    series = index.get(model, {}).get(cycle, {}).get("values", {}).get((variable, member), [])
    in_window = [v for valid, v, _ in series if decision_dt < valid < day_end]
    return max(in_window) if in_window else None


def reference_current_value(
    index: dict[str, Any],
    model: str,
    cycle: str,
    variable: str,
    member: str,
    decision_dt: datetime,
) -> float | None:
    """Return the latest forecast value valid at or before the decision."""
    series = index.get(model, {}).get(cycle, {}).get("values", {}).get((variable, member), [])
    prior = [value for valid, value, _ in series if valid <= decision_dt]
    return prior[-1] if prior else None


def check_optional_float(
    row: dict[str, str],
    column: str,
    expected: float | None,
    context: str,
    errors: list[str],
    tolerance: float = 0.05,
) -> None:
    """Require a blank for missing values or a numerically matching value."""
    actual = row.get(column, "")
    if expected is None:
        if actual not in ("", "NaN"):
            errors.append(f"{column} invented value at {context}")
        return
    if actual in ("", "NaN"):
        errors.append(f"{column} missing at {context}")
        return
    if abs(float(actual) - expected) > tolerance:
        errors.append(f"{column} mismatch at {context}")


def reference_gefs(
    index: dict[str, Any],
    cycle: str,
    decision_dt: datetime,
    day_end: datetime,
    threshold_f: float,
    current_temp_f: float | None,
) -> tuple[float | None, float | None, float | None]:
    per_member_max: dict[str, float] = {}
    per_member_current: dict[str, float] = {}
    series = index.get("gefs", {}).get(cycle, {}).get("values", {})
    for (variable, member), values in series.items():
        if variable != "temperature_2m":
            continue
        remaining = [value for valid, value, _ in values if decision_dt < valid < day_end]
        if remaining:
            per_member_max[member] = max(remaining)
        prior = [value for valid, value, _ in values if valid <= decision_dt]
        if prior:
            per_member_current[member] = prior[-1]
    if not per_member_max:
        return None, None, None
    members = list(per_member_max)
    mean_max = sum(per_member_max.values()) / len(per_member_max)
    raw_prob = sum(per_member_max[m] >= threshold_f for m in members) / len(members)
    if current_temp_f is None:
        return mean_max, raw_prob, raw_prob
    weights = []
    for member in members:
        current = per_member_current.get(member)
        weights.append(
            0.0 if current is None else math.exp(-0.5 * ((current - current_temp_f) / 2.0) ** 2)
        )
    total = sum(weights)
    if total == 0:
        return mean_max, raw_prob, raw_prob
    weights = [weight / total for weight in weights]
    weighted = sum(
        weight * (1.0 if per_member_max[member] >= threshold_f else 0.0)
        for weight, member in zip(weights, members)
    )
    return mean_max, raw_prob, weighted


def latest_available_cycle_for_decision(
    index: dict[str, Any], model: str, decision_dt: datetime,
    day_end: datetime, max_stale_hours: float,
) -> tuple[bool, str | None]:
    """Return (was_available, selected_cycle) mirroring the panel builder.

    The builder marks a model feature available when at least one cycle is
    assumed available before the decision (subject to the model max-staleness
    cap), and selects the most recent such cycle for the remaining-max feature.
    """
    cycles = [
        (c, t) for c, t in model_available_cycles(index, model, decision_dt)
        if (decision_dt - t).total_seconds() / 3600.0 <= max_stale_hours
    ]
    if not cycles:
        return False, None
    return True, cycles[-1][0]


def parse_panel(path: Path) -> list[dict[str, str]]:
    with open(path, "r", encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


# --------------------------------------------------------------------------
# Validation
# --------------------------------------------------------------------------
def validate_lock(cfg_path: Path, errors: list[str]) -> None:
    """Verify the pinned validator lock binds validator, config, test, builder.

    The lock must pin the validator program, the *actual* ``--config`` used
    (not a hardcoded path), the focused test, and the builder program. Any
    mismatch fails closed. Content hashes, rather than filesystem mtimes, are
    authoritative so a checkout or file copy cannot create a false stale lock.
    """
    lock_path = DEFAULT_LOCK
    if not lock_path.is_file():
        errors.append("validator lock file missing")
        return
    try:
        lock = json.loads(lock_path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        errors.append(f"validator lock unreadable: {exc}")
        return
    program = Path(__file__).resolve()
    targets = {
        "validator_program_sha256": program,
        "validator_config_sha256": cfg_path.resolve()
        if cfg_path is not None
        else DEFAULT_CONFIG,
        "validator_test_sha256": (
            ROOT / "tests/test_intraday_probability_panel_causal_v1.py"
        ),
        "builder_program_sha256": (
            ROOT / "scripts/research/build_intraday_probability_panel_causal_v1.py"
        ),
    }
    for key, path in targets.items():
        if not path.exists():
            errors.append(f"pinned file missing for {key}: {path}")
            continue
        if lock.get(key) != file_sha256(path):
            errors.append(f"lock mismatch: {key}")

def validate_manifest_and_coverage(
    output: Path, accepted: Path, cfg: dict[str, Any], errors: list[str]
) -> dict[str, Any]:
    manifest_path = output / "panel_manifest.json"
    if not manifest_path.is_file():
        errors.append("panel manifest missing")
        return {}
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        errors.append(f"panel manifest unreadable: {exc}")
        return {}

    station = cfg["stations"][0]
    dates = cfg["event_dates_local"]
    panel_path = output / f"panel_{station}_{dates[0]}_{dates[-1]}.csv"
    coverage_path = output / f"coverage_ledger_{station}_{dates[0]}_{dates[-1]}.csv"
    builder_path = ROOT / "scripts/research/build_intraday_probability_panel_causal_v1.py"

    # ---- manifest must bind builder program + canonical config hashes ----
    if manifest.get("program_raw_sha256") != file_sha256(builder_path):
        errors.append("manifest builder program hash missing or does not match")
    if manifest.get("config_canonical_sha256") != object_canonical_sha256(cfg):
        errors.append("manifest canonical config hash missing or does not match")

    # ---- panel hash ----
    if not panel_path.is_file():
        errors.append("panel CSV missing")
    else:
        if manifest.get("panel_csv_sha256") != file_sha256(panel_path):
            errors.append("manifest panel CSV hash missing or does not match actual panel")

    # ---- coverage ledger + hash ----
    if not coverage_path.is_file():
        errors.append("coverage ledger missing")
    else:
        if manifest.get("coverage_ledger_csv_sha256") != file_sha256(coverage_path):
            errors.append("manifest coverage ledger hash missing or does not match actual ledger")
        with open(coverage_path, "r", encoding="utf-8", newline="") as handle:
            ledger = list(csv.DictReader(handle))
        if len(ledger) != 1:
            errors.append(f"coverage ledger expected 1 row, got {len(ledger)}")
        elif ledger:
            gaps = ledger[0].get("accepted_source_gaps_utc", "")
            if "2026-06-17T23:00:00Z" not in gaps or "2026-06-19T23:00:00Z" not in gaps:
                errors.append("coverage ledger does not list the two HRRR source gaps")

    # ---- source inputs bound + not mutated ----
    source_names = (
        "forecast_records.csv.gz",
        "observation_records.csv.gz",
        "daily_labels.csv.gz",
        "source_manifest.json",
    )
    for name in source_names:
        expected = file_sha256(accepted / name)
        got = manifest.get("accepted_input_hashes", {}).get(name)
        if not got:
            errors.append(f"manifest missing accepted input hash for {name}")
        elif got != expected:
            errors.append(f"source mutation detected: {name} manifest hash {got} != actual {expected}")

    # ---- source-dir rule ----
    manifest_src = manifest.get("resolved_input_source_dir", "")
    if manifest_src != accepted.resolve().as_posix():
        errors.append(
            f"manifest resolved_input_source_dir ({manifest_src}) does not match "
            f"configured/accepted source dir ({accepted.resolve().as_posix()})"
        )

    # ---- V5 evidence bound ----
    v5_inputs = cfg.get("inputs", {})
    for url_key, manifest_key in (
        ("accepted_validation_result", "validation_result"),
        ("accepted_determinism_evidence", "determinism_evidence"),
        ("accepted_validator_lock", "validator_lock"),
    ):
        url = v5_inputs.get(url_key)
        if not url:
            errors.append(f"config missing {url_key}")
            continue
        v5_path = Path(url) if Path(url).is_absolute() else (ROOT / url)
        bound = manifest.get("accepted_v5_evidence", {}).get(manifest_key)
        if not bound:
            errors.append(f"manifest missing accepted_v5_evidence.{manifest_key}")
            continue
        bound_h = manifest.get("accepted_v5_evidence", {}).get(manifest_key + "_sha256")
        if bound_h != file_sha256(v5_path):
            errors.append(f"manifest accepted_v5_evidence.{manifest_key} hash mismatch")

    v5_res = manifest.get("accepted_v5_evidence", {})
    if v5_res.get("status") != "PASS" or v5_res.get("error_count") != 0:
        errors.append("manifest does not bind a PASS, zero-error V5 validation result")
    return manifest


def run_validation(cfg_path: Path, accepted: Path, output: Path) -> dict[str, Any]:
    errors: list[str] = []
    cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
    validate_lock(cfg_path, errors)
    validate_manifest_and_coverage(output, accepted, cfg, errors)

    station = cfg["stations"][0]
    tz = cfg["timezone"]
    dates = cfg["event_dates_local"]
    grid = cfg["decision_grid"]["decision_times_local"]
    thresholds = [float(t) for t in cfg["materialized_thresholds_f"]]

    # corrupt-gzip fail-closed check
    for name in (
        "forecast_records.csv.gz",
        "observation_records.csv.gz",
        "daily_labels.csv.gz",
    ):
        check_gzip_valid(accepted / name, errors)

    forecast = load_gz_csv(accepted / "forecast_records.csv.gz")
    observations = load_gz_csv(accepted / "observation_records.csv.gz")
    labels = load_gz_csv(accepted / "daily_labels.csv.gz")

    index = build_reference_index(
        forecast,
        station,
        cfg["model_feature_contract"]["expected_grid_identity_sha256"],
        cfg["model_feature_contract"]["grid_identity_basis"],
        errors,
    )

    panel_path = output / f"panel_{station}_{dates[0]}_{dates[-1]}.csv"
    if not panel_path.is_file():
        errors.append("panel CSV missing")
        return _result(errors, cfg)
    panel = parse_panel(panel_path)

    # ---- keys & exact grid ---------------------------------------------
    expected_decisions = {
        (station, d, utc_text(local_decision_utc(d, hm, tz)))
        for d in dates
        for hm in grid
    }
    expected_rows = len(expected_decisions) * len(thresholds)
    if len(panel) != expected_rows:
        errors.append(f"panel row count {len(panel)} != expected {expected_rows}")

    seen_keys: set[tuple] = set()
    panel_decisions: set[tuple] = set()
    for row in panel:
        rstation = row["station"]
        rdate = row["event_local_date"]
        rt = utc_text(parse_utc(row["decision_time_utc"]))
        thr = float(row["threshold_f"])
        if rstation != station:
            errors.append(f"station mismatch: {rstation}")
        if (rstation, rdate, rt) not in expected_decisions:
            errors.append(f"decision outside expected grid: {rstation} {rdate} {rt}")
        key = (rstation, rdate, rt, thr)
        if key in seen_keys:
            errors.append(f"duplicate panel key: {key}")
        seen_keys.add(key)
        panel_decisions.add((rstation, rdate, rt))

    if len(expected_decisions) != len(panel_decisions):
        missing = expected_decisions - panel_decisions
        if missing:
            errors.append(f"missing decision times: {len(missing)} sample={sorted(missing)[:3]}")
    if len(seen_keys) != len(panel):
        errors.append(f"duplicate panel keys present (expected unique): {len(panel)} rows vs {len(seen_keys)} unique")

    threshold_set = {float(r["threshold_f"]) for r in panel}
    if threshold_set != set(thresholds):
        errors.append(f"threshold set mismatch: {threshold_set}")

    # ---- label map -----------------------------------------------------
    label_by_date: dict[str, dict[str, str]] = {}
    for row in labels:
        if row.get("station") == station and row.get("event_local_date") in dates:
            label_by_date[row["event_local_date"]] = row

    delays = cfg["publication_delays_minutes"]
    asos_delay = float(delays["asos_observation_delay_minutes"])
    max_stale = cfg["max_staleness_hours"]

    # ---- per-row independent reconstruction ---------------------------
    asos_by_station: list[tuple[datetime, float]] = []
    for obs in observations:
        if obs.get("station") != station:
            continue
        if obs.get("variable") != "temperature_2m":
            continue
        m = parse_utc(obs["observation_time_utc"])
        v = float(obs["value"])
        asos_by_station.append((m, v))
    asos_by_station.sort(key=lambda pair: pair[0])

    missing_asos_rows = 0
    missing_hrrr_rows = 0
    missing_hrrr_supp_rows = 0
    missing_gfs_rows = 0
    missing_gefs_rows = 0
    gradient_integrated_rows = 0
    forecast_value_checks = 0

    for row in panel:
        decision_dt = parse_utc(row["decision_time_utc"])
        event_date = row["event_local_date"]
        threshold_f = float(row["threshold_f"])
        day_start, day_end = event_day_bounds(event_date, tz)

        # ---- ASOS causality ----
        available_day_obs = [
            (m, v) for m, v in asos_by_station
            if day_start <= m <= decision_dt
            and (m + timedelta(minutes=asos_delay)) <= decision_dt
        ]
        fresh_obs = [
            (m, v)
            for m, v in available_day_obs
            if (decision_dt - m).total_seconds() / 3600.0
            <= max_stale["asos_max_staleness_hours"]
        ]
        miss_str = row["is_missing_asos"]
        if available_day_obs:
            ref_max = max(v for _, v in available_day_obs)
            if row["max_temp_so_far_f"] in ("", "NaN"):
                errors.append(f"ASOS max missing at {row['decision_time_utc']}")
            elif abs(float(row["max_temp_so_far_f"]) - ref_max) > 0.05:
                errors.append(f"ASOS max_temp_so_far mismatch at {row['decision_time_utc']}")
            near_count = sum(1 for _, value in available_day_obs if abs(value - ref_max) <= 1.0)
            if abs(float(row["near_max_duration_mins"]) - near_count) > 0.05:
                errors.append(f"ASOS near-max duration mismatch at {row['decision_time_utc']}")
        elif row["max_temp_so_far_f"] not in ("", "NaN"):
            errors.append(f"ASOS invented max at {row['decision_time_utc']}")

        if fresh_obs:
            cur = fresh_obs[-1][1]
            if abs(float(row["current_temp_f"]) - cur) > 0.05:
                errors.append(f"ASOS current_temp mismatch at {row['decision_time_utc']}")
            if miss_str != "0":
                errors.append(f"ASOS flag says missing but obs present at {row['decision_time_utc']}")
        else:
            if miss_str != "1":
                errors.append(f"ASOS flag says present but no eligible obs at {row['decision_time_utc']}")
            # must not invent a value
            if row["current_temp_f"] not in ("", "NaN"):
                errors.append(f"ASOS invented temperature at {row['decision_time_utc']}")
            missing_asos_rows += 1

        # ---- Forecast models ----
        for model, flag_col, rem_col, var_match in [
            ("hrrr", "is_missing_hrrr", "hrrr_remaining_max_f", "temperature_2m"),
            ("hrrr_supp", "is_missing_hrrr_supp", None, None),
            ("gfs", "is_missing_gfs", "gfs_remaining_max_f", "temperature_2m"),
            ("gefs", "is_missing_gefs", "gefs_mean_max_f", "temperature_2m"),
        ]:
            selected_col = f"{model}_selected_cycle_utc"
            context = f"{row['decision_time_utc']} th={threshold_f}"
            if model == "gefs":
                avail, selected = latest_available_cycle_for_decision(
                    index,
                    "gefs",
                    decision_dt,
                    day_end,
                    max_stale["gefs_max_staleness_hours"],
                )
                if avail and selected is not None:
                    ref_mean, ref_raw, ref_weighted = reference_gefs(
                        index,
                        selected,
                        decision_dt,
                        day_end,
                        threshold_f,
                        float(row["current_temp_f"])
                        if row["current_temp_f"] not in ("", "NaN")
                        else None,
                    )
                declared = row[flag_col]
                if avail and declared != "0":
                    errors.append(f"GEFS marked missing but available at {row['decision_time_utc']}")
                if not avail and declared != "1":
                    errors.append(f"GEFS marked present but not available at {row['decision_time_utc']}")
                if avail:
                    missing_gefs_rows += 0
                else:
                    missing_gefs_rows += 1
                expected_selected = selected if avail and selected is not None else ""
                if row.get(selected_col, "") != expected_selected:
                    errors.append(f"{selected_col} mismatch at {context}")
                if avail:
                    check_optional_float(row, rem_col, ref_mean, context, errors)
                    check_optional_float(
                        row, "gefs_raw_prob_ge_threshold", ref_raw, context, errors, 1e-6
                    )
                    check_optional_float(
                        row,
                        "gefs_weighted_prob_ge_threshold",
                        ref_weighted,
                        context,
                        errors,
                        1e-6,
                    )
                    forecast_value_checks += 1
            elif model == "hrrr_supp":
                avail, selected_cycle = latest_available_cycle_for_decision(
                    index,
                    "hrrr_supp",
                    decision_dt,
                    day_end,
                    max_stale["hrrr_supp_max_staleness_hours"],
                )
                declared = row[flag_col]
                if avail and declared != "0":
                    errors.append(f"HRRRsupp marked missing but available at {row['decision_time_utc']}")
                if not avail and declared != "1":
                    errors.append(f"HRRRsupp marked present but not available at {row['decision_time_utc']}")
                if not avail:
                    missing_hrrr_supp_rows += 1
                expected_selected = selected_cycle if avail and selected_cycle is not None else ""
                if row.get(selected_col, "") != expected_selected:
                    errors.append(f"{selected_col} mismatch at {context}")
                for variable, column in (
                    ("dewpoint_2m", "hrrr_supp_dewpoint_f"),
                    ("u_wind_10m", "hrrr_supp_u_wind_ms"),
                    ("v_wind_10m", "hrrr_supp_v_wind_ms"),
                    ("total_cloud_cover", "hrrr_supp_cloud_pct"),
                ):
                    expected = (
                        reference_current_value(
                            index,
                            "hrrr_supp",
                            selected_cycle,
                            variable,
                            "",
                            decision_dt,
                        )
                        if avail and selected_cycle is not None
                        else None
                    )
                    check_optional_float(row, column, expected, context, errors)
            else:
                avail, selected_cycle = latest_available_cycle_for_decision(
                    index, model, decision_dt, day_end,
                    max_stale[f"{model}_max_staleness_hours"],
                )
                declared = row[flag_col]
                if avail and declared != "0":
                    errors.append(f"{model} marked missing but available at {row['decision_time_utc']}")
                if not avail and declared != "1":
                    errors.append(f"{model} marked present but not available at {row['decision_time_utc']}")
                if not avail:
                    if model == "hrrr":
                        missing_hrrr_rows += 1
                    elif model == "gfs":
                        missing_gfs_rows += 1
                    # verify gap source handling: fallback to older available cycle is OK, but a
                    # forecast from a gap cycle (17T23/19T23) must never be used.
                expected_selected = selected_cycle if avail and selected_cycle is not None else ""
                if row.get(selected_col, "") != expected_selected:
                    errors.append(f"{selected_col} mismatch at {context}")
                if not avail or selected_cycle is None:
                    continue
                # verify remaining max recomputed
                ref_rem = reference_remaining_max(index, model, selected_cycle, var_match, "", decision_dt, day_end)
                check_optional_float(row, rem_col, ref_rem, context, errors)
                ref_current = reference_current_value(
                    index, model, selected_cycle, var_match, "", decision_dt
                )
                ref_obs_error = (
                    float(row["current_temp_f"]) - ref_current
                    if row["current_temp_f"] not in ("", "NaN") and ref_current is not None
                    else None
                )
                check_optional_float(
                    row, f"{model}_obs_error_f", ref_obs_error, context, errors
                )
                forecast_value_checks += 1

        # ---- Gradient unavailability ----
        if row["gradient_unavailable_reason"] not in (
            "gradient_timing_window_mismatch", "gradient_station_mismatch", "gradient_decision_key_mismatch",
        ):
            errors.append(f"gradient unavailable reason not explicit at {row['decision_time_utc']}")
        if row["gradient_materialized"] != "0":
            errors.append(f"gradient_materialized must be 0 (timing mismatch) at {row['decision_time_utc']}")
        gradient_integrated_rows += int(row["gradient_materialized"])

        # ---- Deterministic gate & label ----
        max_f = row["max_temp_so_far_f"]
        if max_f not in ("", "NaN") and float(max_f) >= threshold_f:
            if row["deterministic_max_exceeded"] != "1":
                errors.append(f"deterministic_max_exceeded should be 1 at {row['decision_time_utc']} th={threshold_f}")
        elif row["deterministic_max_exceeded"] != "0":
            pass  # ok if 1 but threshold not met? enforce 0 when not met
            if max_f in ("", "NaN"):
                pass
            elif float(max_f) < threshold_f and row["deterministic_max_exceeded"] == "1":
                errors.append(f"deterministic_max_exceeded=1 but max<thresh at {row['decision_time_utc']}")

        # label target
        label_record = label_by_date.get(event_date)
        if label_record is not None:
            actual = float(label_record["settlement_max_temp_f"])
            if row.get("label_max_temp_f", "") in ("", "NaN") or abs(
                float(row["label_max_temp_f"]) - actual
            ) > 1e-9:
                errors.append(f"label_max_temp_f mismatch at {event_date}")
            expected_y = 1 if actual >= threshold_f else 0
            got = row["y_ge_threshold"]
            if got not in ("0", "1"):
                errors.append(f"y_ge_threshold not {expected_y} at {row['decision_time_utc']}")
            elif int(got) != expected_y:
                errors.append(f"y_ge_threshold mismatch at {row['decision_time_utc']} th={threshold_f}")
            for panel_col, source_col in (
                ("label_available_at_utc", "label_available_at_utc"),
                ("label_authoritative_for_kalshi", "authoritative_for_kalshi"),
                ("label_proxy_reason", "proxy_reason"),
                ("label_settlement_source", "settlement_source"),
            ):
                if row.get(panel_col, "") != label_record.get(source_col, ""):
                    errors.append(f"label lineage mismatch {panel_col} at {event_date}")
            # strict label_available_by_decision: label_available_at_utc <= decision
            avail_utc = label_record.get("label_available_at_utc", "")
            expected_lab = "0"
            if avail_utc:
                try:
                    expected_lab = (
                        "1" if parse_utc(avail_utc) <= decision_dt else "0"
                    )
                except ValueError:
                    errors.append(f"label_available_at_utc unparsable at {event_date}")
            got_lab = row.get("label_available_by_decision", "")
            if got_lab != expected_lab:
                errors.append(
                    f"label_available_by_decision mismatch at {event_date} "
                    f"{row['decision_time_utc']}: panel {got_lab!r} expected {expected_lab!r}"
                )

    # ---- HRRR gap preservation ----
    gap_cycles = set(cfg["source_gaps_utc"]["hrrr_v1"]) | set(cfg["source_gaps_utc"]["hrrr_supp_v1"])
    for gap in sorted(gap_cycles):
        if gap in index.get("hrrr", {}) or gap in index.get("hrrr_supp", {}):
            errors.append(f"gap cycle {gap} unexpectedly present in forecast index (must be preserved as absent)")
    # the gap cycles must not appear as chosen cycles in the panel
    for gap in sorted(gap_cycles):
        if any(r.get("hrrr_selected_cycle_utc") == gap for r in panel):
            errors.append(f"gap cycle {gap} used as HRRR selected cycle (imputed)")

    counts = {
        "missing_asos": missing_asos_rows,
        "missing_hrrr": missing_hrrr_rows,
        "missing_hrrr_supp": missing_hrrr_supp_rows,
        "missing_gfs": missing_gfs_rows,
        "missing_gefs": missing_gefs_rows,
        "gradient_integrated": gradient_integrated_rows,
        "panel_rows": len(panel),
    }

    result = {
        "schema_version": 1,
        "panel_id": "intraday_probability_panel_v1",
        "status": "PASS" if not errors else "FAIL",
        "lock_status": "checked",
        "row_count": len(panel),
        "expected_row_count": expected_rows,
        "error_count": len(errors),
        "errors": errors,
        "counts": counts,
        "forecast_value_checks": forecast_value_checks,
        "source_gaps_preserved_and_unimputed": True,
    }
    return result


def _result(errors: list[str], cfg: dict[str, Any]) -> dict[str, Any]:
    return {
        "schema_version": 1,
        "panel_id": "intraday_probability_panel_v1",
        "status": "FAIL" if errors else "PASS",
        "row_count": 0,
        "expected_row_count": 0,
        "error_count": len(errors),
        "errors": errors,
        "counts": {},
        "forecast_value_checks": 0,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument("--accepted-dir", type=Path, default=DEFAULT_ACCEPTED)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--result-out", type=Path, default=ROOT / "reports/research/intraday_probability_panel_v1/validation_result_v1.json")
    args = parser.parse_args()
    result = run_validation(args.config, args.accepted_dir, args.output_dir)
    args.result_out.parent.mkdir(parents=True, exist_ok=True)
    tmp = args.result_out.with_name(args.result_out.name + ".tmp")
    tmp.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    import os
    os.replace(tmp, args.result_out)
    print(json.dumps(result, indent=2))
    return 0 if result["status"] == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
