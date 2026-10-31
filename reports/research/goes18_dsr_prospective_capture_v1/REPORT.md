# GOES-18 DSR prospective capture — implementation checkpoint

**Status:** source-capture infrastructure validated; prospective station-window
capture has not yet produced a post-start scan. This is not a forecast-skill,
settlement, market-price, or trading-edge result.

## Scope and preregistered boundaries

This checkpoint implements board task #34, `goes18_dsr_prospective_capture_v1`.
The collector targets only the preregistered GOES-18 ABI Full Disk Mode 6 DSR
objects and the eight frozen 5×5 station windows. It records source receipts,
raw DSR/DQF pixels, decoded flux, listing/retrieval timings, and range hashes.
It does not read forecast labels, Kalshi prices, or model scores.

The registered prospective run is bounded to 60-second polling, one object in
flight, an 8,000,000,000-byte durable transfer reservation cap, and stop time
2026-11-13 08:00 UTC. Only byte ranges are allowed; there is no full-object
fallback. Per-request reservations are persisted before a response body is
consumed. A segmented append-only ledger, atomic receipts, receipt digests,
ETag pinning, and restart recovery preserve provenance and resume behavior.

## Implementation and checks

The collector is `scripts/research/collect_goes18_dsr_prospective_v1.py`.
The optional `satellite` dependency group contains h5py, netCDF4, and pyproj.
The test module covers key parsing, durable budget enforcement, chunked S3
listing, range response bounds, receipt integrity, and torn-ledger recovery.

Checks completed on 2026-10-31:

- Python compile check succeeded; all 10 focused unit tests passed, including
  a second-process lock contention check.
- One bounded live S3 listing poll completed over a chunked response. The
  response contained 9,764 bytes and 25 keys; 65,536 bytes were reserved before
  reading. The collector recorded the response hash, transfer encoding, and
  request/response timestamps.
- The listing contained no object whose scan end was at or after this run's
  capture start, so it queued and retrieved no station windows. This is an
  expected empty prospective smoke, not a coverage observation.
- A separate explicit-object parser smoke against the frozen historical source
  sample completed using 31 ranges and 1,968,908 range-payload bytes. This
  reproduces source/parser feasibility only; the sample had seven stations
  with all 25 DQF pixels equal to zero and KBOS with no DQF=0 pixels. Those
  single-object values are not representative coverage estimates.
- A forced post-reservation interruption was resumed from the durable ledger;
  the object then completed. An intentionally modified receipt was rejected
  by its digest check. Both checks used ignored smoke directories and are not
  part of the prospective run.

## Interpretation and remaining limits

The collector has passed bounded parser, listing, interruption/restart, and
integrity checks. No post-start DSR scan has yet been accepted, and no
prospective availability, quality, latency distribution, or forecast-value
claim is supported. A DSR station-window feature remains a hypothesis and
requires later, separately preregistered joins and held-out evaluation after
the settlement/event-producer gates are satisfied.

The run records local listing/retrieval receipt time, not the exact instant the
object first became publicly visible. Listing intervals therefore bound local
observation but do not prove NOAA publication latency. The conflicting global
NetCDF `approved users only` attribute is preserved in receipts pending
product-specific resolution.

## Reproduction artifacts

- Registration: `EXPERIMENT_REGISTRATION.json`
- External/local evidence: `source_register.md`
- Collector: `scripts/research/collect_goes18_dsr_prospective_v1.py`
- Focused tests: `tests/research/test_goes18_dsr_prospective_v1.py`
- Bounded listing smoke ledger: ignored runtime directory
  `data/raw/goes18_dsr_prospective_capture_v1_listing_smoke_v3`
- Historical object and interruption smoke outputs are likewise under ignored
  `data/raw/goes18_dsr_prospective_capture_v1_*_smoke*` directories.

