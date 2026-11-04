# GOES-18 DSR prospective capture — implementation checkpoint

**Status:** capture stopped early at the user's direction after poll 227
completed at 2026-11-04T04:21:19Z. The final summary records nine accepted
nighttime all-fill receipts, 25 stale pre-arm objects, no retryable or terminal
objects, 22,512,319 reserved bytes, and 9,928,233 actual range-payload bytes.
No qualifying daylight sample was collected, so the frozen source gate remains
unmet. The tracked collector session exited and its lock was released; its last
ledger event is `poll_complete`, with no explicit `run_stopped` event. No
forecast improvement, settlement, market-price, or trading-edge result has
been established.

The run's intermediate recovery and poll-124 history is retained below as a
dated checkpoint. The later center-mapping diagnostic is metadata-only; it does
not infer per-pixel geometry from the missing original x/y axis samples.

## Scope and preregistered boundaries

This checkpoint implements board task #34, `goes18_dsr_prospective_capture_v1`.
The collector targets only the preregistered GOES-18 ABI Full Disk Mode 6 DSR
objects and the eight frozen 5×5 station windows. It records source receipts,
raw DSR/DQF pixels, decoded flux, listing/retrieval timings, and range hashes.
It does not read forecast labels, Kalshi prices, or model scores.

The original prospective run was bounded to 60-second polling, one object in
flight, an 8,000,000,000-byte durable transfer reservation cap, and stop time
2026-11-13 08:00 UTC. Only byte ranges are allowed; there is no full-object
fallback. Each response body is preceded by a durable append-only reservation;
the JSON budget snapshot is rebuilt from that ledger after an interrupted
write. Receipts, receipt digests, ETag pinning and restart recovery preserve
provenance and resume behavior.

## Current recovery checkpoint — 2026-11-04

Before recovery, the run summary at poll 96 had seven accepted DSR objects,
12,720,516 reserved bytes of the 8,000,000,000-byte cap, and two terminal
object states. Both were local `PermissionError [WinError 5]` failures while
replacing `budget_state.json`; neither failed attempt reached a range body.
The 1,400 pixels in those seven accepted station-window receipts were DQF=0
but raw fill at nighttime. Recovery reopened only those two registered keys.
After switching the collector to the approved network session, polls 102
and 103 accepted the two recovery keys. Thirteen older pre-arm objects were
marked stale and are not being backfilled. All nine accepted scans are
nighttime at the target stations: all 1,800 window pixels have DQF=0 and raw
DSR fill 65535, leaving 0 usable nonfill pixels.

The daylight preflight was armed at 02:01:37Z. At poll 124, 15,762,111 bytes
were reserved under the original 8 GB cap and 1,534,267 bytes of the
67,108,864 additional DSR-range cap had been reserved. No accepted receipt or
DSR-range reservation was added after poll 114; stale pre-arm listings rose
from 14 to 15. The recovered scans ended on October 31 and were accepted
locally roughly 93 hours later; they are excluded from the post-arm 12+3 sample
and are not evidence of NOAA publication delay. The tracked collector session
70803 answered at 02:37:54Z, and poll 124 completed at 02:37:51Z, but no
qualifying daylight sample is available yet. Polls 97–101 had retryable DNS
failures before a listing response; network-enabled polling then succeeded.

NOAA's GOES-18 Shortwave Radiation Budget Full Validation ReadMe states that
DSR retrievals are produced only during daytime when solar zenith angle is
below 90 degrees ([source register E02](source_register.md#noaa-product-access-and-validation-sources)).
The nine currently accepted October 31 scan windows were overnight at all
frozen airport windows, so raw fill 65535 is consistent with declared temporal
coverage and does not by itself indicate a parser failure. This interpretation
does not establish usable daylight pixels; only the frozen post-arm geometry,
nonfill, DQF, and timing gate can do that.

The recovery code makes the journal authoritative for reservations, uses a
bounded replace retry, records its active code hash without changing the
original run configuration, and exposes a one-shot recovery mode limited to
the two registered WinError 5 records. The full recovery and capped daylight
qualification rules are in
[`RECOVERY_AND_DAYLIGHT_QUALIFICATION_AMENDMENT_20261104.md`](RECOVERY_AND_DAYLIGHT_QUALIFICATION_AMENDMENT_20261104.md).
The sample is 12 strict good-quality scans plus 3 SZA-edge scans, with 64 MiB
of additional reserved DSR range bytes. The collector stops requests at sample
completion and remains paused for the audit; listings remain under the
original 8 GB cap. The gate requires at least 13 of 25 pixels per usable
window, availability at 6 of 7 eligible stations on 9 of 12 strict scans, and
local retrieval within 600 seconds for at least 9 of 12 strict receipts. The
two registered local-write failures remain eligible for one retry; unrelated
pre-recovery objects are ledgered as stale and not downloaded. Task #35 showed
the angle fields are scalar thresholds, so no per-pixel angle claim is made.
This remains source-only.

## Implementation and checks

The collector is `scripts/research/collect_goes18_dsr_prospective_v1.py`.
The read-only preflight auditor is
`scripts/research/audit_goes18_dsr_daylight_preflight_v1.py`. It verifies
sample membership, receipt hashes, raw DQF/DSR grids, geometry, the 64 MiB
reservation cap, station usable-pixel counts and receipt timing before it emits
a pass/fail result. The optional `satellite` dependency group contains h5py,
netCDF4, and pyproj. Focused tests cover collection persistence and the
preflight auditor's complete, failed-coverage, incomplete and tampered-receipt
cases.

Checks completed on 2026-10-31:

- Python compile check succeeded; all 22 focused tests passed across the range
  reader, prospective collector and DSR/CSM overlap auditor. The suite includes
  a second-process lock contention check, identity failures, interruption
  recovery, bounded responses and fill-versus-quality behavior.
- The initial bounded live S3 listing smoke completed over a chunked response.
  It contained 9,764 bytes and 25 keys; 65,536 bytes were reserved before
  reading. At that early poll no object met the run's scan-end floor; a later
  poll accepted the first prospective object.
- A separate explicit-object parser smoke against the frozen historical source
  sample completed using 31 ranges and 1,968,908 range-payload bytes. This
  reproduces source/parser feasibility only; the sample had seven stations
  with all 25 DQF pixels equal to zero and KBOS with no DQF=0 pixels. Those
  single-object values are not representative coverage estimates.
- A forced post-reservation interruption was resumed from the durable ledger;
  the object then completed. An intentionally modified receipt was rejected
  by its digest check. Both checks used ignored smoke directories and are not
  part of the prospective run.
- On 2026-11-04, all 32 focused tests passed across the collector, daylight
  preflight auditor and DSR/CSM overlap auditor. Synthetic checks cover
  persistence recovery, a passing preflight, failed station coverage,
  incomplete samples, tampered receipts, and recovery parser hashes that are
  accepted only when bound by the append-only ledger. No live daylight sample
  has yet been audited.

## Recovered DSR/CSM overlap audit — 2026-11-04

The refreshed receipt-bound snapshot
[OVERLAP_SNAPSHOT_20261104T0222Z.json](OVERLAP_SNAPSHOT_20261104T0222Z.json)
has SHA-256
8b5db349be6c88026604b4ca4bd4610d5abaefe106a596da5a0a4693da5832fe.
It validates all nine accepted DSR receipt identities and 293 accepted CSM
identities. Sixteen scan-interval pairs overlap across eight of the nine DSR
scans; one DSR scan has no CSM interval overlap. Seven of the 23 CSM scans
inside the DSR window have no DSR overlap. This is temporal source coverage,
not pixel-level identity, CSM station quality or proof that either product was
ready for a decision.

All nine DSR receipts are nighttime at the target airports, with 1,800/1,800
pixels DQF=0 but raw fill; usable flux remains zero. Two receipts were accepted
during recovery roughly 93 hours after their October 31 scan ends. The audit
therefore shows both first local listing and accepted local retrieval times;
the late accepted-retrieval lag is a recovery delay, not NOAA first-public
latency or decision-time feature availability.

The CSM manifest reports 293 accepted objects and status 'running', but its
last poll is 2026-10-31T06:18:59.070Z. Current process liveness is not inferred
from this snapshot. CSM coverage in this task remains KSEA-only evidence.

## Earlier prospective source checkpoint — 2026-10-31

The earlier 2026-10-31T0457Z receipt-validated snapshot was bound to the DSR
ledger and CSM manifest/ledger through 04:56:38 UTC. It validated four
accepted DSR receipts and 277 accepted CSM object identities from task #26. The DSR
summary was current through 04:56:57 UTC after 38 one-minute polls; at that
summary checkpoint 6,122,574 bytes were reserved and 4,029,076 actual
range-payload bytes were recorded under the 8 GB cap. There were no missing,
retryable or terminal receipts. The four scan intervals were
04:10:21–04:19:51.800, 04:20:21–04:29:51.800, 04:30:21–04:39:51.800, and
04:40:21–04:49:51.800 UTC.

All four scans had DQF=0 at every station pixel, but every raw DSR value was
fill, so usable nonfill flux was 0/800 pixels across the eight 5×5 windows.
All four intervals are nighttime at the target stations. NOAA's current PUG
limits DSR production to local and solar zenith angles through 90 degrees.
Its good-quality conditions include local zenith ≤70 degrees, solar elevation
>25 degrees, and solar zenith ≤70 degrees. The nighttime fills are therefore
consistent with the SZA production boundary, not evidence of daytime failure.
Approximate station-center SZA across the four scan midpoints ranges from
123.859 to 158.718 degrees. The accepted projection and frozen station centers
give local zenith angles from 44.188° to 81.084°; KBOS exceeds the 70-degree
good-quality bound while remaining within the 90-degree production bound.
The earlier daytime task-32 screen's degraded KBOS DQF is consistent with this
geometry, though per-pixel angles were not extracted. The observed DQF=0 plus
fill combination remains unexplained. See the [source-quality
addendum](SOURCE_QUALITY_ADDENDUM_20261031.md) for calculations and watch
windows. The fourth receipt names retrieval and quantitative local- and
solar-zenith coordinate fields, but no angle pixel values were captured.

Seven CSM scans fell within the DSR run window. Six unique DSR/CSM scan pairs
had positive temporal overlap: each of the second, third and fourth DSR scans
overlapped two CSM scans. The second scan's overlaps were 157.5 and 157.4
seconds; the other four were 157.4 seconds each. The first DSR scan and one
CSM scan had no pair. This is scan-time overlap only: it does not imply
identical pixel acquisition, data assimilation or contemporaneous availability.
The CSM collector provides KSEA geometry evidence only, not eight-station
quality coverage.

Across the four DSR scans, scan-end-to-first-local-listing lags were
342.531–361.806 seconds and scan-end-to-accepted-retrieval lags were
346.151–365.408 seconds. For the seven CSM scans, corresponding local lags
were 54.799–103.601 and 55.250–104.052 seconds. These are local receipt times,
not NOAA first-publication latency. The sample remains too small to estimate
coverage or stable product-availability distributions.

The source-only matching rule and validation requirements are frozen in
[`OVERLAP_AUDIT_PROTOCOL.md`](OVERLAP_AUDIT_PROTOCOL.md). The first snapshot
[`OVERLAP_SNAPSHOT_20261031T0433Z.json`](OVERLAP_SNAPSHOT_20261031T0433Z.json)
is retained; the refreshed
[`OVERLAP_SNAPSHOT_20261031T0438Z.json`](OVERLAP_SNAPSHOT_20261031T0438Z.json)
is retained. The
[`OVERLAP_SNAPSHOT_20261031T0457Z.json`](OVERLAP_SNAPSHOT_20261031T0457Z.json)
binds four accepted DSR receipts and the task-26 CSM manifest/ledger at that
checkpoint.
Neither used forecasts, labels, market prices, probabilities or scores.

## Interpretation and remaining limits

The collector has passed bounded parser, listing, interruption/restart, lock,
budget and integrity checks. Four all-fill overnight scans are not enough to
estimate prospective availability, daylight quality or stable latency. The
scan overlap makes the source comparison feasible, but no daylight flux has
been observed. A DSR station-window feature remains a hypothesis and
requires accepted daylight receipts plus a separately preregistered held-out
evaluation after the settlement/event-producer gates are satisfied.

The same NOAA PUG states that GOES ABI Enterprise DSR processing always uses
the indirect retrieval path; the direct path is disabled for ABI processing.
The indirect estimate uses ABI reflectance, cloud-related products when
available, solar geometry, and ancillary atmospheric inputs including NWP
water-vapor and ozone information. DSR is therefore not an independent ground
radiometer observation. A future feature test must ask whether receipt-timed
DSR improves forecasts beyond existing ABI-cloud and model inputs, while
respecting the daylight production and availability limits.

The run records local listing/retrieval receipt time, not the exact instant the
object first became publicly visible. Listing intervals therefore bound local
observation but do not prove NOAA publication latency. The conflicting global
NetCDF `approved users only` attribute is preserved in receipts pending
product-specific resolution.

## Reproduction artifacts

- Registration: `EXPERIMENT_REGISTRATION.json`
- External/local evidence: `source_register.md`
- Scan overlap method: `OVERLAP_AUDIT_PROTOCOL.md`
- Initial live source snapshot: `OVERLAP_SNAPSHOT_20261031T0433Z.json`
- Earlier refreshed live snapshot: `OVERLAP_SNAPSHOT_20261031T0438Z.json`
- Earlier refreshed live snapshot: `OVERLAP_SNAPSHOT_20261031T0448Z.json`
- Earlier live source snapshot: `OVERLAP_SNAPSHOT_20261031T0457Z.json`
- Recovery overlap snapshot: `OVERLAP_SNAPSHOT_20261104T0222Z.json`
- DQF/fill interpretation: `SOURCE_QUALITY_ADDENDUM_20261031.md`
- Recovery and daylight qualification gate:
  `RECOVERY_AND_DAYLIGHT_QUALIFICATION_AMENDMENT_20261104.md`
- Collector: `scripts/research/collect_goes18_dsr_prospective_v1.py`
- Read-only comparison: `scripts/research/audit_goes18_dsr_csm_overlap_v1.py`
- Focused tests:
  `tests/research/test_goes18_dsr_prospective_v1.py` and
  `tests/research/test_goes18_dsr_daylight_preflight_v1.py`
- Daylight preflight auditor:
  `scripts/research/audit_goes18_dsr_daylight_preflight_v1.py`
- Bounded listing smoke ledger: ignored runtime directory
  `data/raw/goes18_dsr_prospective_capture_v1_listing_smoke_v3`
- Historical object and interruption smoke outputs are likewise under ignored
  `data/raw/goes18_dsr_prospective_capture_v1_*_smoke*` directories.

