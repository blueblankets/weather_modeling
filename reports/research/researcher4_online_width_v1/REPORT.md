# Researcher 4: online hierarchical width calibration of frozen C1+B

**Board:** #45 | **Verdict:** `ADVANCE_FRESH_CONFIRMATION_ONLY` (retrospective development pass)

**Branch:** `codex/researcher4-online-width-v1` | **Candidate:** unchanged C1+B centers, learned logistic scales
**No data downloaded; no live trading, model promotion, or production integration.**

## Why this hypothesis

Existing frozen full-history 29-feature C1+B fits a station-specific ridge
temperature-center correction, but selects one logistic distribution scale per
station/fold. The earlier V5 conditional-width study improved its own prior
parent by 0.01620 F CRPS. That result does not establish improvement over B,
which includes the additional observation-residual/innovation features.
Our distinct hypothesis is that **probability uncertainty varies between
early, midday and late decisions**, and a small, date-balanced scale correction
fit strictly from *previous out-of-fold outcomes* can capture it without
retraining or altering any B center.

This experiment isolates the probabilistic uncertainty axis from Researcher 5's
boosted nonlinear location correction (#42), Researcher 6's cross-family
stacking (#43) and Researcher 4's rejected time-gated center interactions (#40).
The postprocessing motivation is conventional EMOS calibration, which models
forecast spread and predictive uncertainty (Gneiting, Raftery, Westveld and
Goldman, 2005, DOI:10.1175/MWR2904.1), but the *specific* online shrinking
scheme here was fixed by our separate preregistration.

## Training, availability and leakage controls

- **Original comparator:** exact SHA256
  `1f1cb3b930ff6312bb1ac38926b5b65fd0b7c9def9a52e6d0e9b3c1c7cc7660c`
  of `full_history_feature_mechanisms_v1/scored/B/predictions.csv.gz`.
  All 42,657 original OOF keys, 28 chronological fold identities, eight
  stations and dates 2026-02-03 through 2026-06-29 are reproduced. The B
  survival/CRPS formula exactly matches the stored per-row result.
- **Frozen features:** B predicted location, B logistic scale, station, local
  decision time and event date. Calendar-local time bands are 05:00–09:59,
  10:00–14:59, 15:00–19:00. The settlement forecast-valid window remains
  fixed Local Standard Time; the time-band clock is station civil local time.
  No source or target is retroactively joined.
- **Training:** for the first test date of a given frozen station/fold, retain
  only OOF forecast/label pairs at **every** station whose event date is
  strictly earlier than test start minus seven days. Completed-day ACIS labels
  are assumed knowable by then for this proxy experiment; original historical
  forecast availability remains assumption-qualified. Fit fixed multipliers
  across previous date-mean CRPS, equal-weight stations, and shrink local to
  pooled scores with weight `n_station_dates/(n_station_dates+30)`.
  Use the exact grid/missing-support rules frozen in `experiments/registry/`.
- **No fitting on scored outcomes:** for every row in a test fold the chosen
  multiplier is fixed at the start of the fold. First folds with insufficient
  historical OOF support default to multiplier 1.0. Outcomes in the current
  station/date/fold or future stations cannot influence the scale.
- **Source isolation:** the only training input is the immutable tracked OOF B
  CSV; source collector, dirty prospective builder checkout, other agents'
  worktrees, and any internet data are not accessed. ACIS is a proxy outcome,
  *not* necessarily Kalshi's final settlement target/version.

## Frozen full-population scoring result

| Equal-station, event-date mean CRPS | Frozen C1+B | Online width | Candidate − B |
|---|---:|---:|---:|
| Degrees Fahrenheit | **0.913720** | **0.900116** | **−0.013605** |

The improvement is **1.49% relative to B**. The predeclared 4,000-draw
station-stratified, event-date bootstrap 95% interval is
**[−0.016771, −0.010486] F**. Re-sampling the **same calendar date jointly
across stations** in an additional, outcome-diagnostic 4,000-draw bootstrap
gave **[−0.017342, −0.010064] F** on 141 shared calendar dates. Both include
the dependence from repeated intraday decisions by using whole days as units.
The joint-calendar CI is supplementary, not a substitute for the frozen
primary interval.

An additional *post-score sensitivity*, using circular **seven-day blocks**
of shared calendar dates, gave a 95% interval **[−0.018714, −0.008399] F**.
This remains negative when retaining approximately week-long temporal
dependence, but it cannot guarantee correct uncertainty under longer weather
regimes, calendar-season drift or repeated research selection. The primary
preregistered interval still governs the frozen gate.

| Station | Distinct station-dates | Decisions | Δ CRPS (F) | Station/date 95% interval (F) |
|---|---:|---:|---:|---:|
| KATL | 90 | 4,966 | −0.016014 | [−0.025332, −0.007202] |
| KAUS | 60 | 3,067 | −0.019156 | [−0.029053, −0.009662] |
| KBOS | 120 | 6,077 | −0.009583 | [−0.019055, +0.000856] |
| KDEN | 120 | 6,485 | −0.000771 | [−0.013606, +0.011708] |
| KLAX | 124 | 6,835 | −0.017063 | [−0.024624, −0.009685] |
| KMSY | 90 | 4,577 | −0.021623 | [−0.027653, −0.015957] |
| KPHX | 90 | 4,325 | −0.006210 | [−0.015138, +0.003189] |
| KSEA | 120 | 6,325 | −0.018418 | [−0.025199, −0.012276] |

The point estimate improves at **all eight stations**, but KBOS, KDEN and
KPHX individually have confidence intervals crossing zero. No station has
an interval entirely above zero. Leaving out any single station gives a
pooled delta between **−0.01544 and −0.01246 F**. The 99th-percentile CRPS
decreased by 0.10449 F, passing the frozen +0.25 F tail safeguard.

**Time and holdout diagnostics:** 05:00–09:59 improves by −0.00820 F across
14,978 decisions; 10:00–14:59 **regresses by +0.00376 F** across 14,939;
15:00–19:00 improves by −0.04390 F across 12,740. February has no gain
because initial folds lack prior OOF support; March, April, May and June
decision-weighted deltas are −0.00725, −0.02410, −0.01951 and −0.01419 F.
Of 28 folds, **20 improve, seven are unchanged, and KDEN fold 3 regresses
by about +0.0278 F**. These diagnostics were not used to change a
multiplier, station policy or the predefined success gate.

**Calibration limitation:** correctly calculated 90% central interval coverage
is below nominal at several locations, most notably KMSY (B 81.0%, candidate
82.9%), despite the CRPS improvement. KATL rises from 86.2% to 88.8% and KDEN
from 85.4% to 87.5%. KAUS central 90% coverage modestly declines from 93.3%
to 93.1%; KPHX declines from 93.7% to 93.2%. No station drops by more than the
preregistered three percentage-point coverage bound. The candidate reduces
sharpness errors as scored, but does **not** establish fully calibrated tail
probabilities. The first scored artifact mistakenly evaluated central 80%
coverage while labeling it 90%; the declared 90% safety test was repaired to
use `log(19)` as recorded in the predeclaration amendment, then scored again
with unchanged center, factors, folds, CRPS and other gates.

## Acceptance interpretation

The frozen development gate requires primary delta at most −0.01 F, pooled
95% CI upper below zero, at least six stations improved, no station interval
entirely worse, p99 CRPS increase no more than +0.25 F and every station
90% coverage change no worse than −0.03. All pass.

This permits **advancement only to independent fresh confirmation**.
The test period and labels are exposed retrospective data and do not count as
independent confirmation. C1+B remains the accepted comparator; the shadow
producer has not yet produced a full accepted event row, and no exact TWC/
exchange settlement outcome mapping or executable quote/fill evidence was
available. Further changes to the multipliers after seeing this score would
be development tuning and would require a distinct registered protocol.

## Reproduce and inspect

```powershell
python -m pytest -q tests/test_researcher4_online_width_v1.py tests/test_researcher4_online_width_shadow_v1.py
python scripts/research/score_researcher4_online_width_v1.py
python scripts/research/audit_researcher4_online_width_v1.py
python scripts/research/shadow_researcher4_online_width_v1.py --build-state
```

`scored/manifest.json` binds the input, registry, scorer and all scored output
hashes. `scored/predictions.csv.gz` gives exact paired decisions with both
CRPS values, unchanged center and both scales; `scored/folds.json` records
every fold's training cutoff, support and chosen scale factors;
`scored/metrics.json` gives station, month, time and interval results.
`scored/INDEPENDENT_OUTPUT_AUDIT.json` contains **separate program-path**
reconstruction of all 42,657 survival scores with zero deviation, all
**84** station/fold/time-band factor choices recomputed from past-only OOF
dates, the primary aggregation, fold diagnostics and the joint-calendar
and seven-day-block bootstrap. It separately verifies central 90% interval
coverage for every station. This is code-level independent verification, not a separate human
auditor nor an untouched test set.

A separate read-only Chat On Steroids reviewer also inspected the scorer,
registry, frozen B fold construction, output audit, and original 42,657-key
prediction contract. It found no direct train/test label lookahead under the
7-day gap, and verified that earlier OOF forecasts remain separate from the
subsequent outer test. The reviewer emphasized the limits of station-date iid
resampling, repeated model search on exposed dates, uncertain historical
source receipts and static post-OOF shadow factors. The joint calendar and
seven-day-block bootstrap sensitivities, the later-of-two shadow start gate
and explicit static-state limitation were added in response. This read-only
review does not satisfy the still-required fresh prospective confirmation.

For future forward-only measurement, an optional adapter is at
`scripts/research/shadow_researcher4_online_width_v1.py` and a state at
`shadow/CALIBRATION_STATE.json`. The state is trained on historical OOF
outcomes only through **2026-06-29** and rejects event dates before
**2026-09-21**, the later of the seven-day outcome embargo and the frozen
C1+B prospective start date. It binds the frozen shadow-model config hash.
It accepts *only* accepted B event forecasts (station, date,
UTC decision time, B center, B scale and B survival vector), checks that the
upstream distribution matches the formula and rejects any label, price or
market column. The adapter is marked **SHADOW ONLY / UNCONFIRMED**, is
disabled by default, and has not generated a real accepted event forecast.
The stored factors are a **static snapshot** trained on the accepted historical
OOF release. They do not automatically update from newly settled events; an
operational implementation would need a receipt-timed, versioned chronological
label-update service and a separately accepted recalibration schedule.

The first real operational gate is task #21's raw-source-to-accepted 29-field
C1+B event producer. Next, task #11's prospective station-event-date paired
forecast/outcome/quote stream, with verifiable source acceptance timestamps
and event-specific settlement rule/label identities, can independently test
this predeclared calibration. If those gates are satisfied, an independent
reviewer should verify feature/readiness timestamps, calibration date support,
all-station safety and previously unseen CRPS before an adoption decision.
