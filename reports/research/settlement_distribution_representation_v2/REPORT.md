# Settlement distribution representation V2

REPRESENTATION_DEFECT_IDENTIFIED_STAGE2_NOT_RUN

Stage 1 used the pinned corrected C1 rows, folds, labels, contract ladders, and
market-match population: 44,367 weather rows, 31,412 market rows, 840
station-dates, and eight stations. The authoritative continuous C1 bracket RPS
was reproduced at 0.08820384644044979.

The exact settlement-bin conversion is mathematically equivalent to the
authoritative bracket mapping. Rounding changed KMSY and tail bracket RPS by
0.000000000000000003 and 0.000000000000000000 respectively. Reproducing V1's
finite support without tilt also changed neither: its maximum bracket-vector
error was 4.44e-16. The saved V1 mean-tilted vectors were independently
reproduced with maximum error 8.20e-12.

Mean tilting is the identified regression source. On KMSY, bracket RPS changed
by +0.0178948632 (0.0797232732 to 0.0976181364), with a 95% station-date
bootstrap interval [+0.0134144972, +0.0221179517]. On tail-winning market rows,
the change was +0.0133511195 (0.0868530539 to 0.1002041734), interval
[+0.0101446106, +0.0164526527]. The wider support reduced these tilted losses
by only 0.0000551990 on KMSY and 0.0000196432 on tails. Rounding and finite
support contributed zero at the evaluated bracket precision.

The same pattern appears in weather CRPS: KMSY worsened by +0.1645784121 and
late-day weather CRPS worsened by +0.0638329220 under tilting, while the
untilted arms were identical to C1. The overall tilted bracket score improved
because other rows dominate the pooled average; that pooled gain does not clear
the KMSY/tail safety rule.

The safe frozen base is `ROUNDING_BIN_DISCRETE`, an unbounded integer-bin
encoding with analytic lower and upper tails and no mean forcing. Stage 2 was
not run because the required Stage 1 implementation/results commit and push was
blocked by automatic review after the current usage limit was reached. The
protocol checkpoint exists as commit `abdc81975d79ae3d938966c644024ecc697a522a`
and is pushed. The implementation, tests, and Stage 1 result files remain local
and uncommitted so they can be published before any successor fitting.

Focused tests: 6 passed. They cover contract boundaries, exact integer-bin
boundaries, tail conservation, canonical equivalence, tilt distinction,
station-date weighting, and independent saved-row reconstruction. The large
ignored artifact is recorded in `METRICS.json` and was not committed.
