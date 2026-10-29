# NDFD Fixed-LST Alignment and Captured Content Audit

Date: 2026-10-29 05:31 UTC

Experiment: `ndfd_edited_maxt_c1b_v1`

Scope: source-only alignment of prospectively captured NDFD MaxT objects. The
materializer and source-content comparison do not use settlement labels, Kalshi
prices, forecast scores, or trading results. A later rule-text web search did
surface live October 29 price snippets; that exposure and the exclusion of the
date from price-based confirmation are recorded in `SOURCE_FEASIBILITY.md`.

## Method

`scripts/research/ndfd_interval_alignment_v1.py` materializes one row per
captured object, GRIB band, and target station. It reconstructs the interval
start as GRIB reference time plus the recorded forecast lead, and takes the
GRIB valid time as the interval end. Both endpoints are converted using the
station's fixed Local Standard Time offset from the frozen collector config.

The output retains the source key and SHA-256, parser and grid identities,
local successful-GET receipt, archive `LastModified`, station-cell identity,
temperature value, interval bounds, and event-date alignment. Only the local
successful-GET receipt is marked as availability evidence. Archive
`LastModified` is preserved as metadata and is never used as an availability
fallback.

Positive-duration overlap dates are listed explicitly. A date is assigned only
when an interval overlaps one fixed-LST date and its right endpoint is not
exactly local-standard midnight. Multi-date and midnight-boundary cases remain
unassigned. Interval duration and the fraction of one settlement day are kept
as metadata; a 12-hour daytime maximum is not treated as a full-day maximum or
as a settlement-safe bound.

## Snapshot and validation

- Config SHA-256: `441f1a0a17287a2771e2307c9ccab164a152d26b618720e93ab58d7734ee7756`
- Source ledger: 38 entries, tail SHA-256 `ab321e322d8e6a11465a9c44dbecaabce352206c11703bda47d76d722a8d54d1`
- Captured objects: 11, totaling 34,442,902 bytes; the source audit's full parser reparse at 05:25Z matched all 11 parser payloads to the capture-time ledger
- The 05:31Z alignment pass rechecked byte counts and SHA-256 for all 11 raw objects
- Materialized records: 264 station-band rows, 33 per station; all intervals are 43,200 seconds (12 hours)
- All 264 rows overlap exactly one unambiguous fixed-LST event date: 88 each for October 29, 30, and 31, 2026
- No interval spans multiple event dates, ends exactly at fixed-LST midnight, or lacks a local GET receipt in this snapshot
- The current mapper/update utility passes 12 focused tests and the collector-audit tests pass (16 total)

## Captured issue-to-issue content changes

The next source snapshot ends at ledger sequence 39 / 40 entries, tail SHA-256
`4735e138e7abefa70be246a5155dd990b2604148ead2552c3462885eb912eac4`. Its
05:38:28Z poll found no new key, so the same 11 objects and 34,442,902 bytes
remain in the interval audit. The materializer checks object bytes and hashes,
then compares only identical station, band, and valid-interval identities in
successful local GET-receipt order.

The 05:44Z re-run after poll sequence 40 (41 ledger entries, tail SHA-256
`329783d8fdcf592f88751b8ac63eedb0f54b41e28387bd6647f9db7a042a9d3c`)
rechecked the same 11 raw objects and returned the same 264 rows and update
summary.

Across 10 adjacent object comparisons, 240 station-band values were comparable.
Four values changed (1.7%): band 1 had 0/80 changes, band 2 had 2/80, and band
3 had 2/80. All four changes were in the 04:46Z-to-05:06Z issue transition:

| Station | Band | Absolute change | Valid interval (UTC) |
|---|---:|---:|---|
| KMSY | 2 | 0.900000°F | 2026-10-30 12Z–2026-10-31 00Z |
| KDEN | 2 | 1.080011°F | 2026-10-30 12Z–2026-10-31 00Z |
| KBOS | 3 | 0.900000°F | 2026-10-31 12Z–2026-11-01 00Z |
| KMSY | 3 | 1.979956°F | 2026-10-31 12Z–2026-11-01 00Z |

The 04:46Z issue was locally received at 04:53:20.895Z; the 05:06Z issue was
received at 05:13:24.622Z. These two snapshots were both captured after the
prospective session began. The earlier 00:16Z–03:06Z archive objects were
downloaded together during startup around 03:32Z; their local receipt times do
not prove when those revisions first became available to a market participant.

This describes forecast-content changes only. It does not establish accuracy,
incremental value over C1+B, original source availability, settlement labels,
or trading edge. The four changed values do not change the no-score gate.

## Prospective continuation through the 05:46Z issue

The 05:46Z issue (`YGUZ98_KWBN_202610290546`) was received locally at
`2026-10-29T05:53:30.514Z`. After that receipt, the collector remained live and
a full parser/hash reparse passed for 12 objects / 37,576,751 bytes, 44 ledger
entries, zero missed keys, and zero finalized UTC dates. Ledger tail SHA-256:
`cb92d0b10da63a09e763fa0bc9352aa94abe56c77a8f47210c1a9d78542411f7`.

The fixed-LST materializer rechecked all 12 object hashes and emitted 288 rows
(36 per station). Every interval is 12 hours; 96 rows map unambiguously to each
of October 29, 30, and 31. There are no multi-date spans, midnight-end rows,
or missing local receipts. The snapshot JSONL contains 289 records including
its manifest at
`data/derived/ndfd_edited_maxt_c1b_v1/interval_alignment_asof_20261029T055330Z.jsonl`
and has SHA-256
`bc4d1006fdbf4002fd8b9052967c2d27710bbb3a941947927d0443dd34af7b85`.

Across the 11 adjacent issue transitions, 264 identical station/band/valid-
interval values were compared. Four changed (1.5%): band 1 was unchanged in
88/88 comparisons; bands 2 and 3 each changed in 2/88. All four changes remain
in the 04:46Z-to-05:06Z transition. The new 05:46Z issue introduced no parsed
value changes relative to the preceding 05:06Z issue. This extends source-
content stability evidence only; it provides no forecast-skill or market-edge
evidence and does not alter the no-score gate.

## Interpretation and limits

The captured bands have a clean one-date mapping for this snapshot. That
resolves the date-assignment ambiguity for these intervals, but not their
partial-day coverage: each band covers 12 hours of a 24-hour fixed-LST
settlement date. A future feature experiment must preserve interval duration,
valid period, issue identity, and local receipt timing, and decide its
selection rule before scoring. This audit does not establish original source
availability, predictive value, exact settlement binding, or executable edge.

The audit remains inside board task #13's source-feasibility phase. Task #12's
settlement-source/version gate is still unresolved, so no performance scoring
or market comparison is authorized for this task.

Reproduce the current summary with:

```powershell
python scripts/research/ndfd_interval_alignment_v1.py
```

An optional JSONL snapshot may be written under
`data/derived/ndfd_edited_maxt_c1b_v1/` with `--output`; the manifest binds the
config hash, ledger tail, and local-receipt rule. The output writer is atomic
and rejects destinations outside that derived-data directory.
