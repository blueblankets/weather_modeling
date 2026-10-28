"""Bounded source pipeline for the frozen GOES-18 LST skin-air study.

This module creates an outcome-free candidate prediction file. Evaluation of
held-out labels and market probabilities is intentionally kept elsewhere.
"""
from __future__ import annotations

import argparse
import bisect
import concurrent.futures
import csv
import datetime as dt
import gzip
import hashlib
import io
import json
import math
import os
import re
import tempfile
import threading
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from collections import defaultdict
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
EXP = "goes_lst_skin_air_gradient_v1"
PRED_REL = Path("reports/research/full_history_feature_mechanisms_v1/scored/B/predictions.csv.gz")
BCONFIG_REL = Path("reports/research/full_history_feature_mechanisms_v1/config.json")
STATION_REL = Path("configs/geographic_rich_native_transfer_v1.json")
PRED_SHA = "1f1cb3b930ff6312bb1ac38926b5b65fd0b7c9def9a52e6d0e9b3c1c7cc7660c"
BCONFIG_SHA = "79c0f8c688db8086d97d4a8018b10ba368c5058bd91363f84c5d489a00515e3f"
PANEL_SHA = "3c9f3d456b4a90efaae1867c2446cd7310f7b8d53c162cdf5c799095885b3325"
STATION_SHA = "3eb7638563f288fc6f593ba727b7400cb0e70abc8916ee0c58fe96154758073c"
MARKET_SHA = "0f6cf97fc4f069cf2d598253f0abe1a6fab0c1ae8e67950d9a828e8de1331f77"
TRAIN_BEFORE = "2026-05-01"
MAX_AGE = 90.0
AIR_TOL = 10.0
MIN_COVERAGE = 0.25
MIN_STATION_DATES = 20
MIN_STATIONS = 6
MAX_FILES = 5000
MAX_BYTES = 8_000_000_000
S3 = "https://noaa-goes18.s3.amazonaws.com"
_download_rate_lock = threading.Lock()
_next_download_start = 0.0


class StudyError(RuntimeError):
    pass


def digest(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def atomic_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=path.name + ".", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
            json.dump(value, f, ensure_ascii=False, sort_keys=True, indent=2)
            f.write("\n")
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def atomic_gzip_csv(path: Path, fields: list[str], rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=path.name + ".", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as raw:
            with gzip.GzipFile(filename="", mode="wb", fileobj=raw, mtime=0) as zipped:
                with io.TextIOWrapper(zipped, encoding="utf-8", newline="") as text:
                    writer = csv.DictWriter(text, fieldnames=fields, extrasaction="raise")
                    writer.writeheader()
                    writer.writerows(rows)
                    text.flush()
            raw.flush()
            os.fsync(raw.fileno())
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def utc(value: str) -> dt.datetime:
    parsed = dt.datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        raise StudyError(f"timestamp lacks timezone: {value}")
    return parsed.astimezone(dt.timezone.utc)


def iso(value: dt.datetime) -> str:
    return value.astimezone(dt.timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def rowkey(row: dict[str, str]) -> tuple[str, str, str]:
    return row["station"], row["event_local_date"], row["decision_time_utc"]


def projected_csv_rows(reader, fields: list[str]):
    try:
        header = next(reader)
    except StopIteration as exc:
        raise StudyError("empty frozen prediction artifact") from exc
    missing = set(fields) - set(header)
    if missing:
        raise StudyError(f"missing reference columns: {sorted(missing)}")
    indices = {name: header.index(name) for name in fields}
    for values in reader:
        yield {name: values[index] for name, index in indices.items()}


def partition_fit_rows(reader) -> tuple[list[dict[str, str]], list[dict[str, str]]]:
    """Project baseline columns; index the weather label only for training dates."""
    try:
        header = next(reader)
    except StopIteration as exc:
        raise StudyError("empty frozen prediction artifact") from exc
    fields = ["station", "event_local_date", "decision_time_utc",
              "candidate_location_f", "candidate_scale_f"]
    missing = set(fields + ["label_max_temp_f"]) - set(header)
    if missing:
        raise StudyError(f"missing fit reference columns: {sorted(missing)}")
    indices = {name: header.index(name) for name in fields}
    label_index = header.index("label_max_temp_f")
    training, testing = [], []
    for values in reader:
        row = {name: values[index] for name, index in indices.items()}
        if row["event_local_date"] < TRAIN_BEFORE:
            row["label_max_temp_f"] = values[label_index]
            training.append(row)
        else:
            testing.append(row)
    return training, testing


def read_reference() -> list[dict[str, str]]:
    path = ROOT / PRED_REL
    if digest(path) != PRED_SHA:
        raise StudyError("frozen C1+B prediction hash mismatch")
    required = ["station", "event_local_date", "decision_time_utc",
                "candidate_location_f", "candidate_scale_f"]
    with gzip.open(path, "rt", encoding="utf-8", newline="") as f:
        rows = list(projected_csv_rows(csv.reader(f), required))
    keys = {rowkey(row) for row in rows}
    if len(rows) != 42657 or len(keys) != 42657:
        raise StudyError("reference row/key count mismatch")
    return rows


def data_root() -> Path:
    return ROOT / "data/local" / EXP


def make_plan(path: Path) -> None:
    rows = read_reference()
    decisions = [
        {name: row[name] for name in ("station", "event_local_date", "decision_time_utc")}
        for row in rows
    ]
    decisions.sort(key=rowkey)
    atomic_json(path, {
        "schema_version": 1, "experiment_id": EXP, "reference_predictions_sha256": PRED_SHA,
        "decision_count": len(decisions), "unique_keys": len({rowkey(r) for r in decisions}),
        "train_before": TRAIN_BEFORE, "decision_keys": decisions,
        "status": "KEY_PLAN_ONLY_NO_SOURCE_VALUES",
    })


def parse_scan_end(key: str) -> dt.datetime:
    match = re.search(r"_e(\d{14})_c\d+\.nc$", key)
    if not match:
        raise StudyError(f"cannot parse GOES scan end: {key}")
    digits = match.group(1)
    value = dt.datetime.strptime(digits[:11], "%Y%j%H%M").replace(
        second=int(digits[11:13]), tzinfo=dt.timezone.utc)
    return value + dt.timedelta(milliseconds=int(digits[13]) * 100)


def child(element: ET.Element, name: str, default: str = "") -> str:
    for item in element:
        if item.tag.rsplit("}", 1)[-1] == name:
            return item.text or default
    return default


def get_xml(params: dict[str, str]) -> bytes:
    last: Exception | None = None
    for attempt in range(5):
        try:
            url = S3 + "/?" + urllib.parse.urlencode(params)
            req = urllib.request.Request(url, headers={"User-Agent": "Cumulus-GOES-study/1.0"})
            with urllib.request.urlopen(req, timeout=45) as response:
                return response.read()
        except Exception as exc:
            last = exc
            if attempt < 4:
                time.sleep(min(2 ** attempt, 16))
    raise StudyError(f"public NOAA listing failed after retries: {last}")


def list_day(day: dt.date) -> list[dict[str, Any]]:
    prefix = f"ABI-L2-LSTC/{day.year}/{day.strftime('%j')}/"
    params = {"list-type": "2", "prefix": prefix, "max-keys": "1000"}
    result: list[dict[str, Any]] = []
    while True:
        root = ET.fromstring(get_xml(params))
        for node in root.iter():
            if node.tag.rsplit("}", 1)[-1] != "Contents":
                continue
            key = child(node, "Key")
            if not key.endswith(".nc") or "ABI-L2-LSTC-M6_G18_" not in key:
                continue
            result.append({
                "key": key,
                "last_modified_utc": iso(utc(child(node, "LastModified"))),
                "scan_end_utc": iso(parse_scan_end(key)),
                "size_bytes": int(child(node, "Size")),
                "etag": child(node, "ETag").strip('"'),
            })
        if child(root, "IsTruncated", "false").lower() != "true":
            break
        token = child(root, "NextContinuationToken")
        if not token:
            raise StudyError("truncated S3 listing missing continuation token")
        params["continuation-token"] = token
    return result



def choose_asof_scan(decision: dt.datetime, candidates: list[dict[str, Any]]) -> dict[str, Any] | None:
    eligible = []
    for item in candidates:
        end, modified = utc(item["scan_end_utc"]), utc(item["last_modified_utc"])
        age = (decision - end).total_seconds() / 60
        if end <= decision and modified <= decision and 0 <= age <= MAX_AGE:
            eligible.append((end, modified, item["key"], item))
    return max(eligible, default=(None, None, None, None), key=lambda value: value[:3])[3]

def make_catalog(plan_path: Path, output: Path) -> dict[str, Any]:
    plan = json.loads(plan_path.read_text(encoding="utf-8"))
    if plan.get("experiment_id") != EXP or plan.get("reference_predictions_sha256") != PRED_SHA:
        raise StudyError("decision-plan identity mismatch")
    dates: set[dt.date] = set()
    for row in plan["decision_keys"]:
        decision = utc(row["decision_time_utc"])
        dates.add(decision.date())
        dates.add((decision - dt.timedelta(days=1)).date())
    progress_path = output.with_name("listing_progress.json")
    plan_sha = digest(plan_path)
    if progress_path.is_file():
        progress = json.loads(progress_path.read_text(encoding="utf-8"))
        if progress.get("plan_sha256") != plan_sha:
            raise StudyError("listing resume plan hash changed")
    else:
        progress = {"schema_version": 1, "experiment_id": EXP, "plan_sha256": plan_sha,
                    "days": {}}
    for day in sorted(dates):
        day_text = day.isoformat()
        if day_text not in progress["days"]:
            progress["days"][day_text] = {
                "listed_at_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
                "objects": list_day(day),
            }
            atomic_json(progress_path, progress)
        time.sleep(0.10)
    listed = [
        item for day_text in sorted(progress["days"])
        for item in progress["days"][day_text]["objects"]
    ]
    by_day: dict[dt.date, list[dict[str, Any]]] = defaultdict(list)
    for item in listed:
        by_day[utc(item["scan_end_utc"]).date()].append(item)
    selection: list[dict[str, Any]] = []
    unique: dict[str, dict[str, Any]] = {}
    for row in plan["decision_keys"]:
        decision = utc(row["decision_time_utc"])
        candidates = []
        for day in (decision.date(), (decision - dt.timedelta(days=1)).date()):
            candidates.extend(by_day.get(day, []))
        chosen = choose_asof_scan(decision, candidates)
        if chosen is not None:
            unique[chosen["key"]] = chosen
        selection.append({
            "station": row["station"], "event_local_date": row["event_local_date"],
            "decision_time_utc": row["decision_time_utc"],
            "object_key": None if chosen is None else chosen["key"],
        })
    total = sum(item["size_bytes"] for item in unique.values())
    if len(unique) > MAX_FILES or total > MAX_BYTES:
        raise StudyError(f"predeclared source cap exceeded: files={len(unique)} bytes={total}")
    catalog = {
        "schema_version": 1, "experiment_id": EXP,
        "reference_predictions_sha256": PRED_SHA,
        "catalog_asof_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
        "listed_object_count": len(listed), "selected_object_count": len(unique),
        "selected_total_bytes": total,
        "selected_objects": [unique[k] for k in sorted(unique)],
        "selection_by_key": selection, "status": "CATALOGED_NO_DOWNLOAD",
    }
    atomic_json(output, catalog)
    return catalog


def object_path(store: Path, key: str) -> Path:
    path = (store / Path(*key.split("/"))).resolve()
    path.relative_to(store.resolve())
    return path

def throttle_download() -> None:
    global _next_download_start
    with _download_rate_lock:
        now = time.monotonic()
        if now < _next_download_start:
            time.sleep(_next_download_start - now)
        _next_download_start = time.monotonic() + 0.5

def download_file(item: dict[str, Any], store: Path, ledger: dict[str, Any]) -> dict[str, Any]:
    key, path = item["key"], object_path(store, item["key"])
    recorded = ledger.get("objects", {}).get(key)
    if path.is_file() and recorded and path.stat().st_size == item["size_bytes"] \
            and digest(path) == recorded.get("sha256") and recorded.get("etag") == item["etag"]:
        return recorded
    path.parent.mkdir(parents=True, exist_ok=True)
    partial = path.with_suffix(path.suffix + ".part")
    if partial.exists():
        partial.unlink()
    url = S3 + "/" + urllib.parse.quote(key, safe="/")
    last: Exception | None = None
    for attempt in range(5):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Cumulus-GOES-study/1.0"})
            throttle_download()
            with urllib.request.urlopen(req, timeout=60) as response, partial.open("wb") as f:
                etag = response.headers.get("ETag", "").strip('"')
                length = response.headers.get("Content-Length")
                if etag and etag != item["etag"]:
                    raise StudyError(f"ETag changed since listing: {key}")
                if length and int(length) != item["size_bytes"]:
                    raise StudyError(f"listed object size changed: {key}")
                total = 0
                while True:
                    block = response.read(1024 * 1024)
                    if not block:
                        break
                    total += len(block)
                    if total > item["size_bytes"]:
                        raise StudyError(f"download exceeds listed size: {key}")
                    f.write(block)
                f.flush()
                os.fsync(f.fileno())
            if total != item["size_bytes"]:
                raise StudyError(f"download byte count mismatch: {key}")
            os.replace(partial, path)
            return {**item, "sha256": digest(path), "downloaded_bytes": path.stat().st_size}
        except Exception as exc:
            last = exc
            if partial.exists():
                partial.unlink()
            if attempt < 4:
                time.sleep(min(2 ** attempt, 16))
    raise StudyError(f"download failed after retries for {key}: {last}")


def download_catalog(catalog_path: Path, store: Path) -> dict[str, Any]:
    catalog = json.loads(catalog_path.read_text(encoding="utf-8"))
    if catalog.get("experiment_id") != EXP:
        raise StudyError("catalog identity mismatch")
    objects = catalog["selected_objects"]
    total = sum(int(item["size_bytes"]) for item in objects)
    if len(objects) > MAX_FILES or total > MAX_BYTES:
        raise StudyError("catalog exceeds frozen file/byte cap")
    ledger_path = store / "download_ledger.json"
    ledger = json.loads(ledger_path.read_text(encoding="utf-8")) if ledger_path.exists() \
        else {"schema_version": 1, "experiment_id": EXP, "objects": {}}
    if ledger.get("experiment_id") != EXP:
        raise StudyError("download ledger experiment mismatch")
    store.mkdir(parents=True, exist_ok=True)
    complete = dict(ledger.get("objects", {}))
    # Low, fixed concurrency. Each completed file is atomically ledgered for restart.
    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
        futures = {pool.submit(download_file, item, store, ledger): item for item in objects}
        for future in concurrent.futures.as_completed(futures):
            record = future.result()
            complete[record["key"]] = record
            atomic_json(ledger_path, {
                "schema_version": 1, "experiment_id": EXP, "objects": complete,
            })
            time.sleep(0.10)
    result = {
        "schema_version": 1, "experiment_id": EXP, "status": "DOWNLOAD_COMPLETE",
        "catalog_sha256": digest(catalog_path),
        "downloaded_object_count": len(complete),
        "downloaded_total_bytes": sum(int(item["downloaded_bytes"]) for item in complete.values()),
        "ledger_sha256": digest(ledger_path),
    }
    atomic_json(store / "download_manifest.json", result)
    return result


def load_observations(panel_root: Path, stations: list[str]) -> dict[str, tuple[list[dt.datetime], list[tuple]]]:
    found: dict[str, tuple[list[dt.datetime], list[tuple]]] = {}
    for station in stations:
        path = panel_root / "prepared" / station / "observation_records.csv.gz"
        if not path.is_file():
            raise StudyError(f"missing Stage-1 observation records: {path}")
        records: list[tuple] = []
        with gzip.open(path, "rt", encoding="utf-8", newline="") as f:
            for row in csv.DictReader(f):
                if row.get("variable") != "temperature_2m":
                    continue
                observed_text = row.get("observation_time_utc", "")
                day = observed_text[:10]
                if not ("2026-02-01" <= day <= "2026-07-01"):
                    continue
                if row.get("unit") != "degF":
                    raise StudyError(f"unexpected ASOS temperature unit at {station}")
                method = row.get("availability_method", "")
                certified = row.get("causal_availability_certified", "")
                if method != "historical_archive_assumed_delay" or certified.lower() != "false":
                    raise StudyError(f"historical ASOS availability status changed at {station}")
                observed, available = utc(observed_text), utc(row["assumed_available_at_utc"])
                if available - observed != dt.timedelta(minutes=15):
                    raise StudyError(f"historical ASOS assumed delay changed at {station}")
                records.append((observed, available, float(row["value"]), method, certified))
        records.sort(key=lambda value: value[0])
        found[station] = ([row[0] for row in records], records)
    return found


def nearest_air(index: tuple[list[dt.datetime], list[tuple]], scan_end: dt.datetime,
                decision: dt.datetime) -> tuple | None:
    times, records = index
    lo = bisect.bisect_left(times, scan_end - dt.timedelta(minutes=AIR_TOL))
    hi = bisect.bisect_right(times, scan_end + dt.timedelta(minutes=AIR_TOL))
    eligible = [row for row in records[lo:hi] if row[0] <= decision and row[1] <= decision]
    return min(eligible, key=lambda row: (abs((row[0] - scan_end).total_seconds()), row[0])) \
        if eligible else None


def view_zenith(lat: float, lon: float, lon0: float, height: float, a: float, b: float) -> float:
    phi, lam, lam0 = math.radians(lat), math.radians(lon), math.radians(lon0)
    e2 = 1.0 - (b * b) / (a * a)
    n = a / math.sqrt(1.0 - e2 * math.sin(phi) ** 2)
    ground = (n * math.cos(phi) * math.cos(lam),
              n * math.cos(phi) * math.sin(lam),
              n * (1.0 - e2) * math.sin(phi))
    radius = a + height
    sat = (radius * math.cos(lam0), radius * math.sin(lam0), 0.0)
    vec = tuple(sat[i] - ground[i] for i in range(3))
    up = (math.cos(phi) * math.cos(lam), math.cos(phi) * math.sin(lam), math.sin(phi))
    cosine = sum(vec[i] * up[i] for i in range(3)) / math.sqrt(sum(v * v for v in vec))
    return math.degrees(math.acos(max(-1.0, min(1.0, cosine))))


def nearest_grid_pixel(xs, ys, tx: float, ty: float) -> tuple[int, int, float, bool]:
    ix = min(range(len(xs)), key=lambda index: abs(float(xs[index]) - tx))
    iy = min(range(len(ys)), key=lambda index: abs(float(ys[index]) - ty))
    distance = math.hypot(float(xs[ix]) - tx, float(ys[iy]) - ty)
    inside = min(float(value) for value in xs) <= tx <= max(float(value) for value in xs) \
        and min(float(value) for value in ys) <= ty <= max(float(value) for value in ys)
    return ix, iy, distance, inside


def station_pixels(sample: Path, stations: dict[str, Any]) -> dict[str, dict[str, Any]]:
    import netCDF4
    import numpy as np
    from pyproj import CRS, Transformer

    with netCDF4.Dataset(sample) as ds:
        proj = ds["goes_imager_projection"]
        h = float(proj.perspective_point_height)
        lon0 = float(proj.longitude_of_projection_origin)
        a = float(proj.semi_major_axis)
        b = float(proj.semi_minor_axis)
        crs = CRS.from_proj4(
            f"+proj=geos +h={h} +lon_0={lon0} +sweep={proj.sweep_angle_axis} "
            f"+a={a} +b={b} +units=m +no_defs"
        )
        transformer = Transformer.from_crs("EPSG:4326", crs, always_xy=True)
        xs = np.asarray(ds["x"][:], dtype=float) * h
        ys = np.asarray(ds["y"][:], dtype=float) * h
    out: dict[str, dict[str, Any]] = {}
    for station, item in stations.items():
        lat, lon = float(item["lat"]), float(item["lon"])
        tx, ty = transformer.transform(lon, lat)
        ix, iy, dist, inside = nearest_grid_pixel(xs, ys, tx, ty)
        out[station] = {
            "x_index": ix, "y_index": iy, "pixel_distance_m": dist,
            "inside_image_grid": inside,
            "satellite_zenith_deg": view_zenith(lat, lon, lon0, h, a, b),
        }
    return out


def lst_values(path: Path, pixels: dict[str, dict[str, Any]]) -> dict[str, dict[str, Any]]:
    import netCDF4

    with netCDF4.Dataset(path) as ds:
        var, dqf, pqi = ds["LST"], ds["DQF"], ds["PQI"]
        for item in (var, dqf, pqi):
            item.set_auto_maskandscale(False)
        scale, offset = float(var.scale_factor), float(var.add_offset)
        fill = int(var.getncattr("_FillValue"))
        low, high = [int(v) for v in var.getncattr("valid_range")]
        out = {}
        for station, pixel in pixels.items():
            if not pixel.get("inside_image_grid", True):
                out[station] = {
                    "valid": False, "raw": "", "kelvin": math.nan, "dqf": "", "pqi": "",
                }
                continue
            iy, ix = int(pixel["y_index"]), int(pixel["x_index"])
            raw, quality = int(var[iy, ix]), int(dqf[iy, ix])
            valid = raw != fill and low <= raw <= high and quality == 0
            out[station] = {
                "valid": valid, "raw": raw,
                "kelvin": raw * scale + offset if valid else math.nan,
                "dqf": quality, "pqi": int(pqi[iy, ix]),
            }
        return out


def locate_panel_root() -> Path:
    panel_rel = Path("data/processed/full_history_causal_training_panel_v1")
    for parent in (ROOT, *ROOT.parents):
        candidate = parent / panel_rel
        manifest = candidate / "PANEL_MANIFEST.json"
        if manifest.is_file() and digest(manifest) == PANEL_SHA:
            return candidate
    raise StudyError("frozen Stage-1 panel manifest not found on repository parent chain")


def extract_features(catalog_path: Path, store: Path, output: Path) -> None:
    catalog = json.loads(catalog_path.read_text(encoding="utf-8"))
    if catalog.get("experiment_id") != EXP:
        raise StudyError("catalog experiment mismatch")
    bconfig_path = ROOT / BCONFIG_REL
    station_path = ROOT / STATION_REL
    if digest(bconfig_path) != BCONFIG_SHA or digest(station_path) != STATION_SHA:
        raise StudyError("frozen model or station config changed")
    panel_root = locate_panel_root()
    all_stations = json.loads(station_path.read_text(encoding="utf-8"))["stations"]
    reference_rows = read_reference()
    target_stations = sorted({row["station"] for row in reference_rows})
    if not set(target_stations) <= set(all_stations):
        raise StudyError("reference station absent from frozen coordinate catalog")
    station_data = {name: all_stations[name] for name in target_stations}
    ledger_path = store / "download_ledger.json"
    if not ledger_path.is_file():
        raise StudyError("download ledger missing")
    ledger = json.loads(ledger_path.read_text(encoding="utf-8"))
    files: dict[str, dict[str, Any]] = {}
    for item in catalog["selected_objects"]:
        record = ledger.get("objects", {}).get(item["key"])
        path = object_path(store, item["key"])
        if not record or not path.is_file() or path.stat().st_size != item["size_bytes"] \
                or record.get("etag") != item["etag"] or digest(path) != record.get("sha256"):
            raise StudyError(f"download integrity failure: {item['key']}")
        files[item["key"]] = {**item, "path": path, "sha256": record["sha256"]}
    if not files:
        raise StudyError("no selected GOES objects")
    pixels = station_pixels(files[sorted(files)[0]]["path"], station_data)
    obs = load_observations(panel_root, sorted(station_data))
    pixel_values = {key: lst_values(item["path"], pixels) for key, item in files.items()}
    selection = {
        (row["station"], row["event_local_date"], row["decision_time_utc"]): row
        for row in catalog["selection_by_key"]
    }
    output_rows: list[dict[str, Any]] = []
    for key in sorted(selection):
        record = selection[key]
        objkey = record["object_key"]
        decision = utc(record["decision_time_utc"])
        pixel = pixels[key[0]]
        row: dict[str, Any] = {
            "station": key[0], "event_local_date": key[1], "decision_time_utc": key[2],
            "feature_valid": "0", "gradient_degF": "", "lst_degF": "", "air_temp_degF": "",
            "scan_end_utc": "", "s3_lastmodified_utc": "", "scan_age_minutes": "",
            "air_observation_time_utc": "", "air_assumed_available_at_utc": "",
            "air_availability_method": "", "air_causal_availability_certified": "",
            "dqf": "", "pqi": "", "lst_raw": "", "pixel_x_index": pixel["x_index"],
            "pixel_y_index": pixel["y_index"], "pixel_distance_m": pixel["pixel_distance_m"],
            "satellite_zenith_deg": pixel["satellite_zenith_deg"],
            "selected_object_key": objkey or "",
            "selected_object_sha256": files[objkey]["sha256"] if objkey else "",
            "missing_reason": "",
        }
        if objkey is None:
            row["missing_reason"] = "no_asof_scan_within_90_minutes"
            output_rows.append(row)
            continue
        item = files[objkey]
        end, modified = utc(item["scan_end_utc"]), utc(item["last_modified_utc"])
        age = (decision - end).total_seconds() / 60
        px = pixel_values[objkey][key[0]]
        row.update({
            "scan_end_utc": item["scan_end_utc"],
            "s3_lastmodified_utc": item["last_modified_utc"],
            "scan_age_minutes": age, "dqf": px["dqf"], "pqi": px["pqi"], "lst_raw": px["raw"],
        })
        if not pixel["inside_image_grid"]:
            row["missing_reason"] = "station_outside_conus_image_grid"
        elif end > decision or modified > decision or not 0 <= age <= MAX_AGE:
            row["missing_reason"] = "asof_or_age_check_failed"
        elif pixel["satellite_zenith_deg"] > 70:
            row["missing_reason"] = "satellite_zenith_over_70"
        elif not px["valid"]:
            row["missing_reason"] = "lst_invalid_or_dqf_nonzero"
        else:
            air = nearest_air(obs[key[0]], end, decision)
            if air is None:
                row["missing_reason"] = "no_asof_air_report_within_10_minutes"
            else:
                lst_f = px["kelvin"] * 9.0 / 5.0 - 459.67
                row.update({
                    "feature_valid": "1",
                    "lst_degF": lst_f, "air_temp_degF": air[2],
                    "gradient_degF": lst_f - air[2],
                    "air_observation_time_utc": iso(air[0]),
                    "air_assumed_available_at_utc": iso(air[1]),
                    "air_availability_method": air[3],
                    "air_causal_availability_certified": air[4],
                })
        output_rows.append(row)
    ref_keys = {rowkey(row) for row in reference_rows}
    if len(output_rows) != 42657 or {rowkey(row) for row in output_rows} != ref_keys:
        raise StudyError("feature output failed exact reference key parity")
    fields = list(output_rows[0])
    atomic_gzip_csv(output, fields, output_rows)
    manifest = {
        "schema_version": 1, "experiment_id": EXP,
        "status": "FEATURES_EXTRACTED_NO_CANDIDATE_SCORE",
        "catalog_sha256": digest(catalog_path),
        "download_ledger_sha256": digest(ledger_path),
        "panel_manifest_sha256": PANEL_SHA,
        "station_catalog_sha256": STATION_SHA,
        "feature_rows": len(output_rows),
        "valid_feature_rows": sum(r["feature_valid"] == "1" for r in output_rows),
        "feature_sha256": digest(output),
        "source_object_count": len(catalog["selected_objects"]),
        "source_objects_sha256": {k: files[k]["sha256"] for k in sorted(files)},
        "station_pixel_map": pixels,
        "availability_caveat": "Stage-1 ASOS archive time is assumed +15 minutes and uncertified",
    }
    atomic_json(output.with_name("feature_manifest.json"), manifest)


def load_features(path: Path) -> dict[tuple[str, str, str], dict[str, str]]:
    with gzip.open(path, "rt", encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        rows = {rowkey(row): row for row in reader}
    if not rows:
        raise StudyError("feature file is empty")
    return rows


def market_keys(path: Path, dates: set[str]) -> set[tuple[str, str, str]]:
    if digest(path) != MARKET_SHA:
        raise StudyError("frozen market artifact hash mismatch")
    out = set()
    with gzip.open(path, "rt", encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        if not {"station", "event_local_date", "decision_time_utc"} <= set(reader.fieldnames or []):
            raise StudyError("market data lacks key columns")
        for row in reader:
            if row["event_local_date"] in dates:
                out.add(rowkey(row))
    return out


def preflight(features_path: Path, market_path: Path, output: Path) -> dict[str, Any]:
    preds = read_reference()
    feats = load_features(features_path)
    predkeys = {rowkey(row) for row in preds}
    if len(feats) != len(preds) or set(feats) != predkeys:
        raise StudyError("feature key population differs from frozen reference")
    train = [r for r in preds if r["event_local_date"] < TRAIN_BEFORE]
    test = [r for r in preds if r["event_local_date"] >= TRAIN_BEFORE]
    dates = {r["event_local_date"] for r in test}
    mk = market_keys(market_path, dates)
    matched = mk & {rowkey(r) for r in test}
    split = {}
    for name, rows in (("train", train), ("test", test)):
        valid = [r for r in rows if feats[rowkey(r)]["feature_valid"] == "1"]
        station_dates = {(r["station"], r["event_local_date"]) for r in valid}
        per_station: dict[str, int] = defaultdict(int)
        for station, _day in station_dates:
            per_station[station] += 1
        split[name] = {
            "rows": len(rows), "dates": len({r["event_local_date"] for r in rows}),
            "valid_rows": len(valid), "coverage": len(valid) / len(rows),
            "valid_station_dates_by_station": dict(sorted(per_station.items())),
            "stations_with_at_least_20_valid_station_dates":
                sum(n >= MIN_STATION_DATES for n in per_station.values()),
        }
    manifest_path = features_path.with_name("feature_manifest.json")
    feature_manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    market_coverage = len(matched) / len(mk) if mk else 0.0
    checks = {
        "feature_hash": feature_manifest["feature_sha256"] == digest(features_path),
        "reference_count_and_unique_keys": len(preds) == 42657 and len(predkeys) == 42657,
        "frozen_split_counts": len(train) == 24084 and len(test) == 18573 and len(dates) == 59,
        "market_key_coverage": len(mk) == 12540 and len(matched) == 12276 and market_coverage >= 0.80,
        "train_feature_gate": split["train"]["coverage"] >= MIN_COVERAGE
            and split["train"]["stations_with_at_least_20_valid_station_dates"] >= MIN_STATIONS,
        "test_feature_gate": split["test"]["coverage"] >= MIN_COVERAGE
            and split["test"]["stations_with_at_least_20_valid_station_dates"] >= MIN_STATIONS,
    }
    unmatched: dict[str, int] = defaultdict(int)
    for key in mk - matched:
        unmatched[key[0]] += 1
    result = {
        "schema_version": 1, "experiment_id": EXP,
        "status": "PASS" if all(checks.values()) else "STOP",
        "checks": checks, "market_rows_on_heldout_dates": len(mk),
        "matched_market_keys": len(matched), "market_key_coverage": market_coverage,
        "unmatched_market_keys_by_station": dict(sorted(unmatched.items())),
        "splits": split,
        "market_scope": "key columns only; price, probability, and outcome columns not accessed",
        "feature_sha256": digest(features_path),
    }
    atomic_json(output, result)
    print(json.dumps(result, indent=2, sort_keys=True))
    if not all(checks.values()):
        raise StudyError("feature/coverage preflight failed")
    return result


def train_weights(rows: list[dict[str, str]], features: dict[tuple[str, str, str], dict[str, str]]) -> tuple[float, float, float, int, int]:
    valid = [r for r in rows if features[rowkey(r)]["feature_valid"] == "1"]
    by_sd: dict[tuple[str, str], list[dict[str, str]]] = defaultdict(list)
    days: dict[str, set[str]] = defaultdict(set)
    for row in valid:
        by_sd[(row["station"], row["event_local_date"])].append(row)
        days[row["station"]].add(row["event_local_date"])
    stations = sorted(days)
    if len(stations) < MIN_STATIONS:
        raise StudyError("too few training stations with valid features")
    weights = {}
    for (station, _day), group in by_sd.items():
        weight = 1.0 / len(stations) / len(days[station]) / len(group)
        for row in group:
            weights[rowkey(row)] = weight
    gradients = {rowkey(r): float(features[rowkey(r)]["gradient_degF"]) for r in valid}
    mu = sum(weights[k] * gradients[k] for k in weights)
    var = sum(weights[k] * (gradients[k] - mu) ** 2 for k in weights)
    sd = math.sqrt(var)
    if not math.isfinite(sd) or sd <= 0:
        raise StudyError("training gradient standard deviation is invalid")
    z = {k: (gradients[k] - mu) / sd for k in weights}
    residual = {rowkey(r): float(r["label_max_temp_f"]) - float(r["candidate_location_f"]) for r in valid}
    beta = sum(weights[k] * z[k] * residual[k] for k in weights) / (
        sum(weights[k] * z[k] ** 2 for k in weights) + 1.0
    )
    return mu, sd, beta, len(valid), len(by_sd)


def fit_predict(features_path: Path, preflight_path: Path, output_dir: Path) -> dict[str, Any]:
    gate = json.loads(preflight_path.read_text(encoding="utf-8"))
    if gate.get("status") != "PASS":
        raise StudyError("fit requires PASS preflight")
    if digest(ROOT / PRED_REL) != PRED_SHA:
        raise StudyError("frozen C1+B prediction hash changed since preflight")
    if gate.get("feature_sha256") != digest(features_path):
        raise StudyError("preflight does not bind current feature bytes")
    lock_path = ROOT / "reports/research/goes_lst_skin_air_gradient_v1/LOCK.json"
    lock = json.loads(lock_path.read_text(encoding="utf-8"))
    builder_sha = digest(Path(__file__))
    evaluator_sha = digest(ROOT / "scripts/research/evaluate_goes_lst_skin_air_gradient_v1.py")
    if lock.get("candidate_code_sha256") != builder_sha or lock.get("evaluation_code_sha256") != evaluator_sha:
        raise StudyError("candidate/evaluation code does not match frozen lock")
    features = load_features(features_path)
    # Select baseline columns for every row; index the label column only on train dates.
    with gzip.open(ROOT / PRED_REL, "rt", encoding="utf-8", newline="") as f:
        training, testing = partition_fit_rows(csv.reader(f))
    if len(training) != 24084 or len(testing) != 18573:
        raise StudyError("fixed training/test counts changed")
    if set(features) != {rowkey(r) for r in training + testing}:
        raise StudyError("fit source key parity failed")
    mu, sd, beta, valid_train, station_dates = train_weights(training, features)
    output_rows = []
    for row in sorted(testing, key=rowkey):
        feat = features[rowkey(row)]
        valid = feat["feature_valid"] == "1"
        loc, scale = float(row["candidate_location_f"]), float(row["candidate_scale_f"])
        correction = beta * (float(feat["gradient_degF"]) - mu) / sd if valid else 0.0
        correction = max(-3.0, min(3.0, correction))
        candidate_loc = loc + correction
        survival = [
            1.0 / (1.0 + math.exp(max(-40.0, min(40.0, (k - candidate_loc) / scale))))
            for k in range(40, 111)
        ]
        output_rows.append({
            "station": row["station"], "event_local_date": row["event_local_date"],
            "decision_time_utc": row["decision_time_utc"],
            "reference_location_f": loc, "reference_scale_f": scale,
            "feature_valid": int(valid), "gradient_degF": feat["gradient_degF"],
            "correction_degF": correction, "candidate_location_f": candidate_loc,
            "candidate_scale_f": scale,
            "survival_40_to_110_json": json.dumps(survival, separators=(",", ":")),
        })
    if any(any(word in field.lower() for word in ("label", "market", "settlement", "outcome"))
           for field in output_rows[0]):
        raise StudyError("candidate file exposes a forbidden outcome field")
    output_dir.mkdir(parents=True, exist_ok=True)
    pred_path = output_dir / "candidate_predictions.csv.gz"
    atomic_gzip_csv(pred_path, list(output_rows[0]), output_rows)
    manifest = {
        "schema_version": 1, "experiment_id": EXP,
        "status": "CANDIDATE_PREDICTIONS_NO_HELDOUT_SCORE",
        "training_before": TRAIN_BEFORE, "test_start": "2026-05-01", "test_end": "2026-06-29",
        "training_rows": len(training), "training_valid_feature_rows": valid_train,
        "training_valid_station_dates": station_dates, "test_rows": len(testing),
        "candidate_rows": len(output_rows), "weighted_gradient_mean_degF": mu,
        "weighted_gradient_sd_degF": sd, "ridge_penalty_standardized": 1.0,
        "fitted_beta_degF_per_sd": beta, "correction_cap_degF": 3.0,
        "reference_predictions_sha256": PRED_SHA, "feature_sha256": digest(features_path),
        "preflight_sha256": digest(preflight_path), "candidate_predictions_sha256": digest(pred_path),
        "candidate_predictions_path": str(pred_path), "candidate_code_sha256": digest(Path(__file__)),
        "evaluation_code_sha256": digest(ROOT / "scripts/research/evaluate_goes_lst_skin_air_gradient_v1.py"),
        "registration_sha256": digest(ROOT / "experiments/registry/goes_lst_skin_air_gradient_v1.json"),
        "protocol_sha256": digest(ROOT / "reports/research/goes_lst_skin_air_gradient_v1/PREDECLARATION.md"),
        "lock_sha256": digest(ROOT / "reports/research/goes_lst_skin_air_gradient_v1/LOCK.json"),
        "source_register_sha256": digest(ROOT / "reports/research/goes_lst_skin_air_gradient_v1/SOURCE_REGISTER.md"),
        "heldout_labels_or_market_values_read": False,
    }
    atomic_json(output_dir / "fit_manifest.json", manifest)
    print(json.dumps(manifest, indent=2, sort_keys=True))
    return manifest


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("plan")
    p.add_argument("--output", type=Path)
    c = sub.add_parser("catalog")
    c.add_argument("--plan", type=Path)
    c.add_argument("--output", type=Path)
    d = sub.add_parser("download")
    d.add_argument("--catalog", type=Path)
    d.add_argument("--store", type=Path)
    x = sub.add_parser("extract")
    x.add_argument("--catalog", type=Path)
    x.add_argument("--store", type=Path)
    x.add_argument("--output", type=Path)
    q = sub.add_parser("preflight")
    q.add_argument("--features", type=Path)
    q.add_argument("--market", type=Path)
    q.add_argument("--output", type=Path)
    f = sub.add_parser("fit-predict")
    f.add_argument("--features", type=Path)
    f.add_argument("--preflight", type=Path)
    f.add_argument("--output-dir", type=Path)
    args = parser.parse_args()
    data = data_root()
    try:
        if args.command == "plan":
            path = args.output or data / "decision_plan.json"
            make_plan(path)
            print(json.dumps({"plan": str(path), "keys": 42657}, indent=2))
        elif args.command == "catalog":
            catalog = make_catalog(args.plan or data / "decision_plan.json",
                                   args.output or data / "source_catalog.json")
            print(json.dumps({k: catalog[k] for k in (
                "listed_object_count", "selected_object_count", "selected_total_bytes", "status"
            )}, indent=2))
        elif args.command == "download":
            result = download_catalog(args.catalog or data / "source_catalog.json",
                                      args.store or data / "raw")
            print(json.dumps(result, indent=2))
        elif args.command == "extract":
            out = args.output or data / "features.csv.gz"
            extract_features(args.catalog or data / "source_catalog.json",
                             args.store or data / "raw", out)
            print(json.dumps({"features": str(out), "sha256": digest(out)}, indent=2))
        elif args.command == "preflight":
            feature_path = args.features or data / "features.csv.gz"
            market_path = args.market or (
                ROOT.parent.parent / ".weather-vs-kalshi-root-cause-audit-v1"
                / "reports/research/weather_vs_kalshi_root_cause_audit_v1/decomposition_rows.csv.gz"
            )
            out = args.output or ROOT / "reports/research" / EXP / "PREFLIGHT.json"
            preflight(feature_path, market_path, out)
        else:
            fit_predict(args.features or data / "features.csv.gz",
                        args.preflight or ROOT / "reports/research" / EXP / "PREFLIGHT.json",
                        args.output_dir or ROOT / "reports/research" / EXP / "scored")
        return 0
    except (StudyError, OSError, ValueError, KeyError) as exc:
        parser.exit(2, f"GOES study stopped: {exc}\n")


if __name__ == "__main__":
    raise SystemExit(main())
