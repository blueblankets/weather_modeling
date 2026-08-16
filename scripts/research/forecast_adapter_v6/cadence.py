"""V6 source cadence specs and availability-bounded cycle enumeration.

Replaces the former fixed `expected_cycle_windows` (which hardcoded June 2026
windows in the production config). Each source family declares a cadence
lattice (cadence_hours + epoch-anchored grid phase) and an availability era.
Expected cycles are derived, per station, from the station's IANA timezone and
the requested inclusive local dates: a cycle is in scope for a station when its
UTC instant converts to a local date within the requested range. The enum is
months-at-a-time (memoized lazily), never a whole-range in-memory set.

Outside the declared availability era, any requested date fails the build.
Success with zero expectations or zero rows is forbidden by construction.
There is no 2018/2026 special-casing: the same cadence + availability logic
applies to every era.
"""

from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo


def parse_iso_utc_strict(ts_str):
    if not ts_str or not isinstance(ts_str, str):
        raise ValueError(f"Invalid timestamp: {ts_str!r}")
    ts_str = ts_str.strip()
    if ts_str.endswith("Z"):
        ts_str = ts_str[:-1] + "+00:00"
    dt = datetime.fromisoformat(ts_str)
    if dt.tzinfo is None or dt.utcoffset() != timedelta(0):
        raise ValueError(f"Non-UTC timestamp rejected: {ts_str!r}")
    return dt


def fmt_cycle(dt):
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_local_date(s):
    return datetime.strptime(s, "%Y-%m-%d").date()


def _epoch_anchor(cadence_hours):
    """Return the phase-anchored UTC grid for a cadence.

    GFS/GEFS 6h cadence anchored at unix epoch gives the 00/06/12/18 UTC grid.
    HRRR 1h cadence gives the top-of-hour grid. The phase is fixed relative to
    the epoch so every family's lattice is deterministic and era-independent.
    """
    return datetime(1970, 1, 1, tzinfo=timezone.utc)


def utc_interval_for_station(tz_name, start_local_date, end_local_date):
    """UTC interval [start, end] covering all in-scope cycles for a station.

    For each requested local date D in [start, end], the local day is
    [D 00:00, D+1 00:00) in the station's timezone. We return the tightly
    bounding UTC start of the earliest local day and the UTC end (exclusive)
    of the last local day's 24:00. A cycle is in scope iff its UTC instant
    is in [start, end).
    """
    tz = ZoneInfo(tz_name)
    start_d = parse_local_date(start_local_date)
    end_d = parse_local_date(end_local_date)
    if end_d < start_d:
        raise ValueError("--end-local-date before --start-local-date")
    # Local midnight of the first requested day -> UTC.
    start_local_dt = datetime(start_d.year, start_d.month, start_d.day,
                              tzinfo=tz)
    start_utc = start_local_dt.astimezone(timezone.utc)
    # Local midnight of the day AFTER the last requested day -> UTC (exclusive).
    next_end_local_dt = datetime(end_d.year, end_d.month, end_d.day,
                                 tzinfo=tz) + timedelta(days=1)
    end_utc = next_end_local_dt.astimezone(timezone.utc)
    return start_utc, end_utc


def availability_bounds(cfg_src):
    """Return (era_start_date, era_end_date) from the family availability spec.

    Raises ValueError if the era is missing or malformed (fail-closed: we must
    never implicitly assume an era).
    """
    avail = (cfg_src.get("availability") or {})
    era = avail.get("era") or {}
    s = era.get("start_date")
    e = era.get("end_date")
    if not s or not e:
        raise ValueError(
            f"source {cfg_src.get('root_relative')} missing availability.era "
            "start_date/end_date; cannot bound expected cycles")
    s_d = parse_local_date(s)
    e_d = parse_local_date(e)
    if e_d < s_d:
        raise ValueError(
            f"availability.era end before start for "
            f"{cfg_src.get('root_relative')}")
    return s_d, e_d


def assert_requested_in_era(cfg_src, start_local_date, end_local_date):
    """Fail closed if any requested date is outside the declared era."""
    s_d, e_d = availability_bounds(cfg_src)
    req_s = parse_local_date(start_local_date)
    req_e = parse_local_date(end_local_date)
    outside = []
    if req_s < s_d:
        outside.append(start_local_date)
    if req_e > e_d:
        outside.append(end_local_date)
    if outside:
        raise ValueError(
            f"requested date(s) {outside} outside declared availability era "
            f"[{s_d.isoformat()}, {e_d.isoformat()}] for "
            f"{cfg_src.get('root_relative')}; outside availability must fail")


def iter_expected_cycles_month(cadence_hours, utc_start, utc_end, month):
    """Yield expected cycles of one family whose UTC instant is in
    [utc_start, utc_end) AND whose year-month == `month`, on the lattice.

    Cycles are enumerated month-at-a-time: only the given calendar month's
    cycles are generated, so no whole-range lattice set is ever materialized.
    """
    anchor = _epoch_anchor(cadence_hours)
    step = timedelta(hours=cadence_hours)
    # Months are compared as 'YYYY-MM'.
    # Walk the lattice but stop outside the month (lazy, descending from anchor
    # is not needed: we start at the first cycle >= utc_start).
    first = _first_cycle_at_or_after(anchor, step, utc_start)
    cyc = first
    while cyc < utc_end:
        if cyc.strftime("%Y-%m") == month:
            yield fmt_cycle(cyc)
        # advance to next lattice point
        cyc = _next_lattice(anchor, step, cyc + step)
    # subtle: we must also emit months where utc_start may skip past month
    # boundary, but the month filter handles that.


def _first_cycle_at_or_after(anchor, step, target):
    """First lattice point >= target."""
    if target <= anchor:
        return anchor
    idx = (target - anchor) // step
    cand = anchor + step * idx
    if cand < target:
        cand = cand + step
    return cand


def _next_lattice(anchor, step, target):
    """Next lattice point >= target (exact grid member)."""
    idx = int(round((target - anchor) / step))
    cand = anchor + step * idx
    if cand < target:
        cand = cand + step
    return cand


def month_range_local(config, family_key, tz_name, start_local_date,
                      end_local_date):
    """Return (utc_start, utc_end) for a family for a station's requested range,
    and validate availability for the family."""
    cfg_src = config["source_roots"][family_key]
    assert_requested_in_era(cfg_src, start_local_date, end_local_date)
    cadence = _family_cadence(config, family_key)
    utc_start, utc_end = utc_interval_for_station(
        tz_name, start_local_date, end_local_date)
    return cadence, utc_start, utc_end


def _family_cadence(config, family_key):
    cad = config.get("source_cadence", {}).get(family_key)
    if not cad:
        raise ValueError(
            f"config missing source_cadence for family {family_key}")
    return int(cad["cadence_hours"])


def iter_station_month_cycles(config, family_key, tz_name, start_local_date,
                              end_local_date, month):
    """Yield in-scope expected cycles for one station+family+month."""
    cfg_src = config["source_roots"][family_key]
    assert_requested_in_era(cfg_src, start_local_date, end_local_date)
    cadence = _family_cadence(config, family_key)
    utc_start, utc_end = utc_interval_for_station(
        tz_name, start_local_date, end_local_date)
    return iter_expected_cycles_month(cadence, utc_start, utc_end, month)


def station_intervals(config, family_key, stations, stations_tz,
                      start_local_date, end_local_date):
    """Return [(station, utc_start, utc_end)] for the family across stations.

    Validates availability era for the family. Used to derive required cycles
    without materializing whole-range station cycle sets.
    """
    cfg_src = config["source_roots"][family_key]
    assert_requested_in_era(cfg_src, start_local_date, end_local_date)
    out = []
    for st in stations:
        tz = stations_tz.get(st) or stations_tz.get("__default__")
        tz_name = tz.key if tz is not None else (
            config.get("target_timezone", "America/Los_Angeles"))
        us, ue = utc_interval_for_station(tz_name, start_local_date,
                                          end_local_date)
        out.append((st, us, ue))
    return out


def iter_range_cycles(cadence_hours, union_start, union_end):
    """Yield every lattice cycle (str) in [union_start, union_end).

    Streaming generator over the family cadence; never materializes the full
    range.
    """
    us = union_start
    ue = union_end
    step = timedelta(hours=int(cadence_hours))
    anchor = _epoch_anchor(cadence_hours)
    cyc = _first_cycle_at_or_after(anchor, step, us)
    while cyc < ue:
        yield fmt_cycle(cyc)
        cyc = _next_lattice(anchor, step, cyc + timedelta(seconds=1))


def stations_for_cycle(cycle_utc, intervals):
    """Return stations for which a lattice cycle is in scope (local date within
    the requested range), given per-station UTC intervals."""
    dt = parse_iso_utc_strict(cycle_utc)
    out = []
    for st, us, ue in intervals:
        if us <= dt < ue:
            out.append(st)
    return out


def cycle_in_range(cycle_utc, union_start, union_end):
    dt = parse_iso_utc_strict(cycle_utc)
    return union_start <= dt < union_end


def family_union_interval(intervals):
    """Bounding UTC interval covering all stations' windows for a family."""
    if not intervals:
        return None, None
    return min(us for _, us, _ in intervals), max(ue for _, _, ue in intervals)


def all_months_in_range(union_start, union_end):
    """Yield 'YYYY-MM' months spanned by [start, end]."""
    if union_start is None:
        return
    cyc = union_start
    seen = set()
    while cyc < union_end:
        m = cyc.strftime("%Y-%m")
        if m not in seen:
            seen.add(m)
            yield m
        cyc = cyc + timedelta(hours=24)
