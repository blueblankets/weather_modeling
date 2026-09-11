# Broad recovered-candle LAV versus Kalshi benchmark V2

## Result

The two-date V1 conclusion was a coverage-selection error. Under the frozen V2
rule, the primary comparison contains **31,412 decisions from all 840
station-dates and all eight stations**. Kalshi materially outperforms both
weather variants.

Primary: +30-minute LAV assumption, first complete six-contract Kalshi state
at or after the weather decision, capped at 15 minutes; decisions averaged
within station-date and stations weighted equally.

| Forecast | RPS | Winning-bracket probability | Correct top bracket | Log loss | Entropy |
|---|---:|---:|---:|---:|---:|
| C0 weather | 0.09763 | 35.3% | 43.2% | 1.316 | 1.169 |
| C1 with LAV | 0.09592 | 35.9% | 43.9% | 1.301 | 1.152 |
| Kalshi midpoint | **0.05654** | **54.3%** | **65.9%** | **0.818** | **0.909** |

Kalshi lowers RPS by **41.1%** relative to C1. The paired C1-minus-Kalshi RPS
gap is **+0.03938**, with a station-stratified station-date bootstrap 95%
interval of **+0.03512 to +0.04379**. Kalshi has lower RPS on 69.6% of
individual decisions and on 659/840 (78.5%) station-dates.

C1 does improve on C0, but only modestly: the RPS change is **-0.00170**
(95% interval **-0.00262 to -0.00078**), a 1.7% reduction. C1 beats C0 on
50.9% of rows and 59.0% of station-dates. LAV is useful incremental
information, not an explanation for most of the market gap.

## Coverage and matching

The recovered ZIP was not counted as a second dataset. Only the eight extracted
CSV files corresponding to the frozen weather stations were read.

| Match | Decisions per lag | Coverage | Station-dates | Stations |
|---|---:|---:|---:|---:|
| Exact same minute | 10,652 | 24.0% | 755 | 8 |
| Forward complete, <=15m (primary) | 31,412 | 70.8% | 840 | 8 |
| Forward complete, <=60m (expanded) | 40,762 | 91.9% | 840 | 8 |

For a decision at `t`, the matcher finds the earliest future time `s` when all
six contracts have appeared since `t`, then uses each contract's latest quote
in `[t,s]`. No pre-decision quote, interpolation, partial ladder, trade price,
or settlement field can affect matching. The primary completion delay has a
median of two minutes and mean of 3.47 minutes. The selected six quotes are
usually synchronous: median timestamp spread is zero minutes and the 75th
percentile is one minute.

## What the broader evidence reveals

### 1. Late-day state assimilation is the largest deficiency

| Local decision time | C1 RPS | Kalshi RPS | Kalshi reduction | C1 win prob. | Kalshi win prob. |
|---|---:|---:|---:|---:|---:|
| Before 08:00 | 0.11464 | 0.08312 | 27.5% | 32.6% | 38.3% |
| 08:00–10:00 | 0.11065 | 0.08079 | 27.0% | 33.6% | 40.1% |
| 10:00–12:00 | 0.10103 | 0.07284 | 27.9% | 35.2% | 43.3% |
| 12:00–14:00 | 0.08645 | 0.05626 | 34.9% | 37.2% | 51.4% |
| 14:00 or later | 0.08018 | **0.02141** | **73.3%** | 38.3% | **78.1%** |

The weather model's center MAE improves from about 1.67°F before 08:00 to
0.98°F after 14:00, but its average C1 scale is essentially unchanged
(0.964°F versus 0.966°F). Its entropy contracts only from 1.174 to 1.126.
Kalshi entropy contracts from 1.217 to 0.486. The model learns the center as
the day progresses but does not translate the shrinking remaining heating
window and observed settlement state into sharply concentrated bracket odds.

This makes intraday OMO/METAR/SPECI observations, six-hour extrema, current-high
precision bounds, report timing/revisions, and trajectory state the highest
priority repair.

### 2. There is also a real early-information deficit

Kalshi already lowers RPS by 27–28% before noon, when settlement-state
information is less complete. Therefore the failure is not exclusively a
late-day observation problem. The early gap is consistent with better forecast
inputs, better station-specific forecast weighting, or information absent from
the frozen weather feature set. The next diagnosis should benchmark early-only
errors against causal NBM/MOS/HRRR-style inputs and examine station-specific
bias, without using market prices as model inputs.

### 3. The distribution family imposes a confidence ceiling

Interior contracts contain two integer temperatures and account for 84.6% of
primary rows. Given the fitted logistic scale, even a perfectly centered C1
forecast can assign only about **50.0% on average** to the correct interior
bracket. Kalshi's winning probability exceeds that mathematical C1 ceiling on
48.6% of all interior rows and 83.9% of late interior rows.

This is a structural clue: updating the center alone cannot reproduce the
market's late confidence. The model needs time-varying dispersion and likely a
settlement-aware discrete distribution or mixture, rather than only a shifted
continuous location with a nearly static scale.

### 4. Center error matters, but it is not the whole gap

Even when C1's center is within 0.5°F of settlement, Kalshi RPS is 0.03475
versus C1's 0.04208, a 17.4% reduction. Kalshi assigns the winner 63.6% versus
C1's 47.5%. At center errors above 2°F, the gap grows sharply: 0.08752 versus
0.18321. This separates two repair targets:

- better centers, especially in bad station/regime tails;
- better conditional uncertainty and bracket shape even when the center is
  already accurate.

### 5. The weakness is broad, but station-specific

Kalshi has lower RPS at every station. The C1-minus-market gap ranges from
0.02099 at KSEA to 0.07270 at KMSY. KMSY also has a +1.18°F C1 center bias.
LAV improves C0 strongly enough to be visible at KATL, KLAX, KSEA, and KDEN,
but is nearly neutral at KBOS and KMSY and makes KPHX worse (C1 RPS 0.09145
versus C0 0.08923). A single generic LAV treatment is therefore unlikely to be
adequate; station-level calibration and interaction diagnostics are warranted.

### 6. The result is not created by the relaxed matcher

On the 10,652 exact-same-minute rows, C1 RPS is 0.09294 and Kalshi RPS is
0.05719. The paired gap remains +0.03576 (95% interval +0.03068 to +0.04092).
Thus the up-to-15-minute future advantage enlarges the usable sample but is not
the main reason Kalshi wins.

The expanded <=60-minute result is also consistent: C1 RPS 0.09507 versus
Kalshi 0.05393. Market RPS improves from 0.05719 in exact matches to 0.03701 in
the >30–60-minute delay bin while weather RPS changes little. This pattern is
compatible with rapid market assimilation, but delay bins are selected and
time-of-day confounded, so it is not a causal estimate of the value of waiting.

### 7. Quote normalization and labels do not explain the result

The raw six-midpoint sum averages 1.0206 (median 1.02), so separate binary
quotes are not exactly coherent probabilities and normalization is necessary.
Nevertheless, primary RPS is 0.05634 using normalized bids, 0.05654 using
midpoints, and 0.05707 using normalized asks. The conclusion is insensitive to
that spread choice. The frozen weather label and exact Kalshi payout identify
the same winning bracket on every included row.

## Interpretation

This is strong evidence that the current weather probability layer is missing
material information represented in Kalshi prices. It is not evidence that a
trade was available: Kalshi is intentionally observed after the weather
decision, and one-minute BBO candles cannot establish executable fills, depth,
or source-reaction timing.

The repair priority is:

1. add a causal intraday settlement-state layer and explicit remaining-heating
   dynamics;
2. make dispersion contract with time and state, using a discrete bracket-aware
   output distribution;
3. diagnose KMSY bias, KPHX's negative LAV increment, and KBOS's high scale;
4. isolate the early-only forecast-input gap;
5. validate prospectively with sequence-level market and weather-report capture
   before making any trading claim.

## Reproducibility

The protocol was sealed in local commit `3fafa09` before broad quote/outcome
scoring; `5915155` is the first score checkpoint. `FINAL_AUDIT.json` independently
recomputes every saved vector and score, all forward-time constraints, coverage,
primary aggregates, and the three primary bootstrap intervals; it passes.

`EXECUTABLE_VALUE` remains `NOT_TESTABLE_NO_SEQUENCE_LEVEL_BOOK`.
