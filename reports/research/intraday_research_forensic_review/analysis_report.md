# Intraday Research Forensic Review

## Decision

Do not conclude that intraday KXHIGH alpha is absent. The evidence rules out
one specific strategy: buy the early-to-T-8 maximum-drift bracket and sell it
at T-1 using executable top-of-book prices. That test lost $113.07 across
1,644 event trades and underperformed a random bracket comparator.

Several broader negative conclusions are not admissible because the studies
did not preserve weather-data availability, clock-time alignment, or
executable order prices. They should be rerun only under the rules below;
their existing positive PnL claims must not be used for deployment.

## What Holds Up

| Research branch | Finding that survives review | Scope |
|---|---|---|
| Executable drift backtest | Maximum early-to-T-8 drift, buy at T-8 ask and sell at T-1 bid: -$113.07, p=1.0 versus random eligible brackets | Rejects that directional drift rule only |
| Cross-bracket arbitrage | Historical merged files are not exhaustive partitions | Correctly remains untested, not rejected |
| ASOS spike rule | Its simple buy-YES rule is not positive even with an optimistic midpoint exit | Does not reject an availability-correct observation/settlement signal |

## Material Defects In Prior Work

### 1. ASOS valid time was treated as tradable availability

`h2_asos_observation_lag.py` uses IEM archive `valid_utc` as the observation
time at which a trade could occur. Its own source register states that the
IEM archive has about a 24-hour availability delay. The archive can reconstruct
weather history; it cannot establish when a trader could have received it.

Live one-minute ASOS must instead be recorded from an operational feed with a
receipt timestamp. MADIS explicitly distinguishes observation time from
real-time receipt time, and one-minute ASOS/OMO is not the same product as a
standard METAR. A future study must persist both timestamps and use receipt
time as the feature availability boundary.

### 2. The ASOS cross-correlation is not a clock-time lag test

The ASOS study joins one temperature observation to every active bracket, then
shifts arrays by rows. Adjacent rows are commonly different brackets at the
same minute, not adjacent minutes. Thus a reported `+15 minute` lag does not
mean fifteen wall-clock minutes. The study also uses `diff(10)` without first
requiring ten consecutive observation minutes, and it uses the same-minute
candle midpoint, which can include price formation after the observation.

The directional rule is internally inconsistent: it buys YES both when warming
approaches an interval bracket's lower boundary and when temperature has
already crossed above its upper boundary. Those cases have opposite fair-value
directions. Finally, its taker exit is midpoint rather than a bid.

### 3. Forecast-update studies shift rows, not hours

`intraday_model_update_price_adjustment.py` calls `group.shift(1)` and
`group.shift(6)` its one-hour and six-hour model deltas while operating on
one-minute merged rows. They are one- and six-row deltas. Its update times are
also assumed clock hours rather than verified model publication timestamps.
The input forecasts are legacy merged/Open-Meteo data without certified
as-of availability. Therefore neither a signed-response rejection nor an
update-volatility claim is a valid model-latency result.

### 4. Midday momentum and intraday exit studies are non-executable

`midday_momentum_final.py` prices every trade with a fixed one-cent spread,
not the contemporaneous bid and ask. `ev_pipeline_intraday_exit_analysis.py`
uses midpoint maker fills, a fixed half-spread, and can fall back to the final
available midpoint when the requested T-1 exit is missing. These methods can
rank interesting price paths, but cannot support the claimed dollar PnL or
the conclusion that an intraday exit is profitable.

### 5. Freshness and streaming-feature studies use approximate timing

`intraday_freshness_validation.py` defines T-24 with a fixed per-date 08:00
UTC approximation and lets the "fresh" forecast be the latest run overall.
It does not constrain that run to a chosen intraday decision timestamp.
`intraday_ml_streaming_features.py` uses the earlier hourly IFS/reanalysis
observation table rather than receipt-timestamped streaming observations.
Their negative results do not settle whether a live, as-of intraday nowcast
has alpha.

### 6. The v133 ML result is not a causal or executable intraday test

The v133 implementation has defects beyond its reanalysis-derived observation
table:

- `extract_streaming_features()` chooses the observation nearest to each
  decision time within plus or minus two hours. A record after the claimed
  decision time can therefore enter the feature vector. This is direct
  look-ahead leakage.
- It defines every settlement as `target + 8 hours`, rather than using the
  actual city and Kalshi contract close/settlement clock. Its reported T-8,
  T-4, and T-1 feature timing is consequently not event-time aligned.
- Its purported T-24 ensemble baseline is the daily maximum across all stored
  hourly ensemble rows. It does not select the run proven available at T-24,
  so later forecast information can enter the comparison baseline.
- The trade simulation maps temperatures into invented two-degree brackets,
  rather than the actual listed Kalshi intervals, contemporaneous executable
  bid/ask, fees, or an entry/exit/settlement PnL calculation. A bracket-choice
  change rate is not a trading result.
- The walk-forward output indexes `test_mask.index[j]` rather than the index
  of the j-th selected test row. This can attach predictions to the wrong
  event dates and contaminate its downstream date-based bracket analysis.

Accordingly, v133 may reject its particular sparse-observation Ridge recipe,
but it does not reject causal observation nowcasting or intraday ML. A valid
retest must use receipt-time-gated observations, only preceding values,
city/contract-specific clocks, certified model-run availability, event-date
walk-forward splits, and actual executable Kalshi prices and fees.

## Research Directions

### H8: Marginal EV Persistence (first priority)

Question: does the original T-24 ensemble-selected contract retain positive
incremental EV at T-23.5, T-22, T-18, T-12, T-9, and T-6?

Hold the original forecast and selected bracket fixed. At each checkpoint,
use the first contemporaneous ask for a new YES buy or bid for a new YES sell,
actual fees, and settlement. Report add/hold/reduce/exit separately. This
directly answers whether T-24 alpha decays gradually, disappears immediately,
or becomes stronger later. Use certified forecast availability for any feature
refresh and an event-date holdout; do not select a new bracket from later
price movement.

### H9: Event-Time Forecast Publication Latency

Collect native HRRR/GFS forecast values with source publication/Last-Modified
timestamps and Kalshi orderbook snapshots, orderbook deltas, and public trades.
For each verified publication event, compare the model-implied probability
change with the market distribution before and after the *availability* time.
Use 0-1, 1-5, and 5-15 minute horizons and actual bid/ask depth. This reruns
H1/H5 as a true latency study rather than an hourly-row comparison.

### H10: Observation-to-Settlement Nowcast

Replace the ASOS spike heuristic with a causal model of final settlement
temperature. Inputs must be station-matched, receipt-timestamped observations,
observed maximum-to-date, local solar time, wind, cloud, humidity, and fresh
HRRR. The target is the final Kalshi settlement source, not a generic airport
temperature. Trade only the residual between the nowcast distribution and the
executable Kalshi distribution. Test lower-boundary and upper-boundary cases
with opposite signs.

### H11: Exhaustive Cross-Bracket Distribution Checks

Archive complete event books, including every mutually exclusive interval and
tails, with bid/ask size and a snapshot sequence number. Test for locked or
near-locked violations after fees and for probability-mass inconsistencies
relative to a certified ensemble distribution. The prior no-result was caused
by incomplete bracket panels, so this is untested rather than failed.

### H12: Order-Flow State, Not Candle Momentum

Use the authenticated/public Kalshi WebSocket feeds to build event-time book
features: top-of-book depth, imbalance, cancellation rate, trade aggressor,
spread changes, and cross-bracket depth migration. Test short-horizon markouts
using executable bid/ask, with snapshots resynchronized regularly. This asks
whether price formation is predictable from liquidity state; it does not
assume weather data causes immediate midpoint movement.

### H13: Fair-Value-Gated Passive Execution

This is an execution overlay, not a new directional alpha. Quote only where
the certified T-24 or H8 reservation price remains positive after the current
book and exact fees. Record authenticated fills, fill probability, 5/30-minute
markouts, inventory, and settlement PnL. It can monetize persistent alpha but
must not be counted as intraday directional evidence.

## Non-Negotiable Rules For Future Agents

1. Every weather feature needs an availability timestamp, not only a valid time.
2. Every market feature needs a documented event timestamp and a clear candle
   open/close convention.
3. Rows are never minutes. Resample or join explicitly by clock timestamp.
4. Taker entry uses ask and taker exit uses bid. Passive fills require exchange
   fill records; a touched quote is not a fill.
5. Preserve all eligible events, including zero-bid exits and missing features.
6. Freeze the signal before its entry timestamp. Do not choose a winner using
   later price movement or substitute a terminal midpoint for a missing exit.
7. Report exploration and validation separately, using event-date holdouts and
   a predeclared test statistic.

## Primary Sources

- Kalshi executable drift test: `scripts/research/backtest_intraday_drift_executable.py`
- ASOS study: `scripts/research/h2_asos_observation_lag.py`
- Model update study: `scripts/research/intraday_model_update_price_adjustment.py`
- Midday momentum: `scripts/research/midday_momentum_final.py`
- Kalshi WebSocket orderbook documentation: https://docs.kalshi.com/websockets/orderbook-updates
- NOAA MADIS one-minute ASOS description: https://madis.ncep.noaa.gov/madis_OMO.shtml
- NOAA MADIS receipt-time documentation: https://madis-data.ncep.noaa.gov/sfcdump_help.html
