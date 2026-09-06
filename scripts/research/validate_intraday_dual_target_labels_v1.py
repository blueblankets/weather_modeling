"""Independently validate the V1 dual weather-proxy / market-payout layer."""

from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import json
import math
import os
from collections import defaultdict
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CONFIG = ROOT / "configs/intraday_dual_target_labels_v1.json"


class DualTargetValidationError(RuntimeError):
    """Raised when independent reconstruction differs from the published layer."""


EXPECTED_FIELDS = [
    "station",
    "event_local_date",
    "weather_proxy_acis_f",
    "weather_proxy_available_at_utc",
    "weather_proxy_status",
    "weather_proxy_source_artifact_sha256",
    "market_event_ticker",
    "market_payout_f",
    "market_payout_status",
    "market_payout_exact",
    "targets_agree",
    "market_minus_weather_proxy_f",
    "market_record_set_sha256",
]


def digest(path: Path) -> str:
    value = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            value.update(chunk)
    return value.hexdigest()


def canonical(value: Any) -> bytes:
    return (json.dumps(value, sort_keys=True, separators=(",", ":")) + "\n").encode(
        "ascii"
    )


def resolve(value: str) -> Path:
    path = Path(value)
    return path.resolve() if path.is_absolute() else (ROOT / path).resolve()


def raw_market_hash(record: dict[str, Any]) -> str:
    return hashlib.sha256(
        json.dumps(
            record, sort_keys=True, separators=(",", ":"), ensure_ascii=True
        ).encode("ascii")
    ).hexdigest()


def read_weather(config: dict[str, Any]) -> dict[tuple[str, str], dict[str, str]]:
    panel_index_path = resolve(config["panel_index"]["path"])
    if digest(panel_index_path) != config["panel_index"]["sha256"]:
        raise DualTargetValidationError("panel index identity mismatch")
    panel_index = json.loads(panel_index_path.read_text(encoding="utf-8"))
    result: dict[tuple[str, str], dict[str, str]] = {}
    for station in sorted(config["station_series"]):
        panel_contract = panel_index["stations"][station]
        panel_config_path = resolve(panel_contract["derived_panel_config_path"])
        if digest(panel_config_path) != panel_contract["derived_panel_config_sha256"]:
            raise DualTargetValidationError(f"{station} panel config identity mismatch")
        panel_config = json.loads(panel_config_path.read_text(encoding="utf-8"))
        contract = panel_config["inputs"]["labels"]
        label_path = resolve(contract["path"])
        source_manifest_path = resolve(contract["manifest_path"])
        if (
            label_path.stat().st_size != int(contract["bytes"])
            or digest(label_path) != contract["sha256"]
            or digest(source_manifest_path) != contract["manifest_sha256"]
        ):
            raise DualTargetValidationError(f"{station} weather identity mismatch")
        with gzip.open(label_path, "rt", encoding="utf-8", newline="") as handle:
            for row in csv.DictReader(handle):
                key = (row["station"], row["event_local_date"])
                if row["station"] != station or key in result:
                    raise DualTargetValidationError(f"weather key conflict: {key}")
                result[key] = row
    return result


def read_market(config: dict[str, Any]) -> dict[tuple[str, str], dict[str, str]]:
    contract = config["market_evidence"]
    path = resolve(contract["path"])
    manifest_path = resolve(contract["manifest_path"])
    if (
        path.stat().st_size != int(contract["bytes"])
        or digest(path) != contract["sha256"]
        or digest(manifest_path) != contract["manifest_sha256"]
    ):
        raise DualTargetValidationError("market evidence identity mismatch")
    grouped: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    with path.open(encoding="utf-8") as handle:
        for line_number, line in enumerate(handle, start=1):
            record = json.loads(line)
            station = record.get("station")
            if (
                station not in config["station_series"]
                or record.get("record_type") != "market_quote_settlement_v2"
            ):
                continue
            if record.get("series_ticker") != config["station_series"][station]:
                raise DualTargetValidationError(f"series mismatch at line {line_number}")
            if raw_market_hash(record["market_record"]) != record[
                "market_record_sha256"
            ]:
                raise DualTargetValidationError(
                    f"market record hash mismatch at line {line_number}"
                )
            grouped[(station, record["event_date"])].append(record)
    events: dict[tuple[str, str], dict[str, str]] = {}
    for key, records in grouped.items():
        tickers = {record["event_ticker"] for record in records}
        hashes = sorted(record["market_record_sha256"] for record in records)
        values = {
            float(record["expiration_value"])
            for record in records
            if str(record.get("expiration_value", "")).strip()
        }
        if len(tickers) != 1 or len(hashes) != len(set(hashes)) or len(values) > 1:
            raise DualTargetValidationError(f"market event conflict: {key}")
        if values:
            value = next(iter(values))
            if not math.isfinite(value) or not value.is_integer():
                raise DualTargetValidationError(f"non-integer market payout: {key}")
            payout = f"{value:.1f}"
            status = "captured_settled"
            exact = "1"
        else:
            payout = ""
            status = "captured_missing_expiration"
            exact = "0"
        events[key] = {
            "market_event_ticker": next(iter(tickers)),
            "market_payout_f": payout,
            "market_payout_status": status,
            "market_payout_exact": exact,
            "market_record_set_sha256": hashlib.sha256(canonical(hashes)).hexdigest(),
        }
    return events


def validate_row(
    row: dict[str, str],
    weather: dict[str, str],
    event: dict[str, str] | None,
) -> None:
    weather_value = f"{float(weather['settlement_max_temp_f']):.1f}"
    if (
        row["weather_proxy_acis_f"] != weather_value
        or row["weather_proxy_available_at_utc"] != weather["label_available_at_utc"]
        or row["weather_proxy_status"] != "non_authoritative_for_kalshi"
        or row["weather_proxy_source_artifact_sha256"]
        != weather["source_artifact_sha256"]
    ):
        raise DualTargetValidationError("weather proxy reconstruction mismatch")
    if event is None:
        expected = {
            "market_event_ticker": "",
            "market_payout_f": "",
            "market_payout_status": "not_captured",
            "market_payout_exact": "0",
            "market_record_set_sha256": "",
        }
    else:
        expected = event
    for column, value in expected.items():
        if row[column] != value:
            raise DualTargetValidationError(f"market reconstruction mismatch: {column}")
    if expected["market_payout_exact"] == "1":
        difference = float(expected["market_payout_f"]) - float(weather_value)
        if row["targets_agree"] != str(int(difference == 0.0)):
            raise DualTargetValidationError("target agreement mismatch")
        if row["market_minus_weather_proxy_f"] != f"{difference:.1f}":
            raise DualTargetValidationError("target difference mismatch")
    elif row["targets_agree"] or row["market_minus_weather_proxy_f"]:
        raise DualTargetValidationError("missing market payout was implicitly filled")


def validate(config: dict[str, Any], config_path: Path) -> dict[str, Any]:
    audit_path = resolve(config["settlement_audit"]["path"])
    if digest(audit_path) != config["settlement_audit"]["sha256"]:
        raise DualTargetValidationError("settlement audit identity mismatch")
    audit = json.loads(audit_path.read_text(encoding="utf-8"))
    if audit.get("verdict") != config["settlement_audit"]["required_verdict"]:
        raise DualTargetValidationError("settlement audit verdict mismatch")
    manifest_path = resolve(config["output"]["manifest_path"])
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if manifest.get("verdict") != "PASS_TARGETS_SEPARATED":
        raise DualTargetValidationError("producer manifest is not PASS")
    if manifest.get("config_sha256") != digest(config_path):
        raise DualTargetValidationError("producer config identity mismatch")
    if manifest.get("policy") != config["policy"]:
        raise DualTargetValidationError("producer target policy mismatch")
    output_path = resolve(config["output"]["data_path"])
    if (
        output_path.stat().st_size != int(manifest["output"]["bytes"])
        or digest(output_path) != manifest["output"]["sha256"]
    ):
        raise DualTargetValidationError("output identity mismatch")
    weather = read_weather(config)
    events = read_market(config)
    if set(events) - set(weather):
        raise DualTargetValidationError("market event lacks weather proxy")
    seen: set[tuple[str, str]] = set()
    counts: dict[str, int] = defaultdict(int)
    previous_key: tuple[str, str] | None = None
    with gzip.open(output_path, "rt", encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        if list(reader.fieldnames or []) != EXPECTED_FIELDS:
            raise DualTargetValidationError("output schema mismatch")
        for row in reader:
            key = (row["station"], row["event_local_date"])
            if key in seen or key not in weather:
                raise DualTargetValidationError(f"output key conflict: {key}")
            if previous_key is not None and key <= previous_key:
                raise DualTargetValidationError("output is not strictly key sorted")
            previous_key = key
            seen.add(key)
            validate_row(row, weather[key], events.get(key))
            counts[row["market_payout_status"]] += 1
            if row["targets_agree"] == "0":
                counts["mismatches"] += 1
    if seen != set(weather):
        raise DualTargetValidationError("output does not cover every weather label")
    expected_counts = manifest["counts"]
    reconstructed = {
        "rows": len(seen),
        "stations": len({key[0] for key in seen}),
        "dates": len({key[1] for key in seen}),
        "captured_settled": counts["captured_settled"],
        "captured_missing_expiration": counts["captured_missing_expiration"],
        "not_captured": counts["not_captured"],
        "exact_market_weather_mismatches": counts["mismatches"],
        "exact_market_weather_matches": (
            counts["captured_settled"] - counts["mismatches"]
        ),
    }
    for key, value in reconstructed.items():
        if int(expected_counts[key]) != value:
            raise DualTargetValidationError(f"manifest count mismatch: {key}")
    return {
        "schema_version": 1,
        "validation_id": "intraday_dual_target_labels_validation_v1",
        "verdict": "PASS",
        "claim_scope": config["claim_scope"],
        "config_sha256": digest(config_path),
        "validator_program_sha256": digest(Path(__file__)),
        "manifest_sha256": digest(manifest_path),
        "output_sha256": digest(output_path),
        "reconstructed_counts": reconstructed,
        "invariants": {
            "weather_proxy_reconstructed_from_bound_station_labels": True,
            "market_payout_reconstructed_from_bound_raw_evidence": True,
            "missing_market_payout_never_filled": True,
            "target_disagreement_preserved": True,
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    args = parser.parse_args()
    try:
        config_path = args.config.resolve()
        config = json.loads(config_path.read_text(encoding="utf-8"))
        result = validate(config, config_path)
        output = resolve(config["output"]["validation_path"])
        output.parent.mkdir(parents=True, exist_ok=True)
        temporary = output.with_name(output.name + ".tmp")
        temporary.write_bytes(canonical(result))
        os.replace(temporary, output)
    except (
        OSError,
        KeyError,
        ValueError,
        json.JSONDecodeError,
        DualTargetValidationError,
    ) as exc:
        print(f"ERROR: {exc}")
        return 2
    print(f"PASS: {result['reconstructed_counts']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
