# GOES-18 DSR prospective capture — implementation checkpoint

**Status:** source-capture infrastructure validated and running; one
post-start station-window scan has been accepted. Coverage, quality, latency,
and model-value conclusions remain preliminary. This is not a forecast-skill,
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

## Prospective source checkpoint

At the latest audited checkpoint, 2026-10-31 04:33 UTC, the live DSR collector
was still running. It had completed 14 one-minute polls, reserved 1,826,775
bytes under the 8 GB cap, and accepted one scan. The scan interval was
04:10:21–04:19:51.800 UTC; its first local listing was 04:25:34.331 UTC and its
accepted retrieval completed at 04:25:37.951 UTC. The 11,919,319-byte source
object was read with 14 HTTP 206 ranges totaling 909,271 bytes; no full object
was downloaded.

Every pixel in all eight station windows had DQF=0 in this scan, but every raw
DSR pixel was the fill value. Therefore usable nonfill flux coverage was 0/25
at each station. This is one overnight scan, not a quality or daylight
coverage estimate. The observation confirms that DQF=0 alone does not imply a
usable flux value; the separate [source-quality addendum](SOURCE_QUALITY_ADDENDUM_20261031.md)
records this distinction without changing the preregistered model hypothesis.

The read-only overlap audit validated this DSR receipt and 272 accepted CSM
receipt identities from task #26. Two accepted CSM scans fell inside the DSR
run's time window, but neither scan interval overlapped the one accepted DSR
interval. The audit reports zero matched pairs. The sample is too small to
estimate coverage or compare product availability distributions. In this
snapshot, local DSR scan-end-to-listing and scan-end-to-retrieval lags were
342.531 and 346.151 seconds (n=1); corresponding CSM lags were 91.857–103.601
and 92.381–104.052 seconds (n=2). These are local receipt intervals, not NOAA
first-publication times.

The source-only matching rule and validation requirements are frozen in
[`OVERLAP_AUDIT_PROTOCOL.md`](OVERLAP_AUDIT_PROTOCOL.md). The committed
[`OVERLAP_SNAPSHOT_20261031T0433Z.json`](OVERLAP_SNAPSHOT_20261031T0433Z.json)
binds the DSR run config/ledger and task-26 CSM manifest/ledger hashes. It used
no forecasts, labels, market prices, probabilities or scores.

## Interpretation and remaining limits

The collector has passed bounded parser, listing, interruption/restart, lock,
budget and integrity checks. One accepted overnight scan is not enough to
estimate prospective availability, daylight quality, CSM overlap or latency
distributions. A DSR station-window feature remains a hypothesis and requires
more accepted daylight receipts plus a separately preregistered held-out
evaluation after the settlement/event-producer gates are satisfied.

The run records local listing/retrieval receipt time, not the exact instant the
object first became publicly visible. Listing intervals therefore bound local
observation but do not prove NOAA publication latency. The conflicting global
NetCDF `approved users only` attribute is preserved in receipts pending
product-specific resolution.

## Reproduction artifacts

- Registration: `EXPERIMENT_REGISTRATION.json`
- External/local evidence: `source_register.md`
- Scan overlap method: `OVERLAP_AUDIT_PROTOCOL.md`
- First live source snapshot: `OVERLAP_SNAPSHOT_20261031T0433Z.json`
- DQF/fill interpretation: `SOURCE_QUALITY_ADDENDUM_20261031.md`
- Collector: `scripts/research/collect_goes18_dsr_prospective_v1.py`
- Read-only comparison: `scripts/research/audit_goes18_dsr_csm_overlap_v1.py`
- Focused tests: `tests/research/test_goes18_dsr_prospective_v1.py`
- Bounded listing smoke ledger: ignored runtime directory
  `data/raw/goes18_dsr_prospective_capture_v1_listing_smoke_v3`
- Historical object and interruption smoke outputs are likewise under ignored
  `data/raw/goes18_dsr_prospective_capture_v1_*_smoke*` directories.

