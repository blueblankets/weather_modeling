# Analysis Report: Volume Tiebreaker Overlay on Unified EV Pipeline

**Date**: 2026-07-12 01:01 UTC
**Mode**: New Direction — v137
**Script**: `scripts/research/volume_tiebreaker_overlay.py`

## Executive Summary

**HYPOTHESIS NOT CONFIRMED** — 2/5 falsification criteria pass. Volume tiebreaker overlay **destroys PnL** on the unified EV pipeline.

| Strategy | PnL | Δ vs Baseline |
|----------|:---:|:-------------:|
| EV Baseline (unified pipeline) | $118.66 | — |
| buy_highest_vol (standalone) | $96.99 | — |
| A: Simple add (always) | $110.18 | -$8.48 |
| **B: Disagreement add (best)** | **$93.66** | **-$25.00** |
| C: 2nd-highest disagreement | $112.55 | +$7.26 |

### Key Findings

1. **Overlap rate 26.8%** (112/418) — signals are MORE orthogonal than the prior fusion study found (52.5% on the older pipeline). This is positive.
2. **Disagreement-add PnL is NEGATIVE (-$25.00)** — reversing the prior fusion study's key finding. When the EV pipeline does NOT select the volume signal's bracket, that bracket loses money on average (-$0.08/trade).
3. **Only 2/6 cities have positive contribution** — KSFO (+$2.00) and KHOU (+$1.53). The remaining 4 cities are negative.
4. **Volume-only events** (EV had NO trades) contribute +$105.47 from 1,749 events. But these are events where the EV pipeline chose not to trade — possibly because they had too few brackets, bad data, or poor prediction confidence.
5. **Placebo test strongly PASSES** (p=0.9962) — the negative PnL is significantly worse than random, confirming the volume-on-disagreement signal is genuinely harmful.
6. **Second-highest volume** is the best near-positive result (+$7.26, 39.3% less negative than simple add), suggesting there may be a volume-rank-based refinement worth future exploration.

### Results by City

| City | Events | EV PnL | +Vol PnL | Combined | Overlap | VolOnly PnL |
|------|:------:|:-----:|:--------:|:--------:|:-------:|:-----------:|
| KSFO San Francisco | 74 | $11.35 | **+$2.00** | $13.34 | 16.2% | $4.57 |
| KHOU Houston | 40 | $8.79 | **+$1.53** | $10.32 | 35.0% | $6.60 |
| KLAX Los Angeles | 70 | $16.94 | -$3.36 | $13.59 | 21.4% | -$9.46 |
| KMIA Miami | 73 | $14.95 | -$7.16 | $7.79 | 34.2% | $4.93 |
| KSEA Seattle | 93 | $29.58 | -$7.82 | $21.77 | 30.1% | $4.48 |
| KPHX Phoenix | 68 | $23.67 | -$10.19 | $13.48 | 26.5% | -$2.47 |

### Agreement vs Disagreement Analysis

| Scenario | Events | Volume Avg PnL | Total Vol PnL |
|----------|:------:|:--------------:|:-------------:|
| **AGREE** (same bracket) | 112 | **+$0.1475** | **+$16.52** |
| **DISAGREE** (diff bracket) | 306 | **-$0.0817** | **-$25.00** |

**CRITICAL REVERSAL**: The prior fusion study found disagreement PnL was POSITIVE (+$0.12/trade). On the unified pipeline, it's NEGATIVE (-$0.08/trade). This means the unified pipeline's ECDF + city subset + rolling Ridge is **smarter** about which brackets to avoid — when it skips the volume bracket, it's for good reason.

### Strategy C: Second-Highest Volume (Near-Positive)

The second-highest volume disagreement strategy adds only +$7.26 (near-zero). Overlap with the pipeline is even lower, but PnL is only marginally positive — not enough to justify deployment.

### Volume-Only Events: +$105.47

Volume-only events (EV pipeline had no trades at all) contribute a significant +$105.47. These are events where the EV pipeline had insufficient prediction confidence, insufficient bracket data, or applied no-trade rules. The volume signal fills a genuine gap here — but since the EV pipeline explicitly chose not to trade these events, this is not an "overlay" but a standalone fallback strategy.

## Root Cause Analysis

**Why does the volume tiebreaker fail on the unified pipeline?**

### 1. Pipeline quality supersedes volume signal
The unified pipeline (rolling Ridge 120d + ECDF + city subsets) selects brackets with higher precision than the older rolling Ridge standalone. When the pipeline does NOT select the highest-volume bracket, it's because that bracket has lower expected value — and the data confirms this: those skipped volume brackets lose money (-$0.08/trade).

### 2. Prior fusion finding does not replicate
The prior fusion study found "volume signal is BETTER when it disagrees with EV (p=0.0000)" with +$0.12/trade on disagreement. This finding is **reversed** on the unified pipeline. The difference:
- Prior: rolling Ridge standalone (v119, Gaussian CDF, $103.87 baseline)
- Current: unified pipeline (ECDF + city subsets + inside-spread, $118.66 baseline)
- The ECDF improvement (+$59.64 over Gaussian CDF, v119) likely captured the same bracket-selection improvement that volume was adding.

### 3. Volume-on-agreement IS profitable (+$0.15/trade)
When the EV pipeline and volume agree, the volume bracket is actually more profitable (+$0.15/trade) than the standalone volume average (+$0.04/trade). But since the EV pipeline already trades these brackets, there's no additive benefit — adding the volume bracket would mean duplicating at a worse entry price.

### 4. The real gap is volume-only events
The 1,749 volume-only events (+$105.47 total) where the EV pipeline had no trades are the genuine additive opportunity. But these are not an "overlay" — they're a fallback strategy. The EV pipeline explicitly chose not to trade these events (likely due to insufficient confidence, missing data, or trade filtering). Adding volume trades here is a standalone strategy, not a tiebreaker.

## Falsification Summary

| # | Criterion | Result | Detail |
|---|-----------|:------:|--------|
| F1 | Combined PnL > EV baseline | **FAIL** | $93.66 < $118.66 (-$25.00) |
| F2 | Overlap < 60% | **PASS** | 26.8% well below threshold |
| F3 | >=5/13 cities positive | **FAIL** | Only 2/6 (only 6 cities had merged data) |
| F4 | Placebo p > 0.50 | **PASS** | p=0.9962 |
| F5 | Disagree PnL > 0 | **FAIL** | -$25.00 negative |

**OVERALL: 2/5 criteria pass. HYPOTHESIS NOT CONFIRMED.**

## Comparison to Prior Overlay Attempt (Delta_mu, v136)

| Dimension | Delta_mu Overlay (v136) | Volume Tiebreaker (v137) |
|-----------|:----------------------:|:------------------------:|
| Baseline | $118.66 | $118.66 |
| Best combined | $91.72 (Kelly) | $93.66 (Disagreement) |
| Delta | -$26.94 | -$25.00 |
| Overlap/alignment rate | 48.3% alignment | 26.8% overlap |
| Positive cities | 0/13 | 2/6 |
| Placebo pass? | N/A | Yes (p=0.996) |
| Standalone signal strength | +$99 (v111) | +$96.99 (core 13) |

Both overlays fail in similar magnitude (-$25 to -$27 delta). The volume signal is more orthogonal (26.8% vs 48.3% alignment) but its disagreement PnL is negative, making orthogonality a liability.

## Recommendations

### Do NOT deploy volume tiebreaker overlay on unified pipeline
The volume tiebreaker destroys PnL (-$25.00) on the unified pipeline. This is now the **second consecutive overlay failure** (delta_mu v136: -$26.94, volume v137: -$25.00).

### Do NOT pursue volume tiebreakers further for this pipeline
Two independent overlay candidates tested. Both fail. The unified pipeline appears to capture the majority of available signal through its combined ECDF + city subset + rolling Ridge structure.

### Possible follow-up: Volume-only fallback strategy
The volume-only events (1,749 events, +$105.47) represent a potential standalone strategy for events where the EV pipeline chooses not to trade. This is a separate research question — not an overlay, but a fallback. It should be tested independently:
- Volume-only as a buy_highest_vol strategy on events with insufficient EV prediction confidence
- Per-city analysis: which cities' EV pipeline has the most coverage gaps?

### Pipeline recommendation
The unified pipeline ($118.66, 644 trades, 13/13 profitable) remains the best single strategy. No additive overlay has been found across two independent tests. The research focus should shift to:
1. **Operational deployment** (paper trading, cron jobs)
2. **New data sources** (non-core ACIS ground truth)
3. **Market making on LOWT** (awaiting auth)
4. **New direction outside bracket-selection overlays** (settlement microstructure, cross-market signals)

## Files Created

| File | Description |
|------|-------------|
| `reports/research/volume_tiebreaker_overlay/research_brief.md` | Research brief (20 sources + 4 challenging) |
| `reports/research/volume_tiebreaker_overlay/source_register.md` | Source register |
| `reports/research/volume_tiebreaker_overlay/analysis_report.md` | This report |
| `reports/research/volume_tiebreaker_overlay/overlay_analysis.csv` | 418 events with overlap and combined PnL |
| `reports/research/volume_tiebreaker_overlay/per_city_results.csv` | Per-city results |
| `reports/research/volume_tiebreaker_overlay/summary_results.json` | JSON summary |
| `scripts/research/volume_tiebreaker_overlay.py` | Analysis script |
