# Causal Observation Quality V1 — Predeclared Repair

## Defect

The label-operator audit found eight isolated values in locked NCEI Page-2 raw
records. Each jumps 6-51 F above the surrounding one-minute temperature and
immediately returns. Because the causal panel uses an accumulating daily
maximum, one such source value can contaminate every later decision that day.

## Frozen rule

Raw inputs remain byte-for-byte unchanged. At each decision, only observations
already assumed available may participate. A candidate more than 5 F from the
median of at least three preceding observations in ten minutes is temporarily
untrusted. It enters the feature stream only if another observation within the
next five observation minutes, also already available by the decision, is
within 2 F of the candidate.

This is causal with respect to the decision: it never inspects a record that is
not yet assumed available. A genuine abrupt shift is delayed until confirmed;
an isolated spike is excluded from current, slope, and maximum-so-far features.

## Acceptance checks

1. All source rows and hashes remain untouched.
2. The eight known isolated maxima do not enter affected decision features once
   their contradicting next observations are available.
3. A synthetic sustained step is accepted after causal confirmation.
4. The independent panel validator reconstructs the rule without importing the
   builder implementation.
5. Builds are deterministic, and configurations without the policy preserve
   the legacy behavior contract.

## Claim limit

This repairs a bounded feature-construction defect. It is not evidence of model
skill, settlement correctness, or market profitability. Models must be rerun
after the corrected panels are built.
