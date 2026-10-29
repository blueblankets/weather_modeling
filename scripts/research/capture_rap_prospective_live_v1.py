"""Capture prospective hourly RAP Grid-130 temperature runs with local receipts.

This is a source-only collector. It stores decoded station trajectories and
source identities, never labels, market data, or model scores.
"""
from __future__ import annotations

import argparse
import gzip
import json
import os
import shutil
import sys
import threading
import time
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterator

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts" / "research"))

import collect_gefs_operational_every_cycle_v1 as network  # noqa: E402
import collect_rap_aws_grid130_every_cycle_v1 as rap  # noqa: E402
import intraday_data_quality as quality  # noqa: E402
import noaa_backfill_resume as resume  # noqa: E402
import rap_text_index  # noqa: E402

DEFAULT_CONFIG = ROOT / "configs/rap_grid130_prospective_capture_v1.json"
DEFAULT_STATIONS = ROOT / "configs/rap_grid130_prospective_stations_v1.json"
DEFAULT_LEAD_CONFIG = ROOT / "configs/rap_ncei_inventory_v1.json"
DEFAULT_OUTPUT = ROOT / "data/raw/rap_grid130_prospective_capture_v1"
RUNNER_SHA256 = quality.file_sha256(Path(__file__))


def parse_cycle(value: str) -> datetime:
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        raise ValueError("cycle must include an explicit UTC offset")
    parsed = parsed.astimezone(timezone.utc)
    if any((parsed.minute, parsed.second, parsed.microsecond)):
        raise ValueError("cycle must be an exact UTC hour")
    return parsed


def cycle_schedule(start: datetime, end_exclusive: datetime) -> list[datetime]:
    """Return the deterministic hourly UTC cycle schedule [start, end)."""
    if start.tzinfo is None or end_exclusive.tzinfo is None:
        raise ValueError("cycle schedule timestamps must be timezone-aware")
    start = start.astimezone(timezone.utc)
    end_exclusive = end_exclusive.astimezone(timezone.utc)
    if any((start.minute, start.second, start.microsecond)):
        raise ValueError("start must be an exact UTC hour")
    if any((end_exclusive.minute, end_exclusive.second, end_exclusive.microsecond)):
        raise ValueError("end-exclusive must be an exact UTC hour")
    if end_exclusive <= start:
        raise ValueError("end-exclusive must follow start")
    count_seconds = (end_exclusive - start).total_seconds()
    if count_seconds % 3600:
        raise ValueError("cycle schedule duration must be whole UTC hours")
    count = int(count_seconds // 3600)
    if count > 24 * 366:
        raise ValueError("capture window exceeds the 366-day safety bound")
    return [start + timedelta(hours=offset) for offset in range(count)]


def index_object_key(config: dict[str, Any], cycle: datetime, lead: int) -> str:
    if lead < 0:
        raise ValueError("forecast lead must be nonnegative")
    return (
        f"rap.{cycle:%Y%m%d}/rap.t{cycle:%H}z."
        f"{config['source']['product']}f{lead:02d}.grib2.idx"
    )


class RequestRateGate:
    """Limit request start times across preflight and worker threads."""

    def __init__(self, interval_seconds: float) -> None:
        if interval_seconds < 0:
            raise ValueError("request interval cannot be negative")
        self.interval_seconds = interval_seconds
        self._lock = threading.Lock()
        self._next_start = 0.0

    def wait(self) -> None:
        with self._lock:
            now = time.monotonic()
            delay = max(0.0, self._next_start - now)
            self._next_start = max(now, self._next_start) + self.interval_seconds
        if delay > 0:
            time.sleep(delay)


def install_rate_gate(interval_seconds: float) -> None:
    """Install a process-wide rate gate on the shared NOAA request helpers."""
    gate = RequestRateGate(interval_seconds)
    fetch_index = network.fetch_index
    fetch_range = network.fetch_range

    def limited_index(*args: Any, **kwargs: Any) -> Any:
        gate.wait()
        return fetch_index(*args, **kwargs)

    def limited_range(*args: Any, **kwargs: Any) -> Any:
        gate.wait()
        return fetch_range(*args, **kwargs)

    network.fetch_index = limited_index
    network.fetch_range = limited_range


@contextmanager
def single_instance_lock(path: Path) -> Iterator[None]:
    """Hold an OS-released single-instance lock for this output directory."""
    path.parent.mkdir(parents=True, exist_ok=True)
    handle = path.open("a+b")
    try:
        handle.seek(0, os.SEEK_END)
        if handle.tell() == 0:
            handle.write(b"\0")
            handle.flush()
        handle.seek(0)
        if os.name == "nt":
            import msvcrt

            try:
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            except OSError as exc:
                raise RuntimeError(
                    f"another RAP capture process holds {path}"
                ) from exc
            unlock = lambda: msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            import fcntl

            try:
                fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError as exc:
                raise RuntimeError(
                    f"another RAP capture process holds {path}"
                ) from exc
            unlock = lambda: fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
        try:
            yield
        finally:
            unlock()
    finally:
        handle.close()


def source_index_url(config: dict[str, Any], object_key: str) -> str:
    return f"{str(config['source']['base_url']).rstrip('/')}/{object_key}"


def preflight_cycle(
    config: dict[str, Any],
    cycle: datetime,
    max_lead: int,
) -> dict[str, Any]:
    """Validate each lead's current index and build the collector plan."""
    rows: list[dict[str, Any]] = []
    for lead in range(max_lead + 1):
        key = index_object_key(config, cycle, lead)
        index = network.fetch_index(config, source_index_url(config, key))
        try:
            rap_text_index.select_tmp2m(index.payload, cycle, lead)
        except rap_text_index.TextIndexError as exc:
            raise rap.CollectionFailure(
                "index_selection_failed", f"f{lead:02d}:{exc}"
            ) from exc
        rows.append(
            {
                "forecast_hour": lead,
                "index_object_key": key,
                "source_etag": index.etag.strip('"'),
                "index_object_bytes": index.content_length,
                "source_last_modified_utc": index.last_modified_utc,
                "index_payload_sha256": index.payload_sha256,
                "index_local_receipt_utc": index.accessed_at_utc,
            }
        )
    return {
        "cycle_utc": quality.iso_utc(cycle),
        "expected_forecast_hours": list(range(max_lead + 1)),
        "aws_indices": rows,
    }


def probe_complete_lead(
    config: dict[str, Any], cycle: datetime, max_lead: int
) -> dict[str, Any]:
    """Probe f21 so incomplete cycles do not trigger a full index sweep."""
    key = index_object_key(config, cycle, max_lead)
    index = network.fetch_index(config, source_index_url(config, key))
    try:
        selected = rap_text_index.select_tmp2m(index.payload, cycle, max_lead)
    except rap_text_index.TextIndexError as exc:
        raise rap.CollectionFailure(
            "index_selection_failed", f"f{max_lead:02d}:{exc}"
        ) from exc
    return {
        "index_url": index.url,
        "index_etag": index.etag,
        "index_last_modified_utc": index.last_modified_utc,
        "index_payload_sha256": index.payload_sha256,
        "local_receipt_utc": index.accessed_at_utc,
        "selected_line": selected.line,
        "selected_range": f"{selected.start}-{selected.end}",
    }


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    rows: list[dict[str, Any]] = []
    with path.open("r", encoding="utf-8") as handle:
        for line in handle:
            if line.strip():
                value = json.loads(line)
                if isinstance(value, dict):
                    rows.append(value)
    return rows


def finalized_cycles(
    output_dir: Path,
    terminal_path: Path,
    config: dict[str, Any],
    stations: dict[str, Any],
    window_start: datetime,
    window_end: datetime,
) -> dict[str, dict[str, Any]]:
    expected_config_hash = quality.object_sha256(config)
    expected_station_hash = quality.object_sha256(stations)
    finalized: dict[str, dict[str, Any]] = {}
    for row in read_jsonl(terminal_path):
        cycle_text = str(row.get("model_cycle_utc") or "")
        if not cycle_text:
            continue
        if (
            row.get("config_canonical_sha256") != expected_config_hash
            or row.get("station_catalog_canonical_sha256") != expected_station_hash
        ):
            continue
        status = row.get("status")
        same_window = (
            row.get("capture_window_start_utc") == quality.iso_utc(window_start)
            and row.get("capture_window_end_exclusive_utc")
            == quality.iso_utc(window_end)
        )
        if status == "ok":
            if resume.stored_artifact_matches(row, output_dir):
                finalized[cycle_text] = row
            else:
                finalized.pop(cycle_text, None)
        elif status == "window_expired" and same_window:
            finalized[cycle_text] = row
        else:
            finalized.pop(cycle_text, None)
    return finalized


def recover_orphan_artifact(
    output_dir: Path,
    cycle: datetime,
    config: dict[str, Any],
    stations: dict[str, Any],
    window_start: datetime,
    window_end: datetime,
) -> dict[str, Any] | None:
    """Recover an atomically finalized run if a crash preceded ledger append."""
    relative = Path("runs") / cycle.strftime("%Y/%m/%d")
    run_dir = output_dir / relative
    if not run_dir.is_dir():
        return None
    cycle_prefix = f"rap_{cycle:%Y%m%d%H}."
    for path in sorted(run_dir.glob(f"{cycle_prefix}*.json.gz")):
        try:
            compressed = path.read_bytes()
            payload = gzip.decompress(compressed)
            record = json.loads(payload.decode("ascii"))
        except (OSError, ValueError, gzip.BadGzipFile, json.JSONDecodeError):
            continue
        digest = quality.bytes_sha256(payload)
        if (
            record.get("model_cycle_utc") != quality.iso_utc(cycle)
            or record.get("config_canonical_sha256") != quality.object_sha256(config)
            or record.get("station_catalog_canonical_sha256")
            != quality.object_sha256(stations)
            or quality.canonical_json_bytes(record) != payload
            or path.name != f"{cycle_prefix}{digest}.json.gz"
        ):
            continue
        row = rap.terminal_base(config, stations, cycle, "ok", "")
        row.update(
            {
                "forecast_length": len(record.get("forecast_hours", [])),
                "station_count": len(record.get("stations", [])),
                "stored_object_path": (relative / path.name).as_posix(),
                "stored_object_bytes": len(compressed),
                "stored_object_sha256": quality.bytes_sha256(compressed),
                "run_record_sha256": digest,
                "runner_sha256": RUNNER_SHA256,
                "capture_window_start_utc": quality.iso_utc(window_start),
                "capture_window_end_exclusive_utc": quality.iso_utc(window_end),
                "recovered_after_atomic_write": True,
            }
        )
        return row
    return None


def append_event(path: Path, row: dict[str, Any]) -> None:
    row.setdefault("schema_version", 1)
    row.setdefault("runner_sha256", RUNNER_SHA256)
    quality.append_jsonl(path, [row])


def record_attempt(
    attempts_path: Path,
    cycle: datetime,
    status: str,
    reason: str,
    probe: dict[str, Any] | None = None,
) -> None:
    row: dict[str, Any] = {
        "model_cycle_utc": quality.iso_utc(cycle),
        "attempted_at_utc": quality.iso_utc(quality.utc_now()),
        "status": status,
        "reason": reason,
    }
    if probe:
        row["complete_lead_probe"] = probe
    append_event(attempts_path, row)


def capture_cycle_attempt(
    config: dict[str, Any],
    stations: dict[str, Any],
    output_dir: Path,
    attempts_path: Path,
    cycle: datetime,
    max_lead: int,
    window_start: datetime,
    window_end: datetime,
) -> dict[str, Any] | None:
    probe: dict[str, Any] | None = None
    try:
        probe = probe_complete_lead(config, cycle, max_lead)
        plan = preflight_cycle(config, cycle, max_lead)
    except network.CollectionFailure as exc:
        prefix = "waiting" if exc.status == "source_not_listed" else "retryable"
        record_attempt(attempts_path, cycle, f"{prefix}_{exc.status}", exc.reason, probe)
        return None
    except rap.CollectionFailure as exc:
        record_attempt(attempts_path, cycle, f"retryable_{exc.status}", exc.reason, probe)
        return None
    except Exception as exc:
        record_attempt(
            attempts_path,
            cycle,
            "retryable_preflight_error",
            f"{type(exc).__name__}:{exc}",
            probe,
        )
        return None

    row = rap.collect_cycle(config, stations, output_dir, plan)
    if row.get("status") != "ok":
        record_attempt(
            attempts_path,
            cycle,
            f"retryable_{row.get('status', 'unknown')}",
            str(row.get("missing_reason") or "collector_did_not_accept_cycle"),
            probe,
        )
        return None
    row.update(
        {
            "runner_sha256": RUNNER_SHA256,
            "capture_window_start_utc": quality.iso_utc(window_start),
            "capture_window_end_exclusive_utc": quality.iso_utc(window_end),
            "readiness_probe": probe,
        }
    )
    return row


def write_progress(
    output_dir: Path,
    schedule: list[datetime],
    finalized: dict[str, dict[str, Any]],
    window_start: datetime,
    window_end: datetime,
    runner_state: str,
) -> dict[str, Any]:
    counts: dict[str, int] = {}
    for row in finalized.values():
        status = str(row.get("status") or "unknown")
        counts[status] = counts.get(status, 0) + 1
    pending = [
        quality.iso_utc(cycle)
        for cycle in schedule
        if quality.iso_utc(cycle) not in finalized
    ]
    progress = {
        "schema_version": 1,
        "collection_id": "rap_grid130_prospective_capture_v1",
        "generated_at_utc": quality.iso_utc(quality.utc_now()),
        "runner_state": runner_state,
        "window_start_utc": quality.iso_utc(window_start),
        "window_end_exclusive_utc": quality.iso_utc(window_end),
        "expected_cycle_count": len(schedule),
        "finalized_cycle_count": len(finalized),
        "finalized_status_counts": counts,
        "pending_cycle_count": len(pending),
        "pending_cycles_utc": pending,
        "coverage_complete": not pending,
        "runner_sha256": RUNNER_SHA256,
    }
    quality.atomic_write_json(output_dir / "progress.json", progress)
    return progress


def mark_expired(
    config: dict[str, Any],
    stations: dict[str, Any],
    cycle: datetime,
    output_dir: Path,
    terminal_path: Path,
    window_start: datetime,
    window_end: datetime,
) -> dict[str, Any]:
    row = rap.terminal_base(
        config,
        stations,
        cycle,
        "window_expired",
        "complete_cycle_not_collected_within_configured_lag_window",
    )
    row.update(
        {
            "runner_sha256": RUNNER_SHA256,
            "capture_window_start_utc": quality.iso_utc(window_start),
            "capture_window_end_exclusive_utc": quality.iso_utc(window_end),
            "closed_at_utc": quality.iso_utc(quality.utc_now()),
        }
    )
    append_event(terminal_path, row)
    return row


def consecutive_expired_at_tail(
    schedule: list[datetime],
    finalized: dict[str, dict[str, Any]],
    asof: datetime,
) -> int:
    count = 0
    due = [cycle for cycle in schedule if cycle <= asof]
    for cycle in reversed(due):
        row = finalized.get(quality.iso_utc(cycle))
        if not row:
            break
        if row.get("status") != "window_expired":
            break
        count += 1
    return count


def run_window(args: argparse.Namespace) -> int:
    config = quality.load_json(args.config.resolve())
    station_doc = quality.load_json(args.station_catalog.resolve())
    stations = station_doc["stations"]
    expected_stations = tuple(config["capture_scope"]["stations"])
    if tuple(station_doc["station_ids"]) != expected_stations:
        raise ValueError("station catalog IDs differ from capture config")
    if set(stations) != set(expected_stations):
        raise ValueError("station catalog station IDs differ from capture config")
    max_lead = int(config["forecast_lead_policy"]["standard_max_forecast_hour"])
    if max_lead != 21:
        raise ValueError("prospective capture is frozen to standard RAP f00-f21")

    if args.once:
        if not args.cycle:
            raise ValueError("--once requires --cycle")
        cycle = parse_cycle(args.cycle)
        window_start = cycle
        window_end = cycle + timedelta(hours=1)
        schedule = [cycle]
    else:
        if not args.start_cycle or not args.end_exclusive_cycle:
            raise ValueError("window mode requires --start-cycle and --end-exclusive-cycle")
        window_start = parse_cycle(args.start_cycle)
        window_end = parse_cycle(args.end_exclusive_cycle)
        schedule = cycle_schedule(window_start, window_end)
        if not schedule:
            raise ValueError("capture window has no cycles")
    if args.once and cycle_schedule(window_start, window_end) != schedule:
        raise ValueError("single-cycle schedule is not exact")

    poll_seconds = float(args.poll_seconds or config["network"]["poll_interval_seconds"])
    max_lag_hours = float(args.max_lag_hours or config["network"]["max_cycle_lag_hours"])
    max_consecutive_expired = int(
        args.max_consecutive_expired
        or config["network"]["max_consecutive_expired_cycles"]
    )
    min_request_interval = float(
        args.min_request_interval
        if args.min_request_interval is not None
        else config["network"]["min_request_interval_seconds"]
    )
    if poll_seconds <= 0 or max_lag_hours <= 0 or max_consecutive_expired <= 0:
        raise ValueError("poll and expiry limits must be positive")
    if min_request_interval < 0:
        raise ValueError("request interval cannot be negative")

    output_dir = args.output_dir.resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    free_bytes = int(shutil.disk_usage(output_dir).free)
    per_cycle_cap = int(config["quality_contract"]["max_compressed_run_bytes"])
    projected_cap = len(schedule) * per_cycle_cap
    if free_bytes < projected_cap + 1_000_000_000:
        raise RuntimeError(
            f"insufficient free space: {free_bytes} < projected cap plus 1 GB"
        )

    manifest = {
        "schema_version": 1,
        "collection_id": config["collection_id"],
        "created_at_utc": quality.iso_utc(quality.utc_now()),
        "window_start_utc": quality.iso_utc(window_start),
        "window_end_exclusive_utc": quality.iso_utc(window_end),
        "expected_cycle_count": len(schedule),
        "forecast_hours": list(range(max_lead + 1)),
        "source_base_url": config["source"]["base_url"],
        "source_product": config["source"]["product"],
        "source_grid": config["source"]["grid"],
        "field": "TMP:2 m above ground",
        "effective_config_sha256": quality.object_sha256(config),
        "config_file_sha256": quality.file_sha256(args.config.resolve()),
        "station_catalog_file_sha256": quality.file_sha256(
            args.station_catalog.resolve()
        ),
        "station_catalog_sha256": quality.object_sha256(stations),
        "lead_policy_file_sha256": quality.file_sha256(args.lead_config.resolve()),
        "runner_sha256": RUNNER_SHA256,
        "rap_cycle_collector_sha256": quality.file_sha256(
            ROOT / "scripts/research/collect_rap_aws_grid130_every_cycle_v1.py"
        ),
        "index_parser_sha256": quality.file_sha256(
            ROOT / "scripts/research/rap_text_index.py"
        ),
        "request_min_start_interval_seconds": min_request_interval,
        "max_concurrent_range_workers": int(config["network"]["lead_worker_count"]),
        "poll_interval_seconds": poll_seconds,
        "max_cycle_lag_hours": max_lag_hours,
        "maximum_compressed_run_bytes": per_cycle_cap,
        "projected_compressed_storage_upper_bound_bytes": projected_cap,
        "configured_request_start_interval_seconds": min_request_interval,
        "configured_request_attempts_per_helper_call": int(
            config["network"]["request_attempts"]
        ),
        "maximum_pending_cycle_poll_probes_per_cycle": int(
            max_lag_hours * 3600 // poll_seconds
        )
        + 1,
        "collector_note": (
            "A complete cycle uses one readiness probe, one 22-lead index "
            "preflight, then the existing collector's index recheck plus "
            "22 selected range requests. Retries use the configured bounded "
            "attempt count and interval gate."
        ),
        "free_disk_bytes_at_start": free_bytes,
        "raw_grib_retained": False,
        "market_data_labels_payouts_or_scores_used": False,
        "november_3_operational_status_gate": (
            "Must verify current public RAP product route after the scheduled "
            "RRFS implementation; current NWS notices do not certify RAP continuation."
        ),
    }
    manifest_path = output_dir / "capture_manifest.json"
    if manifest_path.exists():
        prior = quality.load_json(manifest_path)
        for key in (
            "collection_id",
            "window_start_utc",
            "window_end_exclusive_utc",
            "effective_config_sha256",
            "station_catalog_sha256",
            "runner_sha256",
        ):
            if prior.get(key) != manifest.get(key):
                raise RuntimeError(
                    f"capture manifest mismatch for {key}; use a new output directory"
                )
    else:
        quality.atomic_write_json(manifest_path, manifest)

    terminal_path = output_dir / "terminal.jsonl"
    attempts_path = output_dir / "attempts.jsonl"
    completed = finalized_cycles(
        output_dir,
        terminal_path,
        config,
        stations,
        window_start,
        window_end,
    )
    install_rate_gate(min_request_interval)

    if args.once:
        cycle = schedule[0]
        cycle_key = quality.iso_utc(cycle)
        if cycle_key not in completed:
            recovered = recover_orphan_artifact(
                output_dir, cycle, config, stations, window_start, window_end
            )
            if recovered:
                append_event(terminal_path, recovered)
                completed[cycle_key] = recovered
            else:
                row = capture_cycle_attempt(
                    config,
                    stations,
                    output_dir,
                    attempts_path,
                    cycle,
                    max_lead,
                    window_start,
                    window_end,
                )
                if row:
                    append_event(terminal_path, row)
                    completed[cycle_key] = row
        progress = write_progress(
            output_dir, schedule, completed, window_start, window_end, "single_cycle_complete"
        )
        print(json.dumps(progress, sort_keys=True))
        return 0 if completed.get(cycle_key, {}).get("status") == "ok" else 2

    while True:
        now = quality.utc_now()
        for cycle in schedule:
            key = quality.iso_utc(cycle)
            if key in completed or cycle > now:
                continue
            age_hours = (now - cycle).total_seconds() / 3600.0
            if age_hours >= max_lag_hours:
                row = mark_expired(
                    config,
                    stations,
                    cycle,
                    output_dir,
                    terminal_path,
                    window_start,
                    window_end,
                )
                completed[key] = row
                continue
            row = capture_cycle_attempt(
                config,
                stations,
                output_dir,
                attempts_path,
                cycle,
                max_lead,
                window_start,
                window_end,
            )
            if row:
                append_event(terminal_path, row)
                completed[key] = row

        consecutive_expired = consecutive_expired_at_tail(
            schedule, completed, quality.utc_now()
        )
        if len(completed) == len(schedule):
            state = "complete"
        elif consecutive_expired >= max_consecutive_expired:
            state = "paused_after_consecutive_missing_cycles"
        else:
            state = "running"
        progress = write_progress(
            output_dir, schedule, completed, window_start, window_end, state
        )
        print(json.dumps(progress, sort_keys=True), flush=True)
        if state != "running":
            return 0 if state == "complete" else 3

        next_cycle = next(
            (cycle for cycle in schedule if quality.iso_utc(cycle) not in completed),
            None,
        )
        if next_cycle is None:
            return 0
        seconds_to_start = max(0.0, (next_cycle - quality.utc_now()).total_seconds())
        time.sleep(min(poll_seconds, seconds_to_start) if seconds_to_start > 0 else poll_seconds)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument("--station-catalog", type=Path, default=DEFAULT_STATIONS)
    parser.add_argument("--lead-config", type=Path, default=DEFAULT_LEAD_CONFIG)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--cycle")
    parser.add_argument("--once", action="store_true")
    parser.add_argument("--start-cycle")
    parser.add_argument("--end-exclusive-cycle")
    parser.add_argument("--poll-seconds", type=float)
    parser.add_argument("--max-lag-hours", type=float)
    parser.add_argument("--max-consecutive-expired", type=int)
    parser.add_argument("--min-request-interval", type=float)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    if args.once and (args.start_cycle or args.end_exclusive_cycle):
        raise ValueError("--once cannot be combined with a capture window")
    if not args.once and args.cycle:
        raise ValueError("--cycle requires --once")
    with single_instance_lock(args.output_dir.resolve() / ".capture.lock"):
        return run_window(args)


if __name__ == "__main__":
    raise SystemExit(main())
