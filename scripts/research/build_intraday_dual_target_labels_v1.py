"""Build a deterministic dual weather-proxy / exact-market-payout label layer."""

from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import io
import json
import os
from collections import defaultdict
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CONFIG = ROOT / "configs/intraday_dual_target_labels_v1.json"


class DualTargetError(RuntimeError):
    """Raised when an input identity or target-separation invariant fails."""


FIELDS = [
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


def relative(path: Path) -> str:
    try:
        return path.resolve().relative_to(ROOT.resolve()).as_posix()
    except ValueError:
        return str(path.resolve())


def verify_file(contract: dict[str, Any], label: str) -> Path:
    path = resolve(contract["path"])
    if not path.is_file():
        raise DualTargetError(f"{label} missing")
    if "bytes" in contract and path.stat().st_size != int(contract["bytes"]):
        raise DualTargetError(f"{label} size mismatch")
    if digest(path) != contract["sha256"]:
        raise DualTargetError(f"{label} SHA-256 mismatch")
    return path


def load_weather_labels(
    panel_index: dict[str, Any], stations: set[str]
) -> tuple[dict[tuple[str, str], dict[str, str]], dict[str, Any]]:
    labels: dict[tuple[str, str], dict[str, str]] = {}
    contracts: dict[str, Any] = {}
    for station in sorted(stations):
        panel_contract = panel_index["stations"][station]
        panel_config_path = resolve(panel_contract["derived_panel_config_path"])
        if digest(panel_config_path) != panel_contract["derived_panel_config_sha256"]:
            raise DualTargetError(f"{station} panel config identity mismatch")
        panel_config = json.loads(panel_config_path.read_text(encoding="utf-8"))
        contract = panel_config["inputs"]["labels"]
        label_path = resolve(contract["path"])
        manifest_path = resolve(contract["manifest_path"])
        if (
            label_path.stat().st_size != int(contract["bytes"])
            or digest(label_path) != contract["sha256"]
            or digest(manifest_path) != contract["manifest_sha256"]
        ):
            raise DualTargetError(f"{station} weather label identity mismatch")
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        if manifest.get("verdict") != "PASS":
            raise DualTargetError(f"{station} weather label manifest is not PASS")
        with gzip.open(label_path, "rt", encoding="utf-8", newline="") as handle:
            reader = csv.DictReader(handle)
            for line_number, row in enumerate(reader, start=2):
                if row["station"] != station:
                    raise DualTargetError(
                        f"{station} weather label substitution at line {line_number}"
                    )
                key = (station, row["event_local_date"])
                if key in labels:
                    raise DualTargetError(f"duplicate weather label {key}")
                if row["authoritative_for_kalshi"].lower() != "false":
                    raise DualTargetError(f"{station} ACIS proxy marked authoritative")
                labels[key] = row
        contracts[station] = {
            "path": relative(label_path),
            "bytes": label_path.stat().st_size,
            "sha256": digest(label_path),
            "manifest_path": relative(manifest_path),
            "manifest_sha256": digest(manifest_path),
        }
    return labels, contracts


def market_record_hash(record: dict[str, Any]) -> str:
    return hashlib.sha256(
        json.dumps(
            record, sort_keys=True, separators=(",", ":"), ensure_ascii=True
        ).encode("ascii")
    ).hexdigest()


def summarize_market_event(records: list[dict[str, Any]]) -> dict[str, str]:
    if not records:
        raise DualTargetError("empty market event")
    tickers = {str(record["event_ticker"]) for record in records}
    dates = {str(record["event_date"]) for record in records}
    if len(tickers) != 1 or len(dates) != 1:
        raise DualTargetError("market event identity conflict")
    hashes = sorted(str(record["market_record_sha256"]) for record in records)
    if len(hashes) != len(set(hashes)):
        raise DualTargetError("duplicate market record identity")
    values = {
        float(record["expiration_value"])
        for record in records
        if str(record.get("expiration_value", "")).strip()
    }
    if len(values) > 1:
        raise DualTargetError("conflicting market payout values")
    if values:
        value = next(iter(values))
        if not value.is_integer():
            raise DualTargetError("non-integer market payout")
        payout = f"{value:.1f}"
        status = "captured_settled"
        exact = "1"
    else:
        payout = ""
        status = "captured_missing_expiration"
        exact = "0"
    return {
        "event_ticker": next(iter(tickers)),
        "event_date": next(iter(dates)),
        "market_payout_f": payout,
        "market_payout_status": status,
        "market_payout_exact": exact,
        "market_record_set_sha256": hashlib.sha256(canonical(hashes)).hexdigest(),
    }


def load_market_events(
    evidence_path: Path, station_series: dict[str, str]
) -> dict[tuple[str, str], dict[str, str]]:
    grouped: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    with evidence_path.open(encoding="utf-8") as handle:
        for line_number, line in enumerate(handle, start=1):
            record = json.loads(line)
            station = record.get("station")
            if (
                station not in station_series
                or record.get("record_type") != "market_quote_settlement_v2"
            ):
                continue
            if record.get("series_ticker") != station_series[station]:
                raise DualTargetError(f"series substitution at line {line_number}")
            if market_record_hash(record["market_record"]) != record[
                "market_record_sha256"
            ]:
                raise DualTargetError(f"market record hash mismatch at line {line_number}")
            grouped[(station, record["event_date"])].append(record)
    events: dict[tuple[str, str], dict[str, str]] = {}
    for key, records in sorted(grouped.items()):
        event = summarize_market_event(records)
        if event["event_date"] != key[1]:
            raise DualTargetError(f"event-date substitution for {key}")
        events[key] = event
    return events


def build_rows(
    labels: dict[tuple[str, str], dict[str, str]],
    events: dict[tuple[str, str], dict[str, str]],
) -> list[dict[str, str]]:
    unexpected = sorted(set(events) - set(labels))
    if unexpected:
        raise DualTargetError(f"market event lacks bound weather proxy: {unexpected[0]}")
    rows: list[dict[str, str]] = []
    for key in sorted(labels):
        label = labels[key]
        event = events.get(key)
        weather_value = float(label["settlement_max_temp_f"])
        if event is None:
            event = {
                "event_ticker": "",
                "market_payout_f": "",
                "market_payout_status": "not_captured",
                "market_payout_exact": "0",
                "market_record_set_sha256": "",
            }
        market_value = event["market_payout_f"]
        if market_value:
            difference = float(market_value) - weather_value
            agreement = str(int(difference == 0.0))
            difference_text = f"{difference:.1f}"
        else:
            agreement = ""
            difference_text = ""
        rows.append(
            {
                "station": key[0],
                "event_local_date": key[1],
                "weather_proxy_acis_f": f"{weather_value:.1f}",
                "weather_proxy_available_at_utc": label["label_available_at_utc"],
                "weather_proxy_status": "non_authoritative_for_kalshi",
                "weather_proxy_source_artifact_sha256": label[
                    "source_artifact_sha256"
                ],
                "market_event_ticker": event["event_ticker"],
                "market_payout_f": market_value,
                "market_payout_status": event["market_payout_status"],
                "market_payout_exact": event["market_payout_exact"],
                "targets_agree": agreement,
                "market_minus_weather_proxy_f": difference_text,
                "market_record_set_sha256": event["market_record_set_sha256"],
            }
        )
    return rows


def write_rows(path: Path, rows: list[dict[str, str]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    with temporary.open("wb") as raw:
        with gzip.GzipFile(filename="", fileobj=raw, mode="wb", mtime=0) as compressed:
            with io.TextIOWrapper(compressed, encoding="utf-8", newline="") as text:
                writer = csv.DictWriter(text, fieldnames=FIELDS, lineterminator="\n")
                writer.writeheader()
                writer.writerows(rows)
    os.replace(temporary, path)


def build(config: dict[str, Any], config_path: Path) -> dict[str, Any]:
    evidence_path = verify_file(config["market_evidence"], "market evidence")
    manifest_path = resolve(config["market_evidence"]["manifest_path"])
    if digest(manifest_path) != config["market_evidence"]["manifest_sha256"]:
        raise DualTargetError("market evidence manifest SHA-256 mismatch")
    source_manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if source_manifest.get("raw_evidence_sha256") != config["market_evidence"]["sha256"]:
        raise DualTargetError("market source manifest does not bind evidence")
    panel_index_path = verify_file(config["panel_index"], "panel index")
    panel_index = json.loads(panel_index_path.read_text(encoding="utf-8"))
    audit_path = verify_file(config["settlement_audit"], "settlement audit")
    audit = json.loads(audit_path.read_text(encoding="utf-8"))
    if audit.get("verdict") != config["settlement_audit"]["required_verdict"]:
        raise DualTargetError("unexpected settlement audit verdict")
    stations = set(config["station_series"])
    labels, label_contracts = load_weather_labels(panel_index, stations)
    events = load_market_events(evidence_path, config["station_series"])
    rows = build_rows(labels, events)
    output_path = resolve(config["output"]["data_path"])
    write_rows(output_path, rows)
    counts: dict[str, int] = defaultdict(int)
    for row in rows:
        counts[row["market_payout_status"]] += 1
    comparable = [row for row in rows if row["market_payout_exact"] == "1"]
    mismatches = [row for row in comparable if row["targets_agree"] == "0"]
    return {
        "schema_version": 1,
        "label_layer_id": config["label_layer_id"],
        "verdict": "PASS_TARGETS_SEPARATED",
        "claim_scope": config["claim_scope"],
        "config_sha256": digest(config_path),
        "program_sha256": digest(Path(__file__)),
        "policy": config["policy"],
        "inputs": {
            "market_evidence_sha256": digest(evidence_path),
            "market_evidence_manifest_sha256": digest(manifest_path),
            "panel_index_sha256": digest(panel_index_path),
            "settlement_audit_sha256": digest(audit_path),
            "weather_labels": label_contracts,
        },
        "counts": {
            "rows": len(rows),
            "stations": len({row["station"] for row in rows}),
            "dates": len({row["event_local_date"] for row in rows}),
            "captured_settled": counts["captured_settled"],
            "captured_missing_expiration": counts["captured_missing_expiration"],
            "not_captured": counts["not_captured"],
            "exact_market_weather_matches": len(comparable) - len(mismatches),
            "exact_market_weather_mismatches": len(mismatches),
        },
        "mismatches": [
            {
                "station": row["station"],
                "event_local_date": row["event_local_date"],
                "weather_proxy_acis_f": float(row["weather_proxy_acis_f"]),
                "market_payout_f": float(row["market_payout_f"]),
                "market_event_ticker": row["market_event_ticker"],
            }
            for row in mismatches
        ],
        "output": {
            "path": relative(output_path),
            "bytes": output_path.stat().st_size,
            "sha256": digest(output_path),
            "deterministic_gzip_mtime": 0,
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    args = parser.parse_args()
    try:
        config_path = args.config.resolve()
        config = json.loads(config_path.read_text(encoding="utf-8"))
        manifest = build(config, config_path)
        output = resolve(config["output"]["manifest_path"])
        output.parent.mkdir(parents=True, exist_ok=True)
        temporary = output.with_name(output.name + ".tmp")
        temporary.write_bytes(canonical(manifest))
        os.replace(temporary, output)
    except (OSError, KeyError, ValueError, json.JSONDecodeError, DualTargetError) as exc:
        print(f"ERROR: {exc}")
        return 2
    print(f"{manifest['verdict']}: {manifest['counts']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
