> **HISTORICAL — NON-AUTHORITATIVE.** Durable policy moved to
> `/MASTER_PROMPT.md`; current priorities are in `/NEXT_ACTIONS.md`.

# User's Research Priorities

These are high-level research directions the user wants pursued. They
should be loaded at the start of any future work cycle.

---

## 1. Intraday Trading Research (ACTIVE)

**Core question**: Historical approximation-based research suggests a T-24h
weather edge. Can it be reproduced with timestamp-native forecasts,
contractual decision times, exact executable quotes, and untouched data, then
extended intraday?

**Do not abandon this direction if an individual approach fails.**
One failure means "this specific approach didn't work, here's why,
try X next." Three broad approaches are defined; only abandon the
direction after all reasonable approaches have been genuinely tried
and documented as impossible.

See `resources/intraday_trading_research.md` for the full plan,
three hypotheses (H1 fresh forecasts, H2 METAR observations, H3 ML
on streaming data), and validation requirements (walk-forward + full
OOS + mix-and-match + placebos + fee sensitivity).

### Status

### Forensic Update (2026-07-12)

The intraday corpus was reviewed for availability timing and executable
pricing. Do not use its historical intraday PnL claims for deployment. The
strict ask-to-bid T-8-to-T-1 maximum-drift test is a valid negative for that
specific signal. H1, H2, H3, and H5 are not broad rejections of intraday
alpha: their existing tests use approximate or non-causal data timing,
non-clock row shifts, midpoint exits, or fixed-spread assumptions. See
`reports/research/intraday_research_forensic_review/analysis_report.md`.

### Forensic Update (2026-07-27)

Do not describe either T-24 or H9 as verified. The first native geographic
replication was stopped because its `08Z` pseudo-decision selected `05Z` HRRR
runs with only 19 forecast hours, while the feature builder requires 24. It
also anchored T-24 to API `close_time`, which was 61-120 minutes later than
contractual Last Trading Time in checked contracts. See
`reports/research/geographic_rich_native_transfer_v1/FORENSIC_AUDIT.md`.

H9's saved trade PnL is shuffled across rows by an in-place NumPy permutation;
it executes at `min(midpoint, ask)`, double-counts duplicate rows, uses
UTC-day rather than settlement-local-day observations, uses wrong Chicago and
Houston stations, and depends on Open-Meteo best-match forecasts without model
run lineage. Corrected arithmetic leaves the mixed signal at +$13.97 with
7-day block p=0.0198, but the observation-only replacement is +$8.32 with
p=0.1330. H9 is therefore a lead requiring a NOAA-native geographic rerun,
not a confirmed strategy. See
`reports/research/h9_observation_nowcast/corrected_forensic_audit/`.

### Next Required Hypotheses

- [ ] H6: Marginal EV persistence and incremental T-24 execution. A profitable entry at T-24 does not prove that the same contract remains positive EV at T-23, T-22, or 30 minutes later. Reprice at fixed intervals using only weather data certified available at that timestamp and the contemporaneous executable Kalshi bid/ask. Evaluate separately: hold the original unit, add one new unit, and reduce or exit one unit. Include fees, no-fill treatment, and event-level OOS validation. The result must be an explicit add, hold, reduce, or exit policy.
- [ ] H7: Real-fill execution gate for any surviving intraday policy. Historical candles cannot prove passive-order fills or queue position. Require authenticated Kalshi orderbook/order/fill telemetry, realized PnL after the account's exact fee schedule, signed 5-minute and 30-minute markouts, and a holdout-positive rule before deploying capital.
- [ ] H8: Event-time forecast-publication latency. Re-run H1/H5 using native HRRR/GFS publication timestamps, not hourly-row shifts or assumed update hours, and executable book snapshots/trades at 0-1, 1-5, and 5-15 minute horizons.
- [ ] H9: Receipt-timestamped observation-to-settlement nowcast. Use operational ASOS/MADIS receipt time, station-matched settlement data, max-to-date, local solar time, and fresh HRRR. Price the full conditional distribution; upper and lower bracket boundaries require opposite directions.
- [ ] H10: Exhaustive cross-bracket distribution checks. Collect complete event books with depth and sequence numbers; test locked/near-locked baskets and ensemble-versus-market probability residuals after actual fees.
- [ ] H11: Order-flow state prediction. Use Kalshi orderbook deltas/trades to test depth imbalance, cancellation, aggressor flow, and cross-bracket liquidity migration against executable short-horizon markouts.

- [x] H1: Fresh model forecasts (v131 — HYPOTHESIS NOT CONFIRMED, ensemble averaging dilutes freshness advantage)
- [x] H2: METAR observation-based spike trading (v132 — HYPOTHESIS FALSIFIED, but tested with hourly IFS data NOT actual 1-5 min ASOS)
- [x] H3: ML on streaming features (v133 — invalid for a trading conclusion: reanalysis inputs, possible future observations, approximate clocks, and non-executable synthetic brackets)
- [x] H4: Information-void market making (v134 — HYPOTHESIS CONFIRMED, 4/5 criteria pass, but does NOT solve intraday EV extension)
- [x] H5: Intraday model-update price adjustment (v145 — HYPOTHESIS FALSIFIED, 0/13 cities show any price response to fresh HRRR or ensemble hourly deltas)

**The strict maximum-drift taker strategy is rejected. H1/H2/H3/H5 must be treated as inconclusive until rerun under the forensic rules above. H4 is orthogonal MM optimization. The intraday EV extension problem remains open.**

---

## 2. Weather Modeling

Legacy research reports that the ensemble beats market MAE across many cities,
but those claims largely use approximation data and are not deployment-grade
until the corrected native replication passes.

### Current verified PnL (T-24h only)

- **$0/day verified.** Historical positive estimates are research hypotheses,
  not certified returns.
- The July sealed native test failed its label-lineage gate and its diagnostic
  policy was not significant.
- Geographic v1 was non-runnable; a corrected Last-Trading-Time v2 is required.

### Next steps
- **Unified integration arc**: Stack all proven improvements (city
  subsets, rolling Ridge, rolling ECDF, maker execution) into one
  end-to-end backtest with full statistical validation. See
  `resources/integration_arc_prompt.md`.
- **Intraday extension**: See direction #1 above.

---

## 3. Market Making

LOWT inside-spread shows +$0.425/trade, 82.3% WR from 147 observations.
KXHIGH is structurally limited by the 100bps spread barrier. Adverse
selection risk resolved (v89). Phase 2 (live tiny) awaits user
authorization.

See `strategies/market_making/` for full details.

---

## Priority Order

1. **Intraday trading** — build a causally valid observation/forecast update
   policy while T-24 replication is rerun in parallel.
2. **Unified integration** — integrate only components that survive native,
   executable validation.
3. **Market making (LOWT)** — deployment-ready, awaiting auth.

## Where to Find Relevant Data

(T-24h market data, ensemble forecasts, ACIS ground truth, HRRR data,
intraday weather model snapshots, 1-minute merged Kalshi data — all
documented in prior research briefs.)

## Progress Status

### Intraday Trading
- [ ] H6 marginal EV persistence: prior work reused post-selected pipeline
  trades, confused repeated snapshots with independent opportunities, and did
  not establish a causal incremental add/hold/reduce policy. Rerun only after a
  T-24 policy is valid.
- [ ] H7 actual-fill execution gate: use authenticated orderbook/order/fill telemetry and markouts; historical candle-based virtual fills are insufficient
- [ ] H8 event-time forecast-publication latency: native model availability timestamps plus executable Kalshi event-time data
- [ ] H9 observation-to-settlement nowcast: legacy result invalid. Corrected
  mixed signal remains promising but depends on uncertified forecast lineage;
  observation-only p=0.1330. Replace with NOAA-native forecasts, correct
  stations/local day, delayed observations, later exact asks, and untouched
  geography.
- [ ] H10 exhaustive cross-bracket distribution checks: full book partitions, depth, sequence numbers, fees, and atomicity constraints
|- [x] H11 order-flow state prediction: spread dynamics predict direction (13/19 cities p<0.05) but spread cost dominates; 0/19 cities profitable taker; HYPOTHESIS NOT CONFIRMED.
|- [x] H13 fair-value-gated passive execution (maker microstructure): SELL-on-expansion PASSES all 5 criteria (+$1,609, 19/19 cities, +$0.0052/trade). BUY-on-compression FAILS (-$3,344, 0/19 cities). HYPOTHESIS PARTIALLY CONFIRMED. SELL maker on expansion is the only KXHIGH microstructure direction with positive EV. Per-trade edge too thin for standalone deployment.
- [ ] H1 fresh forecasts — exploratory result only; rerun with certified model availability and exact decision timestamps
- [ ] H2 METAR/ASOS spike trading — unconditional buy rule rejected, but availability-correct directional nowcast remains untested
- [ ] H3 ML streaming features — v133 only rejects its sparse Ridge recipe, not intraday ML: it uses reanalysis-derived observations, chooses nearest observations within +/-2 hours (including future data), hard-codes an 08:00 UTC settlement clock, and evaluates synthetic 2F brackets rather than executable Kalshi contracts. Rebuild with receipt-time-gated inputs, contract clocks, certified forecast availability, and actual bid/ask/fees; causal streaming nowcast remains untested.
- [x] H4 information-void market making tested — v134: HYPOTHESIS CONFIRMED (4/5 pass, MM optimization, does not extend EV to intraday)
- [ ] H5 model-update price adjustment — exploratory result only; prior code shifts rows rather than hours and lacks native publication timestamps
- [ ] At least one intraday approach passes all validation gates — only the strict maximum-drift taker rule is rejected; see forensic review

### Weather Modeling (T-24h)
- [ ] HRRR/GFS native integration: rerun with complete extended HRRR cycles and
  contractual decision timestamps.
- [ ] City-specific model subsets, rolling Ridge, and rolling ECDF: historical
  development findings only; do not count their PnL as verified.
- [ ] NBM correlated meta-model feature: timestamp-native weather-only screen
  pre-registered in `reports/research/nbm_native_feature/RESEARCH_DESIGN.md`.
- [ ] Unified integration: only after an untouched native validation passes.

### Market Making
- [x] Adverse selection resolved (179K simulated fills)
- [x] LOWT inside-spread identified as best candidate
- [x] KXHIGH 100bps barrier documented
- [ ] Phase 2 live tiny on LOWT (awaiting auth)
