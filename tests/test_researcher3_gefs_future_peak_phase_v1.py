from datetime import datetime, timedelta, timezone
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from kalshi_weather_agent.weather.gefs_peak_phase import (
    choose_preday_cycle,
    fixed_lstd_event_window,
    future_peak_fraction,
    peak_times_for_complete_members,
    preday_candidate_cycles,
)

UTC = timezone.utc


def test_fixed_lstd_window_and_preday_cycle_schedule() -> None:
    start, end = fixed_lstd_event_window("2026-02-03", -300)
    assert start == datetime(2026, 2, 3, 5, tzinfo=UTC)
    assert end == datetime(2026, 2, 4, 5, tzinfo=UTC)
    cycles = preday_candidate_cycles(start)
    assert cycles == (
        datetime(2026, 2, 3, 0, tzinfo=UTC),
        datetime(2026, 2, 2, 18, tzinfo=UTC),
    )


def test_cycle_selection_requires_causal_availability_and_staleness() -> None:
    start = datetime(2026, 2, 3, 5, tzinfo=UTC)
    latest = datetime(2026, 2, 3, 0, tzinfo=UTC)
    older = datetime(2026, 2, 2, 18, tzinfo=UTC)
    too_old = datetime(2026, 2, 2, 12, tzinfo=UTC)
    available = {
        latest: datetime(2026, 2, 3, 8, tzinfo=UTC),
        older: datetime(2026, 2, 3, 2, tzinfo=UTC),
        too_old: datetime(2026, 2, 2, 23, tzinfo=UTC),
    }
    assert choose_preday_cycle(available, start) == older
    assert choose_preday_cycle(
        {latest: datetime(2026, 2, 3, 8, tzinfo=UTC)}, start
    ) is None


def test_complete_members_use_earliest_tied_peak_and_strict_future_cutoff() -> None:
    start = datetime(2026, 6, 1, 7, tzinfo=UTC)
    end = start + timedelta(hours=24)
    first_valid = start + timedelta(hours=(-start.hour % 3))
    valid_times = [first_valid + timedelta(hours=3 * i) for i in range(8)]
    members = {}
    for member, peak_hours in {
        "m1": (2,),
        "m2": (5,),
        "m3": (4, 5),
        "m4": (6,),
    }.items():
        series = {valid: 70.0 for valid in valid_times}
        for hour in peak_hours:
            series[valid_times[hour]] = 80.0
        members[member] = series
    members["incomplete"] = {valid: 70.0 for valid in valid_times[:-1]}

    peaks, complete, observed, reason = peak_times_for_complete_members(
        members,
        start,
        end,
        expected_member_count=5,
        minimum_complete_members=3,
        minimum_complete_fraction=0.6,
    )
    assert (complete, observed, reason) == (4, 5, None)
    assert peaks["m3"] == valid_times[4]
    assert future_peak_fraction(peaks.values(), valid_times[4]) == 0.5


def test_insufficient_complete_members_is_explicitly_missing() -> None:
    start = datetime(2026, 6, 1, 7, tzinfo=UTC)
    end = start + timedelta(hours=24)
    first_valid = start + timedelta(hours=(-start.hour % 3))
    complete = {first_valid + timedelta(hours=3 * i): 70.0 for i in range(8)}
    incomplete = dict(list(complete.items())[:-1])
    peaks, count, observed, reason = peak_times_for_complete_members(
        {"complete": complete, "incomplete": incomplete},
        start,
        end,
        expected_member_count=2,
        minimum_complete_members=2,
        minimum_complete_fraction=0.5,
    )
    assert set(peaks) == {"complete"}
    assert count == 1
    assert observed == 2
    assert reason == "insufficient_complete_members"