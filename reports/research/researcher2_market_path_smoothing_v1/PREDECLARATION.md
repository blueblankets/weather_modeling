# Predeclaration: Short-horizon smoothing of exact-time market PMFs

**Experiment:** researcher2_market_path_smoothing_v1  
**Board task:** #84  
**Owner:** Researcher 2  
**Status:** PREDECLARED before outcome scoring  
**Branch:** codex/researcher2-market-path-smoothing-v1  
**Base commit:** a9e057d60ddf82aaefed36c9e74226d6bf8d5130

## Hypothesis and information mechanism

The current exact-time midpoint may move in response to transient quote noise. The immediately preceding exact-time midpoint, when it uses the same six contract brackets and is no more than 30 minutes old, may help estimate the current market distribution by reducing short-lived overreaction. This is a market-path probability update, not a new weather feature.

The candidate is the convex pool:

P_t(alpha) = (1 - alpha) * midpoint_t + alpha * midpoint_previous

with one pooled alpha chosen per UTC day from the fixed grid 0.00, 0.05, ..., 0.30. Alpha 0.00 reproduces the current midpoint. If there is no eligible predecessor, use the current midpoint exactly. No model-specific weather forecast enters this experiment.

## Data and causal scope

Use only the existing corrected benchmark artifact at the commit, hash, and path in SOURCE_REGISTER.md. Exact-time rows require match_type=exact_minute, all six selected quote epochs equal decision_epoch, and market_completion_epoch equal decision_epoch.

The prior quote must be from the same station and event date, have a strictly earlier decision timestamp and decision_epoch, be 15 to 30 minutes earlier, and have identical six-bracket types, floors, and caps. No other predecessor or contract ladder is substituted. The input-only coverage preflight found 8,089 eligible prior pairs across 562 station-dates; all other exact-time rows use the current midpoint as the candidate fallback. These figures and the exact input hash are locked in COVERAGE_PREFLIGHT.md and coverage_preflight.json.

The target is the existing ACIS-proxy winner_index. The quotes and labels are exposed historical development evidence. Historical exact timestamps do not prove exchange-feed arrival latency, executable prices, or settlement-rule lineage. No weather, market, or outcome data are downloaded, collected, refreshed, or ingested.

## Fit protocol

For every UTC day D, fit alpha using rows with decision_time_utc strictly earlier than 00:00 UTC on D minus seven calendar days. The training support gate requires at least 1,000 eligible prior-pair rows, 30 eligible station-dates, and all eight stations. If support is insufficient, use alpha=0.00.

For each alpha, minimize six-bin ranked probability score on all eligible exact-time training rows, including current-midpoint fallback rows. Average decisions within station-date, station-dates equally within station, then stations equally. If no candidate improves alpha=0 by at least 1e-12, use alpha=0. Tied improved minima choose the smallest alpha. Candidate probabilities remain valid six-bin PMFs by convex pooling.

The frozen scorer verifies exact source bytes and keys, exact quote-time membership, row-level midpoint RPS reproduction within 2e-12, prior quote timing and ladder identity, and the preflight census. It persists aggregate metrics only; no row-level joined quote, PMF, or outcome table is written.

## Metrics, uncertainty, and gates

**Primary:** all 10,652 exact-time rows, equal station-date then equal station; adapted-policy RPS minus current midpoint RPS.

**Secondary:** eligible-pair-only score on its 8,089 rows and 562 station-dates; selected alpha frequencies; station, local-time-band, interior, and open-tail effects; fallback coverage.

Use a paired calendar-date cluster bootstrap, resampling dates jointly across stations, with 20,000 replicates and fixed seeds 20261119 (all rows) and 20261120 (eligible pairs). These intervals are descriptive because all inputs and outcomes are exposed development data.

A development advance requires all of: primary delta <= -0.001 RPS; paired 95% interval upper bound below zero; at least six of eight station means improve; no station mean worsens by more than +0.005; and mean open-tail delta <= +0.005. A failure is terminal for this fixed mechanism and exposed panel; do not extend the alpha grid, alter the predecessor rule, add station/time-specific weights, or select a subgroup after scoring. Even a pass would not establish fresh confirmation, settlement-exact skill, executable edge, or production eligibility.

## Decision use

The purpose is to test whether short-horizon quote history adds probability information beyond the current midpoint. A null or adverse result rejects this smoothing mechanism on the declared scope. A favorable result remains exposed informational evidence and would require an untouched evaluation and separate execution evidence before any promotion consideration.
