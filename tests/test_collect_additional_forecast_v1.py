from __future__ import annotations

import gzip
import json
import sys
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parent.parent
RESEARCH = ROOT / "scripts" / "research"
sys.path.insert(0, str(RESEARCH))

import collect_additional_forecast_v1 as collector  # noqa: E402


UTC = timezone.utc
CONFIG_PATH = ROOT / "configs/additional_forecast_collection_v1_lamp_lav_full_source.json"
LEGACY_CONFIG_PATH = ROOT / "configs/additional_forecast_collection_v1_lamp_lav.json"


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


def test_corrected_config_is_local_only_and_keeps_all_hourly_source_cycles():
    observed = config()
    assert observed["local_only"] is True
    months = collector.month_values("2018-07", "2026-06")
    assert len(months) == 96
    assert observed["source"]["archive_hours_utc"] == list(range(24))
    assert len(months) * len(observed["source"]["archive_hours_utc"]) == 2304
    assert observed["history"]["collection_scope"] == "full_hourly_source_surface"
    assert "decision_focus_local" not in observed["history"]


def test_legacy_five_cycle_config_is_preserved_as_lineage_only():
    observed = json.loads(LEGACY_CONFIG_PATH.read_text(encoding="utf-8"))
    months = collector.month_values("2018-07", "2026-06")
    assert observed["history"]["decision_focus_local"] == "05:00:00"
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
    assert atl["schema_version"] == collector.EXTRACTED_RECORD_SCHEMA_VERSION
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


def test_exact_klas_20230901_upstream_177_anomaly_is_preserved_as_null():
    text = (ROOT / "tests/fixtures/lav_klas_20230901_0930_anomaly.txt").read_text(
        encoding="ascii"
    )
    row = collector.parse_lav_text(
        text,
        ["KLAS"],
        "lmp_lavtxt.202309.0930z.gz",
        source_identity(),
        config()["variables"]["TMP"],
    )[0]
    assert row["valid_times_utc"][9] == "2023-09-01T19:00:00Z"
    assert row["temperature_2m_f"][9] is None
    assert row["temperature_missing_horizon_indices"] == [9]
    assert row["temperature_source_anomalies"][0]["raw_token"] == "177"
    assert row["temperature_source_anomalies"][0]["classification"] == (
        "upstream_invalid_numeric"
    )


def test_klas_177_anomaly_allowlist_is_exact_and_does_not_relax_bounds():
    text = (ROOT / "tests/fixtures/lav_klas_20230901_0930_anomaly.txt").read_text(
        encoding="ascii"
    )
    with pytest.raises(collector.CollectionError, match="implausible TMP value"):
        collector.parse_lav_text(
            text,
            ["KLAS"],
            "lmp_lavtxt.202309.1030z.gz",
            source_identity(),
            config()["variables"]["TMP"],
        )


def test_exact_klax_20230820_upstream_215_anomaly_is_preserved_as_null():
    text = (
        " KLAX   GFS LAMP GUIDANCE   8/20/2023  0230 UTC\n"
        " UTC  03 04 05 06 07 08 09 10 11 12 13 14 15 16 17 18 19 20 21 22 23 00 01 02 03\n"
        " TMP  70 70 70 69 69 68 68 67 67 68 68 70 70 71 67 75 75215 72 72 74 70 70 68 67\n"
    )
    row = collector.parse_lav_text(
        text,
        ["KLAX"],
        "lmp_lavtxt.202308.0230z.gz",
        source_identity(),
        config()["variables"]["TMP"],
    )[0]
    assert row["temperature_2m_f"][17] is None
    assert row["temperature_missing_horizon_indices"] == [17]
    assert row["temperature_source_anomalies"][0]["raw_token"] == "215"
    assert row["temperature_source_anomalies"][0]["classification"] == (
        "upstream_invalid_numeric"
    )


def test_klax_215_parser_allowlist_is_exact_and_does_not_relax_bounds():
    text = (
        " KLAX   GFS LAMP GUIDANCE   8/20/2023  0230 UTC\n"
        " UTC  03 04 05 06 07 08 09 10 11 12 13 14 15 16 17 18 19 20 21 22 23 00 01 02 03\n"
        " TMP  70 70 70 69 69 68 68 67 67 68 68 70 70 71 67 75 75215 72 72 74 70 70 68 67\n"
    )
    with pytest.raises(collector.CollectionError, match="implausible TMP value"):
        collector.parse_lav_text(
            text,
            ["KLAX"],
            "lmp_lavtxt.202308.0330z.gz",
            source_identity(),
            config()["variables"]["TMP"],
        )


def test_exact_klas_20230901_1530_upstream_anomalies_are_preserved_as_null():
    text = (
        " KLAS   GFS LAMP GUIDANCE   9/01/2023  1530 UTC\n"
        " UTC  16 17 18 19 20 21 22 23 00 01 02 03 04 05 06 07 08 09 10 11 12 13 14 15 16\n"
        " TMP  78 80 80 83226436 78 77 77 83 76 82 73 73 72 72 72 74 73 74 73 73 72 73 75\n"
    )
    row = collector.parse_lav_text(
        text,
        ["KLAS"],
        "lmp_lavtxt.202309.1530z.gz",
        source_identity(),
        config()["variables"]["TMP"],
    )[0]
    assert row["valid_times_utc"][4:6] == [
        "2023-09-01T20:00:00Z",
        "2023-09-01T21:00:00Z",
    ]
    assert row["temperature_2m_f"][4:6] == [None, None]
    assert row["temperature_missing_horizon_indices"] == [4, 5]
    assert [item["raw_token"] for item in row["temperature_source_anomalies"]] == [
        "226",
        "436",
    ]


def test_klas_20230901_1530_parser_allowlist_is_exact():
    text = (
        " KLAS   GFS LAMP GUIDANCE   9/01/2023  1530 UTC\n"
        " UTC  16 17 18 19 20 21 22 23 00 01 02 03 04 05 06 07 08 09 10 11 12 13 14 15 16\n"
        " TMP  78 80 80 83226436 78 77 77 83 76 82 73 73 72 72 72 74 73 74 73 73 72 73 75\n"
    )
    with pytest.raises(collector.CollectionError, match="implausible TMP value"):
        collector.parse_lav_text(
            text,
            ["KLAS"],
            "lmp_lavtxt.202309.1630z.gz",
            source_identity(),
            config()["variables"]["TMP"],
        )


@pytest.mark.parametrize(
    ("source_filename", "date", "cycle", "utc_row", "tmp_row", "horizon_index", "raw_token"),
    [
        (
            "lmp_lavtxt.202309.1630z.gz",
            "9/01/2023",
            "1630",
            " UTC  17 18 19 20 21 22 23 00 01 02 03 04 05 06 07 08 09 10 11 12 13 14 15 16 17",
            " TMP  78 79 80256 79 78 74 76 75 74 79 73 75 72 72 72 72 72 73 72 73 72 73 75 77",
            3,
            "256",
        ),
        (
            "lmp_lavtxt.202309.1730z.gz",
            "9/01/2023",
            "1730",
            " UTC  18 19 20 21 22 23 00 01 02 03 04 05 06 07 08 09 10 11 12 13 14 15 16 17 18",
            " TMP  80 82176 81 84 75 75 76 74102 72 74 73 73 73 73 72 73 73 72 72 73 75 77 77",
            2,
            "176",
        ),
        (
            "lmp_lavtxt.202309.2030z.gz",
            "9/02/2023",
            "2030",
            " UTC  21 22 23 00 01 02 03 04 05 06 07 08 09 10 11 12 13 14 15 16 17 18 19 20 21",
            " TMP  84 80 80168 80 80 79 78 77 76 76 76 75 75 75 75 74 75 75 77 79 81 84 87 89",
            3,
            "168",
        ),
        (
            "lmp_lavtxt.202309.2330z.gz",
            "9/02/2023",
            "2330",
            " UTC  00 01 02 03 04 05 06 07 08 09 10 11 12 13 14 15 16 17 18 19 20 21 22 23 00",
            " TMP  79 80206 77 77 75 75 74 74 74 74 74 74 74 73 74 76 79 81 84 87 89 88 88 88",
            2,
            "206",
        ),
    ],
)
def test_exact_remaining_september_klas_anomalies_are_preserved_as_null(
    source_filename,
    date,
    cycle,
    utc_row,
    tmp_row,
    horizon_index,
    raw_token,
):
    text = (
        f" KLAS   GFS LAMP GUIDANCE   {date}  {cycle} UTC\n"
        f"{utc_row}\n"
        f"{tmp_row}\n"
    )
    row = collector.parse_lav_text(
        text,
        ["KLAS"],
        source_filename,
        source_identity(),
        config()["variables"]["TMP"],
    )[0]
    assert row["temperature_2m_f"][horizon_index] is None
    assert row["temperature_missing_horizon_indices"] == [horizon_index]
    assert row["temperature_source_anomalies"][0]["raw_token"] == raw_token

    with pytest.raises(collector.CollectionError, match="implausible TMP value"):
        collector.parse_lav_text(
            text,
            ["KLAS"],
            "lmp_lavtxt.202309.0030z.gz",
            source_identity(),
            config()["variables"]["TMP"],
        )


def test_documented_three_column_missing_sentinel_is_null_not_999f():
    text = make_block("KATL").replace(" TMP  70", " TMP 999", 1)
    row = collector.parse_lav_text(
        text,
        ["KATL"],
        "lmp_lavtxt.201807.0030z.gz",
        source_identity(),
        config()["variables"]["TMP"],
    )[0]
    assert row["temperature_2m_f"][0] is None
    assert row["temperature_missing_horizon_indices"] == [0]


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


def test_parser_preserves_whole_date_missing_tmp_as_missing_model_date():
    complete = make_block("KATL", date="7/01/2018") + make_block(
        "KLAX", date="7/01/2018"
    )
    missing = make_block("KATL", date="7/02/2018") + make_block(
        "KLAX", date="7/02/2018"
    )
    missing = "\n".join(
        line for line in missing.splitlines() if not line.strip().startswith("TMP ")
    )
    rows = collector.parse_lav_text(
        complete + missing,
        ["KATL", "KLAX"],
        "lmp_lavtxt.201807.0030z.gz",
        source_identity(),
        config()["variables"]["TMP"],
        require_month="201807",
        require_complete_month=True,
    )
    assert len(rows) == 2
    assert {row["model_initialization_utc"][:10] for row in rows} == {"2018-07-01"}


def test_parser_fails_closed_on_partial_station_missing_tmp_row():
    text = make_block("KATL", date="7/01/2018") + make_block(
        "KLAX", date="7/01/2018"
    )
    lines = text.splitlines()
    drop_next_tmp = False
    repaired: list[str] = []
    for line in lines:
        if line.startswith(" KATL"):
            drop_next_tmp = True
        if drop_next_tmp and line.strip().startswith("TMP "):
            drop_next_tmp = False
            continue
        repaired.append(line)
    with pytest.raises(collector.CollectionError, match="missing TMP rows"):
        collector.parse_lav_text(
            "\n".join(repaired),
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


def test_atomic_reextracted_acceptance_replaces_exact_predecessor():
    accepted = {
        "event": "accepted",
        "object_id": "a",
        "plan_sha256": "old",
        "source_sha256": "s" * 64,
        "extracted_sha256": "e" * 64,
    }
    reextracted = {
        "event": "reextracted_accepted",
        "object_id": "a",
        "plan_sha256": "new",
        "previous_plan_sha256": "old",
        "source_sha256": "s" * 64,
        "previous_extracted_sha256": "e" * 64,
        "extracted_sha256": "n" * 64,
    }
    assert collector.active_accepts([accepted, reextracted]) == {"a": reextracted}


@pytest.mark.parametrize(
    "field,value,match",
    [
        ("previous_plan_sha256", "wrong", "predecessor plan mismatch"),
        ("previous_extracted_sha256", "wrong", "predecessor extracted SHA mismatch"),
        ("source_sha256", "wrong", "predecessor source SHA mismatch"),
    ],
)
def test_atomic_reextracted_acceptance_rejects_predecessor_mismatch(
    field: str, value: str, match: str
):
    accepted = {
        "event": "accepted",
        "object_id": "a",
        "plan_sha256": "old",
        "source_sha256": "s" * 64,
        "extracted_sha256": "e" * 64,
    }
    reextracted = {
        "event": "reextracted_accepted",
        "object_id": "a",
        "plan_sha256": "new",
        "previous_plan_sha256": "old",
        "source_sha256": "s" * 64,
        "previous_extracted_sha256": "e" * 64,
        "extracted_sha256": "n" * 64,
    }
    reextracted[field] = value
    with pytest.raises(collector.CollectionError, match=match):
        collector.active_accepts([accepted, reextracted])


def test_reextracted_acceptance_without_predecessor_fails_closed():
    with pytest.raises(collector.CollectionError, match="without active predecessor"):
        collector.active_accepts(
            [
                {
                    "event": "reextracted_accepted",
                    "object_id": "a",
                    "plan_sha256": "new",
                    "previous_plan_sha256": "old",
                    "source_sha256": "s" * 64,
                    "previous_extracted_sha256": "e" * 64,
                }
            ]
        )


def test_ledger_parallel_appends_remain_parseable_and_complete(tmp_path: Path):
    ledger = tmp_path / "ledger.jsonl"

    def append_one(index: int) -> None:
        collector.append_ledger(
            ledger,
            {"event": "accepted", "object_id": f"object-{index}"},
        )

    threads = [threading.Thread(target=append_one, args=(index,)) for index in range(32)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    rows = collector.read_ledger(ledger)
    assert len(rows) == 32
    assert len(collector.active_accepts(rows)) == 32


def test_collect_plan_uses_configured_bounded_workers_without_interruptions(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    plan = {
        "schema_version": 1,
        "plan_id": "parallel-test",
        "objects": [
            {"object_id": f"object-{index}", "source_content_length": 10}
            for index in range(4)
        ],
    }
    plan["plan_sha256"] = collector.plan_digest(plan)
    observed_active = 0
    observed_max = 0
    state_lock = threading.Lock()

    def fake_collect_one(_config, _plan, item, _root, **_kwargs):
        nonlocal observed_active, observed_max
        with state_lock:
            observed_active += 1
            observed_max = max(observed_max, observed_active)
        time.sleep(0.03)
        with state_lock:
            observed_active -= 1
        return {
            "outcome": "downloaded",
            "object_id": item["object_id"],
            "downloaded_size": item["source_content_length"],
            "download_attempts": 1,
        }

    monkeypatch.setattr(collector, "collect_one", fake_collect_one)
    monkeypatch.setattr(
        collector,
        "verify_collection",
        lambda *_args, **_kwargs: {"complete": True},
    )
    test_config = {"network": {"download_worker_count": 2}}
    summary = collector.collect_plan(test_config, plan, tmp_path)
    assert observed_max == 2
    assert summary["downloaded_objects_this_run"] == 4
    assert summary["downloaded_bytes_this_run"] == 40


def test_parallel_collect_failure_sets_stop_and_cancels_pending_work(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    collector.STOP_REQUESTED.clear()
    plan = {
        "schema_version": 1,
        "plan_id": "parallel-failure-test",
        "objects": [
            {"object_id": f"object-{index}", "source_content_length": 10}
            for index in range(8)
        ],
    }
    plan["plan_sha256"] = collector.plan_digest(plan)
    started: list[str] = []
    state_lock = threading.Lock()

    def fake_collect_one(_config, _plan, item, _root, **_kwargs):
        with state_lock:
            started.append(item["object_id"])
        if item["object_id"] == "object-0":
            time.sleep(0.02)
            raise collector.CollectionError("synthetic_failure", "boom")
        deadline = time.monotonic() + 1.0
        while time.monotonic() < deadline:
            if collector.STOP_REQUESTED.is_set():
                raise collector.PlannedInterruption("parallel stop observed")
            time.sleep(0.005)
        raise AssertionError("worker did not observe STOP_REQUESTED")

    monkeypatch.setattr(collector, "collect_one", fake_collect_one)
    monkeypatch.setattr(
        collector,
        "verify_collection",
        lambda *_args, **_kwargs: {"complete": True},
    )
    test_config = {"network": {"download_worker_count": 2}}
    try:
        with pytest.raises(collector.CollectionError, match="boom"):
            collector.collect_plan(test_config, plan, tmp_path)
        assert collector.STOP_REQUESTED.is_set()
        # At most the two workers plus a race to start one newly freed slot may
        # begin; the remaining queue must not drain after the first failure.
        assert len(started) <= 3
    finally:
        collector.STOP_REQUESTED.clear()


def test_untracked_promoted_source_and_extracted_part_are_quarantined_then_recovered(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    item = {
        "object_id": "lamp_lav/201807/0030",
        "year_month": "201807",
        "source_filename": "lmp_lavtxt.201807.0030z.gz",
        "source_url": "https://example.invalid/lav.gz",
        "source_http_status": 200,
        "source_etag": '"abc"',
        "source_last_modified_utc": "2026-01-01T00:00:00Z",
        "source_content_length": 5,
    }
    plan = {
        "plan_sha256": "p" * 64,
        "source_family": "noaa_lamp_lav",
        "source_product": "gfs_lamp_station_alphanumeric_guidance",
        "stations": ["KATL"],
        "variables": {"TMP": config()["variables"]["TMP"]},
    }
    test_config = {"storage": {"temporary_suffix": ".part"}}
    source, extracted, ledger = collector.object_paths(tmp_path, item)
    source.parent.mkdir(parents=True, exist_ok=True)
    extracted.parent.mkdir(parents=True, exist_ok=True)
    source.write_bytes(b"orphan")
    extracted_part = extracted.with_name(extracted.name + ".part")
    extracted_part.write_bytes(b"partial-extract")

    fresh = b"fresh"
    fresh_sha = collector.sha256_bytes(fresh)

    def fake_stream_download(_config, _item, part, **_kwargs):
        part.parent.mkdir(parents=True, exist_ok=True)
        part.write_bytes(fresh)
        return fresh_sha, len(fresh), 1, "2026-01-02T00:00:00Z"

    rows = [
        {
            "schema_version": collector.EXTRACTED_RECORD_SCHEMA_VERSION,
            "station": "KATL",
            "model_initialization_utc": "2018-07-01T00:00:00Z",
            "valid_times_utc": ["2018-07-01T01:00:00Z"],
            "temperature_missing_horizon_indices": [],
            "temperature_source_anomalies": [],
            "source_filename": item["source_filename"],
            "source_payload_sha256": fresh_sha,
        }
    ]
    monkeypatch.setattr(collector, "stream_download", fake_stream_download)
    monkeypatch.setattr(collector, "validate_gzip_source", lambda _path: "text")
    monkeypatch.setattr(collector, "parse_lav_text", lambda *_args, **_kwargs: rows)

    result = collector.collect_one(test_config, plan, item, tmp_path)
    assert result["outcome"] == "downloaded"
    assert source.read_bytes() == fresh
    assert extracted.is_file()
    assert not extracted_part.exists()
    events = collector.read_ledger(ledger)
    assert [event["event"] for event in events] == [
        "partial_recovered",
        "untracked_artifacts_quarantined",
        "accepted",
    ]
    assert events[0]["artifact_kind"] == "extracted"
    quarantined = list((tmp_path / "quarantine").iterdir())
    assert len(quarantined) == 2
    assert any("untracked_source" in path.name for path in quarantined)
    assert any("stale_partial_extracted" in path.name for path in quarantined)


def test_deterministic_extracted_gzip():
    rows = [{"a": 1}, {"b": 2}]
    first = collector.deterministic_jsonl_gzip(rows)
    second = collector.deterministic_jsonl_gzip(rows)
    assert first == second
    assert gzip.decompress(first).splitlines() == [b'{"a":1}', b'{"b":2}']
