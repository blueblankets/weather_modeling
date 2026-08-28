"""Retry only the source gaps named by the reviewed V6 remediation package.

The runner is deliberately append-only and resumable.  It verifies every retry
manifest against the remediation build manifest, deduplicates shared HRRR
metadata probes, and invokes a full collector only when the failed source is
currently available (or when the old failure can only be tested by decoding).
It never reads a date range or schedules a previously successful cycle.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


ROOT = Path(__file__).resolve().parents[2]
DEFAULT_REMEDIATION = (
    ROOT
    / "reports/research/intraday_probability_forecast_adapter_v6/"
    "source_remediation_v1"
)
DEFAULT_REMEDIATION_CONFIG = (
    ROOT / "configs/intraday_probability_forecast_source_remediation_v1.json"
)
DEFAULT_OUTPUT = (
    ROOT / "data/raw/intraday_probability_source_gap_retries_v1"
)
UTC = timezone.utc
MAX_PROBE_BYTES = 2 * 1024 * 1024

FAMILY_SPECS = {
    "gefs_operational_v1": {
        "collector": "collect_gefs_operational_every_cycle_v1.py",
        "config": "gefs_operational_every_cycle_v1.json",
        "lineage_catalog_field": "station_catalog_canonical_sha256",
    },
    "gfs_gdex_v1": {
        "collector": "collect_gfs_gdex_every_cycle_v1.py",
        "config": "gfs_gdex_every_cycle_v1.json",
        "lineage_catalog_field": "station_catalog_canonical_sha256",
    },
    "hrrr_temp_v1": {
        "collector": "collect_hrrr_zarr_every_cycle_v1.py",
        "config": "hrrr_zarr_every_cycle_v1.json",
        "lineage_catalog_field": "grid_map_canonical_sha256",
    },
    "hrrr_supp_v1": {
        "collector": "collect_hrrr_zarr_supplemental_variables_v1.py",
        "config": "hrrr_zarr_supplemental_variables_v1.json",
        "lineage_catalog_field": "grid_map_canonical_sha256",
    },
}


class RetryError(ValueError):
    pass


def canonical(value: Any) -> bytes:
    return (
        json.dumps(
            value, sort_keys=True, separators=(",", ":"), ensure_ascii=True
        )
        + "\n"
    ).encode("ascii")


def sha_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def sha_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def iso_now() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_cycle(value: str) -> datetime:
    try:
        parsed = datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ")
    except ValueError as exc:
        raise RetryError(f"malformed retry cycle: {value!r}") from exc
    return parsed.replace(tzinfo=UTC)


def import_file(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise RetryError(f"cannot import {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def load_jobs(remediation_root: Path, families: list[str]) -> list[dict[str, Any]]:
    build = read_json(remediation_root / "build_manifest.json")
    locked_files = build.get("files", {})
    jobs: list[dict[str, Any]] = []
    identities: set[tuple[str, str]] = set()
    for family in families:
        if family not in FAMILY_SPECS:
            raise RetryError(f"unknown retry family: {family}")
        name = f"retry_manifest_{family}.json"
        path = remediation_root / name
        if locked_files.get(name) != sha_file(path):
            raise RetryError(f"retry manifest hash mismatch: {name}")
        manifest = read_json(path)
        if manifest.get("family") != family:
            raise RetryError(f"retry manifest family mismatch: {name}")
        family_jobs = manifest.get("jobs")
        if not isinstance(family_jobs, list) or len(family_jobs) != int(
            manifest.get("job_count", -1)
        ):
            raise RetryError(f"retry manifest job count mismatch: {name}")
        for row in family_jobs:
            identity = (family, row.get("cycle_utc"))
            if identity in identities:
                raise RetryError(f"duplicate retry identity: {identity}")
            if row.get("family") != family:
                raise RetryError(f"job family mismatch: {identity}")
            parse_cycle(row.get("cycle_utc", ""))
            if sha_bytes(canonical(row)) == "":  # pragma: no cover
                raise AssertionError("unreachable")
            identities.add(identity)
            jobs.append(row)
    return sorted(jobs, key=lambda row: (row["family"], row["cycle_utc"]))


def load_source_url_builder():
    path = (
        ROOT
        / "scripts/research/"
        "build_intraday_probability_forecast_source_remediation_v1.py"
    )
    return import_file("source_remediation_retry_dependency", path).source_url


def validate_reviewed_package(remediation_root: Path) -> None:
    path = (
        ROOT
        / "scripts/research/"
        "validate_intraday_probability_forecast_source_remediation_v1.py"
    )
    validator = import_file("source_remediation_retry_validator", path)
    result = validator.validate(DEFAULT_REMEDIATION_CONFIG, remediation_root)
    if result.get("status") != "PASS":
        raise RetryError(
            "reviewed remediation package failed independent validation: "
            + "; ".join(result.get("errors", []))
        )


def probe_key(spec: tuple[str | None, str | None, dict[str, str] | None]):
    url, method, headers = spec
    if not url:
        return None
    return method, url, tuple(sorted((headers or {}).items()))


def probe_source(
    key: tuple[str, str, tuple[tuple[str, str], ...]],
) -> dict[str, Any]:
    method, url, header_items = key
    requested_at = iso_now()
    headers = {
        **dict(header_items),
        "Accept-Encoding": "identity",
        "User-Agent": "kalshi-weather-research/targeted-retry-v1",
    }
    request = Request(url, method=method, headers=headers)
    payload = b""
    error = ""
    try:
        with urlopen(request, timeout=45) as response:
            status = int(getattr(response, "status", response.getcode()))
            if method == "GET":
                payload = response.read(MAX_PROBE_BYTES + 1)
                if len(payload) > MAX_PROBE_BYTES:
                    raise RetryError(f"probe exceeded {MAX_PROBE_BYTES} bytes")
            response_headers = response.headers
    except HTTPError as exc:
        status = int(exc.code)
        response_headers = exc.headers
    except (URLError, TimeoutError, OSError) as exc:
        status = None
        response_headers = {}
        error = f"{type(exc).__name__}:{exc}"
    return {
        "method": method,
        "requested_url": url,
        "request_headers": dict(header_items),
        "requested_at_utc": requested_at,
        "response_at_utc": iso_now(),
        "response_status": status,
        "available": status in (200, 206),
        "bytes_read": len(payload),
        "payload_sha256": sha_bytes(payload) if payload else "",
        "identity_headers": {
            name: response_headers.get(name, "")
            for name in (
                "ETag",
                "Last-Modified",
                "Content-Length",
                "Content-Range",
                "Accept-Ranges",
            )
        },
        "error": error,
    }


def atomic_write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(
        f".{path.name}.{os.getpid()}.{threading.get_ident()}.tmp"
    )
    temporary.write_bytes(canonical(value))
    try:
        for attempt in range(8):
            try:
                temporary.replace(path)
                return
            except PermissionError:
                if attempt == 7:
                    raise
                time.sleep(0.125 * (attempt + 1))
    finally:
        if temporary.exists():
            temporary.unlink()


def append_jsonl(path: Path, value: Any, lock: threading.Lock) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with lock:
        with path.open("ab") as handle:
            handle.write(canonical(value))
            handle.flush()


def latest_attempts(path: Path) -> dict[tuple[str, str], dict[str, Any]]:
    latest: dict[tuple[str, str], dict[str, Any]] = {}
    if not path.is_file():
        return latest
    with path.open(encoding="utf-8") as handle:
        for line_number, line in enumerate(handle, 1):
            if not line.strip():
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError as exc:
                raise RetryError(
                    f"malformed retry checkpoint at line {line_number}"
                ) from exc
            latest[(row.get("family"), row.get("cycle_utc"))] = row
    return latest


def verify_collector_lineage(
    family: str, jobs: list[dict[str, Any]], module: Any, config: dict[str, Any]
) -> None:
    collector_hash = sha_file(Path(module.__file__).resolve())
    config_hash = module.quality.object_sha256(config)
    for job in jobs:
        lineage = job["lineage"]
        if lineage.get("collector_sha256") != collector_hash:
            raise RetryError(f"{family} collector drift at {job['cycle_utc']}")
        if lineage.get("config_canonical_sha256") != config_hash:
            raise RetryError(f"{family} config drift at {job['cycle_utc']}")


def load_family_runtime(
    family: str,
    jobs: list[dict[str, Any]],
    hrrr_unconsolidated_fallback: bool = False,
    gfs_aws_fallback: bool = False,
    hrrr_grib_fallback: bool = False,
    hrrr_grib_mirror_fallback: bool = False,
) -> dict[str, Any]:
    spec = FAMILY_SPECS[family]
    module = import_file(
        f"targeted_retry_{family}",
        ROOT / "scripts/research" / spec["collector"],
    )
    config = read_json(ROOT / "configs" / spec["config"])
    verify_collector_lineage(family, jobs, module, config)
    station_catalog_doc = read_json(ROOT / config["station_catalog_source"])
    station_catalog = station_catalog_doc.get("stations", station_catalog_doc)
    runtime = {
        "module": module,
        "config": config,
        "station_catalog": station_catalog,
        "station_catalog_doc": station_catalog_doc,
    }
    if family.startswith("hrrr_"):
        grid_map = read_json(ROOT / config["grid_map_source"])
        runtime["grid_map"] = grid_map
        current_grid_hash = module.quality.object_sha256(grid_map)
        if any(
            job["lineage"].get("grid_map_canonical_sha256")
            != current_grid_hash
            for job in jobs
        ):
            raise RetryError(f"{family} grid-map drift")
        if hrrr_unconsolidated_fallback:
            runtime["fallback_module"] = import_file(
                "targeted_retry_hrrr_unconsolidated_v2",
                ROOT
                / "scripts/research/"
                "collect_hrrr_zarr_unconsolidated_retry_v2.py",
            )
        if hrrr_grib_fallback:
            runtime["fallback_module"] = import_file(
                "targeted_retry_hrrr_grib_v3",
                ROOT / "scripts/research/collect_hrrr_grib_range_retry_v3.py",
            )
        if hrrr_grib_mirror_fallback:
            runtime["fallback_module"] = import_file(
                "targeted_retry_hrrr_grib_mirror_v4",
                ROOT / "scripts/research/collect_hrrr_grib_mirror_retry_v4.py",
            )
    else:
        current_catalog_hash = module.quality.object_sha256(station_catalog)
        if any(
            job["lineage"].get("station_catalog_canonical_sha256")
            != current_catalog_hash
            for job in jobs
        ):
            raise RetryError(f"{family} station-catalog drift")
        if family == "gfs_gdex_v1" and gfs_aws_fallback:
            runtime["fallback_module"] = import_file(
                "targeted_retry_gfs_aws_v2",
                ROOT / "scripts/research/collect_gfs_aws_range_retry_v2.py",
            )
    return runtime


def collect_job(
    family: str,
    job: dict[str, Any],
    runtime: dict[str, Any],
    output_root: Path,
) -> dict[str, Any]:
    module = runtime["module"]
    cycle = parse_cycle(job["cycle_utc"])
    family_output = output_root / family
    family_output.mkdir(parents=True, exist_ok=True)
    if family in ("gefs_operational_v1", "gfs_gdex_v1"):
        if family == "gfs_gdex_v1" and runtime.get("fallback_module"):
            return runtime["fallback_module"].collect_cycle(
                runtime["config"],
                runtime["station_catalog"],
                family_output,
                cycle,
            )
        return module.collect_cycle(
            runtime["config"],
            runtime["station_catalog"],
            family_output,
            cycle,
        )
    if family == "hrrr_temp_v1":
        if runtime.get("fallback_module"):
            return runtime["fallback_module"].collect_temp_cycle(
                runtime["config"],
                runtime["grid_map"],
                runtime["station_catalog"],
                family_output,
                cycle,
            )
        return module.collect_cycle(
            runtime["config"],
            runtime["grid_map"],
            runtime["station_catalog"],
            family_output,
            cycle,
        )
    if runtime.get("fallback_module"):
        return runtime["fallback_module"].collect_supp_cycle(
            cycle,
            runtime["config"],
            runtime["grid_map"],
            runtime["station_catalog_doc"],
            family_output,
        )
    terminal, relative, payload = module.collect_cycle(
        cycle,
        runtime["config"],
        runtime["grid_map"],
        runtime["station_catalog_doc"],
        family_output,
        stations_to_process=sorted(runtime["station_catalog"]),
    )
    if terminal.get("status") == "ok":
        if not relative or not payload:
            raise RetryError("successful supplemental retry lacks artifact")
        module.quality.atomic_write_bytes(family_output / relative, payload)
    return terminal


def write_summary(
    path: Path,
    jobs: list[dict[str, Any]],
    attempts: dict[tuple[str, str], dict[str, Any]],
) -> dict[str, Any]:
    selected = {
        (job["family"], job["cycle_utc"]): attempts.get(
            (job["family"], job["cycle_utc"])
        )
        for job in jobs
    }
    counts: dict[str, dict[str, int]] = {}
    for (family, _), row in selected.items():
        state = "pending" if row is None else str(row["outcome"])
        counts.setdefault(family, {})[state] = (
            counts.setdefault(family, {}).get(state, 0) + 1
        )
    complete = all(row is not None for row in selected.values())
    summary = {
        "schema_version": 1,
        "generated_at_utc": iso_now(),
        "job_count": len(jobs),
        "completed_job_count": sum(row is not None for row in selected.values()),
        "complete": complete,
        "outcomes_by_family": {
            family: dict(sorted(values.items()))
            for family, values in sorted(counts.items())
        },
        "successful_retry_count": sum(
            row is not None and row["outcome"] == "collector_ok"
            for row in selected.values()
        ),
        "remaining_non_ok_count": sum(
            row is not None and row["outcome"] != "collector_ok"
            for row in selected.values()
        ),
    }
    atomic_write_json(path, summary)
    return summary


def run(
    remediation_root: Path,
    output_root: Path,
    families: list[str],
    probe_workers: int,
    collect_workers: int,
    max_jobs: int = 0,
    probe_only: bool = False,
    validate_package: bool = True,
    hrrr_unconsolidated_fallback: bool = False,
    gfs_aws_fallback: bool = False,
    hrrr_grib_fallback: bool = False,
    hrrr_grib_mirror_fallback: bool = False,
) -> dict[str, Any]:
    if validate_package:
        validate_reviewed_package(remediation_root)
    jobs = load_jobs(remediation_root, families)
    output_root.mkdir(parents=True, exist_ok=True)
    attempts_path = output_root / "retry_attempts.jsonl"
    append_lock = threading.Lock()
    prior = latest_attempts(attempts_path)
    if not probe_only:
        prior = {
            identity: row
            for identity, row in prior.items()
            if row.get("outcome") != "source_available_collection_deferred"
        }
    if hrrr_unconsolidated_fallback:
        if any(not family.startswith("hrrr_") for family in families):
            raise RetryError("unconsolidated fallback is HRRR-only")
        fallback_reasons = {
            "zarr_metadata_lacks_required_arrays",
            "zarr_metadata_lacks_dewpoint_2m_arrays",
        }
        prior = {
            identity: row
            for identity, row in prior.items()
            if (row.get("collector_terminal") or {}).get("missing_reason")
            not in fallback_reasons
        }
    if hrrr_grib_fallback:
        if any(not family.startswith("hrrr_") for family in families):
            raise RetryError("HRRR GRIB fallback is HRRR-only")
        if hrrr_unconsolidated_fallback:
            raise RetryError("HRRR fallbacks must run separately")
        recoverable_reasons = {
            "embedded_model_cycle_mismatch",
            "zarr_forecast_reference_time_mismatches_cycle",
            "zarr_array_shape_or_chunks_mismatch",
            "zarr_array_shape_or_chunks_mismatch:dewpoint_2m",
            "zarr_run_source_returned_http_404",
        }
        fallback_hash = sha_file(
            ROOT / "scripts/research/collect_hrrr_grib_range_retry_v3.py"
        )
        prior = {
            identity: row
            for identity, row in prior.items()
            if not (
                identity[0].startswith("hrrr_")
                and row.get("outcome") == "source_still_unavailable"
            )
            and (row.get("collector_terminal") or {}).get("missing_reason")
            not in recoverable_reasons
            and not (
                (row.get("collector_terminal") or {}).get(
                    "source_recovery_method"
                )
                == "noaa_hrrr_aws_indexed_grib_range_v3"
                and (row.get("collector_terminal") or {}).get("status")
                == "source_request_failed"
            )
            and not (
                (row.get("collector_terminal") or {}).get(
                    "source_recovery_method"
                )
                == "noaa_hrrr_aws_indexed_grib_range_v3"
                and (row.get("collector_terminal") or {}).get(
                    "fallback_collector_sha256"
                )
                != fallback_hash
            )
        }
    if hrrr_grib_mirror_fallback:
        if any(not family.startswith("hrrr_") for family in families):
            raise RetryError("HRRR GRIB mirror fallback is HRRR-only")
        if hrrr_unconsolidated_fallback or hrrr_grib_fallback:
            raise RetryError("HRRR fallbacks must run separately")
        mirror_reasons = {
            "hrrr_grib_forecast_index_set_not_contiguous",
        }
        prior = {
            identity: row
            for identity, row in prior.items()
            if (row.get("collector_terminal") or {}).get("missing_reason")
            not in mirror_reasons
            and not str(
                (row.get("collector_terminal") or {}).get("missing_reason") or ""
            ).startswith("grib_returned_http_404:")
        }
    if gfs_aws_fallback:
        if families != ["gfs_gdex_v1"]:
            raise RetryError("GFS AWS fallback must run for only gfs_gdex_v1")
        fallback_hash = sha_file(
            ROOT / "scripts/research/collect_gfs_aws_range_retry_v2.py"
        )
        prior = {
            identity: row
            for identity, row in prior.items()
            if identity[0] != "gfs_gdex_v1"
            or (
                row.get("outcome") == "collector_ok"
                and not (
                    (row.get("collector_terminal") or {}).get(
                        "source_recovery_method"
                    )
                    == "noaa_gfs_aws_indexed_grib_range_v2"
                    and (row.get("collector_terminal") or {}).get(
                        "fallback_collector_sha256"
                    )
                    != fallback_hash
                )
            )
        }
    job_by_identity = {
        (job["family"], job["cycle_utc"]): job for job in jobs
    }
    for identity, row in prior.items():
        job = job_by_identity.get(identity)
        if job and row.get("retry_job_sha256") != sha_bytes(canonical(job)):
            raise RetryError(f"retry checkpoint job drift: {identity}")

    source_url = load_source_url_builder()
    specs = {
        identity: source_url(job["family"], job)
        for identity, job in job_by_identity.items()
        if identity not in prior
    }
    if max_jobs:
        specs = dict(list(sorted(specs.items()))[:max_jobs])
    unique_keys = {
        probe_key(spec) for spec in specs.values() if probe_key(spec) is not None
    }
    probes: dict[Any, dict[str, Any]] = {}
    with ThreadPoolExecutor(max_workers=max(1, probe_workers)) as executor:
        futures = {executor.submit(probe_source, key): key for key in unique_keys}
        for future in as_completed(futures):
            key = futures[future]
            probes[key] = future.result()

    collectable: dict[str, list[tuple[dict[str, Any], dict[str, Any] | None]]] = {}
    for identity, spec in specs.items():
        job = job_by_identity[identity]
        key = probe_key(spec)
        probe = probes.get(key)
        native_hrrr_fallback = (
            (hrrr_grib_fallback or hrrr_grib_mirror_fallback)
            and job["family"].startswith("hrrr_")
            and not probe_only
        )
        if (
            key is not None
            and not probe["available"]
            and not native_hrrr_fallback
        ):
            outcome = (
                "source_still_unavailable"
                if probe["response_status"] in (404, 410)
                else "probe_failed"
            )
            row = {
                "schema_version": 1,
                "family": job["family"],
                "cycle_utc": job["cycle_utc"],
                "retry_job_sha256": sha_bytes(canonical(job)),
                "prior_final_status": job["final_status"],
                "attempted_at_utc": iso_now(),
                "outcome": outcome,
                "probe": probe,
                "collector_terminal": None,
            }
            append_jsonl(attempts_path, row, append_lock)
            prior[identity] = row
        elif probe_only:
            row = {
                "schema_version": 1,
                "family": job["family"],
                "cycle_utc": job["cycle_utc"],
                "retry_job_sha256": sha_bytes(canonical(job)),
                "prior_final_status": job["final_status"],
                "attempted_at_utc": iso_now(),
                "outcome": "source_available_collection_deferred",
                "probe": probe,
                "collector_terminal": None,
            }
            append_jsonl(attempts_path, row, append_lock)
            prior[identity] = row
        else:
            collectable.setdefault(job["family"], []).append((job, probe))

    for family in families:
        queued = collectable.get(family, [])
        if not queued:
            continue
        runtime = load_family_runtime(
            family,
            [job for job, _ in queued],
            hrrr_unconsolidated_fallback,
            gfs_aws_fallback,
            hrrr_grib_fallback,
            hrrr_grib_mirror_fallback,
        )
        with ThreadPoolExecutor(max_workers=max(1, collect_workers)) as executor:
            futures = {
                executor.submit(
                    collect_job, family, job, runtime, output_root
                ): (job, probe)
                for job, probe in queued
            }
            for future in as_completed(futures):
                job, probe = futures[future]
                error = ""
                try:
                    terminal = future.result()
                    outcome = (
                        "collector_ok"
                        if terminal.get("status") == "ok"
                        else "collector_non_ok"
                    )
                except Exception as exc:  # preserve the rest of the retry set
                    terminal = None
                    outcome = "collector_exception"
                    error = f"{type(exc).__name__}:{exc}"
                row = {
                    "schema_version": 1,
                    "family": family,
                    "cycle_utc": job["cycle_utc"],
                    "retry_job_sha256": sha_bytes(canonical(job)),
                    "prior_final_status": job["final_status"],
                    "attempted_at_utc": iso_now(),
                    "outcome": outcome,
                    "probe": probe,
                    "collector_terminal": terminal,
                    "error": error,
                }
                append_jsonl(attempts_path, row, append_lock)
                prior[(family, job["cycle_utc"])] = row

    return write_summary(output_root / "summary.json", jobs, prior)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--remediation-root", type=Path, default=DEFAULT_REMEDIATION)
    parser.add_argument("--output-root", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument(
        "--families", nargs="+", choices=sorted(FAMILY_SPECS), default=sorted(FAMILY_SPECS)
    )
    parser.add_argument("--probe-workers", type=int, default=24)
    parser.add_argument("--collect-workers", type=int, default=4)
    parser.add_argument("--max-jobs", type=int, default=0)
    parser.add_argument("--probe-only", action="store_true")
    parser.add_argument("--hrrr-unconsolidated-fallback", action="store_true")
    parser.add_argument("--gfs-aws-fallback", action="store_true")
    parser.add_argument("--hrrr-grib-fallback", action="store_true")
    parser.add_argument("--hrrr-grib-mirror-fallback", action="store_true")
    args = parser.parse_args(argv)
    try:
        summary = run(
            args.remediation_root.resolve(),
            args.output_root.resolve(),
            args.families,
            args.probe_workers,
            args.collect_workers,
            args.max_jobs,
            args.probe_only,
            hrrr_unconsolidated_fallback=args.hrrr_unconsolidated_fallback,
            gfs_aws_fallback=args.gfs_aws_fallback,
            hrrr_grib_fallback=args.hrrr_grib_fallback,
            hrrr_grib_mirror_fallback=args.hrrr_grib_mirror_fallback,
        )
    except (RetryError, OSError, json.JSONDecodeError) as exc:
        print(f"FAIL-CLOSED: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(summary, indent=2, sort_keys=True))
    return 0 if summary["complete"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
