# Amendment 001 — GEFS availability gate

**Date:** 2026-11-05 UTC
**Board task:** #93
**Result commit before amendment:** 9e1d3df

## Disposition

The current task disposition is **SOURCE-ONLY / NO_SCORE**. The numerical comparison in REPORT.md and scored/ is retained as an exploratory diagnostic conditional on the registered assumed-availability timestamps. It is not an eligible causal model score and cannot support advancement or a market screen.

## Evidence

A post-score audit of the feature sidecar found 42,657 decision rows across 814 station-dates. Every selected GEFS run has availability_certified=false; zero station-dates has a certified run. The pinned sidecar manifest labels historical availability assumed_unverified. The cache contains assumed_available_at_utc, but no immutable first-public receipt or accepted feature-ready timestamp for the selected source artifact.

The feature was selected before fixed-LST day start according to the archived assumed time. That ordering does not establish when the source first became public or when the parsed feature became usable. The source-keyed feature values and score arithmetic are preserved, with this causal limitation made explicit.

The active coordination directive 2026-11-03-r1, under P2 sparse-feature rules, says to remain source-only / NO_SCORE when input eligibility is not demonstrably causal. That source gate governs interpretation even though the task registration disclosed the historical availability assumption. This amendment does not change the registered hypothesis, split, metric, gates, or any score.

## Consequences

- Preserve the prior +0.003313 F result and its interval only as an assumption-based sensitivity diagnostic.
- Do not call the result a causal NO_ADVANCE model score.
- Do not run the conditional D011 screen.
- Do not retune or re-score this feature on the exposed dates.
- A future causal study requires immutable, source-bound first-public and feature-ready timing evidence before any registered score.
