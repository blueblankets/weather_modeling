from __future__ import annotations

import gzip
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parent.parent
RESEARCH = ROOT / "scripts" / "research"
sys.path.insert(0, str(RESEARCH))

import collect_additional_forecast_v1 as collector  # noqa: E402


UTC = timezone.utc
CONFIG_PATH = ROOT / "configs/additional_forecast_collection_v1_lamp_lav.json"


def config() -> dict:
    return json.loads(CONFIG_PATH.read_text(encoding="utf-8"))


def source_identity() -> dict:
    return {
        "source_url": "https://example.invalid/lav.gz",
        "source_etag": '"abc"',
        "source_last_modified_utc": "2026-01-01T00:00:00Z",
        "source_content_length": 123,
        "source_payload_sha256": "0" * 64,
        "source_capture_utc": "2026-01-02T00:00:00Z",
    }


def make_block(station: str, date: str = "7/01/2018", cycle: str = "0000") -> str:
    hours = " ".join(f"{hour:02d}" for hour in list(range(1, 24)) + [0, 1])
    temps = " ".join(str(70 + (idx % 8)) for idx in range(25))
    return (
        f" {station}   GFS LAMP GUIDANCE   {date}  {cycle} UTC\n"
        f" UTC  {hours}\n"
        f" TMP  {temps}\n"
        " DPT  " + " ".join(["60"] * 25) + "\n"
    )


def test_config_is_local_only_and_first_tranche_is_480_objects():
    observed = config()
    assert observed["local_only"] is True
    months = collector.month_values("2018-07", "2026-06")
    assert len(months) == 96
    assert len(months) * len(observed["source"]["archive_hours_utc"]) == 480


def test_plan_hash_detects_any_mutation():
    plan = {
        "schema_version": 1,
        "plan_id": "x",
        "objects": [{"object_id": "a"}],
    }
    plan["plan_sha256"] = collector.plan_digest(plan)
    collector.verify_plan(plan)
    plan["objects"][0]["object_id"] = "b"
    with pytest.raises(ValueError, match="plan hash mismatch"):
        collector.verify_plan(plan)


def test_parse_historical_header_keeps_archive_nominal_distinct_from_model_init():
    text = make_block("KATL") + make_block("KLAX")
    rows = collector.parse_lav_text(
        text,
        ["KATL", "KLAX"],
        "lmp_lavtxt.201807.0030z.gz",
        source_identity(),
        config()["variables"]["TMP"],
    )
    assert len(rows) == 2
    atl = rows[0]
    assert atl["model_initialization_utc"] == "2018-07-01T00:00:00Z"
    assert atl["archive_nominal_time_utc"] == "2018-07-01T00:30:00Z"
    assert atl["valid_times_utc"][0] == "2018-07-01T01:00:00Z"
    assert atl["valid_times_utc"][-1] == "2018-07-02T01:00:00Z"
    assert atl["forecast_lead_minutes"] == list(range(60, 1501, 60))
    assert atl["availability_certified"] is False


def test_parse_modern_half_hour_cycle_has_30_minute_first_lead():
    text = make_block("KATL", date="6/01/2025", cycle="0830")
    # Replace UTC row so it starts at 09 UTC, matching modern HH30 guidance.
    text = text.replace(
        "UTC  01 02 03 04 05 06 07 08 09 10 11 12 13 14 15 16 17 18 19 20 21 22 23 00 01",
        "UTC  09 10 11 12 13 14 15 16 17 18 19 20 21 22 23 00 01 02 03 04 05 06 07 08 09",
    )
    row = collector.parse_lav_text(
        text,
        ["KATL"],
        "lmp_lavtxt.202506.0830z.gz",
        source_identity(),
        config()["variables"]["TMP"],
    )[0]
    assert row["model_initialization_utc"] == "2025-06-01T08:30:00Z"
    assert row["archive_nominal_time_utc"] == "2025-06-01T08:30:00Z"
    assert row["forecast_lead_minutes"][0] == 30
    assert row["forecast_lead_minutes"][-1] == 1470


def test_fixed_width_temperature_row_decodes_adjacent_three_digit_values():
    raw = " TMP  88 86 85 84 83 85 89 92 95 98100102103104105105105103101 99 97 95 93 91 89 "
    values = collector.fixed_width_lamp_fields(raw, 25)
    assert values[8:20] == [
        "95",
        "98",
        "100",
        "102",
        "103",
        "104",
        "105",
        "105",
        "105",
        "103",
        "101",
        "99",
    ]


def test_parser_fails_closed_when_an_observed_model_date_lacks_a_canonical_station():
    text = make_block("KATL")
    with pytest.raises(collector.CollectionError, match="missing stations"):
        collector.parse_lav_text(
            text,
            ["KATL", "KLAX"],
            "lmp_lavtxt.201807.0030z.gz",
            source_identity(),
            config()["variables"]["TMP"],
            require_month="201807",
            require_complete_month=True,
        )


def test_active_ledger_requires_invalidation_before_second_acceptance():
    accepted = {"event": "accepted", "object_id": "a"}
    invalidated = {"event": "invalidated", "object_id": "a"}
    assert collector.active_accepts([accepted]) == {"a": accepted}
    assert collector.active_accepts([accepted, invalidated, accepted]) == {"a": accepted}
    with pytest.raises(collector.CollectionError, match="second active acceptance"):
        collector.active_accepts([accepted, accepted])


def test_deterministic_extracted_gzip():
    rows = [{"a": 1}, {"b": 2}]
    first = collector.deterministic_jsonl_gzip(rows)
    second = collector.deterministic_jsonl_gzip(rows)
    assert first == second
    assert gzip.decompress(first).splitlines() == [b'{"a":1}', b'{"b":2}']
