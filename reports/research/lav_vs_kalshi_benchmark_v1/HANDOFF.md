# Handoff — LAV versus Kalshi benchmark v1

## Frozen outcome

- C1 improves on C0 descriptively on the exact covered subset at +30, +45, and
  +60 minute assumed LAV lags.
- Kalshi's normalized candle-BBO midpoint distribution scores substantially
  better than C0 or C1.
- Only 19 complete exact-time decisions per lag survive across two KLAX dates.
- Informational and incremental conclusions are below the frozen coverage gate.
- Executable value is not testable from one-minute candles.
- Historical LAV receipt timing remains uncertified.

Overall: `NOT_TESTABLE_FOR_PROMOTION`.

## Reproduce

```powershell
..\.venv\Scripts\python.exe scripts\research\benchmark_lav_vs_kalshi_v1.py
..\.venv\Scripts\python.exe -m pytest tests\test_benchmark_lav_vs_kalshi_v1.py -q
..\.venv\Scripts\python.exe scripts\research\audit_lav_vs_kalshi_benchmark_v1.py
```

The run is offline and hash-bound. It does not fetch market/weather data, place
orders, or mutate the frozen LAV artifact.

## Next evidence

1. Resolve LAV live-first receipt timing and live/archive parity under the
   already frozen source-parity protocol.
2. Capture complete contract ladders with sequenced order-book/trade/lifecycle
   messages around future source-ready events.
3. Obtain at least 20 eligible station-date events across 20 dates and four
   stations before interpreting comparative or incremental-information tests.
4. Use a separately frozen genuinely fresh weather confirmation period; do not
   tune the four-field LAV family on these exposed dates.

Do not convert the normalized bid/ask sensitivities into fills or PnL. Do not
merge this branch to `main` without lead review.
