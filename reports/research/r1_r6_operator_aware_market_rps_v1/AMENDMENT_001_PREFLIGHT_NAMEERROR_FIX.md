# Amendment 001 — key-only preflight NameError fix

Date: 2026-11-05 UTC (2026-11-04 America/Chicago)
Experiment: `r1_r6_operator_aware_market_rps_v1` / board task #89

## Defect

Read-only reviews by Researcher 2 (#1660) and Researcher 3 (#1661) found that
`preflight()` serialized `max_base_center_diff` without defining it in that
function. The value had only been computed locally in `resolve_inputs()`, so a
valid preflight would have stopped with `NameError` before writing its report.

## Repair

`preflight()` now recomputes the same maximum absolute difference between each
candidate base location and its matched frozen #55 location, using the already
loaded candidate and reference mappings. `resolve_inputs()` has already
asserted exact key equality before this calculation. The metric, candidate,
fixed row universe, fallback policy, bootstrap, thresholds, and one-score
budget are unchanged.

The scorer identity in the canonical registry and matching predeclaration was
updated to 32,728 bytes, SHA-256
`755465640a1933a12bbedfbeed375bfe8fdd5187c687fdbf42fb272358b34583`.
The original scorer identity was 32,593 bytes, SHA-256
`b1ce2a2e39e2c7fb33f3e9834921285efb5d11670011a29390d315de726aaeba`.

## Evaluation state

This is a pre-outcome code-path repair. No weather or market outcomes, winner
indices, midpoint probabilities, stored RPS values, or labels were accessed.
The candidate lock and key-only preflight remain pending the terminal frozen
weather result from R6 task #72. The market score has not run. The current
no-collection instruction remains in force.

The fix was reviewed statically. No test suite or scoring command was run.
