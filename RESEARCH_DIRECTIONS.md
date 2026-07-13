# User's Research Priorities

These are high-level research directions the user wants pursued. They
should be loaded at the start of any future work cycle.

---

## 1. Intraday Trading Research (ACTIVE)

**Core question**: We profit at T-24h on all 20 cities, validated
across 130+ research cycles. How do we extend that edge to intraday?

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

The ensemble beats the market's MAE in all 20 cities (13 core + 7
non-core) after HRRR integration and city-specific model subsets.

### Current validated PnL (T-24h only)
- 13 core KXHIGH cities: ~$186 (rolling ECDF)
- 7 non-core KXHIGH cities: ~$200-309
- Combined: ~$400-550 estimated
- Worst city (KHOU): still positive due to sell-side bias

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

1. **Intraday trading** — extend the validated T-24h EV pipeline
   to intraday timeframe. Active research direction.
2. **Unified integration** — stack all proven T-24h improvements
   into one backtest. Depends on #1 completing first.
3. **Market making (LOWT)** — deployment-ready, awaiting auth.

## Where to Find Relevant Data

(T-24h market data, ensemble forecasts, ACIS ground truth, HRRR data,
intraday weather model snapshots, 1-minute merged Kalshi data — all
documented in prior research briefs.)

## Progress Status

### Intraday Trading
- [x] H6: Marginal EV persistence and incremental entry/reduction policy: used pipeline trades, 1-min Kalshi data, contemporaneous bid/ask at T-18, T-12, T-9, T-6; all 4 checkpoints show positive median EV; adding at best checkpoint doubles PnL ($289.86 vs $143.46)
- [ ] H7 actual-fill execution gate: use authenticated orderbook/order/fill telemetry and markouts; historical candle-based virtual fills are insufficient
- [ ] H8 event-time forecast-publication latency: native model availability timestamps plus executable Kalshi event-time data
- [x] H9 receipt-timestamped observation-to-settlement nowcast: CONFIRMED — ASOS max-so-far + ensemble mean nowcast beats market at T-12 to T-3 checkpoints; all 5 falsification criteria pass; $16.46 on 93 test trades, 17.7¢/trade; see reports/research/h9_observation_nowcast/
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
- [x] HRRR integration: 13/13 cities pass Section C gate
- [x] City-specific model subsets: 10/13 improve
- [x] Rolling Ridge (120d): +$83 vs static
- [x] Rolling ECDF: +$45.50 vs static ECDF
- [x] 7 non-core cities: +$200-309 PnL
- [ ] Unified integration: stack all improvements, validate

### Market Making
- [x] Adverse selection resolved (179K simulated fills)
- [x] LOWT inside-spread identified as best candidate
- [x] KXHIGH 100bps barrier documented
- [ ] Phase 2 live tiny on LOWT (awaiting auth)
