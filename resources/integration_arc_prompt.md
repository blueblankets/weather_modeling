# Integration Research Arc: Unified EV Pipeline with All Proven Improvements

## Objective

Design, implement, backtest, and validate a single unified Kalshi weather
EV trading pipeline that stacks ALL prior proven improvements. This is not
a hypothesis test — it is an engineering integration task combining 129
prior research cycles into one deployable system.

## Mode

Prior Strategy Refinement — named evidence trigger: no single prior cycle
tested the full stack; each tested one change in isolation.

## Prior Evidence to Incorporate

These are the proven improvements (all confirmed, not hypothetical):

### Ensemble Configuration (from v115/v117)
- Drop GEM from all cities (harmful 11/13)
- Drop ECMWF IFS025 from all cities (harmful 9/13)
- Use city-specific model subsets (e.g., KLAX=HRRR only, KDEN=ECMWF+HRRR)
- HRRR is the anchor model for every city
- Implement as 120-day rolling Ridge retraining

### Sigma / CDF (from v119/v126)
- Use Rolling ECDF (90-day window of recent residuals) as default CDF
- Keep Gaussian CDF fallback for:
  - KORD (ECDF degrades)
  - Non-core cities with 2-model ensembles (residuals are near-Gaussian)

### Execution (from v82/v83/v89)
- **Maker execution**: post limit order at `best_bid + 1¢` for buys,
  `best_ask - 1¢` for sells. This is inside-spread pricing, NOT midpoint.
  Midpoint fills are not achievable with limit orders.
- **Taker execution**: hit bid / lift ask (always fillable, pays spread + fee)
- Default to maker execution. Report taker variant as sensitivity check.
- Enter at T-8h optimal time window from pre-event drift findings
- Sell-side priority for non-core cities (structural warm bias confirmed)
- Adverse selection risk is negligible (v89, 179K simulated fills)

### Model Refresh (from v68 forecast timing)
- The collection pipeline at data/intraday_weather_model/ captures model
  runs with their init_time and availability_time. Use the freshest
  available model data for each trade entry.

### Optional Overlays (from v111/v113/v114)
- Multi-signal delta_mu fusion as confidence-weighted Kelly adjustment
- Meteo-context bias direction for KHOU/KSEA/KNYC/KMIA
- Microstructure pricing coherence for KNYC

## Methodology

### Data
- 13 core KXHIGH cities + 7 non-core cities = 20 total
- T-24h snapshot prices from kalshi_allcities_t24h_2026 dataset
- Intraday weather model data from data/intraday_weather_model/ (if
  available for the test period)
- ECDF computed from rolling 90-day residuals

### Backtest Design
- Walk-forward: 120-day rolling Ridge retraining
- Train on pre-2026 data only, test on Jan-Jun 2026 OOS
- Per-city results reported separately
- Three variants:
  1. Full stack (all proven improvements together)
  2. Baseline (v119 ECDF on uniform ensemble — $140.57 benchmark)
  3. Prior best (city subsets only — $127 benchmark)

### Statistical Validation (MANDATORY — run ALL of these)

1. **Paired permutation test**: 5000 shuffles of trade assignment
   between variant 1 and the baseline. Report p-value. Must be < 0.05
   to claim the full stack improves on baseline.

2. **Per-city permutation test**: 1000 shuffles per city. Report
   how many cities have significant PnL (p < 0.05). Multiple comparison
   correction: Bonferroni threshold = 0.05 / 20 = 0.0025.

3. **Placebo test — shifted dates**: Shift all timestamps by 7 days
   forward. Re-run the pipeline. The shifted-date PnL should be
   indistinguishable from zero (permutation p > 0.50). If it shows
   positive PnL, something is structurally wrong with the backtest.

4. **Placebo test — reversed signals**: Flip every signal (buy the
   bracket the strategy says sell, sell what it says buy). Reversed
   PnL should be negative (p < 0.05 one-sided). If not, the edge is
   not directional.

5. **Placebo test — random baseline**: Replace the EV signal with
   random bracket selection (same trade frequency). Run 1000
   permutations. The strategy PnL must exceed 95% of random runs.

6. **Multiple comparison note**: If you test multiple threshold
   values, EV cutoffs, or window sizes, report the total number of
   configurations tested and adjust p-values accordingly. Do not
   report the best configuration without correction.

7. **Fee sensitivity**: Vary maker rebate (±20%) and taker fee (±20%).
   Strategy must remain profitable at all fee levels.

### Falsification Criteria
1. Full stack PnL > baseline PnL (paired permutation p < 0.05)
2. At least 60% of cities individually profitable
3. Maximum single-city drawdown < 20% of total PnL
4. All placebo tests pass
5. Fee sensitivity passes

## Output

- `strategies/weather_modeling/unified_ev_pipeline/` — new strategy folder
  with status.md, analysis_report.md, research_brief.md, source_register.md
- `scripts/research/ev_pipeline_unified.py` — the unified pipeline script
- Full results CSV with per-trade detail
- Summary JSON with all statistical tests
- Update LOOP_STATE.md, NEXT_ACTIONS.md

## Do Not

- Test new hypotheses. This is integration, not discovery.
- Modify the methodology mid-run. Pre-register the three variants.
- Create a successor task. Complete when done.
- Run operational monitoring. If something needs to wait, script it.
