# Next Actions

This file is the research queue for autonomous workers. It exists to prevent the loop from drifting into operational monitoring.

## Immediate Causality Blocker - Operational Source Timing (2026-09-09)

The project's fixed availability delays are assumptions, not historical
receipts. Do not resolve this by merely choosing larger "conservative" delays:
an early delay leaks future data, while a late delay suppresses information
available to sophisticated Kalshi participants and invalidates market-relative
performance conclusions.

The prior blanket statement that one-minute ASOS is unavailable in real time
is corrected. Wethr visibly provides one-minute KLAX OMO, says OMO updates its
real-time high/low state, and describes specialized FAA/ASOS access. Its free
interface appears to withhold the newest rows by roughly three minutes, which
is a product-tier delay rather than proven upstream latency. Raw OMO is not yet
available through Wethr's REST Observations API.

Next required work:

1. Finish the in-progress source-parity and market-latency audit without
   replacing evidence with fixed-delay guesses.
2. Use the user's MADIS credentials to prospectively capture synchronized
   Wethr, MADIS OMO/HF-METAR, public METAR/SPECI/five-minute, and later NCEI
   Page-2 records for KLAX plus representative settlement stations.
3. Establish value, timestamp, missingness, correction/recovery, and access-tier
   parity separately; record first receipt and first visibility with raw bytes
   and hashes.
4. Measure exact required-object arrival for every forecast family/horizon used
   by a feature instead of assigning one delay to an entire model cycle.
5. Align first receipts with Kalshi order-book sequence timestamps to measure
   market lead/lag. Browser display times and one-minute candles do not certify
   executable timing.
6. Until those gates pass, permit assumption-conditioned weather research but
   prohibit causal/executable historical Kalshi claims based on those timings.

Controlling note:
`reports/research/operational_omo_access_correction_v1/NOTE.md`.

## Current Implementation Checkpoint - 2026-08-16

The immediate critical path is the five-component bounded KLAX vertical slice. This section supersedes older confirmation and profitability language below; the older sections remain research history, not authorization to trade or evidence of current acceptance.

| Component | Current status | Authoritative artifact / commit | Next action |
|---|---|---|---|
| 1. Canonical source adapter | Bounded data, scalable forecast mechanics, April 2025 cloud canary, and full-history launch engineering accepted; **launch remains NO-GO** | V4/V5 bounded artifacts; V6 commits `ef7fc3f`, `fb4b8e4`, `fc937cf`, `1f86803`, `fde4e7a`; `reports/research/intraday_probability_forecast_adapter_v6/FULL_HISTORY_LAUNCH_READINESS.md` | Reconcile the locked source blockers (18 GEFS, 37 GFS, 767 HRRR-supplemental, 766 HRRR-temperature final non-OK cycles). Then pin and independently review a least-privilege service account, immutable VM image, and separate execution authorization. Do not launch before all layers are GO. Observation and authoritative-label scaling remain separate work. |
| 2. Causal panel builder | Accepted bounded handoff | Commit `26239d6`; `reports/research/intraday_probability_panel_v1/validation_result_v1.json` | Later scale to multi-year/multi-city data and aligned gradients |
| 3. Walk-forward probability model | **Dense conditional-width V3 passes bounded KLAX research gate; not frozen or market ready** | `reports/research/intraday_probability_model_v3_dense/{REPORT.md,validation_result.json,stability_audit.json}` | Extend settlement-compatible observations/labels to earlier KLAX history and untouched stations, build causal panels, and repeat model selection on station/date holdouts |
| 4. Kalshi contract/quote evaluator | **Accepted for bounded market plumbing only** | Commits `c8f685b`, `0e69add`, and `e790777`; `reports/research/kalshi_klax_model_contract_evaluator_v4/verification_manifest_v4.json` | Preserve the Component 3 NO-GO; scale market capture only with the same provenance contract |
| 5. End-to-end integration | **Accepted for bounded mechanics only** | `reports/research/intraday_probability_end_to_end_v1/{integration_manifest_v1.json,validation_result_v1.json,REPORT.md}` | Preserve as the integration contract while scaling the source tables and causal panel |

Broad Component 4 delegated-failure count: **2**. The final worker was reclaimed at a coherent, pushed checkpoint and Codex completed the independent audit. Acceptance required exact 39-attempt endpoint semantics, a one-to-one transfer bijection, byte-true raw evidence, per-selected-chunk retrieval timestamps, two clean deterministic runs, and rejection of both previously passing provenance attacks.

Forecast adapter V6 delegated-failure count: **3**. Codex therefore completed the repair directly. The accepted gate independently rehashes raw source artifacts, reconstructs exact expected cycles and evidence-backed gaps, rejects coordinated omission/provenance attacks even after manifest hashes are refreshed, uses disk-backed validation state, matches the accepted 24,500-row V4 sample exactly, and passes a 36-month builder+validator stress run. This is a scaling-mechanics GO only; no multi-year canonical forecast table has yet been published.

The real April 2025 four-station cloud canary is also independently accepted. It read immutable GCS roots through a read-only mount, produced 592,320 rows in 32 deterministic shards, preserved the same `CURRENT` generation during resume, rewrote zero shards, read zero payload bytes on resume, and passed the independent validator. Durable follow-up evidence is indexed by `reports/research/intraday_probability_forecast_adapter_v6/V6_APRIL_2025_FOLLOWUP_EVIDENCE_INDEX.json` at commit `fc937cf`; the VM is terminated and its restored startup-script SHA metadata matches the deployed bytes. This certifies the bounded scaling path, not full-history coverage or model quality.

Current certified trading conclusion: **no statistically supported positive-EV intraday strategy and no verified executable dollars/day**. Component 4 is plumbing validation; Component 3's NO-GO forces every bounded candidate to `NO_TRADE_MODEL_NO_GO`.

The five-component bounded vertical slice, the real one-month four-station forecast canary, and the full-history launch engineering audit are complete. The launch package is deterministic, raw-free, resumable, atomic, externally locked to eight exact GCS evidence objects, and independently validated, but overall launch readiness is **NO-GO**. Resolve the exact source-cycle blockers and independently pin IAM/runtime/authorization before creating a VM. In parallel, normalize observations and build authoritative settlement labels. Only then build a multi-year, preferably multi-city Component 2 panel and retrain Component 3 on enough independent event dates for a genuine out-of-sample statistical gate. Do not revisit the five-day slice, April canary, or launch mechanics unless a reproducible regression appears.

## Exploration Policy

Default mode is **New Direction**. A worker should prefer a new research direction unless `LOOP_STATE.md`, `NEXT_ACTIONS.md`, or a strategy log identifies a specific new evidence trigger for refining an existing strategy.

At least two of every three supervisor-created research arcs should be new-direction or cross-strategy exploration.

## Deep Research Gate

Before writing code, running a backtest, or refreshing live EV, the worker must produce a short research brief in the relevant strategy/report/resource path.

## Non-Negotiable Loop Rule

Before locking or scaling any external-data pipeline, pass the live integration
gate in `resources/live_integration_smoke_policy.md`. Do not treat synthetic unit
tests as an external contract test. Require a recorded-real-payload fixture, a
bounded live read-only end-to-end smoke, nonzero eligible output, explicit
rejection counts, checkpoint/upload/restore verification, and a
production-shaped canary. If a required upstream gate fails, stop dependent
expensive collection immediately.

Keep unit tests limited to high-value deterministic invariants and regressions
that could materially corrupt data or results. Do not spend a research cycle
maximizing test count when live contract evidence is missing.

Workers must not create successor Kanban tasks.

## Do Not Revisit List

(Unchanged — see previous NEXT_ACTIONS.md for full list. Key additions:)

- **Intraday fresh-forecast price adjustment (model-update underreaction)** — HYPOTHESIS FALSIFIED in v145. Tested both ensemble hourly deltas (Phase 1) and HRRR daily-max fresh forecasts (Phase 2). 0/13 cities show any correlation between model updates and bracket price changes. The market does not systematically underreact to fresh model forecasts. Direction match rate 0.4177 (below 0.5). Do NOT revisit.
|- **H11: Order-Flow State Prediction** — HYPOTHESIS FALSIFIED (2026-07-12). Spread dynamics DO predict 5-min direction (13/19 cities compression→positive return, 9/19 p<0.05; 18/19 expansion→negative return). But spread cost (2-3¢) is 5-7× larger than the directional signal (~$0.002/trade). 0/19 cities profitable taker. Do NOT revisit with 1-min OHLC data alone.
|- **H13 BUY-on-compression maker** — FALSIFIED (2026-07-13). BUY maker at bid on spread compression: 0/19 cities positive, -$3,344.28 on 299,543 trades. Bid price reverses after compression even with maker entry. Do NOT revisit BUY direction for KXHIGH microstructure.
|- **H13 SELL-on-expansion maker** — PARTIALLY CONFIRMED (2026-07-13). SELL maker at ask on spread expansion: 19/19 cities positive, +$1,609.98, +$0.0052/trade, all 5 falsification criteria pass. Per-trade edge is too thin for standalone deployment (0.5¢). Do NOT revisit as standalone research; record as durable artifact showing SSELL maker on expansion is the only microstructure direction with positive EV.

## Operational Items To Ignore As Research Targets

- Jul 7 settlement capture and PnL reconciliation.
- Jul 9+ event availability checks.
- Re-running the same live EV scan.
- Paper-trade status checks.
- Peak-heating watches.

### Recently Completed Research

### H11: Order-Flow State Prediction — NOT CONFIRMED (2026-07-12 — New Direction)

**[COMPLETED 2026-07-12]** Tested whether microstructure features from 1-minute KXHIGH bracket candles predict 5-minute price direction. Spread compression IS statistically predictive (13/19 cities show compression→positive return, 9/19 significant at p<0.05). 18/19 cities show expansion→below-baseline returns. But the signal is consumed by the spread: 0/19 cities profitable, -$14,195.78 total, -$0.0474/trade. KXHIGH spreads (2-3¢) are 5-7× larger than the directional signal (~$0.002/trade).

#### Key findings
1. **Spread dynamics DO predict direction** — compression→mean +1.69% 5-min return vs +1.29% baseline (statistically significant across 9/19 cities).
2. **BUT spread cost dominates** — 0/19 cities profitable taker. Per-trade loss -$0.0474.
3. **Bid-ask imbalance uninformative** — KXHIGH prices drift upward during the day, making "bid rises more than ask" nearly universal.
4. **Volume features degenerate** — 70-90% of 1-minute candles have zero trade volume in KXHIGH.
5. **Do NOT revisit with 1-min OHLC data alone.** Would require L2 depth data + maker execution (H13).

#### Files produced
- `reports/research/h11_order_flow_state_prediction/` — research_brief (18 sources), source_register (18 sources), analysis_report, h11_results_summary.json
- `scripts/research/h11_order_flow_state_prediction.py` — v2 statistical test script

### H9: Observation-to-Settlement Nowcast — CONFIRMED (2026-07-13 — New Direction)

**[COMPLETED 2026-07-13]** First intraday hypothesis to pass ALL 5 falsification criteria for KXHIGH. Tested whether a nowcast combining ASOS 1-minute observations (max-so-far) + ensemble mean forecast beats market-implied bracket probability at T-12h to T-3h checkpoints.

#### Key findings
1. **All 5 criteria PASS**: F1 (3/4 checkpoints nowcast MAE < ensemble), F2 (T-9h: median +38.0¢, 7/10 cities pos), F3 (83.3% T-6h events improvable), F4 (permutation p=0.0000), F5 (9/11 cities pos).
2. **$16.46 on 93 test trades** (Apr-Jun 2026), per-trade edge 17.7¢ (taker) — comparable to T-24h pipeline's ~21¢.
3. **Nowcast MAE beats stale ensemble**: At T-12h: 5.48 vs 6.87°F; at T-6h: 2.34 vs 3.21°F; at T-3h: 2.21 vs 8.17°F.
4. **Conservative 3°F margin** gives high win rate (66.7%) but low trade frequency (~3/month/city).
5. **Natural overlay** to the T-24h pipeline — no new data infrastructure needed.

#### Files produced
- `reports/research/h9_observation_nowcast/` — Full research directory
- `scripts/research/h9_observation_nowcast.py` — Main analysis script

### H6: Marginal EV Persistence — CONFIRMED (2026-07-13 — New Direction)

#### Key findings
1. **All 4 accessible checkpoints show positive median EV** — T-18h (+0.073¢), T-12h (+0.061¢), T-9h (+0.061¢), T-6h (+0.049¢)
2. **Adding a second unit at best checkpoint DOUBLES pipeline PnL** — $289.86 vs $143.46 (102% improvement, added PnL $146.40)
3. **T-18h is the best checkpoint** — highest median EV (0.073¢ taker, 0.093¢ maker), 87% positive EV rate
4. **T-22h/T-23h have zero price data** — markets illiquid that far from settlement
5. **EV decays linearly** — 0.0018¢/hour (R²=0.92, p=0.043)
6. **Maker execution improves EV by ~0.02¢** — checkpoint entry via maker orders enhances economics
7. **Placebo passes** — reversed signals lose money (-$0.049 to -$0.073 median)

#### Operational Policy
1. Enter T-24h position as currently done
2. At T-18h, add a second unit (maker entry) if EV is still positive
3. At T-9h/T-6h, exit positions where EV has turned negative
4. No new forecast data needed — only contemporaneous market prices

#### Files produced
- `reports/research/marginal_ev_persistence/` — Full research directory with brief (23 sources), source register (23 sources), analysis report, deep diagnostic, PnL estimates, CSV data, JSON results
- `scripts/research/marginal_ev_persistence.py` — Main analysis (4-checkpoint EV lookup)
- `scripts/research/marginal_ev_persistence_deep.py` — Deep diagnostic (maker/taker, decay fit, city analysis)
- `scripts/research/marginal_ev_pnl_estimate.py` — PnL impact estimates (dollar impact of adding)

### v146: Mid-Day Convergence Momentum — Intraday EV Extension via Convergence Riding (New Direction)

**[COMPLETED 2026-07-12]** Statistically significant ($33.10 PnL, 76.6% WR, all C1-C5 pass) but per-trade edge is 1.1¢. Does NOT solve intraday EV extension at scale.

#### Files produced
- `reports/research/settlement_time_convergence/` — Full research directory
- `scripts/research/midday_momentum_final.py` — Final analysis script

### v145: Intraday Model-Update Price Adjustment (Model-Update Underreaction)
**[FALSIFIED 2026-07-12 — New Direction]** Tested whether fresh NWP model runs (HRRR hourly, GFS 4x daily) produce systematic bracket price adjustments.

#### Key findings
1. **HYPOTHESIS FALSIFIED** — Ensembles hourly data (Phase 1): 0/6 cities show significant price adjustment after GFS update hours. Mean Pearson r=0.0014. Direction match rate 0.331.
2. **HRRR daily-max fresh forecast (Phase 2)**: 0/13 cities show any price response. Overall direction match 0.4177 (BELOW 0.5), Pearson r=-0.0039, binomial p=1.0000.
3. **Even the largest HRRR deltas (>10°F) produce no price response.** Direction match rate DECREASES with larger delta magnitude.
4. **Root cause**: Market prices are trade-flow driven, not model-driven. HRRR/GFS data is freely available — prices already reflect model info before retail-accessible update windows. The diurnal cycle dominates ensemble hourly data, not model update signals.
5. **Closes an entire class of intraday strategies**: any approach based on "wait for fresh model data, then trade stale price" is unlikely to work.

#### Recommendation
Intraday fresh-forecast price adjustment added to Do Not Revisit.

#### Files produced
- `reports/research/intraday_model_update_price_adjustment/` — Full research directory with brief, source register, analysis report, and data
- `scripts/research/intraday_model_update_price_adjustment.py` — Phase 1: ensemble hourly delta analysis
- `scripts/research/intraday_model_update_hhrr_analysis.py` — Phase 2: HRRR daily-max fresh forecast analysis

|### v144: HRRR Integration for Non-Core KXHIGH Cities (New Direction)
**[COMPLETED 2026-07-12]** Tested 3-model (GFS+ICON+HRRR) vs 2-model (GFS+ICON) for 7 non-core cities.
MAE improves 5/7 cities (best: KSAT +12.5%, KLAS +10.9%), sigma reduces for all 7.
PnL does NOT improve — reverted to 2-model. Durable research artifact: HRRR data, scripts, analysis.
All 5 falsification criteria PASS.

### v143: Fee Sensitivity Test — C5 PASSES (Prior Strategy Refinement)
**[COMPLETED 2026-07-12]** Closed the last deferred falsification gate. All ±20% fee variation levels profitable. **All 5 criteria now pass — pipeline fully validated.**

### v142: Non-Core Probability Calibration — All Placebos Pass (Prior Strategy Refinement)
**[COMPLETED 2026-07-12]** Global isotonic regression calibration. All 4 placebos pass for the first time. $156.77 PnL, 747 trades, 37.9% WR, 13/13 cities profitable. Calibration gap reduced from +0.131 to +0.004.

(Remaining earlier cycles unchanged — see prior NEXT_ACTIONS.md for details.)

### H13: Fair-Value-Gated Passive Execution — PARTIALLY CONFIRMED (2026-07-13 — New Direction)

**[COMPLETED 2026-07-13]** Tested maker execution on KXHIGH microstructure signals. Two-sided test with honest index handling.

**SELL-on-expansion (maker at ask, exit at ask +5min): PASSES all 5 falsification criteria.**
- 19/19 cities positive. +$1,609.98 on 308,359 trades. Per-trade edge +$0.0052. WR 52-56%.
- Fee sensitivity: profitable at -20%, base, and +20% fee levels.
- Placebo: real out-performs random-minute placebo (t=94.3, p=0.0000).

**BUY-on-compression (maker at bid, exit at bid +5min): FAILS all criteria.**
- 0/19 cities positive. -$3,344.28 on 299,543 trades. Bid price reverses after compression.

**Key insight**: Spread expansion is more persistent than compression. Selling at the ask during expansion captures the spread normalization. This is the first KXHIGH microstructure strategy to show positive EV with any execution type.

#### Files produced
- `reports/research/h13_fair_value_gated_passive_execution/` — Full research directory (brief, source register, analysis report)
- `scripts/research/h13_fair_value_gated_passive_execution.py` — Phase 1 analysis
- `scripts/research/h13_phase3_honest_grid.py` — Phase 3 honest grid
- `scripts/research/h13_phase4_falsification.py` — Phase 4 falsification tests

## Ready Research Arcs

### 1. H9: Observation-to-Settlement Nowcast — Pipeline Intraday Nowcast Overlay
**[COMPLETED 2026-07-13 — New Direction]** First intraday hypothesis to pass ALL 5 falsification criteria. $16.46 on 93 test trades, per-trade edge 17.7¢. Nowcast (ASOS max-so-far + ensemble mean) beats market-implied probability at T-12h through T-6h. Natural overlay to T-24h pipeline.

See `reports/research/h9_observation_nowcast/`.

### 2. H6: Marginal EV Persistence — Pipeline Intraday Extension
**[COMPLETED 2026-07-13 — New Direction]** Marginal EV persists at all accessible checkpoints (T-18h through T-6h). Adding a second unit at the best checkpoint doubles pipeline PnL ($289.86 vs $143.46). The natural operational next step is to implement a two-stage entry policy in the pipeline.

### 2. v146: Mid-Day Convergence Momentum
**[COMPLETED 2026-07-12 — New Direction]** Statistically significant but per-trade edge is 1.1¢. Does NOT solve intraday EV extension at scale. The T-9h momentum signal (buy YES on bracket with biggest price increase T-24h→T-9h) passes all C1-C5 falsification criteria.

### 3. Intraday Fresh-Forecast Price Adjustment
**[FALSIFIED 2026-07-12 — v145]** The market does NOT systematically underreact to fresh model forecasts (HRRR, GFS). Both ensemble hourly and HRRR daily-max tests show zero correlation with bracket price changes. Do NOT revisit.

### 4. Probability Calibration for Unified EV Pipeline
**[COMPLETED 2026-07-12 — v142+v143]** Global isotonic regression calibration + fee sensitivity test. **All 5 falsification criteria pass. Pipeline is fully statistically validated.**

### 5. LAX KXLOWT T-24h Data Collection
**[COMPLETED 2026-07-07]** — See `reports/research/lax_lowt_t24h_data_collection/`. 73 events collected, GFS+HRRR direct mean passes Section C gate. Data is ready for EV pipeline integration.

### 6. Market Making — Phase 2 Live Tiny Deployment
**Question**: Can the validated KXHIGH maker strategy (no adverse selection risk) be deployed as a live tiny market maker?
**Status**: Phase 1 complete (adverse selection resolved). Phase 2 (live tiny) requires:
- Building the live trading script with hard limits
- Deploying on 1 contract/1 city/1 bracket
- 30 resolved trades validation
**Requires user authorization** for live trading — block on this.

### 7. Cross-Contract Diurnal Range Arbitrage
**Question**: Can the joint distribution of daily max (KXHIGH) and daily min (KXLOWT) be used to trade the diurnal temperature range?
**Status**: Requires both KXHIGH and KXLOWT T-24h data for the same city/date. KXHIGH is available for 13 cities. KXLOWT has T-24h for CHI and SFO only. This direction requires more cross-city data before it's testable.

### 8. LIVE Paper Trading Deployment
**Question**: Should the validated KXHIGH EV pipeline be deployed as a paper trading strategy?
**Status**: Pipeline at $156.77 with 13/13 cities profitable. Pipeline passes all 5 falsification criteria. H6 confirms marginal EV persists intraday at ~$289.86 combined. **Requires user authorization** for paper deployment.

### 9. Intraday Observation-Lag Trading (H2 Revisited with Proper 1-min Data)
**[FALSIFIED 2026-07-12 — H2 Revisited]** The KXHIGH market does NOT lag 1-minute ASOS temperature observations. Cross-correlation r<0.01 at all lags. -$262.80 on 8,532 trades across 13 cities. Do NOT revisit H2 for core KXHIGH cities.

### 10. Settlement-Time Convergence Trading
**[COMPLETED 2026-07-12 — v146]** Tested across 18 cities using 2,973 events. Found: (a) market is 97% accurate at T-3h, so final-hours strategy dead end; (b) T-9h momentum signal is statistically significant ($33.10 PnL, 76.6% WR) but per-trade edge is only 1.1¢; (c) does NOT solve intraday EV extension at scale. See `reports/research/settlement_time_convergence/`.

### 11. Prior Strategy Revival Only With New Evidence
**Gate**: Before touching code, state the exact new evidence or mechanism.

## Do Not Revisit List

(Unchanged — see previous NEXT_ACTIONS.md for full list. Key additions:)

|- **H8: Event-Time Forecast Publication Latency** — **[FALSIFIED 2026-07-13]** Tested HRRR publication events with correct clock-time alignment and certified availability timestamps across 12 core cities. All 4 falsification criteria fail. 0/12 cities show any correlation, direction match 44-49% (below random 50%), total PnL -$157.92. Closes the forecast-publication-latency direction (H1/H5/H8 family). Do NOT revisit.
- **H2 Revisited: ASOS 1-minute observation lag — **[FALSIFIED 2026-07-12]** Cross-correlation r<0.01 at all lags across all 13 cities. -$262.80 on 8,532 trades. Neither v132 (hourly IFS) nor this retest (1-min ASOS) find any evidence. Do NOT revisit H2 for core KXHIGH cities.
- **Intraday fresh-forecast price adjustment (model-update underreaction)** — **[FALSIFIED v145/ H8]** 0/13 cities show any correlation between model updates (HRRR or ensemble hourly) and bracket price adjustments. H8 confirmed with correct clock-time alignment and certified timestamps: 0/12 cities pass any criterion.
- **Mid-day momentum convergence-riding (v146)** — Statistically significant but per-trade edge is 1.1¢. Does NOT solve intraday EV extension at scale. The T-9h signal is real but too small for capital-efficient use. Do NOT revisit as a standalone strategy.
- **Intraday fresh-forecast bracket selection (H1/v131)** — Already Do Not Revisit.
- **Unified EV pipeline probability calibration** — **[COMPLETED v142]** Global isotonic regression works. Calibration gap reduced from +0.131 to +0.004. Do NOT revisit.
- **Unified EV pipeline C5 fee sensitivity** — **[COMPLETED v143]** All ±20% fee variation levels profitable. Pipeline fully validated. Do NOT revisit.
- **p_hit threshold filter for unified EV pipeline** — TESTED AND REMOVED in v141. Made random-outcomes worse (p=1.0000). Do NOT attempt. Replaced by isotonic calibration (v142).
- **Delta_mu fusion overlay for unified pipeline (v136)** — HYPOTHESIS NOT CONFIRMED. Overlay destroys -$26.94 (-22.7%). Do NOT deploy. Do NOT revisit.
- **Volume tiebreaker overlay for unified pipeline (v137)** — HYPOTHESIS NOT CONFIRMED. Overlay destroys -$25.00 (-21.1%). Do NOT deploy. Do NOT revisit.
- **Information-void market making for KXHIGH (v134)** — HYPOTHESIS CONFIRMED but small effect. Use as maker pre-filter, not standalone strategy. Does NOT solve intraday EV extension gap.
- **Intraday fresh HRRR forecast substitution for KXHIGH EV pipeline (v131)** — HYPOTHESIS NOT CONFIRMED. Bracket selection changes for only 1.0% of events. Do NOT deploy.
- **Neural network (MLP) temperature prediction from ensemble means (v130)** — HYPOTHESIS FALSIFIED. 0/13 cities improve. Do NOT pursue NN for this task.
- **Regime-aware model exclusion for rolling Ridge ensemble (v129)** — HYPOTHESIS NOT CONFIRMED. Fourth consecutive regime-conditional approach to fail. Direction exhausted.
- **Regime-conditional per-model input correction for rolling Ridge ensemble (v128)** — HYPOTHESIS NOT CONFIRMED. Rolling Ridge already captures regime info through weight adaptation.
- **Sigma-based KXHIGH market making (v127)** — PARTIALLY CONFIRMED but narrow. Only DEN/LAX usable. Does NOT solve 100bps barrier.
- **Static ECDF (all-history) for EV pipeline** — SUPERSEDED by rolling ECDF (v126, +$45.50).
- **Quantile mapping / distributional post-processing for rolling Ridge (v118)** — FALSIFIED. Rolling Ridge already captures all distributional structure.
- **KXLOWT EV pipeline standalone deployment** — NOT recommended without HRRR min-temp integration first.
- **KXRAIN monthly EV pipeline** — Market roughly efficient, data-limited. Do NOT pursue. CLI vs ICAO resolved as positive artifact.
