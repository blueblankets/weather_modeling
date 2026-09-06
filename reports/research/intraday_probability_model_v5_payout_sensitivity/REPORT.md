# V5 Exact-Payout Label Sensitivity

## Result

There is **no observed label-choice effect** on the captured held-out subset.
This does not mean settlement revisions are harmless. It means the exact Kalshi
payout and the ACIS weather proxy happen to be identical for every captured
station-date represented in V5's frozen predictions.

- 41,299 of 44,367 frozen decision rows have an exact captured payout (93.1%).
- Those rows cover 778 station-dates across all eight stations.
- Exact-payout versus ACIS disagreements in this subset: **0**.
- The known KLAX 2026-01-04 disagreement predates V5's held-out rows, so this
  diagnostic does not exercise an actual revision disagreement.
- No fitting, recalibration, feature selection, payout imputation, or market
  price use occurred.

On the captured subset, V5 improves equal-station, equal-date CRPS over the
operator-aware probabilistic baseline by 0.30339°F. The station-stratified
date-bootstrap interval is `[-0.34346, -0.26215]`°F. These values are exactly
the same whether evaluated against the exact payout or ACIS proxy because the
eligible labels are identical.

## Selection caveat

The captured subset is not a new untouched validation period and capture is
not guaranteed to be random. KMSY, for example, changes from a small favorable
point estimate on the complete held-out weather set to a 0.06630°F adverse
point estimate on its 49 captured dates. That change is caused by which dates
were captured, not by payout-versus-proxy labels.

Therefore this diagnostic supports only a narrow conclusion: using exact
captured payouts does not change the pooled V5 conclusion on the dates where
both labels exist. It does not resolve revision/as-of policy, establish market
edge, or promote V5.
