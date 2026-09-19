from __future__ import annotations

import csv
import gzip
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from scripts.research import build_full_history_causal_training_panel_v1 as B


def _write_gzip(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with gzip.open(path, "wt", encoding="ascii") as handle:
        handle.write(text)


def test_execution_month_values_are_contiguous_and_fail_closed() -> None:
    assert B.execution_month_values("2024-11", "2025-02") == [
        "2024-11", "2024-12", "2025-01", "2025-02"
    ]
    with pytest.raises(B.BuildError, match="outside frozen Stage-1 surface"):
        B.execution_month_values("2018-06", "2018-07")
    with pytest.raises(B.BuildError, match="range is reversed"):
        B.execution_month_values("2025-02", "2025-01")


def _page2_line(station: str, local_stamp: str, utc_hm: str, temp: str = "71.0") -> str:
    fields = list(" " * 110)
    fields[5:9] = station
    fields[13:25] = local_stamp
    fields[25:29] = utc_hm
    fields[93:98] = f"{temp:>5}"
    return "".join(fields) + "\n"


def test_prepare_observations_tolerates_explicit_missing_month_and_never_uses_page1(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    station = "KBOS"
    root = tmp_path / "ncei"
    page2 = root / "raw/page2/kbos/2018-07.dat.gz"
    page1 = root / "raw/page1/kbos/2018-07.dat.gz"
    _write_gzip(page2, _page2_line(station, "201807010700", "1200"))
    _write_gzip(page1, _page2_line(station, "201807010715", "1215", "99.0"))
    rows = [
        {"station": station, "target_month": "2018-07", "product": "page2", "status": "ok",
         "stored_object_path": page2.relative_to(root).as_posix(), "stored_object_bytes": page2.stat().st_size,
         "stored_object_sha256": B.sha256_file(page2)},
        {"station": station, "target_month": "2018-07", "product": "page1", "status": "ok",
         "stored_object_path": page1.relative_to(root).as_posix(), "stored_object_bytes": page1.stat().st_size,
         "stored_object_sha256": B.sha256_file(page1)},
        {"station": station, "target_month": "2018-08", "product": "page2", "status": "source_not_listed", "missing_reason": "404"},
    ]
    ledger = root / "terminal_records.jsonl"
    ledger.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
    monkeypatch.setattr(B, "ACCEPTED_NCEI_LEDGER_SHA256", B.sha256_file(ledger))
    monkeypatch.setattr(B, "month_values", lambda *args, **kwargs: ["2018-07", "2018-08"])
    output = tmp_path / "obs.csv.gz"
    manifest = B.prepare_observation_source(station, root, output)
    assert manifest["verdict"] == "PASS"
    assert any(gap["month"] == "2018-08" and gap["product"] == "page2" for gap in manifest["source_gaps"])
    with gzip.open(output, "rt", encoding="utf-8", newline="") as handle:
        prepared = list(csv.DictReader(handle))
    assert len(prepared) == 1
    assert prepared[0]["source_product"] == "page2"
    assert prepared[0]["value"] == "71.0"


def test_missing_label_date_is_reported_and_not_materialized(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    station = "KBOS"
    outcome_root = tmp_path / "outcomes"
    station_file = outcome_root / "stations" / f"daily_max_{station}.csv"
    station_file.parent.mkdir(parents=True)
    with station_file.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=["station", "date", "maxt", "status", "source_retrieved_at_utc"], lineterminator="\n")
        writer.writeheader()
        writer.writerow({"station": station, "date": "2018-07-01", "maxt": "80", "status": "valid", "source_retrieved_at_utc": "2026-09-01T00:00:00+00:00"})
        writer.writerow({"station": station, "date": "2018-07-02", "maxt": "", "status": "missing", "source_retrieved_at_utc": "2026-09-01T00:00:00+00:00"})
    monkeypatch.setattr(B, "inclusive_dates", lambda *args, **kwargs: ["2018-07-01", "2018-07-02"])
    labels, missing, identity = B.load_outcome_labels(station, outcome_root)
    assert identity == B.sha256_file(station_file)
    assert set(labels) == {"2018-07-01"}
    assert missing == ["2018-07-02"]
    assert labels["2018-07-01"]["authoritative_for_kalshi"] == "false"


def test_page2_ok_month_excludes_five_minute_entire_month(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    station = "KBOS"
    root = tmp_path / "ncei"
    p2 = root / "raw/page2/kbos/2018-07.dat.gz"
    five = root / "raw/five_minute/kbos/2018-07.dat.gz"
    _write_gzip(p2, _page2_line(station, "201807010700", "1200", "71.0"))
    # Different timestamp: five-minute must still be ignored for an accepted
    # Page2 month, rather than filling per timestamp.
    five_line = list(" " * 80)
    five_line[5:9] = station
    five_line[13:25] = "201807010705"
    _write_gzip(five, "".join(five_line) + " T00200100 \n")
    ledger = root / "terminal_records.jsonl"
    payload = []
    for product, path in (("page2", p2), ("five_minute", five)):
        payload.append({"station": station, "target_month": "2018-07", "product": product, "status": "ok",
                        "stored_object_path": path.relative_to(root).as_posix(), "stored_object_bytes": path.stat().st_size,
                        "stored_object_sha256": B.sha256_file(path)})
    ledger.write_text("".join(json.dumps(row) + "\n" for row in payload), encoding="utf-8")
    monkeypatch.setattr(B, "ACCEPTED_NCEI_LEDGER_SHA256", B.sha256_file(ledger))
    monkeypatch.setattr(B, "month_values", lambda *args, **kwargs: ["2018-07"])
    output = tmp_path / "obs.csv.gz"
    B.prepare_observation_source(station, root, output)
    with gzip.open(output, "rt", encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    assert len(rows) == 1
    assert rows[0]["source_product"] == "page2"
    assert rows[0]["value"] == "71.0"


def test_five_minute_is_month_fallback_when_page2_non_ok(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    station = "KBOS"
    root = tmp_path / "ncei"
    five = root / "raw/five_minute/kbos/2018-07.dat.gz"
    five_line = list(" " * 80)
    five_line[5:9] = station
    five_line[13:25] = "201807010700"
    _write_gzip(five, "".join(five_line) + " T00200100 \n")
    ledger = root / "terminal_records.jsonl"
    payload = [
        {"station": station, "target_month": "2018-07", "product": "page2", "status": "source_not_listed", "missing_reason": "404"},
        {"station": station, "target_month": "2018-07", "product": "five_minute", "status": "ok",
         "stored_object_path": five.relative_to(root).as_posix(), "stored_object_bytes": five.stat().st_size,
         "stored_object_sha256": B.sha256_file(five)},
    ]
    ledger.write_text("".join(json.dumps(row) + "\n" for row in payload), encoding="utf-8")
    monkeypatch.setattr(B, "ACCEPTED_NCEI_LEDGER_SHA256", B.sha256_file(ledger))
    monkeypatch.setattr(B, "month_values", lambda *args, **kwargs: ["2018-07"])
    output = tmp_path / "obs.csv.gz"
    manifest = B.prepare_observation_source(station, root, output)
    with gzip.open(output, "rt", encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    assert len(rows) == 1
    assert rows[0]["source_product"] == "five_minute"
    assert manifest["counts"]["five_minute_month_fallbacks"] == 1


def test_page2_identical_duplicates_dedupe_and_conflicts_are_excluded(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    station = "KBOS"
    root = tmp_path / "ncei"
    page2 = root / "raw/page2/kbos/2018-07.dat.gz"
    # 12:00 is duplicated identically. 12:05 conflicts and must disappear.
    content = (
        _page2_line(station, "201807010700", "1200", "71.0")
        + _page2_line(station, "201807010700", "1200", "71.0")
        + _page2_line(station, "201807010705", "1205", "72.0")
        + _page2_line(station, "201807010705", "1205", "73.0")
    )
    _write_gzip(page2, content)
    ledger = root / "terminal_records.jsonl"
    payload = {"station": station, "target_month": "2018-07", "product": "page2", "status": "ok",
               "stored_object_path": page2.relative_to(root).as_posix(), "stored_object_bytes": page2.stat().st_size,
               "stored_object_sha256": B.sha256_file(page2)}
    ledger.write_text(json.dumps(payload) + "\n", encoding="utf-8")
    monkeypatch.setattr(B, "ACCEPTED_NCEI_LEDGER_SHA256", B.sha256_file(ledger))
    monkeypatch.setattr(B, "month_values", lambda *args, **kwargs: ["2018-07"])
    output = tmp_path / "obs.csv.gz"
    manifest = B.prepare_observation_source(station, root, output)
    with gzip.open(output, "rt", encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    assert [row["observation_time_utc"] for row in rows] == ["2018-07-01T12:00:00Z"]
    assert manifest["counts"]["page2_duplicate_identical_records"] == 1
    assert manifest["counts"]["page2_conflicting_timestamps"] == 1


def test_page2_exact_short_prefix_duplicate_is_recovered_narrowly(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    station = "KBOS"
    root = tmp_path / "ncei"
    page2 = root / "raw/page2/kbos/2018-07.dat.gz"
    complete = _page2_line(station, "201807010700", "1200", "71.0").rstrip("\n")
    _write_gzip(page2, complete[:40] + "\n" + complete + "\n")
    ledger = root / "terminal_records.jsonl"
    payload = {"station": station, "target_month": "2018-07", "product": "page2", "status": "ok",
               "stored_object_path": page2.relative_to(root).as_posix(), "stored_object_bytes": page2.stat().st_size,
               "stored_object_sha256": B.sha256_file(page2)}
    ledger.write_text(json.dumps(payload) + "\n", encoding="utf-8")
    monkeypatch.setattr(B, "ACCEPTED_NCEI_LEDGER_SHA256", B.sha256_file(ledger))
    monkeypatch.setattr(B, "month_values", lambda *args, **kwargs: ["2018-07"])
    output = tmp_path / "obs.csv.gz"
    manifest = B.prepare_observation_source(station, root, output)
    with gzip.open(output, "rt", encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    assert len(rows) == 1
    assert rows[0]["value"] == "71.0"
    assert manifest["counts"]["page2_duplicate_prefix_fragments"] == 1


def test_page2_unmatched_short_record_still_fails_closed(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    station = "KBOS"
    root = tmp_path / "ncei"
    page2 = root / "raw/page2/kbos/2018-07.dat.gz"
    complete = _page2_line(station, "201807010700", "1200", "71.0")
    _write_gzip(page2, "TRUNCATED\n" + complete)
    ledger = root / "terminal_records.jsonl"
    payload = {"station": station, "target_month": "2018-07", "product": "page2", "status": "ok",
               "stored_object_path": page2.relative_to(root).as_posix(), "stored_object_bytes": page2.stat().st_size,
               "stored_object_sha256": B.sha256_file(page2)}
    ledger.write_text(json.dumps(payload) + "\n", encoding="utf-8")
    monkeypatch.setattr(B, "ACCEPTED_NCEI_LEDGER_SHA256", B.sha256_file(ledger))
    monkeypatch.setattr(B, "month_values", lambda *args, **kwargs: ["2018-07"])
    with pytest.raises(B.BuildError, match="not an exact prefix"):
        B.prepare_observation_source(station, root, tmp_path / "obs.csv.gz")


def test_lav_legacy_hh00_model_init_is_explicitly_excluded_not_relabelled(tmp_path: Path) -> None:
    root = tmp_path / "lav"
    path = root / "201910" / "sample.jsonl.gz"
    path.parent.mkdir(parents=True)
    records = [
        {
            "station": "KATL",
            "model_initialization_utc": "2019-10-01T00:00:00Z",
            "archive_nominal_time_utc": "2019-10-01T00:30:00Z",
        },
        {
            "station": "KATL",
            "model_initialization_utc": "2019-10-01T01:30:00Z",
            "archive_nominal_time_utc": "2019-10-01T01:30:00Z",
        },
    ]
    with gzip.open(path, "wt", encoding="utf-8") as handle:
        for record in records:
            handle.write(json.dumps(record) + "\n")
    index, diagnostics = B.load_lav_root(root, {"KATL"})
    assert list(index) == [("KATL", B.MATERIALIZER.parse_utc("2019-10-01T01:30:00Z"))]
    assert diagnostics == {
        "c1_compatible_hh30_records": 1,
        "legacy_model_init_hh00_excluded": 1,
    }


def _write_forecast_shard(path: Path, rows: list[dict[str, str]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with gzip.open(path, "wt", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def test_cycle_month_cache_window_preserves_boundary_cycle_selection(tmp_path: Path) -> None:
    station = "KATL"
    config = B.panel_config_for_station(station)
    fields = (
        "model", "station", "variable", "member", "cycle_utc", "valid_time_utc",
        "forecast_hour", "value", "assumed_available_at_utc",
        "source_grid_identity_sha256", "grid_identity_basis",
    )

    def row(model: str, cycle: str, available: str, value: str, *, variable: str = "temperature_2m") -> dict[str, str]:
        cycle_dt = datetime.fromisoformat(cycle.replace("Z", "+00:00"))
        valid_dt = datetime(2025, 9, 1, 18, tzinfo=timezone.utc)
        return dict(zip(fields, (
            model, station, variable, "", cycle, valid_dt.strftime("%Y-%m-%dT%H:%M:%SZ"),
            str(int((valid_dt - cycle_dt).total_seconds() // 3600)), value, available,
            config["grid_identity"][model]["sha256"], config["grid_identity"][model]["basis"],
        ), strict=True))

    full_rows = []
    for _cycle_month, cycles in (
        ("2025-08", {"gfs": ("2025-08-31T18:00:00Z", "2025-08-31T21:30:00Z"),
                     "gefs": ("2025-08-31T18:00:00Z", "2025-08-31T21:30:00Z"),
                     "hrrr": ("2025-08-31T23:00:00Z", "2025-08-31T23:45:00Z"),
                     "hrrr_supp": ("2025-08-31T23:00:00Z", "2025-08-31T23:45:00Z")}),
        ("2025-09", {"gfs": ("2025-09-01T00:00:00Z", "2025-09-01T03:30:00Z"),
                     "gefs": ("2025-09-01T00:00:00Z", "2025-09-01T03:30:00Z"),
                     "hrrr": ("2025-09-01T08:00:00Z", "2025-09-01T08:45:00Z"),
                     "hrrr_supp": ("2025-09-01T08:00:00Z", "2025-09-01T08:45:00Z")}),
        ("2025-10", {"gfs": ("2025-10-01T00:00:00Z", "2025-10-01T03:30:00Z"),
                     "gefs": ("2025-10-01T00:00:00Z", "2025-10-01T03:30:00Z"),
                     "hrrr": ("2025-10-01T03:00:00Z", "2025-10-01T03:45:00Z"),
                     "hrrr_supp": ("2025-10-01T03:00:00Z", "2025-10-01T03:45:00Z")}),
    ):
        for model, (cycle, available) in cycles.items():
            variable = "dewpoint_2m" if model == "hrrr_supp" else "temperature_2m"
            full_rows.append(row(model, cycle, available, "70", variable=variable))

    canonical = tmp_path / "forecast_records.csv.gz"
    _write_forecast_shard(canonical, full_rows)
    forecast_manifest = {
        "output": {"bytes": canonical.stat().st_size, "sha256": B.sha256_file(canonical)},
        "forecast_row_count": len(full_rows),
        "checkpoint_sha256": "c" * 64,
    }
    cache_root = tmp_path / "cycle_cache"
    cache = B.prepare_forecast_cycle_month_cache(
        station=station,
        forecast_path=canonical,
        forecast_manifest=forecast_manifest,
        cache_root=cache_root,
        expected_models={"gfs", "gefs", "hrrr", "hrrr_supp"},
    )
    assert sorted(cache["shards"]) == ["2025-08", "2025-09", "2025-10"]
    output = tmp_path / "window.csv.gz"
    window = B.prepare_forecast_window_from_cycle_cache(
        station=station,
        event_dates=["2025-09-01"],
        config=config,
        settlement_rule=B.MATERIALIZER.load_settlement_rules()[station],
        cache_root=cache_root,
        cache_manifest=cache,
        output_path=output,
    )
    assert window["required_cycle_months"] == ["2025-08", "2025-09"]
    assert window["loaded_cycle_months"] == ["2025-08", "2025-09"]
    assert window["cycle_start_utc"] == "2025-08-31T21:00:00Z"
    assert window["cycle_end_utc"] == "2025-09-01T23:00:00Z"
    # The 18Z GFS/GEFS rows are older than the global causal interval and are
    # safely dropped; all cycles that any decision can select remain present.
    assert window["forecast_row_count"] == 6
    assert window["anchor_models_added"] == []

    index, cycle_times, cycle_names, _ = B.PANEL_V2.load_forecast_index(output, config)
    early = B.MATERIALIZER.parse_utc("2025-09-01T09:00:00Z")
    later = B.MATERIALIZER.parse_utc("2025-09-01T10:00:00Z")
    assert B.PANEL_V2.select_latest_cycle(index, cycle_times, cycle_names, "gfs", early, 12) == "2025-09-01T00:00:00Z"
    assert B.PANEL_V2.select_latest_cycle(index, cycle_times, cycle_names, "gfs", later, 12) == "2025-09-01T00:00:00Z"


def test_cycle_window_adds_only_stale_anchor_for_model_absent_from_causal_interval(tmp_path: Path) -> None:
    station = "KATL"
    config = B.panel_config_for_station(station)
    fields = (
        "model", "station", "variable", "member", "cycle_utc", "valid_time_utc",
        "forecast_hour", "value", "assumed_available_at_utc",
        "source_grid_identity_sha256", "grid_identity_basis",
    )

    def row(model: str, cycle: str, available: str, *, variable: str = "temperature_2m") -> dict[str, str]:
        cycle_dt = datetime.fromisoformat(cycle.replace("Z", "+00:00"))
        valid_dt = cycle_dt + timedelta(hours=1)
        return dict(zip(fields, (
            model, station, variable, "", cycle, valid_dt.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "1", "70", available,
            config["grid_identity"][model]["sha256"], config["grid_identity"][model]["basis"],
        ), strict=True))

    # GEFS exists in the canonical source, satisfying global source completeness,
    # but only in an ancient month outside this event window. The window should
    # add exactly one stale GEFS anchor row so the unchanged loader accepts the
    # model set; it remains far outside selection staleness and cannot be chosen.
    full_rows = [
        row("gefs", "2018-07-01T00:00:00Z", "2018-07-01T03:30:00Z"),
        row("gfs", "2025-09-01T00:00:00Z", "2025-09-01T03:30:00Z"),
        row("hrrr", "2025-09-01T08:00:00Z", "2025-09-01T08:45:00Z"),
        row("hrrr_supp", "2025-09-01T08:00:00Z", "2025-09-01T08:45:00Z", variable="dewpoint_2m"),
    ]
    canonical = tmp_path / "forecast_records.csv.gz"
    _write_forecast_shard(canonical, full_rows)
    forecast_manifest = {
        "output": {"bytes": canonical.stat().st_size, "sha256": B.sha256_file(canonical)},
        "forecast_row_count": len(full_rows),
        "checkpoint_sha256": "c" * 64,
    }
    cache_root = tmp_path / "cycle_cache"
    cache = B.prepare_forecast_cycle_month_cache(
        station=station,
        forecast_path=canonical,
        forecast_manifest=forecast_manifest,
        cache_root=cache_root,
        expected_models={"gfs", "gefs", "hrrr", "hrrr_supp"},
    )
    output = tmp_path / "window.csv.gz"
    window = B.prepare_forecast_window_from_cycle_cache(
        station=station,
        event_dates=["2025-09-01"],
        config=config,
        settlement_rule=B.MATERIALIZER.load_settlement_rules()[station],
        cache_root=cache_root,
        cache_manifest=cache,
        output_path=output,
    )
    assert window["anchor_models_added"] == ["gefs"]
    index, cycle_times, cycle_names, _ = B.PANEL_V2.load_forecast_index(output, config)
    decision = B.MATERIALIZER.parse_utc("2025-09-01T09:00:00Z")
    assert B.PANEL_V2.select_latest_cycle(index, cycle_times, cycle_names, "gefs", decision, 12) is None


def test_required_cycle_months_include_next_utc_month_for_late_west_coast_decision() -> None:
    station = "KLAX"
    config = B.panel_config_for_station(station)
    months = B.required_forecast_cycle_months(
        event_dates=["2025-01-31"],
        config=config,
        settlement_rule=B.MATERIALIZER.load_settlement_rules()[station],
    )
    assert months == ["2025-01", "2025-02"]


def test_observation_month_cache_preserves_fixed_lst_month_surface(tmp_path: Path) -> None:
    station = "KATL"
    config = B.panel_config_for_station(station)
    source = tmp_path / "observations.csv.gz"
    rows = [
        {
            "station": station,
            "observation_time_utc": "2025-09-01T05:00:00Z",
            "local_standard_time": "2025-09-01T00:00:00",
            "assumed_available_at_utc": "2025-09-01T05:15:00Z",
            "availability_method": "test",
            "causal_availability_certified": "false",
            "variable": "temperature_2m",
            "value": "70",
            "unit": "degF",
            "source_quality_flag": "",
            "source_product": "page2",
            "source_artifact_path": "a",
            "source_artifact_sha256": "a" * 64,
            "source_terminal_ledger_sha256": "b" * 64,
        },
        {
            "station": station,
            "observation_time_utc": "2025-10-01T05:00:00Z",
            "local_standard_time": "2025-10-01T00:00:00",
            "assumed_available_at_utc": "2025-10-01T05:15:00Z",
            "availability_method": "test",
            "causal_availability_certified": "false",
            "variable": "temperature_2m",
            "value": "71",
            "unit": "degF",
            "source_quality_flag": "",
            "source_product": "page2",
            "source_artifact_path": "b",
            "source_artifact_sha256": "c" * 64,
            "source_terminal_ledger_sha256": "b" * 64,
        },
    ]
    _write_forecast_shard(source, rows)
    manifest = {
        "row_count": 2,
        "output": {
            "bytes": source.stat().st_size,
            "sha256": B.sha256_file(source),
        },
    }
    cache_root = tmp_path / "obs-cache"
    cache = B.prepare_observation_month_cache(
        station=station,
        observation_path=source,
        observation_manifest=manifest,
        cache_root=cache_root,
    )
    assert sorted(cache["shards"]) == ["2025-09", "2025-10"]
    september = B.load_observation_month_from_cache(
        station=station,
        event_month="2025-09",
        event_dates=["2025-09-01"],
        config=config,
        cache_root=cache_root,
        cache_manifest=cache,
    )
    assert list(september) == ["2025-09-01"]
    assert september["2025-09-01"][0]["_value"] == 70.0
    assert B.load_observation_month_from_cache(
        station=station,
        event_month="2025-11",
        event_dates=["2025-11-01"],
        config=config,
        cache_root=cache_root,
        cache_manifest=cache,
    ) == {}
