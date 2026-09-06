from __future__ import annotations

import importlib.util
import json
import sys
from datetime import date
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parent.parent
PROGRAM = ROOT / "scripts/research/collect_intraday_daily_outcomes_full_history_v1.py"
SPEC = importlib.util.spec_from_file_location("collect_full_history_outcomes", PROGRAM)
assert SPEC and SPEC.loader
MODULE = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = MODULE
SPEC.loader.exec_module(MODULE)


def station() -> object:
    return MODULE.Station("KAAA", 40.0, -75.0, "Fixture Airport")


def config() -> dict:
    return {
        "identity_policy": {"coordinate_tolerance_degrees": 0.15},
        "missing_policy": {"accepted_tokens": ["M", ""]},
    }


def response(data: list) -> bytes:
    return json.dumps(
        {"meta": {"sids": ["KAAA 5"], "ll": [-75.0, 40.0], "name": "Fixture"}, "data": data},
        separators=(",", ":"),
    ).encode()


def test_parse_preserves_source_missing_and_unreturned_dates() -> None:
    chunk = MODULE.Chunk(station(), date(2020, 1, 1), date(2020, 1, 3))
    rows, meta = MODULE.parse_response(
        response([["2020-01-01", "65"], ["2020-01-02", "M"]]), chunk, config()
    )
    assert [row["status"] for row in rows] == ["valid", "missing_source_value", "missing_not_returned"]
    assert [row["maxt"] for row in rows] == ["65", "", ""]
    assert meta["latitude"] == 40.0


def test_parse_rejects_exact_station_substitution() -> None:
    chunk = MODULE.Chunk(station(), date(2020, 1, 1), date(2020, 1, 1))
    raw = json.dumps({"meta": {"sids": ["KBBB 5"], "ll": [-75, 40]}, "data": [["2020-01-01", "65"]]}).encode()
    with pytest.raises(MODULE.FullHistoryOutcomeError, match="ICAO"):
        MODULE.parse_response(raw, chunk, config())


@pytest.mark.parametrize(
    "data,match",
    [
        ([['2020-01-01', '65'], ['2020-01-01', '66']], "duplicate"),
        ([['2020-01-02', '65']], "out-of-surface"),
        ([['2020-01-01', 'bad']], "invalid daily maximum"),
        ([['2020-01-01', '999']], "implausible"),
    ],
)
def test_parse_fails_closed_on_bad_rows(data: list, match: str) -> None:
    chunk = MODULE.Chunk(station(), date(2020, 1, 1), date(2020, 1, 1))
    with pytest.raises(MODULE.FullHistoryOutcomeError, match=match):
        MODULE.parse_response(response(data), chunk, config())


def test_evidence_hash_detects_tampering(tmp_path: Path) -> None:
    path = tmp_path / "evidence.jsonl"
    MODULE.append_evidence(path, {"record_type": "fixture", "value": 1})
    assert MODULE.read_evidence(path)[0]["value"] == 1
    path.write_text(path.read_text().replace('"value":1', '"value":2'))
    with pytest.raises(MODULE.FullHistoryOutcomeError, match="evidence hash"):
        MODULE.read_evidence(path)


def test_station_accumulator_dependency_is_available() -> None:
    grouped = MODULE.defaultdict(list)
    grouped["KAAA"].append("2020-01-01")
    assert grouped == {"KAAA": ["2020-01-01"]}
