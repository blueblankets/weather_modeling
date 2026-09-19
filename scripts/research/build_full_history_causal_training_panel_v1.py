"""Prepare and materialize the Stage-1 full-history causal training panel.

This is orchestration only: no model fitting/scoring and no Kalshi market data.
It prepares each station's checkpoint-bound V6 forecast source and strict NCEI
temperature source once, loads ACIS proxy outcomes and LAV once, then emits
station/month partitions through ``materialize_partition``.
"""

from __future__ import annotations

import argparse
import csv
import gzip
import io
import json
import math
import os
import re
import sys
from contextlib import ExitStack
from collections import Counter, defaultdict
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
from typing import Any, Iterable
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.research import assemble_intraday_forecast_source_v2 as FORECAST_V2  # noqa: E402
from scripts.research import build_intraday_probability_panel_v2 as PANEL_V2  # noqa: E402
from scripts.research import materialize_full_history_causal_training_panel_v1 as MATERIALIZER  # noqa: E402
from scripts.research import normalize_ncei_asos_page2_v2 as PAGE2  # noqa: E402
from scripts.research import normalize_ncei_asos_temperature_fallback_v2 as FIVE  # noqa: E402


C1_STATIONS = MATERIALIZER.C1_STATIONS
START_DATE = date(2018, 7, 1)
END_DATE = date(2026, 6, 30)
ACCEPTED_NCEI_LEDGER_SHA256 = "c386333415bba77472960e45b8d70742adc8221f094e83129d2ac7caf0e9a85c"
FORECAST_TEMPLATE = ROOT / "configs/intraday_forecast_source_assembly_v2_pilot.json"
REPO_ROOT = ROOT.parent.parent
CORRECTED_PANEL_CONFIG_ROOT = (
    REPO_ROOT
    / ".settlement-window-alignment/reports/research/intraday_settlement_window_alignment_v1/corrected_panels"
)
DECISION_TIMES = tuple(
    f"{hour:02d}:{minute:02d}"
    for hour in range(5, 19)
    for minute in (0, 15, 30, 45)
) + ("19:00",)
OBS_FIELDS = (
    "station", "observation_time_utc", "local_standard_time",
    "assumed_available_at_utc", "availability_method",
    "causal_availability_certified", "variable", "value", "unit",
    "source_quality_flag", "source_product", "source_artifact_path",
    "source_artifact_sha256", "source_terminal_ledger_sha256",
)


class BuildError(RuntimeError):
    pass


def sha256_file(path: Path) -> str:
    return MATERIALIZER.sha256_file(path)


def canonical_sha256(value: Any) -> str:
    return MATERIALIZER.canonical_sha256(value)


def month_values(start: date = START_DATE, end: date = END_DATE) -> list[str]:
    values: list[str] = []
    current = date(start.year, start.month, 1)
    finish = date(end.year, end.month, 1)
    while current <= finish:
        values.append(current.strftime("%Y-%m"))
        current = date(current.year + (current.month == 12), 1 if current.month == 12 else current.month + 1, 1)
    return values


def execution_month_values(start_month: str | None = None, end_month: str | None = None) -> list[str]:
    """Return a validated contiguous subset of the frozen 96-month Stage-1 surface."""
    full = month_values()
    start = start_month or full[0]
    end = end_month or full[-1]
    if start not in full or end not in full:
        raise BuildError(f"execution month bound is outside frozen Stage-1 surface: {start}..{end}")
    if start > end:
        raise BuildError(f"execution month range is reversed: {start}..{end}")
    return [month for month in full if start <= month <= end]


def _month_span_utc(start: datetime, end: datetime) -> list[str]:
    if end < start:
        raise BuildError("cycle-month interval is reversed")
    current = datetime(start.year, start.month, 1, tzinfo=timezone.utc)
    finish = datetime(end.year, end.month, 1, tzinfo=timezone.utc)
    result: list[str] = []
    while current <= finish:
        result.append(current.strftime("%Y-%m"))
        year = current.year + int(current.month == 12)
        month = 1 if current.month == 12 else current.month + 1
        current = current.replace(year=year, month=month)
    return result


def required_forecast_cycle_interval(
    *,
    event_dates: Iterable[str],
    config: dict[str, Any],
    settlement_rule: dict[str, Any],
) -> tuple[datetime, datetime]:
    """Return the exact UTC cycle interval that can affect the date batch."""
    dates = list(event_dates)
    if not dates:
        raise BuildError("forecast window received no event dates")
    decisions = [
        MATERIALIZER.decision_utc(event_date, local_hm, settlement_rule)
        for event_date in dates
        for local_hm in config["decision_times_local"]
    ]
    max_stale = max(
        float(config["max_staleness_hours"][model])
        for model in PANEL_V2.MODEL_VARIABLES
    )
    return min(decisions) - timedelta(hours=max_stale), max(decisions)


def required_forecast_cycle_months(
    *,
    event_dates: Iterable[str],
    config: dict[str, Any],
    settlement_rule: dict[str, Any],
) -> list[str]:
    """Return UTC cycle months intersecting the causal cycle interval."""
    start, end = required_forecast_cycle_interval(
        event_dates=event_dates,
        config=config,
        settlement_rule=settlement_rule,
    )
    return _month_span_utc(start, end)


def _verify_forecast_cycle_cache(
    *,
    cache_root: Path,
    cache_manifest: dict[str, Any],
    station: str,
    forecast_manifest: dict[str, Any],
    expected_models: set[str],
) -> bool:
    if (
        cache_manifest.get("schema_version") != 1
        or cache_manifest.get("partitioning") != "cycle_utc[:7]"
        or cache_manifest.get("station") != station
        or cache_manifest.get("canonical_forecast_sha256") != forecast_manifest["output"]["sha256"]
        or int(cache_manifest.get("canonical_forecast_bytes", -1)) != int(forecast_manifest["output"]["bytes"])
        or set(cache_manifest.get("expected_models", [])) != expected_models
    ):
        return False
    shards = cache_manifest.get("shards")
    if not isinstance(shards, dict) or not shards:
        return False
    total_rows = 0
    observed_models: set[str] = set()
    for month, item in shards.items():
        if not re.fullmatch(r"\d{4}-\d{2}", str(month)) or not isinstance(item, dict):
            return False
        path = cache_root / str(item.get("file", ""))
        if not path.is_file():
            return False
        if path.stat().st_size != int(item.get("bytes", -1)) or sha256_file(path) != str(item.get("sha256", "")):
            return False
        total_rows += int(item.get("rows", -1))
        observed_models.update(str(value) for value in item.get("models", []))
    return (
        total_rows == int(forecast_manifest["forecast_row_count"])
        and observed_models == expected_models
    )


def prepare_forecast_cycle_month_cache(
    *,
    station: str,
    forecast_path: Path,
    forecast_manifest: dict[str, Any],
    cache_root: Path,
    expected_models: set[str],
) -> dict[str, Any]:
    """Stream the canonical full forecast once into deterministic cycle-month shards."""
    cache_root.mkdir(parents=True, exist_ok=True)
    manifest_path = cache_root / "MANIFEST.json"
    if manifest_path.is_file():
        try:
            cached = json.loads(manifest_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            cached = {}
        if _verify_forecast_cycle_cache(
            cache_root=cache_root,
            cache_manifest=cached,
            station=station,
            forecast_manifest=forecast_manifest,
            expected_models=expected_models,
        ):
            return cached

    if not forecast_path.is_file():
        raise BuildError(f"canonical full forecast artifact is missing: {forecast_path}")
    if forecast_path.stat().st_size != int(forecast_manifest["output"]["bytes"]):
        raise BuildError("canonical full forecast byte count drift before cycle sharding")

    temporary_paths: dict[str, Path] = {}
    final_paths: dict[str, Path] = {}
    stats: dict[str, dict[str, Any]] = {}
    try:
        with gzip.open(forecast_path, "rt", encoding="utf-8", newline="") as source, ExitStack() as stack:
            reader = csv.reader(source)
            header = next(reader, None)
            if not header:
                raise BuildError("canonical full forecast has no CSV header")
            station_index = header.index("station")
            model_index = header.index("model")
            cycle_index = header.index("cycle_utc")
            writers: dict[str, csv.writer] = {}
            for fields in reader:
                if len(fields) != len(header):
                    raise BuildError("malformed canonical full forecast row during cycle sharding")
                if fields[station_index] != station:
                    raise BuildError("station substitution during forecast cycle sharding")
                model = fields[model_index]
                if model not in expected_models:
                    raise BuildError(f"unexpected model during forecast cycle sharding: {model}")
                cycle = PANEL_V2.parse_utc(fields[cycle_index])
                cycle_month = cycle.strftime("%Y-%m")
                if cycle_month not in writers:
                    final = cache_root / f"cycle_{cycle_month}.forecast-shard.gz"
                    temporary = cache_root / f"cycle_{cycle_month}.forecast-shard.gz.tmp"
                    temporary.unlink(missing_ok=True)
                    raw = stack.enter_context(temporary.open("wb"))
                    compressed = stack.enter_context(gzip.GzipFile(filename="", fileobj=raw, mode="wb", mtime=0))
                    text = stack.enter_context(io.TextIOWrapper(compressed, encoding="utf-8", newline=""))
                    writer = csv.writer(text, lineterminator="\n")
                    writer.writerow(header)
                    writers[cycle_month] = writer
                    temporary_paths[cycle_month] = temporary
                    final_paths[cycle_month] = final
                    stats[cycle_month] = {"rows": 0, "models": set(), "cycle_min": fields[cycle_index], "cycle_max": fields[cycle_index]}
                writers[cycle_month].writerow(fields)
                item = stats[cycle_month]
                item["rows"] += 1
                item["models"].add(model)
                item["cycle_min"] = min(str(item["cycle_min"]), fields[cycle_index])
                item["cycle_max"] = max(str(item["cycle_max"]), fields[cycle_index])
        for month in sorted(temporary_paths):
            os.replace(temporary_paths[month], final_paths[month])
    except Exception:
        for path in temporary_paths.values():
            path.unlink(missing_ok=True)
        raise

    shards: dict[str, Any] = {}
    first_month_by_model: dict[str, str] = {}
    total_rows = 0
    for month in sorted(final_paths):
        path = final_paths[month]
        models = sorted(stats[month]["models"])
        for model in models:
            first_month_by_model.setdefault(model, month)
        total_rows += int(stats[month]["rows"])
        shards[month] = {
            "file": path.name,
            "bytes": path.stat().st_size,
            "sha256": sha256_file(path),
            "rows": int(stats[month]["rows"]),
            "models": models,
            "cycle_min_utc": stats[month]["cycle_min"],
            "cycle_max_utc": stats[month]["cycle_max"],
        }
    if total_rows != int(forecast_manifest["forecast_row_count"]):
        raise BuildError("cycle-month forecast cache row count does not match canonical full forecast")
    if set(first_month_by_model) != expected_models:
        raise BuildError("cycle-month forecast cache does not contain all expected models")
    cache_manifest = {
        "schema_version": 1,
        "station": station,
        "partitioning": "cycle_utc[:7]",
        "canonical_forecast_sha256": forecast_manifest["output"]["sha256"],
        "canonical_forecast_bytes": forecast_manifest["output"]["bytes"],
        "canonical_forecast_row_count": forecast_manifest["forecast_row_count"],
        "checkpoint_sha256": forecast_manifest["checkpoint_sha256"],
        "expected_models": sorted(expected_models),
        "anchor_cycle_months": sorted(set(first_month_by_model.values())),
        "shards": shards,
    }
    MATERIALIZER.write_json_atomic(manifest_path, cache_manifest)
    return cache_manifest


def prepare_forecast_window_from_cycle_cache(
    *,
    station: str,
    event_dates: Iterable[str],
    config: dict[str, Any],
    settlement_rule: dict[str, Any],
    cache_root: Path,
    cache_manifest: dict[str, Any],
    output_path: Path,
) -> dict[str, Any]:
    cycle_start, cycle_end = required_forecast_cycle_interval(
        event_dates=event_dates,
        config=config,
        settlement_rule=settlement_rule,
    )
    required_months = _month_span_utc(cycle_start, cycle_end)
    available = cache_manifest["shards"]
    selected_months = [month for month in required_months if month in available]
    if not selected_months:
        raise BuildError(f"forecast cycle window has no source shards: {station} {required_months}")

    output_path.parent.mkdir(parents=True, exist_ok=True)
    temporary = output_path.with_name(output_path.name + ".tmp")
    header: list[str] | None = None
    total_rows = 0
    models: set[str] = set()
    anchor_rows: dict[str, list[str]] = {}
    try:
        with temporary.open("wb") as raw:
            with gzip.GzipFile(filename="", fileobj=raw, mode="wb", mtime=0) as compressed:
                with io.TextIOWrapper(compressed, encoding="utf-8", newline="") as text:
                    writer: csv.writer | None = None
                    for month in selected_months:
                        item = available[month]
                        path = cache_root / item["file"]
                        with gzip.open(path, "rt", encoding="utf-8", newline="") as source:
                            reader = csv.reader(source)
                            source_header = next(reader, None)
                            if not source_header:
                                raise BuildError(f"forecast cycle cache shard has no header: {path}")
                            if header is None:
                                header = source_header
                                writer = csv.writer(text, lineterminator="\n")
                                writer.writerow(header)
                            elif source_header != header:
                                raise BuildError(f"forecast cycle cache header mismatch: {path}")
                            assert writer is not None and header is not None
                            model_index = header.index("model")
                            station_index = header.index("station")
                            cycle_index = header.index("cycle_utc")
                            for fields in reader:
                                if len(fields) != len(header):
                                    raise BuildError(f"malformed forecast cycle cache row: {path}")
                                if fields[station_index] != station:
                                    raise BuildError(f"forecast cycle cache station substitution: {path}")
                                cycle = PANEL_V2.parse_utc(fields[cycle_index])
                                if cycle < cycle_start or cycle > cycle_end:
                                    continue
                                writer.writerow(fields)
                                total_rows += 1
                                models.add(fields[model_index])
                    missing_models = set(cache_manifest["expected_models"]) - models
                    if missing_models:
                        for month in cache_manifest["anchor_cycle_months"]:
                            item = available[month]
                            path = cache_root / item["file"]
                            with gzip.open(path, "rt", encoding="utf-8", newline="") as source:
                                reader = csv.reader(source)
                                source_header = next(reader, None)
                                if source_header != header:
                                    raise BuildError(f"forecast anchor cache header mismatch: {path}")
                                assert header is not None and writer is not None
                                model_index = header.index("model")
                                station_index = header.index("station")
                                for fields in reader:
                                    if fields[station_index] != station:
                                        raise BuildError(f"forecast anchor station substitution: {path}")
                                    model = fields[model_index]
                                    if model in missing_models and model not in anchor_rows:
                                        anchor_rows[model] = fields
                                if missing_models <= set(anchor_rows):
                                    break
                        for model in sorted(missing_models):
                            fields = anchor_rows.get(model)
                            if fields is None:
                                raise BuildError(f"forecast cycle window lacks anchor row for missing model: {model}")
                            writer.writerow(fields)
                            total_rows += 1
                            models.add(model)
        if models != set(cache_manifest["expected_models"]):
            raise BuildError(
                f"forecast cycle window model set mismatch: expected={cache_manifest['expected_models']} observed={sorted(models)}"
            )
        os.replace(temporary, output_path)
    except Exception:
        temporary.unlink(missing_ok=True)
        raise
    return {
        "required_cycle_months": required_months,
        "loaded_cycle_months": selected_months,
        "cycle_start_utc": MATERIALIZER.format_utc(cycle_start),
        "cycle_end_utc": MATERIALIZER.format_utc(cycle_end),
        "anchor_models_added": sorted(anchor_rows),
        "forecast_row_count": total_rows,
        "output_bytes": output_path.stat().st_size,
    }


def _verify_observation_month_cache(
    *,
    cache_root: Path,
    cache_manifest: dict[str, Any],
    station: str,
    observation_manifest: dict[str, Any],
) -> bool:
    if (
        cache_manifest.get("schema_version") != 1
        or cache_manifest.get("partitioning") != "local_standard_time[:7]"
        or cache_manifest.get("station") != station
        or cache_manifest.get("canonical_observation_sha256") != observation_manifest["output"]["sha256"]
        or int(cache_manifest.get("canonical_observation_bytes", -1)) != int(observation_manifest["output"]["bytes"])
    ):
        return False
    shards = cache_manifest.get("shards")
    if not isinstance(shards, dict):
        return False
    total_rows = 0
    for month, item in shards.items():
        if not re.fullmatch(r"\d{4}-\d{2}", str(month)) or not isinstance(item, dict):
            return False
        path = cache_root / str(item.get("file", ""))
        if not path.is_file():
            return False
        if path.stat().st_size != int(item.get("bytes", -1)) or sha256_file(path) != str(item.get("sha256", "")):
            return False
        total_rows += int(item.get("rows", -1))
    return total_rows == int(observation_manifest["row_count"])


def prepare_observation_month_cache(
    *,
    station: str,
    observation_path: Path,
    observation_manifest: dict[str, Any],
    cache_root: Path,
) -> dict[str, Any]:
    """Stream canonical prepared observations into fixed-LST event-month shards."""
    cache_root.mkdir(parents=True, exist_ok=True)
    manifest_path = cache_root / "MANIFEST.json"
    if manifest_path.is_file():
        try:
            cached = json.loads(manifest_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            cached = {}
        if _verify_observation_month_cache(
            cache_root=cache_root,
            cache_manifest=cached,
            station=station,
            observation_manifest=observation_manifest,
        ):
            return cached

    if not observation_path.is_file():
        raise BuildError(f"canonical prepared observation artifact is missing: {observation_path}")
    if observation_path.stat().st_size != int(observation_manifest["output"]["bytes"]):
        raise BuildError("canonical observation byte count drift before month sharding")

    temporary_paths: dict[str, Path] = {}
    final_paths: dict[str, Path] = {}
    stats: Counter[str] = Counter()
    header: list[str] | None = None
    try:
        with gzip.open(observation_path, "rt", encoding="utf-8", newline="") as source, ExitStack() as stack:
            reader = csv.reader(source)
            header = next(reader, None)
            if not header:
                raise BuildError("canonical prepared observations have no CSV header")
            station_index = header.index("station")
            lst_index = header.index("local_standard_time")
            writers: dict[str, csv.writer] = {}
            for fields in reader:
                if len(fields) != len(header):
                    raise BuildError("malformed canonical observation row during month sharding")
                if fields[station_index] != station:
                    raise BuildError("station substitution during observation month sharding")
                local_standard_time = fields[lst_index]
                month = local_standard_time[:7]
                if not re.fullmatch(r"\d{4}-\d{2}", month):
                    raise BuildError("invalid local_standard_time during observation month sharding")
                if month not in writers:
                    final = cache_root / f"event_{month}.obs-month.gz"
                    temporary = cache_root / f"event_{month}.obs-month.gz.tmp"
                    temporary.unlink(missing_ok=True)
                    raw = stack.enter_context(temporary.open("wb"))
                    compressed = stack.enter_context(gzip.GzipFile(filename="", fileobj=raw, mode="wb", mtime=0))
                    text = stack.enter_context(io.TextIOWrapper(compressed, encoding="utf-8", newline=""))
                    writer = csv.writer(text, lineterminator="\n")
                    writer.writerow(header)
                    writers[month] = writer
                    temporary_paths[month] = temporary
                    final_paths[month] = final
                writers[month].writerow(fields)
                stats[month] += 1
        for month in sorted(temporary_paths):
            os.replace(temporary_paths[month], final_paths[month])
    except Exception:
        for path in temporary_paths.values():
            path.unlink(missing_ok=True)
        raise

    shards: dict[str, Any] = {}
    total_rows = 0
    for month in sorted(final_paths):
        path = final_paths[month]
        rows = int(stats[month])
        total_rows += rows
        shards[month] = {
            "file": path.name,
            "bytes": path.stat().st_size,
            "sha256": sha256_file(path),
            "rows": rows,
        }
    if total_rows != int(observation_manifest["row_count"]):
        raise BuildError("observation month cache row count does not match canonical prepared observations")
    cache_manifest = {
        "schema_version": 1,
        "station": station,
        "partitioning": "local_standard_time[:7]",
        "canonical_observation_sha256": observation_manifest["output"]["sha256"],
        "canonical_observation_bytes": observation_manifest["output"]["bytes"],
        "canonical_observation_row_count": observation_manifest["row_count"],
        "shards": shards,
    }
    MATERIALIZER.write_json_atomic(manifest_path, cache_manifest)
    return cache_manifest


def load_observation_month_from_cache(
    *,
    station: str,
    event_month: str,
    event_dates: Iterable[str],
    config: dict[str, Any],
    cache_root: Path,
    cache_manifest: dict[str, Any],
) -> dict[str, list[dict[str, Any]]]:
    item = cache_manifest["shards"].get(event_month)
    if item is None:
        return {}
    path = cache_root / item["file"]
    observations, total = PANEL_V2.load_observations(path, config, set(event_dates))
    if total != int(item["rows"]):
        raise BuildError(
            f"observation month cache row-count mismatch for {station} {event_month}: "
            f"loaded={total} expected={item['rows']}"
        )
    return observations


def inclusive_dates(start: date = START_DATE, end: date = END_DATE) -> list[str]:
    return [(start + timedelta(days=i)).isoformat() for i in range((end - start).days + 1)]


def _iter_jsonl(path: Path) -> Iterable[dict[str, Any]]:
    opener = gzip.open if path.name.endswith(".gz") else open
    with opener(path, "rt", encoding="utf-8") as handle:  # type: ignore[arg-type]
        for line in handle:
            if line.strip():
                value = json.loads(line)
                if not isinstance(value, dict):
                    raise BuildError(f"non-object JSONL row: {path}")
                yield value


def _write_gzip_csv(path: Path, fields: Iterable[str], rows: Iterable[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    with temporary.open("wb") as raw:
        with gzip.GzipFile(filename="", fileobj=raw, mode="wb", mtime=0) as compressed:
            with io.TextIOWrapper(compressed, encoding="utf-8", newline="") as text:
                writer = csv.DictWriter(text, fieldnames=list(fields), lineterminator="\n")
                writer.writeheader()
                writer.writerows(rows)
    os.replace(temporary, path)


def _iter_page2_logical_lines(
    lines: Iterable[str], *, expected_station: str, source_label: str
) -> Iterable[tuple[str, bool]]:
    """Yield complete Page-2 lines while recovering proven duplicate prefixes.

    The preserved archive contains a tiny number of physical lines shorter than
    the fixed-width Page-2 contract.  Exhaustive inspection showed every one is
    an exact prefix duplicate of the immediately following complete record.  We
    recover only that byte-evident case.  Any other short physical line remains
    a hard error rather than being silently treated as missing data.
    """
    iterator = iter(enumerate(lines, start=1))
    for line_number, raw in iterator:
        text = raw.rstrip("\r\n")
        if len(text) >= 103:
            yield raw, False
            continue
        try:
            next_line_number, next_raw = next(iterator)
        except StopIteration as exc:
            raise BuildError(
                f"Page-2 short record is not followed by a complete duplicate: "
                f"{source_label}:{line_number} length={len(text)}"
            ) from exc
        next_text = next_raw.rstrip("\r\n")
        if (
            not text
            or len(next_text) < 103
            or not next_text.startswith(text)
            or next_text[5:9] != expected_station
        ):
            raise BuildError(
                f"Page-2 short record is not an exact prefix of the next complete "
                f"station record: {source_label}:{line_number} length={len(text)} "
                f"next_line={next_line_number} next_length={len(next_text)}"
            )
        yield next_raw, True


def _latest_ledger_rows(root: Path, station: str) -> dict[tuple[str, str], dict[str, Any]]:
    ledger = root / "terminal_records.jsonl"
    if not ledger.is_file() or sha256_file(ledger) != ACCEPTED_NCEI_LEDGER_SHA256:
        raise BuildError("preserved NCEI terminal ledger identity mismatch")
    latest: dict[tuple[str, str], dict[str, Any]] = {}
    for row in _iter_jsonl(ledger):
        product = str(row.get("product", ""))
        month = str(row.get("target_month", ""))
        if row.get("station") == station and product in {"page2", "five_minute"} and month in set(month_values()):
            latest[(product, month)] = row
    return latest


def prepare_observation_source(station: str, ncei_root: Path, output_path: Path) -> dict[str, Any]:
    """Prepare strict Page2-month-primary observations with five-minute month fallback.

    If Page2 is accepted for a station-month it is the sole observation source
    for that month. Five-minute is used only when Page2 itself is non-ok/missing.
    This preserves corrected-C0 overlap semantics while still recovering explicit
    Page2 source gaps without interpolation or Page1 substitution.
    """
    rules = MATERIALIZER.load_settlement_rules()
    offset_hours = int(-int(rules[station]["standard_utc_offset_minutes"]) / 60)
    selected = _latest_ledger_rows(ncei_root, station)
    by_time: dict[str, dict[str, Any]] = {}
    gaps: list[dict[str, str]] = []
    counts: Counter[str] = Counter()
    five_pattern = re.compile(r"(?:^| )T([01])(\d{3})([01])(\d{3})(?: |$)")

    for month in month_values():
        page2_meta = selected.get(("page2", month))
        five_meta = selected.get(("five_minute", month))
        for product, meta in (("page2", page2_meta), ("five_minute", five_meta)):
            if meta is None or meta.get("status") != "ok":
                gaps.append({"station": station, "month": month, "product": product,
                             "status": str(meta.get("status", "missing_terminal_record") if meta else "missing_terminal_record"),
                             "reason": str(meta.get("missing_reason", "") if meta else "")})
        if page2_meta is not None and page2_meta.get("status") == "ok":
            product, meta = "page2", page2_meta
        elif five_meta is not None and five_meta.get("status") == "ok":
            product, meta = "five_minute", five_meta
            counts["five_minute_month_fallbacks"] += 1
        else:
            counts["months_without_temperature_source"] += 1
            continue
        assert meta is not None
        counts[f"{product}_authoritative_months"] += 1
        stored = (ncei_root / str(meta.get("stored_object_path", ""))).resolve()
        if not stored.is_relative_to(ncei_root.resolve()) or not stored.is_file():
            raise BuildError(f"accepted NCEI object missing/unsafe: {station}/{product}/{month}")
        if stored.stat().st_size != int(meta.get("stored_object_bytes", -1)) or sha256_file(stored) != str(meta.get("stored_object_sha256", "")):
            raise BuildError(f"accepted NCEI object identity mismatch: {station}/{product}/{month}")
        month_rows: dict[str, dict[str, Any]] = {}
        month_values_seen: dict[str, float] = {}
        conflicting: set[str] = set()
        with gzip.open(stored, "rt", encoding="ascii", errors="replace") as handle:
            logical_lines: Iterable[tuple[str, bool]]
            if product == "page2":
                logical_lines = _iter_page2_logical_lines(
                    handle,
                    expected_station=station,
                    source_label=str(meta["stored_object_path"]),
                )
            else:
                logical_lines = ((raw, False) for raw in handle)
            for raw, recovered_prefix_fragment in logical_lines:
                row: dict[str, Any] | None = None
                if product == "page2":
                    if recovered_prefix_fragment:
                        counts["page2_duplicate_prefix_fragments"] += 1
                    parsed = PAGE2.parse_page2_line(raw, expected_station=station, standard_utc_offset_hours=offset_hours)
                    if parsed and "_reject_reason" not in parsed:
                        observed = str(parsed["observation_time_utc"])
                        dt = datetime.fromisoformat(observed.replace("Z", "+00:00"))
                        row = {
                            "station": station, "observation_time_utc": observed,
                            "local_standard_time": parsed["local_standard_time"],
                            "assumed_available_at_utc": (dt + timedelta(minutes=15)).strftime("%Y-%m-%dT%H:%M:%SZ"),
                            "availability_method": "historical_archive_assumed_delay", "causal_availability_certified": "false",
                            "variable": "temperature_2m", "value": format(float(parsed["value"]), ".1f"), "unit": "degF",
                            "source_quality_flag": parsed["source_quality_flag"], "source_product": "page2",
                        }
                else:
                    parsed, status = FIVE.parse_five_minute_record(raw.rstrip("\r\n"), station=station, target_month=month,
                        offset_hours=offset_hours, delay_minutes=15, pattern=five_pattern)
                    if parsed is not None:
                        row = parsed
                        row["source_quality_flag"] = row.get("source_quality_flag", status)
                if row is None:
                    continue
                timestamp = str(row["observation_time_utc"])
                row["source_artifact_path"] = str(meta["stored_object_path"])
                row["source_artifact_sha256"] = str(meta["stored_object_sha256"])
                row["source_terminal_ledger_sha256"] = ACCEPTED_NCEI_LEDGER_SHA256
                value = float(row["value"])
                if timestamp in conflicting:
                    continue
                if timestamp in month_values_seen:
                    if month_values_seen[timestamp] == value:
                        counts[f"{product}_duplicate_identical_records"] += 1
                    else:
                        conflicting.add(timestamp)
                        month_values_seen.pop(timestamp, None)
                        month_rows.pop(timestamp, None)
                        counts[f"{product}_conflicting_timestamps"] += 1
                    continue
                month_values_seen[timestamp] = value
                month_rows[timestamp] = row
        for timestamp, row in month_rows.items():
            if timestamp in by_time:
                raise BuildError(f"cross-month duplicate observation timestamp: {station}/{month}/{timestamp}")
            by_time[timestamp] = row
            counts[f"{product}_rows"] += 1
    rows = [by_time[key] for key in sorted(by_time)]
    _write_gzip_csv(output_path, OBS_FIELDS, rows)
    return {
        "verdict": "PASS", "station": station,
        "selection_policy": "page2_is_station_month_authority_when_ok;five_minute_only_when_page2_month_non_ok_or_missing;page1_excluded",
        "terminal_ledger_sha256": ACCEPTED_NCEI_LEDGER_SHA256, "row_count": len(rows),
        "counts": dict(sorted(counts.items())), "source_gaps": gaps,
        "output": {"path": output_path.as_posix(), "bytes": output_path.stat().st_size, "sha256": sha256_file(output_path)},
    }


def load_outcome_labels(station: str, outcome_root: Path) -> tuple[dict[str, dict[str, str]], list[str], str]:
    path = outcome_root / "stations" / f"daily_max_{station}.csv"
    if not path.is_file():
        path = outcome_root / f"daily_max_{station}.csv"
    if not path.is_file():
        raise BuildError(f"ACIS station outcome file missing: {station}")
    corrected_path = CORRECTED_PANEL_CONFIG_ROOT / station / "PANEL_CONFIG.json"
    if not corrected_path.is_file():
        raise BuildError(f"accepted corrected-C0 panel config missing: {corrected_path}")
    corrected = json.loads(corrected_path.read_text(encoding="utf-8"))
    label_manifest_value = str(corrected.get("inputs", {}).get("labels", {}).get("manifest_path", ""))
    label_manifest_path = Path(label_manifest_value)
    if not label_manifest_path.is_file():
        # The accepted config can contain an absolute path from the repository's
        # native Windows checkout. Fall back only by exact basename under the
        # known settlement-alignment evidence tree; ambiguity fails closed.
        matches = list((REPO_ROOT / ".settlement-window-alignment/reports/research").rglob(label_manifest_path.name))
        matches = [candidate for candidate in matches if candidate.parent.name == station]
        if len(matches) != 1:
            raise BuildError(f"accepted label producer manifest unresolved for {station}: {label_manifest_value}")
        label_manifest_path = matches[0]
    label_manifest = json.loads(label_manifest_path.read_text(encoding="utf-8"))
    if label_manifest.get("verdict") != "PASS" or label_manifest.get("station") != station:
        raise BuildError(f"accepted label producer manifest is not PASS for {station}")
    policy = label_manifest.get("label_contract", {})
    delay = timedelta(hours=float(policy["publication_delay_hours_after_local_day_end"]))
    station_tz = ZoneInfo(str(label_manifest["timezone"]))
    labels: dict[str, dict[str, str]] = {}
    missing: list[str] = []
    with path.open("r", encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            event_date = str(row.get("date", ""))
            if event_date < START_DATE.isoformat() or event_date > END_DATE.isoformat():
                continue
            if row.get("station") != station:
                raise BuildError(f"ACIS station substitution: {station}")
            raw_value = str(row.get("maxt", "")).strip()
            if row.get("status") != "valid" or not raw_value:
                missing.append(event_date)
                continue
            try:
                value = float(raw_value)
            except ValueError:
                missing.append(event_date)
                continue
            if not math.isfinite(value):
                missing.append(event_date)
                continue
            next_midnight = datetime.combine(
                date.fromisoformat(event_date) + timedelta(days=1), time.min, tzinfo=station_tz
            )
            available_dt = next_midnight.astimezone(timezone.utc) + delay
            labels[event_date] = {
                "station": station, "event_local_date": event_date, "settlement_max_temp_f": str(value),
                "label_available_at_utc": available_dt.strftime("%Y-%m-%dT%H:%M:%SZ"),
                "authoritative_for_kalshi": str(bool(policy["authoritative_for_kalshi"])).lower(),
                "proxy_reason": str(policy["proxy_reason"]),
                "settlement_source": str(policy["settlement_source"]),
            }
    all_dates = set(inclusive_dates())
    missing = sorted(set(missing) | (all_dates - set(labels)))
    return labels, missing, sha256_file(path)


def load_lav_root(
    root: Path,
    stations: set[str],
    *,
    index_stations: set[str] | None = None,
) -> tuple[dict[tuple[str, datetime], dict[str, Any]], dict[str, int]]:
    retained_stations = stations if index_stations is None else set(index_stations)
    if not retained_stations <= stations:
        raise BuildError("LAV retained-station set is outside diagnostic station set")
    index: dict[tuple[str, datetime], dict[str, Any]] = {}
    diagnostics: Counter[str] = Counter()
    for path in sorted(root.rglob("*.jsonl.gz")) + sorted(root.rglob("*.jsonl")):
        for row in _iter_jsonl(path):
            station = str(row.get("station", ""))
            if station not in stations:
                continue
            init = MATERIALIZER.parse_utc(str(row["model_initialization_utc"]))
            if init.minute != 30:
                nominal_text = str(row.get("archive_nominal_time_utc", ""))
                if not nominal_text or MATERIALIZER.parse_utc(nominal_text).minute != 30:
                    raise BuildError(
                        "non-C1 LAV record lacks preserved HH30 archive nominal identity"
                    )
                # The historical archive has a real legacy regime where the
                # archive object is HH30 but the embedded model initialization
                # is HH00. Frozen C1 joins on exact HH30 model initialization,
                # so these records remain source evidence but are deliberately
                # ineligible rather than silently relabelled.
                diagnostics["legacy_model_init_hh00_excluded"] += 1
                continue
            diagnostics["c1_compatible_hh30_records"] += 1
            if station not in retained_stations:
                continue
            key = (station, init)
            if key in index:
                raise BuildError(f"duplicate LAV station/init: {key}")
            index[key] = row
    if retained_stations and not index:
        raise BuildError("LAV extracted_v2 root produced zero C1 records")
    return index, dict(sorted(diagnostics.items()))


def panel_config_for_station(station: str) -> dict[str, Any]:
    path = CORRECTED_PANEL_CONFIG_ROOT / station / "PANEL_CONFIG.json"
    if not path.is_file():
        raise BuildError(f"accepted corrected-C0 panel config missing: {path}")
    config = json.loads(path.read_text(encoding="utf-8"))
    if config.get("station") != station:
        raise BuildError(f"corrected panel config station mismatch: {station}")
    if config.get("settlement_window", {}).get("rules_sha256") != MATERIALIZER.SETTLEMENT_RULES_SHA256:
        raise BuildError(f"corrected panel fixed-LST rule identity mismatch: {station}")
    if list(config.get("decision_times_local", [])) != list(DECISION_TIMES):
        raise BuildError(f"corrected panel decision grid drift: {station}")
    config.update({
        "event_date_start": START_DATE.isoformat(),
        "event_date_end": END_DATE.isoformat(),
        "expected_date_count": len(inclusive_dates()),
        "decision_times_local": list(DECISION_TIMES),
    })
    return config


def baseline_rows_from_loaded_sources(
    config: dict[str, Any],
    *,
    expected_dates: Iterable[str],
    labels: dict[str, dict[str, str]],
    forecast_index: dict[str, Any],
    cycle_times: dict[str, list[datetime]],
    cycle_names: dict[str, list[str]],
    observations: dict[str, list[dict[str, Any]]],
) -> list[dict[str, Any]]:
    """Build exact C0 rows for a bounded date batch from station-wide indexes."""
    rules = MATERIALIZER.load_settlement_rules()
    station = str(config["station"])
    rows: list[dict[str, Any]] = []
    threshold = float(config.get("materializer_reference_threshold_f", 70.0))
    for event_date in expected_dates:
        label = labels.get(event_date)
        if label is None:
            continue
        for local_hm in config["decision_times_local"]:
            decision = MATERIALIZER.decision_utc(event_date, str(local_hm), rules[station])
            day_start, day_end = MATERIALIZER.settlement_bounds(event_date, rules[station])
            eligible = [row for row in observations.get(event_date, [])
                        if day_start <= row["_observed"] < day_end and row["_observed"] <= decision and row["_available"] <= decision]
            observation_state = PANEL_V2.apply_observation_quality_policy(eligible, config.get("observation_quality_policy"))
            panel_row = PANEL_V2.compute_panel_row(config, event_date, decision, threshold, observations.get(event_date, []),
                                                   label, forecast_index, cycle_times, cycle_names, observation_state)
            baseline = {field: panel_row[field] for field in (*MATERIALIZER.KEY_FIELDS, *MATERIALIZER.C0_FEATURE_ALLOWLIST)}
            for field in MATERIALIZER.LABEL_FIELDS:
                baseline[field] = panel_row[field]
            rows.append(baseline)
    return rows


def baseline_rows_bulk(config: dict[str, Any], forecast_path: Path, observation_path: Path,
                       labels: dict[str, dict[str, str]]) -> list[dict[str, Any]]:
    """Compatibility helper: build all dates while loading station sources once."""
    expected_dates = inclusive_dates()
    forecast_index, cycle_times, cycle_names, _ = PANEL_V2.load_forecast_index(forecast_path, config)
    observations, _ = PANEL_V2.load_observations(observation_path, config, set(expected_dates))
    return baseline_rows_from_loaded_sources(
        config,
        expected_dates=expected_dates,
        labels=labels,
        forecast_index=forecast_index,
        cycle_times=cycle_times,
        cycle_names=cycle_names,
        observations=observations,
    )


def existing_station_source_identities(
    partitions_root: Path, station: str
) -> dict[str, str] | None:
    """Return one proven-consistent source-identity bundle for resumed partitions."""
    station_root = partitions_root / f"station={station}"
    manifests = sorted(station_root.rglob("manifest.json")) if station_root.is_dir() else []
    if not manifests:
        return None
    observed: dict[str, str] | None = None
    for path in manifests:
        doc = json.loads(path.read_text(encoding="utf-8"))
        if doc.get("verdict") != "PASS" or doc.get("stage") != 1:
            raise BuildError(f"existing resumed partition is not Stage-1 PASS: {path}")
        identities = doc.get("source_identities")
        contract_identities = doc.get("contract", {}).get("source_identities")
        if not isinstance(identities, dict) or identities != contract_identities:
            raise BuildError(f"existing resumed partition source identity mismatch: {path}")
        normalized = {name: str(identities.get(name, "")) for name in ("forecast", "observations", "labels")}
        if any(not value for value in normalized.values()):
            raise BuildError(f"existing resumed partition has incomplete source identities: {path}")
        if observed is None:
            observed = normalized
        elif normalized != observed:
            raise BuildError(f"existing resumed partitions disagree on source identities: {station}")
    return observed


def completed_station_partition_count(partitions_root: Path, station: str) -> int:
    station_root = partitions_root / f"station={station}"
    if not station_root.is_dir():
        return 0
    return sum(1 for _ in station_root.rglob("manifest.json"))


def station_has_complete_partition_surface(partitions_root: Path, station: str) -> bool:
    station_root = partitions_root / f"station={station}"
    if not station_root.is_dir():
        return False
    observed: list[str] = []
    for path in station_root.rglob("manifest.json"):
        name = path.parent.name
        if not name.startswith("month="):
            return False
        observed.append(name.removeprefix("month="))
    return len(observed) == len(month_values()) and set(observed) == set(month_values())


def resume_forecast_manifest_from_cache(
    *,
    station: str,
    forecast_path: Path,
    cache_root: Path,
    assembly_config: dict[str, Any],
) -> tuple[dict[str, Any], dict[str, Any]] | None:
    """Verify and reuse canonical prepared forecast/cache evidence for a resumed station.

    This avoids rebuilding the 13M-row canonical forecast when existing partition
    contracts already bind the station to a forecast identity.  The canonical
    file and every deterministic cycle-month cache shard are re-hashed before
    reuse.  If no complete cache evidence exists, callers fall back to assembly.
    """
    manifest_path = cache_root / "MANIFEST.json"
    if not forecast_path.is_file() or not manifest_path.is_file():
        return None
    try:
        cache = json.loads(manifest_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return None
    expected_models = set(str(value) for value in assembly_config["models"])
    if (
        cache.get("schema_version") != 1
        or cache.get("station") != station
        or cache.get("checkpoint_sha256") != assembly_config["accepted_checkpoint_sha256"]
        or set(cache.get("expected_models", [])) != expected_models
    ):
        return None
    forecast_manifest = {
        "schema_version": 1,
        "assembly_id": str(assembly_config["assembly_id"]),
        "verdict": "PASS",
        "station": station,
        "partition_start_month": str(assembly_config["partition_start_month"]),
        "partition_end_month": str(assembly_config["partition_end_month"]),
        "event_date_start": str(assembly_config["event_date_start"]),
        "event_date_end": str(assembly_config["event_date_end"]),
        "checkpoint_sha256": str(cache["checkpoint_sha256"]),
        "forecast_row_count": int(cache["canonical_forecast_row_count"]),
        "output": {
            "bytes": int(cache["canonical_forecast_bytes"]),
            "sha256": str(cache["canonical_forecast_sha256"]),
        },
        "resume_from_verified_cycle_cache": True,
    }
    if forecast_path.stat().st_size != forecast_manifest["output"]["bytes"]:
        raise BuildError(f"resumed canonical forecast byte count drift: {station}")
    if sha256_file(forecast_path) != forecast_manifest["output"]["sha256"]:
        raise BuildError(f"resumed canonical forecast SHA drift: {station}")
    if not _verify_forecast_cycle_cache(
        cache_root=cache_root,
        cache_manifest=cache,
        station=station,
        forecast_manifest=forecast_manifest,
        expected_models=expected_models,
    ):
        raise BuildError(f"resumed forecast cycle cache verification failed: {station}")
    return forecast_manifest, cache


def load_cached_forecast_source_manifest(
    *,
    manifest_path: Path,
    forecast_path: Path,
    station: str,
    assembly_config: dict[str, Any],
) -> dict[str, Any] | None:
    if not manifest_path.is_file() or not forecast_path.is_file():
        return None
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return None
    if (
        manifest.get("verdict") != "PASS"
        or manifest.get("station") != station
        or manifest.get("checkpoint_sha256") != assembly_config["accepted_checkpoint_sha256"]
        or manifest.get("partition_start_month") != assembly_config["partition_start_month"]
        or manifest.get("partition_end_month") != assembly_config["partition_end_month"]
        or manifest.get("event_date_start") != assembly_config["event_date_start"]
        or manifest.get("event_date_end") != assembly_config["event_date_end"]
        or not isinstance(manifest.get("sources"), list)
        or not manifest.get("sources")
    ):
        return None
    output = manifest.get("output", {})
    if forecast_path.stat().st_size != int(output.get("bytes", -1)):
        return None
    if sha256_file(forecast_path) != str(output.get("sha256", "")):
        return None
    return manifest


def load_cached_observation_source_manifest(
    *,
    manifest_path: Path,
    observation_path: Path,
    station: str,
) -> dict[str, Any] | None:
    if not manifest_path.is_file() or not observation_path.is_file():
        return None
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return None
    if (
        manifest.get("verdict") != "PASS"
        or manifest.get("station") != station
        or manifest.get("terminal_ledger_sha256") != ACCEPTED_NCEI_LEDGER_SHA256
        or manifest.get("selection_policy")
        != "page2_is_station_month_authority_when_ok;five_minute_only_when_page2_month_non_ok_or_missing;page1_excluded"
    ):
        return None
    output = manifest.get("output", {})
    if observation_path.stat().st_size != int(output.get("bytes", -1)):
        return None
    if sha256_file(observation_path) != str(output.get("sha256", "")):
        return None
    return manifest


def build(*, ncei_root: Path, forecast_dataset_root: Path, outcome_root: Path, lav_root: Path, output_dir: Path,
          stations: Iterable[str] = C1_STATIONS, execution_months: Iterable[str] | None = None) -> dict[str, Any]:
    selected_stations = tuple(stations)
    if not selected_stations or any(station not in C1_STATIONS for station in selected_stations):
        raise BuildError("stations must be non-empty subset of corrected C1 stations")
    selected_months = tuple(month_values() if execution_months is None else execution_months)
    if not selected_months or len(set(selected_months)) != len(selected_months):
        raise BuildError("execution months must be a non-empty unique subset")
    if any(month not in set(month_values()) for month in selected_months):
        raise BuildError("execution month is outside frozen Stage-1 surface")
    if tuple(sorted(selected_months)) != selected_months:
        raise BuildError("execution months must be chronologically sorted")
    output_dir.mkdir(parents=True, exist_ok=True)
    prepared = output_dir / "prepared"
    partitions_root = output_dir / "partitions"
    forecast_template = json.loads(FORECAST_TEMPLATE.read_text(encoding="utf-8"))
    incomplete_stations = {
        station for station in selected_stations
        if not station_has_complete_partition_surface(partitions_root, station)
    }
    lav_index_all, lav_source_diagnostics = load_lav_root(
        lav_root,
        set(selected_stations),
        index_stations=incomplete_stations,
    )
    station_summaries: dict[str, Any] = {}
    partition_count = row_count = omitted_label_dates = omitted_label_decisions = 0
    source_gap_count = 0

    for station in selected_stations:
        station_dir = prepared / station
        forecast_path = station_dir / "forecast_records.csv.gz"
        observation_path = station_dir / "observation_records.csv.gz"
        forecast_cycle_cache_root = station_dir / "forecast_cycle_month_cache"
        forecast_source_manifest_path = station_dir / "FORECAST_SOURCE_MANIFEST.json"
        observation_source_manifest_path = station_dir / "OBSERVATION_SOURCE_MANIFEST.json"
        station_dir.mkdir(parents=True, exist_ok=True)
        assembly_config = dict(forecast_template)
        assembly_config.update({"assembly_id": f"full_history_causal_training_panel_v1_{station}", "station": station,
                                "partition_start_month": "2018-07", "partition_end_month": "2026-06",
                                "event_date_start": START_DATE.isoformat(), "event_date_end": END_DATE.isoformat()})
        existing_identities = existing_station_source_identities(partitions_root, station)
        resumed_forecast = (
            resume_forecast_manifest_from_cache(
                station=station,
                forecast_path=forecast_path,
                cache_root=forecast_cycle_cache_root,
                assembly_config=assembly_config,
            )
            if existing_identities is not None else None
        )
        forecast_cycle_cache: dict[str, Any] | None = None
        if resumed_forecast is not None:
            forecast_manifest, forecast_cycle_cache = resumed_forecast
        else:
            cached_forecast_manifest = load_cached_forecast_source_manifest(
                manifest_path=forecast_source_manifest_path,
                forecast_path=forecast_path,
                station=station,
                assembly_config=assembly_config,
            )
            if cached_forecast_manifest is not None:
                forecast_manifest = cached_forecast_manifest
            else:
                try:
                    forecast_manifest = FORECAST_V2.assemble(assembly_config, forecast_dataset_root, forecast_path)
                except FORECAST_V2.AssemblyError as exc:
                    raise BuildError(f"V6 forecast assembly failed for {station}: {exc}") from exc
                MATERIALIZER.write_json_atomic(forecast_source_manifest_path, forecast_manifest)
        observation_manifest = load_cached_observation_source_manifest(
            manifest_path=observation_source_manifest_path,
            observation_path=observation_path,
            station=station,
        )
        if observation_manifest is None:
            observation_manifest = prepare_observation_source(station, ncei_root, observation_path)
            MATERIALIZER.write_json_atomic(observation_source_manifest_path, observation_manifest)
        labels, missing_label_dates, outcome_sha = load_outcome_labels(station, outcome_root)
        omitted_label_dates += len(missing_label_dates)
        omitted_label_decisions += len(missing_label_dates) * len(DECISION_TIMES)
        source_gap_count += len(observation_manifest["source_gaps"])
        config = panel_config_for_station(station)
        expected_dates = inclusive_dates()
        if resumed_forecast is not None:
            assert existing_identities is not None
            forecast_identity = existing_identities["forecast"]
        else:
            forecast_identity = canonical_sha256({"output_sha256": forecast_manifest["output"]["sha256"],
                                                  "checkpoint_sha256": forecast_manifest["checkpoint_sha256"],
                                                  "sources": forecast_manifest["sources"]})
        observation_identity = canonical_sha256({"output_sha256": observation_manifest["output"]["sha256"],
                                                 "terminal_ledger_sha256": ACCEPTED_NCEI_LEDGER_SHA256,
                                                 "selection_policy": observation_manifest["selection_policy"]})
        label_identity = canonical_sha256({"station_file_sha256": outcome_sha, "role": "outcome_only_proxy"})
        if existing_identities is not None:
            if forecast_identity != existing_identities["forecast"]:
                raise BuildError(f"resumed forecast source identity drift: {station}")
            if observation_identity != existing_identities["observations"]:
                raise BuildError(f"resumed observation source identity drift: {station}")
            if label_identity != existing_identities["labels"]:
                raise BuildError(f"resumed label source identity drift: {station}")
        availability_policy = {
            "forecast": "checkpoint-bound V6 configured publication delays",
            "observations": {
                "delay_minutes": 15,
                "certified": False,
                "page2_station_month_authority_when_ok": True,
                "five_minute_station_month_fallback_only_when_page2_non_ok": True,
            },
            "lav": {"delay_minutes": 30, "certified": False},
            "labels": "outcome_only; canonical accepted publication delay after local day end",
        }
        lav_station = {key: value for key, value in lav_index_all.items() if key[0] == station}
        partition_summaries: list[dict[str, Any]] = []
        station_row_count = 0
        observation_month_cache: dict[str, Any] | None = None
        observation_month_cache_root = station_dir / "observation_event_month_cache"
        settlement_rule = MATERIALIZER.load_settlement_rules()[station]
        expected_models = set(str(value) for value in assembly_config["models"])

        def get_forecast_cycle_cache() -> dict[str, Any]:
            nonlocal forecast_cycle_cache
            if forecast_cycle_cache is None:
                forecast_cycle_cache = prepare_forecast_cycle_month_cache(
                    station=station,
                    forecast_path=forecast_path,
                    forecast_manifest=forecast_manifest,
                    cache_root=forecast_cycle_cache_root,
                    expected_models=expected_models,
                )
            return forecast_cycle_cache

        def get_observation_month_cache() -> dict[str, Any]:
            nonlocal observation_month_cache
            if observation_month_cache is None:
                observation_month_cache = prepare_observation_month_cache(
                    station=station,
                    observation_path=observation_path,
                    observation_manifest=observation_manifest,
                    cache_root=observation_month_cache_root,
                )
            return observation_month_cache

        for month in selected_months:
            month_dates = [event_date for event_date in expected_dates if event_date.startswith(month)]
            window_path = station_dir / f"_forecast_window_{month}.forecast-window.gz"

            def rows_for_month() -> Iterable[dict[str, Any]]:
                prepare_forecast_window_from_cycle_cache(
                    station=station,
                    event_dates=month_dates,
                    config=config,
                    settlement_rule=settlement_rule,
                    cache_root=forecast_cycle_cache_root,
                    cache_manifest=get_forecast_cycle_cache(),
                    output_path=window_path,
                )
                try:
                    forecast_index, cycle_times, cycle_names, _ = PANEL_V2.load_forecast_index(
                        window_path, config
                    )
                    observations = load_observation_month_from_cache(
                        station=station,
                        event_month=month,
                        event_dates=month_dates,
                        config=config,
                        cache_root=observation_month_cache_root,
                        cache_manifest=get_observation_month_cache(),
                    )
                    yield from baseline_rows_from_loaded_sources(
                        config,
                        expected_dates=month_dates,
                        labels=labels,
                        forecast_index=forecast_index,
                        cycle_times=cycle_times,
                        cycle_names=cycle_names,
                        observations=observations,
                    )
                finally:
                    window_path.unlink(missing_ok=True)

            manifest, skipped = MATERIALIZER.materialize_partition(
                station=station, month=month, baseline_rows=rows_for_month(), lav_index=lav_station, output_dir=partitions_root,
                source_identities={"forecast": forecast_identity, "observations": observation_identity, "labels": label_identity},
                availability_policy=availability_policy,
            )
            partition_count += 1
            row_count += int(manifest["row_count"])
            station_row_count += int(manifest["row_count"])
            partition_summaries.append({"month": month, "rows": manifest["row_count"], "sha256": manifest["output"]["sha256"], "resume_skip": skipped})
        station_summaries[station] = {
            "forecast": {"sha256": forecast_manifest["output"]["sha256"], "rows": forecast_manifest["forecast_row_count"], "checkpoint_sha256": forecast_manifest["checkpoint_sha256"]},
            "observations": observation_manifest, "outcome_station_file_sha256": outcome_sha,
            "missing_label_date_count": len(missing_label_dates), "missing_label_dates": missing_label_dates,
            "materialized_decision_rows": station_row_count, "partitions": partition_summaries,
        }

    manifest = {
        "schema_version": 1, "panel_id": "full_history_causal_training_panel_v1", "verdict": "PASS",
        "stage": 1, "model_scoring_performed": False, "kalshi_prices_or_payouts_read": False,
        "stations": list(selected_stations), "event_date_start": START_DATE.isoformat(), "event_date_end": END_DATE.isoformat(),
        "partition_count": partition_count, "materialized_row_count": row_count,
        "missing_label_station_date_count": omitted_label_dates, "omitted_missing_label_decisions": True,
        "missing_label_decision_count": omitted_label_decisions,
        "observation_source_gap_count": source_gap_count, "observation_gap_policy": "explicit_no_imputation",
        "page1_excluded": True, "station_summaries": station_summaries,
        "execution_months": list(selected_months),
        "lav_source_diagnostics": lav_source_diagnostics,
        "lav_legacy_record_policy": (
            "exact C1 requires HH30 model initialization; preserved legacy HH00-model/HH30-archive "
            "records remain source evidence but are intentionally treated as missing C1 LAV"
        ),
    }
    manifest_path = output_dir / "PANEL_MANIFEST.json"
    MATERIALIZER.write_json_atomic(manifest_path, manifest)
    coverage = {
        "schema_version": 1,
        "panel_id": manifest["panel_id"],
        "event_date_start": manifest["event_date_start"],
        "event_date_end": manifest["event_date_end"],
        "station_count": len(selected_stations),
        "partition_count": partition_count,
        "materialized_row_count": row_count,
        "missing_label_station_date_count": omitted_label_dates,
        "missing_label_decision_count": omitted_label_decisions,
        "observation_source_gap_count": source_gap_count,
        "observation_gap_policy": "explicit_no_imputation",
        "page2_station_month_authority_when_ok": True,
        "five_minute_station_month_fallback_only_when_page2_non_ok": True,
        "page1_excluded": True,
        "model_scoring_performed": False,
    }
    MATERIALIZER.write_json_atomic(output_dir / "COVERAGE_SUMMARY.json", coverage)
    return manifest


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ncei-root", type=Path, required=True)
    parser.add_argument("--forecast-dataset-root", type=Path, required=True)
    parser.add_argument("--outcome-root", type=Path, required=True)
    parser.add_argument("--lav-root", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--stations", default=",".join(C1_STATIONS), help="comma-separated corrected C1 station subset")
    parser.add_argument("--month-start", help="optional first YYYY-MM execution month within the frozen surface")
    parser.add_argument("--month-end", help="optional last YYYY-MM execution month within the frozen surface")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    try:
        stations = tuple(value.strip().upper() for value in args.stations.split(",") if value.strip())
        execution_months = execution_month_values(args.month_start, args.month_end)
        manifest = build(ncei_root=args.ncei_root, forecast_dataset_root=args.forecast_dataset_root,
                         outcome_root=args.outcome_root, lav_root=args.lav_root, output_dir=args.output_dir,
                         stations=stations, execution_months=execution_months)
    except (OSError, KeyError, ValueError, json.JSONDecodeError, BuildError, MATERIALIZER.MaterializationError, PANEL_V2.PanelBuildError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    print(json.dumps({"verdict": manifest["verdict"], "partition_count": manifest["partition_count"],
                      "materialized_row_count": manifest["materialized_row_count"], "output_dir": args.output_dir.as_posix()}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
