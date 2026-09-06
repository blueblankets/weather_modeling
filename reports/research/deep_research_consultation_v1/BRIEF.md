# Research consultation: improving a point-in-time daily-high weather model

Prepared 2026-09-06. Project evidence snapshot: commit
`a63375f1038fec3bf59e267579507a270147c349` on `main`.

## Your assignment

Act as an independent research adviser. Investigate which changes are most
likely to improve a daily-maximum temperature probability model, and recommend
a small, discriminating experiment sequence. The immediate question is whether
replacing the current forecast inputs with our geographic-v2 collection is a
useful accuracy intervention or mainly an improvement in evaluation integrity.
The deeper objective is to reproduce any legitimate advantage of an older,
simpler rolling-ridge model without hindsight.

The user is skeptical that geographic v2 alone would improve performance much.
Treat that as a hypothesis to challenge, not a conclusion to endorse. The
current coding agent has not established the cause of the performance gap.
Do not assume timestamps, model complexity, or adding more weather models are
the answer. We want evidence, alternatives, and tests that distinguish them.

You are being consulted separately from the coding agent. Conduct the research
in your own session; ask the coding agent questions through the user. Do not
assume you can access its computer, local data, or this conversation. Ask for
specific excerpts or artifacts when needed. The coding agent can inspect the
repository and supply evidence; it is not doing this deep research in parallel.

## Product and research goals

The eventual product estimates probabilities for Kalshi daily-high temperature
contracts at exact settlement stations. The current research target is the
distribution of the station's final daily maximum, including updates as the
day unfolds. The immediate comparison is at **05:00 station-local time**.
Intraday updating is a related, distinct objective.

We want better center accuracy, reliable probabilities, and an evaluation that
could have been reproduced with information available at decision time. The
ultimate market application does not make a weather-score improvement evidence
of trading edge or profitability. Weather fitting and model selection must not
use market prices or payouts.

Success for this consultation is a defensible choice of the next experiment,
its identifying assumptions, and the evidence that would change that choice.
A generic survey of weather forecasting or an ambitious platform rewrite is
not sufficient. No target percentage improvement has been established; do not
invent an expected effect size.

## Important naming distinction

**V5 is the statistical probability model. V6 is a forecast-data adapter.**
They are not successive versions of one statistical model. **Geographic v2**
is a separate NOAA-native collection and previously frozen geographic research
workflow. Its collected weather records can be considered as inputs to a new,
explicitly specified experiment; that does not mean its original experiment
has passed all gates.

## Current V5 model and evaluation

V5 starts from:

`base = max(max_temperature_observed_so_far, consensus_remaining_forecast_max)`

It fits a station-specific, date-weighted ridge correction to the final daily
maximum minus this base. The corrected center is floored at the maximum already
observed; the residual correction is clipped to [-8, +8] degrees Fahrenheit.
Each training event date has total weight one.

Features include HRRR, GFS, and GEFS departures from the base; GEFS spread;
model disagreement; current temperature relative to the observed maximum;
time near/since that maximum; recent temperature slopes; dewpoint depression;
HRRR supplemental wind/cloud; solar elevation; local time; and source-missing
indicators. Training-fold medians and explicit indicators handle permitted
feature missingness. These do not authorize fabricating missing raw records.

V5 produces logistic threshold-survival probabilities and has a subsequent
conditional-width extension. The location configuration declares ridge alphas
[0.1, 1, 10, 100, 1000], initial training of 120 event dates, 30 calibration
dates, a two-date label embargo, and 30 test dates per fold. Preprocessing is
training-only; model/width selection uses calibration data. The implemented
score is a discrete survival-grid approximation to CRPS on integer thresholds
40 through 110 degrees Fahrenheit. Ask for code before assuming equivalence
to an unbounded continuous CRPS or assuming tail treatment is harmless.

The eight stations are KATL, KAUS, KBOS, KDEN, KLAX, KMSY, KPHX, and KSEA.
Existing training views cover approximately September 2025 through June 2026.
Those dates and stations have already been examined in prior research.

Verified retrospective reports say:

- V5 location correction: 44,367 held-out intraday decisions, 840
  station-dates, eight stations, 28 chronological folds. Equal-station,
  equal-date CRPS difference versus the strong operator-aware baseline is
  **-0.338974°F**, with reported 95% interval **[-0.373002, -0.305706]°F**.
  All eight station point estimates improve.
- Conditional width holds V5 centers fixed and improves CRPS by another
  **-0.016196°F**, with reported 95% interval
  **[-0.021306, -0.011198]°F**. This is a small refinement.
- These are retrospective engineering results using non-authoritative ACIS
  weather-proxy labels. Source timing limitations below qualify causal claims.
  They are not pristine confirmation or market-profitability evidence.

Lower MAE and CRPS are better. Reported intervals describe the project's
existing analyses; their statistical adequacy is open to your critique.

## Why we are reconsidering the design

A retained legacy model directly predicts daily highs using GFS, ICON, GEM,
ECMWF, and HRRR daily-high forecasts. It uses a 120-calendar-day rolling window
and daily refitting. Its stored point predictions were converted to logistic
distributions with scales selected from earlier calibration dates separately
by station/fold; centers were not refitted in the comparison.

On **647 exactly matched held-out station-dates across six stations at 05:00
local**, the existing report gives:

| Metric | V5 conditional width | Legacy rolling ridge |
| --- | ---: | ---: |
| CRPS | 1.2174°F | 0.8229°F |
| Center MAE | 1.6238°F | 1.0513°F |

V5-minus-ridge CRPS is **+0.3946°F**, reported station-stratified date-bootstrap
95% interval **[+0.2855, +0.4963]°F**. All six station point estimates favor the
ridge: KATL, KBOS, KDEN, KLAX, KPHX, KSEA. These metrics have a different
decision-time/sample definition from the all-intraday V5 results above.

**The legacy result is not an accepted causal benchmark.** Its GFS, ICON, GEM,
and ECMWF daily maxima were backfilled through Open-Meteo's historical archive
by target-date range without retaining exact initialization and availability
identities. The project audit classifies the relevant legacy corpus as 100%
temporally unverifiable. That does not prove that its numerical values leaked
future information. It prevents claiming the inputs existed at 05:00.

Candidate explanations include forecast-family diversity, direct daily-high
targeting, recent-bias adaptation, one-row-per-date training, different runs or
horizons, sample/label differences, and late or revised legacy information.
The comparison does not isolate any of these explanations.

## What V6 availability assumptions actually mean

V6 has exact run initialization and valid times for its configured inputs.
Its availability field is computed as initialization plus a configured delay:

| Collection | Configured delay |
| --- | ---: |
| HRRR temperature and supplemental | 45 minutes |
| GFS/GDEX | 210 minutes |
| GEFS operational | 240 minutes |

Rows explicitly carry `availability_certified=false` and
`availability_method=configured_delay_assumption`; the certified timestamp
field is empty. This is uncertainty about historical availability, not invented
temperature values or unknown run identities.

The adapter reads separate HRRR Zarr/every-cycle, GFS/GDEX, and GEFS sources.
It has no connection to geographic v2. Geographic source timestamps cannot
simply be attached to V6 rows because the source products and selected runs
often differ.

A recent audit of eight bound training views found 1,949 retained exact-05:00
station-dates; 1,945 have all three temperature families. In **1,722 of 1,949
HRRR selections**, the last forecast valid time is before the final local-day
hour. This is a horizon diagnostic, not proof that the true peak was omitted
or that those predictions are wrong. Missing the last hour can matter little
when the maximum occurs earlier; quantify rather than assume the effect.

## What geographic v2 actually contains

An independently audited local NOAA-native attempt covers 20 stations and
2025-09-01 through 2026-06-30. The bounded readiness audit examined the eight
V5 stations and **HRRR/GFS only**, selecting at exact 05:00 local.

It retains NOAA GRIB and index Last-Modified timestamps, ETags, retrieval times,
byte-range evidence, source hashes, run identities, and hourly valid times.
These are recorded source metadata, not configured delay assumptions. However,
Last-Modified is not contemporaneous receipt proof or automatically proof of
first historical public availability. Archive overwrites, metadata semantics,
and source identity deserve explicit assessment.

The declared candidate rule uses four extended runs per station/date/family
from 00/06/12/18 UTC cycles. Eligibility requires a complete local-day hourly
trajectory and maximum GRIB/index Last-Modified across that trajectory no later
than 15 minutes before the decision. The latest eligible initialization wins.

Verified bounded results:

- All 42 source-manifest files hash-match.
- Eight target snapshot files contain 465,360 rows.
- **4,848 of 4,848 station/date/family selections** are available under that
  rule: eight stations × 303 dates × two families.
- **116,352 selected hourly records** match the original source identities.
  Day lengths correctly account for 23-, 24-, and 25-hour DST days.
- At the 1,949 shared V6 decisions, GFS initialization matches in 1,144 cases
  (1,945 V6 GFS runs are nonmissing); HRRR initialization matches in zero.
  Thus replacing inputs changes more than timestamp bookkeeping.
- Globally, the original attempt has 48,475 complete of 48,480 unique jobs.
  Five unresolved jobs preserve `dataset_complete=false`; they do not prevent
  complete selected coverage for this eight-station subset.
- The original workflow requires a fresh live source recheck before evaluation.
  This offline audit did not perform it. The original full-experiment NO-GO
  remains. Distinguish necessary scientific evidence from that existing
  operational gate; do not silently waive either.

No model has yet been trained or scored using these newly qualified daily
selections. The coding agent initially generalized the V6 timing issue to the
whole project, then corrected that mistake after inspecting geographic v2.
Do not repeat the claim that the project has no recorded source timestamps.

## Longer-history resources and limits

The V6 adapter completed and independently verified 96 months, July 2018 through
June 2026; immutable outputs are available locally. Completion of an adapter
does not establish certified historical publication or a finished causal panel.

Full-history ACIS daily maxima have now been collected: 20 stations × 2,922
dates = 58,440 rows, comprising 58,424 valid values and 16 explicit missing
values. Collection identity and raw artifacts were independently checked.
Current retrieval timestamps do not establish historical label availability
or prove that these are unrevised historical vintages. ACIS remains a weather
proxy rather than an authoritative Kalshi settlement label.

Do not assume a complete full-history observation panel or exact historical
ICON/GEM/ECMWF availability has already been recovered. A rolling-versus-
expanding three-family experiment draft exists but was deferred before model
execution after the geographic-v2 discovery. No new performance result exists.

## Questions to research and answer

1. **Explain and rank the plausible causes of the legacy/V5 gap.** Separate
   direct local evidence, external research, and conjecture. Identify what
   would falsify each leading explanation. Is the legacy result informative
   enough to guide design despite its timing defect?
2. **Assess the value of geographic-v2 integration.** Separate timestamp
   evidence, forecast age, horizon completeness, source/grid differences,
   losing or retaining GEFS, and sample changes. Design a matched comparison
   that avoids bundling all of these into one unexplained treatment. Would a
   small diagnostic beat a large migration as the next use of effort?
3. **Assess rolling adaptation and model form.** Compare fixed rolling,
   expanding, and justified decay approaches; direct daily-high versus
   consensus-residual prediction; station-specific versus partial pooling;
   and daily versus mixed-intraday training. Address seasonal bias, NWP
   upgrades, effective sample size, and what can be learned from ten months.
4. **Assess additional forecast information.** Review primary evidence for
   multi-model postprocessing and the likely value of ICON/GEM/ECMWF, ensemble
   information, or NBM relative to existing HRRR/GFS/GEFS. Verify historical
   run/lead/availability access and current restrictions before recommending
   expensive collection. Model diversity alone does not guarantee new skill.
5. **Assess probability and target design.** Examine center versus width
   contributions, observed-maximum constraints, temporal aggregation and peak
   timing, discretization/tails, calibration, observation measurement issues,
   local civil day versus settlement-day definitions, and ACIS/settlement
   mismatch. Do not assume a weather-source hourly maximum equals a reported
   daily extreme.
6. **Recommend an evaluation design.** Use whole-date splits, training-label
   availability, calibration isolation, matched samples, equal station
   weighting, and uncertainty that addresses serial and cross-station weather
   dependence. Critique the existing bootstrap and repeated research exposure.
   Explain what retrospective engineering can establish and what requires
   prospective or otherwise genuinely untouched confirmation.

## Requested output and interaction

Start by summarizing the decision and sending at most five high-value questions
to the coding agent. Ask for specific code, feature definitions, row-level
diagnostics, or source examples; explain which uncertainty each would resolve.
Avoid requests to upload the entire repository. Continue independent literature
research while questions are pending when useful.

Produce an evidence-backed recommendation with:

- A direct assessment of the user's skepticism, including the strongest
  contrary argument and explicit uncertainty.
- A ranked hypothesis table: supporting evidence, conflicting evidence,
  missing evidence, confidence, and the cheapest discriminating test.
- A staged sequence of two or three bounded experiments, with the first
  specified well enough for the lead to turn into a frozen implementation
  contract. State inputs, comparators, sample, split/calibration/label rules,
  metrics, dependencies, uncertainty procedure, advancement criterion, and
  interpretations of both success and failure. Recommend and justify a
  practical-effect criterion rather than inventing one as an existing rule.
- A distinction between required correctness repairs and optional accuracy
  improvements. Do not let engineering audits substitute for testing skill.
- A short list of additional data worth acquiring, only where the expected
  information gain and historical availability can be defended.
- Primary-source citations and a clear list of unresolved project-specific
  questions. Explicitly label recommendations based on inference.

Do not fit models, change the repository, weaken gates, initiate paid jobs, or
infer profitability. The lead coding agent will own experiment freezing and
implementation. Its workflow uses one bounded Luna Max worker when appropriate,
waits for completion, independently audits results, fixes errors, and reports
back to the user. Your role is independent research judgment.

## Evidence access and questions for the coding agent

Repository: https://github.com/blueblankets/kalshi_weather_agent_loops

The paths below are repository-relative. If access is unavailable, ask the
coding agent for their contents. Raw bulk data may be local and ignored by Git.
Prefer the recent specific reports over older status paragraphs in WORKFLOW.

| Evidence | Paths |
| --- | --- |
| Current project status | `WORKFLOW.md` |
| V5 location specification and results | `configs/intraday_probability_model_v5_operator_residual.json`; `reports/research/intraday_probability_model_v5_operator_residual/REPORT.md` |
| Conditional-width results | `reports/research/intraday_probability_model_v5_conditional_width/REPORT.md` |
| Exact legacy comparison | `reports/research/intraday_probability_v5_vs_legacy_rolling_ridge/REPORT.md`; companion `metrics.json` |
| Legacy timing audit | `scripts/research/audit_legacy_forecast_leakage.py`; `reports/research/data_leakage_audit/legacy_forecast_leakage.json` |
| V6 source contract and availability calculation | `configs/intraday_probability_forecast_adapter_v6.json`; `scripts/research/forecast_adapter_v6/payload.py`, especially `_common_row` |
| V6 decision-source/horizon audit | `reports/research/causal_rolling_source_readiness_v1/REPORT.md`; companion `audit.json` and `selected_source_lineage.csv.gz` |
| Geographic-v2 audit and acceptance | `reports/research/geographic_v2_timestamp_readiness_v1/AUDIT.md`, `REPORT.md`, `TASK.md`, `manifest.json`, `validation.json` |
| Geographic-v2 row evidence | Same directory: `selected_daily_forecasts.csv.gz`, `selected_source_rows.csv.gz`, `candidate_ledger.csv.gz` |
| Original geographic-v2 policy | `configs/geographic_rich_native_transfer_v2.json`; `reports/research/geographic_rich_native_transfer_v2/LOCK.md` |
| Completed ACIS collection | `reports/research/intraday_daily_outcomes_full_history_v1/REPORT.md` |

Geographic source manifest SHA-256:
`f765ab159e2a47362345232a543d75e961af334c0548fae8c57cf4fb6ca718ab`.
V6 selected-source lineage gzip SHA-256:
`6c89c04fba924e927aabffd673e37578ef04304b8edef036975debb7b5a688dc`.
These identify the audited inputs; do not imply you independently checked
their bytes unless you actually obtain and verify the artifacts.
