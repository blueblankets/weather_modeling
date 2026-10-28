import csv
import gzip
import hashlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import pytest


ROOT = Path(__file__).parents[1]
sys.path.insert(0, str(ROOT / "scripts" / "research"))
import build_nbm_qmd_maxt_forecast_lock_v1 as builder  # noqa: E402
import nbm_qmd_maxt_distribution as distribution  # noqa: E402
import score_nbm_qmd_maxt_market_rps_v1 as market_score  # noqa: E402
import score_nbm_qmd_maxt_weather_v1 as weather_score  # noqa: E402
from collect_nbm_nbp_maxt_v1 import PARSER_VERSION, parse_station_quantiles, sha256_file  # noqa: E402


KEY = ("KDEN", "2026-03-15", int(datetime(2026, 3, 15, 12, tzinfo=timezone.utc).timestamp()))
QUANTILES = {"TXNP1": 40.0, "TXNP2": 42.0, "TXNP5": 45.0, "TXNP7": 47.0, "TXNP9": 50.0}
CONTRACTS = [
    {"kind": "less", "floor": None, "cap": 51},
    {"kind": "between", "floor": 51, "cap": 52},
    {"kind": "between", "floor": 53, "cap": 54},
    {"kind": "between", "floor": 55, "cap": 56},
    {"kind": "between", "floor": 57, "cap": 58},
    {"kind": "greater", "floor": 58, "cap": None},
]


def source_bulletin():
    return (
        " KDEN    NBM V4.3 NBP GUIDANCE    3/15/2026  0700 UTC\n"
        " UTC    00  12| 12  00\n"
        " FHR    17  29| 41  53\n"
        " TXNP1  40  38|  40  36\n"
        " TXNP2  42  39|  41  37\n"
        " TXNP5  45  40|  42  38\n"
        " TXNP7  47  41|  43  39\n"
        " TXNP9  50  42|  44  40\n"
    ).encode("ascii")


def inputs(tmp_path):
    tmp_path.mkdir(parents=True, exist_ok=True)
    keys_path = tmp_path / "evaluation_keys.json"
    keys_path.write_text(json.dumps({"row_count": 1, "rows": [{
        "station": KEY[0], "event_local_date": KEY[1], "decision_epoch": KEY[2], "local_time": "05:00"
    }]}), encoding="utf-8")
    key_hash = sha256_file(keys_path)
    benchmark_path = tmp_path / "benchmark.csv.gz"
    c1_probability = [0.05, 0.10, 0.20, 0.30, 0.20, 0.15]
    market_probability = [0.10, 0.15, 0.20, 0.25, 0.20, 0.10]
    winner_index = 2
    row = {
        "station": KEY[0], "event_local_date": KEY[1], "decision_epoch": KEY[2],
        "c1_location_f": "45", "c1_scale_f": "2", "settlement_temperature_f": "45",
        "winner_index": str(winner_index), "contract_strike_types": "|".join(x["kind"] for x in CONTRACTS),
        "contract_floor_strikes": "|".join("" if x["floor"] is None else str(x["floor"]) for x in CONTRACTS),
        "contract_cap_strikes": "|".join("" if x["cap"] is None else str(x["cap"]) for x in CONTRACTS),
        "c1_fixed_probabilities": "|".join(format(value, ".17g") for value in c1_probability),
        "c1_fixed_rps": str(distribution.ranked_probability_score(c1_probability, winner_index)),
        "market_probabilities": "|".join(format(value, ".17g") for value in market_probability),
        "market_rps": str(distribution.ranked_probability_score(market_probability, winner_index)),
        "forbidden_extra": "not parsed by staged scorers",
    }
    fields = list(row)
    with gzip.open(benchmark_path, "wt", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, lineterminator="\n")
        writer.writeheader()
        writer.writerow(row)
    config = json.loads((ROOT / "configs/nbm_qmd_maxt_distribution_v1.json").read_text(encoding="utf-8"))
    config["scope"]["row_count"] = 1
    config["scope"]["unique_event_dates"] = 1
    config["scope"]["key_file_sha256"] = key_hash
    config["baseline"]["source_artifact_sha256"] = sha256_file(benchmark_path)
    config["metrics"]["bootstrap_replicates"] = 25
    config_path = tmp_path / "config.json"
    config_path.write_text(json.dumps(config, sort_keys=True), encoding="utf-8")
    return config_path, keys_path, benchmark_path


def test_forecast_lock_contains_no_outcome_or_market_fields(tmp_path, monkeypatch):
    config_path, keys_path, benchmark_path = inputs(tmp_path)
    source_root = tmp_path / "source"
    raw_dir = source_root / "raw"
    raw_dir.mkdir(parents=True)
    bulletin = source_bulletin()
    raw_path = raw_dir / "20260315.txt.gz"
    with raw_path.open("wb") as raw_handle:
        with gzip.GzipFile(filename="", mode="wb", fileobj=raw_handle, mtime=0) as handle:
            handle.write(bulletin)
    parsed = parse_station_quantiles(bulletin, issue_date=KEY[1], stations=[KEY[0]])
    entry = {
        "url": "https://example.invalid/nbp",
        "http_status": 200,
        "last_modified": "2026-03-15T08:00:00Z",
        "etag": '"fixture"',
        "content_length": len(bulletin),
        "raw_sha256": hashlib.sha256(bulletin).hexdigest(),
        "compressed_sha256": sha256_file(raw_path),
        "fhr": 17,
        "stations": parsed,
    }
    manifest = {
        "experiment_id": "nbm_qmd_maxt_distribution_v1",
        "parser_version": PARSER_VERSION,
        "config_sha256": hashlib.sha256(config_path.read_bytes()).hexdigest(),
        "key_file_sha256": sha256_file(keys_path),
        "objects": {KEY[1]: entry},
    }
    (source_root / "manifest.json").write_text(json.dumps(manifest, sort_keys=True), encoding="utf-8")
    monkeypatch.setattr(builder, "_git_identity", lambda: ("pre-score-commit", False))
    result = builder.build_forecast_lock(
        config_path=config_path,
        keys_path=keys_path,
        source_root=source_root,
        benchmark_path=benchmark_path,
        report_dir=tmp_path / "report",
    )
    lock = json.loads((tmp_path / "report/forecast_lock.json").read_text(encoding="utf-8"))
    with (tmp_path / "report/candidate_forecasts.csv").open(encoding="utf-8", newline="") as handle:
        header = next(csv.reader(handle))
    assert result["forecast_rows"] == 1
    assert lock["market_or_outcome_columns_read"] == []
    assert not {"settlement_temperature_f", "market_probabilities", "winner_index"}.intersection(header)


def test_weather_score_reads_labels_only_and_reconstructs_crps(tmp_path, monkeypatch):
    config_path, keys_path, benchmark_path = inputs(tmp_path)
    report = tmp_path / "report"
    report.mkdir()
    forecast_path = report / "candidate_forecasts.csv"
    row = {
        "station": KEY[0], "event_local_date": KEY[1], "decision_epoch": KEY[2],
        "c1_location_f": 45, "c1_scale_f": 2, **QUANTILES,
        "source_url": "https://example.invalid/nbp", "source_last_modified": "2026-03-15T08:00:00Z",
        "source_etag": '"fixture"', "source_raw_sha256": "a" * 64,
    }
    with forecast_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(row), lineterminator="\n")
        writer.writeheader()
        writer.writerow(row)
    config_hash = hashlib.sha256(config_path.read_bytes()).hexdigest()
    lock = {
        "status": "locked_pre_score", "config_sha256": config_hash,
        "key_file_sha256": sha256_file(keys_path), "baseline_source_sha256": sha256_file(benchmark_path),
        "forecast_file_sha256": sha256_file(forecast_path),
    }
    (report / "forecast_lock.json").write_text(json.dumps(lock), encoding="utf-8")
    monkeypatch.setattr(weather_score, "git_state", lambda: ("score-commit", False, "lock-commit"))
    metrics = weather_score.score_weather(
        config_path=config_path, keys_path=keys_path, benchmark_path=benchmark_path, report_dir=report
    )
    assert metrics["scored_rows"] == 1
    assert metrics["market_columns_read"] == []
    expected = distribution.crps_from_quantiles(list(QUANTILES.values()), 45)
    assert metrics["candidate_crps_f"] == pytest.approx(expected)
    assert json.loads((report / "weather_metrics.json").read_text(encoding="utf-8"))["market_columns_read"] == []


def test_market_stage_reconstructs_benchmark_rps_after_weather_score(tmp_path, monkeypatch):
    config_path, keys_path, benchmark_path = inputs(tmp_path)
    report = tmp_path / "report"
    report.mkdir()
    forecast_path = report / "candidate_forecasts.csv"
    row = {
        "station": KEY[0], "event_local_date": KEY[1], "decision_epoch": KEY[2],
        **QUANTILES,
    }
    with forecast_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(row), lineterminator="\n")
        writer.writeheader()
        writer.writerow(row)
    lock = {
        "config_sha256": hashlib.sha256(config_path.read_bytes()).hexdigest(),
        "key_file_sha256": sha256_file(keys_path),
        "forecast_file_sha256": sha256_file(forecast_path),
    }
    (report / "forecast_lock.json").write_text(json.dumps(lock), encoding="utf-8")
    (report / "weather_metrics.json").write_text(json.dumps({
        "verdict_before_market_stage": "INCONCLUSIVE", "gates": {"weather_screen_pass": False}
    }), encoding="utf-8")
    monkeypatch.setattr(market_score, "git_state", lambda: ("market-commit", False, "weather-score-commit"))
    metrics = market_score.score_market(
        config_path=config_path, keys_path=keys_path, benchmark_path=benchmark_path, report_dir=report
    )
    assert metrics["scored_rows"] == 1
    assert metrics["weather_score_commit"] == "weather-score-commit"
    assert metrics["candidate_rps_equal_event_date"] >= 0

