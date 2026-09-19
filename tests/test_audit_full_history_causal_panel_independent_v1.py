from __future__ import annotations

import csv
import gzip
import hashlib
import io
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from scripts.research import audit_full_history_causal_panel_independent_v1 as audit


STATION = "KATL"
EVENT_DATE = "2025-01-02"
DECISION = "2025-01-02T20:00:00Z"


@pytest.fixture(autouse=True)
def _synthetic_expected_surface(monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep unit fixtures tiny while production defaults remain strict 8x96."""
    monkeypatch.setattr(audit, "C1_STATIONS", (STATION,))
    monkeypatch.setattr(audit, "EXPECTED_MONTHS", ("2025-01",))


def _write_csv(path: Path, rows: list[dict[str, object]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fields = list(rows[0])
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def _write_gzip_csv(path: Path, rows: list[dict[str, object]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fields = list(rows[0])
    with path.open("wb") as raw:
        with gzip.GzipFile(filename="", fileobj=raw, mode="wb", mtime=0) as compressed:
            with io.TextIOWrapper(compressed, encoding="utf-8", newline="") as text:
                writer = csv.DictWriter(text, fieldnames=fields, lineterminator="\n")
                writer.writeheader()
                writer.writerows(rows)


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _fixture(tmp_path: Path) -> dict[str, Path]:
    rules_path = tmp_path / "rules.json"
    rules_doc = {
        "window_operator": "fixed_local_standard_time",
        "rules": {
            STATION: {
                "civil_timezone": "America/New_York",
                "standard_utc_offset_minutes": -300,
            }
        },
    }
    rules_path.write_text(json.dumps(rules_doc, sort_keys=True), encoding="utf-8")
    rules_sha = _sha(rules_path)

    identities = {"forecast": "f" * 64, "observations": "o" * 64, "labels": "l" * 64}
    row = {
        "station": STATION,
        "event_local_date": EVENT_DATE,
        "decision_time_utc": DECISION,
        "current_temp_f": "71.0",
        "hrrr_remaining_max_f": "74.0",
        "gfs_remaining_max_f": "72.0",
        "gefs_mean_max_f": "",
        "gefs_std_max_f": "",
        "hrrr_supp_dewpoint_f": "",
        "hrrr_supp_u_wind_ms": "",
        "hrrr_supp_v_wind_ms": "",
        "hrrr_supp_cloud_pct": "",
        "consensus_remaining_max_f": "73.0",
        "model_disagreement_std_f": "1.0",
        "is_missing_hrrr": "0",
        "is_missing_hrrr_supp": "1",
        "is_missing_gfs": "0",
        "is_missing_gefs": "1",
        "lav_selected_initialization_utc": "2025-01-02T19:30:00Z",
        "lav_selected_availability_time_utc": "2025-01-02T20:00:00Z",
        "lav_required_valid_count": "9",
        "lav_available_required_count": "9",
        "lav_coverage_complete": "true",
        "label_max_temp_f": "74.0",
        "label_available_at_utc": "2025-01-03T06:00:00Z",
        "label_authoritative_for_kalshi": "false",
        "label_proxy_reason": "acis_proxy",
        "label_settlement_source": "ACIS",
        "forecast_source_identity_sha256": identities["forecast"],
        "observation_source_identity_sha256": identities["observations"],
        "label_source_identity_sha256": identities["labels"],
        "row_status": "complete",
        "missing_reason": "",
    }
    panel_root = tmp_path / "panel"
    partition_dir = panel_root / f"station={STATION}" / "month=2025-01"
    data_path = partition_dir / "training_view.csv.gz"
    _write_gzip_csv(data_path, [row])
    contract = {
        "schema_version": 1,
        "materializer": "full_history_causal_training_panel_v1",
        "station": STATION,
        "month": "2025-01",
        "lav_primary_delay_minutes": 30,
        "lav_older_run_fallback": False,
        "settlement_rule_sha256": rules_sha,
        "settlement_rule": rules_doc["rules"][STATION],
        "source_identities": identities,
        "labels": {"role": "outcome_only", "market_authoritative": False},
    }
    contract_sha = hashlib.sha256(audit.canonical_json_bytes(contract)).hexdigest()
    manifest = {
        "schema_version": 1,
        "partition_id": f"{STATION}:2025-01",
        "verdict": "PASS",
        "stage": 1,
        "model_scoring_performed": False,
        "contract": contract,
        "contract_sha256": contract_sha,
        "row_count": 1,
        "source_identities": identities,
        "output": {"bytes": data_path.stat().st_size, "sha256": _sha(data_path)},
    }
    manifest_path = partition_dir / "manifest.json"
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")

    forecast = tmp_path / "forecast.csv"
    _write_csv(
        forecast,
        [
            {"model": "hrrr", "station": STATION, "cycle_utc": "2025-01-02T18:00:00Z", "valid_time_utc": "2025-01-02T21:00:00Z", "assumed_available_at_utc": "2025-01-02T18:45:00Z", "value": "73", "variable": "temperature_2m", "member": "", "source_grid_identity_sha256": "h" * 64},
            {"model": "hrrr", "station": STATION, "cycle_utc": "2025-01-02T19:00:00Z", "valid_time_utc": "2025-01-02T21:00:00Z", "assumed_available_at_utc": "2025-01-02T19:45:00Z", "value": "74", "variable": "temperature_2m", "member": "", "source_grid_identity_sha256": "h" * 64},
            {"model": "gfs", "station": STATION, "cycle_utc": "2025-01-02T16:00:00Z", "valid_time_utc": "2025-01-02T21:00:00Z", "assumed_available_at_utc": "2025-01-02T19:30:00Z", "value": "72", "variable": "temperature_2m", "member": "", "source_grid_identity_sha256": "g" * 64},
        ],
    )

    observations = tmp_path / "observations.csv"
    _write_csv(
        observations,
        [
            {"station": STATION, "observation_time_utc": "2025-01-02T19:20:00Z", "assumed_available_at_utc": "2025-01-02T19:35:00Z", "value": "70.0", "source_product": "page2"},
            {"station": STATION, "observation_time_utc": "2025-01-02T19:40:00Z", "assumed_available_at_utc": "2025-01-02T19:55:00Z", "value": "71.0", "source_product": "five_minute"},
            {"station": STATION, "observation_time_utc": "2025-01-02T19:50:00Z", "assumed_available_at_utc": "2025-01-02T20:05:00Z", "value": "72.0", "source_product": "five_minute"},
        ],
    )

    outcome_root = tmp_path / "outcomes" / "stations"
    outcome = outcome_root / f"daily_max_{STATION}.csv"
    _write_csv(outcome, [{"station": STATION, "date": EVENT_DATE, "maxt": "74.0", "status": "valid"}])

    lav = tmp_path / "lav.jsonl"
    valid_times = [datetime(2025, 1, 2, 20, tzinfo=timezone.utc) + timedelta(hours=i) for i in range(25)]
    lav_row = {
        "station": STATION,
        "model_initialization_utc": "2025-01-02T19:30:00Z",
        "archive_nominal_time_utc": "2025-01-02T19:30:00Z",
        "valid_times_utc": [audit.format_utc(value) for value in valid_times],
        "temperature_2m_f": [72.0] * len(valid_times),
    }
    lav.write_text(json.dumps(lav_row) + "\n", encoding="utf-8")
    top_manifest = tmp_path / "PANEL_MANIFEST.json"
    top_manifest.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "panel_id": "full_history_causal_training_panel_v1",
                "verdict": "PASS",
                "stage": 1,
                "model_scoring_performed": False,
                "stations": [STATION],
                "partition_count": 1,
                "station_summaries": {
                    STATION: {
                        "forecast": {"sha256": _sha(forecast)},
                        "partitions": [{"month": "2025-01", "rows": 1, "sha256": _sha(data_path)}],
                    }
                },
            }
        ),
        encoding="utf-8",
    )
    return {
        "rules": rules_path,
        "panel": panel_root,
        "manifest": manifest_path,
        "data": data_path,
        "forecast": forecast,
        "observations": observations,
        "outcomes": outcome_root.parent,
        "lav": lav,
        "top_manifest": top_manifest,
    }


def _refresh_partition_bindings(paths: dict[str, Path]) -> None:
    manifest = json.loads(paths["manifest"].read_text(encoding="utf-8"))
    manifest["row_count"] = len(audit.read_csv(paths["data"]))
    manifest["output"] = {"bytes": paths["data"].stat().st_size, "sha256": _sha(paths["data"])}
    paths["manifest"].write_text(json.dumps(manifest), encoding="utf-8")
    top = json.loads(paths["top_manifest"].read_text(encoding="utf-8"))
    top["station_summaries"][STATION]["partitions"][0].update(
        {"rows": manifest["row_count"], "sha256": manifest["output"]["sha256"]}
    )
    top["station_summaries"][STATION]["forecast"]["sha256"] = _sha(paths["forecast"])
    paths["top_manifest"].write_text(json.dumps(top), encoding="utf-8")


def _run(paths: dict[str, Path]) -> dict[str, object]:
    return audit.run_audit(
        panel_root=paths["panel"],
        settlement_rules_path=paths["rules"],
        forecast_records_path=paths["forecast"],
        observation_records_path=paths["observations"],
        outcome_root=paths["outcomes"],
        lav_root=paths["lav"],
        max_samples=8,
    )


def test_fixture_audit_passes_all_independent_causal_checks(tmp_path: Path) -> None:
    paths = _fixture(tmp_path)
    report = _run(paths)
    assert report["verdict"] == "PASS"
    assert report["partition_rows_scanned_for_duplicate_keys"] == 1
    assert report["duplicate_key_count"] == 0
    assert set(report["checks"].values()) == {"PASS"}
    sampled = report["sampled_decisions"][0]
    assert sampled["forecast_selected_cycles"]["hrrr"] == "2025-01-02T19:00:00Z"
    assert sampled["current_observation_time_utc"] == "2025-01-02T19:40:00Z"
    assert sampled["lav_initialization_utc"] == "2025-01-02T19:30:00Z"
    assert sampled["lav_required_hour_count"] == 9


def test_missing_expected_partition_fails_closed(tmp_path: Path) -> None:
    paths = _fixture(tmp_path)
    paths["data"].unlink()
    with pytest.raises(audit.AuditError, match="all-eight partition surface mismatch"):
        _run(paths)


def test_missing_top_panel_manifest_fails_closed(tmp_path: Path) -> None:
    paths = _fixture(tmp_path)
    paths["top_manifest"].unlink()
    with pytest.raises(audit.AuditError, match="top PANEL_MANIFEST.json missing"):
        _run(paths)


def test_explicit_missing_row_remains_eligible_for_direct_source_sampling(tmp_path: Path) -> None:
    paths = _fixture(tmp_path)
    rows = audit.read_csv(paths["data"])
    rows[0]["row_status"] = "explicit_missing"
    rows[0]["missing_reason"] = "missing_temp_slope_60m"
    _write_gzip_csv(paths["data"], rows)
    _refresh_partition_bindings(paths)
    report = _run(paths)
    assert report["sample_policy"]["eligible_explicit_missing_rows"] == 1
    assert report["sample_policy"]["sampled_explicit_missing_rows"] == 1
    assert report["sampled_decisions"][0]["row_status"] == "explicit_missing"


def test_stale_forecast_cycle_fails_closed(tmp_path: Path) -> None:
    paths = _fixture(tmp_path)
    forecast_rows = audit.read_csv(paths["forecast"])
    for row in forecast_rows:
        if row["model"] == "hrrr":
            row["cycle_utc"] = "2025-01-02T12:00:00Z"
            row["assumed_available_at_utc"] = "2025-01-02T12:45:00Z"
    _write_csv(paths["forecast"], forecast_rows)
    _refresh_partition_bindings(paths)
    with pytest.raises(audit.AuditError, match="forecast missingness mismatch: hrrr"):
        _run(paths)


def test_direct_forecast_value_mismatch_fails_closed(tmp_path: Path) -> None:
    paths = _fixture(tmp_path)
    rows = audit.read_csv(paths["data"])
    rows[0]["hrrr_remaining_max_f"] = "999.0"
    _write_gzip_csv(paths["data"], rows)
    _refresh_partition_bindings(paths)
    with pytest.raises(audit.AuditError, match="forecast value mismatch: hrrr_remaining_max_f"):
        _run(paths)


def test_far_forecast_cycle_is_stream_filtered_before_value_parsing(tmp_path: Path) -> None:
    paths = _fixture(tmp_path)
    rows = audit.read_csv(paths["forecast"])
    far = dict(rows[0])
    far.update(
        {
            "cycle_utc": "2019-01-01T00:00:00Z",
            "valid_time_utc": "2019-01-01T01:00:00Z",
            "assumed_available_at_utc": "2019-01-01T00:45:00Z",
            "value": "not-a-number",
        }
    )
    _write_csv(paths["forecast"], [*rows, far])
    _refresh_partition_bindings(paths)
    report = _run(paths)
    assert report["verdict"] == "PASS"


def test_direct_forecast_loader_does_not_materialize_source_with_read_csv(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    paths = _fixture(tmp_path)
    expected_sha = audit.sha256_file(paths["forecast"])

    def forbidden_read_csv(_path: Path) -> list[dict[str, str]]:
        raise AssertionError("forecast loader must stream rather than call read_csv")

    monkeypatch.setattr(audit, "read_csv", forbidden_read_csv)
    records, hashes = audit.load_forecast_records(
        paths["forecast"],
        {STATION},
        {"2025-01"},
        {STATION: expected_sha},
        {STATION: [audit.parse_utc("2025-01-02T20:00:00Z")]},
    )
    assert records
    assert hashes == {STATION: expected_sha}


def test_partition_sha_manifest_identity_fails_closed(tmp_path: Path) -> None:
    paths = _fixture(tmp_path)
    manifest = json.loads(paths["manifest"].read_text(encoding="utf-8"))
    manifest["output"]["sha256"] = "0" * 64
    paths["manifest"].write_text(json.dumps(manifest), encoding="utf-8")
    top = json.loads(paths["top_manifest"].read_text(encoding="utf-8"))
    top["station_summaries"][STATION]["partitions"][0]["sha256"] = "0" * 64
    paths["top_manifest"].write_text(json.dumps(top), encoding="utf-8")
    with pytest.raises(audit.AuditError, match="SHA-256 mismatch"):
        _run(paths)


def test_duplicate_panel_key_fails_closed(tmp_path: Path) -> None:
    paths = _fixture(tmp_path)
    rows = audit.read_csv(paths["data"])
    _write_gzip_csv(paths["data"], [rows[0], rows[0]])
    manifest = json.loads(paths["manifest"].read_text(encoding="utf-8"))
    manifest["row_count"] = 2
    manifest["output"] = {"bytes": paths["data"].stat().st_size, "sha256": _sha(paths["data"])}
    paths["manifest"].write_text(json.dumps(manifest), encoding="utf-8")
    _refresh_partition_bindings(paths)
    with pytest.raises(audit.AuditError, match="duplicate panel key"):
        _run(paths)


def test_future_observation_is_not_selected(tmp_path: Path) -> None:
    paths = _fixture(tmp_path)
    report = _run(paths)
    assert report["sampled_decisions"][0]["current_observation_time_utc"] == "2025-01-02T19:40:00Z"


def test_raw_ncei_page2_ok_month_ignores_five_minute_entire_month(tmp_path: Path) -> None:
    root = tmp_path / "ncei"
    page2 = root / "raw/page2/katl/2025-01.dat.gz"
    five = root / "raw/five_minute/katl/2025-01.dat.gz"
    page2.parent.mkdir(parents=True)
    five.parent.mkdir(parents=True)

    page2_line = list(" " * 110)
    page2_line[5:9] = STATION
    page2_line[13:25] = "202501021440"  # EST -> 19:40 UTC
    page2_line[25:29] = "1940"
    page2_line[93:98] = " 71.0"
    full_page2 = "".join(page2_line)
    with gzip.open(page2, "wt", encoding="ascii") as handle:
        handle.write(full_page2[:40] + "\n")
        handle.write(full_page2 + "\n")

    five_line = list(" " * 80)
    five_line[5:9] = STATION
    five_line[13:25] = "202501021445"  # 19:45 UTC
    five_text = "".join(five_line) + " T00200 "  # 20.0 C = 68 F
    with gzip.open(five, "wt", encoding="ascii") as handle:
        handle.write(five_text + "\n")

    terminal = root / "terminal_records.jsonl"
    terminal.write_text(
        "\n".join(
            json.dumps(
                {
                    "status": "ok",
                    "station": STATION,
                    "target_month": "2025-01",
                    "product": product,
                    "stored_object_path": path.relative_to(root).as_posix(),
                    "stored_object_sha256": _sha(path),
                }
            )
            for product, path in (("page2", page2), ("five_minute", five))
        )
        + "\n",
        encoding="utf-8",
    )
    rules = {STATION: {"standard_utc_offset_minutes": -300}}
    rows = audit.load_observation_records(root, rules, {STATION}, {"2025-01"})
    assert len(rows) == 1
    assert rows[0]["observation_time_utc"] == "2025-01-02T19:40:00Z"
    assert rows[0]["value"] == "71.0"
    assert rows[0]["source_product"] == "page2"


def test_raw_ncei_unmatched_short_page2_record_fails_closed(tmp_path: Path) -> None:
    root = tmp_path / "ncei"
    page2 = root / "raw/page2/katl/2025-01.dat.gz"
    page2.parent.mkdir(parents=True)
    page2_line = list(" " * 110)
    page2_line[5:9] = STATION
    page2_line[13:25] = "202501021440"
    page2_line[25:29] = "1940"
    page2_line[93:98] = " 71.0"
    with gzip.open(page2, "wt", encoding="ascii") as handle:
        handle.write("TRUNCATED\n")
        handle.write("".join(page2_line) + "\n")
    (root / "terminal_records.jsonl").write_text(
        json.dumps({"status": "ok", "station": STATION, "target_month": "2025-01", "product": "page2",
                    "stored_object_path": page2.relative_to(root).as_posix(), "stored_object_sha256": _sha(page2)}) + "\n",
        encoding="utf-8",
    )
    with pytest.raises(audit.AuditError, match="not an exact prefix"):
        audit.load_observation_records(
            root, {STATION: {"standard_utc_offset_minutes": -300}}, {STATION}, {"2025-01"}
        )


def test_raw_ncei_five_minute_is_month_fallback_when_page2_non_ok(tmp_path: Path) -> None:
    root = tmp_path / "ncei"
    five = root / "raw/five_minute/katl/2025-01.dat.gz"
    five.parent.mkdir(parents=True)
    five_line = list(" " * 80)
    five_line[5:9] = STATION
    five_line[13:25] = "202501021445"
    with gzip.open(five, "wt", encoding="ascii") as handle:
        handle.write("".join(five_line) + " T02000100 \n")
    entries = [
        {"status": "source_not_listed", "station": STATION, "target_month": "2025-01", "product": "page2"},
        {"status": "ok", "station": STATION, "target_month": "2025-01", "product": "five_minute",
         "stored_object_path": five.relative_to(root).as_posix(), "stored_object_sha256": _sha(five)},
    ]
    (root / "terminal_records.jsonl").write_text(
        "".join(json.dumps(row) + "\n" for row in entries), encoding="utf-8"
    )
    rows = audit.load_observation_records(
        root, {STATION: {"standard_utc_offset_minutes": -300}}, {STATION}, {"2025-01"}
    )
    assert len(rows) == 1
    assert rows[0]["source_product"] == "five_minute"


def test_raw_ncei_ignores_page1_and_page2_wins_same_timestamp(tmp_path: Path) -> None:
    root = tmp_path / "ncei"
    entries = []
    for product, temp in (("page1", "99.0"), ("page2", "71.0")):
        path = root / f"raw/{product}/katl/2025-01.dat.gz"
        path.parent.mkdir(parents=True, exist_ok=True)
        line = list(" " * 110)
        line[5:9] = STATION
        line[13:25] = "202501021440"
        line[25:29] = "1940"
        line[93:98] = f"{temp:>5}"
        with gzip.open(path, "wt", encoding="ascii") as handle:
            handle.write("".join(line) + "\n")
        entries.append({"status": "ok", "station": STATION, "target_month": "2025-01", "product": product, "stored_object_path": path.relative_to(root).as_posix(), "stored_object_sha256": _sha(path)})
    five = root / "raw/five_minute/katl/2025-01.dat.gz"
    five.parent.mkdir(parents=True, exist_ok=True)
    line = list(" " * 80)
    line[5:9] = STATION
    line[13:25] = "202501021440"
    with gzip.open(five, "wt", encoding="ascii") as handle:
        handle.write("".join(line) + " T00200 \n")
    entries.append({"status": "ok", "station": STATION, "target_month": "2025-01", "product": "five_minute", "stored_object_path": five.relative_to(root).as_posix(), "stored_object_sha256": _sha(five)})
    (root / "terminal_records.jsonl").write_text("".join(json.dumps(row) + "\n" for row in entries), encoding="utf-8")
    rows = audit.load_observation_records(root, {STATION: {"standard_utc_offset_minutes": -300}}, {STATION}, {"2025-01"})
    assert len(rows) == 1
    assert rows[0]["source_product"] == "page2"
    assert rows[0]["value"] == "71.0"


def test_raw_ncei_stored_object_tamper_fails_closed(tmp_path: Path) -> None:
    root = tmp_path / "ncei"
    page2 = root / "raw/page2/katl/2025-01.dat.gz"
    page2.parent.mkdir(parents=True)
    line = list(" " * 110)
    line[5:9] = STATION
    line[13:25] = "202501021440"
    line[25:29] = "1940"
    line[93:98] = " 71.0"
    with gzip.open(page2, "wt", encoding="ascii") as handle:
        handle.write("".join(line) + "\n")
    expected_sha = _sha(page2)
    (root / "terminal_records.jsonl").write_text(json.dumps({"status": "ok", "station": STATION, "target_month": "2025-01", "product": "page2", "stored_object_path": page2.relative_to(root).as_posix(), "stored_object_sha256": expected_sha}) + "\n", encoding="utf-8")
    page2.write_bytes(page2.read_bytes() + b"tamper")
    with pytest.raises(audit.AuditError, match="SHA mismatch"):
        audit.load_observation_records(root, {STATION: {"standard_utc_offset_minutes": -300}}, {STATION}, {"2025-01"})


def test_independent_observation_qc_requires_causal_spike_confirmation() -> None:
    base = datetime(2025, 1, 2, 19, 40, tzinfo=timezone.utc)

    def obs(minutes: int, value: float) -> dict:
        observed = base + timedelta(minutes=minutes)
        return {
            "station": STATION,
            "observation_time_utc": audit.format_utc(observed),
            "assumed_available_at_utc": audit.format_utc(observed),
            "value": str(value),
            "source_product": "page2",
            "_observed": observed,
            "_available": observed,
        }

    prior = [obs(0, 70.0), obs(2, 70.5), obs(4, 69.5)]
    spike = obs(6, 82.0)
    accepted, rejected = audit.apply_observation_qc_independent([*prior, spike])
    assert spike in rejected
    assert spike not in accepted

    confirmation = obs(9, 81.0)
    accepted, rejected = audit.apply_observation_qc_independent([*prior, spike, confirmation])
    assert spike in accepted
    assert spike not in rejected


def test_label_available_at_decision_fails_closed(tmp_path: Path) -> None:
    paths = _fixture(tmp_path)
    rows = audit.read_csv(paths["data"])
    rows[0]["label_available_at_utc"] = DECISION
    _write_gzip_csv(paths["data"], rows)
    manifest = json.loads(paths["manifest"].read_text(encoding="utf-8"))
    manifest["output"] = {"bytes": paths["data"].stat().st_size, "sha256": _sha(paths["data"])}
    paths["manifest"].write_text(json.dumps(manifest), encoding="utf-8")
    _refresh_partition_bindings(paths)
    with pytest.raises(audit.AuditError, match="outcome label was available"):
        _run(paths)


def test_incomplete_required_lav_hour_fails_closed(tmp_path: Path) -> None:
    paths = _fixture(tmp_path)
    lav = json.loads(paths["lav"].read_text(encoding="utf-8"))
    lav["valid_times_utc"].remove("2025-01-03T04:00:00Z")
    lav["temperature_2m_f"].pop()
    # Keep vectors equal length while deliberately removing a required hour.
    lav["valid_times_utc"] = lav["valid_times_utc"][:8]
    lav["temperature_2m_f"] = lav["temperature_2m_f"][:8]
    paths["lav"].write_text(json.dumps(lav) + "\n", encoding="utf-8")
    with pytest.raises(audit.AuditError, match="lacks required hourly valid times"):
        _run(paths)


def test_cli_writes_final_panel_audit_json_from_fixture_sources(tmp_path: Path) -> None:
    paths = _fixture(tmp_path)
    output = tmp_path / "FINAL_PANEL_AUDIT.json"
    rc = audit.main(
        [
            "--panel-root", str(paths["panel"]),
            "--settlement-rules", str(paths["rules"]),
            "--forecast-records", str(paths["forecast"]),
            "--observation-records", str(paths["observations"]),
            "--outcome-root", str(paths["outcomes"]),
            "--lav-root", str(paths["lav"]),
            "--max-samples", "1",
            "--output", str(output),
        ]
    )
    assert rc == 0
    report = json.loads(output.read_text(encoding="ascii"))
    assert report["verdict"] == "PASS"
    assert report["sample_policy"]["sampled_rows"] == 1
