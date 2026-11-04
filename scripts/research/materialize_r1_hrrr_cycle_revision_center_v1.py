"""Materialize an outcome-free HRRR cycle-to-cycle revision sidecar.

The input is the committed #71 selected-cycle lineage sidecar plus already
archived V6 HRRR temperature records. No observations, labels, prices, or
network services are read here.
"""
from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import io
import json
import math
import os
import subprocess
from collections import Counter, defaultdict
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo


ROOT = Path(__file__).resolve().parents[2]
EXPERIMENT = "r1_hrrr_cycle_revision_center_v1"
SOURCE_COMMIT = "9bcd785f63fe28e4819996071810fbda8596f33e"
SOURCE_PATH = "reports/research/researcher5_hrrr_thermal_curvature_v1/lineage/HRRR_ISSUED_THERMAL_HOURLY.csv.gz"
SOURCE_MANIFEST_PATH = "reports/research/researcher5_hrrr_thermal_curvature_v1/lineage/MANIFEST.json"
SOURCE_SHA256 = "a300308bba11455472c6ea0ad5f741cdbd6bf74ad4d5a7f0d50b711152a07e77"
SOURCE_MANIFEST_SHA256 = "dbcf3ec051f97a93a665bed53d157426a29f93bc0e25bd17904570e448b5f9a3"
V6_RECEIPT_SHA256 = "a117342f624415c9e58f4f2413dc28efdb1054a224587c8e46c2c25972550636"
V6_ROOT_DEFAULT = Path(r"C:\Users\foodg\OneDrive\Documents\Kalshi_projects\prediction_markets\weather_markets\data\processed\v6_full_history_20260829T040324Z")
RULES_PATH = ROOT / "configs/intraday_settlement_window_rules_v1.json"
OUT = ROOT / "reports/research" / EXPERIMENT / "inputs"
FEATURE = "hrrr_remaining_max_cycle_revision_f"
FIELDS = [
    "station", "event_local_date", "decision_time_utc", "current_cycle_utc",
    "previous_cycle_utc", FEATURE, "common_valid_hour_count", "missing_reason",
    "current_cycle_source_sha256", "previous_cycle_source_sha256",
]


class MaterializeError(RuntimeError):
    pass


def sha_bytes(payload: bytes) -> str:
    return hashlib.sha256(payload).hexdigest()


def sha_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def utc(value: str) -> datetime:
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        raise MaterializeError(f"timestamp is not timezone-aware: {value}")
    return parsed.astimezone(timezone.utc)


def previous_hour(cycle: str) -> str:
    return (utc(cycle) - timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M:%SZ")


def fixed_lst_window(event_date: str, offset_minutes: int) -> tuple[datetime, datetime]:
    """Return the fixed-offset 24-hour settlement window in UTC."""
    local_start = datetime.combine(date.fromisoformat(event_date), time.min)
    start_utc = (local_start - timedelta(minutes=offset_minutes)).replace(tzinfo=timezone.utc)
    return start_utc, start_utc + timedelta(days=1)


def event_months(rows: list[dict], rules: dict) -> set[str]:
    months: set[str] = set()
    for row in rows:
        offset = int(rules[row["station"]]["standard_utc_offset_minutes"])
        _, end = fixed_lst_window(row["event_local_date"], offset)
        months.add(row["event_local_date"][:7])
        if (end - timedelta(seconds=1)).strftime("%Y-%m") != row["event_local_date"][:7]:
            months.add((end - timedelta(seconds=1)).strftime("%Y-%m"))
    return months


def committed_blob(commit: str, relpath: str) -> bytes:
    result = subprocess.run(
        ["git", "show", f"{commit}:{relpath}"], cwd=ROOT,
        check=True, capture_output=True,
    )
    return result.stdout


def source_rows() -> tuple[list[dict], dict, dict]:
    payload = committed_blob(SOURCE_COMMIT, SOURCE_PATH)
    if sha_bytes(payload) != SOURCE_SHA256:
        raise MaterializeError("committed #71 selected-cycle sidecar hash mismatch")
    manifest_bytes = committed_blob(SOURCE_COMMIT, SOURCE_MANIFEST_PATH)
    if sha_bytes(manifest_bytes) != SOURCE_MANIFEST_SHA256:
        raise MaterializeError("committed #71 source manifest hash mismatch")
    manifest = json.loads(manifest_bytes.decode("utf-8"))
    if manifest.get("output_sha256") != SOURCE_SHA256 or manifest.get("output_rows") != 62472:
        raise MaterializeError("#71 source manifest does not bind expected sidecar")
    with gzip.GzipFile(fileobj=io.BytesIO(payload), mode="rb") as zipped:
        with io.TextIOWrapper(zipped, encoding="utf-8", newline="") as text:
            rows = list(csv.DictReader(text))
    expected = {"station", "event_local_date", "decision_time_utc", "hrrr_cycle_utc", "missing_reason"}
    if not rows or not expected.issubset(rows[0]):
        raise MaterializeError("#71 source sidecar schema mismatch")
    keys = [(r["station"], r["event_local_date"], r["decision_time_utc"]) for r in rows]
    if len(keys) != len(set(keys)) or len(rows) != 62472:
        raise MaterializeError("#71 source sidecar key count/uniqueness mismatch")
    return rows, manifest, {"sidecar_sha256": SOURCE_SHA256, "manifest_sha256": SOURCE_MANIFEST_SHA256}


def load_rules() -> tuple[dict, str]:
    data = RULES_PATH.read_bytes()
    parsed = json.loads(data.decode("utf-8"))
    if parsed.get("policy_id") != "intraday_settlement_window_rules_v1":
        raise MaterializeError("fixed-LST rule identity mismatch")
    return parsed["rules"], sha_bytes(data)


def months_between(first: str, last: str) -> list[str]:
    y, m = map(int, first.split("-"))
    ey, em = map(int, last.split("-"))
    result = []
    while (y, m) <= (ey, em):
        result.append(f"{y:04d}-{m:02d}")
        m += 1
        if m == 13:
            y, m = y + 1, 1
    return result


def cycle_month_index(value: str) -> tuple[int, int]:
    return tuple(map(int, value.split("-")))


def advance_month(value: str, n: int = 1) -> str:
    y, m = cycle_month_index(value)
    for _ in range(n):
        m += 1
        if m == 13:
            y, m = y + 1, 1
    return f"{y:04d}-{m:02d}"


def read_hrrr_month(path: Path, station: str, wanted_cycles: set[str], index: dict) -> int:
    """Index only temperature records for the explicitly needed issue cycles."""
    count = 0
    with gzip.open(path, "rt", encoding="utf-8", newline="") as stream:
        reader = csv.DictReader(stream)
        required = {"model", "station", "cycle_utc", "valid_time_utc", "variable", "value",
                    "assumed_available_at_utc", "assumed_delay_minutes", "availability_certified",
                    "source_artifact_sha256", "source_grid_identity_sha256"}
        if not required.issubset(reader.fieldnames or []):
            raise MaterializeError(f"V6 source schema mismatch: {path}")
        for row in reader:
            if row["model"] != "hrrr" or row["station"] != station or row["variable"] != "temperature_2m":
                continue
            cycle = row["cycle_utc"]
            if cycle not in wanted_cycles:
                continue
            if row["availability_certified"].strip().lower() not in ("false", "0"):
                raise MaterializeError("expected V6 HRRR availability to remain assumption-based")
            if int(row["assumed_delay_minutes"]) != 45:
                raise MaterializeError("V6 HRRR delay assumption changed from the frozen 45 minutes")
            valid = utc(row["valid_time_utc"])
            value = float(row["value"])
            if not math.isfinite(value):
                raise MaterializeError("nonfinite V6 temperature value")
            availability = utc(row["assumed_available_at_utc"])
            prior = index.setdefault(cycle, {"values": {}, "availability": availability,
                                             "grid_ids": set(), "source_ids": set()})
            if prior["availability"] != availability:
                raise MaterializeError(f"inconsistent assumed availability for {station} {cycle}")
            prior["grid_ids"].add(row["source_grid_identity_sha256"])
            prior["source_ids"].add(row["source_artifact_sha256"])
            old = prior["values"].get(valid)
            if old is not None and old != value:
                raise MaterializeError(f"conflicting temperature value for {station} {cycle} {valid}")
            prior["values"][valid] = value
            count += 1
    return count


def cycle_revision(row: dict, records: dict, rules: dict) -> tuple[float | None, int, str, str, str, str]:
    current = row.get("hrrr_cycle_utc", "").strip()
    if not current:
        return None, 0, "", "", "", "missing_selected_cycle"
    previous = previous_hour(current)
    decision = utc(row["decision_time_utc"])
    offset = int(rules[row["station"]]["standard_utc_offset_minutes"])
    _, end = fixed_lst_window(row["event_local_date"], offset)
    if utc(current) + timedelta(minutes=45) > decision or utc(previous) + timedelta(minutes=45) > decision:
        return None, 0, current, previous, "", "cycle_not_available_by_decision"
    if current not in records or previous not in records:
        return None, 0, current, previous, "", "cycle_missing_from_v6_archive"
    c, p = records[current], records[previous]
    if len(c["grid_ids"]) != 1 or c["grid_ids"] != p["grid_ids"]:
        return None, 0, current, previous, "", "source_grid_identity_mismatch"
    if c["availability"] > decision or p["availability"] > decision:
        return None, 0, current, previous, "", "cycle_not_available_by_decision"
    c_times = {t for t in c["values"] if decision < t < end}
    p_times = {t for t in p["values"] if decision < t < end}
    if len(c_times) < 2 or c_times != p_times:
        return None, len(c_times & p_times), current, previous, "", "post_decision_valid_hours_not_identical"
    current_max = max(c["values"][t] for t in c_times)
    previous_max = max(p["values"][t] for t in p_times)
    c_source = ";".join(sorted(c["source_ids"]))
    p_source = ";".join(sorted(p["source_ids"]))
    return current_max - previous_max, len(c_times), current, previous, c_source, p_source


def write_gzip(path: Path, rows: list[dict]) -> None:
    if not rows:
        raise MaterializeError("cannot write an empty sidecar")
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    with temporary.open("wb") as raw:
        with gzip.GzipFile(filename="", fileobj=raw, mode="wb", mtime=0, compresslevel=6) as zipped:
            with io.TextIOWrapper(zipped, encoding="utf-8", newline="") as text:
                writer = csv.DictWriter(text, fieldnames=FIELDS, lineterminator="\n")
                writer.writeheader()
                writer.writerows(rows)
    os.replace(temporary, path)


def write_json_lf(path: Path, value: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="\n") as stream:
        json.dump(value, stream, sort_keys=True, separators=(",", ":"))
        stream.write("\n")


def materialize(v6_root: Path, out_dir: Path = OUT) -> dict:
    receipt = v6_root / "DOWNLOAD_RECEIPT.json"
    if not receipt.is_file() or sha_file(receipt) != V6_RECEIPT_SHA256:
        raise MaterializeError("existing V6 download receipt missing or changed")
    rules, rules_sha = load_rules()
    keys, source_manifest, source_bindings = source_rows()
    output_rows: list[dict] = []
    source_shards: dict[str, dict] = {}
    missing_months: list[str] = []
    indexed_records = 0
    station_groups: dict[str, list[dict]] = defaultdict(list)
    for row in keys:
        station_groups[row["station"]].append(row)
    for station in sorted(station_groups):
        rows = station_groups[station]
        needed_cycles: set[str] = set()
        needed_months: set[str] = set()
        for row in rows:
            current = row.get("hrrr_cycle_utc", "").strip()
            if not current:
                continue
            previous = previous_hour(current)
            needed_cycles.update((current, previous))
            offset = int(rules[station]["standard_utc_offset_minutes"])
            _, end = fixed_lst_window(row["event_local_date"], offset)
            needed_months.add(row["event_local_date"][:7])
            if end.strftime("%Y-%m") != row["event_local_date"][:7]:
                needed_months.add(end.strftime("%Y-%m"))
        records: dict = {}
        for month in sorted(needed_months):
            relative = f"months/{month}/shards/model=hrrr/station={station}/{month}/forecast_{month}.csv.gz"
            path = v6_root / relative
            if not path.is_file():
                missing_months.append(relative)
                continue
            month_manifest_path = v6_root / "months" / month / "source_manifest.json"
            if not month_manifest_path.is_file():
                raise MaterializeError(f"V6 source manifest missing for {month}")
            month_manifest_bytes = month_manifest_path.read_bytes()
            month_manifest = json.loads(month_manifest_bytes.decode("utf-8"))
            spec = month_manifest.get("output_shards", {}).get(
                f"model=hrrr/station={station}/{month}/forecast_{month}.csv.gz"
            )
            if not spec or int(spec.get("size_bytes", -1)) != path.stat().st_size:
                raise MaterializeError(f"V6 monthly manifest identity mismatch: {relative}")
            file_hash = sha_file(path)
            source_shards[relative] = {
                "bytes": path.stat().st_size, "sha256": file_hash,
                "month_source_manifest_sha256": sha_bytes(month_manifest_bytes),
            }
            indexed_records += read_hrrr_month(path, station, needed_cycles, records)
        for row in rows:
            value, hours, current, previous, current_sources, previous_sources = cycle_revision(row, records, rules)
            output_rows.append({
                "station": station,
                "event_local_date": row["event_local_date"],
                "decision_time_utc": row["decision_time_utc"],
                "current_cycle_utc": current,
                "previous_cycle_utc": previous,
                FEATURE: "" if value is None else f"{value:.8f}",
                "common_valid_hour_count": hours,
                "missing_reason": "" if value is not None else cycle_revision(row, records, rules)[-1],
                "current_cycle_source_sha256": current_sources,
                "previous_cycle_source_sha256": previous_sources,
            })
    output_rows.sort(key=lambda r: (r["station"], r["event_local_date"], r["decision_time_utc"]))
    keys_out = [(r["station"], r["event_local_date"], r["decision_time_utc"]) for r in output_rows]
    expected = [(r["station"], r["event_local_date"], r["decision_time_utc"]) for r in keys]
    if len(output_rows) != len(keys) or len(set(keys_out)) != len(keys_out) or set(keys_out) != set(expected):
        raise MaterializeError("cycle-revision sidecar key parity failed")
    sidecar_path = out_dir / "HRRR_CYCLE_REVISION.csv.gz"
    write_gzip(sidecar_path, output_rows)
    counts = Counter()
    by_station = defaultdict(Counter)
    by_month = defaultdict(Counter)
    by_local_hour = defaultdict(Counter)
    for row in output_rows:
        good = bool(row[FEATURE])
        reason = row["missing_reason"] or "eligible"
        counts["rows"] += 1
        counts["eligible"] += int(good)
        counts["missing"] += int(not good)
        counts[f"reason:{reason}"] += 1
        st = row["station"]
        local = utc(row["decision_time_utc"]).astimezone(ZoneInfo(rules[st]["civil_timezone"]))
        by_station[st]["rows"] += 1
        by_station[st]["eligible"] += int(good)
        by_station[st]["missing"] += int(not good)
        by_month[row["event_local_date"][:7]]["rows"] += 1
        by_month[row["event_local_date"][:7]]["eligible"] += int(good)
        by_local_hour[f"{local.hour:02d}"]["rows"] += 1
        by_local_hour[f"{local.hour:02d}"]["eligible"] += int(good)
    result = {
        "schema_version": 1,
        "experiment_id": EXPERIMENT,
        "status": "LABEL_FREE_CYCLE_REVISION_FEATURE_MATERIALIZED",
        "feature": FEATURE,
        "feature_definition": "max(current HRRR 2m temperature) - max(exact prior hourly cycle HRRR 2m temperature) over identical valid hours strictly after decision and inside the fixed-LST event day",
        "minimum_identical_post_decision_valid_hours": 2,
        "availability": "V6 configured 45-minute delay; historical receipt not certified",
        "model_scoring_performed": False,
        "labels_or_outcomes_read": False,
        "market_or_payout_data_read": False,
        "source_bindings": {
            **source_bindings,
            "source_commit": SOURCE_COMMIT,
            "v6_download_receipt_sha256": V6_RECEIPT_SHA256,
            "fixed_lst_rules_sha256": rules_sha,
            "v6_archive_root": str(v6_root),
        },
        "source_shards": source_shards,
        "missing_source_month_files": missing_months,
        "source_forecast_rows_indexed": indexed_records,
        "input_decision_keys": len(keys),
        "feature_coverage": {
            "overall": dict(counts),
            "by_station": {k: dict(v) for k, v in by_station.items()},
            "by_event_month": {k: dict(v) for k, v in by_month.items()},
            "by_local_hour": {k: dict(v) for k, v in by_local_hour.items()},
        },
        "output": {
            "path": sidecar_path.as_posix(),
            "rows": len(output_rows),
            "bytes": sidecar_path.stat().st_size,
            "sha256": sha_file(sidecar_path),
            "fields": FIELDS,
        },
        "materializer_sha256": sha_file(Path(__file__)),
    }
    manifest_path = out_dir / "HRRR_CYCLE_REVISION.MANIFEST.json"
    write_json_lf(manifest_path, result)
    result["manifest_path"] = manifest_path.as_posix()
    result["manifest_sha256"] = sha_file(manifest_path)
    return result


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--v6-root", type=Path, default=V6_ROOT_DEFAULT)
    parser.add_argument("--output-dir", type=Path, default=OUT)
    args = parser.parse_args()
    print(json.dumps(materialize(args.v6_root, args.output_dir), sort_keys=True, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
