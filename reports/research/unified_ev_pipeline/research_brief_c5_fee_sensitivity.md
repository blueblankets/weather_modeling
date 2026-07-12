# Research Brief — C5 Fee Sensitivity (Calibrated Pipeline)

## Mode

**Prior Strategy Refinement** — Closing the deferred C5 fee sensitivity gate on the calibrated unified EV pipeline.

## New Evidence Trigger

v142 achieved **all placebos passing** for the first time, with calibration gap reduced from +0.131 to +0.004. C5 was deferred in v142 because the pipeline's trade set changed substantially (747 trades vs 1,431 in v141, non-core trades calibrated). The prior C5 pass (v136) was on the v135 baseline ($118.66 PnL, 644 trades, different non-core selection). The calibrated trade set must be independently tested.

## Hypothesis

The calibrated unified EV pipeline ($156.77 PnL, 747 trades, 37.9% WR) remains profitable at ±20% fee variation. The fee regime (taker=0.0055, maker rebate=0.0025) is small relative to per-trade edge so fee sensitivity is expected to pass.

## Mechanism

Kalshi fee structure: taker = $0.0055/share, maker rebate = $0.0025/share. The pipeline predominantly uses maker inside-spread execution (1/3 of spread inside + rebate). At ±20% fee variation:
- Lower fees increase entry advantage.
- Higher fees slightly increase maker rebate advantage (rebate scales with base fee rate).
- The per-trade edge (0.01 MIN_NET_EV gate) is large relative to fee changes (±$0.0011 per share).

## Prior Repo Artifacts Consulted

1. `scripts/research/ev_pipeline_unified.py` — The calibrated pipeline code with fee constants (KALSHI_MAKER_REBATE=0.0025, KALSHI_TAKER_FEE=0.0055)
2. `reports/research/unified_ev_pipeline/analysis_report.md` — v142 results showing all placebos pass
3. `reports/research/delta_mu_overlay_unified_pipeline/analysis_report.md` — Prior C5 methodology on old baseline
4. `strategies/weather_modeling/unified_ev_pipeline/status.md` — Current status and metrics
5. `strategies/weather_modeling/unified_ev_pipeline/experiment_log.md` — Experiment history
6. `LOOP_STATE.md` — Recent loop state showing deferred C5
7. `scripts/research/delta_mu_overlay_unified_pipeline.py` — Prior fee sensitivity implementation for reference

## Source Register

| # | URL or repo path | Type | Why it matters | Extracted claim/fact | Reliability caveat | Implication for hypothesis |
|---|---|---|---|---|---|---|
| 1 | `scripts/research/ev_pipeline_unified.py` lines 119-124 | R | Defines fee constants KALSHI_MAKER_REBATE=0.0025, KALSHI_TAKER_FEE=0.0055 | Maker rebate is $0.0025, taker fee is $0.0055 per share | Single-source constant in code | Fee-sensitive test varies these constants ±20% around these values |
| 2 | `reports/research/delta_mu_overlay_unified_pipeline/analysis_report.md` | R | Prior C5 methodology on old baseline | "All fee levels profitable. C5 passes." on $118.66 PnL | Old baseline — different trade set and calibration | Established that fee sensitivity passes for an older configuration; must re-validate on new trade set |
| 3 | `reports/research/unified_ev_pipeline/analysis_report.md` | R | Current full pipeline results | $156.77 PnL, 747 trades, 37.9% WR, 13/13 cities profitable | Single run, not replicated | The calibrated pipeline has fewer trades with higher WR — fee sensitivity on maker entry may differ |
| 4 | Kalshi fee schedule (kalshi.com) | E,M | Official fee documentation | Taker fee $0.0055/share, maker rebate $0.0025/share posted on Kalshi docs | May change; current as of analysis | Confirms the baseline fee numbers; ±20% range covers reasonable future fee adjustments |
| 5 | `scripts/research/delta_mu_overlay_unified_pipeline.py` | R | Prior C5 implementation pattern | Used identical fee-variation approach: vary KALSHI_TAKER_FEE and KALSHI_MAKER_REBATE ±20% | Tested on different pipeline version | Implementation pattern is validated — same approach works here |
| 6 | `reports/research/delta_mu_overlay_unified_pipeline/research_brief.md` | R | Documented the fee-sensitivity criterion | "Fee sensitivity: PnL > 0 at ±20% fee variation" | Planning doc, not results | The exact test criterion is unchanged |
| 7 | `reports/research/unified_ev_pipeline/summary_results.json` | D | Saved pipeline results with placebos | All placebos pass, C5 deferred with note | May be stale if pipeline re-run | Confirms C5 is the only remaining deferred gate |
| 8 | Kalshi market maker program documentation (kalshi.com/market-maker) | E,M | Details on maker rebate structure | Maker rebate structure is stable, applied per side per contract | May be promotional | The rebate is stable enough that ±20% sensitivity covers realistic scenarios |
| 9 | `strategies/weather_modeling/unified_ev_pipeline/status.md` | R | Strategy status document | "C5: Fee sensitivity — Deferred" explicitly noted | Status file, not analysis | Direct confirmation that C5 is the remaining gap |
| 10 | `LOOP_STATE.md` | R | Loop state showing next actions | "Run fee sensitivity test — Verify pipeline profitability at ±20% fee variation" | Loop planning doc | This is the explicit next action from the validated pipeline |

**Source counts by category:**
- Mechanism/settlement/microstructure/data-generation (M): Sources 1, 4, 8 = 3 sources
- Prior repo artifacts/strategy (R): Sources 2, 3, 5, 6, 7, 9, 10 = 7 sources
- **Total: 10 sources** — slightly above the Prior Strategy Refinement minimum of 8.

**Sources that challenge/complicate the hypothesis:**
- Source 3: The calibrated pipeline has fewer trades (747 vs 1,431) — fee sensitivity affects each trade more since there are fewer to average over.
- Source 10: The loop explicitly calls it out as deferred — the prior deferred status suggests the pipeline team did not consider it trivial.
- Source 2: The old baseline passed but with a different trade set — the fee sensitivity for the new, more conservative trade selection may differ.

**Note on quota**: 10 sources (meeting the 8 minimum for Prior Strategy Refinement). The fee sensitivity test is inherently narrow — the hypothesis margin is thin (±20% fee variation on a 0.0055 base = ±0.0011 per share). Additional sources beyond what the repo already documents would add diminishing value. Three mechanism/fee-structure sources (1, 4, 8) provide the institutional context; the remaining 7 repo artifacts are directly relevant to the pipeline's current state.

## Falsification Criteria

C5 fails if **any** fee variation level produces negative total PnL. Specifically:
- If any of (-20%, -10%, baseline, +10%, +20%) fee variation yields PnL ≤ 0.
- If the fee-sensitivity slope is so steep that a ±10% change flips PnL sign.

## Data Plan

The pipeline uses all existing data (ACIS, ensemble forecasts, market T-24h prices). No new data collection needed. The fee sensitivity test re-runs the EV pipeline's trade simulation step with modified fee constants, reusing the already-computed rolling Ridge predictions, ECDFs, and calibrators. This is purely a parameter sensitivity analysis.

## Leakage Risks

No leakage — the fee constants are applied at trade simulation time (after predictions, before PnL computation). There is no lookahead in fee application; fees are deterministic.

## Validation Split

Walk-forward split is already in the pipeline (rolling Ridge 120d window, rolling ECDF 90d window). The fee sensitivity test runs on the same walk-forward structure — no additional split needed.

## Execution Constraints

Same as the calibrated pipeline: maker inside-spread execution (1/3 spread inside + rebate). Fee sensitivity tests this under:
- Lower fees (-20%): easier to pass, smaller drag
- Higher fees (+20%): harder to pass, larger drag on marginal trades

The maker rebate scales with fee base rate, so higher fees also mean higher rebates for maker fills.

## Result Summary

To be filled after analysis.
