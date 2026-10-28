"""Coverage-only GOES-19 ABI LST-C feasibility screen.

This runner is deliberately isolated from every candidate fit/score path. It
reads frozen decision keys and Stage-1 observations, catalogs public NOAA
objects, and reports source coverage with explicit as-of assumptions.
"""
from __future__ import annotations

import argparse
import bisect
import csv
import datetime as dt
import gzip
import hashlib
import io
import json
import math
import os
import random
import re
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from collections import defaultdict
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
EXP = "goes19_east_lstc_coverage_v1"
PRED_REL = Path("reports/research/full_history_feature_mechanisms_v1/scored/B/predictions.csv.gz")
PRED_SHA = "1f1cb3b930ff6312bb1ac38926b5b65fd0b7c9def9a52e6d0e9b3c1c7cc7660c"
PANEL_SHA = "3c9f3d456b4a90efaae1867c2446cd7310f7b8d53c162cdf5c799095885b3325"
STATION_REL = Path("configs/geographic_rich_native_transfer_v1.json")
STATION_SHA = "3eb7638563f288fc6f593ba727b7400cb0e70abc8916ee0c58fe96154758073c"
TRAIN_BEFORE = "2026-05-01"
MAX_AGE_MINUTES = 90.0
AIR_TOL_MINUTES = 10.0
MAX_FILES = 5000
MAX_BYTES = 8_000_000_000
MIN_COVERAGE = 0.25
MIN_STATION_DATES = 20
MIN_STATIONS = 6
S3 = "https://noaa-goes19.s3.amazonaws.com"
USER_AGENT = "Researcher-3-GOES19-coverage-screen/1.0"


class StudyError(RuntimeError):
    pass


def digest(path: Path) -> str:
    hasher = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            hasher.update(block)
    return hasher.hexdigest()


def atomic_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=path.name + ".", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as stream:
            json.dump(value, stream, ensure_ascii=False, sort_keys=True, indent=2)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def atomic_csv(path: Path, fields: list[str], rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=path.name + ".", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=fields, extrasaction="raise")
            writer.writeheader()
            writer.writerows(rows)
            stream.flush()
            os.fsync(stream.fileno())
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
    return value.astimezone(dt.timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def rowkey(row: dict[str, str]) -> tuple[str, str, str]:
    return row["station"], row["event_local_date"], row["decision_time_utc"]


def reference_rows() -> list[dict[str, str]]:
    path = ROOT / PRED_REL
    if not path.is_file() or digest(path) != PRED_SHA:
        raise StudyError("frozen C1+B prediction artifact missing or hash mismatch")
    required = ["station", "event_local_date", "decision_time_utc"]
    with gzip.open(path, "rt", encoding="utf-8", newline="") as stream:
        reader = csv.reader(stream)
        header = next(reader, None)
        if header is None or not set(required) <= set(header):
            raise StudyError("frozen predictions lack required key fields")
        positions = {name: header.index(name) for name in required}
        rows = [{name: values[positions[name]] for name in required} for values in reader]
    if len(rows) != 42657 or len({rowkey(row) for row in rows}) != 42657:
        raise StudyError("frozen C1+B key population is not 42,657 unique keys")
    if any(not ("2026-02-03" <= row["event_local_date"] <= "2026-06-29") for row in rows):
        raise StudyError("frozen C1+B date range changed")
    return rows


def data_root() -> Path:
    return ROOT / "data" / "local" / EXP


def make_plan(path: Path) -> dict[str, Any]:
    rows = reference_rows()
    decisions = [{name: row[name] for name in ("station", "event_local_date", "decision_time_utc")} for row in rows]
    decisions.sort(key=rowkey)
    plan = {
        "schema_version": 1,
        "experiment_id": EXP,
        "reference_predictions_sha256": PRED_SHA,
        "decision_count": len(decisions),
        "unique_keys": len({rowkey(row) for row in decisions}),
        "training_event_date_before": TRAIN_BEFORE,
        "decision_keys": decisions,
        "status": "KEY_PLAN_ONLY_NO_SOURCE_VALUES",
    }
    atomic_json(path, plan)
    return plan


def parse_scan_end(key: str) -> dt.datetime:
    match = re.search(r"_e(\d{14})_c\d+\.nc$", key)
    if not match:
        raise StudyError(f"cannot parse GOES scan end: {key}")
    value = match.group(1)
    parsed = dt.datetime.strptime(value[:11], "%Y%j%H%M").replace(
        second=int(value[11:13]), tzinfo=dt.timezone.utc
    )
    return parsed + dt.timedelta(milliseconds=int(value[13]) * 100)


def _xml_child(element: ET.Element, name: str, default: str = "") -> str:
    for child in element:
        if child.tag.rsplit("}", 1)[-1] == name:
            return child.text or default
    return default


def request_bytes(url: str, attempts: int = 5) -> bytes:
    last: Exception | None = None
    for attempt in range(attempts):
        try:
            request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
            with urllib.request.urlopen(request, timeout=60) as response:
                return response.read()
        except urllib.error.HTTPError as exc:
            last = exc
            if exc.code not in {408, 429, 500, 502, 503, 504}:
                break
        except Exception as exc:  # network errors are retryable
            last = exc
        if attempt + 1 < attempts:
            time.sleep(min(2 ** attempt + random.random(), 30))
    raise StudyError(f"NOAA request failed after retries: {last}")


def list_day(day: dt.date) -> list[dict[str, Any]]:
    prefix = f"ABI-L2-LSTC/{day.year}/{day.strftime('%j')}/"
    params = {"list-type": "2", "prefix": prefix, "max-keys": "1000"}
    result: list[dict[str, Any]] = []
    while True:
        root = ET.fromstring(request_bytes(S3 + "/?" + urllib.parse.urlencode(params)))
        for node in root.iter():
            if node.tag.rsplit("}", 1)[-1] != "Contents":
                continue
            key = _xml_child(node, "Key")
            if not key.endswith(".nc") or "ABI-L2-LSTC-M6_G19_" not in key:
                continue
            result.append({
                "key": key,
                "last_modified_utc": iso(utc(_xml_child(node, "LastModified"))),
                "scan_end_utc": iso(parse_scan_end(key)),
                "size_bytes": int(_xml_child(node, "Size")),
                "etag": _xml_child(node, "ETag").strip('"'),
            })
        if _xml_child(root, "IsTruncated", "false").lower() != "true":
            break
        token = _xml_child(root, "NextContinuationToken")
        if not token:
            raise StudyError("truncated NOAA listing omitted its continuation token")
        params["continuation-token"] = token
    return result


def choose_asof_scan(decision: dt.datetime, candidates: list[dict[str, Any]]) -> dict[str, Any] | None:
    eligible = []
    for item in candidates:
        end, modified = utc(item["scan_end_utc"]), utc(item["last_modified_utc"])
        age = (decision - end).total_seconds() / 60
        if end <= decision and modified <= decision and 0 <= age <= MAX_AGE_MINUTES:
            eligible.append((end, modified, item["key"], item))
    return max(eligible, default=(None, None, None, None), key=lambda entry: entry[:3])[3]


def make_catalog(plan_path: Path, output: Path) -> dict[str, Any]:
    plan = json.loads(plan_path.read_text(encoding="utf-8"))
    if plan.get("experiment_id") != EXP or plan.get("reference_predictions_sha256") != PRED_SHA:
        raise StudyError("decision plan identity mismatch")
    needed_days: set[dt.date] = set()
    for row in plan["decision_keys"]:
        decision = utc(row["decision_time_utc"])
        needed_days.update((decision.date(), (decision - dt.timedelta(days=1)).date()))
    progress_path = output.with_name("listing_progress.json")
    plan_sha = digest(plan_path)
    if progress_path.is_file():
        progress = json.loads(progress_path.read_text(encoding="utf-8"))
        if progress.get("experiment_id") != EXP or progress.get("plan_sha256") != plan_sha:
            raise StudyError("listing resume identity changed")
    else:
        progress = {"schema_version": 1, "experiment_id": EXP, "plan_sha256": plan_sha, "days": {}}
    for day in sorted(needed_days):
        key = day.isoformat()
        if key not in progress["days"]:
            progress["days"][key] = {"listed_at_utc": iso(dt.datetime.now(dt.timezone.utc)), "objects": list_day(day)}
            atomic_json(progress_path, progress)
        time.sleep(0.1)
    listed = [item for day in sorted(progress["days"]) for item in progress["days"][day]["objects"]]
    by_day: dict[dt.date, list[dict[str, Any]]] = defaultdict(list)
    for item in listed:
        by_day[utc(item["scan_end_utc"]).date()].append(item)
    selection = []
    unique: dict[str, dict[str, Any]] = {}
    for row in plan["decision_keys"]:
        decision = utc(row["decision_time_utc"])
        candidates: list[dict[str, Any]] = []
        for day in (decision.date(), (decision - dt.timedelta(days=1)).date()):
            candidates.extend(by_day.get(day, []))
        chosen = choose_asof_scan(decision, candidates)
        if chosen is not None:
            unique[chosen["key"]] = chosen
        selection.append({
            "station": row["station"],
            "event_local_date": row["event_local_date"],
            "decision_time_utc": row["decision_time_utc"],
            "object_key": chosen["key"] if chosen else None,
        })
    selected_bytes = sum(int(item["size_bytes"]) for item in unique.values())
    catalog = {
        "schema_version": 1,
        "experiment_id": EXP,
        "reference_predictions_sha256": PRED_SHA,
        "catalog_asof_utc": iso(dt.datetime.now(dt.timezone.utc)),
        "listing_days": len(progress["days"]),
        "listed_object_count": len(listed),
        "selected_object_count": len(unique),
        "selected_total_bytes": selected_bytes,
        "download_cap_bytes": MAX_BYTES,
        "download_cap_files": MAX_FILES,
        "selected_objects": [unique[key] for key in sorted(unique)],
        "selection_by_key": selection,
        "status": "CATALOGED_NO_DOWNLOAD",
        "timing_caveat": "Current S3 LastModified is not a historical receipt-time ledger.",
    }
    atomic_json(output, catalog)
    return catalog


def object_path(store: Path, key: str) -> Path:
    path = (store / Path(*key.split("/"))).resolve()
    path.relative_to(store.resolve())
    return path


def append_event(ledger_path: Path, event: dict[str, Any]) -> None:
    ledger_path.parent.mkdir(parents=True, exist_ok=True)
    line = json.dumps(event, sort_keys=True, separators=(",", ":")) + "\n"
    with ledger_path.open("a", encoding="utf-8", newline="\n") as stream:
        stream.write(line)
        stream.flush()
        os.fsync(stream.fileno())


def latest_verified(ledger_path: Path) -> dict[str, dict[str, Any]]:
    verified: dict[str, dict[str, Any]] = {}
    if not ledger_path.is_file():
        return verified
    with ledger_path.open("r", encoding="utf-8") as stream:
        for line in stream:
            if not line.strip():
                continue
            event = json.loads(line)
            if event.get("state") == "verified":
                verified[event["key"]] = event
            elif event.get("state") in {"integrity_failed_local", "terminal_error"}:
                verified.pop(event.get("key", ""), None)
    return verified


def file_lock(path: Path):
    """Return a context manager that holds an OS lock for this collector."""
    class Lock:
        def __enter__(self):
            self.stream = path.open("a+b")
            self.stream.seek(0)
            if os.name == "nt":
                import msvcrt
                if self.stream.read(1) == b"":
                    self.stream.write(b"0")
                    self.stream.flush()
                self.stream.seek(0)
                try:
                    msvcrt.locking(self.stream.fileno(), msvcrt.LK_NBLCK, 1)
                except OSError as exc:
                    self.stream.close()
                    raise StudyError("collector lock is already held") from exc
            else:
                import fcntl
                try:
                    fcntl.flock(self.stream.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                except OSError as exc:
                    self.stream.close()
                    raise StudyError("collector lock is already held") from exc
            return self
        def __exit__(self, *_args):
            if os.name == "nt":
                import msvcrt
                self.stream.seek(0)
                msvcrt.locking(self.stream.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                import fcntl
                fcntl.flock(self.stream.fileno(), fcntl.LOCK_UN)
            self.stream.close()
    return Lock()


def _valid_local(item: dict[str, Any], store: Path, verified: dict[str, dict[str, Any]], ledger_path: Path) -> Path | None:
    path = object_path(store, item["key"])
    record = verified.get(item["key"])
    if not record or not path.is_file():
        return None
    if path.stat().st_size != int(item["size_bytes"]) or digest(path) != record.get("sha256"):
        append_event(ledger_path, {"time_utc": iso(dt.datetime.now(dt.timezone.utc)), "key": item["key"], "state": "integrity_failed_local"})
        return None
    return path


def download_one(item: dict[str, Any], store: Path, ledger_path: Path, opener=None,
                 verified: dict[str, dict[str, Any]] | None = None) -> Path:
    store.mkdir(parents=True, exist_ok=True)
    verified = verified if verified is not None else latest_verified(ledger_path)
    existing = _valid_local(item, store, verified, ledger_path)
    if existing:
        return existing
    verified.pop(item["key"], None)
    opener = opener or urllib.request.urlopen
    target = object_path(store, item["key"])
    target.parent.mkdir(parents=True, exist_ok=True)
    expected_size, expected_etag = int(item["size_bytes"]), str(item["etag"]).strip('"')
    if expected_size <= 0 or expected_size > MAX_BYTES:
        raise StudyError(f"invalid object size for {item['key']}")
    url = S3 + "/" + urllib.parse.quote(item["key"], safe="/")
    last: Exception | None = None
    for attempt in range(5):
        tmp = target.with_name(target.name + f".{os.getpid()}.part")
        append_event(ledger_path, {"time_utc": iso(dt.datetime.now(dt.timezone.utc)), "key": item["key"], "state": "started", "attempt": attempt + 1})
        try:
            request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "If-Match": f'"{expected_etag}"'})
            with opener(request, timeout=120) as response, tmp.open("wb") as stream:
                response_etag = response.headers.get("ETag", "").strip('"')
                if response_etag and response_etag != expected_etag:
                    raise StudyError(f"NOAA ETag changed for {item['key']}")
                content_length = response.headers.get("Content-Length")
                if content_length and int(content_length) != expected_size:
                    raise StudyError(f"NOAA Content-Length changed for {item['key']}")
                hasher = hashlib.sha256()
                size = 0
                while True:
                    block = response.read(1024 * 1024)
                    if not block:
                        break
                    size += len(block)
                    if size > expected_size or size > MAX_BYTES:
                        raise StudyError(f"download exceeded declared size for {item['key']}")
                    stream.write(block)
                    hasher.update(block)
                stream.flush()
                os.fsync(stream.fileno())
            if size != expected_size:
                raise StudyError(f"download size mismatch for {item['key']}: {size} != {expected_size}")
            sha = hasher.hexdigest()
            os.replace(tmp, target)
            event = {
                "time_utc": iso(dt.datetime.now(dt.timezone.utc)), "key": item["key"],
                "state": "verified", "size_bytes": size, "etag": expected_etag, "sha256": sha,
            }
            append_event(ledger_path, event)
            verified[item["key"]] = event
            return target
        except urllib.error.HTTPError as exc:
            last = exc
            retryable = exc.code in {408, 429, 500, 502, 503, 504}
        except StudyError:
            last = StudyError("integrity or identity validation failed")
            retryable = False
        except Exception as exc:
            last, retryable = exc, True
        finally:
            if tmp.exists():
                tmp.unlink()
        append_event(ledger_path, {
            "time_utc": iso(dt.datetime.now(dt.timezone.utc)), "key": item["key"],
            "state": "retryable_error" if retryable else "terminal_error",
            "attempt": attempt + 1, "error_type": type(last).__name__ if last else "unknown",
        })
        if not retryable:
            raise StudyError(f"terminal download failure for {item['key']}: {last}") from last
        if attempt < 4:
            time.sleep(min(2 ** attempt + random.random(), 30))
    raise StudyError(f"download failed after retries for {item['key']}: {last}")


def collect(catalog_path: Path, store: Path, limit: int | None = None) -> dict[str, Any]:
    catalog = json.loads(catalog_path.read_text(encoding="utf-8"))
    if catalog.get("experiment_id") != EXP or catalog.get("reference_predictions_sha256") != PRED_SHA:
        raise StudyError("catalog identity mismatch")
    objects = catalog["selected_objects"]
    total_bytes = sum(int(item["size_bytes"]) for item in objects)
    if len(objects) != int(catalog["selected_object_count"]) or total_bytes != int(catalog["selected_total_bytes"]):
        raise StudyError("catalog object count or byte total mismatch")
    if len(objects) > MAX_FILES or total_bytes > MAX_BYTES:
        raise StudyError(f"download cap exceeded: files={len(objects)} bytes={total_bytes}")
    ledger_path = store / "download_ledger.jsonl"
    with file_lock(store / "collector.lock"):
        verified = latest_verified(ledger_path)
        for index, item in enumerate(objects):
            if limit is not None and index >= limit:
                break
            cached_path = _valid_local(item, store, verified, ledger_path)
            if cached_path is None:
                verified.pop(item["key"], None)
                download_one(item, store, ledger_path, verified=verified)
                time.sleep(1.0)
    verified = latest_verified(ledger_path)
    completed = sum(_valid_local(item, store, verified, ledger_path) is not None for item in objects)
    result = {
        "schema_version": 1,
        "experiment_id": EXP,
        "catalog_sha256": digest(catalog_path),
        "selected_object_count": len(objects),
        "verified_object_count": completed,
        "selected_total_bytes": total_bytes,
        "status": "COLLECTION_COMPLETE" if completed == len(objects) else "COLLECTION_PARTIAL_RESUMABLE",
        "ledger_sha256": digest(ledger_path) if ledger_path.is_file() else None,
        "availability_caveat": "ETag and current LastModified do not establish historical receipt time.",
    }
    atomic_json(store / "download_manifest.json", result)
    return result


def locate_panel_root() -> Path:
    rel = Path("data/processed/full_history_causal_training_panel_v1")
    for parent in (ROOT, *ROOT.parents):
        candidate = parent / rel
        manifest = candidate / "PANEL_MANIFEST.json"
        if manifest.is_file() and digest(manifest) == PANEL_SHA:
            return candidate
    raise StudyError("frozen Stage-1 panel manifest not found or hash mismatch")


def load_observations(panel_root: Path, stations: list[str]) -> dict[str, tuple[list[dt.datetime], list[tuple[Any, ...]]]]:
    found = {}
    for station in stations:
        path = panel_root / "prepared" / station / "observation_records.csv.gz"
        if not path.is_file():
            raise StudyError(f"missing frozen Stage-1 observation archive: {station}")
        records = []
        with gzip.open(path, "rt", encoding="utf-8", newline="") as stream:
            for row in csv.DictReader(stream):
                if row.get("variable") != "temperature_2m":
                    continue
                observed_text = row.get("observation_time_utc", "")
                if not ("2026-02-01" <= observed_text[:10] <= "2026-07-01"):
                    continue
                if row.get("unit") != "degF" or row.get("availability_method") != "historical_archive_assumed_delay" \
                        or row.get("causal_availability_certified", "").lower() != "false":
                    raise StudyError(f"Stage-1 availability or unit contract changed for {station}")
                observed = utc(observed_text)
                available = utc(row["assumed_available_at_utc"])
                if available - observed != dt.timedelta(minutes=15):
                    raise StudyError(f"Stage-1 assumed availability delay changed for {station}")
                records.append((observed, available, float(row["value"]), row["availability_method"], row["causal_availability_certified"]))
        records.sort(key=lambda value: value[0])
        found[station] = ([record[0] for record in records], records)
    return found


def nearest_air(index: tuple[list[dt.datetime], list[tuple[Any, ...]]], scan_end: dt.datetime,
                decision: dt.datetime) -> tuple[Any, ...] | None:
    times, records = index
    lo = bisect.bisect_left(times, scan_end - dt.timedelta(minutes=AIR_TOL_MINUTES))
    hi = bisect.bisect_right(times, scan_end + dt.timedelta(minutes=AIR_TOL_MINUTES))
    eligible = [record for record in records[lo:hi] if record[0] <= decision and record[1] <= decision]
    return min(eligible, key=lambda row: (abs((row[0] - scan_end).total_seconds()), row[0])) if eligible else None


def view_zenith(lat: float, lon: float, lon0: float, height: float, a: float, b: float) -> float:
    phi, lam, lam0 = map(math.radians, (lat, lon, lon0))
    e2 = 1.0 - (b * b) / (a * a)
    n = a / math.sqrt(1.0 - e2 * math.sin(phi) ** 2)
    ground = (n * math.cos(phi) * math.cos(lam), n * math.cos(phi) * math.sin(lam), n * (1.0 - e2) * math.sin(phi))
    sat = ((a + height) * math.cos(lam0), (a + height) * math.sin(lam0), 0.0)
    vec = tuple(sat[i] - ground[i] for i in range(3))
    up = (math.cos(phi) * math.cos(lam), math.cos(phi) * math.sin(lam), math.sin(phi))
    cosine = sum(vec[i] * up[i] for i in range(3)) / math.sqrt(sum(value * value for value in vec))
    return math.degrees(math.acos(max(-1.0, min(1.0, cosine))))


def grid_info(path: Path, stations: dict[str, Any]):
    import netCDF4
    import numpy as np
    import pyproj
    from pyproj import CRS, Transformer

    with netCDF4.Dataset(path) as ds:
        key_platform = str(getattr(ds, "platform_ID", ""))
        if "G19" not in key_platform.upper() and "GOES-19" not in key_platform.upper():
            raise StudyError(f"NetCDF platform identity is not GOES-19: {key_platform!r}")
        projection = ds["goes_imager_projection"]
        height = float(projection.perspective_point_height)
        lon0 = float(projection.longitude_of_projection_origin)
        a, b = float(projection.semi_major_axis), float(projection.semi_minor_axis)
        crs = CRS.from_proj4(
            f"+proj=geos +h={height} +lon_0={lon0} +sweep={projection.sweep_angle_axis} "
            f"+a={a} +b={b} +units=m +no_defs"
        )
        transformer = Transformer.from_crs("EPSG:4326", crs, always_xy=True)
        xs, ys = np.asarray(ds["x"][:], dtype=float) * height, np.asarray(ds["y"][:], dtype=float) * height
        signature = hashlib.sha256(xs.tobytes() + ys.tobytes()).hexdigest()
        grid = {"shape": [len(ys), len(xs)], "x_y_sha256": signature, "projection_longitude_deg": lon0,
                "perspective_height_m": height, "semi_major_axis_m": a, "semi_minor_axis_m": b,
                "platform_ID": key_platform, "product_name": str(getattr(ds, "dataset_name", "")),
                "time_coverage_start": str(getattr(ds, "time_coverage_start", "")),
                "time_coverage_end": str(getattr(ds, "time_coverage_end", "")),
                "parser_versions": {"netCDF4": netCDF4.__version__, "numpy": np.__version__, "pyproj": pyproj.__version__}}
    pixels = {}
    for station, item in stations.items():
        lat, lon = float(item["lat"]), float(item["lon"])
        tx, ty = transformer.transform(lon, lat)
        ix = int(np.argmin(np.abs(xs - tx)))
        iy = int(np.argmin(np.abs(ys - ty)))
        inside = float(xs.min()) <= tx <= float(xs.max()) and float(ys.min()) <= ty <= float(ys.max())
        pixels[station] = {
            "x_index": ix, "y_index": iy, "pixel_distance_m": math.hypot(float(xs[ix] - tx), float(ys[iy] - ty)),
            "inside_image_grid": inside,
            "satellite_zenith_deg": view_zenith(lat, lon, lon0, height, a, b),
        }
    return pixels, grid


def lst_values(path: Path, pixels: dict[str, dict[str, Any]], grid_signature: str) -> tuple[dict[str, dict[str, Any]], dict[str, Any]]:
    import netCDF4
    import numpy as np

    with netCDF4.Dataset(path) as ds:
        platform = str(getattr(ds, "platform_ID", ""))
        if "G19" not in platform.upper() and "GOES-19" not in platform.upper():
            raise StudyError(f"GOES-19 platform identity changed: {platform!r}")
        projection = ds["goes_imager_projection"]
        h = float(projection.perspective_point_height)
        xs, ys = np.asarray(ds["x"][:], dtype=float) * h, np.asarray(ds["y"][:], dtype=float) * h
        actual_signature = hashlib.sha256(xs.tobytes() + ys.tobytes()).hexdigest()
        if actual_signature != grid_signature:
            raise StudyError("GOES-19 object grid differs from the frozen sample grid")
        var, dqf, pqi = ds["LST"], ds["DQF"], ds["PQI"]
        for variable in (var, dqf, pqi):
            variable.set_auto_maskandscale(False)
        scale, offset = float(var.scale_factor), float(var.add_offset)
        fill = int(var.getncattr("_FillValue"))
        low, high = [int(value) for value in var.getncattr("valid_range")]
        def serializable(value):
            if isinstance(value, np.ndarray):
                return [serializable(item) for item in value.tolist()]
            if isinstance(value, np.generic):
                return value.item()
            if isinstance(value, bytes):
                return value.decode("utf-8", errors="replace")
            if isinstance(value, (tuple, list)):
                return [serializable(item) for item in value]
            return value
        variables = {}
        for name, variable in (("LST", var), ("DQF", dqf), ("PQI", pqi)):
            variables[name] = {attr: serializable(variable.getncattr(attr)) for attr in variable.ncattrs()}
        metadata = {
            "platform_ID": str(getattr(ds, "platform_ID", "")),
            "dataset_name": str(getattr(ds, "dataset_name", "")),
            "scene_id": str(getattr(ds, "scene_id", "")),
            "time_coverage_start": str(getattr(ds, "time_coverage_start", "")),
            "time_coverage_end": str(getattr(ds, "time_coverage_end", "")),
            "grid_x_y_sha256": actual_signature,
            "variables": variables,
        }
        result = {}
        for station, pixel in pixels.items():
            if not pixel["inside_image_grid"]:
                result[station] = {"valid": False, "raw": "", "kelvin": math.nan, "dqf": "", "pqi": ""}
                continue
            iy, ix = int(pixel["y_index"]), int(pixel["x_index"])
            raw, quality, pqi_value = int(var[iy, ix]), int(dqf[iy, ix]), int(pqi[iy, ix])
            valid = raw != fill and low <= raw <= high and quality == 0
            result[station] = {"valid": valid, "raw": raw, "kelvin": raw * scale + offset if valid else math.nan,
                               "dqf": quality, "pqi": pqi_value, "valid_range": [low, high],
                               "fill_value": fill, "scale_factor": scale, "add_offset": offset}
        return result, metadata


def extract_coverage(catalog_path: Path, store: Path, output: Path) -> dict[str, Any]:
    catalog = json.loads(catalog_path.read_text(encoding="utf-8"))
    if catalog.get("experiment_id") != EXP:
        raise StudyError("catalog experiment mismatch")
    station_path = ROOT / STATION_REL
    if digest(station_path) != STATION_SHA:
        raise StudyError("frozen station coordinate catalog hash mismatch")
    panel_root = locate_panel_root()
    references = reference_rows()
    stations_all = json.loads(station_path.read_text(encoding="utf-8"))["stations"]
    target_stations = sorted({row["station"] for row in references})
    station_data = {station: stations_all[station] for station in target_stations}
    if len(station_data) != 8:
        raise StudyError("frozen station set changed")
    ledger_path = store / "download_ledger.jsonl"
    verified = latest_verified(ledger_path)
    files = {}
    for item in catalog["selected_objects"]:
        path = _valid_local(item, store, verified, ledger_path)
        if path is None:
            raise StudyError(f"missing or invalid downloaded GOES-19 object: {item['key']}")
        files[item["key"]] = {**item, "path": path, "sha256": digest(path)}
    observations = load_observations(panel_root, target_stations)
    pixels, grid = grid_info(next(iter(files.values()))["path"], station_data) if files else ({}, {})
    grid_signature = grid.get("x_y_sha256", "")
    selection = {(row["station"], row["event_local_date"], row["decision_time_utc"]): row
                 for row in catalog["selection_by_key"]}
    if len(selection) != 42657 or set(selection) != {rowkey(row) for row in references}:
        raise StudyError("catalog selection does not preserve exact C1+B keys")
    cache: dict[str, dict[str, dict[str, Any]]] = {}
    object_metadata: dict[str, dict[str, Any]] = {}
    rows: list[dict[str, Any]] = []
    for key in sorted(selection):
        record = selection[key]
        decision = utc(record["decision_time_utc"])
        station_pixel = pixels.get(key[0], {"x_index": "", "y_index": "", "pixel_distance_m": "",
                                             "inside_image_grid": False, "satellite_zenith_deg": ""})
        objkey = record["object_key"]
        row: dict[str, Any] = {
            "station": key[0], "event_local_date": key[1], "decision_time_utc": key[2],
            "split": "train" if key[1] < TRAIN_BEFORE else "test",
            "feature_valid": "0", "lst_minus_air_degF": "", "lst_degF": "", "air_temp_degF": "",
            "lst_valid_range_raw": "", "lst_fill_value_raw": "", "lst_scale_factor": "", "lst_add_offset": "",
            "scan_end_utc": "", "s3_lastmodified_utc": "", "scan_age_minutes": "",
            "air_observation_time_utc": "", "air_assumed_available_at_utc": "",
            "air_availability_method": "", "air_causal_availability_certified": "",
            "dqf": "", "pqi": "", "lst_raw": "", "station_satellite_zenith_deg": station_pixel["satellite_zenith_deg"],
            "pixel_x_index": station_pixel["x_index"], "pixel_y_index": station_pixel["y_index"],
            "pixel_distance_m": station_pixel["pixel_distance_m"], "selected_object_key": objkey or "",
            "selected_object_sha256": files[objkey]["sha256"] if objkey else "", "missing_reason": "",
        }
        if objkey is None:
            row["missing_reason"] = "no_asof_scan_within_90_minutes"
            rows.append(row)
            continue
        item = files[objkey]
        scan_end, last_modified = utc(item["scan_end_utc"]), utc(item["last_modified_utc"])
        age = (decision - scan_end).total_seconds() / 60
        if objkey not in cache:
            cache[objkey], object_metadata[objkey] = lst_values(item["path"], pixels, grid_signature)
        values = cache[objkey]
        measurement = values[key[0]]
        row.update({"scan_end_utc": item["scan_end_utc"], "s3_lastmodified_utc": item["last_modified_utc"],
                    "scan_age_minutes": age, "dqf": measurement["dqf"], "pqi": measurement["pqi"],
                    "lst_raw": measurement["raw"],
                    "lst_valid_range_raw": json.dumps(measurement.get("valid_range", [])),
                    "lst_fill_value_raw": measurement.get("fill_value", ""),
                    "lst_scale_factor": measurement.get("scale_factor", ""),
                    "lst_add_offset": measurement.get("add_offset", "")})
        if not station_pixel["inside_image_grid"]:
            reason = "station_outside_conus_image_grid"
        elif scan_end > decision or last_modified > decision or not 0 <= age <= MAX_AGE_MINUTES:
            reason = "asof_or_age_check_failed"
        elif float(station_pixel["satellite_zenith_deg"]) > 70:
            reason = "satellite_zenith_over_70"
        elif not measurement["valid"]:
            reason = "lst_invalid_or_dqf_nonzero"
        else:
            air = nearest_air(observations[key[0]], scan_end, decision)
            if air is None:
                reason = "no_asof_air_report_within_10_minutes"
            else:
                lst_f = measurement["kelvin"] * 9.0 / 5.0 - 459.67
                row.update({"feature_valid": "1", "lst_degF": lst_f, "air_temp_degF": air[2],
                            "lst_minus_air_degF": lst_f - air[2], "air_observation_time_utc": iso(air[0]),
                            "air_assumed_available_at_utc": iso(air[1]), "air_availability_method": air[3],
                            "air_causal_availability_certified": air[4]})
                reason = ""
        row["missing_reason"] = reason
        rows.append(row)
    if len(rows) != 42657 or {rowkey(row) for row in rows} != {rowkey(row) for row in references}:
        raise StudyError("coverage output failed exact frozen key parity")
    fields = list(rows[0])
    atomic_csv(output, fields, rows)
    summary = summarize_coverage(rows)
    station_date_rows = [item for split in ("train", "test") for item in summary["by_split"][split]["station_date_rows"]]
    station_date_path = output.with_name("coverage_by_station_date.csv")
    atomic_csv(station_date_path,
               ["split", "station", "event_local_date", "total_rows", "valid_rows", "valid_row_fraction"],
               station_date_rows)
    report = {
        "schema_version": 1,
        "experiment_id": EXP,
        "status": "COVERAGE_SCREEN_COMPLETE_NO_MODEL_FIT_NO_SCORE",
        "coverage_verdict": "PASS_FOR_SEPARATE_PREDECLARED_CANDIDATE_STUDY" if summary["pass"] else "REJECT_COVERAGE_FEASIBILITY",
        "coverage_only": True,
        "model_fit_performed": False,
        "market_prices_or_labels_read": False,
        "reference_predictions_sha256": PRED_SHA,
        "stage1_panel_manifest_sha256": PANEL_SHA,
        "station_catalog_sha256": STATION_SHA,
        "catalog_sha256": digest(catalog_path),
        "download_ledger_sha256": digest(ledger_path) if ledger_path.is_file() else None,
        "feature_rows": len(rows),
        "feature_csv_sha256": digest(output),
        "station_date_coverage_csv_sha256": digest(station_date_path),
        "source_object_count": len(files),
        "source_object_sha256": {key: files[key]["sha256"] for key in sorted(files)},
        "source_object_metadata": object_metadata,
        "grid_metadata": grid,
        "runner_sha256": digest(Path(__file__)),
        "station_pixel_map": pixels,
        "coverage": summary,
        "availability_limitations": [
            "GOES-19 LST-C is provisional per NOAA product documentation.",
            "Current S3 LastModified metadata is not a historical receipt-time ledger.",
            "Historical Stage-1 ASOS archive availability uses an assumed 15-minute delay and is uncertified.",
            "This retrospective source-coverage screen cannot certify real-time causal availability.",
        ],
    }
    manifest_path = output.with_name("coverage_manifest.json")
    atomic_json(manifest_path, report)
    return report


def summarize_coverage(rows: list[dict[str, Any]]) -> dict[str, Any]:
    summaries = {}
    for split in ("train", "test"):
        group = [row for row in rows if row["split"] == split]
        valid = [row for row in group if row["feature_valid"] == "1"]
        valid_dates: dict[str, set[str]] = defaultdict(set)
        station_date_counts: dict[tuple[str, str], list[int]] = defaultdict(lambda: [0, 0])
        for row in valid:
            valid_dates[row["station"]].add(row["event_local_date"])
        for row in group:
            counts = station_date_counts[(row["station"], row["event_local_date"])]
            counts[0] += 1
            counts[1] += row["feature_valid"] == "1"
        station_date_rows = [
            {"split": split, "station": station, "event_local_date": event_date,
             "total_rows": counts[0], "valid_rows": counts[1],
             "valid_row_fraction": counts[1] / max(1, counts[0])}
            for (station, event_date), counts in sorted(station_date_counts.items())
        ]
        per_station = {
            station: {
                "total_rows": sum(row["station"] == station for row in group),
                "valid_rows": sum(row["station"] == station for row in valid),
                "valid_row_fraction": (sum(row["station"] == station for row in valid) /
                                       max(1, sum(row["station"] == station for row in group))),
                "valid_station_dates": len(valid_dates.get(station, set())),
            }
            for station in sorted({row["station"] for row in group})
        }
        station_count = sum(value["valid_station_dates"] >= MIN_STATION_DATES for value in per_station.values())
        fraction = len(valid) / max(1, len(group))
        summaries[split] = {
            "total_rows": len(group), "valid_rows": len(valid), "valid_row_fraction": fraction,
            "stations_with_at_least_20_valid_station_dates": station_count,
            "per_station": per_station,
            "station_date_rows": station_date_rows,
            "pass": fraction >= MIN_COVERAGE and station_count >= MIN_STATIONS,
        }
    return {"pass": all(summaries[split]["pass"] for split in summaries), "by_split": summaries,
            "fixed_gates": {"min_valid_row_fraction_each_split": MIN_COVERAGE,
                            "min_valid_station_dates_per_station": MIN_STATION_DATES,
                            "min_passing_stations_each_split": MIN_STATIONS}}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--phase", choices=("plan", "catalog", "download", "smoke", "extract"), required=True)
    parser.add_argument("--data-dir", type=Path, default=data_root())
    args = parser.parse_args()
    args.data_dir.mkdir(parents=True, exist_ok=True)
    plan_path = args.data_dir / "decision_plan.json"
    catalog_path = args.data_dir / "source_catalog.json"
    output = args.data_dir / "goes19_lstc_coverage.csv"
    if args.phase == "plan":
        plan = make_plan(plan_path)
        print(json.dumps({"status": plan["status"], "decision_count": plan["decision_count"], "plan_sha256": digest(plan_path)}))
    elif args.phase == "catalog":
        if not plan_path.is_file():
            make_plan(plan_path)
        catalog = make_catalog(plan_path, catalog_path)
        print(json.dumps({"status": catalog["status"], "selected_object_count": catalog["selected_object_count"],
                          "selected_total_bytes": catalog["selected_total_bytes"], "cap_bytes": MAX_BYTES,
                          "cap_files": MAX_FILES}))
    elif args.phase == "download":
        result = collect(catalog_path, args.data_dir)
        print(json.dumps(result))
    elif args.phase == "smoke":
        catalog = json.loads(catalog_path.read_text(encoding="utf-8"))
        if not catalog["selected_objects"]:
            raise StudyError("smoke requires at least one selected real NOAA object")
        item = catalog["selected_objects"][0]
        store = args.data_dir
        ledger = store / "download_ledger.jsonl"
        with file_lock(store / "collector.lock"):
            path = download_one(item, store, ledger)
            station_path = ROOT / STATION_REL
            stations_all = json.loads(station_path.read_text(encoding="utf-8"))["stations"]
            sample_stations = {name: stations_all[name] for name in sorted(stations_all)[:1]}
            pixels, grid = grid_info(path, sample_stations)
            parsed, source_metadata = lst_values(path, pixels, grid["x_y_sha256"])
            if len(parsed) != 1:
                raise StudyError("real-object NetCDF parse smoke failed")
            before = digest(path)
            download_one(item, store, ledger)
            if digest(path) != before:
                raise StudyError("collector restart smoke changed a valid cached object")
            path.write_bytes(b"deliberate smoke corruption")
            repaired = download_one(item, store, ledger)
            if digest(repaired) != before:
                raise StudyError("collector corruption-repair smoke failed")
        print(json.dumps({"status": "REAL_OBJECT_SMOKE_PASS", "key": item["key"], "sha256": before,
                          "grid": grid, "source_metadata": source_metadata,
                          "sample_quality_value": parsed[next(iter(parsed))]["dqf"]}))
    else:
        report = extract_coverage(catalog_path, args.data_dir, output)
        print(json.dumps({"status": report["status"], "coverage_verdict": report["coverage_verdict"],
                          "coverage": report["coverage"]}))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except StudyError as exc:
        raise SystemExit(f"STOP: {exc}")
