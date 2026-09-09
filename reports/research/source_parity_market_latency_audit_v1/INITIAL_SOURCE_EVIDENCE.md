# Initial real-source evidence — LAV parity audit v1

Date: 2026-09-09 UTC

This is the bounded post-predeclaration real-source smoke. It is **not** a parity
PASS and does not weaken the sample minimums in `PREDECLARATION.md`.

## Current LAV capture

The audit captured four real NOAA/NOMADS standard LAV bulletins for the
2026-09-09 12:30Z, 13:30Z, 14:30Z and 15:30Z cycles. Every payload parsed with
the production-equivalent fixed-width decoder into all 20 canonical stations and
25 temperature horizons, or 500 scientific keys per cycle.

All four events are left-censored for publication latency: the source returned
HTTP 200 on the first audit poll. They therefore prove current access and parser
compatibility but **cannot** estimate publication delay.

The same four logical identities were fetched a second time. Each second fetch
had the exact same SHA-256 as the first fetch. No content revision was observed
in this short smoke. That is evidence of short-interval stability only, not a
long-run revision verdict.

Exact retained identities are in `live_receipt_ledger.jsonl` and
`revision_table.csv`. Large raw payloads remain in the ignored audit data tree
and are not committed.

## Same-record live/archive overlap

For each of the four current cycles, the exact current-month historical archive
counterpart

`https://lamp.mdl.nws.noaa.gov/lamp/Data/archives/lmp_lavtxt.202609.HH30z.gz`

returned HTTP 404 during the bounded comparison. The result is therefore:

- requested live cycles: 4;
- compared identical logical cycles: 0;
- scientifically equal cycles: 0 (not tested, not failed);
- keyed mismatch rows: 0 (no overlap existed to compare);
- comparison status: `ARCHIVE_COUNTERPART_UNAVAILABLE` for all four cycles.

This means a same-logical-record live-first-versus-later-archive parity gate
requires prospective capture through archive rollover/finalization. A same-day
shortcut is unavailable. `mismatch_table.csv` consequently contains only its
schema header; it does not imply zero mismatch rate on an adequate sample.

## Real historical parser/anomaly regression

The audit exercised the same normalized decoder on the retained real source
object `lmp_lavtxt.202309.0930z.gz`, SHA-256
`870a8aca55f3817333becf3ff0f2c92f32328ada6b304322a1a4b3a6fbe520f2`,
11,963,827 bytes.

For cycle `2023-09-01T09:30:00Z` it produced:

- 20 canonical stations;
- 500 scientific keys;
- exactly one missing key caused by the known exact KLAS source anomaly;
- KLAS lead 570 minutes / valid 19:00Z raw token `177` preserved as null and
  marked `is_known_source_anomaly=true`.

This validates the audit decoder against a consequential retained real anomaly,
not only synthetic fixtures.

## Restart/resume smoke on a byte-exact real payload

The audit copied one retained real current LAV payload into the ignored smoke
area, deliberately created a partial `.part` file, then exercised the exact
atomic/recovery primitive used by the receipt collector.

Result:

- interrupted partial preserved to quarantine: yes;
- resumed bytes match retained source SHA-256 exactly: yes;
- resumed payload parsed successfully: 20 stations / 500 scientific keys.

Machine-readable evidence is in `retained_resume_smoke.json`.

## Receipt timing

There are zero uncensored publication events in this bounded smoke, so no live
latency quantile is estimated. Historical timing remains
`HISTORICAL_TIMING_UNCERTIFIED`.

## Frozen lag sensitivity

Because the minimum uncensored sample is not available, the frozen 15/30/45/60
minute stress grid was applied to the canonical 57-point 05:00–19:00 civil-local
surface over 2018-07-01 through 2026-06-30 for all 20 stations.

The current implementation is explicitly a clock-only half-hour-cycle-lattice
diagnostic. It does **not** certify era-specific LAV publication or object
presence and cannot measure downstream LAV feature-value changes because no LAV
feature consumer exists on the audited integration state.

Across 3,331,080 station/decision states, pairwise selected-cycle differences
were:

| Delays | Different selected cycle | Fraction |
|---|---:|---:|
| 15 vs 30 min | 818,160 | 24.5614% |
| 15 vs 45 min | 1,694,760 | 50.8772% |
| 15 vs 60 min | 2,512,920 | 75.4386% |
| 30 vs 45 min | 876,600 | 26.3158% |
| 30 vs 60 min | 1,694,760 | 50.8772% |
| 45 vs 60 min | 818,160 | 24.5614% |

The correct interpretation is that source-cycle selection is highly sensitive
to the unresolved publication lag. It is not evidence that any one lag is right,
and no weather model was scored.

## Current source-admission state after this smoke

- Scientific parity: `PARITY_EVIDENCE_INCOMPLETE`.
- Historical timing: `HISTORICAL_TIMING_UNCERTIFIED`.
- Revision evidence: no revision observed across two short-interval fetches of
  four identities; insufficient for a revision PASS.
- LAV deployment-grade causal admission: **not approved** pending adequate
  same-record live/archive overlap and timing evidence.

