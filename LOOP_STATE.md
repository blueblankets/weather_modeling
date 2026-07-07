# Loop State

Date: 2026-07-07 (update 38 — 02:37 UTC)

## Current Objective

**v38 EV signal generation cycle: KMIA 88-89F (+11.80¢) and KBOS 65-66F (+8.41¢) positive EV signals active. Jul 6 settlement automated (Task Scheduler 05:00 UTC).**

### Timing
02:37 UTC Jul 7 — about 2h23m to Jul 6 trade settlement (~05:00 UTC Jul 7),
~26.5h to Jul 7 trade settlement (~05:00 UTC Jul 8).

## Settlement Schedule

| Event Date | Settlement Time | Positions | Status |
|---|---|---|---|
| Jul 6 | ~05:00 UTC Jul 7 (in ~2.5h) | KATL B89.5, KDCA B88.5, KBOS B75.5, KDEN B98.5 | All LOSSES confirmed. Automated settlement via Windows Task Scheduler (`HermesAgent_Jul6Settlement` at 05:00 UTC Jul 7) — exists and ready. |
| Jul 7 | ~05:00 UTC Jul 8 | KATL B95.5, KDCA B87.5, KSFO B62.5 | Trade day TODAY (Jul 7). Forecasts DROPPED significantly — see below. |

## Automated Tasks

- **Jul 6 settlement**: Scheduled via Windows Task Scheduler (`HermesAgent_Jul6Settlement`) at 05:00 UTC Jul 7, retries every 10 min for 1 hour — STATUS: READY, confirmed via PowerShell
- **Jul 7 peak temp check**: Not yet scheduled for this run. Should be checked ~12-18Z Jul 7 via next research cycle.

## Jul 6 Trades: All 4 Confirmed LOSSES (-$0.86) — Awaiting API Settlement

Not yet settled (02:34 UTC — settlement at ~05:00 UTC). Automated settlement via Task Scheduler ready.

## Jul 7 Trades (3 open, trade day TODAY, settling ~05:00 UTC Jul 8)

### CRITICAL: Forecasts shifted DOWN significantly from 02:27 UTC

At 02:27 UTC ridge predictions were:
- KATL: 95F (at threshold)
- KDCA: 89F (likely win)
- KSFO: 64F (above bracket)

At 02:33 UTC (new model data), ridge predictions are:
- KATL: 93.5F (well below 95F bracket floor)
- KDCA: 84.5F (well below 87F bracket floor)
- KSFO: 63.4F (at 62-63F bracket boundary)

### KATL B95.5 @ $0.04 (95-96F) — FORECAST 93.5F, BELOW BRACKET
- Ridge prediction (02:33 UTC): 93.5F (GFS=91.6, ICON=91.5, GEM=87.9, ECMWF=89.2)
- Well below 95F bracket floor — this is now a LIKELY LOSS
- Market mid: ~$0.105 (likely overpriced given the shift)
- **Assessment**: FORECAST SHIFTED DOWN. Ridge ensembles say ~93.5F, could vary ±2F sigma. P(hit) ~10-15%.
- **Projected outcome**: LIKELY LOSS (~85%)

### KDCA B87.5 @ $0.115 (87-88F) — FORECAST 84.5F, BELOW BRACKET
- Ridge prediction (02:33 UTC): 84.5F (GFS=82.5, ICON=82.5, GEM=79.8, ECMWF=84.4)
- Well below 87F bracket floor — this is now a LIKELY LOSS
- Market mid: ~$0.115 (no change from cost)
- **Assessment**: Ensemble spread tighter (79.8-84.4F), all models below 85F. P(hit) ~5-10%.
- **Projected outcome**: LIKELY LOSS (~90%)

### KSFO B62.5 @ $0.15 (62-63F) — FORECAST 63.4F, AT BRACKET BOUNDARY
- Ridge prediction (02:33 UTC): 63.4F (GFS=63.7, ICON=58.5, GEM=60.8, ECMWF=60.7)
- Just above 62-63F bracket cap (63F). GFS is 0.7F above cap, other models are below.
- P(hit) from EV pipeline: ~16.3%
- Market mid: ~$0.135
- **Assessment**: Marginal. GFS above cap but ECMWF/ICON/GEM below. Sigma=0.9F so ~16% chance.
- **Projected outcome**: MARGINAL LOSS (~85% loss, ~15% win)

## Portfolio Summary

- **Total cost basis**: $1.165 across 7 positions
- **Jul 6 trades (4)**: All LOSSES = -$0.86 realized (awaiting API settlement at 05:00 UTC, automated)
- **Jul 7 trades (3)**: Trade day today (Jul 7); settle ~05:00 UTC Jul 8 — ALL now projected as LOSSES
- **Current market value (02:33 UTC)**: ~$0.375 (cost=$1.165, unrealized PnL=-$0.790)

Projected final outcome: 0/7 wins, realized PnL ≈ -$1.165

## Portfolio Dashboard

| # | City | Bracket | Side | Cost | Value | P(hit) | Projected |
|---|------|---------|------|------|-------|--------|-----------|
| 1 | KATL | B89.5 (89-90F) | Jul 6 | $0.33 | ~$0.005 | 0% | LOSS (awaits settle) |
| 2 | KDCA | B88.5 (88-89F) | Jul 6 | $0.30 | ~$0.005 | 0% | LOSS (awaits settle) |
| 3 | KBOS | B75.5 (75-76F) | Jul 6 | $0.18 | ~$0.005 | 0% | LOSS (awaits settle) |
| 4 | KDEN | B98.5 (98-99F) | Jul 6 | $0.05 | ~$0.005 | 0% | LOSS (awaits settle) |
| 5 | KATL | B95.5 (95-96F) | Jul 7 | $0.04 | ~$0.105 | ~10-15% | LOSS (forecast dropped to 93.5F) |
| 6 | KDCA | B87.5 (87-88F) | Jul 7 | $0.115 | ~$0.115 | ~5-10% | LOSS (forecast dropped to 84.5F) |
| 7 | KSFO | B62.5 (62-63F) | Jul 7 | $0.15 | ~$0.135 | ~15-20% | MARGINAL LOSS (63.4F at boundary) |

## EV Pipeline Scan (02:37 UTC Jul 7)

Gate-filter integration active. Results:

**2 positive EV signals found** (both Jul 7 events, trade day TODAY):

| Rank | City | Bracket | Ridge Pred | Sigma | P(hit) | Ask | EV | Kelly |
|------|------|---------|-----------|-------|--------|-----|----|-------|
| 1 | KMIA | 88-89F | 90.0F | 1.2F | 16.3% | $0.05 | +11.80¢ | 65.6% |
| 2 | KBOS | 65-66F | 66.7F | 2.0F | 16.4% | $0.09 | +8.41¢ | 26.3% |

**KMIA 88-89F** still the strongest persistent signal (same as v37 — +11.80¢ unchanged). Market hasn't moved on this bracket.

**KBOS 65-66F** new signal this cycle (+8.41¢). Interesting: the ridge predicts 66.7F but the market prices 65-66F at only $0.09, creating EV.

**Negative EV (sell-side) opportunities:**
- KMIA 92-93F: -55.84¢ EV (P(hit)=4%, ask $0.60 — dramatically overpriced)
- KLAX 75-76F: -54.05¢ EV (ridge=76.8F, market prices 75-76F at $0.68)
- KBOS 69-70F: -39.68¢ EV (ridge=66.7F, far below bracket — market prices at $0.48)
- KATL 91-92F: -26.47¢ EV (ridge=93.5F, above bracket; market $0.36)

**Gate filter: ON** — 8 cities skipped as non-gate-passing. KDCA and KSFO gate-fail confirmed (ensemble_advantage -0.090F and -0.478F respectively).

**No Jul 8+ events active** on Kalshi yet for any gate-passing city.

## Gate-Filter Integration (NEW — v37)

Added `USE_GATE_FILTER` toggle and `load_gate_results()` to `section_c_ev_pipeline.py`:
- Skips live-scan for cities where ensemble_advantage_vs_market < 0 (FALSE in gate_pass)
- Applies to both `--mode live` and `--mode historical` scans
- Config constant at top of file: `USE_GATE_FILTER = True`
- Gate data source: `strategies/weather_modeling/section_c_gate_results.csv`

## Files Written This Cycle
- `LOOP_STATE.md` (this file) — v38 update
- `scripts/research/ev_signal_generator.py` — bridges EV pipeline to executor signal format (previously untracked)
- `reports/research/ev_signal_generator/signal_ev_20260706_1937.json` — fresh EV signals: KMIA 88-89F (+11.80¢), KBOS 65-66F (+8.41¢)
- `scripts/execution/settlement_watch.py` — updated with Jul 6 settlement automation checks
- Settlement check re-confirmed: Windows Task Scheduler `HermesAgent_Jul6Settlement` exists and is READY

## Next Steps
1. **~05:00 UTC Jul 7** — Settlement capture for Jul 6 trades (automated via Windows Task Scheduler)
2. **Jul 7 peak heating (~12-18Z / 08:00-14:00 EDT)** — Check NWS actuals for KATL/KDCA/KSFO outcomes via next research cycle. Also check KMIA actuals (has EV signal today).
3. **KMIA 88-89F** — Consider paper entry at $0.05 asking price (persistent +11.80¢ EV, gate-passing city, 65.6% Kelly). Monitor bid/ask for entry opportunity.
4. **KBOS 65-66F** — New +8.41¢ EV signal, 26.3% Kelly. Gate-passing city. Consider paper entry at $0.09 ask.
5. **~05:00 UTC Jul 8** — Final settlement capture for Jul 7 trades
6. **Market making Phase 1** — Adverse selection check on LOWT fill data already collected. Next cycle should analyze the existing mm_sim_* CSV data for fill quality and adverse selection patterns.
