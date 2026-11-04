# Research brief: GEFS member-shape candidate under Kalshi bracket RPS

## Research mode and trigger

**Prior Strategy Refinement.** The new evidence trigger is the completed #67 screen: the frozen R6 #55 distribution improved C1 bracket RPS by 0.00528 on this exposed panel but remained 0.02638 worse than the normalized midpoint, with a pronounced open-tail regression. Separately, the frozen GEFS member-shape/timing candidate (#2) was scored only on weather CRPS and was inconclusive. This screen asks whether that already-frozen candidate's saved center and scale behave differently under the corrected six-bracket market metric.

## Hypothesis

The fixed GEFS member-shape/timing candidate may reduce corrected six-bracket RPS versus C1 and/or the normalized Kalshi midpoint even though its bounded weather CRPS screen was inconclusive, because bracket RPS weights probability at contract boundaries and one-sided tails differently from integrated continuous CRPS.

## Mechanism and boundary

Task #2 adds GEFS remaining-maximum skewness and member peak-time IQR to the existing C1+B model. Its saved candidate location and logistic scale form the entire fixed forecast evaluated here. No fit, feature change, station selection, model search, probability calibration, quote-weighted adjustment, or threshold selection is permitted. The experiment evaluates a frozen forecast artifact, not a claim that raw GEFS shape is calibrated.

The primary population is the full corrected benchmark: 31,412 decisions, 840 station-dates, and eight stations. On the 29,979 exact candidate-key matches, use the frozen task #2 location and scale. On the 1,433 unmatched KLAX decisions, use the benchmark's frozen C1 probabilities as the all-key fallback. Compare that policy with the same C1 probabilities and normalized midpoint vector on every benchmark key.

This panel and candidate are exposed: task #2 used the same historical proxy labels for weather-model development, and task #67 already scored the benchmark outcomes. One candidate row's label was also displayed during an earlier schema inspection; it was not used to set the method. All uncertainty intervals are descriptive and cannot be treated as untouched inference.

## Broad alternatives considered

| Route | Potential | Current limitation | Decision |
|---|---|---|---|
| Rework the adaptive discrete head around KMSY and tail failures | High model impact | It is the same rejected head family; no fresh data, and post-hoc repair risks tuning to exposed failures | Defer |
| Score a new receipt-timed sparse source such as NDFD, GOES, or MRMS | Potentially high information gain | Causal readiness, same-decision overlap, or settlement gates remain unresolved; some paths require new capture | Defer under the no-collection constraint |
| Translate the already-frozen GEFS candidate to exact bracket RPS | Directly tests the market objective; existing predictions and benchmark cover the full frozen panel | Same exposed labels and historical midpoint; no causal quote or settlement proof | Select as a bounded descriptive screen |

## Falsification and interpretation

The model-value hypothesis is weakened if the candidate fails to improve all-key RPS versus C1, if any apparent pooled gain is concentrated in one station, or if open-tail performance worsens materially. The market-relative hypothesis is not supported on this scope unless candidate-minus-midpoint RPS is below zero; even then, the exposed proxy and informational midpoint cannot establish a market edge.

A valid score requires exact input hashes and counts, one-to-one key joins, finite positive scales, coherent six-bracket distributions, exact C1 and midpoint baseline reproduction, and station-date uncertainty. Any identity or mapping mismatch stops scoring. No row-level joined predictions, labels, or quote data will be written.

## Source and evaluation constraints

Only the existing task #2 prediction artifact and the existing corrected benchmark are used. The source register records the candidate's exposed weather result, the corrected contract mapping, prior distribution and market-model failures, and the project's market/execution boundary. Historical GEFS availability is assumed rather than certified; benchmark outcomes are ACIS proxies; normalized midpoint probabilities are informational and can use post-decision quote matching. No claim extends beyond this panel.