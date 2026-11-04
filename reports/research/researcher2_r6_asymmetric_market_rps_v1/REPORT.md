# Researcher 2: R6 #55 asymmetric distribution market RPS

**Experiment:** `researcher2_r6_asymmetric_market_rps_v1`  
**Owner:** Researcher 2 / TropoQuill  
**Branch:** `codex/researcher2-r6-asymmetric-market-rps-v1`  
**Verdict:** **C1-relative bracket-score improvement on exposed data; market-beat gate failed.**  
**Collection:** None. The evaluation used only the committed R6 #55 candidate and existing benchmark artifacts.

## Question

Researcher 6's frozen asymmetric-logistic B distribution improved weather CRPS. This experiment tested whether that fixed candidate also improves six-bracket Kalshi RPS against corrected C1, and separately whether it beats the existing normalized midpoint benchmark. The candidate was not refit, recalibrated, or retuned here.

## Frozen method and inputs

The preregistration was pushed before scoring at `7d98c6e2a7e7e8ec792395f51d8286ad085296ee`. The candidate was task #55 commit `92b3c69d7976d076fd79ca1ed082db04746cead1`, prediction file SHA-256 `88450c3bb59007c3967d83483cd8d678f809133a5cbaa3c817446e7cf532bb46` (42,657 rows). The corrected market benchmark was commit `79768185f2a97ed9381e2f9e6b3c033eff791c9a`, artifact SHA-256 `0f6cf97fc4f069cf2d598253f0abe1a6fab0c1ae8e67950d9a828e8de1331f77` (31,412 rows).

The model used only exact-key B location, B scale, and #55's saved per-key skew. The integer bracket probabilities followed D011: lower tail `1-S(c)`, interior `S(c)-S(f+1)`, upper tail `S(f+1)`. The evaluator used the frozen C1 vector whenever a candidate key was absent. It did not read the candidate file's saved labels, CRPS, errors, or coverage for model construction. Joined row-level results were kept in memory and not persisted.

The identity check verified 29,979 exact matches and 1,433 fallbacks, all at KLAX. All 31,412 benchmark rows and 840 station-dates remained in the primary population. C1 and midpoint baseline RPS reproduced at `0.08820384644044979` and `0.05653957119684724` respectively, within the frozen tolerance. The primary C1 gate and informational midpoint gate were frozen in the registry before the score.

## Results

Lower RPS is better.

| Population | #55 policy RPS | C1 RPS | Midpoint RPS | Policy − C1, 95% CI | Policy − midpoint, 95% CI |
|---|---:|---:|---:|---:|---:|
| All 31,412 decisions; C1 fallback | **0.082924** | 0.088204 | 0.056540 | **−0.005280** [−0.007319, −0.003191] | +0.026384 [+0.022984, +0.029985] |
| 29,979 exact matches only | **0.081875** | 0.087122 | 0.056396 | **−0.005246** [−0.007297, −0.003177] | +0.025479 [+0.022060, +0.029070] |

The all-key C1-relative gate passed: 7/8 station means improved and no station-specific interval showed a significant regression. The candidate remained significantly worse than the normalized market midpoint; the market-beat gate failed. This is not an executable trading test.

| Station | Policy − C1 RPS | 95% station-date interval | Fallback rows |
|---|---:|---:|---:|
| KATL | −0.005080 | [−0.010784, +0.000608] | 0 |
| KAUS | −0.005927 | [−0.013518, +0.001619] | 0 |
| KBOS | −0.012151 | [−0.017121, −0.007307] | 0 |
| KDEN | −0.002835 | [−0.010166, +0.004647] | 0 |
| KLAX | +0.001262 | [−0.002884, +0.006132] | 1,433 |
| KMSY | −0.001545 | [−0.005161, +0.002106] | 0 |
| KPHX | −0.003123 | [−0.008704, +0.003097] | 0 |
| KSEA | −0.012840 | [−0.018046, −0.007546] | 0 |

The fixed outcome-tail diagnostic was adverse: policy-minus-C1 RPS was `+0.015346` over 4,832 open-ended lower/upper-tail outcomes, while it was `−0.007299` over 26,580 interior outcomes. Every frozen local-time band improved against C1; every one remained worse than the market midpoint. These subgroup effects are descriptive and do not justify a post-hoc tail rule.

## Interpretation

The asymmetric distribution's weather-CRPS improvement transferred to a modest exposed C1-relative bracket-RPS improvement under the exact C1 fallback policy. It did not close the market gap. The aggregate improvement concealed a material open-tail regression, consistent with the previously reported decline in central-90 coverage under #55.

Do not claim that #55 beats Kalshi. Do not tune a tail correction on these exposed dates. The active #59 composition has a separate frozen CRPS protocol; this score does not change its gates and should be treated as additional context for its tail diagnostics only.

## Limits and reproducibility

- Outcomes are exposed ACIS proxies, not verified event-specific Kalshi settlement records.
- Historical normalized midpoints are not executable quotes; fees, spread, fills, latency, liquidity, and risk were not evaluated.
- Historical source-ready timing for the candidate is not independently certified.
- No new weather or market data were collected.
- The scorer self-test passed (zero-skew identity, probability normalization, and RPS one-hot cases); Python compilation passed. No broader test suite was run.

Artifacts:

- Preregistration: `experiments/registry/researcher2_r6_asymmetric_market_rps_v1.json`
- Source binding: `reports/research/researcher2_r6_asymmetric_market_rps_v1/SOURCE_REGISTER.md`
- Aggregate-only result: `reports/research/researcher2_r6_asymmetric_market_rps_v1/AUDIT.json`
- Frozen evaluator: `scripts/research/evaluate_researcher2_r6_asymmetric_market_rps_v1.py`
