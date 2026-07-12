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
- [x] H1: Fresh model forecasts (v131 — HYPOTHESIS NOT CONFIRMED, ensemble averaging dilutes freshness advantage)
- [x] H2: METAR observation-based spike trading (v132 — HYPOTHESIS FALSIFIED, but tested with hourly IFS data NOT actual 1-5 min ASOS)
- [x] H3: ML on streaming features (v133 — HYPOTHESIS FALSIFIED, streaming obs less informative than T-24h ensemble)
- [x] H4: Information-void market making (v134 — HYPOTHESIS CONFIRMED, 4/5 criteria pass, but does NOT solve intraday EV extension)
- [x] H5: Intraday model-update price adjustment (v145 — HYPOTHESIS FALSIFIED, 0/13 cities show any price response to fresh HRRR or ensemble hourly deltas)

**H1, H3, H5 rejected. H2 tested with wrong data (needs proper ASOS). H4 confirmed as orthogonal MM optimization. The intraday EV extension problem remains unsolved.**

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
- [x] H1 fresh forecasts tested and validated or rejected — v131: HYPOTHESIS NOT CONFIRMED (ensemble averaging dilutes freshness)
- [x] H2 METAR spike trading tested and validated or rejected — v132: HYPOTHESIS FALSIFIED (but used hourly IFS, not 1-5 min ASOS — needs re-test)
- [x] H3 ML on streaming features tested and validated or rejected — v133: HYPOTHESIS FALSIFIED (streaming obs less informative than T-24h ensemble)
- [x] H4 information-void market making tested — v134: HYPOTHESIS CONFIRMED (4/5 pass, MM optimization, does not extend EV to intraday)
- [x] H5 model-update price adjustment tested — v145: HYPOTHESIS FALSIFIED (0/13 cities respond to fresh HRRR or hourly ensemble deltas)
- [ ] At least one intraday approach passes all validation gates **— H1-H3 REJECTED (H2 needs proper data), H4 MM-only, H5 FALSIFIED**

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
