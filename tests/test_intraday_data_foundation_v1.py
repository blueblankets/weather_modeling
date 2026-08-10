from __future__ import annotations

import gzip
import json
import sys
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parent.parent
RESEARCH = ROOT / "scripts" / "research"
sys.path.insert(0, str(RESEARCH))

import collect_ncei_asos_bronze_v1 as collector  # noqa: E402
import intraday_data_quality as quality  # noqa: E402


CONFIG_PATH = ROOT / "configs" / "intraday_data_foundation_v1.json"


def config() -> dict:
    return json.loads(CONFIG_PATH.read_text(encoding="utf-8"))


def test_month_values_are_inclusive_and_ordered():
    assert collector.month_values("2025-11", "2026-02") == [
        "2025-11",
        "2025-12",
        "2026-01",
        "2026-02",
    ]
    with pytest.raises(ValueError, match="precedes"):
        collector.month_values("2026-02", "2025-11")


def test_missing_tokens_are_rejected_recursively():
    with pytest.raises(ValueError, match="forbidden missing token"):
        quality.reject_forbidden_tokens(
            {"nested": [{"value": "N/A"}]},
            config()["quality_contract"]["forbidden_missing_tokens"],
        )


def test_terminal_record_requires_reason_for_failure():
    row = collector.terminal_base(
        config(),
        collector.SourceTask(
            "page1",
            "2024-01",
            "KLAX",
            "https://example.invalid/asos-1min-pg1-KLAX-202401.dat",
            "asos-1min-pg1-KLAX-202401.dat",
        ),
        "station_payload_invalid",
        "",
    )
    with pytest.raises(ValueError, match="lacks missing_reason"):
        quality.validate_terminal_record(row, config())


def test_deterministic_gzip_round_trips_and_is_stable():
    payload = b"raw station evidence\n"
    first = collector.deterministic_gzip(payload)
    second = collector.deterministic_gzip(payload)
    assert first == second
    assert gzip.decompress(first) == payload


def test_permanent_source_gap_is_resumable_but_transient_failure_is_not(
    tmp_path: Path,
):
    terminal = tmp_path / "terminal.jsonl"
    task = collector.SourceTask(
        "page1",
        "2018-03",
        "KLAX",
        "https://example.invalid/asos-1min-pg1-KLAX-201803.dat",
        "asos-1min-pg1-KLAX-201803.dat",
    )
    gap = collector.terminal_base(
        config(), task, "source_not_listed", "source_returned_http_404"
    )
    transient = collector.terminal_base(
        config(), task, "source_request_failed", "source_returned_http_503"
    )
    quality.append_jsonl(terminal, [gap])
    closed = collector.load_terminal(
        terminal, {"ok", "source_not_listed"}
    )
    assert closed[("page1", "2018-03", "KLAX")] == "source_not_listed"
    quality.append_jsonl(terminal, [transient])
    assert not collector.load_terminal(
        terminal, {"ok", "source_not_listed"}
    )


def test_static_mislabeled_payload_closes_coverage_without_becoming_data(
    tmp_path: Path,
):
    terminal = tmp_path / "terminal.jsonl"
    task = collector.SourceTask(
        "page2",
        "2021-11",
        "KSEA",
        "https://example.invalid/asos-1min-pg2-KSEA-202111.dat",
        "asos-1min-pg2-KSEA-202111.dat",
    )
    invalid = collector.terminal_base(
        config(),
        task,
        "station_payload_invalid",
        "raw_payload_prefix_lacks_requested_month_identifier",
    )
    quality.append_jsonl(terminal, [invalid])
    closed = collector.load_terminal(
        terminal, {"ok", "source_not_listed", "station_payload_invalid"}
    )
    assert closed[("page2", "2021-11", "KSEA")] == (
        "station_payload_invalid"
    )


def test_direct_source_task_has_exact_station_month_label():
    task = collector.source_task(
        "page1",
        "2024-01",
        "KLAX",
        collector.product_catalog(config()),
    )
    assert task.source_object_name == "asos-1min-pg1-KLAX-202401.dat"
    assert task.source_url.endswith(
        "/2024/01/asos-1min-pg1-KLAX-202401.dat"
    )
    collector.validate_payload_labels(
        b"23174KLAX LAX2024010109181718 raw evidence", task
    )
    with pytest.raises(
        collector.CollectionFailure, match="requested_station"
    ):
        collector.validate_payload_labels(
            b"23174KBOS BOS2024010109181718 wrong station", task
        )


def test_runner_is_pinned_resumable_and_uploads_checkpoints():
    runner = (
        RESEARCH / "gcp_intraday_data_foundation_v1_startup.sh"
    ).read_text(encoding="utf-8")
    for token in (
        "INTRADAY_DATA_BUNDLE_GENERATION",
        "INTRADAY_DATA_BUNDLE_SHA256",
        "INTRADAY_DATA_RUNNER_SHA256",
        "INTRADAY_DATA_CONFIG_SHA256",
        "CHECKPOINT_PREFIX",
        "gcloud storage rsync",
        "collect_ncei_asos_bronze_v1.py",
        "shutdown -h now",
    ):
        assert token in runner
    assert runner.count("gcloud storage rsync --recursive") == 4


def test_config_uses_exact_current_settlement_station_catalog():
    observed = config()
    quality.validate_config_missing_tokens(observed)
    assert "KMDW" in observed["stations"]
    assert "KORD" not in observed["stations"]
    assert "KHOU" in observed["stations"]
    assert observed["quality_contract"]["station_substitution_allowed"] is False
    assert observed["quality_contract"]["silent_imputation_allowed"] is False
