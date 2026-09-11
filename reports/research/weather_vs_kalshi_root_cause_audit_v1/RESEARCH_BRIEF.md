# Weather versus Kalshi root-cause audit V1 — research brief

Mode: **Prior Strategy Refinement**  
Frozen before corrected bracket scoring and decomposition: **2026-09-11**

## Hypothesis

The reported C1-versus-Kalshi RPS gap combines a one-degree weather-to-contract
mapping defect with genuine center and distribution-shape deficiencies; after
the narrow mapping repair, controlled oracle and out-of-fold arms can quantify
the remaining contributions without changing benchmark row eligibility.

## New evidence trigger

The broad V2 benchmark reported a stable gap over 840 station-dates, including
an exact-minute sensitivity. A direct code trace now shows that the weather
head defines `S(k)` against `1[label >= k]`, while V2 maps an inclusive
`f..c` contract as `S(f-1)-S(c)`. Those conventions are incompatible: that
formula assigns the probability of the integer bracket shifted down one degree.

## Mechanism

The C1 location is a station/fold ridge correction around an operator base. Its
single station/fold scale is selected on calibration-date continuous-temperature
CRPS. Kalshi contracts are discrete integer-Fahrenheit partitions. A shifted
survival-to-bracket conversion can directly corrupt RPS. After repairing that
conversion, remaining loss can arise from center error, fixed scale/shape, or
both. Oracle arms isolate upper bounds; training-fold empirical residual and
conditional-scale arms show what distribution-only correction is available
without market inputs or new data.

## Falsification and stop rule

Before interpreting decomposition, independently verify all contract metadata,
weather and payout labels, probability sums/order, RPS, selected timestamps,
market normalization, and fitting isolation. If any benchmark defect is found,
repair only that narrow defect and re-audit. Proceed only after the repaired
benchmark passes.

The distribution-dominated hypothesis is weakened if an oracle center with the
existing scale eliminates most of the corrected gap while scale/shape arms do
little. The center-dominated hypothesis is weakened if fixed-center oracle or
out-of-fold distribution arms eliminate most of the gap, especially late.

## Frozen data and inference

- Exact V2 primary rows only: LAV lag 30, forward-complete market state within
  15 minutes. No eligibility changes.
- Exact-minute rows are a named subset; positive-delay rows are reported
  separately.
- Station-date is the independent unit. Decisions are averaged within
  station-date; stations receive equal weight.
- Station-stratified station-date bootstrap: 20,000 draws, seed 20260911.
- Market prices and outcomes are never features or fit targets.
- Oracle arms are noncausal upper-bound diagnostics, never candidates.

## Leakage and execution limits

Training-fold residual and conditional-scale arms use only each fold's training
dates, with hyperparameter selection on its calibration dates. Test outcomes do
not enter those fits. Oracle arms deliberately use the realized outcome and are
labeled noncausal. One-minute midpoints cannot support claims about fills,
depth, queue priority, fees, latency, profitability, or inefficiency.

