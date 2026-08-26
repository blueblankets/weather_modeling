# V6 Historical Source Gap Retry Report

Date: 2026-08-25

## Outcome

The reviewed targeted retry set completed for all 1,588 family/cycle jobs.
Exactly 1,174 jobs were recovered and 414 remain non-OK. The recovery did not
enumerate or recollect any cycle that was already successful in the reviewed
ledgers.

| Family | Reviewed gaps | Recovered | Remaining |
|---|---:|---:|---:|
| GEFS operational | 18 | 0 | 18 |
| GFS GDEX | 37 | 22 | 15 |
| HRRR temperature | 766 | 576 | 190 |
| HRRR supplemental | 767 | 576 | 191 |
| **Total family/cycle jobs** | **1,588** | **1,174** | **414** |

The remaining HRRR rows cover 191 unique cycles: 190 affect both HRRR
families, and `2020-07-29T19:00:00Z` affects supplemental only.

## What fixed the HRRR block

For 577 paired cycles, the archive's consolidated `.zmetadata` object contained
only empty group declarations. The direct `.zarray` and `.zattrs` objects for
temperature, dewpoint, 10 m wind, cloud cover, forecast period, and forecast
reference time were still present. A dedicated fallback rebuilt only the
metadata catalog from those exact objects and retained the original V1 decoding
and identity validation.

Each recovered record binds the fallback collector and original V1 collector;
every direct metadata URL, HTTP identity, byte count, and SHA-256; the source
chunks and coordinates; and the compressed and decompressed artifact hashes.

One affected cycle (`2020-11-08T03:00:00Z`) remained rejected by both HRRR
collectors because the embedded forecast reference time does not match the
requested cycle. It was not substituted.

## Remaining gaps

- GEFS: 17 exact failed index/member objects still return HTTP 404; one cycle
  still fails the embedded index-step check.
- GFS: 22 cycles recovered. Nine still lack the required complete source
  identity, and six still fail on missing per-lead NCSS objects despite the
  file-server probe being available.
- HRRR temperature: 180 cycles have neither consolidated nor direct temperature
  metadata at the checked archive paths; ten fail embedded identity checks.
- HRRR supplemental: the same 180 archive-absent cycles remain, ten fail
  embedded identity checks, and one additional cycle loses a required source
  object after its metadata probe.

These rows remain explicit. No model, cycle, member, station, or neighboring
run was substituted.

## Immutable publication

The final package is published at:

`gs://kalshi-weather-research-noaa-native-20260712/intraday-data-foundation-v1/source-gap-retries-v1/20260825T220316Z-cb51f72`

- Objects: 1,177
- Bytes: 17,349,810
- Publication manifest SHA-256:
  `e8a0bb5dd4e26e141169ebdded4a20923be74e9c13782f2e034195014d5cbe1c`
- Generation receipt internal SHA-256:
  `ecac3360d717d8e0268b7feaef1e07c7c579b8ab89a74b0397cf766984c00c30`
- Retry attempts SHA-256:
  `68b4d14b2a117bdd27b1e68ffe2962c39acf222cca58f329ec3f05f89f56e0b4`

All 1,177 live Cloud Storage objects matched local sizes and MD5 hashes before
their generations were recorded in `gcs_publication_receipt.json`.

## Readiness result

The canonical full-history preflight was rerun after recovery. Package
engineering is `GO`; overall launch readiness remains `NO-GO`.

The canonical checker intentionally still reports the original 1,588 source
rows because the new generation-pinned retry package has not yet been merged
into the canonical checkpoint-root/evidence-lock contract. The effective
post-retry source residue is 414 jobs, as independently reconciled here.
Additionally, the dedicated least-privilege runtime identity and separate
execution authorization artifact are still absent.

No full-history execution was started.
