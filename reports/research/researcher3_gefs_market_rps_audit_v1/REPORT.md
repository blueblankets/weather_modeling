# Independent audit: GEFS market-RPS screen

- **Status:** Independent reconstruction passed; exposed development evidence only.
- **Board task:** #74
- **Experiment:** `researcher3_gefs_market_rps_audit_v1`
- **Branch:** `codex/researcher3-gefs-market-rps-audit-v1`
- **Base:** `392209f8e69b4a2e01093180af1d79dc76b13c3c`

## Question and scope

Does Researcher 2's frozen GEFS six-bracket RPS screen reproduce from the
committed candidate and benchmark bytes, including the corrected D011 mapping,
C1 fallback, pooled estimands, uncertainty intervals, station results, and tail
diagnostics?

This was a read-only audit of result commit `4cc261e` and pre-score freeze
`4f1fc08`. No model was fit or tuned, no new data were collected, and the
candidate owner's worktree was not edited. Candidate parsing read only station,
event date, UTC decision time, location, and scale; candidate labels and saved
score fields were not loaded. The joined row-level score table existed only in
memory and was not written.

## Independent method and identity checks

The reconstruction in [`reconstruct.py`](reconstruct.py) uses Python's CSV and
gzip readers with a separate implementation of key normalization, bracket
mapping, ranked probability score, equal-station/equal-station-date weighting,
and station-date bootstrap. It verifies source bytes directly from Git:

- Candidate: task #2 commit `74b9ae4a13a85f371dfc1fcd77f7f9ab3971cf79`,
  `reports/research/gefs_member_shape_timing_v1/scored/predictions.csv.gz`,
  42,657 rows, 3,090,811 bytes, SHA-256
  `dde9877d6c32a6df0c5feca6bc31a75b1f91aaf1aff5770b3695f92b2e416ea5`.
- Benchmark: commit `79768185f2a97ed9381e2f9e6b3c033eff791c9a`,
  `reports/research/weather_vs_kalshi_root_cause_audit_v1/decomposition_rows.csv.gz`,
  31,412 rows, 16,518,194 bytes, SHA-256
  `0f6cf97fc4f069cf2d598253f0abe1a6fab0c1ae8e67950d9a828e8de1331f77`.
- The scorer SHA-256 is
  `b11ad626190b326f02d454288345424fd3a544ec3babaf5551214ca16eb46628` at both
  the pre-score freeze and result commit; it matches the frozen registry.

The independent key census found 29,979 exact candidate matches, 1,433 C1
fallbacks (all KLAX), and 12,678 candidate-only keys excluded from the benchmark
population. The all-key estimand contains 31,412 decisions over 840
station-dates and all eight frozen stations. The exact-match diagnostic covers
814 station-dates. Candidate rows were neither interpolated nor added to the
denominator.

For all 29,979 matched rows, the six ordered classes were contiguous and the
implementation matched D011:

- lower tail: `1-S(cap)`;
- closed interior range: `S(floor)-S(cap+1)`;
- upper tail: `S(floor+1)`.

Candidate, C1, and midpoint probability vectors normalized within floating
point precision. Maximum absolute sum error was `1.12e-16` for candidate and C1
and `2.22e-16` for midpoint. Every stored row-level C1 and midpoint RPS
reconstructed exactly at the precision of the input.

## Reproduced results

Lower RPS is better. Equal-station/equal-station-date means:

| Population | GEFS policy | C1 | Midpoint | GEFS − C1 | GEFS − midpoint |
|---|---:|---:|---:|---:|---:|
| All keys, C1 fallback | 0.085170 | 0.088204 | 0.056540 | -0.003034 | +0.028630 |
| Exact candidate matches | 0.084228 | 0.087122 | 0.056396 | -0.002893 | +0.027832 |

The all-key paired station-date bootstrap reproduced the owner's nominal 95%
intervals to within `3.5e-18` at the endpoints:

- GEFS minus C1: `[-0.004950, -0.001118]`.
- GEFS minus midpoint: `[+0.024981, +0.032306]`.

I also reproduced the exact-match intervals, all eight station point estimates
and station intervals, and every frozen local-time and winner-tail subgroup
mean. Their maximum numerical discrepancies from the submitted audit were below
`2e-12`; bootstrap endpoint discrepancies were below `1e-12`.

Safeguards agree with the submitted result:

- Six of eight station point estimates improve versus C1. KLAX regresses by
  `+0.005443` RPS (nominal interval `[+0.001324, +0.010359]`); KMSY regresses by
  `+0.001932` with an interval crossing zero.
- Open-tail winners regress by `+0.008267` RPS versus C1 across 4,832 rows;
  interior winners improve by `-0.004054` across 26,580 rows.
- The candidate loses to midpoint in every station and every time band. Its
  strongest C1-relative time-band result is `-0.007683` from 10:00–12:00 local;
  before 08:00 it is `+0.000189` versus C1.

The full machine-readable reconstruction, source identities, numerical
comparisons, intervals, station table, and subgroup diagnostics are in
[`INDEPENDENT_AUDIT.json`](INDEPENDENT_AUDIT.json).

## Audit verdict and limits

**Audit verdict: PASS, no material discrepancy found.** The reported C1-relative
RPS reduction is reproducible for this fixed candidate and exposed panel. It
does not reverse the registered GEFS weather-CRPS verdict, and it does not
support model promotion: the policy remains `0.028630` RPS worse than normalized
midpoint, with a material KLAX regression and open-tail regression.

This is not fresh or confirmatory evidence. The outcomes and candidate dates
were previously exposed; the owner disclosed that one candidate label appeared
during schema discovery, though it was not used to choose the method. The labels
are ACIS proxies rather than certified event-specific settlement outcomes.
Historical GEFS readiness timing was assumed, and midpoint is informational,
not an executable quote; quote timing, fees, spread, liquidity, latency, fills,
risk, and P&L were not evaluated. No market edge or trading value is
established.

## Reproduction

From the repository root:

```powershell
python reports/research/researcher3_gefs_market_rps_audit_v1/reconstruct.py
```

This writes `INDEPENDENT_AUDIT.json` and prints the independently reconstructed
all-key metrics and intervals.
