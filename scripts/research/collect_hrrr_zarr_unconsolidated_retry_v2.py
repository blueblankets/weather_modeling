"""Recover HRRR cycles whose consolidated Zarr catalog omits live arrays.

This wrapper preserves the V1 collectors' decoding and identity checks.  It
only synthesizes the metadata catalog from the exact direct ``.zarray`` and
``.zattrs`` objects when the reviewed consolidated catalog is incomplete.
Recovered records bind both the V1 collector and this wrapper plus every
direct metadata object's HTTP identity and payload hash.
"""

from __future__ import annotations

import gzip
import importlib.util
import json
import sys
import threading
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[2]
SCRIPT_ROOT = ROOT / "scripts/research"
sys.path.insert(0, str(SCRIPT_ROOT))

import intraday_data_quality as quality  # noqa: E402


def import_file(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise ValueError(f"cannot import {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


TEMP = import_file(
    "hrrr_temp_unconsolidated_base",
    SCRIPT_ROOT / "collect_hrrr_zarr_every_cycle_v1.py",
)
SUPP = import_file(
    "hrrr_supp_unconsolidated_base",
    SCRIPT_ROOT / "collect_hrrr_zarr_supplemental_variables_v1.py",
)
TEMP_BASE_SHA256 = quality.file_sha256(Path(TEMP.__file__).resolve())
SUPP_BASE_SHA256 = quality.file_sha256(Path(SUPP.__file__).resolve())
LINEAGE_LOCK = threading.Lock()
FALLBACK_LINEAGE: dict[tuple[str, str], list[dict[str, Any]]] = {}


def direct_document(module: Any, config: dict[str, Any], url: str):
    source = module.fetch_source(config, url)
    try:
        document = json.loads(source.payload)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise module.CollectionFailure(
            "source_payload_invalid", "direct_zarr_metadata_not_valid_json"
        ) from exc
    if not isinstance(document, dict):
        raise module.CollectionFailure(
            "source_payload_invalid", "direct_zarr_metadata_not_object"
        )
    return document, {
        "source_role": "unconsolidated_zarr_metadata",
        **module.source_lineage(source),
    }


def synthetic_source(module: Any, original: Any, catalog: dict[str, Any]):
    payload = quality.canonical_json_bytes(
        {"zarr_consolidated_format": 1, "metadata": catalog}
    )
    common = {
        "url": original.url + "#unconsolidated-fallback-v2",
        "etag": original.etag,
        "last_modified_utc": original.last_modified_utc,
        "payload_sha256": quality.bytes_sha256(payload),
        "payload": payload,
        "accessed_at_utc": original.accessed_at_utc,
        "http_status": original.http_status,
    }
    if module is TEMP:
        return module.SourceObject(content_length=len(payload), **common)
    return module.SourceObject(bytes=len(payload), **common)


def catalog_paths(config: dict[str, Any], supplemental: bool) -> list[str]:
    if supplemental:
        variables = config["source"]["variables"]
        arrays = []
        for variable in variables:
            group = str(variable["variable_group_path"]).strip("/")
            data = str(variable["data_array_path"]).strip("/")
            arrays.extend((f"{group}/{data}/.zarray", f"{group}/{data}/.zattrs"))
        coordinate_group = str(variables[0]["variable_group_path"]).strip("/")
    else:
        source = config["source"]
        group = str(source["variable_group_path"]).strip("/")
        data = str(source["data_array_path"]).strip("/")
        arrays = (f"{group}/{data}/.zarray", f"{group}/{data}/.zattrs")
        coordinate_group = group
    return [
        *arrays,
        f"{coordinate_group}/forecast_period/.zarray",
        f"{coordinate_group}/forecast_period/.zattrs",
        f"{coordinate_group}/forecast_reference_time/.zarray",
        f"{coordinate_group}/forecast_reference_time/.zattrs",
    ]


def fallback_specification(
    module: Any,
    original_function: Any,
    family: str,
    config: dict[str, Any],
    metadata: Any,
    missing_reason: str,
    supplemental: bool,
):
    try:
        return original_function(config, metadata)
    except module.CollectionFailure as exc:
        detail = getattr(exc, "reason", getattr(exc, "detail", str(exc)))
        if detail != missing_reason:
            raise
    root = metadata.url.rsplit("/.zmetadata", 1)[0]
    catalog = {}
    lineage = []
    for relative in catalog_paths(config, supplemental):
        document, identity = direct_document(
            module, config, f"{root}/{relative}"
        )
        catalog[relative] = document
        identity["catalog_key"] = relative
        lineage.append(identity)
    with LINEAGE_LOCK:
        FALLBACK_LINEAGE[(family, root)] = sorted(
            lineage, key=lambda row: row["catalog_key"]
        )
    return original_function(config, synthetic_source(module, metadata, catalog))


TEMP_METADATA_SPEC = TEMP.metadata_spec
SUPP_METADATA_SPEC = SUPP.metadata_spec


def temp_metadata_spec(config: dict[str, Any], metadata: Any):
    return fallback_specification(
        TEMP,
        TEMP_METADATA_SPEC,
        "hrrr_temp_v1",
        config,
        metadata,
        "zarr_metadata_lacks_required_arrays",
        False,
    )


def supp_metadata_spec(config: dict[str, Any], metadata: Any):
    return fallback_specification(
        SUPP,
        SUPP_METADATA_SPEC,
        "hrrr_supp_v1",
        config,
        metadata,
        "zarr_metadata_lacks_dewpoint_2m_arrays",
        True,
    )


TEMP.metadata_spec = temp_metadata_spec
SUPP.metadata_spec = supp_metadata_spec


def rewrite_success(
    module: Any,
    family: str,
    base_sha256: str,
    output_dir: Path,
    terminal: dict[str, Any],
) -> dict[str, Any]:
    root = str(terminal.get("source_array_root") or "")
    with LINEAGE_LOCK:
        fallback = FALLBACK_LINEAGE.get((family, root))
    wrapper_sha256 = quality.file_sha256(Path(__file__).resolve())
    updated = dict(terminal)
    updated["collector_sha256"] = wrapper_sha256
    updated["base_collector_sha256"] = base_sha256
    if fallback:
        updated["metadata_mode"] = "unconsolidated_direct_objects_v2"
        updated["unconsolidated_metadata_object_count"] = len(fallback)
    if updated.get("status") != "ok":
        return updated
    if not fallback:
        raise ValueError("fallback retry unexpectedly used consolidated metadata")
    old_path = output_dir / updated["stored_object_path"]
    record = json.loads(gzip.decompress(old_path.read_bytes()))
    record["collector_sha256"] = wrapper_sha256
    record["base_collector_sha256"] = base_sha256
    record["metadata_mode"] = "unconsolidated_direct_objects_v2"
    record["unconsolidated_metadata_lineage"] = fallback
    serialized = quality.canonical_json_bytes(record)
    compressed = gzip.compress(serialized, compresslevel=9, mtime=0)
    run_hash = quality.bytes_sha256(serialized)
    cycle_token = old_path.name.split(".", 1)[0]
    relative = old_path.relative_to(output_dir).parent / (
        f"{cycle_token}.{run_hash}.json.gz"
    )
    quality.atomic_write_bytes(output_dir / relative, compressed)
    if old_path != output_dir / relative:
        old_path.unlink()
    updated.update(
        {
            "stored_object_path": relative.as_posix(),
            "stored_object_bytes": len(compressed),
            "stored_object_sha256": quality.bytes_sha256(compressed),
            "run_record_sha256": run_hash,
        }
    )
    return updated


def collect_temp_cycle(
    config: dict[str, Any],
    grid_map: dict[str, Any],
    station_catalog: dict[str, Any],
    output_dir: Path,
    cycle: Any,
) -> dict[str, Any]:
    terminal = TEMP.collect_cycle(
        config, grid_map, station_catalog, output_dir, cycle
    )
    return rewrite_success(
        TEMP, "hrrr_temp_v1", TEMP_BASE_SHA256, output_dir, terminal
    )


def collect_supp_cycle(
    cycle: Any,
    config: dict[str, Any],
    grid_map: dict[str, Any],
    station_catalog: dict[str, Any],
    output_dir: Path,
) -> dict[str, Any]:
    terminal, relative, payload = SUPP.collect_cycle(
        cycle,
        config,
        grid_map,
        station_catalog,
        output_dir,
        stations_to_process=sorted(
            station_catalog.get("stations", station_catalog)
        ),
    )
    if terminal.get("status") == "ok":
        quality.atomic_write_bytes(output_dir / relative, payload)
    return rewrite_success(
        SUPP, "hrrr_supp_v1", SUPP_BASE_SHA256, output_dir, terminal
    )
