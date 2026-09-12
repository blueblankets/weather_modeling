# Root-cause audit V1 — frozen protocol

Frozen: **2026-09-11**, before corrected benchmark scoring or oracle-arm output
was calculated. Parent benchmark commit: `4d4e985`.

## Gate 1: independent benchmark reconstruction

Use exactly the V2 primary rows (`availability_lag_minutes=30` and
`primary_15m_eligible=1`). Re-read the raw recovered CSV metadata for all eight
stations and verify every event's six ordered contracts and exact payout.

The weather head's code defines:

`S(k) = P(integer settlement temperature >= k)`.

Therefore the only coherent conversion is:

- lower tail `T < c`: `1-S(c)`;
- inclusive interior `f <= T <= c`: `S(f)-S(c+1)`;
- upper tail `T > f`: `S(f+1)`.

V2's `1-S(c-1)`, `S(f-1)-S(c)`, `S(f)` mapping is a one-degree downward
shift and is the only permitted repair. Row inclusion, locations, scales,
market selection, normalization, labels, weighting, and bootstrap remain
unchanged.

Verify nonnegative/unit-sum weather vectors, ordered contract definitions,
independent RPS, exact payout versus weather-label winner, forward timestamp
constraints, exact-minute flags, normalized market midpoint arithmetic, and
that selected quotes precede at least one later event candle where the raw
archive permits that check. No result is interpreted until this gate passes.

## Diagnostic arms

All use the corrected mapping and the same exact rows/labels.

1. `c1_fixed`: existing C1 location and scale.
2. `oracle_center_fixed_scale`: realized settlement temperature as center,
   existing C1 scale; noncausal.
3. `fixed_center_oracle_scale`: existing C1 center and per-row scale selected
   to minimize that row's RPS over `0.01..20.00°F` in `0.01°F` steps; ties use
   the smaller scale; noncausal.
4. `oracle_center_oracle_scale`: realized temperature as center and the same
   per-row oracle-scale grid; noncausal.
5. `point_mass_nearest_integer`: existing C1 center rounded by
   `floor(center+0.5)` and mapped to one exact contract.
6. `oof_empirical_residual`: for each station/fold, reconstruct C1 centers on
   training dates using the frozen fold ridge. Form label-minus-center
   residuals, subtract their equal-date-weighted mean to preserve the test C1
   center, give every training date equal total mass, shift them by each test
   C1 center, round by `floor(value+0.5)`, and map to contracts.
7. `oof_conditional_scale`: reconstruct the exact 25 numeric C1 location-head
   inputs. On training dates fit date-weighted ridge to
   `log(abs(label-C1_center)+0.5)`. Candidate alphas are
   `[0.01,0.1,1,10]`; candidate multipliers are `0.50..2.00` by `0.05`;
   row scales are `clip(exp(prediction)*multiplier,0.75,12)`. Because recovered
   contract metadata does not cover every training/calibration date, select on
   the existing weather-only integer-grid CRPS objective from the frozen V5
   conditional-width procedure; using bracket RPS there would silently change
   the calibration population. Tie-break by larger alpha then smaller
   multiplier. Test centers remain frozen C1 centers. This is an
   out-of-fold weather-only diagnostic, not a candidate model.
8. `market`: unchanged normalized V2 midpoint vector.

## Attribution

Let `G = RPS(c1_fixed)-RPS(market)` after the mapping repair.

- center upper-bound fraction:
  `[RPS(c1_fixed)-RPS(oracle_center_fixed_scale)]/G`;
- scale upper-bound fraction:
  `[RPS(c1_fixed)-RPS(fixed_center_oracle_scale)]/G`;
- joint upper-bound fraction:
  `[RPS(c1_fixed)-RPS(oracle_center_oracle_scale)]/G`;
- empirical and conditional-scale recoveries use the analogous numerator.

Center and scale fractions are non-additive because the arms interact. Report
the original V2 gap separately and never use it as the repaired denominator.

## Required slices and inference

Report overall, five frozen local-time bands, every station, four absolute
C1-center-error bins, interior versus tail winners, and exact-minute versus
positive-delay rows. Average decisions within station-date, then stations
equally. Use 20,000 station-stratified station-date bootstrap draws with seed
20260911. Report intervals for paired arm differences and attribution fractions.

## Scale audit

Count distinct C1 scales by station, fold, local-time band, and station-date.
Report scale, entropy, center error, forecast disagreement, ensemble spread,
and already-observed maximum behavior using only frozen fields. Determine from
code whether each field can affect location, scale, or shape. No market value
may enter a fit or scale selection.

## Claims prohibited

No alpha, execution, fill, efficiency, profitability, fee, latency, or market
reaction claim is allowed. Oracle arms remain explicitly noncausal.
