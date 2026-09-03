"""Audit duplicate/conflicting Page-2 observations without relaxing normalization."""

from __future__ import annotations

import argparse
import gzip
import json
from collections import Counter
from pathlib import Path
from typing import Any

import normalize_ncei_asos_page2_v2 as normalizer


def audit(config: dict[str, Any], observation_root: Path) -> dict[str, Any]:
    selected, ledger_sha = normalizer.select_sources(config, observation_root)
    station = str(config["station"])
    offset = int(config["local_standard_to_utc_offset_hours"])
    seen: dict[str, tuple[float, str]] = {}
    conflicted: set[str] = set()
    examples: list[dict[str, Any]] = []
    conflict_months: Counter[str] = Counter()
    conflict_dates_utc: Counter[str] = Counter()
    conflict_local_standard_dates: Counter[str] = Counter()
    conflict_hours_utc: Counter[str] = Counter()
    absolute_differences: Counter[str] = Counter()
    duplicate_identical = 0
    parsed_records = 0

    for selected_source in selected:
        source = Path(selected_source["_resolved_path"])
        month = str(selected_source["target_month"])
        with gzip.open(source, "rt", encoding="ascii", errors="strict") as handle:
            for line_number, line in enumerate(handle, start=1):
                parsed = normalizer.parse_page2_line(
                    line,
                    expected_station=station,
                    standard_utc_offset_hours=offset,
                )
                if parsed is None or "_reject_reason" in parsed:
                    continue
                parsed_records += 1
                timestamp = str(parsed["observation_time_utc"])
                value = float(parsed["value"])
                if timestamp in conflicted:
                    continue
                prior = seen.get(timestamp)
                if prior is None:
                    seen[timestamp] = (value, month)
                    continue
                prior_value, prior_month = prior
                if prior_value == value:
                    duplicate_identical += 1
                    continue
                conflicted.add(timestamp)
                difference = abs(value - prior_value)
                conflict_months[month] += 1
                conflict_dates_utc[timestamp[:10]] += 1
                conflict_local_standard_dates[
                    str(parsed["local_standard_time"])[:10]
                ] += 1
                conflict_hours_utc[timestamp[11:13]] += 1
                absolute_differences[format(difference, ".1f")] += 1
                if len(examples) < 50:
                    examples.append(
                        {
                            "timestamp_utc": timestamp,
                            "local_standard_time": parsed["local_standard_time"],
                            "first_value_f": prior_value,
                            "second_value_f": value,
                            "first_source_month": prior_month,
                            "second_source_month": month,
                            "second_source_line": line_number,
                        }
                    )

    return {
        "schema_version": 1,
        "station": station,
        "terminal_ledger_sha256": ledger_sha,
        "source_month_count": len(selected),
        "parsed_temperature_records": parsed_records,
        "unique_timestamp_count_before_conflict_exclusion": len(seen),
        "conflicting_timestamp_count": len(conflicted),
        "conflicting_timestamp_fraction": len(conflicted) / parsed_records,
        "duplicate_identical_record_count": duplicate_identical,
        "conflicts_by_source_month": dict(sorted(conflict_months.items())),
        "conflicts_by_utc_date": dict(sorted(conflict_dates_utc.items())),
        "conflicts_by_local_standard_date": dict(
            sorted(conflict_local_standard_dates.items())
        ),
        "first_conflicting_timestamp_utc": min(conflicted) if conflicted else None,
        "last_conflicting_timestamp_utc": max(conflicted) if conflicted else None,
        "conflicts_by_utc_hour": dict(sorted(conflict_hours_utc.items())),
        "absolute_temperature_difference_f_counts": dict(
            sorted(absolute_differences.items(), key=lambda item: float(item[0]))
        ),
        "examples": examples,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--observation-root", type=Path, required=True)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    config = json.loads(args.config.read_text(encoding="utf-8"))
    result = audit(config, args.observation_root)
    encoded = (
        json.dumps(result, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
        + "\n"
    )
    if args.output is not None:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(encoded, encoding="ascii", newline="")
    print(encoded, end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
