from __future__ import annotations

import copy
import gzip
import json
import sys
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parent.parent
RESEARCH = ROOT / "scripts" / "research"
sys.path.insert(0, str(RESEARCH))

import collect_intraday_auxiliary_bronze_v1 as collector  # noqa: E402


CONFIG_PATH = ROOT / "configs" / "intraday_auxiliary_bronze_v1.json"


def config() -> dict:
    return json.loads(CONFIG_PATH.read_text(encoding="utf-8"))


def task(
    product: str, station: str, period: str
) -> collector.SourceTask:
    return collector.SourceTask(
        product,
        f"{station}:{period}",
        "https://example.invalid/source",
        station,
        period,
        ".raw",
    )


def test_month_values_are_exactly_bounded():
    assert collector.month_values("2025-11", "2026-02") == [
        "2025-11",
        "2025-12",
        "2026-01",
        "2026-02",
    ]
    with pytest.raises(ValueError, match="precedes"):
        collector.month_values("2026-02", "2025-11")


def test_deterministic_gzip_is_stable():
    payload = b"source-certified bytes\n"
    first = collector.deterministic_gzip(payload)
    assert first == collector.deterministic_gzip(payload)
    assert gzip.decompress(first) == payload


def test_lcd_parser_preserves_metar_speci_and_daily_label_counts():
    payload = (
        'STATION,DATE,REPORT_TYPE,DailyMaximumDryBulbTemperature,REM\n'
        'USW00023174,2018-01-01T00:53:00,FM-15,,"METAR KLAX 010053Z '
        '24005KT,\nembedded remark"\n'
        'USW00023174,2018-01-01T01:00:00,FM-16,,SPECI KLAX\n'
        'USW00023174,2018-01-01T23:59:00,SOD,19.4,\n'
    ).encode()
    summary = collector.parse_lcd(
        payload, task("lcd", "USW00023174", "2018")
    )
    assert summary["row_count"] == 3
    assert summary["metar_row_count"] == 1
    assert summary["speci_row_count"] == 1
    assert summary["nonempty_remark_count"] == 2
    assert summary["sod_daily_maximum_row_count"] == 1


def test_lcd_parser_rejects_station_and_year_relabeling():
    header = (
        "STATION,DATE,REPORT_TYPE,"
        "DailyMaximumDryBulbTemperature,REM\n"
    )
    with pytest.raises(
        collector.CollectionFailure, match="station_mismatch"
    ):
        collector.parse_lcd(
            (header + "USW00000000,2018-01-01,FM-15,,METAR\n").encode(),
            task("lcd", "USW00023174", "2018"),
        )
    with pytest.raises(
        collector.CollectionFailure, match="year_mismatch"
    ):
        collector.parse_lcd(
            (
                header
                + "USW00023174,2019-01-01,FM-15,,METAR KLAX\n"
            ).encode(),
            task("lcd", "USW00023174", "2018"),
        )


def test_lcd_parser_tolerates_noaa_unescaped_quotes_but_not_row_drift():
    malformed_quote = (
        "STATION,DATE,REPORT_TYPE,"
        "DailyMaximumDryBulbTemperature,REM\n"
        'USW00023174,2018-01-01T00:53:00,FM-15,,"METAR '
        '"BROKEN" REMARK"\n'
    ).encode()
    summary = collector.parse_lcd(
        malformed_quote, task("lcd", "USW00023174", "2018")
    )
    assert summary["row_count"] == 1
    assert summary["nonempty_remark_count"] == 1

    with pytest.raises(
        collector.CollectionFailure, match="row_width_mismatch"
    ):
        collector.parse_lcd(
            (
                "STATION,DATE,REPORT_TYPE,"
                "DailyMaximumDryBulbTemperature,REM\n"
                "USW00023174,2018-01-01,FM-15,,METAR,EXTRA\n"
            ).encode(),
            task("lcd", "USW00023174", "2018"),
        )


def test_homr_parser_requires_requested_ghcn_identifier():
    good = {
        "stationCollection": {
            "stations": [
                {
                    "identifiers": [
                        {"idType": "GHCND", "id": "USW00023174"}
                    ]
                }
            ]
        }
    }
    summary = collector.parse_homr(
        json.dumps(good).encode(),
        task("homr", "USW00023174", "all"),
    )
    assert summary["station_record_count"] == 1
    with pytest.raises(
        collector.CollectionFailure, match="requested_ghcn_id"
    ):
        collector.parse_homr(
            json.dumps(
                {
                    "stationCollection": {
                        "stations": [
                            {
                                "identifiers": [
                                    {
                                        "idType": "GHCND",
                                        "id": "USW00000000",
                                    }
                                ]
                            }
                        ]
                    }
                }
            ).encode(),
            task("homr", "USW00023174", "all"),
        )
    with pytest.raises(
        collector.CollectionFailure, match="no_station_history"
    ) as failure:
        collector.parse_homr(
            b'{"stationCollection":{"stations":[]}}',
            task("homr", "USW00023174", "all"),
        )
    assert failure.value.status == "source_no_data"


def test_ndbc_parser_rejects_wrong_embedded_year():
    good = (
        "#YY  MM DD hh mm WDIR WSPD\n"
        "#yr  mo dy hr mn degT m/s\n"
        "2018 01 01 00 00 301 3.7\n"
    )
    summary = collector.parse_ndbc(
        good.encode(), task("ndbc_stdmet", "46025", "2018")
    )
    assert summary["row_count"] == 1
    with pytest.raises(
        collector.CollectionFailure, match="year_mismatch"
    ):
        collector.parse_ndbc(
            good.replace("2018", "2019").encode(),
            task("ndbc_stdmet", "46025", "2018"),
        )


def test_coops_parser_requires_metadata_station_and_month():
    payload = {
        "metadata": {"id": "9410660", "name": "Los Angeles"},
        "data": [
            {"t": "2018-01-01 00:00", "v": "16.6", "f": "0,0,0"}
        ],
    }
    summary = collector.parse_coops_data(
        json.dumps(payload).encode(),
        task("coops_data", "9410660", "2018-01"),
    )
    assert summary["row_count"] == 1
    payload["data"][0]["t"] = "2018-02-01 00:00"
    with pytest.raises(
        collector.CollectionFailure, match="month_mismatch"
    ):
        collector.parse_coops_data(
            json.dumps(payload).encode(),
            task("coops_data", "9410660", "2018-01"),
        )


def test_coops_catalog_uses_documented_ports_station_fields():
    payload = {
        "count": 1,
        "portsStationList": [
            {
                "PORTSCode": "ll",
                "stationID": "9410660",
                "label": "Los Angeles",
            }
        ],
    }
    summary = collector.parse_coops_catalog(
        json.dumps(payload).encode(),
        task("coops_ports_catalog", "los_angeles_long_beach", "all"),
    )
    assert summary["station_count"] == 1


def test_neighbor_graph_uses_exact_station_and_long_lived_candidates():
    observed = copy.deepcopy(config())
    observed["settlement_stations"] = {"KATL": "USW00013874"}
    observed["neighbor_selection"]["count_per_settlement_station"] = 2
    metadata = {
        "USW00013874": {
            "station_id": "USW00013874",
            "latitude": 33.6297,
            "longitude": -84.4422,
            "elevation_m": 300.0,
            "name": "ATLANTA HARTSFIELD INTL AP",
        },
        "USW00000001": {
            "station_id": "USW00000001",
            "latitude": 33.64,
            "longitude": -84.45,
            "elevation_m": 300.0,
            "name": "NEAR ONE AP",
        },
        "USW00000002": {
            "station_id": "USW00000002",
            "latitude": 33.70,
            "longitude": -84.50,
            "elevation_m": 300.0,
            "name": "NEAR TWO AP",
        },
    }
    graph = collector.derive_neighbor_graph(
        observed,
        metadata,
        {
            "KATL": {
                "lat": 33.6407,
                "lon": -84.4277,
            }
        },
        exists_fn=lambda _url: True,
    )
    assert graph["KATL"]["settlement_station_id"] == "USW00013874"
    assert [
        row["station_id"] for row in graph["KATL"]["neighbors"]
    ] == ["USW00000001", "USW00000002"]


def test_task_inventory_stops_coops_at_configured_end_month():
    observed = config()
    graph = {
        station: {"neighbors": []}
        for station in observed["settlement_stations"]
    }
    tasks = collector.build_tasks(
        observed, graph, 2026, 2026, "2026-01", "2026-06"
    )
    coops = [row for row in tasks if row.product == "coops_data"]
    assert len(coops) == 4 * 6
    assert all(row.target_period <= "2026-06" for row in coops)
    urls = [row.source_url for row in coops]
    assert any("product=air_pressure" in url for url in urls)
    assert not any("barometric_pressure" in url for url in urls)


def test_resume_compatibility_requires_exact_task_identity(tmp_path: Path):
    observed = config()
    legacy = observed["quality_contract"]["resume_compatibility"][0]
    lineages = collector.accepted_resume_lineages(observed)
    assert (
        legacy["config_canonical_sha256"],
        legacy["collector_sha256"],
    ) in lineages
    assert (
        collector.quality.object_sha256(observed),
        collector.quality.file_sha256(
            Path(collector.__file__).resolve()
        ),
    ) in lineages
    expected = task("lcd", "USW00023174", "2018")
    row = {
        "collection_id": observed["collection_id"],
        "config_canonical_sha256": legacy["config_canonical_sha256"],
        "collector_sha256": legacy["collector_sha256"],
        "product": expected.product,
        "source_key": expected.source_key,
        "station_id": expected.station_id,
        "target_period": expected.target_period,
        "source_url": expected.source_url,
        "status": "ok",
    }
    path = tmp_path / "terminal.jsonl"
    path.write_text(json.dumps(row) + "\n", encoding="ascii")
    permanent = {"ok", "source_no_data", "source_not_listed"}
    assert collector.load_terminal(
        path, permanent, observed, [expected]
    ) == {collector.task_key(expected): "ok"}

    wrong_url = collector.SourceTask(
        expected.product,
        expected.source_key,
        "https://example.invalid/repaired-source",
        expected.station_id,
        expected.target_period,
        expected.suffix,
    )
    assert collector.load_terminal(
        path, permanent, observed, [wrong_url]
    ) == {}


def test_config_has_exact_twenty_settlement_station_ids():
    observed = config()["settlement_stations"]
    assert len(observed) == 20
    assert observed["KLAX"] == "USW00023174"
    assert observed["KDCA"] == "USW00013743"
    assert "KMDW" in observed
    assert "KORD" not in observed


def test_cloud_runner_is_pinned_resumable_and_bounded():
    runner = (
        RESEARCH / "gcp_intraday_auxiliary_bronze_v1_startup.sh"
    ).read_text(encoding="utf-8")
    for token in (
        "AUXILIARY_BUNDLE_GENERATION",
        "AUXILIARY_BUNDLE_SHA256",
        "AUXILIARY_RUNNER_SHA256",
        "AUXILIARY_CONFIG_SHA256",
        "AUXILIARY_RESTORE_CHECKPOINT_ID",
        "RESTORE_CHECKPOINT_PREFIX",
        "CHECKPOINT_PREFIX",
        "gcloud storage rsync --recursive",
        "collect_intraday_auxiliary_bronze_v1.py",
        "for pass_number in 1 2 3",
        "shutdown -h now",
    ):
        assert token in runner
