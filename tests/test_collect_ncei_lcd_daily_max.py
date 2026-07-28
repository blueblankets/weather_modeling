from __future__ import annotations

import importlib.util
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pytest


MODULE_PATH = (
    Path(__file__).resolve().parents[1]
    / "scripts"
    / "research"
    / "collect_ncei_lcd_daily_max.py"
)
SPEC = importlib.util.spec_from_file_location("collect_ncei_lcd_daily_max", MODULE_PATH)
assert SPEC and SPEC.loader
lcd = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = lcd
SPEC.loader.exec_module(lcd)


UTC = timezone.utc
FIXED_TIME = datetime(2026, 7, 27, 3, 0, tzinfo=UTC)
CSV_HEADER = (
    '"STATION","DATE","LATITUDE","LONGITUDE","ELEVATION","NAME",'
    '"REPORT_TYPE","SOURCE","HourlyDryBulbTemperature",'
    '"DailyMaximumDryBulbTemperature","REM"\n'
)
STATION_ROWS = {
    "KATL": "USW00013874  33.6297  -84.4422  308.2    "
    "ATLANTA HARTSFIELD-JACKSON INT         72219",
    "KDEN": "USW00003017  39.8467 -104.6561 1647.1    "
    "DENVER INTL AP                         72565",
    "KLAX": "USW00023174  33.9381 -118.3867   29.6    "
    "LOS ANGELES INTL AP                    72295",
}
SOURCE_COORDS = {
    "KATL": ("33.6301", "-84.4418", "ATLANTA HARTSFIELD INTERNATIONAL AIRPORT, GA US"),
    "KDEN": ("39.8466", "-104.6562", "DENVER INTERNATIONAL AIRPORT, CO US"),
    "KLAX": ("33.9380", "-118.3888", "LOS ANGELES INTERNATIONAL AIRPORT, CA US"),
}


class Response:
    def __init__(
        self,
        status_code: int,
        content: bytes = b"",
        headers: dict[str, str] | None = None,
    ) -> None:
        self.status_code = status_code
        self.content = content
        self.headers = headers or {}


class Session:
    def __init__(
        self,
        *,
        station_list: bytes,
        source_payloads: dict[str, bytes],
        failing_url: str | None = None,
    ) -> None:
        self.station_list = station_list
        self.source_payloads = source_payloads
        self.failing_url = failing_url
        self.calls: list[tuple[str, dict[str, Any]]] = []

    def get(self, url: str, **kwargs: Any) -> Response:
        self.calls.append((url, kwargs))
        if url == self.failing_url:
            return Response(503, b"temporarily unavailable")
        if url == lcd.STATION_LIST_URL:
            return Response(
                200,
                self.station_list,
                {
                    "Content-Length": str(len(self.station_list)),
                    "ETag": '"stations"',
                    "Last-Modified": "Sun, 26 Jul 2026 00:00:00 GMT",
                },
            )
        payload = self.source_payloads[url]
        return Response(
            200,
            payload,
            {
                "Content-Length": str(len(payload)),
                "Content-Type": "text/csv",
                "ETag": '"source"',
                "Last-Modified": "Tue, 29 Jul 2025 16:43:10 GMT",
            },
        )


def fixed_now() -> datetime:
    return FIXED_TIME


def station_list_payload() -> bytes:
    return ("\n".join(STATION_ROWS.values()) + "\n").encode()


def source_csv(
    station: str,
    rows: list[tuple[str, str, str]],
) -> bytes:
    identity = lcd.LCD_STATIONS[station].lcd_station_id
    latitude, longitude, name = SOURCE_COORDS[station]
    body = [CSV_HEADER]
    for target_date, report_type, daily_max in rows:
        body.append(
            f'"{identity}","{target_date}T00:00:00","{latitude}",'
            f'"{longitude}","1.0","{name}","{report_type}","","18.0",'
            f'"{daily_max}","exact source remark"\n'
        )
    return "".join(body).encode()


def minimal_config_rows() -> list[dict[str, str]]:
    _config, panel = lcd.load_frozen_panel(lcd.DEFAULT_CONFIG)
    return panel


def all_source_payloads(panel: list[dict[str, Any]]) -> dict[str, bytes]:
    grouped: dict[tuple[str, int], list[str]] = {}
    for row in panel:
        grouped.setdefault((row["station"], row["year"]), []).append(row["target_date"])
    payloads: dict[str, bytes] = {}
    for (station, year), dates in grouped.items():
        identity = lcd.LCD_STATIONS[station].lcd_station_id
        url = lcd.LCD_FILE_TEMPLATE.format(year=year, lcd_station_id=identity)
        payloads[url] = source_csv(
            station,
            [(target_date, "SOD", "21.1") for target_date in sorted(dates)],
        )
    return payloads


def test_checked_in_config_is_exact_360_station_date_panel() -> None:
    _config, panel = lcd.load_frozen_panel(lcd.DEFAULT_CONFIG)
    assert len(panel) == 360
    assert {row["station"] for row in panel} == {"KATL", "KDEN", "KLAX"}
    assert len({row["target_date"] for row in panel}) == 120
    assert len({(row["station"], row["target_date"]) for row in panel}) == 360


def test_station_list_fixes_exact_noaa_identifiers() -> None:
    config, _panel = lcd.load_frozen_panel(lcd.DEFAULT_CONFIG)
    metadata = lcd.parse_station_list(station_list_payload())
    verified = lcd.validate_station_identities(metadata, config)
    assert verified["KATL"]["lcd_station_id"] == "USW00013874"
    assert verified["KDEN"]["lcd_station_id"] == "USW00003017"
    assert verified["KLAX"]["lcd_station_id"] == "USW00023174"


@pytest.mark.parametrize(
    ("station", "replacement"),
    [
        ("KATL", "USW00013864"),
        ("KDEN", "USW00003016"),
        ("KLAX", "USW00023173"),
    ],
)
def test_neighboring_station_is_never_accepted(station: str, replacement: str) -> None:
    config, _panel = lcd.load_frozen_panel(lcd.DEFAULT_CONFIG)
    lines = STATION_ROWS.copy()
    lines[station] = lines[station].replace(
        lcd.LCD_STATIONS[station].lcd_station_id, replacement
    )
    metadata = lcd.parse_station_list(("\n".join(lines.values()) + "\n").encode())
    with pytest.raises(lcd.StationIdentityError):
        lcd.validate_station_identities(metadata, config)


def test_uses_exact_sod_daily_summary_not_hourly_max() -> None:
    payload = source_csv(
        "KATL",
        [
            ("2023-02-02", "FM-15", "99.9"),
            ("2023-02-02", "SOD", "21.1"),
        ],
    )
    parsed = lcd.parse_lcd_source(
        payload, station="KATL", target_dates=["2023-02-02"]
    )
    row = parsed["2023-02-02"]
    assert row["status"] == "ok"
    assert row["daily_max_dry_bulb_c"] == 21.1
    assert row["daily_max_dry_bulb_f"] == 69.98
    assert row["source_report_type"] == "SOD"
    assert '"SOD"' in row["raw_record"]
    assert "99.9" not in row["raw_record"]


def test_embedded_newline_in_raw_csv_record_is_preserved() -> None:
    identity = lcd.LCD_STATIONS["KATL"].lcd_station_id
    payload = (
        CSV_HEADER
        + f'"{identity}","2023-02-02T00:00:00","33.6301","-84.4418",'
        '"1.0","ATLANTA HARTSFIELD INTERNATIONAL AIRPORT, GA US","SOD",'
        '"","","21.1","first line\nsecond line"\n'
    ).encode()
    parsed = lcd.parse_lcd_source(
        payload, station="KATL", target_dates=["2023-02-02"]
    )
    assert parsed["2023-02-02"]["status"] == "ok"
    assert "first line\nsecond line" in parsed["2023-02-02"]["raw_record"]


def test_missing_and_duplicate_daily_rows_are_explicit() -> None:
    payload = source_csv(
        "KDEN",
        [
            ("2023-02-02", "SOD", "10.0"),
            ("2023-02-02", "SOD", "10.1"),
        ],
    )
    parsed = lcd.parse_lcd_source(
        payload,
        station="KDEN",
        target_dates=["2023-02-02", "2023-02-05"],
    )
    assert parsed["2023-02-02"] == {
        "status": "error",
        "reason": "duplicate_exact_sod_daily_summary_rows",
        "candidate_count": 2,
    }
    assert parsed["2023-02-05"] == {
        "status": "missing",
        "reason": "missing_exact_sod_daily_summary_row",
    }


def test_blank_daily_max_is_missing_without_hourly_fallback() -> None:
    payload = source_csv(
        "KLAX",
        [
            ("2023-02-02", "FM-15", "35.0"),
            ("2023-02-02", "SOD", ""),
        ],
    )
    parsed = lcd.parse_lcd_source(
        payload, station="KLAX", target_dates=["2023-02-02"]
    )
    assert parsed["2023-02-02"]["status"] == "missing"
    assert (
        parsed["2023-02-02"]["reason"]
        == "missing_daily_maximum_dry_bulb_temperature"
    )


def test_wrong_station_inside_source_file_fails_closed() -> None:
    payload = source_csv("KATL", [("2023-02-02", "SOD", "21.1")]).replace(
        b"USW00013874", b"USW00013864"
    )
    with pytest.raises(lcd.StationIdentityError):
        lcd.parse_lcd_source(
            payload, station="KATL", target_dates=["2023-02-02"]
        )


def test_append_evidence_preserves_torn_line_and_resumes(tmp_path: Path) -> None:
    evidence = tmp_path / "evidence.jsonl"
    evidence.write_bytes(b'{"torn":')
    lcd.append_evidence(
        evidence,
        [
            {
                "record_type": "target",
                "station": "KATL",
                "target_date": "2023-02-02",
                "status": "ok",
            }
        ],
    )
    records, malformed = lcd._read_evidence(evidence)
    assert malformed == [1]
    assert records[0]["station"] == "KATL"
    assert evidence.read_bytes().startswith(b'{"torn":\n')


def test_immutable_raw_artifact_is_content_addressed(tmp_path: Path) -> None:
    path, digest = lcd._write_immutable_raw(tmp_path, b"NOAA", ".csv")
    again, second_digest = lcd._write_immutable_raw(tmp_path, b"NOAA", ".csv")
    assert path == again
    assert digest == second_digest == lcd.sha256_bytes(b"NOAA")
    assert path.read_bytes() == b"NOAA"


def test_full_collection_outputs_exact_targets_manifest_and_raw_lineage(
    tmp_path: Path,
) -> None:
    panel = minimal_config_rows()
    payloads = all_source_payloads(panel)
    session = Session(
        station_list=station_list_payload(),
        source_payloads=payloads,
    )
    output_dir = tmp_path / "lcd"
    summary = lcd.run_collection(
        config_path=lcd.DEFAULT_CONFIG,
        output_dir=output_dir,
        session=session,
        now_fn=fixed_now,
    )

    assert summary["station_years_fetched"] == 6
    assert summary["targets_attempted"] == 360
    assert summary["targets_ok"] == 360
    assert summary["all_targets_ok"] is True
    targets_path = output_dir / "ncei_lcd_daily_max_targets.jsonl"
    targets = [
        json.loads(line)
        for line in targets_path.read_text(encoding="ascii").splitlines()
    ]
    assert len(targets) == 360
    assert len({(row["station"], row["target_date"]) for row in targets}) == 360
    assert {row["status"] for row in targets} == {"ok"}
    assert {row["daily_max_dry_bulb_f"] for row in targets} == {69.98}
    assert all(row["raw_record_sha256"] for row in targets)
    assert all(row["source_response_sha256"] for row in targets)
    assert all("source_response_headers" in row for row in targets)

    manifest = json.loads(
        (output_dir / "ncei_lcd_daily_max_manifest.json").read_text()
    )
    assert manifest["panel"]["canonical_station_dates"] == 360
    assert manifest["targets"]["status_counts"] == {"ok": 360}
    assert manifest["complete"] is True
    assert manifest["all_targets_ok"] is True
    assert manifest["derivation"]["interpolation_used"] is False
    assert len(manifest["raw_source_response_sha256"]) == 6
    assert len(list((output_dir / "raw").glob("*.csv"))) == 6
    assert len(list((output_dir / "raw").glob("*.txt"))) == 1
    assert len(session.calls) == 7


def test_resume_performs_no_network_requests_when_all_targets_terminal(
    tmp_path: Path,
) -> None:
    panel = minimal_config_rows()
    payloads = all_source_payloads(panel)
    output_dir = tmp_path / "lcd"
    first = Session(
        station_list=station_list_payload(),
        source_payloads=payloads,
    )
    lcd.run_collection(
        config_path=lcd.DEFAULT_CONFIG,
        output_dir=output_dir,
        session=first,
        now_fn=fixed_now,
    )
    resumed = Session(station_list=b"", source_payloads={})
    summary = lcd.run_collection(
        config_path=lcd.DEFAULT_CONFIG,
        output_dir=output_dir,
        session=resumed,
        now_fn=fixed_now,
    )
    assert resumed.calls == []
    assert summary["station_years_fetched"] == 0
    assert summary["targets_attempted"] == 0
    assert summary["targets_ok"] == 360


def test_source_failure_writes_explicit_errors_and_retries_only_failed_group(
    tmp_path: Path,
) -> None:
    panel = minimal_config_rows()
    payloads = all_source_payloads(panel)
    failed_url = lcd.LCD_FILE_TEMPLATE.format(
        year=2024,
        lcd_station_id=lcd.LCD_STATIONS["KLAX"].lcd_station_id,
    )
    output_dir = tmp_path / "lcd"
    first = Session(
        station_list=station_list_payload(),
        source_payloads=payloads,
        failing_url=failed_url,
    )
    first_summary = lcd.run_collection(
        config_path=lcd.DEFAULT_CONFIG,
        output_dir=output_dir,
        session=first,
        now_fn=fixed_now,
    )
    assert first_summary["targets_error"] == 10
    targets = [
        json.loads(line)
        for line in (
            output_dir / "ncei_lcd_daily_max_targets.jsonl"
        ).read_text().splitlines()
    ]
    failed = [
        row
        for row in targets
        if row["station"] == "KLAX" and row["target_date"].startswith("2024")
    ]
    assert len(failed) == 10
    assert {row["status"] for row in failed} == {"error"}
    assert {row["source_url"] for row in failed} == {failed_url}

    retry = Session(
        station_list=station_list_payload(),
        source_payloads=payloads,
    )
    retry_summary = lcd.run_collection(
        config_path=lcd.DEFAULT_CONFIG,
        output_dir=output_dir,
        session=retry,
        now_fn=fixed_now,
    )
    assert retry_summary["targets_ok"] == 360
    assert retry_summary["targets_error"] == 0
    assert retry_summary["targets_attempted"] == 10
    assert [url for url, _kwargs in retry.calls] == [lcd.STATION_LIST_URL, failed_url]


def test_metadata_failure_materializes_360_explicit_retriable_errors(
    tmp_path: Path,
) -> None:
    session = Session(
        station_list=station_list_payload(),
        source_payloads={},
        failing_url=lcd.STATION_LIST_URL,
    )
    output_dir = tmp_path / "lcd"
    summary = lcd.run_collection(
        config_path=lcd.DEFAULT_CONFIG,
        output_dir=output_dir,
        session=session,
        now_fn=fixed_now,
    )
    assert summary["targets_attempted"] == 360
    assert summary["targets_error"] == 360
    assert summary["all_targets_ok"] is False
    targets = [
        json.loads(line)
        for line in (
            output_dir / "ncei_lcd_daily_max_targets.jsonl"
        ).read_text().splitlines()
    ]
    assert len(targets) == 360
    assert {row["status"] for row in targets} == {"error"}
    assert {
        row["reason"] for row in targets
    } == {"station_metadata_collection_or_validation_error"}


def test_collector_source_contract_contains_no_acis_or_kalshi() -> None:
    source = MODULE_PATH.read_text(encoding="utf-8").lower()
    # The only mentions are the explicit prohibition in the module documentation.
    assert "api.elections.kalshi.com" not in source
    assert "acis.rcc-acis.org" not in source
    assert "dotenv" not in source
