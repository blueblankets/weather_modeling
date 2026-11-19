# Fixed-median uncertainty using earlier archived quotes

**Historical development gate passed. The 90% objective remains open.** Using earlier quotes with the same uncertainty translation closed 7.24% of the original all-decision gap. The candidate changed the shape of each distribution while keeping the original C1 predicted high as its latent median. This is a market-assisted result on an exposed historical cohort.

| Evaluation | Decisions | C1 RPS | Updated RPS | Kalshi RPS | Gap recovered |
|---|---:|---:|---:|---:|---:|
| All original decisions with exact C1 fallback | 31,412 | 0.08820 | 0.08591 | 0.05654 | 7.24% |
| Eligible subset against its own as-of midpoint | 26,892 | 0.08894 | 0.08612 | 0.05813 | 9.16% |
| After 14:00 local, original market comparator | 10,066 | 0.05662 | 0.05317 | 0.02141 | 9.79% |
| Open-ended winning brackets | 4,832 | 0.08685 | 0.08316 | 0.07335 | 27.38% |

Overall RPS improved by 0.002294, with a station-date paired 95% interval of [-0.002881, -0.001675] for candidate minus C1. Seven airport averages improved. Phoenix had a small adverse change of +0.000355, with interval [-0.000692, +0.001442], within the predeclared guard. New Orleans improved by 0.001433, and the open-ended winning brackets improved by 0.003697. Both previously problematic slices improved. Full-cohort bracket-pick accuracy rose from 49.43% to 50.44%, versus 65.93% for the original market comparator. `METRICS.json` has all registered slices.

## Input and verification

Each of six contracts used the latest valid candle closing quote at or before the decision and no more than 15 minutes old. Eight archived CSVs match their original hashes. There were 26,892 accepted ladders and 4,520 exact C1 fallbacks. At all 10,652 same-minute benchmark decisions, the earlier selector reproduced the original midpoint vector to floating-point tolerance. No sources were downloaded. No parameters were fitted on these outcomes and no forecast high was changed.

The preregistration and code were pushed at `c9567b613ff6e671fcefcedcb6ad27859676c19b` before scoring. Nine focused tests across the three protocols passed. A second calculation checked all 31,412 probability vectors and reproduced all-row RPS and both aligned-subset scores. It also verified the cutoff and elapsed candle time on every selected quote, and all fallback vectors. Local frozen arrays SHA-256 is `7adca865a5d7e94869d8583aa426f93dac5b95dcfa5a5c4a6026ed43e3f7c0ce`. Individual quote and prediction rows remain local.

## Interpretation

The original 90% target is RPS 0.059706. The new score is 0.085910. Same-quote comparison shows how much of the gap this particular market confidence shape closed at the existing C1 median. Most of the gap remains. The causal portion attributable to forecast location, independent uncertainty signals or settlement operator effects is unresolved. The full-cohort market comparator contains 20,760 historical quotes matched later than the decision. The aligned subset addresses this fairness concern and gives a similar recovery fraction.

The clock restriction uses archived candle end times, and original live receipt and rule-effective settlement versions are not certified. This result does not establish production skill. An independent audit and genuinely untouched comparison are needed before promotion. The gap objective remains an uncertainty-only research priority. No later general-accuracy work was started.
