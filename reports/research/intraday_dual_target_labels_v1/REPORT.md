# Intraday Dual-Target Labels V1

## Result

`PASS_TARGETS_SEPARATED`

The label layer contains one row for every station/date in the eight bound
303-day weather-label series, while keeping weather development targets and
historical market payouts in separate fields.

| Measure | Count |
|---|---:|
| Rows | 2,424 |
| Stations | 8 |
| Distinct dates | 303 |
| Exact captured Kalshi payouts | 1,132 |
| Captured events with missing expiration value | 20 |
| Station-dates with no captured market event | 1,272 |
| Exact payout/ACIS matches | 1,131 |
| Exact payout/ACIS mismatches | 1 |

The sole disagreement remains KLAX 2026-01-04: ACIS/later corrected CLILAX is
62°F, while the exact historical Kalshi payout is 63°F.

## Safety contract

- `weather_proxy_acis_f` is always labelled non-authoritative for Kalshi.
- `market_payout_f` is populated only from a captured, internally consistent
  Kalshi expiration value.
- A missing market payout remains empty even when the weather proxy exists.
- Agreement and difference fields remain empty without an exact payout.
- A later weather revision cannot overwrite the captured market payout.
- Every market event is bound to the hash of its complete market-record set.

The deterministic output is
`data/processed/intraday_dual_target_labels_v1/dual_target_labels_2025-09-01_2026-06-30.csv.gz`,
72,279 bytes, SHA-256
`950fbfa73a78a5dec440f64b656ad8c06de5087bbaac7270fb0cacb57ee2af08`.

## Verification

The independent validator rereads the eight hash-bound weather label sources
and the 108.7 MB raw market evidence, reconstructs every row, enforces the
exact schema and sort order, and rejects payout imputation or proxy
substitution. Validation is `PASS`; nine focused builder/validator tests pass.

## Use in modeling

Weather-model development may use the ACIS column only under its explicit
proxy claim. Historical contract scoring must filter to
`market_payout_exact == 1` and use `market_payout_f` or the captured bracket
`result`. Missing payouts are not eligible for market-performance evaluation.
