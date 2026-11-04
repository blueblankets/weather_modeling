# Key-Only Coverage Preflight

**Status:** PASS — no outcome-based scoring performed.  
**Preflight commit:** `84da8c4a05510557741fa9b07feb9a79af6a8393`  
**Date:** 2026-11-04

The preflight verified the committed source bytes and joined only station, event date, decision time, and exact quote/completion timestamps. It did not load winner labels, weather probabilities, market probabilities, or score fields.

| Input / scope | Result |
|---|---:|
| R7 #53 candidate rows / unique keys | 42,657 / 42,657 |
| Corrected benchmark parent rows | 31,412 |
| Exact-time benchmark decisions | 10,652 |
| Exact-time station-dates / stations | 755 / 8 |
| Exact-time date range | 2026-01-31 to 2026-06-29 |
| Exact #53 matches | 9,890 |
| Matched station-dates / event dates | 727 / 138 |
| Midpoint-only fallbacks | 762, all KLAX |

Candidate identity: commit `ac17457c97db5069acb16c74c2d8aba00fff6a4a`, 7,453,726 bytes, SHA-256 `41dc2784d466a56ed46a03e4b52a604c6ebca05dcde7d69ff96f83de7e2a5264`.

Benchmark identity: commit `79768185f2a97ed9381e2f9e6b3c033eff791c9a`, 16,518,194 bytes, SHA-256 `0f6cf97fc4f069cf2d598253f0abe1a6fab0c1ae8e67950d9a828e8de1331f77`.

No new data were collected, downloaded, refreshed, or backfilled. The model score remains pending and is permitted only once under the frozen protocol.
