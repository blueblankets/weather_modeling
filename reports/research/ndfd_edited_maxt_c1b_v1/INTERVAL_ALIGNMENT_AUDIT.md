# NDFD Fixed-LST Interval Alignment Audit

Date: 2026-10-29 05:31 UTC

Experiment: `ndfd_edited_maxt_c1b_v1`

Scope: source-only alignment of prospectively captured NDFD MaxT objects. No settlement labels, Kalshi prices, forecast scores, or trading results were read or produced.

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
- Nine focused interval-alignment tests and the four existing collector-audit tests pass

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
