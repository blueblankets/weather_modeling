# Existing-Data Observation-Age Width Adjustment

**Experiment:** `researcher2_observation_age_width_v1`  
**Board task:** #76  
**Owner:** Researcher 2  
**Research name:** TropoQuill  
**Status:** PREDECLARED; outcome scoring has not run.  
**Base branch:** `codex/researcher2-observation-age-width-v1`, from `9cba0d3c4e5b08278d203ba495c6c27c2d56b45c`

## Hypothesis

The committed #53 weather distribution may be too narrow when its latest quality-accepted surface-temperature observation is stale. A single pooled, strictly prequential width factor based on observation age may improve weather CRPS and six-bracket market RPS. The hypothesis is falsified if the fixed procedure fails the gates below. No market beat, executable edge, or deployment readiness is presumed.

## Data and scope

Use only the committed #53 out-of-fold predictions, the existing Stage-1 fixed-local-standard-time panel and its already prepared station observation records, and the existing corrected six-bracket benchmark. Do not request, download, collect, refresh, or ingest weather, market, or outcome data.

The weather evaluation includes all 42,657 exact #53 decision keys, eight stations, and 814 station-dates from 2026-02-03 through 2026-06-29. These are exposed historical development rows. The market screen uses all 31,412 frozen benchmark keys, with the committed candidate on 29,979 exact matches and the frozen C1 bracket vector on 1,433 unmatched KLAX keys. Do not interpolate, carry values forward, or alter either population.

## Frozen age feature and parity gate

For each exact candidate key, calculate age in minutes from its decision time to the observation time of the latest temperature record that:

1. belongs to the same fixed-LST settlement date;
2. has observation and assumed-availability timestamps no later than the decision;
3. passes `causal_isolated_spike_confirmation_v1`; and
4. is no more than 180 minutes old.

Use the accepted policy and implementation pinned in the source register. The archive’s 15-minute assumed delay remains an uncertified historical assumption. Age is missing exactly when the frozen panel’s `current_temp_f` is missing. Every nonmissing reconstructed value must match the Stage-1 `current_temp_f` to `1e-6 F`; any key, value, partition, or source-identity mismatch stops the run as `NO_SCORE`. The label-free preflight matched all 42,003 nonmissing temperatures and found 654 missing KLAX temperatures; missing ages use the #53 distribution exactly.

## Candidate and fitting procedure

Start from the committed #53 distribution: `prequential_location_f` as center and `candidate_scale_f` as scale. For age `a` and coefficient `beta`, define:

```text
factor(a, beta) = 1                                      if age is missing
                  min(2, exp(beta * ln(1 + max(a-15,0)/15))) otherwise
adjusted_scale = candidate_scale_f * factor(a, beta)
```

Once per UTC calendar day `D`, fit one pooled `beta` using only candidate rows whose decision time is strictly earlier than `00:00 UTC on D minus seven calendar days`. Require at least 1,000 training rows, 30 station-dates, and all eight stations; otherwise set `beta=0`. Choose among the fixed grid `0.00, 0.05, ..., 1.00` by minimum training integer-threshold CRPS, averaging decisions within station-date, dates within station, then stations equally. Ties within `1e-12` keep the smallest beta, so beta remains zero unless a positive value improves past CRPS. Do not choose stations, bands, seasons, or parameters after viewing evaluation outcomes.

For all rows calculate `S(k)=logistic((center-k)/scale)` at integer `k=40,...,110`. Weather CRPS is the sum of squared survival-probability errors over those thresholds, using the frozen `label_f`.

## Metrics and uncertainty

**Primary:** Equal-station/date weather CRPS for the age-adjusted distribution minus the unmodified #53 composite distribution. The #53 baseline must reproduce `0.8886623427517313 F` within `2e-12`.

**Market screen:** On the complete frozen six-bracket benchmark, calculate D011 bracket probabilities from the same logistic distribution on exact candidate matches and use C1 fallback otherwise. Report equal-station/date RPS minus corrected C1 and minus normalized Kalshi midpoint. Reproduce the frozen C1 and midpoint baselines `0.08820384644044978` and `0.05653957119684724` within `2e-12`. Midpoint comparison is informational and never establishes executable value.

Use paired station-date bootstrap intervals, independently resampling dates within each station: 4,000 replicates, fixed seed `20261105` for weather CRPS, `20261106` for candidate-minus-C1 RPS, and `20261107` for candidate-minus-midpoint RPS. Treat intervals as descriptive because all candidate rows and labels are exposed and overlapping work has already scored this development sample.

## Gates and interpretation

- Weather improvement gate: age adjustment lowers equal-station/date CRPS by at least `0.005 F`, the paired 95% interval upper bound is below zero, at least six of eight station means improve, and no station worsens by more than `0.02 F`.
- Candidate-versus-C1 market-score gate: candidate-policy RPS is lower than corrected C1 and its paired 95% interval upper bound is below zero.
- Market-midpoint beat: report whether policy RPS is below normalized midpoint and its paired interval upper bound is below zero. Even a pass is only an exposed-proxy score result, not a trading-edge or execution claim.
- Classify any weather-CRPS or candidate-versus-C1 deterioration as `REJECT_ON_EXPOSED_DEVELOPMENT_DATA`; classify insufficient gates without deterioration as inconclusive. A successful historical score only supports a development improvement.

## Fail-closed rules and limitations

Stop with `NO_SCORE` on any frozen commit, byte count, SHA-256, row count, unique-key count, station set, exact-match/fallback count, panel partition hash, or observation-age parity failure; invalid scales/probabilities; or failure to reproduce any frozen baseline. Score exactly one candidate and make no post-score changes to beta grid, thresholds, sample, gates, or fallback policy.

All dates are exposed development data. ACIS proxy labels are not independently verified event-specific Kalshi settlements. Observation availability follows an assumed archive delay rather than certified receipts. Historical normalized midpoint probabilities are not executable bids or asks. Fees, spread, slippage, latency, queue position, fills, liquidity, capital constraints, and risk are outside scope. No promotion, production-readiness, or trading-edge claim may follow from this experiment.

The frozen scoring implementation is [`evaluate_researcher2_observation_age_width_v1.py`](../../../scripts/research/evaluate_researcher2_observation_age_width_v1.py); exact inputs are listed in [`SOURCE_REGISTER.md`](SOURCE_REGISTER.md) and `experiments/registry/researcher2_observation_age_width_v1.json`.

## Amendment 001: source-register transcription correction

The first scorer invocation stopped before calculating any performance metric because the preregistered KAUS archive SHA-256 had a transcription error in its final character. The corrected SHA-256 is `80af205ca7785bc7449f3b37ad79e49ea1e631618a4a026a6837e2fa3b080be8`, which matches the frozen Stage-1 panel manifest and the local archive byte-for-byte. No score artifact was produced, and no model, sample, threshold, gate, or scoring rule changed. This amendment and corrected scorer are committed before the outcome-scoring rerun.
