# Intraday Label-Operator Audit V1

## Outcome

The bound causal-panel observation stream and the bound ACIS daily-maximum
label are related but not interchangeable measurement operators. This audit
passed its source-identity and execution checks. It does not promote ACIS to an
authoritative Kalshi settlement label.

The quality-screened comparison contains 1,068 station-days across KLAX, KATL,
KAUS, KSEA, KBOS, KDEN, KMSY, and KPHX. The observation-stream daily maximum is
0.526 F away from ACIS on average and has a +0.418 F mean difference. Of these
days, 96.8% are within 1 F and 99.6% are within 2 F. At least one integer
threshold from 40 through 110 F changes state on 549 days. Therefore an
observed one-minute maximum cannot be treated as the ACIS outcome itself near a
one-degree contract boundary.

## Why the naive result was rejected

The unscreened intersection has 2,221 station-days and an apparent 1.366 F mean
absolute difference. That number mixes three different phenomena:

1. incomplete observation days, particularly at KAUS, KBOS, KPHX, KMSY, and
   KSEA;
2. a small systematic difference between the retained intraday observation
   stream and the ACIS daily operator; and
3. eight isolated raw Page-2 maxima that jump 6-51 F above the second-highest
   observation on an otherwise covered day.

The audit now reports all three scopes rather than deleting inconvenient rows.
A coverage-eligible day must contain an observation in every civil local clock
hour that exists on that date, including DST handling, and must have no gap
longer than 60 minutes. This leaves 1,076 days. The quality-screened view then
excludes eight suspect isolated maxima only from its comparison summary,
leaving 1,068 days. The original values and the unscreened summaries remain in
the evidence artifact.

## Raw spike finding

Two KLAX dates and six KATL dates contain a single Page-2 temperature 6-51 F
above the next-highest value. The locked raw records themselves contain these
values; this is not a CSV parser, compression, or line-ending artifact. The
adjacent minute records immediately return to the prior temperature. These
source anomalies can make `max_temp_so_far_f` permanently wrong for the rest of
a decision day unless feature construction applies a causal quality rule.

The affected dates are:

- KLAX: 2025-09-11 and 2026-05-24
- KATL: 2025-11-11, 2025-11-29, 2025-12-29, 2026-01-03, 2026-03-17, and
  2026-04-28

No raw bytes were edited and no label was substituted.

## Limits

Coverage is uneven. Only 33 KPHX and 66 KBOS station-days pass the strict
full-day coverage rule, while KLAX contributes 284 quality-screened days. The
pooled result therefore is descriptive, not a station-balanced performance
claim. The station-equal mean absolute difference is 0.520 F, close to the
pooled 0.526 F result, but the small complete-day samples still limit
station-specific conclusions.

ACIS remains the repository's non-authoritative research proxy. Before Kalshi
comparison, the project must bind each contract to its captured settlement
rules and verify the exact daily observation product and revision policy those
rules specify.

## Reproducibility

- Audit program: `scripts/research/audit_intraday_label_operator_v1.py`
- Frozen inputs: `configs/intraday_label_operator_audit_v1.json`
- Evidence: `audit.json`
- Evidence SHA-256:
  `2cfa082ce0ea191b7787a858c68691aa70954ae973b34310593408101cc4cb94`
- Focused tests: 3 passed
- Audit verdict: `PASS`
- Finding: `OBSERVATION_AND_LABEL_OPERATORS_DIFFER`

## Next action

Add a predeclared, past-only spike-quality rule to causal feature construction,
rebuild the bounded station panels, and rerun the operator-aware benchmark.
Then verify exact settlement-source rules before opening Kalshi prices for the
new model comparison.
