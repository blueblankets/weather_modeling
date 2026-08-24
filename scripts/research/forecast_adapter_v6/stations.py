"""Station catalog binding, per-station timezone scoping, and cycle windows.

Derives each selected station's UTC cycle window from its IANA timezone and the
requested inclusive local dates. A cycle is IN SCOPE for a station when the
cycle's UTC timestamp converts to a local date (in that station's timezone)
that falls within the inclusive requested local-date range.

The model cadence lattice comes from the config's ``source_cadence``
(cadence_hours + epoch-anchored grid phase) and availability era, enumerated
per station-timezone over the requested date range MONTH BY MONTH. There is no
whole-range in-memory cycle set: callers iterate one month at a time.

The checked-in 20-station catalog is bound by its canonical raw sha256 so the
lineage cannot drift silently.
"""

import hashlib

from .cadence import (
    iter_station_month_cycles,
)

DEFAULT_STATION_CATALOG = "configs/intraday_data_foundation_v1_stations.txt"

# Canonical raw-file sha256 of the checked-in 20-station catalog as committed.
CATALOG_EXPECTED_SHA256 = "2776d218f2a38f320be170746d990ecb887164ae642495810290a806bf80417d"


def load_station_catalog(catalog_path):
    """Load and validate the checked-in 20-station catalog.

    Returns (sorted_stations, raw_sha256). Binds the canonical hash.
    """
    if not catalog_path.is_file():
        raise ValueError(f"Station catalog missing: {catalog_path}")
    raw = catalog_path.read_bytes()
    sha = hashlib.sha256(raw).hexdigest()
    if sha != CATALOG_EXPECTED_SHA256:
        raise ValueError(
            f"Station catalog hash mismatch: catalog raw sha256 {sha} != "
            f"expected {CATALOG_EXPECTED_SHA256}. The checked-in 20-station "
            f"catalog changed; refusing to run against an unverified catalog."
        )
    text = raw.decode("utf-8").strip()
    stations = sorted(
        s.strip().upper() for s in text.replace(",", "\n").split("\n") if s.strip()
    )
    if not stations:
        raise ValueError("Station catalog is empty")
    return stations, sha


def validate_station_selection(stations, catalog):
    """Every selected station must be present in the bound catalog."""
    bad = [s for s in stations if s not in catalog]
    if bad:
        raise ValueError(f"Selected stations not in the bound catalog: {sorted(bad)}")


def station_timezone_map(config):
    """Build station -> ZoneInfo from config, falling back to target_timezone."""
    from zoneinfo import ZoneInfo
    target = config.get("target_timezone", "America/Los_Angeles")
    explicit = config.get("station_timezones", {}) or {}
    out = {"__default__": ZoneInfo(target)}
    for st, tz_name in explicit.items():
        out[st.upper()] = ZoneInfo(tz_name)
    return out


def iter_station_month_in_scope(config, family, station, stations_tz,
                                start_local_date, end_local_date, month):
    """Yield in-scope expected cycles for one station+family for one month.

    Month-at-a-time: only the given month's cycles are generated. Raises if a
    requested date falls outside the family's declared availability era
    (fail-closed: outside availability must fail).
    """
    tz_name = _tz_name_for(config, station, stations_tz)
    return iter_station_month_cycles(config, family, tz_name,
                                     start_local_date, end_local_date, month)


def station_month_cycle_set(config, family, station, stations_tz,
                            start_local_date, end_local_date, month):
    """Return the (bounded, single-month) in-scope cycle set for one station."""
    return set(iter_station_month_in_scope(
        config, family, station, stations_tz, start_local_date,
        end_local_date, month))


def _tz_name_for(config, station, stations_tz):
    tz = stations_tz.get(station) or stations_tz.get("__default__")
    if tz is not None:
        return tz.key
    from zoneinfo import ZoneInfo
    return ZoneInfo(config.get("target_timezone", "America/Los_Angeles")).key


# ---------------------------------------------------------------------------
# filename cycle extraction (kept here; used by the builder + tests)
# ---------------------------------------------------------------------------

import re  # noqa: E402
from datetime import datetime, timezone  # noqa: E402

_CYCLE_RE = re.compile(r"(20\d{2})(\d{2})(\d{2})T(\d{2})(\d{2})Z")


def cycle_from_filename(path):
    """Extract a UTC cycle timestamp from a filename/path if it embeds one.

    Looks for the pattern YYYYMMDDTHHMMZ anywhere in the name. Fails closed on
    an ambiguous/partial match (multiple or malformed) so we never guess.
    Returns an ISO cycle string 'YYYY-MM-DDTHH:MM:00Z' or None.
    """
    name = path.name
    matches = list(_CYCLE_RE.finditer(name))
    if not matches:
        return None
    if len(matches) > 1:
        raise ValueError(
            f"Ambiguous embedded cycle in artifact filename: {name}"
        )
    m = matches[0]
    y, mo, d, h, mi = (int(m.group(i)) for i in range(1, 6))
    try:
        dt = datetime(y, mo, d, h, mi, tzinfo=timezone.utc)
    except ValueError as exc:
        raise ValueError(
            f"Malformed embedded cycle in artifact filename: {name}"
        ) from exc
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def local_date_of_cycle(cycle_utc, tz):
    """Convert a UTC cycle to the local date string in the given timezone."""
    from .cadence import parse_iso_utc_strict
    dt = parse_iso_utc_strict(cycle_utc)
    return dt.astimezone(tz).strftime("%Y-%m-%d")
