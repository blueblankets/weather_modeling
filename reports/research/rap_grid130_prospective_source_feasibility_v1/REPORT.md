# RAP Grid-130 prospective source feasibility

**Experiment:** `rap_grid130_prospective_source_feasibility_v1`
**Board task:** #22
**Branch:** `codex/rap-grid130-prospective-source-v1`
**Base:** `392209f8e69b4a2e01093180af1d79dc76b13c3c`
**Scope:** NOAA source identity, parsing, local receipt, bounded capture feasibility. No labels, payouts, market prices, scores, or trades.

## Result

**Source path and one-cycle capture: PASS.** The NOAA public RAP AWS route served the expected Grid-130 `TMP:2 m above ground` field. The live source smoke decoded all eight C1+B target grid points. A full `2026-10-29T12:00Z` capture then decoded f00-f21 at all eight stations, preserving per-lead index and range identities and local receipt times.

**Model value: NOT TESTED.** This report does not establish RAP forecast skill, incremental value beyond C1+B, a market edge, or timely first-public availability. The complete run was captured at 17:25:23Z–17:25:46Z, after many early valid times. Only the separately repeated f05 smoke received its selected bytes before valid time: 16:54:57Z for 17:00Z. Both are local receipt records for those requests, not publication-time certificates.

## Source and parse evidence

- Source: `https://noaa-rap-pds.s3.amazonaws.com`
- Product: `awp130pgrb`, NCEP Grid 130, 451 × 337 Lambert grid.
- Field: GRIB short name `2t`, height-above-ground level 2 m, Kelvin.
- Cycle: 2026-10-29 12Z; standard leads f00-f21.
- All 22 corresponding `.idx` objects were available and contained one unique correctly identified TMP:2m entry. Their selected message slices totaled 1,560,527 bytes; the 22 index files totaled 431,917 bytes.
- The f05 smoke selected bytes 10,658,147–10,729,057 (70,911 bytes), with HTTP 206 and exact Content-Range. The repeated f05 fetch had the same index hash, field ETag, range hash, GRIB cycle/lead/grid identity, and decoded station values.
- f05 local range receipt: 2026-10-29T16:54:57Z; valid time: 17:00Z. Repeat receipt: 16:55:00Z. This is one successfully retrieved object, not evidence of general RAP latency.
- The full-cycle compact record contains 22 leads × 8 stations. All embedded lead identities and source ETag/range/hash fields were present.

The generic GEFS index parser rejects equal offsets present in RAP's text indexes. The RAP-specific parser used by the existing RAP collector accepts these shared offsets and correctly derives each TMP:2m range. The sizing audit was corrected to use that RAP parser; the resulting 22/22 scan passed.

## Collector and bounded estimate

The prospective collector reuses the existing RAP decoder and compact, content-addressed cycle format. It records each index and GRIB range local receipt, source ETag, Last-Modified, Content-Range, byte count, hash, embedded GRIB identity, and station values. It uses:

- one readiness probe, a complete 22-lead index preflight, and the existing collector's index recheck/range retrieval;
- at most two lead workers and a 0.5-second minimum request-start interval (2 starts/second);
- 5-minute readiness polling, a 6-hour cycle expiry window, and a 24-consecutive-expired-cycle pause;
- a single-instance OS lock, append-only attempt and terminal ledgers, atomic gzip records, content-hash paths, orphan-artifact recovery, and a 256 KiB compressed cap per cycle;
- three bounded attempts per network helper call.

The first full-cycle attempt failed on one transient f19 range connection error. It was logged as retryable and produced no partial terminal record. The next run succeeded. Re-running the completed cycle produced no new run file or terminal row: one artifact and one terminal row remained.

Observed full-cycle output was 7,284 compressed bytes, below the 262,144-byte cap. For 1,800 hourly cycles over 75 days, the hard compressed-output cap is 471,859,200 bytes (450 MiB); the one-cycle observed-size projection is about 13.1 MB if stable.

Using the sampled cycle's index/range sizes, the 75-day projection is:

- 2.81 GB selected GRIB message slices;
- up to 4.20 GB of index bytes under the configured six-hour polling bound, based on the largest sampled single index;
- up to 250,200 helper calls before helper retries, or 750,600 HTTP attempts at the configured retry limit;
- about 7.01 GB total index plus range payload bytes before retries.

The transfer projection is based on one cycle and index sizes can change. The per-cycle compressed-output cap and request controls are enforced by the collector; the byte projection is an estimate, not a promise about future NOAA object sizes.

## RAP status around the RRFS transition

NWS SCN26-47 schedules the Nov 3, 2026 12Z retirement of NAM, SREF, HREF, HiresW, and NAM MOS. SCN26-48 schedules RRFS/REFS implementation and states that these systems replace NAM/HREF/SREF/HiresW. SCN26-89 describes downstream NBM and Model Analysis and Guidance changes tied to RRFS and those retirements. None of these notices states that RAP will continue or retire. Their omission of RAP is not affirmative continuity evidence. The NCEP RAP description's earlier projected replacement date is not current transition evidence.

NCEP's live production-status page was marked valid at 2026-10-29 11:27 UTC and listed RAP cycles 00-11 and 12-23 in the production suite. This supports that RAP remained an operational production system several days before the scheduled transition. It does not establish RAP's status after the transition, first-public product timing, or accepted event-time availability.

During the full-cycle capture at 17:25Z, the NCEP NOMADS RAP production directory snapshot did not list Oct 29, although the NOAA RAP AWS route served the Oct 29 12Z product. A later direct GET of the [NCEP NOMADS RAP production index](https://nomads.ncep.noaa.gov/pub/data/nccf/com/rap/prod/) returned HTTP 200 at 2026-10-29T19:48:11.5858164Z–19:48:11.8226840Z and listed both `rap.20261028/` and `rap.20261029/`; the Oct 29 directory's displayed modification time was 19:47. The exact response is `nomads_rap_prod_index_20261029T194811Z.html` (SHA-256 `0e67dc14c6ba17ed1aacb0de041c9df68152257660c4031d291390cb867849bb`). This establishes that the date directory was visible on NOMADS at that retrieval, not first-public time for any particular field or lead. The exact operational disposition at the Nov 3 change therefore remains **unresolved**. Source continuation must be confirmed from the actual post-transition production feed before RAP is treated as a stable model input.

Primary source notices:

- [NWS SCN26-47, updated Oct 2, 2026](https://www.weather.gov/media/notification/pdf_2026/scn26-47_Updated_Retirement_of_NAM_SREF_HREF_HiresW_NAM_MOS_aac.pdf)
- [NWS SCN26-48, updated Oct 15, 2026](https://marine.weather.gov/product.php?format=CI&glossary=0&issuedby=WSH&product=PNS&site=MHX&version=4)
- [NWS SCN26-89, Oct 2, 2026](https://www.weather.gov/media/notification/pdf_2026/scn26-89_RRFS_Downstream.pdf)
- [NCEP current production status](https://www.nco.ncep.noaa.gov/pmb/nwprod/prodstat_new/prdst_main.html) (page valid 2026-10-29 11:27 UTC)
- [NCEP RAP production directory](https://nomads.ncep.noaa.gov/pub/data/nccf/com/rap/prod/)
- [NCEP RAP system page](https://emc.ncep.noaa.gov/emc/pages/numerical_forecast_systems/rap.php)

## Prospective capture plan

The source and size gates passed, and the prospective source-only capture launched at 2026-10-29T17:31:17Z for 1,800 hourly cycles from 2026-10-29T17:00Z through 2027-01-12T17:00Z (end exclusive). The first f21 index probe for the 17Z cycle returned HTTP 404 at 17:31:18Z. By 19:09Z, cycles 17Z and 18Z had each finalized as `ok`, with all 22 leads and eight stations. The two compressed run objects (7,244 and 7,227 bytes) independently matched the content hashes in the terminal ledger. Their selected GRIB range receipts were 19:08:46Z–19:09:09Z and 19:09:22Z–19:09:42Z; the terminal ledger atomically accepted those cycles at 19:09:09Z and 19:09:42Z, respectively. For this collector, the terminal acceptance time is the conservative event-time availability; earlier per-field range receipts only show transport completion because partial cycles are not emitted. The 19Z cycle's f21 index returned HTTP 404 at 19:09:43Z, 19:14:44Z, 19:19:45Z, and 19:24:46Z and remains pending; capture progress at 19:24:46Z was 2/1,800 finalized. These local retrieval observations do not certify first-public timing or establish a persistent source outage. Each cycle is accepted only after f21 is listed and the full f00-f21 index set validates; missing cycles retry until the six-hour expiry, then remain explicit in the ledger. A sustained 24-cycle gap pauses the process. The process uses no paid service and writes under ignored `data/raw/`.

The future candidate, if separately registered after event-producer and settlement gates pass, is:

`max(RAP 2-m forecast temperature over remaining fixed-LST settlement hours and locally received by the decision) - frozen C1 operator base`.

No model-value test is part of this source task.

## Reproducibility identities

| Artifact | SHA-256 |
|---|---|
| Prospective capture config | `bbb46de20034e46015e0845dae5f424fa710367dba1c63b5231df4fecc529286` |
| Eight-station catalog file | `c6bb52cf27fe7aeb3e16e61b9abb74bc5fd3bb9eb3024e7a486de0da358c642e` |
| Live smoke script | `1ecad61e9cd225317c46ce50637a1ff2a8e63360831e419c4cd17e8c8b58b387` |
| Live smoke JSON | `1e46b4de7cc1a8984e251ec2d589f4ac2c750dc951a51accc534dfbbb5863aeb` |
| Cycle sizing script | `66a70ce7d8f7f2f151c2c4a0fd80ade64614a107859370ab1a8eab10d6c5c53a` |
| Cycle sizing JSON | `1dced3aaff55f6d6bbd92f94076caf275f5ab4898f5f17779682648b925851ad` |
| Prospective capture script | `22ad30d03cd696fa8f88bcf40e7eed1a6fd20285666ee3d25b6db84344044870` |
| Focused test file | `10fd1d44e9823f95cb982db2f228e16f3139dbec00b1c5c023aae24390fcdae5` |
| Full-cycle compact record (ignored raw-data path) | `c7d6aac9c829768626c75270369dc8ce214428512c8a45bdfd7d4eefa5923f8e` |

Focused validation: `9 passed` across the new capture tests and existing RAP text-index tests. Python compilation passed. No scores were computed.

## Decision

**Proceed with source-only prospective capture; keep RAP out of the canonical model.** Verify the public feed after Nov 3 and retain exact local-receipt semantics. A separate experiment registration, accepted event-time producer, settlement binding, and frozen model comparison are prerequisites for any skill or market-value claim.
