# Settlement-window alignment repair

## Audited diagnostic checkpoint

The resumed diagnostic proves numerical changes to the existing civil-day
panels. Independent reconstruction of its CSV and every panel threshold group
confirms 21,749 changed decision states of 137,712, across 954 station-dates.
Each listed changed state has a threshold-invariant feature change, so its
three materialized rows account for 65,247 changed rows of 413,136. This is
15.7931% of decision states. KSEA contributes 3,868; KPHX contributes zero.

The independent inventory checks all forecast, observation, label, panel,
config, producer-manifest and validation pins. All 2,498,643 recorded observation
LST dates agree with UTC conversion using the proposed fixed offsets. The
KBOS observation at 2026-05-18 04:24 UTC belongs to May 17 at 23:24 LST, although
the old civil-day grouping included it on May 18. Full identities and counts
are in `independent_inventory.json`; the original diagnostic remains preserved.

The interval is [midnight LST, next midnight LST), retaining the event-date
label. The [ASOS User's Guide](https://www.weather.gov/media/asos/aum-toc.pdf),
section 5.6.1, identifies the LST climate-day convention. The fixed day remains
24 hours across civil DST changes. The one-minute versus five-minute climate
measurement operator and captured-contract revision semantics remain separate.

Two limitations in the resumed diagnostic require the production comparison:
it examines only the first threshold, and its availability-unchanged flag was
unconditionally assigned. The repaired audit explicitly checks selected cycles
and excludes the next-day boundary. The full rebuild must compare every row,
threshold, and causal identity before accepting a complete change inventory.

No model was fitted at this checkpoint. The next committed stage implements
fixed-LST grouping behind a versioned configuration, rebuilds derived surfaces,
and reruns the affected evaluations without changing raw forecast history.

No running maximum is certified as a guaranteed settlement lower bound. ACIS
proxy values are retained unchanged; the known KLAX revision disagreement and
unproven KAUS/KDEN/KLAX revision semantics are not repaired by date alignment.
