from datetime import date, timedelta
import importlib.util
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "scripts/research/score_researcher3_online_center_bias_v1.py"
SPEC = importlib.util.spec_from_file_location("online_center_bias", SCRIPT)
assert SPEC is not None and SPEC.loader is not None
MODEL = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODEL)


def make_day(station: str, day: date, signed_error: float) -> list[dict]:
    return [
        {
            "station": station,
            "event_local_date": day,
            "local_time": local_time,
            "label_f": 100.0,
            "parent_location_f": 100.0 - signed_error,
        }
        for local_time in MODEL.EXPECTED_TIMES
    ]


def test_history_window_is_exactly_thirty_dates_and_excludes_recent_week():
    target = date(2026, 6, 1)
    dates = {target - timedelta(days=offset) for offset in range(1, 45)}
    eligible = MODEL.eligible_history_dates(target, dates)
    assert len(eligible) == 30
    assert min(eligible) == target - timedelta(days=37)
    assert max(eligible) == target - timedelta(days=8)
    assert target - timedelta(days=7) not in eligible
    assert target - timedelta(days=38) not in eligible


def test_daily_history_requires_all_57_unique_decisions_and_one_label():
    day = date(2026, 3, 1)
    complete = make_day("KATL", day, 0.5)
    errors, support = MODEL.complete_daily_errors(complete)
    assert errors[("KATL", day)] == 0.5
    assert support["KATL"]["complete_station_dates"] == 1

    missing_one = complete[:-1]
    errors, support = MODEL.complete_daily_errors(missing_one)
    assert ("KATL", day) not in errors
    assert support["KATL"]["incomplete_station_dates"] == 1

    inconsistent = make_day("KATL", day, 0.5)
    inconsistent[-1]["label_f"] = 101.0
    errors, _ = MODEL.complete_daily_errors(inconsistent)
    assert ("KATL", day) not in errors


def test_fourteen_history_dates_fallback_and_fifteen_activate_correction():
    target = date(2026, 6, 1)
    rows = []
    eligible_days = [target - timedelta(days=offset) for offset in range(8, 23)]
    for index, day in enumerate(eligible_days):
        rows.extend(make_day("KATL", day, 0.2 + index * 0.01))
    rows.append(
        {
            "station": "KATL",
            "event_local_date": target,
            "local_time": "05:00",
            "label_f": 100.0,
            "parent_location_f": 99.0,
        }
    )
    daily_errors, _ = MODEL.complete_daily_errors(rows)

    fourteen = [row for row in rows if row["event_local_date"] != eligible_days[-1]]
    errors14, _ = MODEL.complete_daily_errors(fourteen)
    correction14, stats14 = MODEL.prequential_corrections(fourteen, errors14)
    assert correction14[("KATL", target)] == (0.0, 14, True)
    assert stats14["correction_active_station_dates"].get("KATL", 0) == 0

    correction15, stats15 = MODEL.prequential_corrections(rows, daily_errors)
    expected = sum(0.2 + index * 0.01 for index in range(15)) / 15
    value, count, used_fallback = correction15[("KATL", target)]
    assert count == 15
    assert not used_fallback
    assert stats15["correction_active_station_dates"]["KATL"] == 1
    assert abs(value - expected) < 1e-12


def test_incomplete_prior_station_day_does_not_count_toward_support():
    target = date(2026, 6, 1)
    rows = []
    eligible_days = [target - timedelta(days=offset) for offset in range(8, 24)]
    for index, day in enumerate(eligible_days):
        day_rows = make_day("KATL", day, 0.4)
        if index == 0:
            day_rows.pop()
        rows.extend(day_rows)
    rows.append(
        {
            "station": "KATL",
            "event_local_date": target,
            "local_time": "05:00",
            "label_f": 100.0,
            "parent_location_f": 99.0,
        }
    )
    errors, _ = MODEL.complete_daily_errors(rows)
    corrections, _ = MODEL.prequential_corrections(rows, errors)
    value, count, fallback = corrections[("KATL", target)]
    assert abs(value - 0.4) < 1e-12
    assert count == 15
    assert not fallback
