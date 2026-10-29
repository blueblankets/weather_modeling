"""Audit QMD 0-18h maximum-temperature distribution metadata in a pinned index."""
from __future__ import annotations

import argparse
import hashlib
import json
import re
from pathlib import Path

EXPERIMENT_ID = "nbm_post_rrfs_transition_source_feasibility_v1"
BOARD_TASK_ID = 23
FIELD = "TMP:2 m above ground:0-18 hour max fcst"
EXPECTED_PERCENTILES = list(range(0, 101, 5))
INDEX_RE = re.compile(
    r"^(?P<message>\d+):(?P<offset>\d+):d=(?P<reference>\d+):"
    r"TMP:2 m above ground:0-18 hour max fcst:(?P<descriptor>.*)$"
)
PERCENTILE_RE = re.compile(r"(?P<percentile>\d+)% level")


def inspect_index(index_text: str) -> dict:
    """Summarize index message identities without reading any GRIB values."""
    percentiles: list[dict] = []
    threshold_messages: list[dict] = []
    other_messages: list[dict] = []
    for line_number, line in enumerate(index_text.splitlines(), start=1):
        match = INDEX_RE.match(line)
        if not match:
            continue
        descriptor = match.group("descriptor")
        record = {
            "index_line_number": line_number,
            "message_number": int(match.group("message")),
            "byte_offset": int(match.group("offset")),
            "reference_time": match.group("reference"),
            "descriptor": descriptor,
        }
        quantile = PERCENTILE_RE.fullmatch(descriptor)
        if quantile:
            record["percentile"] = int(quantile.group("percentile"))
            percentiles.append(record)
        elif descriptor.startswith("prob "):
            threshold_messages.append(record)
        else:
            other_messages.append(record)

    levels = sorted(record["percentile"] for record in percentiles)
    unique_levels = sorted(set(levels))
    return {
        "field": FIELD,
        "matching_message_count": len(percentiles) + len(threshold_messages) + len(other_messages),
        "quantile_messages": percentiles,
        "quantile_percentile_levels": unique_levels,
        "quantile_level_count": len(unique_levels),
        "duplicate_quantile_levels": sorted({level for level in levels if levels.count(level) > 1}),
        "expected_0_to_100_by_5_ladder": unique_levels == EXPECTED_PERCENTILES and len(levels) == len(unique_levels),
        "threshold_probability_messages": threshold_messages,
        "threshold_probability_message_count": len(threshold_messages),
        "other_matching_messages": other_messages,
    }


def build_audit(root: Path) -> dict:
    report_dir = root / "reports/research" / EXPERIMENT_ID
    smoke = json.loads((report_dir / "SOURCE_SMOKE.json").read_text(encoding="utf-8"))
    source = next(
        item for item in smoke["objects"]
        if item.get("product") == "qmd" and item.get("lead_hours") == 18
    )
    relative_index = Path("reports/research") / EXPERIMENT_ID / source["index_local_path"]
    index_path = root / relative_index
    index_bytes = index_path.read_bytes()
    index_sha256 = hashlib.sha256(index_bytes).hexdigest()
    expected_sha256 = source["index_local_sha256"].lower()
    if index_sha256 != expected_sha256:
        raise ValueError(f"pinned QMD index hash mismatch: {index_sha256} != {expected_sha256}")

    parsed = inspect_index(index_bytes.decode("utf-8"))
    return {
        "schema_version": 1,
        "experiment_id": EXPERIMENT_ID,
        "board_task_id": BOARD_TASK_ID,
        "researcher": "Researcher 3",
        "source_regime": "pre_transition_metadata_only",
        "source_cycle_utc": smoke["source_cycle_utc"],
        "valid_time_utc": smoke["valid_time_utc"],
        "lead_hours": source["lead_hours"],
        "index": {
            "path": relative_index.as_posix(),
            "sha256": index_sha256,
            "bytes": len(index_bytes),
            "local_index_write_time_utc": source["index_local_write_time_utc"],
            "parent_grib_url": source["grib_url"],
            "parent_grib_etag": source["grib_etag"],
            "parent_grib_size_bytes": source["grib_content_length"],
        },
        **parsed,
        "forecast_grid_values_read": False,
        "targets_or_labels_read": False,
        "market_data_or_quotes_read": False,
        "transition_lineage_established": False,
        "full_fixed_lst_24_hour_target_covered": False,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[2])
    parser.add_argument(
        "--output", type=Path,
        default=Path(__file__).resolve().parents[2] / "reports/research" / EXPERIMENT_ID / "QMD_QUANTILE_INDEX_AUDIT.json",
    )
    args = parser.parse_args()
    result = build_audit(args.root.resolve())
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({
        "output": args.output.as_posix(),
        "index_sha256": result["index"]["sha256"],
        "quantile_percentile_levels": result["quantile_percentile_levels"],
        "threshold_probability_message_count": result["threshold_probability_message_count"],
        "pre_transition_only": result["source_regime"] == "pre_transition_metadata_only",
    }, indent=2))
    return 0 if result["expected_0_to_100_by_5_ladder"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
