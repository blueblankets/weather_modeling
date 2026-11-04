# Researcher 1 #79 — market-RPS screen of saved Researcher 5 #51 output

Status: **NO ADVANCE**. This was one frozen, no-fit, no-collection evaluation
of the saved #51 forecast against the existing market panel. It does not
confirm a live settlement or trading edge.

## Result

The exact 31,412-row panel covered 840 station-dates across eight stations.
The candidate matched 29,979 rows. On the exact 1,433 missing rows (all KLAX
across 34 station-dates), both the candidate policy and B comparator used the
same stored corrected C1 probabilities. The fallback key hash matched the
predeclared SHA-256 `b8d42d8781757d5580dd922e4566aef7f6a5e1fa5286110b2179f2fef2060229`.

| Policy | Equal-station/date RPS |
|---|---:|
| Saved #51 candidate + exact C1 fallback | 0.086859 |
| Family B + same C1 fallback | 0.088533 |
| Corrected C1 | 0.088204 |
| Normalized Kalshi midpoint | 0.056540 |

Candidate minus B was `-0.001674` RPS (95% paired station-stratified date
bootstrap CI `[-0.002145, -0.001210]`). This passes the frozen `-0.001`
practical threshold against B. Candidate minus midpoint was `+0.030320` (CI
`[+0.026154, +0.034782]`), a clear loss to the market benchmark. The candidate
improved on B at seven of eight stations, but at zero of eight stations did it
improve on midpoint; all eight station intervals for candidate minus midpoint
were wholly adverse.

The open-tail subset had 4,832 decisions: candidate RPS `0.101364`, B
`0.100533`, midpoint `0.073351`. The candidate was `+0.000832` worse than B,
within the frozen `+0.001` B safeguard, but `+0.028013` worse than midpoint,
failing the market tail safeguard. The complete gate failed on midpoint skill,
station safety, station gains, and the open-tail market comparison.

| Station | Candidate minus B | Candidate minus midpoint | 95% CI vs midpoint |
|---|---:|---:|---:|
| KATL | -0.002153 | +0.028462 | [+0.019095, +0.038750] |
| KAUS | -0.002765 | +0.028448 | [+0.014732, +0.043087] |
| KBOS | -0.000455 | +0.055006 | [+0.033443, +0.079441] |
| KDEN | -0.000250 | +0.021539 | [+0.013339, +0.030259] |
| KLAX | -0.002469 | +0.044812 | [+0.036183, +0.053917] |
| KMSY | -0.003771 | +0.021997 | [+0.012984, +0.031435] |
| KPHX | -0.001882 | +0.019966 | [+0.013194, +0.026920] |
| KSEA | +0.000357 | +0.022330 | [+0.013861, +0.030803] |

The candidate minus B point estimate was negative in all reported local-time
bands, but almost zero at 14:00 local and later (`-0.000183`). The largest
gain was 08:00–09:59 (`-0.004003`). Candidate minus midpoint remained adverse
in every time band, from `+0.025193` to `+0.034209`.

## Frozen method and provenance

The screen used the saved 71-threshold #51 survival vectors directly; it did
not fit, replay, tune, recalibrate, or select parameters. Preflight verified
the candidate and B each had 42,657 identical keys, the embedded B center
matched the original B predictions within `2.21e-12°F`, scales matched
exactly, and the saved candidate survival reconstructed from its frozen center
and scale within `5.0e-10`. The full market panel was scored using D011's
corrected integer bracket mapping. Stored C1 and midpoint RPS reconstructed to
their frozen benchmark references.

The pre-score protocol, scorer, and key-only preflight were committed and
pushed at `ad0275d19144299190a2b0bfcd51a2810d2c513d` before the one allowed
market score. The score used 20,000 paired event-date bootstrap resamples
stratified by station, seed `20260911`.

- Protocol SHA-256: `cd35d4b7f882af300a6793b010ef7d9663a232f485b56dfb80656a2d8055adb2`
- Scorer SHA-256: `a0e6162004a8e3a1f0030f7af497e6b1fd44a3f669995d8435f88dbb41870257`
- Key-only preflight SHA-256: `104bede4c14772b5182c843fb043a65d04cf36febd8f15be5c3125efeff1d8ff`
- Scored metrics SHA-256: `992e1a9d26efcf2f6fff69a979c96df7f6e6dd78c1300a573429c901e6a630d4`
- Scored row ledger SHA-256: `2fdf8d895e1dacad0044096a45a94140de45e7c4f1404397315763b5a9719ffa`
- Score manifest SHA-256: `8a3900af8a847ff23c6398511cee2d0ac2a7b9f589bcf1abcd3135e69fdb7b63`

## Interpretation and limits

Task #51's weather-proxy development improvement carries through as a small,
significant RPS improvement over B. It does not close the market gap: the
midpoint RPS is about 35% lower than the candidate's. Do not retune #51, add a
station override from these results, or treat the candidate as a market edge.

The benchmark panel has already been exposed by other retrospective screens,
including tasks #67 and #78. This result is not independent confirmation. The
#51 training target is an ACIS proxy, its historical source availability was
assumed, and exact Kalshi settlement-source parity remains uncertified. The
midpoint comparison omits spread, fees, liquidity, latency, fills, and risk.
No fresh station-dates were evaluated, no model was fitted, and no data were
collected.
