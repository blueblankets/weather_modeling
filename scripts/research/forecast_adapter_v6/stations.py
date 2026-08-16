"""Station catalog binding, per-station timezone scoping, and cycle windows.

Derives each selected station's UTC cycle window from its IANA timezone and the
requested inclusive local dates. A cycle is IN SCOPE for a station when the
cycle's UTC timestamp converts to a local date (in that station's timezone)
that falls within the inclusive requested local-date range.

The model cadence lattice is taken from the config's `expected_cycle_windows`
(start_inclusive_utc / end_inclusive_utc / cadence_hours), which are already
anchored to each model's real cycle grid. We keep only lattice cycles whose
local date (per station timezone) is inside the requested range.

The checked-in 20-station catalog is bound by its canonical raw sha256 so the
lineage cannot drift silently.
"""

import hashlib
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

from zoneinfo import ZoneInfo

from .schema import parse_iso_utc_strict

DEFAULT_STATION_CATALOG = "configs/intraday_data_foundation_v1_stations.txt"

# Canonical raw-file sha256 of the checked-in 20-station catalog as committed.
CATALOG_EXPECTED_SHA256 = "2776d218f2a38f320be170746d990ecb887164ae642495810290a806bf80417d"


def load_station_catalog(catalog_path: Path):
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
        raise ValueError(
            f"Selected stations not in the bound catalog: {sorted(bad)}"
        )


def station_timezone_map(config):
    """Build station -> ZoneInfo from config, falling back to target_timezone."""
    target = config.get("target_timezone", "America/Los_Angeles")
    explicit = config.get("station_timezones", {}) or {}
    out = {"__default__": ZoneInfo(target)}
    for st, tz_name in explicit.items():
        out[st.upper()] = ZoneInfo(tz_name)
    return out


_CYCLE_RE = re.compile(
    r"(20\d{2})(\d{2})(\d{2})T(\d{2})(\d{2})Z"
)


def cycle_from_filename(path: Path):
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


def local_date_of_cycle(cycle_utc: str, tz: ZoneInfo) -> str:
    dt = parse_iso_utc_strict(cycle_utc)
    return dt.astimezone(tz).strftime("%Y-%m-%d")


def parse_local_date(s):
    return datetime.strptime(s, "%Y-%m-%d").date()


def build_station_cycle_windows(config, station, stations_tz,
                                start_local_date, end_local_date):
    """Return {family_key: set_of in-scope cycle strings} for one station.

    Uses the model cadence lattice from config and the station's timezone to
    select only cycles whose local date falls within the inclusive requested
    local-date range [start_local_date, end_local_date].
    """
    start_d = parse_local_date(start_local_date)
    end_d = parse_local_date(end_local_date)
    if end_d < start_d:
        raise ValueError("--end-local-date before --start-local-date")
    tz = stations_tz.get(station) or stations_tz.get("__default__")
    if tz is None:
        tz = ZoneInfo(config.get("target_timezone", "America/Los_Angeles"))

    out = {}
    for key, win in config.get("expected_cycle_windows", {}).items():
        start = parse_iso_utc_strict(win["start_inclusive_utc"])
        end = parse_iso_utc_strict(win["end_inclusive_utc"])
        cadence = int(win["cadence_hours"])
        selected = set()
        c = start
        while c <= end:
            cyc = c.strftime("%Y-%m-%dT%H:%M:%SZ")
            if start_d <= parse_local_date(local_date_of_cycle(cyc, tz)) <= end_d:
                selected.add(cyc)
            c += timedelta(hours=cadence)
        out[key] = selected
    return out
