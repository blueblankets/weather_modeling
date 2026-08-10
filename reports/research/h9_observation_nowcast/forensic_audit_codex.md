# H9 Observation-Nowcast Forensic Audit

## Verdict

**Do not promote H9 to an intraday strategy branch.** The published result is
not an event-time-causal backtest. The corrected audit recovers an interesting
association, but no reported variant simultaneously has (1) the correct
settlement-day window and station, (2) inputs certified available before the
decision, and (3) a reconstructible fill.

The best surviving evidence is the corrected mixed-signal result: 89 trades,
$13.97 net PnL, date-level sign-flip p=0.01497, and 3/7-day block p-values of
0.01717/0.01975. It is not trade evidence because 62/89 signals depend on an
uncertified and temporally misjoined forecast field. The observation-only
replacement is not significant (134 trades, $8.32, sign-flip p=0.15497,
3/7-day p=0.14358/0.13298), and it still uses the wrong reporting-day window
and unobserved receipt times.

| Dataset/field | Event-time status | Usable role |
|---|---|---|
| IEM/NCEI ASOS `valid_utc,tmpf` | Not certified causal; no receipt time and wrong day window | Development proxy only |
| Open-Meteo `ensemble_mean_f` | Non-causal as joined; no run lineage, naive local-to-UTC join | None for H9 inference |
| Kalshi candle bid/ask OHLC | Interval timestamp is historical, but same-minute fill is not reconstructible | Market-state research only |
| `actual_temp,result` | Ex-post labels with incomplete source lineage | Outcome evaluation only |
| ACIS daily files | Ex-post, not read by H9, and not the contract authority by itself | Settlement cross-check only |
| Corrected mixed/observation trade files | Derived from the defects above | Diagnostic sensitivity analysis |

## Exact Findings

### 1. The forecast component is neither the pre-registered HRRR nowcast nor causal

- `scripts/data/collect_weather_ensemble.py:69-75` collects GFS Seamless, ICON
  Global, and GEM Global, not HRRR. `source_register.md` claims HRRR is
  integrated, but H9 never reads `data/intraday_weather_model/`.
- The collector requests Open-Meteo Historical Forecast data in each station's
  local timezone (`collect_weather_ensemble.py:136-144`), parses the returned
  local timestamps as timezone-naive (`:205-208`), and preserves no run-init,
  publication, retrieval, or source-object timestamp.
- `scripts/data/merge_kalshi_ensemble.py:84-91` parses UTC Kalshi candle strings
  as timezone-naive and joins their UTC hour directly to the naive local
  forecast hour. The joined forecast is therefore shifted by the station's UTC
  offset.
- H9 takes `ensemble_mean_f` from the checkpoint's same valid hour
  (`scripts/research/h9_observation_nowcast.py:123-152`). It does not take the
  maximum forecast temperature over the remaining reporting day. Open-Meteo
  describes Historical Forecast as a continuous series stitched from the
  initial hours of successive runs, not a preserved as-issued run
  ([documentation](https://open-meteo.com/en/docs/historical-forecast-api)).

**Finding:** `ensemble_mean_f` cannot support any causal, HRRR, T-24h, or
remaining-day-max claim. F1's baseline and the mixed strategy are tests of a
different, time-shifted variable.

### 2. ASOS values are valid-time observations, not receipt-time evidence

- `scripts/research/h2_asos_observation_lag.py:90-136` downloads IEM/NCEI
  archive rows and retains only `valid_utc,tmpf`; no receipt timestamp or raw
  response hash is stored.
- IEM explicitly says this archive is not its MADIS one-minute feed and has
  about a 24-hour availability delay
  ([IEM help](https://mesonet.agron.iastate.edu/cgi-bin/request/asos1min.py?help)).
  Operationally similar measurements may have been available elsewhere, but
  that is not demonstrated by these files.
- H9 includes observations whose valid minute is at the same minute as the
  price candle (`h9_observation_nowcast.py:108-128`). Even a hypothetical
  low-latency feed needs a receipt delay before execution.

**Finding:** the archived observations are causal in physical generation time
but not certified event-time available to this strategy.

### 3. The observation window does not match the contract's reporting day

- H9 derives `date` from UTC and computes the maximum from 00:00 UTC through
  the checkpoint (`h9_observation_nowcast.py:66-69,104-120`).
- Daily KXHIGH settlement uses the station named in the market rules and the
  final NWS Daily Climate Report. Kalshi states that the report uses local
  standard time; during daylight saving time the reporting day is 01:00
  through 00:59 the next civil day
  ([weather-market documentation](https://help.kalshi.com/en/articles/13823837-weather-markets)).
- Consequently, every H9 UTC window includes hours from the preceding
  reporting day. For western stations it can include the prior afternoon's
  high. This is known information, not future leakage, but it is the wrong
  target feature.
- The labels T-12h through T-3h assume a 23:59 UTC settlement
  (`h9_observation_nowcast.py:50-55`; `source_register.md`). That assumption is
  false. Daily markets settle after the final climate report, usually the next
  morning; a June 2026 Chicago contract used 11:59 PM ET as last trading time
  ([contract example](https://kalshi.com/markets/KXHIGHCHI)).

**Finding:** both "max so far" and "hours to settlement" are misdefined.

### 4. Station and outcome lineage is inconsistent

- H9 uses KORD observations for Chicago
  (`h9_observation_nowcast.py:34-47`), while the upstream market/forecast map
  uses KMDW (`merge_kalshi_ensemble.py:25-33`). The contract example above
  confirms Chicago Midway.
- H9 requests `KHOU_asos_1min.csv`, but that file is byte-identical to
  `IAH_asos_1min.csv` (SHA-256
  `71b0da08d559ca4a442ae6c68078995e4c7d697c5fb0a587bcb99a1c52068322`).
  The original H2 map explicitly selects IAH for Houston
  (`h2_asos_observation_lag.py:35-73`).
- H9 does not read ACIS. It trusts `actual_temp` and `result` embedded in
  `data/processed/merged_1min/*.csv` (`h9_observation_nowcast.py:85-92,132-177`).
  Those columns have no source or retrieval field.
- Read-only cross-check: among 1,630 distinct non-Chicago station-dates in
  `h9_nowcast_dataset.csv`, 1,629 `actual_temp` values equal the corresponding
  ACIS daily maximum. The exception is KLAX 2026-01-04 (H9 63 F, ACIS 62 F).
  Only 23/72 Chicago values match KORD ACIS, consistent with a KMDW target.
  ACIS is a useful cross-check, but the authoritative outcome is the source
  named in each contract's rules, not ACIS by assertion.

**Finding:** Chicago and Houston observations are station-invalid. Outcome
values are ex-post-only labels and mostly consistent with ACIS, but their
settlement-source lineage is not preserved.

### 5. Published execution is not reconstructible; corrected fees are conditional

- The original uses `min(midpoint, ask)`, which normally chooses the
  non-executable midpoint, and charges a flat one-cent fee
  (`h9_observation_nowcast.py:224-231`).
- The same-minute candle is interval data. Kalshi documents
  `end_period_ts` plus bid/ask OHLC, not an order-book snapshot with depth
  ([candlestick schema](https://docs.kalshi.com/api-reference/market/get-market-candlesticks)).
  H9 combines observations through minute `t` with the ask-open from the candle
  ending at `t`, so the quoted entry can precede the completed signal. No ask
  size or quote lifetime is stored.
- The corrected audit executes at `market_ask` and applies
  `0.07*P*(1-P)` with centicent trade-fee and account-debit rounding
  (`audit_h9_observation_nowcast_corrected.py:80-124`;
  `market_prior_weather_correction.py:147-150`). That is reconstructible for a
  single non-direct one-contract fill conditional on the general 7% schedule
  ([fee mechanics](https://docs.kalshi.com/getting_started/fee_rounding)).
  It does not establish that the candle ask was fillable, nor preserve the
  event's effective series-specific fee schedule or an actual fill fee.

**Finding:** exact hypothetical one-lot fees can be calculated after assuming a
fill; execution price, depth, timing, and actual fees cannot be reconstructed
from H9.

### 6. Original inference is broken; corrected inference clusters dates correctly

- The original F4 shuffles a NumPy view of `pnl_taker` and then sums it
  (`h9_observation_nowcast.py:393-403`). A permutation cannot change the sum,
  and the in-place shuffle corrupts every saved row's PnL attribution. All
  93 legacy rows fail their own outcome/entry PnL check. Four selected Chicago
  trades are duplicates.
- `h9_results_summary.json` records `verdict=false` and F4 false while also
  storing `permutation_p_value=0.0`; `analysis_report.md` calls H9 confirmed.
- The derived H9 panel has 27,393 rows but 1,097 excess duplicate
  city/date/checkpoint/bracket rows: Chicago 553, Denver 100, Philadelphia 444.
  F1 weights events once per listed bracket and again for these duplicates.
  Event-level deduplication still gives the same directional F1 result (Apr-Jun:
  T-12h 5.459 vs 6.951 F; T-9h 3.026 vs 3.003 F; T-6h 2.415 vs 3.259 F; T-3h
  2.121 vs 8.159 F), but the forecast comparator remains invalid.
- The corrected audit's p-values do use the right cluster: it sums all trades
  by `event_date`, inserts every zero-PnL date in the 91-day Apr-Jun calendar,
  and performs date sign flips plus circular 3/7-day block resampling
  (`market_prior_weather_correction.py:431-496`;
  `audit_h9_observation_nowcast_corrected.py:127-177`).
- Limits remain: the sign-flip test assumes symmetric date-level PnL; its
  reported confidence interval resamples dates independently rather than in
  blocks; four signal/station variants and three inferential summaries were
  examined without multiplicity control; and the corrected variants are
  post-hoc. These p-values are diagnostic, not pre-registered confirmatory
  tests.

No H9-specific automated test file exists. The directly imported fee and
inference helpers are also not covered by an H9 regression test.

## Minimal Repaired Pre-Registration

1. **Development only:** rebuild H9 on non-holdout core-city dates using the
   exact contract station and NWS local-standard reporting day. Use one fixed
   checkpoint, one bracket at most per station-date, one frozen margin/price
   rule, and no city exclusions. Hash the code, station/rule manifest, and raw
   development inputs before registration.
2. **Causal inputs:** prospectively log raw observation payloads with both
   `valid_time_utc` and local `received_at_utc`. Log the exact NOAA-native HRRR
   run, init time, object publication/availability time, retrieval time, and
   hash. The forecast feature is the maximum forecast temperature over the
   remaining NWS reporting day; only objects received before the decision are
   eligible.
3. **Execution:** compute the signal only after all eligible inputs are
   received. At a fixed lag (for example 30 seconds), submit one-contract FOK
   at the contemporaneous YES ask and record order, fill, fee, and exchange
   timestamps. If no live fill is made, label the result an executable-quote
   shadow study, not a trading result. Missing/stale inputs mean no trade.
4. **Outcome:** archive each contract's rules and final named NWS Climate
   Report. Use Kalshi's settled result as PnL truth and ACIS only as a
   discrepancy check.
5. **Untouched test:** use the first 90 consecutive event dates after the
   registration timestamp. Include every zero-trade date, forbid retuning,
   exclusions, optional stopping, and checkpoint/city subgroup claims. Fewer
   than 50 actual fills is pre-declared inconclusive.
6. **One primary test:** aggregate net realized PnL across all stations by
   event date. Pass only if total net PnL is positive and a one-sided,
   studentized 7-day moving-block bootstrap rejects mean daily PnL <= 0 at
   alpha 0.05; report a block-bootstrap 95% CI and all operational failures.

This is the smallest experiment that can distinguish a weather-information
edge from timestamp stitching, prior-day observations, and unfillable candle
quotes. No NBM or geographic holdout is needed for this prospective test.

## Files Audited

- `reports/research/h9_observation_nowcast/{research_brief.md,source_register.md,analysis_report.md,h9_results_summary.json,h9_trades.csv,h9_nowcast_dataset.csv}`
- `reports/research/h9_observation_nowcast/corrected_forensic_audit/*`
- `scripts/research/{h9_observation_nowcast.py,audit_h9_observation_nowcast_corrected.py,market_prior_weather_correction.py,h2_asos_observation_lag.py}`
- `scripts/data/{collect_weather_ensemble.py,merge_kalshi_ensemble.py,collect_acis_weather.py}`
- Directly referenced ASOS, merged-candle, ensemble-hourly, and ACIS CSV schemas
