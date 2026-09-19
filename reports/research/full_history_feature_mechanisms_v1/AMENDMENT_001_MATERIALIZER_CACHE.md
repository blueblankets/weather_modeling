# Amendment 001 — rolling parsed-month cache

Status: **FROZEN BEFORE ANY A/B/C CANDIDATE MODEL FIT OR SCORE**.

The first clean outcome-free sidecar materialization under commit `578905e`
was stopped manually after review showed that each event month reparsed the
same adjacent forecast-cycle shards. No sidecar terminal manifest existed and
no candidate scorer or candidate model had been run.

This amendment changes performance only. For each station the materializer now
retains parsed previous/current/next forecast-cycle month shards in a rolling
cache and the current observation event-month parse in a one-month cache. Each
shard is still checked against the same frozen cache-manifest SHA before use.
The selected cycles, source rows, fixed-LST window, assumed availability,
staleness limits, observation QC, feature formulas, missingness policy, physical
key universe, output schema, and deterministic output encoding are unchanged.

The materializer implementation SHA in the scoring config is updated to bind
this exact performance-only implementation before sidecars are materialized.
