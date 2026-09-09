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

## 2. Report-Aware Settlement-State Modeling (ACTIVE, HIGH PRIORITY)

### Direction recorded 2026-09-09

The current model is substantially more aware of numerical forecasts and
temperature trajectories than it is of the official observation/report stream
that progressively reveals the eventual settlement value. Add a causal,
report-aware settlement-state layer before spending heavily on generic weather
variables or undirected model expansion.

This direction came from the Wethr education material, especially its treatment
of routine and special observations, six-hour and 24-hour extrema, Daily Summary
Messages (DSMs), Climatological Reports (CLIs), rounded-temperature blind spots,
and the distinction between the latest known high and the time through which
that high is valid. Wethr is a useful secondary description of trader-visible
information, not the authority for settlement or ASOS semantics. Confirm every
implemented rule against primary NWS/NOAA documentation and the exact Kalshi
contract before freezing it.

Primary leads:

- Wethr chart guide: <https://wethr.net/edu/wethr-chart>
- Wethr temperature guide: <https://wethr.net/edu/the-temperature>
- Wethr market-bot guide: <https://wethr.net/edu/market-bots>
- Wethr city/report schedules: <https://wethr.net/edu/city-resources>
- Wethr market-resolution guide: <https://wethr.net/market-resolution>
- NWS ASOS reporting documentation:
  <https://www.weather.gov/asos/InformationReporting.html>
- NWS explanation of ASOS temperature/extrema measurement:
  <https://www.weather.gov/lox/asostemperature>
- IEM METAR/ASOS archive documentation:
  <https://mesonet.agron.iastate.edu/info/datasets/metar.html>
- IEM scriptable ASOS download service:
  <https://mesonet.agron.iastate.edu/request/download.phtml>
- IEM one-minute ASOS archive:
  <https://mesonet.agron.iastate.edu/request/asos/1min.phtml>

### Operational OMO access correction (2026-09-09)

Do **not** repeat the blanket claim that one-minute ASOS observations are
unavailable in real time. Wethr visibly provides a one-minute KLAX stream and
documents that OMO already updates its real-time high/low calculation. Wethr
also says raw OMO is not yet exposed through its REST Observations API and
describes specialized FAA/ASOS telephone access used by OMO bots. These facts
show that operational access exists, while also showing that ordinary public
web, paid Wethr, MADIS, and specialized FAA/ASOS access are different access
classes with potentially different first-visible times.

The user's KLAX example showed an approximately three-minute countdown on the
free display. Treat that as Wethr free-tier withholding, not as upstream source
latency. The displayed Fahrenheit value was an exact whole-Celsius conversion,
consistent with Wethr's precision warning; it must not be confused with an
unrounded internal ASOS Fahrenheit climate value.

The NCEI Page-2 archive may represent the same underlying one-minute process,
but archive timestamp/value parity, revision behavior, and live first-arrival
parity remain unproven. Accordingly, the existing `observation + 15 minutes`
policy remains an assumption: it may be too late relative to specialist market
participants, but it is not automatically leakage. See
`reports/research/operational_omo_access_correction_v1/NOTE.md` for sources,
required fields, the prospective MADIS/Wethr/NCEI comparison, and the
source-admission rule.

### Why this is distinct from another weather feature

Official reports do two different jobs and must be modeled separately:

1. **Settlement-state evidence:** precise observations, six-hour extrema, DSMs,
   and certain CLI products can reveal temperature extrema that do not appear in
   the rounded public five-minute series. These inputs update the probability
   distribution of the settlement high.
2. **Market/execution timing:** time until the next scheduled report and the
   arrival of a bot-sensitive release can affect whether to trade now or wait.
   These belong in an execution or market-response layer, not in the physical
   weather model.

Do not equate an archive timestamp with historical first availability without
evidence. Preserve observation time, product issue time, receipt/retrieval time,
source identity, raw message bytes, corrections, and parser version separately.

### Candidate causal features

Build an event stream first, then materialize state as of every actual decision
timestamp. Candidate fields include:

- report type: routine METAR, SPECI, six-hour/24-hour extrema report, DSM, CLI,
  or correction;
- latest precise temperature and source, retaining the raw T-group precision
  where present;
- `observed_temp_lower_f` and `observed_temp_upper_f` rather than inventing a
  point value from a whole-C/whole-F rounded report;
- time since the most recent routine and special observation, recent SPECI
  counts, temperature change, and forecast-relative surprise;
- latest six-hour maximum/minimum, exact coverage interval, report age, and a
  flag for whether the entire interval lies inside the fixed-LST settlement day;
- latest 24-hour extrema with the portion outside the settlement day represented
  explicitly rather than silently attributed to the current day;
- latest DSM high/low, issue time, correction status, change from the prior
  report, and the report's valid-through timestamp;
- a probabilistic reported-high interval and unresolved-blind-spot state;
- trajectory summaries from the one/five-minute observation curve: distance
  below the running high, duration and density near the high, plateau length,
  reversals, acceleration, new-high count, and divergence from the selected
  forecast path;
- source/missingness indicators for every report family.

The earlier settlement-bound audit remains controlling: raw observed maxima and
simple adjusted floors are not guaranteed to match settlement. Report-aware
features must update a distribution and expose uncertainty. Do not impose an
absorbing hard lower bound unless exact contract-specific evidence proves it.

### Data-feasibility plan

1. **High feasibility:** acquire historical raw routine METAR and SPECI reports,
   report types, encoded remarks, and precision groups from NOAA/IEM. Confirm
   station mapping and sample coverage across early, middle, and late history.
2. **Medium-high feasibility:** parse six-hour and 24-hour extrema from raw
   reports. Audit station-specific schedules and missing/correction behavior.
3. **Highest value but uncertain historical coverage:** locate complete
   issue-by-issue DSM history with defensible availability timestamps. Audit NWS,
   NOAA/NCEI, IEM, and existing project/cloud holdings before building a bulk
   collector. Do not assume a recent product feed is a 2018-2026 archive.
4. **Labels and revision audit:** use CLI products for authoritative label and
   correction analysis. A final CLI is not a pre-settlement model feature;
   include an intraday/preliminary CLI only when its exact issue/receipt time
   proves it was available while the contract was tradable.
5. A Wethr subscription is not required to begin the report-mechanics parser,
   but Wethr is a relevant competing information surface and cannot be omitted
   from latency research. Use the user's MADIS credentials for a concurrent
   receipt study and compare MADIS, Wethr paid/free visibility, ordinary public
   reports, and the later NCEI Page-2 archive. Do not infer one access class's
   timing from another.

The availability audit must report exact station/date coverage, missingness,
duplicate/correction behavior, sample raw messages, timing semantics, expected
volume and runtime, and whether each source supports causal historical research,
live operation only, or neither.

### Experiment sequence and promotion gate

1. Complete the bounded source/availability audit before bulk collection.
2. Implement a resumable, immutable raw-report collector with terminal
   validation and interruption/resume live-smoke tests.
3. Build a causal event-state materializer at every real decision timestamp,
   with fixed-LST settlement windows and no forward fill across unknown receipt
   time.
4. Freeze a narrow comparison of corrected V5 against corrected V5 plus the
   report-state family. Keep this separate from the richer trajectory-feature
   experiment so attribution remains possible.
5. Evaluate the full temperature distribution using paired CRPS, station/date
   clustered uncertainty, calibration, bracket-level diagnostics, temporal and
   geographic consistency, missing-source sensitivity, and explicit leakage
   checks. Market PnL is secondary and requires contemporaneous executable
   quotes and fees.
6. Only after weather-value is established, test a separate execution layer for
   report-release timing, market repricing, and adverse selection.

Advance the family only if it improves the predeclared primary distributional
metric without relying on one station, one report type, or a leaky availability
assumption. Preserve useful station-specific heterogeneity as a hypothesis for
a later station-aware model; do not select stations after opening evaluation
outcomes.

### Relative priority

This direction currently outranks blindly adding more raw humidity, cloud,
pressure, or forecast families because it represents decision-time information
that the market actually receives and the current model largely omits. Observed
dewpoint/wind residuals and additional forecast models remain valid independent
directions, but do not bundle them into the first report-state experiment.

Yesterday overlays and five-day time-of-day envelopes are cheap later features,
but are mostly transformations of observation history and rank below precise
report identity, extrema coverage, and DSM state. Current Wethr model-ingest lag
tables may inform live polling, but are not historical publication receipts and
must not be used to certify old forecast availability.

---

## 3. Weather Modeling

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

## 4. Market Making

LOWT inside-spread shows +$0.425/trade, 82.3% WR from 147 observations.
KXHIGH is structurally limited by the 100bps spread barrier. Adverse
selection risk resolved (v89). Phase 2 (live tiny) awaits user
authorization.

See `strategies/market_making/` for full details.

---

## Priority Order

1. **Report-aware intraday settlement state** — audit and materialize the exact
   official report stream, while keeping settlement evidence separate from
   report-release execution timing.
2. **Intraday trading** — build a causally valid observation/forecast update
   policy while T-24 replication is rerun in parallel.
3. **Unified integration** — integrate only components that survive native,
   executable validation.
4. **Market making (LOWT)** — deployment-ready, awaiting auth.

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
