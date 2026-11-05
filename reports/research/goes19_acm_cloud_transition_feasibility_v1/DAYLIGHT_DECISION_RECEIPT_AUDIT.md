# GOES-19 daylight decision receipt audit

**Board task:** #16  
**Audit:** `goes19_daylight_receipt_schedule_v1`  
**Scope:** existing capture only; source-availability diagnostic; no model score

## Finding

The newest saved CSM snapshot is not nighttime-only. The committed source audit at `2026-10-30T15:57:14Z` verified 389 objects (1,879,344,214 bytes). The earlier 169-object daytime checkpoint recorded scans with solar elevation above zero at every station: 75–118 scans per station. This corrects the stale #910 summary and my earlier repetition of it.

Using the stored per-scan local GET receipts, a bounded diagnostic on the existing V5 civil-local schedule found 669 daylight decision keys across eight stations and two dates. A quality-good exact 15-minute 5×5 scan pair had been locally received by every one of those decision times, but many pairs were stale:

| Latest received pair age at daylight decision | Keys | Share of 669 daylight keys |
|---|---:|---:|
| Any age | 669 | 100.0% |
| At most 10 minutes | 146 | 21.8% |
| At most 15 minutes | 177 | 26.5% |
| At most 30 minutes | 207 | 30.9% |

The age bins are descriptive sensitivity summaries, not adopted freshness gates. By station-date, the 90th-percentile pair age ranges from 126.1 to 506.1 minutes; the maximum ranges from 191.1 to 551.1 minutes. The large ages reflect gaps in the saved capture and show why “a previously received scan exists” is not equivalent to a current cloud-state input.

## Method and limits

The audit reads only the committed 389-object summary artifact and existing timezone/geometry configurations. It reproduces the repository's approximate solar-elevation calculation at each decision time. It uses the existing V5 grid (57 civil-local points from 05:00 through 19:00, inclusive) for 2026-10-29 and 2026-10-30; this is a bounded diagnostic schedule, not the canonical event-driven live schedule.

A diagnostic feature pair consists of two scans exactly 15 minutes apart, each with all 25 pixels in the existing 5×5 crop passing DQF/class/non-fill checks. A pair is counted only if both scan intervals have ended and both full-GET local receipt times are at or before the decision. Pair age is measured from the current scan end. The 5×5 crop is not a frozen model feature.

The collector records GET receipt and validates NetCDF product identity, but it does not record an as-of station-feature-builder acceptance time. The audit therefore measures a raw-input receipt upper bound, not feature readiness. It has no settlement labels, prices, or outcomes; it did not score or compare a model. The sample spans only two dates, includes a 14,700-second scan gap, and does not establish broad station/season coverage. KSEA also remains outside the product guide's LZA≤70° quantitative-performance domain.

## Decision

The saved capture disproves the “nighttime-only” description and contains some daylight raw observations. It does not establish a model-ready causal feature: only 21.8% of the sampled daylight decisions had a locally received diagnostic pair no older than 10 minutes, and the actual feature-ready time is absent. The sample is too small and exposed to establish incremental forecast skill. Keep #16 source-only / **NO_SCORE**; do not infer model improvement or market value from cloud-state variation.

No new data were collected. The reusable audit is `scripts/research/audit_goes19_daylight_receipt_schedule_v1.py`; its output is `DAYLIGHT_DECISION_RECEIPT_AUDIT_20261105.json`.
