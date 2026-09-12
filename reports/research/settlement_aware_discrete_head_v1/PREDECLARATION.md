# Settlement-aware discrete head V1 — frozen protocol

Frozen on 2026-09-11 before any candidate fit or score. Base commit:
`a23c989`.

## Frozen comparator and populations

- Comparator: unchanged lag-30 C1 predictions, centers, folds, labels, and
  scales from `lav_native_feature_integration_v1`.
- Weather population: all 44,367 lag-30 C1 held-out decisions.
- Market population: the exact 31,412 corrected-benchmark decisions, 840
  station-dates, and eight stations. No row eligibility change is permitted.
- Primary weighting: decisions averaged within station-date, then stations
  weighted equally.
- Inference: 20,000 station-stratified station-date bootstrap draws, seed
  20260912.

## Candidate held fixed

Fit one head per station/fold on that fold's training dates. The head predicts a
categorical signed settlement residual relative to
`floor(C1_center + 0.5)`, clipped to integer offsets `[-12, 12]`.

The classifier is an `ExtraTreesClassifier` with:

- 256 trees;
- maximum depth 8;
- minimum leaf size 20;
- `max_features=0.75`;
- no row bootstrap;
- equal-date sample weights;
- deterministic station/fold-specific seeds derived from 20260911.

Training-fold medians impute missing numeric inputs. A fixed 2% discretized C1
kernel prior prevents unsupported residual classes from receiving structural
zero probability. The classifier and prior form a probability mass function on
integer temperatures -20–150°F. The originally frozen 20–130°F support was
expanded before any candidate score existed after a calibration-row C1 center
of 15.26°F failed the support invariant; no other protocol field changed.
Exponential tilting then constrains its expected temperature to the unchanged
continuous C1 center to `1e-9°F`; this permits
adaptive dispersion, skew, and tail weight without changing the center.

On calibration dates, select a blend between the tilted head and the
discretized C1 logistic PMF from `[0.0, 0.1, ..., 1.0]` by equal-date
integer-grid CRPS. Ties select the smaller candidate weight. The classifier is
not refit on calibration labels. Test predictions are emitted as probabilities
for every integer 20–130°F. Kalshi probabilities are sums of the integer masses
satisfying each exact contract.

## Frozen causal feature set

The head may use only decision-time values already present in the corrected C1
panel or deterministic transforms of them:

- C1 center, observed maximum, current temperature, and their gaps;
- civil local hour, hours to 19:00, solar elevation, positive solar elevation,
  and morning/afternoon indicator;
- 30/60-minute slopes, slope projections over remaining scheduled hours,
  minutes since maximum, near-maximum count and duration;
- consensus, HRRR, GFS, GEFS mean, LAV remaining maximum, and their headroom
  above the observed maximum/current temperature/C1 center;
- GEFS spread, cross-model disagreement, available-forecast range and standard
  deviation;
- current-minus-dewpoint, wind speed, cloud cover;
- LAV first-remaining-minus-current, LAV age, and all existing source
  missingness indicators.

No settlement outcome, future observation, label availability value, contract
result, market price, bid, ask, midpoint, volume, or future market state may
enter fitting or prediction.

## Metrics and gates

Weather metrics use the existing 40–110°F integer survival grid. Market metrics
use corrected six-bracket RPS. Report overall, five frozen local-time bands,
every station, interior/tail winners, and exact/forward matches.

The head passes only if all are true:

1. overall candidate-minus-C1 weather CRPS has a 95% interval wholly below 0;
2. overall candidate-minus-C1 bracket RPS has a 95% interval wholly below 0;
3. at least six of eight stations improve bracket RPS by point estimate;
4. no station's bracket-RPS 95% interval lies wholly above 0;
5. after 14:00 candidate bracket RPS improves and fixed-bin classwise
   calibration error does not worsen. Calibration uses ten fixed probability
   bins `[0.0,0.1),...,[0.9,1.0]` over all row-contract pairs and reports the
   square root of the weighted mean squared bin reliability gap, using the same
   equal-station/equal-station-date row weights;
6. all test PMFs normalize, satisfy the frozen-center constraint, and reproduce
   exact contract partitions.

Failure of any gate rejects this head as the next comparator. The experiment is
retrospective and outcome-exposed, so passing does not promote a production
model or establish tradability.
