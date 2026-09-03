# Consensus-Centered V4 Development Result

Status: **PASS DEVELOPMENT GATE; ADVANCE UNCHANGED TO RESERVED STATIONS**

## Question

The KLAX-selected V3 conditional-width model failed on all three untouched
development stations. V4 asks a narrower question: can a small, causal
correction around the existing forecast consensus produce a useful full daily
maximum distribution without learning a flexible location model?

The method and gate were frozen before this run in `RESEARCH_BRIEF.md` and
`configs/intraday_probability_model_v4_consensus_development.json`.

## Method

- Development stations: KLAX, KATL, KAUS, and KSEA.
- Input period: 2025-09 through 2026-06, using each station's independently
  validated causal training view.
- Walk-forward split: 120 initial training dates, 30 calibration dates, a
  two-date label embargo, and 30 test dates per fold.
- Location: the causal consensus remaining-maximum forecast plus a
  training-only, date-weighted residual bias for one of three local-time bands.
- Width: one logistic scale selected only on the calibration dates from the
  predeclared 0.75 F to 12.00 F grid.
- Distribution: monotone survival probabilities at every integer threshold
  from 40 F through 110 F.
- Primary score: CRPS in degrees Fahrenheit, averaged by date and then equally
  by station. Lower is better.

The model was compared with both the deterministic consensus point forecast and
an unadjusted probabilistic distribution centered on that consensus. No market
data, PnL, outcome-derived feature, or post-hoc calibrator was used.

## Result

Across 22,903 once-only held-out decisions on 420 station-dates, the adjusted
V4 distribution beat both predeclared references:

| Station | Dates | Adjusted CRPS | Deterministic consensus | Unadjusted distribution |
|---|---:|---:|---:|---:|
| KLAX | 150 | 1.4858 | 3.9689 | 2.7703 |
| KATL | 90 | 2.0165 | 4.2636 | 3.1012 |
| KAUS | 60 | 1.6593 | 3.2478 | 2.3551 |
| KSEA | 120 | 1.5059 | 3.0575 | 2.2159 |

The equal-station mean improvement over deterministic consensus was
**-1.9715 F CRPS**, with station-stratified 95% interval
**[-2.1362, -1.8052]**. The improvement over the unadjusted probabilistic
distribution was **-0.9424 F CRPS**, interval **[-1.0444, -0.8345]**.
Both upper bounds are below zero, and no station was clearly degraded, so the
predeclared development gate passes.

The adjusted 90% interval coverage ranged from 89.3% at KATL to 94.2% at KLAX;
mean widths ranged from 8.73 F at KSEA to 10.26 F at KAUS. The corresponding
50% coverage was 59.9% to 65.5%, indicating some remaining overcoverage even
after the large width reduction.

## Interpretation and Limits

This result overturns the V3 direction, not the need for external validation.
The strongest useful signal is a simple correction of the consensus forecast,
not the more flexible V3 learned-location/conditional-width architecture.

Late-day fitted biases are materially larger than early-day biases. That is
consistent with an operator mismatch: `consensus_remaining_max_f` describes
the maximum still forecast after the decision time, while the target is the
maximum for the entire local day and can already have occurred. The correction
is causal and learned only from past dates, but it is partly repairing that
definition mismatch. It must not be described as settlement-grade until the
official observation operator is aligned.

The four development stations have already influenced model selection. KBOS,
KDEN, KMSY, and KPHX therefore remain the only valid next-stage station test.
The V4 method, thresholds, bands, split policy, scale grid, and gate are frozen
for that test.

## Reproducibility

- Compact model manifest: `model_manifest.json`
- Fold states: `fold_manifests.json`
- Scores and uncertainty: `metrics.json`
- Independent reconstruction: `validation_result.json`
- Bulk row predictions: local, gitignored, SHA-256
  `a4ddbf8d90a2e9b962f6a2b6c8c1ec722ff5ee0057f31cbae990eddafe81999e`

The independent validator reconstructed all 22,903 prediction rows and
1,626,113 threshold probabilities per model, including every partition,
training-only bias, calibration-only scale choice, score, interval, and gate.

## Decision

Advance the unchanged V4 method to the predeclared reserved stations. Do not
open Kalshi data or make profitability claims until that untouched-station gate
passes and the settlement observation operator is aligned.
