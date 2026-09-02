"""Assemble a checkpoint-bound V6 forecast source table for Panel V2."""

from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import io
import json
import os
from collections import Counter
from datetime import datetime
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parent.parent.parent
DEFAULT_CONFIG = ROOT / "configs/intraday_forecast_source_assembly_v2_pilot.json"
DEFAULT_OUTPUT = (
    ROOT
    / "data/processed/intraday_probability_panel_v2_pilot"
    / "forecast_records_KLAX_2025-09_2026-06.csv.gz"
)
DEFAULT_MANIFEST = (
    ROOT
    / "reports/research/intraday_probability_full_history_panel_v2"
    / "FORECAST_SOURCE_ASSEMBLY_PILOT_V1.json"
)


class AssemblyError(RuntimeError):
    """Raised when checkpoint or shard identity fails closed."""


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()


def canonical_json_bytes(value: Any) -> bytes:
    return (
        json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
        + "\n"
    ).encode("ascii")


def month_values(start: str, end: str) -> list[str]:
    first = datetime.strptime(start, "%Y-%m")
    last = datetime.strptime(end, "%Y-%m")
    if last < first:
        raise AssemblyError("partition_end_month precedes partition_start_month")
    values: list[str] = []
    current = first
    while current <= last:
        values.append(current.strftime("%Y-%m"))
        year = current.year + int(current.month == 12)
        month = 1 if current.month == 12 else current.month + 1
        current = current.replace(year=year, month=month)
    return values


def load_checkpoint(config: dict[str, Any], dataset_root: Path) -> dict[str, Any]:
    expected_sha = str(config["accepted_checkpoint_sha256"])
    checkpoint_path = dataset_root / "checkpoint" / "versions" / f"{expected_sha}.json"
    if not checkpoint_path.is_file():
        raise AssemblyError(f"accepted checkpoint is absent: {checkpoint_path}")
    if file_sha256(checkpoint_path) != expected_sha:
        raise AssemblyError("checkpoint filename/content SHA-256 mismatch")
    checkpoint = json.loads(checkpoint_path.read_text(encoding="utf-8"))
    lineage = checkpoint.get("lineage", {})
    if lineage.get("bundle_sha256") != config["accepted_bundle_sha256"]:
        raise AssemblyError("checkpoint bundle identity mismatch")
    if lineage.get("authorization_sha256") != config["accepted_authorization_sha256"]:
        raise AssemblyError("checkpoint authorization identity mismatch")
    return checkpoint


def selected_shards(
    config: dict[str, Any], dataset_root: Path, checkpoint: dict[str, Any]
) -> list[dict[str, Any]]:
    station = str(config["station"])
    models = set(str(item) for item in config["models"])
    selected: list[dict[str, Any]] = []
    for partition in month_values(
        str(config["partition_start_month"]), str(config["partition_end_month"])
    ):
        month_state = checkpoint.get("months", {}).get(partition)
        if not isinstance(month_state, dict):
            raise AssemblyError(f"checkpoint lacks partition {partition}")
        for relative, identity in sorted(month_state.get("objects", {}).items()):
            parts = relative.split("/")
            if len(parts) < 5 or parts[0] != "shards":
                continue
            model = parts[1].removeprefix("model=")
            source_station = parts[2].removeprefix("station=")
            if model not in models or source_station != station:
                continue
            local_path = dataset_root / "months" / partition / relative.removeprefix("shards/")
            # Local download layout retains the checkpoint-relative shards/ directory.
            if not local_path.is_file():
                local_path = dataset_root / "months" / partition / relative
            selected.append(
                {
                    "partition": partition,
                    "relative": relative,
                    "model": model,
                    "path": local_path,
                    "sha256": str(identity["sha256"]),
                    "size_bytes": int(identity["size_bytes"]),
                }
            )
    if not selected:
        raise AssemblyError("checkpoint selection produced zero station shards")
    observed_models = {item["model"] for item in selected}
    if observed_models != models:
        raise AssemblyError(
            f"selected model set mismatch: expected={sorted(models)} "
            f"observed={sorted(observed_models)}"
        )
    return selected


def assemble(
    config: dict[str, Any], dataset_root: Path, output_path: Path
) -> dict[str, Any]:
    dataset_root = dataset_root.resolve()
    checkpoint = load_checkpoint(config, dataset_root)
    shards = selected_shards(config, dataset_root, checkpoint)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    temporary = output_path.with_name(output_path.name + ".tmp")
    header: list[str] | None = None
    row_count = 0
    counts: Counter[str] = Counter()
    source_summaries: list[dict[str, Any]] = []

    with temporary.open("wb") as raw:
        with gzip.GzipFile(filename="", fileobj=raw, mode="wb", mtime=0) as compressed:
            with io.TextIOWrapper(compressed, encoding="utf-8", newline="") as text:
                writer: csv.writer | None = None
                for shard in shards:
                    path = Path(shard["path"])
                    if not path.is_file():
                        raise AssemblyError(f"selected shard is absent: {path}")
                    if path.stat().st_size != shard["size_bytes"]:
                        raise AssemblyError(f"selected shard size mismatch: {path}")
                    if file_sha256(path) != shard["sha256"]:
                        raise AssemblyError(f"selected shard SHA-256 mismatch: {path}")
                    shard_rows = 0
                    with gzip.open(path, "rt", encoding="utf-8", newline="") as source:
                        reader = csv.reader(source)
                        source_header = next(reader, None)
                        if not source_header:
                            raise AssemblyError(f"selected shard has no CSV header: {path}")
                        if header is None:
                            header = source_header
                            writer = csv.writer(text, lineterminator="\n")
                            writer.writerow(header)
                        elif source_header != header:
                            raise AssemblyError(f"selected shard header mismatch: {path}")
                        assert writer is not None
                        model_index = header.index("model")
                        station_index = header.index("station")
                        for fields in reader:
                            if len(fields) != len(header):
                                raise AssemblyError(f"malformed CSV row in {path}")
                            if fields[model_index] != shard["model"]:
                                raise AssemblyError(f"model substitution in {path}")
                            if fields[station_index] != config["station"]:
                                raise AssemblyError(f"station substitution in {path}")
                            writer.writerow(fields)
                            row_count += 1
                            shard_rows += 1
                            counts[shard["model"]] += 1
                    source_summaries.append(
                        {
                            "partition": shard["partition"],
                            "relative": shard["relative"],
                            "model": shard["model"],
                            "size_bytes": shard["size_bytes"],
                            "sha256": shard["sha256"],
                            "rows": shard_rows,
                        }
                    )
    if row_count == 0:
        temporary.unlink(missing_ok=True)
        raise AssemblyError("forecast assembly produced zero rows")
    os.replace(temporary, output_path)
    return {
        "schema_version": 1,
        "assembly_id": str(config["assembly_id"]),
        "verdict": "PASS",
        "station": str(config["station"]),
        "partition_start_month": str(config["partition_start_month"]),
        "partition_end_month": str(config["partition_end_month"]),
        "event_date_start": str(config["event_date_start"]),
        "event_date_end": str(config["event_date_end"]),
        "checkpoint_sha256": str(config["accepted_checkpoint_sha256"]),
        "selection_policy": str(config["selection_policy"]),
        "selected_shard_count": len(shards),
        "forecast_row_count": row_count,
        "forecast_rows_by_model": dict(sorted(counts.items())),
        "output": {
            "relative_path": output_path.resolve().relative_to(ROOT.resolve()).as_posix()
            if output_path.resolve().is_relative_to(ROOT.resolve())
            else output_path.name,
            "bytes": output_path.stat().st_size,
            "sha256": file_sha256(output_path),
            "deterministic_gzip_mtime": 0,
        },
        "sources": source_summaries,
    }


def write_manifest(path: Path, manifest: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_bytes(canonical_json_bytes(manifest))
    os.replace(temporary, path)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument("--dataset-root", type=Path, required=True)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    config = json.loads(args.config.read_text(encoding="utf-8"))
    manifest = assemble(config, args.dataset_root, args.output)
    write_manifest(args.manifest, manifest)
    print(
        json.dumps(
            {
                "assembly_id": manifest["assembly_id"],
                "verdict": manifest["verdict"],
                "forecast_row_count": manifest["forecast_row_count"],
            }
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
