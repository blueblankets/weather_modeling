# Research brief: remaining-maximum analog distribution

**Experiment:** `researcher2_remaining_maximum_analog_v1`  
**Owner:** Researcher 2  
**Branch base:** `2d9def9597a9eebcecf7c918bd09693df52aab70`  
**Data policy:** existing committed/local data only; no collection, refresh, network request, or cross-worktree edit.

## Current problem

The weather distributions remain materially behind the normalized Kalshi midpoint on the exposed contract panel. Recent development results do not justify another calibration or market-pooling adjustment: the #53 and #55 weather pools changed market RPS by about 0.0001 with intervals crossing zero, while the scale-only and midpoint-temperature adjustments also missed their gates. Those methods and dates are now exposed; they will not be tuned again here.

The strongest weather-only development reference is the frozen R7 #53 C1+B center with chronological width. Its saved prediction file has 42,657 keys and exposes a full intraday daily-high distribution. The existing Stage-1 panel covers 2018-07 through 2026-06 and contains point-in-time `max_temp_so_far_f`, `consensus_remaining_max_f`, and the ACIS-proxy daily-high target. This supports one distinct representation test without adding source data.

## Routes considered

1. **Continue scale, tail, or market-pool calibration.** Rejected for this cycle. Tasks #76, #80, #81, #83, #84, and #85 found negligible or uncertain changes on exposed dates; R3 explicitly advised against more exact-time market-pool variants.
2. **Add another source family such as GOES, MRMS, or neighboring METAR.** Deferred. Several source or feature tasks remain active, and further model scoring needs verified receipt/feature-ready coverage. New collection is outside the user's current instruction.
3. **Model the remaining daily-high increment as a conditional empirical distribution.** Selected. A terminal maximum is a path-dependent target: the distribution of `final_high - current_asof_max` should change with local time, season, and forecast remaining-high potential. The representation is directly available from existing Stage-1 rows. It is distinct from #72's limited near-floor center correction, #54's five-minute trajectory booster, and the #15 discrete residual-shape family.

## Frozen scientific question

Can a same-station, same-civil-local-time, season-matched analog ensemble of historical `label_max_temp_f - max_temp_so_far_f`, selected by the current `consensus_remaining_max_f - max_temp_so_far_f` gap, improve the full distribution over frozen #53 on identical decisions?

The candidate treats the observed maximum as a **soft distribution origin only**. Historical negative increments remain in the analog sample because the observation maximum and ACIS target can use different measurement operators. No physical floor is imposed.

## Scope and limitations

The evaluation is the saved 42,657-row #53 OOF development panel and its 28 chronological folds. Training analogs must be from distinct station-dates strictly before the seven-calendar-day embargo, with fixed seasonal and local-time matching. The candidate falls back exactly to #53 when support is insufficient. The primary score is the same integer-threshold CRPS used by #53; station-date bootstrap uncertainty, station results, coverage, tails, support, and fallback are reported.

All labels and dates are exposed ACIS-proxy development evidence. Historical source receipt times and exact station settlement operators are not certified, and this experiment cannot establish a market edge, settlement-exact skill, or production readiness. No Kalshi prices enter the fit or score.
