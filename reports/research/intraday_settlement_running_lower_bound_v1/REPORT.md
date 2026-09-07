# Settlement-Consistent Running Lower-Bound Audit V1

## Decision

**NO — the project does not currently have a nontrivial running-temperature
bound that is mathematically guaranteed to be consistent with Kalshi's final
daily-maximum settlement value.**

The existing V5 `max_temp_so_far_f` is invalid as an absorbing lower bound.  A
direct reproduction finds 7,497 held-out V5 decision rows, spanning 402
station-dates, where the running maximum is above the frozen ACIS target.  On
381 of those station-dates an exact captured Kalshi payout is available; every
one of those 381 payouts equals ACIS, and the V5 running maximum exceeds the
exact payout on 7,207 decision rows.  This establishes a genuine historical
settlement inconsistency, not merely disagreement between two weather-label
proxies.

The dominant problem is an **operator mismatch**.  V5 maximizes NCEI ASOS
Page-2 **one-minute average dry-bulb temperatures**, while the ASOS climate
system constructs daily extrema from the **running five-minute average** and
uses a **Local Standard Time** climate day.  V5 instead assigns observations to
an IANA civil-local date, which shifts the climate-day boundary by one hour
during daylight-saving time.  Source fallbacks and revisions add further
non-equivalence.

Two transformations have zero violations in this already-evaluated V5 window:
`max_temp_so_far_f - 4 F` and a diagnostic reconstruction that combines LST
alignment, Page-2 rolling-five-minute averaging, and the project's causal spike
QC.  **Neither is guaranteed.**  They are empirical observations on the frozen
period and must not be selected or justified by their post-hoc score.

Accordingly, this audit issues **no future frozen model-experiment
specification**.  Before an absorbing floor can be predeclared, the project
needs a causal source/operator contract that is proven to be the same operator
and version policy used by the specific market's settlement rule.

## Frozen evidence and reproduction

The audit reads the requested artifacts without modifying them:

- V5 predictions:
  `reports/research/intraday_probability_model_v5_operator_residual/predictions.csv.gz`
  — SHA-256
  `a2d2a9ab5fc3f9cea681508225f21270d857a640d265a592f642b72f710d6f95`.
- Dual targets:
  `data/processed/intraday_dual_target_labels_v1/dual_target_labels_2025-09-01_2026-06-30.csv.gz`
  — SHA-256
  `950fbfa73a78a5dec440f64b656ad8c06de5087bbaac7270fb0cacb57ee2af08`.
- Corrected panel index — SHA-256
  `0c34687cd6d50060c47c442934117d1fe617d422a17346bebdea6d44edc1f07b`.
- Captured market evidence is hash-bound in
  `configs/intraday_kalshi_settlement_rule_audit_v1.json:4-9`; the audit scans
  that raw 108.7 MB file only to recover exact rules for mismatch events.

The focused implementation is
`scripts/research/audit_intraday_settlement_running_lower_bound_v1.py` and the
regression tests are
`tests/test_intraday_settlement_running_lower_bound_v1.py`.  The script:

1. joins V5 predictions to the independently validated dual-target layer;
2. independently reconstructs the max-setting observation from each station's
   hash-bound observation stream and the frozen causal-QC rule;
3. records the source product, quality flag, timestamp, LST date, ACIS target,
   and exact payout when captured;
4. evaluates candidate transformations for **violations only**, without fitting
   or selecting a model;
5. applies the naive absorbing floor to the already-frozen V5 and comparator
   probabilities solely as a post-hoc diagnostic; and
6. scans the exact captured rule text for all exact-payout mismatch events.

`mismatches.csv` is the complete row-level answer to the requested mismatch
breakdown: station, date, decision time, magnitude, max-setting observation
type/quality, ACIS target, exact payout/status, max-setting timestamp, source
artifact identity, LST alignment, and diagnostic alternative extrema.

## Reproduced mismatch counts

V5 contains 44,367 held-out decision rows.  `max_temp_so_far_f` exceeds the
ACIS target on **7,497 rows / 402 station-dates**.

| Station | mismatch rows | mismatch dates | max excess | exact-payout mismatch dates | max-setting source | rows fixed by LST alignment |
|---|---:|---:|---:|---:|---|---:|
| KATL | 823 | 54 | 2 F | 54 | Page-2 | 57 |
| KAUS | 267 | 20 | 1 F | 11 | Page-2 | 27 |
| KBOS | 910 | 40 | 4 F | 40 | Page-2 | 334 |
| KDEN | 1,176 | 62 | 2 F | 62 | Page-2 | 162 |
| KLAX | 1,932 | 79 | 2 F | 79 | 1,856 Page-2; 76 LCD hourly | 0 |
| KMSY | 624 | 35 | 1 F | 23 | Page-2 | 0 |
| KPHX | 903 | 58 | 2 F | 58 | Page-2 | 0 |
| KSEA | 862 | 54 | 2 F | 54 | Page-2 | 225 |
| **Total** | **7,497** | **402** | **4 F** | **381** | **7,421 Page-2; 76 LCD** | **805** |

Magnitude by decision row:

| `max_temp_so_far_f - ACIS` | rows |
|---:|---:|
| 0.02 F | 17 |
| 0.06 F | 25 |
| 0.08 F | 34 |
| 1.00 F | 6,958 |
| 2.00 F | 353 |
| 3.00 F | 53 |
| 4.00 F | 57 |

The mismatch is already present at the first modeled decision time: 17 rows at
05:00 local.  It rises through the day and is present on 389 rows at 19:00
local.  The full 15-minute profile is in `summary.json`.

The dates that ever reach at least +2 F are:

- KATL: 2026-04-23 (+2), 2026-05-31 (+2).
- KBOS: 2026-03-23 (+2), 2026-05-18 (+4), 2026-05-28 (+3).
- KDEN: 2026-04-11 (+2), 2026-04-13 (+2), 2026-05-24 (+2).
- KLAX: 2026-04-25 (+2), 2026-06-25 (+2), 2026-06-28 (+2).
- KPHX: 2026-03-17 (+2), 2026-04-21 (+2), 2026-05-02 (+2),
  2026-06-02 (+2).
- KSEA: 2026-03-13 (+2).

KAUS and KMSY never exceed +1 F in this window.

## Exact payout check

The dual-target layer intentionally keeps ACIS and captured market payout
separate (`reports/research/intraday_dual_target_labels_v1/REPORT.md:25-33`).
Across the 402 mismatch dates, 381 have exact captured expiration values.  All
381 payouts equal their ACIS values.  Thus:

- exact-payout mismatch dates: **381**;
- V5 decision rows on those dates where raw max exceeds payout: **7,207**;
- maximum observed excess over exact payout: **4 F**.

The sole known ACIS-vs-Kalshi disagreement in the broader dual-target layer,
KLAX 2026-01-04, is not being used to manufacture this result.  That separate
case is a revision/version-policy example: Kalshi paid 63 F, ACIS later shows
62 F (`reports/research/intraday_kalshi_settlement_rule_audit_v1/REPORT.md:39-58`).

## How V5 constructs `max_temp_so_far_f`

The active observation-QC panels are rebuilt through
`scripts/research/rebuild_intraday_probability_panels_qc_v1.py:55-73,99-115`,
which delegates to `build_intraday_probability_panel_v2.py` with the frozen
causal observation-QC policy.

In `scripts/research/build_intraday_probability_panel_v2.py`:

- `:304-349` loads exact-station `temperature_2m` rows in degrees Fahrenheit,
  parses observation/availability timestamps, and assigns the event date with
  `observed.astimezone(station_tz).date()`;
- `:411-456` applies the causal isolated-spike confirmation policy;
- `:471-488` retains rows already observed and assumed available by the
  decision, then computes `max(value)` over every accepted observation from the
  start of that civil-local event date; and
- `:596-603` writes that value as `max_temp_so_far_f`.

The current-temperature staleness gate at `:497-504` does **not** expire the
running maximum.  Once an accepted high enters the day's state, it persists.

The QC rule itself is frozen in
`configs/intraday_observation_feature_qc_v1.json:3-10`: a value more than 5 F
from the median of at least three observations in the preceding ten minutes is
rejected unless an already-available observation within the next five minutes
is within 2 F.  This is project QC, not an assertion that it reproduces ASOS's
internal QC.

## What actually explains the mismatches

### 1. One-minute maximum versus the ASOS climate-extrema operator — dominant

For seven stations, the source is NCEI DSI-6406 ASOS Surface 1-Minute Page 2.
The bound producer manifest explicitly identifies the parsed element as
**“Average 1-minute dry bulb temperature”**; see for example
`reports/research/intraday_probability_model_v4_consensus/reserved/KDEN/OBSERVATION_NORMALIZATION_V1.json:1`.
The Page-2 parser reads the Fahrenheit field directly and writes it as a
temperature observation (`normalize_ncei_asos_page2_v2.py:90-159,247-326`).
There is no repo-side Celsius conversion for Page-2.

By contrast, the NWS ASOS User's Guide specifies that once each minute ASOS
computes a five-minute average from valid one-minute averages, rounds the
five-minute value to the nearest whole degree Fahrenheit, and uses the running
five-minute value to update hourly and calendar-day extrema.  The same guide
states that the calendar-day maximum/minimum are maintained each minute and
stored in the Daily Summary Product.

This distinction is visible in the data.  **All 7,421 integer-valued mismatch
rows are Page-2**, while no five-minute METAR fallback is the max-setting record
for a mismatch.  Reconstructing the documented rolling-five-minute operator
from the Page-2 one-minute values, while also using the correct LST day,
reduces 7,497 raw violations to **18**.  Those 18 all occur on the already-known
KLAX 2026-05-24 source anomaly.  Applying the project's frozen causal spike QC
before the diagnostic rolling-five-minute calculation reduces the observed
violation count to **zero on this evaluated period**, but that remains an
empirical approximation, not proof of operator identity.

One concrete example is KPHX 2026-06-02.  Page-2 rises through 103, 104, 105
and a one-minute 106 F at 23:04Z, then falls to 103/104/102.  V5 therefore locks
in 106 F, while the ACIS/Kalshi maximum is 104 F.  Around the 106 F minute, the
five-minute mean is about 104 F — exactly the kind of difference expected when
maximizing one-minute values instead of the ASOS running-five-minute climate
statistic.

### 2. Civil-local day versus Local Standard Time day — material

V5's event date is an IANA civil-local date.  During DST, local midnight is not
midnight Local Standard Time.  The ASOS User's Guide states that the Daily
Summary Message is valid for **00:00 through 23:59 LST** and warns that even the
near-midnight METAR “4” group can differ from the DSM because its transmission
normally occurs before 23:59 LST.

Among mismatch rows, **862** max-setting records belong to a different
recorded LST date than V5's event date.  Recomputing the running max on the LST
date eliminates **805** violations.  This mechanism explains the largest
historical gaps on several dates, including KBOS 2026-05-18 (+4 F): the V5
max-setting record is 23:24 LST on the previous ASOS climate day even though it
falls after midnight on the DST civil date used by the panel.

LST alignment alone is not sufficient: 6,692 violations remain, with a maximum
excess of 2 F.

### 3. METAR whole-C rounding is real, but it is not the explanation for the
integer V5 mismatches

Authoritative NWS guidance explains that ordinary five-minute ASOS reports can
be disseminated after whole-Celsius rounding and display 1–2 F away when
converted back to Fahrenheit.  Hourly/SPECI T-groups carry tenths Celsius and
retain more precision.

That generic warning must not be over-applied here.  The project's Page-2 path
does **not** decode a whole-C METAR temperature; it reads the Page-2 Fahrenheit
field directly.  KLAX's five-minute fallback parser specifically extracts the
METAR **T-group in tenths Celsius** and converts that to Fahrenheit
(`normalize_ncei_asos_temperature_fallback_v2.py:203-253`).  No five-minute
fallback row is the max-setting observation in the 7,497 mismatches.

Therefore METAR whole-C rounding does not explain the 1–4 F integer mismatch
population observed here.

### 4. LCD Celsius conversion explains only the tiny fractional overshoots

KLAX has an additional exact-station LCD fallback.  Its policy is explicit:
Page-2 first, then five-minute, then LCD hourly; no interpolation or cross-source
averaging (`configs/intraday_observation_lcd_fallback_v2_pilot.json:18-24`).
The LCD parser reads `HourlyDryBulbTemperature` in Celsius and converts to
Fahrenheit (`normalize_ncei_lcd_temperature_fallback_v2.py:189-220`).

Exactly **76** mismatch rows are `lcd_hourly` / `lcd_fm-15`, and they account
for every fractional excess: 0.02, 0.06, or 0.08 F.  Flooring to an integer
removes these fractional violations, but it leaves 7,421 Page-2 violations, so
integer flooring is not a safe solution.

### 5. Averaging/interpolation and station substitution are not hidden causes

The KLAX fallback manifests explicitly forbid cross-source averaging,
interpolation, and station substitution.  Page-2 values are retained at their
timestamps and fallbacks only fill absent timestamps.  Thus the mismatches are
not an artifact of averaging different stations or products inside the repo.

### 6. Revisions/version policy prevent a mathematical guarantee even if the
sensor operator is approximated well

The exact captured Kalshi rules name the NWS **Climatological Report (Daily)**
for all eight series.  However, only KATL, KBOS, KMSY, KPHX, and KSEA captured
secondary rules expose an explicit CLI code/WFO/location and tell traders to
use the latest version.  KAUS, KDEN, and KLAX do not contain that same explicit
link/revision instruction, so the other stations' version policy cannot be
silently imported (`intraday_kalshi_settlement_rule_audit_v1/REPORT.md:60-68`).

NWS itself describes CLI values as preliminary and subject to revision.  The
frozen KLAX 2026-01-04 timeline demonstrates an actual downward revision:
overnight CLILAX was 63 F, a later CCA changed it to 62 F, while Kalshi's
captured payout remained 63 F
(`intraday_kalshi_settlement_rule_audit_v1/KLAX_2026-01-04_CLI_TIMELINE_V1.json:17-57`).

That makes a generic proof of the form “I have observed X, therefore the later
settlement value must be at least X” invalid unless the observation is shown to
belong to the same settlement operator **and** the contract's version/as-of
policy prevents a later downward correction from changing the relevant value.

## Exact captured rule scope

`captured_rules_for_mismatch_events.json` contains the exact primary and
secondary rule text for all **381** exact-payout mismatch events, plus the
captured expiration value and representative market-record identity.

The station-specific rule audit establishes:

| Station | captured named daily product | explicit CLI/WFO/location + latest-version instruction? |
|---|---|---|
| KATL | NWS Climatological Report (Daily) | Yes — CLIATL / FFC / Atlanta, GA |
| KAUS | NWS Climatological Report (Daily) | No; do not infer from other cities |
| KBOS | NWS Climatological Report (Daily) | Yes — CLIBOS / BOX / Boston (Logan Airport), MA |
| KDEN | NWS Climatological Report (Daily) | No; do not infer from other cities |
| KLAX | NWS Climatological Report (Daily) | No; do not infer from other cities |
| KMSY | NWS Climatological Report (Daily) | Yes — CLIMSY / LIX / New Orleans, LA |
| KPHX | NWS Climatological Report (Daily) | Yes — CLIPHX / PSR / Phoenix, AZ |
| KSEA | NWS Climatological Report (Daily) | Yes — CLISEA / SEW / Seattle-Tacoma, WA |

The captured bracket semantics are also exact: Less is `T < cap`, Between is
`floor <= T <= cap`, and Greater is `T > floor`
(`intraday_kalshi_settlement_rule_audit_v1/REPORT.md:29-37`).

## Candidate lower-bound definitions

These checks are **diagnostics on the frozen V5 evaluation window**.  Zero
violations is evidence of empirical conservatism, not mathematical proof.

| Candidate | ACIS violating rows | exact-payout violating rows | status |
|---|---:|---:|---|
| raw V5 max | 7,497 | 7,207 | **Invalid** |
| `floor(raw max)` | 7,421 | 7,131 | **Invalid** |
| greatest integer strictly below raw / roughly `raw-1 F` | 463 | 463 | **Invalid** |
| `raw-2 F` | 110 | 110 | **Invalid** |
| `raw-3 F` | 57 | 57 | **Invalid** |
| `raw-4 F` | 0 | 0 | **Empirically conservative only; not guaranteed** |
| LST-aligned raw max | 6,692 | 6,402 | **Invalid** |
| Page-2 rolling-5-minute, LST-aligned | 18 | 18 | **Invalid on evaluated period** |
| causal-QC + Page-2 rolling-5-minute + LST | 0 | 0 | **Empirically conservative only; not guaranteed** |
| `min(raw, final label/payout)` | 0 by construction | 0 by construction | **Invalid/leaky** |

The rolling-five-minute candidates have 38 rows where a Page-2-derived value
cannot be formed; missingness is preserved rather than filled from the outcome.

Why the two zero-violation candidates are not guarantees:

- `raw-4 F` is simply a buffer inferred after looking at the evaluated period.
  Nothing in the settlement rule prevents a future 5 F discrepancy.
- The QC + rolling-five-minute candidate is much more physically motivated,
  but it still reconstructs internal ASOS climate state from an archived
  one-minute product, uses project QC rather than proven ASOS/WFO QC, and does
  not solve contract-specific CLI revision/as-of policy.
- Any buffer selected by CRPS, quantiles, source-specific historical maxima, or
  the same V5 window would likewise be an empirical fitted rule, not a theorem.
- Any definition that consults the final ACIS label, final CLI, or Kalshi payout
  before the decision is outcome leakage and is invalid regardless of score.

**Mathematically guaranteed candidates in the current project: none, other
than the vacuous policy of not imposing an observation-derived absorbing floor.**

## Naive absorbing-floor diagnostic — post hoc only

For each frozen probability vector, the diagnostic sets
`P(Y >= threshold) = 1` whenever `threshold <= max_temp_so_far_f` and leaves all
other probabilities unchanged.  No model is refit.  CRPS is aggregated the
same way as V5's primary comparison: mean decisions within station-date, mean
dates within station, then equal mean across stations.

### Against the V5 ACIS proxy target

| Model | original CRPS | with naive floor | floor - original |
|---|---:|---:|---:|
| V5 comparator/operator | 1.325692 | 1.301279 | **-0.024413** |
| V5 | 0.986718 | 1.028126 | **+0.041408** |

### Against exact captured Kalshi payout where available

41,299 prediction rows have an exact captured payout.

| Model | original CRPS | with naive floor | floor - original |
|---|---:|---:|---:|
| V5 comparator/operator | 1.303518 | 1.288448 | **-0.015070** |
| V5 | 1.000127 | 1.045067 | **+0.044939** |

This is deliberately labeled **POST_HOC_DIAGNOSTIC_ONLY_NOT_MODEL_SELECTION**
in `naive_absorbing_floor_diagnostic.json`.  The comparator happens to improve
on average while V5 worsens materially; neither result is grounds to adopt or
reject a candidate bound after seeing this evaluation window.

The important logical result precedes CRPS: the raw floor creates false
certainty on real historical settlements.  A score improvement cannot make an
invalid certainty constraint valid.

## Authoritative documentation consulted

1. NOAA/NWS, *ASOS User's Guide*:
   https://www.weather.gov/media/asos/aum-toc.pdf
   - Section 3.1.2 documents one-minute sampling, five-minute averages,
     Fahrenheit rounding, hourly extrema, and calendar-day extrema.
   - The guide states that the DSM covers 00:00-23:59 LST.
   - Section 5.6 documents Daily/Monthly Summary products and their LST validity.
2. NWS Chicago, *Weather Observations and NWS Climate Products FAQ*:
   https://www.weather.gov/lot/weather_observations_faq
   - explains 5-minute whole-C dissemination/round-trip differences;
   - distinguishes public observations from ASOS daily climate extrema; and
   - states CLI products are preliminary and subject to revision.
3. NWS Los Angeles/Oxnard, *ASOS Temperature Observations*:
   https://www.weather.gov/lox/asostemperature
   - explains hourly tenths-C versus five-minute whole-C reporting and why
     displayed observations need not reproduce the official daily high/low.
4. NOAA/NCEI, *1-Minute Page 2 Surface Weather Observations from the ASOS
   Network* (DSI 6406_02):
   https://www.ncei.noaa.gov/access/metadata/landing-page/bin/iso?id=gov.noaa.ncdc%3AC00387
   - identifies Page-2 as a one-minute ASOS temperature dataset maintained by
     NCEI.
5. NOAA/NCEI, *Automated Surface/Weather Observing Systems (ASOS/AWOS)*:
   https://www.ncei.noaa.gov/node/1496
   - distinguishes one-minute, five-minute, and daily/monthly summary products.

These generic documents are used only to understand the ASOS/NWS measurement
operators.  **They are not used to infer a universal Kalshi settlement source.**
The market-source conclusion comes from the exact captured event rules frozen
in this repository.

## Experiment recommendation

No future frozen **model** experiment is recommended from this audit because no
nontrivial bound has been proven settlement-consistent.

A prerequisite evidence project would need, per Kalshi series and rule version:

1. exact captured primary/secondary rule text and settlement version/as-of
   semantics;
2. exact station/location binding to the named NWS daily climate product;
3. a causal running-extrema feed whose statistic, day boundary, rounding, QC,
   augmentation, and revision semantics are proven to be a subset of the final
   settlement operator; and
4. an explicit proof that future permitted revisions cannot lower settlement
   beneath a value already admitted by the proposed running bound.

Only after those conditions are satisfied should a separate predeclaration fix
the bound definition **before** any CRPS comparison.  This audit intentionally
does not turn the empirically clean `raw-4 F` or QC+rolling-five-minute rule into
a frozen candidate.

## Artifacts

- `summary.json` — frozen input identities and mismatch summaries.
- `mismatches.csv` — all 7,497 violating decision rows with requested detail.
- `candidate_bounds.json` — violation diagnostics and classification.
- `naive_absorbing_floor_diagnostic.json` — V5/comparator post-hoc CRPS effect.
- `captured_rules_for_mismatch_events.json` — exact captured rules for all 381
  mismatch events with exact payout.
- `scripts/research/audit_intraday_settlement_running_lower_bound_v1.py` —
  focused reproduction/diagnostic script.
- `tests/test_intraday_settlement_running_lower_bound_v1.py` — regression tests
  for causal QC, DST/LST boundary behavior, absorbing-floor false certainty,
  V5 aggregation, and ASOS rolling-five-minute rounding/QC.

No V5 artifact was modified and no new model was fit or scored.
