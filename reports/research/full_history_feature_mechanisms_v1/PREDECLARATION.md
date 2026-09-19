# Full-history C1 feature mechanisms A/B/C — predeclaration

Status: **FROZEN BEFORE CANDIDATE SCORING**. No A/B/C candidate score has been
produced by this implementation. The parent is commit `a18556c`, specifically
the five scored artifacts byte-bound in `config.json`; its independent audit
must remain `PASS`. Canonical Stage 1 remains the sole source of the 25 parent
C1 weather features and weather-proxy labels under the frozen common-eligibility
policy. No market price, payout, or market outcome is used.

## Feature families

**A — HRRR temperature-path shape** appends exactly four level-reduced path
descriptors from the latest assumed-available HRRR cycle within the frozen
six-hour staleness cap: minutes to the first remaining-day peak, settlement-end
temperature minus peak, first-to-last change over the next three forecast
hours, and the range over that same horizon.

**B — forecast/observation residual and innovation** appends four fields: HRRR
and GFS observation-minus-forecast residuals, plus each residual's change from
the latest earlier accepted observation 15–60 minutes before the current one,
using the same selected model cycle. Observation state uses the same frozen
decision-time causal isolated-spike QC and three-hour ASOS freshness cap as
Stage 1. This is a full-intraday, observation-triggered formulation, not the
previously rejected exact-05 formulation.

**C — rolling five-minute temperature path** appends four consecutive
temperature deltas over the latest 0/5/10/15/20-minute accepted observation
history plus one completeness flag. Each historical sample is taken at or
before its target with at most five minutes of age; there is no interpolation.
The same Stage-1 observation QC is applied before these samples are selected.

Historical forecast and observation publication times remain assumption-based,
not certified receipt times. All three families are therefore retrospective
weather-value screens only.

## Sidecar and row contract

The outcome-free materializer reads only the frozen Stage-1 physical decision
keys plus its already-prepared forecast/observation sources. It uses the
existing forecast cycle-month and observation event-month caches, verifies
their canonical source bindings, verifies the fixed station panel-config hashes,
and writes deterministic gzip sidecars. Each family has exactly one row for
every physical Stage-1 decision key and its own `PASS` manifest. **A missing
sidecar key is a hard error.** A present row may have null numeric feature cells;
those nulls are retained and later handled by training-fold-only imputation.
No label, outcome, price, or payout is read while materializing sidecars.

`scored/folds.json` from the parent is the authoritative station/date partition
contract. It is never reconstructed from feature coverage. The scorer rebuilds
canonical Stage-1 C1 rows and fails unless full-training, calibration, and test
counts equal the frozen parent folds. The exact test keys must equal the frozen
42,657 parent prediction keys. Feature missingness therefore cannot select the
evaluation population.

## Model and evaluation

Each candidate appends **one family only** to the same 25 C1 parent features.
Candidate fitting uses unchanged station-specific date-weighted V5 ridge,
training-fold-only median imputation/scaling, ridge alphas
`[0.1,1,10,100,1000]`, the 40–110°F one-degree survival grid, logistic scales
0.75–12°F by 0.25°F, and the existing ±8°F residual-correction clip. Parent
location, scale, CRPS, and survival bias are read directly from the frozen
full-history baseline predictions rather than refit.

Primary score is candidate-minus-parent CRPS, averaged within station-date and
then equally across stations. The primary interval is a 10,000-resample
station-stratified event-date bootstrap with seed `20260919`. We also report a
98.3333% pooled bootstrap interval as a three-family multiplicity diagnostic;
it does not replace the frozen primary 95% screen.

`ADVANCE_FRESH_CONFIRMATION_ONLY` requires all of: primary CRPS difference at
or below **−0.010°F**, primary 95% interval upper endpoint below zero, at least
six of eight station point estimates below zero, and no station 95% interval
entirely above zero. Otherwise the family is `NO_ADVANCE`. Because these dates
are already exposed, even an advance result is not production approval and
requires genuinely fresh confirmation.

`--preflight-only` verifies all frozen parent/source identities, physical
sidecar key parity, feature vectors, parent fold counts, and exact parent test
key parity without invoking model fitting. Real candidate scoring must not run
until the protocol, materializer, scorer, sidecar manifests, and preflight
artifacts have been frozen in git.
