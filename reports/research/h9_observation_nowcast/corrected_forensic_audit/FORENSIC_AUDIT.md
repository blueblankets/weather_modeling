# H9 Corrected Forensic Audit

## Verdict

The published H9 strategy is **not verified**. Its reported aggregate edge does
not disappear when entry arithmetic is corrected, but the surviving signal
depends on forecast values that have no model-run or publication lineage in the
H9 dataset. The causal observation-only replacement is not statistically
significant.

This audit freezes the published April-June 2026 test period and its selected
parameters: a 3 F margin and a midpoint filter from 20 to 80 cents. It does not
retune the policy.

## Corrected Results

| Variant | Trades | PnL | Sign-flip p | 3-day block p | 7-day block p | 95% date-bootstrap CI |
|---|---:|---:|---:|---:|---:|---:|
| Published mixed signal | 89 | $13.97 | 0.01497 | 0.01717 | 0.01975 | [$1.60, $26.37] |
| Mixed signal, excluding Chicago/Houston station mismatches | 74 | $13.94 | 0.00724 | 0.00708 | 0.00940 | [$3.10, $25.05] |
| Observation only | 134 | $8.32 | 0.15497 | 0.14358 | 0.13298 | [-$7.41, $24.14] |
| Observation only, excluding station mismatches | 111 | $9.04 | 0.10464 | 0.07886 | 0.06565 | [-$4.82, $22.96] |

All inference uses one million fixed-seed draws at the event-date level and
includes every zero-trade date in the 91-day test calendar.

## Critical Defects

1. The saved trade file is corrupted at row level. The script obtains a NumPy
   view with `test_trades["pnl_taker"].values` and shuffles it in place. All 93
   saved rows have a PnL that does not match their own outcome and entry. The
   total survives because a permutation preserves the sum; city and checkpoint
   attribution do not.

2. The original entry calculation uses `min(midpoint, ask)`. That ordinarily
   selects the non-executable midpoint, despite being described as
   conservative. This audit executes at the YES ask, applies
   `0.07 * price * (1-price)`, and rounds the one-contract account debit up to
   the next cent.

3. Four duplicate Chicago rows were counted as separate trades.

4. The mixed signal uses `ensemble_mean_f` from Open-Meteo Historical Forecast
   best-match values joined by valid hour. H9 preserves no model cycle,
   publication timestamp, source-object timestamp, or run-selection rule.
   Sixty-two of the 89 corrected mixed-signal trades use a forecast component
   above the observed maximum. Its significant PnL therefore cannot certify a
   causal strategy.

5. Chicago uses ORD/KORD observations while the canonical KXHIGHCHI settlement
   mapping is KMDW. Houston's file named `KHOU_asos_1min.csv` is byte-identical
   to `IAH_asos_1min.csv`, so it is IAH evidence rather than KHOU evidence.

6. The observation window resets at midnight UTC rather than the settlement
   station's local midnight. It can include the prior local afternoon for
   western stations. IEM `valid_utc` is an observation-valid timestamp, not a
   preserved market-participant receipt timestamp.

7. The published summary is internally contradictory: its JSON verdict is
   false because the original permutation gate fails, while the prose report
   calls the hypothesis confirmed.

## What Survives

There is a useful lead here, not a verified strategy. Corrected executable
arithmetic leaves a strong association in the mixed forecast-observation rule.
Removing the uncertified forecast removes significance, which identifies the
next experiment precisely:

1. Substitute a NOAA-native forecast trajectory whose GRIB and index objects
   were available before the signal.
2. Use the actual settlement station and a local-day observation window.
3. Apply a conservative observation receipt delay and execute at a later exact
   Kalshi ask.
4. Freeze the resulting rule on core-city development data.
5. Evaluate once on untouched geographic stations with date-block inference.

The machine-readable results and corrected trades are in this directory. The
reproducer is
`scripts/research/audit_h9_observation_nowcast_corrected.py`.
