from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parent.parent
MODULE_PATH = ROOT / "scripts/research/source_parity_market_latency_audit_v1.py"
SPEC = importlib.util.spec_from_file_location("source_parity_audit", MODULE_PATH)
assert SPEC and SPEC.loader
audit = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(audit)


def block(
    station: str = "KATL",
    date_text: str = "9/09/2026",
    cycle: str = "1230",
    first_temp: str = "70",
) -> str:
    hours = list(range(13, 24)) + list(range(0, 14))
    utc_row = "".join(f"{hour:>3d}" for hour in hours)
    temps = [first_temp] + [str(70 + (idx % 6)) for idx in range(1, 25)]
    tmp_row = "".join(f"{value:>3s}" for value in temps)
    return (
        f" {station}   GFS LAMP GUIDANCE   {date_text}  {cycle} UTC\n"
        f" UTC {utc_row}\n"
        f" TMP {tmp_row}\n"
    )


def sample_rows(value: float | None = 70.0) -> list[dict]:
    return [
        {
            "source_product": "gfs_lamp_station_alphanumeric_guidance",
            "station": "KATL",
            "model_initialization_utc": "2026-09-09T12:30:00Z",
            "valid_time_utc": "2026-09-09T13:00:00Z",
            "variable": "temperature_2m",
            "level": "2m",
            "forecast_lead_minutes": 30,
            "value_f": value,
            "is_missing": value is None,
            "is_known_source_anomaly": False,
            "raw_token": "999" if value is None else str(int(value)),
        }
    ]


def test_fixed_width_parser_preserves_three_digit_temperature_boundaries():
    raw = " TMP  88 86 85 84 83 85 89 92 95 98100102103104105105105103101 99 97 95 93 91 89 "
    values = audit.fixed_width_lamp_fields(raw)
    assert values[8:20] == [
        "95", "98", "100", "102", "103", "104", "105", "105", "105", "103", "101", "99"
    ]


def test_matching_uses_full_scientific_key_not_row_order():
    text = block("KATL") + block("KLAX")
    rows = audit.parse_lav_text(text, source_filename="lmp.t1230z.lavtxt.ascii", stations=["KATL", "KLAX"])
    summary, mismatches = audit.compare_scientific_rows(rows, list(reversed(rows)))
    assert summary["scientifically_equal"] is True
    assert mismatches == []


def test_packaging_only_difference_does_not_become_scientific_mismatch():
    live = sample_rows()
    archive = json.loads(json.dumps(live))
    summary, mismatches = audit.compare_scientific_rows(live, archive)
    assert summary["scientifically_equal"] is True
    assert mismatches == []


def test_value_and_missingness_mismatches_are_separated():
    live = sample_rows(70.0)
    archive = sample_rows(None)
    summary, mismatches = audit.compare_scientific_rows(live, archive)
    assert summary["mismatch_classes"] == {"MISSINGNESS": 1}
    archive = sample_rows(71.0)
    summary, mismatches = audit.compare_scientific_rows(live, archive)
    assert summary["mismatch_classes"] == {"UNEXPLAINED_MATERIAL": 1}


def test_identity_mismatch_is_not_hidden_by_equal_value():
    live = sample_rows(70.0)
    archive = sample_rows(70.0)
    archive[0]["valid_time_utc"] = "2026-09-09T14:00:00Z"
    summary, mismatches = audit.compare_scientific_rows(live, archive)
    assert summary["mismatch_classes"] == {"TIMING_OR_IDENTITY": 2}


def test_known_anomaly_is_exactly_scoped_and_preserved_as_null():
    hours = list(range(10, 24)) + list(range(0, 11))
    utc_row = "".join(f"{hour:>3d}" for hour in hours)
    values = ["80"] * 25
    values[9] = "177"
    tmp_row = "".join(f"{value:>3s}" for value in values)
    text = (
        " KLAS   GFS LAMP GUIDANCE   9/01/2023  0930 UTC\n"
        f" UTC {utc_row}\n"
        f" TMP {tmp_row}\n"
    )
    rows = audit.parse_lav_text(
        text,
        source_filename="lmp_lavtxt.202309.0930z.gz",
        stations=["KLAS"],
    )
    anomaly = [row for row in rows if row["is_known_source_anomaly"]]
    assert len(anomaly) == 1
    assert anomaly[0]["value_f"] is None
    with pytest.raises(audit.AuditError, match="unrecognized out-of-range"):
        audit.parse_lav_text(
            text,
            source_filename="lmp_lavtxt.202309.1030z.gz",
            stations=["KLAS"],
        )


def test_first_seen_time_cannot_be_rewritten_by_later_capture(tmp_path: Path, monkeypatch):
    payload = block().encode("ascii")

    class Response:
        status_code = 200
        content = payload
        headers = {"Content-Length": str(len(payload))}

    monkeypatch.setattr(audit, "get_response", lambda _url: Response())
    monkeypatch.setattr(audit, "load_stations", lambda: ["KATL"])
    url = "https://example.test/lmp.20260909/lmp.t1230z.lavtxt.ascii"
    first = audit.capture_live_file(url, "lmp.t1230z.lavtxt.ascii", tmp_path)
    second = audit.capture_live_file(url, "lmp.t1230z.lavtxt.ascii", tmp_path)
    assert second["first_poll_time_utc"] == first["first_poll_time_utc"]


def test_changed_payload_is_preserved_as_revision(tmp_path: Path, monkeypatch):
    payloads = [block(first_temp="70").encode("ascii"), block(first_temp="71").encode("ascii")]

    class Response:
        status_code = 200
        headers = {}

        def __init__(self, content):
            self.content = content

    monkeypatch.setattr(audit, "get_response", lambda _url: Response(payloads.pop(0)))
    monkeypatch.setattr(audit, "load_stations", lambda: ["KATL"])
    url = "https://example.test/lmp.20260909/lmp.t1230z.lavtxt.ascii"
    audit.capture_live_file(url, "lmp.t1230z.lavtxt.ascii", tmp_path)
    second = audit.capture_live_file(url, "lmp.t1230z.lavtxt.ascii", tmp_path)
    assert second["is_revision"] is True
    table = audit.revision_table(tmp_path)
    assert table[0]["unique_payload_versions"] == 2
    assert len(list((tmp_path / "lav/live").rglob("*.ascii"))) == 2


def test_resume_same_payload_is_idempotent_without_duplicate_raw_bytes(tmp_path: Path, monkeypatch):
    payload = block().encode("ascii")

    class Response:
        status_code = 200
        content = payload
        headers = {}

    monkeypatch.setattr(audit, "get_response", lambda _url: Response())
    monkeypatch.setattr(audit, "load_stations", lambda: ["KATL"])
    url = "https://example.test/lmp.20260909/lmp.t1230z.lavtxt.ascii"
    audit.capture_live_file(url, "lmp.t1230z.lavtxt.ascii", tmp_path)
    audit.capture_live_file(url, "lmp.t1230z.lavtxt.ascii", tmp_path)
    assert len(list((tmp_path / "lav/live").rglob("*.ascii"))) == 1
    assert audit.revision_table(tmp_path)[0]["unique_payload_versions"] == 1


def test_interrupted_partial_is_preserved_then_resume_succeeds(tmp_path: Path, monkeypatch):
    payload = block().encode("ascii")
    sha = audit.sha256_bytes(payload)
    raw = (
        tmp_path
        / "lav/live/20260909"
        / f"lmp.t1230z.lavtxt.ascii.{sha[:16]}.ascii"
    )
    raw.parent.mkdir(parents=True, exist_ok=True)
    raw.with_name(raw.name + ".part").write_bytes(payload[:37])

    class Response:
        status_code = 200
        content = payload
        headers = {}

    monkeypatch.setattr(audit, "get_response", lambda _url: Response())
    monkeypatch.setattr(audit, "load_stations", lambda: ["KATL"])
    audit.capture_live_file(
        "https://example.test/lmp.20260909/lmp.t1230z.lavtxt.ascii",
        "lmp.t1230z.lavtxt.ascii",
        tmp_path,
    )
    assert raw.read_bytes() == payload
    quarantined = list((raw.parent / "quarantine").glob("*.interrupted"))
    assert len(quarantined) == 1
    events = audit.read_jsonl(tmp_path / "lav/live_receipt_ledger.jsonl")
    assert any(row["event"] == "partial_recovered" for row in events)


def test_archive_metadata_never_certifies_historical_timing(tmp_path: Path):
    assert audit.latency_distribution(tmp_path)["historical_timing_verdict"] == (
        "HISTORICAL_TIMING_UNCERTIFIED"
    )


def test_missing_orderbook_sample_is_unmeasured():
    assert audit.market_timing_verdict(admissible_synchronized_event_count=0) == (
        "MARKET_TIMING_UNMEASURED"
    )


def test_market_event_before_feature_ready_cannot_count_as_post_ready():
    assert audit.market_event_is_post_ready(
        "2026-09-09T12:00:04Z", "2026-09-09T12:00:05Z"
    ) is False
    assert audit.market_event_is_post_ready(
        "2026-09-09T12:00:05Z", "2026-09-09T12:00:05Z"
    ) is True


def test_feature_ready_cannot_precede_raw_receipt_in_capture(tmp_path: Path, monkeypatch):
    payload = block().encode("ascii")

    class Response:
        status_code = 200
        content = payload
        headers = {}

    monkeypatch.setattr(audit, "get_response", lambda _url: Response())
    monkeypatch.setattr(audit, "load_stations", lambda: ["KATL"])
    result = audit.capture_live_file(
        "https://example.test/lmp.20260909/lmp.t1230z.lavtxt.ascii",
        "lmp.t1230z.lavtxt.ascii",
        tmp_path,
    )
    assert audit.parse_iso(result["feature_ready_time_utc"]) >= audit.parse_iso(
        result["download_complete_time_utc"]
    )
