"""Independent gap-aware acceptance for the bounded source-adapter sample.

This validator uses only the Python standard library and imports no adapter,
collector, or project quality helper. It reconstructs the complete normalized
forecast, observation, and label tables from the retained raw inputs and
requires exact key-set equality. Two explicitly evidenced HRRR-Zarr 404 cycles
are represented as source gaps; no values are imputed for them.
"""

from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import json
import math
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent.parent
DEFAULT_ACCEPTANCE = (
    ROOT / "configs/intraday_probability_source_adapter_acceptance_v5.json"
)
DEFAULT_LOCK = (
    ROOT / "reports/research/intraday_probability_source_adapter_v5/validator_lock_v5.json"
)
DEFAULT_RAW = (
    ROOT / "data/raw/intraday_probability_source_adapter_v4/integration_smoke"
)
DEFAULT_OUTPUT = (
    ROOT / "data/processed/intraday_probability_source_adapter_v4/integration_smoke"
)

ForecastKey = tuple[str, str, str, int, str, str, str, str]


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def canonical_object_sha256(value: Any) -> str:
    payload = (
        json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
        + "\n"
    ).encode("ascii")
    return hashlib.sha256(payload).hexdigest()


def parse_utc(value: str) -> datetime:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"missing timestamp: {value!r}")
    text = value.strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    parsed = datetime.fromisoformat(text)
    if parsed.tzinfo is None or parsed.utcoffset() != timedelta(0):
        raise ValueError(f"timestamp is not explicit UTC: {value!r}")
    return parsed.astimezone(timezone.utc)


def utc_text(value: datetime) -> str:
    return value.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def expected_cycles(spec: dict[str, Any]) -> set[str]:
    current = parse_utc(spec["start_utc"])
    end = parse_utc(spec["end_utc"])
    cadence = timedelta(hours=int(spec["cadence_hours"]))
    result: set[str] = set()
    while current <= end:
        result.add(utc_text(current))
        current += cadence
    return result


def model_grid_identity(model: str, payload: dict[str, Any]) -> str:
    if model in {"hrrr", "hrrr_supp"}:
        return str(payload.get("grid_map_canonical_sha256") or "")
    identity = {
        "model_key": payload.get("model_key", ""),
        "config_canonical_sha256": payload.get("config_canonical_sha256", ""),
        "station_catalog_canonical_sha256": payload.get(
            "station_catalog_canonical_sha256", ""
        ),
    }
    encoded = json.dumps(identity, sort_keys=True, separators=(",", ":")).encode(
        "ascii"
    )
    return hashlib.sha256(encoded).hexdigest()


def load_payloads(
    raw_dir: Path, family: str, spec: dict[str, Any], errors: list[str]
) -> dict[str, tuple[Path, dict[str, Any]]]:
    family_dir = raw_dir / spec["subdir"]
    payloads: dict[str, tuple[Path, dict[str, Any]]] = {}
    for path in sorted(family_dir.rglob("*.json.gz")):
        try:
            with gzip.open(path, "rt", encoding="utf-8") as handle:
                payload = json.load(handle)
            cycle = utc_text(parse_utc(payload["model_cycle_utc"]))
        except Exception as exc:
            errors.append(f"{family}: unreadable payload {path}: {exc}")
            continue
        if cycle in payloads:
            errors.append(f"{family}: duplicate raw cycle {cycle}")
            continue
        payloads[cycle] = (path, payload)

    expected = expected_cycles(spec)
    allowed_gaps = set(spec.get("allowed_source_gaps_utc", []))
    actual = set(payloads)
    if actual != expected - allowed_gaps:
        errors.append(
            f"{family}: raw cycle set mismatch; missing="
            f"{sorted((expected - allowed_gaps) - actual)}, "
            f"extra={sorted(actual - expected)}"
        )
    if allowed_gaps - expected:
        errors.append(f"{family}: configured gaps fall outside expected cycle window")
    return payloads


def validate_gap_evidence(
    config: dict[str, Any], family_payloads: dict[str, dict], errors: list[str]
) -> None:
    hrrr_gaps = set(
        config["source_families"]["hrrr_v1"]["allowed_source_gaps_utc"]
    )
    supp_spec = config["source_families"]["hrrr_supp_v1"]
    supp_gaps = set(supp_spec["allowed_source_gaps_utc"])
    if hrrr_gaps != supp_gaps:
        errors.append("HRRR temperature and supplemental gap sets differ")
    evidence_path = ROOT / supp_spec["gap_evidence"]
    terminal: dict[str, dict] = {}
    try:
        for line in evidence_path.read_text(encoding="utf-8").splitlines():
            row = json.loads(line)
            terminal[row.get("model_cycle_utc", "")] = row
    except Exception as exc:
        errors.append(f"gap evidence unreadable: {exc}")
        return
    for cycle in sorted(supp_gaps):
        row = terminal.get(cycle)
        if not row:
            errors.append(f"missing terminal gap evidence for {cycle}")
            continue
        if row.get("status") != "source_not_listed":
            errors.append(f"gap {cycle} does not have source_not_listed status")
        if "404" not in str(row.get("missing_reason", "")):
            errors.append(f"gap {cycle} lacks HTTP-404 evidence")
        for family in ("hrrr_v1", "hrrr_supp_v1"):
            if cycle in family_payloads.get(family, {}):
                errors.append(f"{family}: gap cycle {cycle} has a payload")


def validate_partial_transfer_manifest(
    config: dict[str, Any], family_payloads: dict[str, dict], errors: list[str]
) -> None:
    provenance = config.get("partial_transfer_provenance", {})
    if provenance.get("identity_contract") != "locked_terminal_ledger_v1":
        errors.append("partial transfer identity contract is not locked_terminal_ledger_v1")
        return
    lock_path = ROOT / provenance.get("evidence_lock", "")
    try:
        lock = json.loads(lock_path.read_text(encoding="utf-8"))
    except Exception as exc:
        errors.append(f"reviewed evidence lock unreadable: {exc}")
        return
    lock_sha = canonical_object_sha256(lock)
    if lock_sha != provenance.get("evidence_lock_canonical_sha256"):
        errors.append("reviewed evidence lock canonical SHA mismatch")
        return
    terminal_locks = {
        row.get("family"): row
        for row in lock.get("objects", [])
        if row.get("role") == "terminal"
    }
    evidence_root = ROOT / provenance.get("evidence_root", "")
    ledger_bindings: dict[str, tuple[dict[str, Any], dict[str, list[dict]]]] = {}
    expected_families = set(config["source_families"])
    family_bindings = provenance.get("family_bindings", {})
    if set(family_bindings) != expected_families:
        errors.append("partial transfer family bindings do not cover every source family")
        return
    for local_family, locked_family in family_bindings.items():
        lock_row = terminal_locks.get(locked_family)
        if lock_row is None:
            errors.append(f"terminal ledger is absent from reviewed lock: {locked_family}")
            continue
        ledger_path = evidence_root / locked_family / "terminal_records.jsonl"
        if not ledger_path.is_file() or file_sha256(ledger_path) != lock_row.get(
            "content_sha256"
        ):
            errors.append(f"terminal ledger bytes do not match lock: {locked_family}")
            continue
        ledger_rows: dict[str, list[dict]] = {}
        try:
            with ledger_path.open(encoding="utf-8") as handle:
                for line in handle:
                    row = json.loads(line)
                    cycle = row.get("model_cycle_utc", "")
                    ledger_rows.setdefault(cycle, []).append(row)
        except Exception as exc:
            errors.append(f"terminal ledger unreadable: {locked_family}: {exc}")
            continue
        ledger_bindings[local_family] = (lock_row, ledger_rows)

    path = ROOT / config["partial_transfer_manifest"]
    try:
        manifest = json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:
        errors.append(f"partial transfer manifest unreadable: {exc}")
        return
    if manifest.get("schema_version") != 4:
        errors.append("partial transfer manifest schema is not version 4")
    if manifest.get("identity_contract") != provenance.get("identity_contract"):
        errors.append("partial transfer manifest identity contract mismatch")
    if manifest.get("evidence_lock_canonical_sha256") != lock_sha:
        errors.append("partial transfer manifest evidence-lock SHA mismatch")
    records = manifest.get("records", [])
    by_family: dict[str, dict[str, dict]] = {}
    for row in records:
        family = row.get("source_family_key", "")
        cycle = row.get("model_cycle", "")
        if cycle in by_family.setdefault(family, {}):
            errors.append(f"transfer manifest duplicate: {family} {cycle}")
        by_family[family][cycle] = row
        rel = row.get("local_relative_path", "")
        local = ROOT / rel
        if not local.is_file():
            errors.append(f"transfer manifest local artifact missing: {rel}")
            continue
        compressed_sha = file_sha256(local)
        if compressed_sha != row.get("local_compressed_sha256"):
            errors.append(f"transfer manifest SHA mismatch: {rel}")
        try:
            plain_sha = hashlib.sha256(gzip.decompress(local.read_bytes())).hexdigest()
        except Exception as exc:
            errors.append(f"transfer artifact cannot be decompressed: {rel}: {exc}")
            continue
        if plain_sha != row.get("local_plain_sha256"):
            errors.append(f"transfer manifest plain SHA mismatch: {rel}")
        binding = ledger_bindings.get(family)
        if binding is None:
            errors.append(f"transfer record has no locked ledger binding: {family}")
            continue
        lock_row, ledger_rows = binding
        matching_rows = [
            candidate
            for candidate in ledger_rows.get(cycle, [])
            if candidate.get("status") == "ok"
            and candidate.get("run_record_sha256") == plain_sha
            and candidate.get("stored_object_sha256") == compressed_sha
        ]
        identities = {
            (
                candidate.get("run_record_sha256"),
                candidate.get("stored_object_sha256"),
                candidate.get("stored_object_path"),
            )
            for candidate in matching_rows
        }
        if len(identities) != 1:
            errors.append(f"unique byte-matched terminal-ledger row absent: {family} {cycle}")
            continue
        ledger_row = matching_rows[0]
        expected_stored_path = str(ledger_row.get("stored_object_path", ""))
        runs_root = str(lock_row["object_uri"]).removesuffix("/terminal_records.jsonl")
        expected_uri = f"{runs_root}/{expected_stored_path}"
        identity_fields = {
            "ledger_family": family_bindings[family],
            "ledger_generation": lock_row.get("generation"),
            "ledger_content_sha256": lock_row.get("content_sha256"),
            "run_record_sha256": ledger_row.get("run_record_sha256"),
            "stored_object_path": expected_stored_path,
            "stored_object_sha256": ledger_row.get("stored_object_sha256"),
            "exact_gs_uri": expected_uri,
        }
        for key, expected_value in identity_fields.items():
            if row.get(key) != expected_value:
                errors.append(f"transfer ledger identity mismatch: {family} {cycle} {key}")
        if plain_sha != ledger_row.get("run_record_sha256"):
            errors.append(f"local plain bytes differ from ledger: {family} {cycle}")
        if compressed_sha != ledger_row.get("stored_object_sha256"):
            errors.append(f"local compressed bytes differ from ledger: {family} {cycle}")
        if Path(expected_stored_path).name != local.name:
            errors.append(f"local filename differs from ledger object: {family} {cycle}")
    if set(by_family) != expected_families:
        errors.append("transfer manifest family set mismatch")
    for family in sorted(expected_families):
        actual_cycles = set(family_payloads[family])
        manifest_cycles = set(by_family.get(family, {}))
        if actual_cycles != manifest_cycles:
            errors.append(f"transfer manifest cycle mismatch for {family}")


def station_payload(payload: dict[str, Any], station: str) -> dict[str, Any]:
    matches = [row for row in payload.get("stations", []) if row.get("station") == station]
    if len(matches) != 1:
        raise ValueError(f"expected exactly one {station} station row, found {len(matches)}")
    return matches[0]


def _artifact_relative(path: Path) -> str:
    return str(path.resolve().relative_to(ROOT.resolve())).replace("\\", "/")


def build_expected_forecasts(
    config: dict[str, Any], family_payloads: dict[str, dict], errors: list[str]
) -> dict[ForecastKey, dict[str, Any]]:
    expected: dict[ForecastKey, dict[str, Any]] = {}
    station = config["target_station"]
    ranges = config["physical_ranges"]
    for family, spec in config["source_families"].items():
        model = spec["model"]
        for cycle, (path, payload) in sorted(family_payloads[family].items()):
            try:
                cycle_dt = parse_utc(cycle)
                leads = [int(value) for value in payload["forecast_hours"]]
                valid_times = payload.get("forecast_valid_times_utc", [])
                if len(valid_times) != len(leads):
                    raise ValueError("forecast valid-time array length mismatch")
                for index, lead in enumerate(leads):
                    calculated = utc_text(cycle_dt + timedelta(hours=lead))
                    if utc_text(parse_utc(valid_times[index])) != calculated:
                        raise ValueError(f"valid-time mismatch at f{lead}")
                station_row = station_payload(payload, station)
                grid_identity = model_grid_identity(model, payload)
                artifact_sha256 = file_sha256(path)
                if not grid_identity:
                    raise ValueError("empty model grid identity")
                if model == "gefs":
                    members = station_row.get("temperature_2m_f_by_member", {})
                    if set(members) != set(spec["expected_members"]):
                        raise ValueError("GEFS member set mismatch")
                    series = [
                        (member, "temperature_2m", "degF", 2, values)
                        for member, values in sorted(members.items())
                    ]
                else:
                    series = []
                    for raw_name, mapping in spec["variables"].items():
                        variable, unit, digits = mapping
                        series.append(("", variable, unit, int(digits), station_row[raw_name]))
                for member, variable, unit, digits, values in series:
                    if len(values) != len(leads):
                        raise ValueError(f"{variable} value/lead length mismatch")
                    for lead, valid_time, raw_value in zip(leads, valid_times, values):
                        value = float(raw_value)
                        if not math.isfinite(value):
                            raise ValueError(f"nonfinite {variable} value")
                        low, high = ranges[variable]
                        if not low <= value <= high:
                            raise ValueError(f"out-of-range {variable} value {value}")
                        key: ForecastKey = (
                            model,
                            station,
                            cycle,
                            lead,
                            utc_text(parse_utc(valid_time)),
                            variable,
                            member,
                            grid_identity,
                        )
                        if key in expected:
                            raise ValueError(f"duplicate expected forecast key {key}")
                        expected[key] = {
                            "value": round(value, digits),
                            "unit": unit,
                            "grid_x": str(
                                station_row.get(
                                    "grid_x",
                                    station_row.get(
                                        "grid_lon_index_in_subset",
                                        station_row.get("grid_index", ""),
                                    ),
                                )
                            ),
                            "grid_y": str(
                                station_row.get(
                                    "grid_y", station_row.get("grid_lat_index_in_subset", "")
                                )
                            ),
                            "grid_lat": str(station_row.get("grid_lat", "")),
                            "grid_lon": str(station_row.get("grid_lon", "")),
                            "source_config_canonical_sha256": str(
                                payload.get("config_canonical_sha256", "")
                            ),
                            "collector_sha256": str(payload.get("collector_sha256", "")),
                            "source_artifact_path": _artifact_relative(path),
                            "source_artifact_sha256": artifact_sha256,
                            "assumed_available_at_utc": utc_text(
                                cycle_dt
                                + timedelta(minutes=int(spec["publication_delay_minutes"]))
                            ),
                        }
            except Exception as exc:
                errors.append(f"{family} {cycle}: raw payload contract failure: {exc}")
    return expected


def read_actual_forecasts(
    path: Path, config: dict[str, Any], errors: list[str]
) -> dict[ForecastKey, dict[str, Any]]:
    actual: dict[ForecastKey, dict[str, Any]] = {}
    try:
        with gzip.open(path, "rt", encoding="utf-8", newline="") as handle:
            rows = list(csv.DictReader(handle))
    except Exception as exc:
        errors.append(f"forecast output unreadable: {exc}")
        return actual
    forbidden = [token.lower() for token in config.get("forbidden_tokens", [])]
    for row in rows:
        try:
            serialized = json.dumps(row, sort_keys=True).lower()
            if any(token in serialized for token in forbidden):
                raise ValueError("forbidden source token")
            cycle = utc_text(parse_utc(row["cycle_utc"]))
            valid = utc_text(parse_utc(row["valid_time_utc"]))
            lead = int(row["forecast_hour"])
            if valid != utc_text(parse_utc(cycle) + timedelta(hours=lead)):
                raise ValueError("cycle + lead != valid time")
            value = float(row["value"])
            if not math.isfinite(value):
                raise ValueError("nonfinite value")
            key: ForecastKey = (
                row["model"],
                row["station"],
                cycle,
                lead,
                valid,
                row["variable"],
                row.get("member", ""),
                row["source_grid_identity_sha256"],
            )
            if key in actual:
                raise ValueError(f"duplicate normalized key {key}")
            actual[key] = {**row, "value": value}
        except Exception as exc:
            errors.append(f"invalid normalized forecast row: {exc}")
    return actual


def compare_forecasts(
    expected: dict[ForecastKey, dict[str, Any]],
    actual: dict[ForecastKey, dict[str, Any]],
    errors: list[str],
) -> None:
    missing = set(expected) - set(actual)
    extra = set(actual) - set(expected)
    if missing:
        errors.append(f"normalized forecast rows missing: {len(missing)}; first={next(iter(missing))}")
    if extra:
        errors.append(f"normalized forecast rows extra: {len(extra)}; first={next(iter(extra))}")
    compare_fields = (
        "unit",
        "grid_x",
        "grid_y",
        "grid_lat",
        "grid_lon",
        "source_config_canonical_sha256",
        "collector_sha256",
        "source_artifact_path",
        "source_artifact_sha256",
        "assumed_available_at_utc",
    )
    for key in set(expected) & set(actual):
        wanted = expected[key]
        got = actual[key]
        if abs(float(wanted["value"]) - float(got["value"])) > 5e-5:
            errors.append(f"forecast value mismatch for {key}")
        for field in compare_fields:
            if str(wanted[field]) != str(got.get(field, "")):
                errors.append(f"forecast {field} mismatch for {key}")
        if got.get("availability_certified") != "false":
            errors.append(f"forecast falsely availability-certified for {key}")
        if got.get("certified_available_at_utc"):
            errors.append(f"uncertified forecast has certified timestamp for {key}")
        if got.get("availability_method") != "configured_delay_assumption":
            errors.append(f"forecast availability method mismatch for {key}")


def _parse_archive_utc(value: str) -> datetime:
    text = value.strip()
    if text.endswith("Z") or "+00:00" in text:
        return parse_utc(text)
    return datetime.fromisoformat(text).replace(tzinfo=timezone.utc)


def validate_observations(config: dict[str, Any], output: Path, errors: list[str]) -> int:
    source = ROOT / config["asos_source"]
    start = parse_utc(config["observation_window"]["start_inclusive_utc"])
    end = parse_utc(config["observation_window"]["end_exclusive_utc"])
    source_hash = file_sha256(source)
    expected: dict[tuple[str, str], float] = {}
    with source.open("r", encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            try:
                timestamp = _parse_archive_utc(row["valid_utc"])
                value = float(row["tmpf"])
            except (KeyError, TypeError, ValueError):
                continue
            if start <= timestamp < end and math.isfinite(value):
                key = ("KLAX", utc_text(timestamp))
                if key in expected:
                    errors.append(f"duplicate source ASOS key {key}")
                expected[key] = round(value, 2)
    actual: dict[tuple[str, str], dict[str, str]] = {}
    try:
        with gzip.open(output, "rt", encoding="utf-8", newline="") as handle:
            for row in csv.DictReader(handle):
                key = (row["station"], utc_text(parse_utc(row["observation_time_utc"])))
                if key in actual:
                    errors.append(f"duplicate normalized ASOS key {key}")
                actual[key] = row
    except Exception as exc:
        errors.append(f"observation output unreadable: {exc}")
        return 0
    if set(expected) != set(actual):
        errors.append(
            f"ASOS exact key set mismatch: missing={len(set(expected)-set(actual))}, "
            f"extra={len(set(actual)-set(expected))}"
        )
    for key in set(expected) & set(actual):
        row = actual[key]
        if abs(float(row["value"]) - expected[key]) > 0.005:
            errors.append(f"ASOS value mismatch for {key}")
        if row.get("causal_availability_certified") != "false":
            errors.append(f"ASOS row falsely availability-certified for {key}")
        if row.get("certified_available_at_utc"):
            errors.append(f"ASOS row has fabricated certified timestamp for {key}")
        if row.get("source_artifact_sha256") != source_hash:
            errors.append(f"ASOS source hash mismatch for {key}")
    return len(actual)


def validate_labels(config: dict[str, Any], output: Path, errors: list[str]) -> int:
    source = ROOT / config["acis_source"]
    source_hash = file_sha256(source)
    dates = set(config["event_dates"])
    expected: dict[tuple[str, str], tuple[float, str]] = {}
    zone = ZoneInfo(config["timezone"])
    with source.open("r", encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            if row.get("station") != "KLAX" or row.get("date") not in dates:
                continue
            day = datetime.strptime(row["date"], "%Y-%m-%d").replace(tzinfo=zone)
            available = utc_text(day + timedelta(days=2))
            expected[("KLAX", row["date"])] = (float(row["maxt"]), available)
    actual: dict[tuple[str, str], dict[str, str]] = {}
    try:
        with gzip.open(output, "rt", encoding="utf-8", newline="") as handle:
            for row in csv.DictReader(handle):
                key = (row["station"], row["event_local_date"])
                if key in actual:
                    errors.append(f"duplicate label key {key}")
                actual[key] = row
    except Exception as exc:
        errors.append(f"label output unreadable: {exc}")
        return 0
    if set(expected) != set(actual):
        errors.append("label exact key set mismatch")
    for key in set(expected) & set(actual):
        value, available = expected[key]
        row = actual[key]
        if float(row["settlement_max_temp_f"]) != value:
            errors.append(f"label value mismatch for {key}")
        if row.get("label_available_at_utc") != available:
            errors.append(f"label availability mismatch for {key}")
        if row.get("authoritative_for_kalshi") != "false":
            errors.append(f"ACIS label falsely authoritative for {key}")
        if not row.get("proxy_reason"):
            errors.append(f"ACIS proxy reason missing for {key}")
        if row.get("source_artifact_sha256") != source_hash:
            errors.append(f"ACIS source hash mismatch for {key}")
    return len(actual)


def validate_output_manifest(
    config: dict[str, Any], output_dir: Path, counts: dict[str, int], errors: list[str]
) -> dict[str, Any]:
    path = output_dir / config["source_manifest_name"]
    try:
        manifest = json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:
        errors.append(f"source manifest unreadable: {exc}")
        return {}
    builder = ROOT / config["builder"]
    if manifest.get("program_raw_sha256") != file_sha256(builder):
        errors.append("source manifest builder hash mismatch")
    builder_config_path = ROOT / "configs/intraday_probability_source_adapter_v4.json"
    builder_config = json.loads(builder_config_path.read_text(encoding="utf-8"))
    if manifest.get("config_canonical_sha256") != canonical_object_sha256(builder_config):
        errors.append("source manifest config hash mismatch")
    files = {
        "forecast_records_sha256": output_dir / "forecast_records.csv.gz",
        "observation_records_sha256": output_dir / "observation_records.csv.gz",
        "daily_labels_sha256": output_dir / "daily_labels.csv.gz",
    }
    for key, artifact in files.items():
        if manifest.get("output_files", {}).get(key) != file_sha256(artifact):
            errors.append(f"source manifest output hash mismatch: {key}")
    rows = manifest.get("row_counts", {})
    for key, count in counts.items():
        if rows.get(key) != count:
            errors.append(f"source manifest count mismatch for {key}")
    return manifest


def validate_lock(lock_path: Path, config_path: Path, errors: list[str]) -> None:
    try:
        lock = json.loads(lock_path.read_text(encoding="utf-8"))
    except Exception as exc:
        errors.append(f"V5 lock unreadable: {exc}")
        return
    targets = {
        "validator_program_sha256": Path(__file__).resolve(),
        "validator_config_sha256": config_path.resolve(),
        "validator_test_sha256": (
            ROOT / "tests/test_intraday_probability_source_adapter_v5.py"
        ),
    }
    for key, path in targets.items():
        if not path.is_file() or lock.get(key) != file_sha256(path):
            errors.append(f"V5 lock mismatch: {key}")


def validate(
    config_path: Path, lock_path: Path, raw_dir: Path, output_dir: Path
) -> dict[str, Any]:
    errors: list[str] = []
    config = json.loads(config_path.read_text(encoding="utf-8"))
    validate_lock(lock_path, config_path, errors)
    family_payloads = {
        family: load_payloads(raw_dir, family, spec, errors)
        for family, spec in config["source_families"].items()
    }
    validate_gap_evidence(config, family_payloads, errors)
    validate_partial_transfer_manifest(config, family_payloads, errors)
    expected = build_expected_forecasts(config, family_payloads, errors)
    actual = read_actual_forecasts(output_dir / "forecast_records.csv.gz", config, errors)
    compare_forecasts(expected, actual, errors)
    obs_count = validate_observations(
        config, output_dir / "observation_records.csv.gz", errors
    )
    label_count = validate_labels(config, output_dir / "daily_labels.csv.gz", errors)
    counts = {
        "forecast_records": len(actual),
        "observation_records": obs_count,
        "daily_labels": label_count,
    }
    validate_output_manifest(config, output_dir, counts, errors)
    inventory = {
        family: {
            "expected_cycles": len(expected_cycles(config["source_families"][family])),
            "available_cycles": len(payloads),
            "source_gaps": sorted(
                config["source_families"][family].get("allowed_source_gaps_utc", [])
            ),
        }
        for family, payloads in family_payloads.items()
    }
    return {
        "schema_version": 5,
        "status": "PASS" if not errors else "FAIL",
        "acceptance_scope": "bounded_gap_aware_source_adapter_only",
        "forecast_rows_expected": len(expected),
        "forecast_rows_actual": len(actual),
        "observation_rows": obs_count,
        "label_rows": label_count,
        "source_inventory": inventory,
        "error_count": len(errors),
        "errors": errors,
    }


def write_json_atomic(path: Path, value: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(json.dumps(value, indent=2) + "\n", encoding="utf-8")
    os.replace(temporary, path)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--acceptance-config", type=Path, default=DEFAULT_ACCEPTANCE)
    parser.add_argument("--lock", type=Path, default=DEFAULT_LOCK)
    parser.add_argument("--raw-dir", type=Path, default=DEFAULT_RAW)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument(
        "--result-out",
        type=Path,
        default=(
            ROOT
            / "reports/research/intraday_probability_source_adapter_v5/validation_result_v5.json"
        ),
    )
    args = parser.parse_args()
    result = validate(
        args.acceptance_config, args.lock, args.raw_dir, args.output_dir
    )
    write_json_atomic(args.result_out, result)
    print(json.dumps(result, indent=2))
    return 0 if result["status"] == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
