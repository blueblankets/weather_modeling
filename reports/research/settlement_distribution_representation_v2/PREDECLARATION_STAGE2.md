# Stage 2 frozen soft-prior protocol

Stage 1 results were committed and pushed at e44dd7c before this protocol.
The safe base is the unbounded integer distribution p(k)=S(k)-S(k+1),
S(k)=sigmoid((mu-k)/s). Preserve all corrected C1 rows, scales, labels,
folds, eligibility, feature inputs and market matches pinned by Stage 1.
These are exposed development dates, not untouched confirmation.

## One family and calibration

Reuse V1's 49 causal features, training-only median imputation, training
date weights, residual integer labels clipped to -12..12 around floor(mu+.5),
and station-fold ExtraTreesClassifier: 256 trees, depth 8, leaf minimum 20,
max_features .75, no bootstrap, seed 20260911 + 100*station_index + fold_id.
Do not apply exponential tilting, feature selection, or a new feature family.
Use the existing frozen C1 ridge and scale for each partition.

Learned distribution q has integer support anchor+[-12..12]. The final
distribution is (1-a)*p+a*q. Nominal learned weights are [0,.33,.67,.98].
Absolute candidate-mean-minus-C1-location bounds B are [.75,1.5,3] F.
For each row reduce a, if necessary, to the largest a no greater than the
nominal weight for which |(1-a)*E[p]+a*E[q]-mu|<=B. This shrinks toward
the safe prior, preserves at least 2% prior, and never forces equality of
the PMF mean to C1. Verify the prior itself is feasible for all three bounds.
Compute its actual integer mean; do not replace it with mu-.5.
The grid has ten distinct choices (one zero-weight choice with B=.75 and
nine nonzero weight/bound combinations). Select lowest weather CRPS on
existing calibration dates, averaging rows within date then dates equally.
Tie break: smaller nominal learned weight, then smaller bound. No prices
enter fitting or calibration. Do not retune after test scoring.

## Probability storage and diagnostics

Preserve the prior analytically, with complete sparse q, mixing weight,
center and scale in the local row artifact. These define the full unbounded
candidate without plotting-support truncation. Weather survival and market
brackets are evaluated by analytic prior plus exact sums of learned atoms.
Compute mean exactly up to the Stage 1 numerical tail bound. Find the lower
integer median by bisection on the mixture CDF. Report signed/absolute shift
relative to C1 location and incremental shift relative to the integer prior.
Compute entropy by an adaptive integer grid extending at least 50 scales
and 10 F around mu and including every learned atom; record omitted prior
mass and a conservative entropy remainder bound. Require entropy remainder
<1e-10 nats. Record both C1/candidate full distributions, six-bracket vectors,
winner probability/type, mean, median, entropy change, selected/effective
weights, and bounds in ignored local artifacts.

## Evaluation and locked gates

Same weather CRPS grid 40..110 F and six-bracket RPS (five cumulative terms).
Average decisions per station-date, dates per station, stations equally.
Use 20,000 paired station-stratified station-date bootstrap draws with seed
20260912 and sorted stations/dates. Report overall, all stations, KMSY,
interior/tail, all local-time bands, and exact/forward market subsets.
Center-error bins use frozen absolute C1 location-minus-weather-label:
[0,1), [1,2), [2,4), [4,infinity) F; never candidate-selected bins.
Report weather and bracket results on these bins and market-matched subsets.
Late means civil-local 14:00 or later. Calibration is the V1 ten-bin
six-contract probability reliability RMSE with equal station/date weighting.
Show reliability-bin masses and residuals as well as RMSE.

All gates must pass:
- overall weather CRPS difference upper 95% CI <0;
- overall bracket RPS difference upper 95% CI <0;
- late bracket RPS point difference <=0 and calibration RMSE <=C1;
- no station bracket-RPS difference CI lies wholly above zero;
- at least six of eight station bracket-RPS point differences <0;
- tail bracket RPS increase <=.001 and its CI lower endpoint <=0;
- large-error (>=4 F) weather increase <=.01 F and bracket increase <=.001,
  with neither difference CI wholly above zero;
- probability sums within 1e-12, masses >=-1e-15, exact contract partition;
- every candidate center shift <=selected B+1e-9;
- full saved predictions and proper scores reconstruct independently.

One test fit per station-fold only. Freeze predictions before opening market
scores. Any gate failure rejects the candidate without retuning. Even a pass
is only a retrospective candidate requiring untouched confirmation. No
production code, collection, source additions, or market-price tuning.
