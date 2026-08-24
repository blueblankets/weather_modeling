"""Config-driven partitioned source discovery (fixes the all-history rglob).

Previously the builder called ``root_dir.rglob("*.json.gz")`` over each source
root. On a gcsfuse-mounted bucket (zero-copy, metadata-fetched on demand) that
would issue a directory traversal across the ENTIRE history of the source, even
when only a small date window is requested. This module replaces that with
partition-aware discovery: a source declared ``partitioned`` enumerates ONLY
the ``YYYY/MM`` or ``YYYY/MM/DD`` directories that intersect the requested
per-station UTC interval (union across stations), so the metadata scan is
bounded by the requested date window, not by total history.

Key contracts
-------------
- ``partitioned`` layout (canary / cloud roots): artifacts live under
  ``<family_root>/<runs_subdir>/YYYY/MM/DD/<run_id>.<hash>.json.gz`` (or at
  ``YYYY/MM`` granularity). Discovery enumerates exactly the day (or month)
  directories that can contain an in-scope cycle. It NEVER walks the whole
  root.
- ``flat`` layout (default, preserved): original behavior -- ``rglob`` from
  the family root. Used by the existing local flat-fixture tests and the
  canonical production raw root, so their behavior is byte-for-byte preserved
  unless a source is explicitly declared ``partitioned``.
- A source declared ``partitioned`` NEVER silently falls back to a whole-root
  ``rglob``. If it is mis-configured (e.g. a flat directory passed under a
  partitioned declaration) the build fails closed rather than mixing layouts.

The partition directory set is derived entirely from the config-declared
granularity + the family's station UTC intervals, so it is deterministic and
independent of what objects actually exist.
"""

import re
from datetime import timedelta, timezone

_YEAR_MONTH_RE = re.compile(r"^(\d{4})/(\d{2})$")
_DAY_RE = re.compile(r"^(\d{4})/(\d{2})/(\d{2})$")


class PartitionConfigError(ValueError):
    """Invalid / inconsistent partition configuration (fail-closed)."""


def partition_layout(cfg_src):
    """Return the declared partition layout for a source family.

    Absent field -> ``flat`` (preserves existing behavior). Any value other
    than the two known layouts fails closed so a typo never silently switches
    discovery mode.
    """
    spec = cfg_src.get("source_partitioning") or {}
    layout = str(spec.get("layout") or "flat")
    if layout not in ("flat", "partitioned"):
        raise PartitionConfigError(
            f"unknown source_partitioning.layout {layout!r} for family "
            f"{cfg_src.get('name')}; must be 'flat' or 'partitioned'")
    return layout


def runs_subdir(cfg_src):
    """Return the partition root sub-directory for a partitioned source."""
    spec = cfg_src.get("source_partitioning") or {}
    sub = str(spec.get("runs_subdir") or "runs")
    if not sub or sub.startswith("/") or "/" in sub or sub in (".", ".."):
        raise PartitionConfigError(
            f"invalid source_partitioning.runs_subdir {sub!r} for family "
            f"{cfg_src.get('name')}")
    return sub


def granularity(cfg_src):
    """Return the declared partition granularity for a partitioned source."""
    spec = cfg_src.get("source_partitioning") or {}
    gran = str(spec.get("granularity") or "day")
    if gran not in ("day", "month"):
        raise PartitionConfigError(
            f"unknown source_partitioning.granularity {gran!r} for family "
            f"{cfg_src.get('name')}; must be 'day' or 'month'")
    return gran


def is_partitioned(cfg_src):
    return partition_layout(cfg_src) == "partitioned"


# ---------------------------------------------------------------------------
# UTC window -> partition prefix enumeration (deterministic)
# ---------------------------------------------------------------------------

def iter_partition_prefixes(granularity, start_utc, end_utc):
    """Yield 'YYYY/MM/DD' (day) or 'YYYY/MM' (month) prefixes whose partition
    buckets intersect [start_utc, end_utc) (an open-ended UTC window).

    A day bucket ``YYYY/MM/DD`` covers the UTC half-open day, and an
    in-window cycle with UTC date D is placed into that day bucket. A prefix is
    yielded iff the bucket half-open interval overlaps the requested window.
    The union over all selected stations' windows is the responsibility of the
    caller (pass the family's bounding interval).
    """
    # Normalize: a window that ends exactly at a bucket boundary should not
    # include the boundary bucket. We compare in naive-UTC arithmetic.
    s = start_utc.astimezone(timezone.utc)
    e = end_utc.astimezone(timezone.utc)
    if not (e > s):
        raise ValueError("partition window end must be after start")
    if granularity == "day":
        day = s.date()
        end_day = (e - timedelta(microseconds=1)).date()
        while day <= end_day:
            yield f"{day.year:04d}/{day.month:02d}/{day.day:02d}"
            day = day + timedelta(days=1)
    elif granularity == "month":
        y, m = (s.year, s.month)
        end_month = (e.year, e.month)
        while (y, m) <= end_month:
            yield f"{y:04d}/{m:02d}"
            y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    else:
        raise ValueError(f"unsupported granularity {granularity!r}")


def partition_prefixes_for_interval(granularity, start_utc, end_utc):
    """Return a sorted, de-duplicated list of partition prefixes for a window."""
    return sorted(set(iter_partition_prefixes(granularity, start_utc, end_utc)))


def _validate_prefix(rel_prefix, gran):
    tmp = rel_prefix.replace("\\", "/").strip("/")
    if gran == "day":
        if not _DAY_RE.match(tmp):
            raise PartitionConfigError(
                f"partition prefix {rel_prefix!r} is not YYYY/MM/DD")
    else:
        if not _YEAR_MONTH_RE.match(tmp):
            raise PartitionConfigError(
                f"partition prefix {rel_prefix!r} is not YYYY/MM")
    return tmp


def discover_artifact_dirs(root_dir, cfg_src, union_start, union_end):
    """Return the list of artifact directories to scan for a source family.

    For a partitioned source: ``<root_dir>/<runs_subdir>/<prefix>`` for each
    prefix intersecting [union_start, union_end). Raises PartitionConfigError
    if the sub-tree under root_dir is inconsistent (e.g. top-level flat files
    present), so a partitioned source never silently degrades to whole-root
    rglob. For a flat source returns [root_dir] (legacy rglob behavior).

    Only directories that exist are returned (missing partition buckets simply
    contribute no artifacts; required-cycle completeness is enforced separately
    by the fail-closed gap check).
    """
    layout = partition_layout(cfg_src)
    if layout == "flat":
        return [root_dir]
    gran = granularity(cfg_src)
    sub = runs_subdir(cfg_src)
    # Hard fail if the family root holds flat artifacts directly -- the
    # partitioned declaration would silently ignore them otherwise.
    dangling = [
        p for p in root_dir.iterdir()
        if p.is_file() and p.name.endswith(".json.gz")
    ]
    if dangling:
        raise PartitionConfigError(
            f"source declared partitioned but flat artifacts found directly "
            f"under {root_dir}: {sorted(p.name for p in dangling)[:5]}...")
    prefixes = partition_prefixes_for_interval(gran, union_start, union_end)
    base = root_dir / sub
    dirs = []
    for prefix in prefixes:
        valid = _validate_prefix(prefix, gran)
        d = base.joinpath(*valid.split("/"))
        if d.is_dir():
            dirs.append(d)
    return dirs
