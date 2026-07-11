# Integration Research Arc: Unified EV Pipeline with All Proven Improvements

## Task

Design, implement, backtest, and validate a single unified Kalshi weather
EV trading pipeline that incorporates every proven improvement from 130+
prior research cycles. This is an engineering integration task, not a
hypothesis test. The deliverable is a deployable, validated strategy.

Note: You must read all RELEVANT resources and files to truly understand this project BEFORE you start writing code. 

## Strategy Definition

### Assets
- **20 KXHIGH cities**: 13 core (LA, Miami, Atlanta, Boston, Houston,
  NYC, DC, SF, Phoenix, Seattle, Philly, Chicago, Denver) + 7 non-core
  (Austin, Dallas, Las Vegas, Minneapolis, New Orleans, Oklahoma City,
  San Antonio)

### Ensemble Configuration
Use city-specific optimal model subsets (v115/v117):
- Drop GEM permanently (harmful 11/13 cities)
- Drop ECMWF IFS025 permanently (harmful 9/13)
- KLAX/KPHX: HRRR only (global models add noise)
- KDEN: ECMWF IFS04 + HRRR
- KSFO: GFS + GEM + HRRR
- KSEA: GFS + HRRR
- Others: use v115 optimal subsets
- Implement as 120-day rolling Ridge retraining
- Non-core cities: 2-model (GFS+ICON) hourly-derived ensemble

### Probability Model / CDF
- **Default**: Rolling ECDF (90-day window of recent residuals)
- **Fallback to Gaussian CDF** for:
  - KORD (ECDF degrades PnL here)
  - Non-core cities (2-model residuals are near-Gaussian)

### Execution Model
- **Maker execution**: Post limit order at `best_bid + 1¢` for buys,
  `best_ask - 1¢` for sells. This is inside-spread pricing, NOT midpoint.
- **Taker execution**: Hit bid / lift ask (always fillable, pays spread + fee).
  Report as sensitivity variant.
- Enter at T-8h optimal window (pre-event drift finding, v82)
- Sell-side priority for non-core cities (structural warm bias)
- Hold to settlement

### Model Freshness
- Use the intraday weather model collection pipeline
  (`data/intraday_weather_model/`) to fetch the freshest available
  model run for each trade. Record model init time and availability
  time for every prediction.

### Optional Overlays
- Multi-signal delta_mu fusion (v111) as confidence-weighted Kelly adjustment
- Meteo-context bias direction for KHOU/KSEA/KNYC/KMIA (v113)
- Microstructure pricing coherence for KNYC (v114)
- Report with and without overlays

## Methodology

### Backtest Design
- Walk-forward: 120-day rolling Ridge retraining
- Train on pre-2026 data. Test on Jan-Jun 2026 OOS.
- One decision per event: select the bracket(s) with highest positive
  net EV after spread + fees + safety margin.
- Single contract per trade in backtest (scale analysis separate).
- Three variants to compare:
  1. **Full stack**: All proven improvements together
  2. **Baseline**: v119 ECDF on uniform ensemble (~$140 benchmark)
  3. **Prior best**: City subsets only (~$127 benchmark)

### Statistical Validation — RUN ALL OF THESE

1. **Paired permutation test**: 5000 shuffles of trade assignment
   between full stack and baseline. Report p-value. Must be < 0.05.

2. **Per-city permutation test**: 1000 shuffles per city. Report
   count of cities significant at p < 0.05. Multiple comparison
   correction: Bonferroni threshold = 0.05 / 20 = 0.0025.

3. **Placebo — shifted dates**: Shift timestamps by 7 days forward.
   PnL must be indistinguishable from zero (p > 0.50).

4. **Placebo — reversed signals**: Flip every signal (buy what
   strategy sells, sell what it buys). Reversed PnL must be
   negative (p < 0.05 one-sided).

5. **Placebo — random baseline**: Replace EV signal with random
   bracket selection at same frequency. 1000 permutations. Strategy
   PnL must exceed 95% of random runs.

6. **Fee sensitivity**: Vary maker rebate and taker fee by ±20%.
   Strategy must remain profitable at all levels.

7. **Multiple comparison note**: If you test multiple threshold
   values, EV cutoffs, or window sizes, report total configurations
   tested and adjust p-values. Do not report the best configuration
   without correction.

### Falsification Criteria
1. Full stack PnL > baseline PnL (paired permutation p < 0.05)
2. At least 60% of cities individually profitable
3. No city exceeds 30% of total PnL (concentration check)
4. All placebo tests pass
5. Fee sensitivity passes

## Deliverables

Create `strategies/weather_modeling/unified_ev_pipeline/` with:
- `status.md` — overall status, key metrics, deployment recommendation
- `analysis_report.md` — full backtest results with all statistical tests
- `research_brief.md` — methodology and evidence trace
- `source_register.md` — 20+ sources tracing each design decision to
  its prior research cycle

Create `scripts/research/ev_pipeline_unified.py` — the unified pipeline
script. Must be runnable standalone with documented CLI.

Save full results CSV and summary JSON.

Update `LOOP_STATE.md` and `NEXT_ACTIONS.md`.

## Rules
- Do NOT test new hypotheses. Integration only.
- Do NOT modify methodology mid-run. Pre-register the three variants.
- Do NOT create a successor task. Complete when done.
- Do NOT run operational monitoring. If something waits, script it.
- Do NOT claim validation without passing all statistical tests above.
- Commit and push all changes when complete.
