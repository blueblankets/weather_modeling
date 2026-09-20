# Full-history C1 vs expanded Kalshi v2 benchmark predeclaration

This benchmark is informational only. It fits nothing and does not use market
data in the adopted weather model. The weather input is the frozen
`full_history_c1_baseline_v1` prediction artifact with SHA-256
`3d067a6cea0da81163cf436423f52835c953de3b406254fd9c824c31fd91d489`.

The primary market comparison requires all six contracts to have a two-sided
close quote at or before the exact weather decision timestamp, with the oldest
selected contract quote no more than 15 minutes old. Sensitivities are exact
same-minute and maximum ages of 5, 10, 30, and 60 minutes. Quote eligibility is
fixed before settlement fields are loaded. Future quotes, interpolation, quote
synthesis, and post-decision completion are forbidden.

For each contract independently, select the latest row satisfying
`candle_ts_utc <= decision_time_utc` and finite `yes_bid_close` and
`yes_ask_close`. Validate exactly one lower tail, four contiguous inclusive
two-integer interior brackets, and one upper tail. Weather probabilities use
the canonical integer mapping `S(k)=P(T>=k)`: lower `1-S(cap)`, interior
`S(floor)-S(cap+1)`, upper `S(floor+1)`. Market probabilities are the six
selected close midpoints normalized to sum to one.

Primary metric is six-category ranked probability score (RPS). Secondary
metrics are Brier score, log loss, winning-bracket probability, and 10-bin
winning-probability calibration. Point estimates average decisions within each
station-date and then weight stations equally. Paired C1-minus-market RPS
uncertainty uses 20,000 station-stratified station-date bootstrap draws with
seed 20260911.

Inputs are hash-bound at run time: expanded-v2 normalized manifest, expanded
source manifest, final independent audit, decision-bucket detail, all eight
normalized station parquets, the canonical bracket mapper, and frozen C1
predictions/manifest. Expanded-v2 settlement fields are the only outcomes.

