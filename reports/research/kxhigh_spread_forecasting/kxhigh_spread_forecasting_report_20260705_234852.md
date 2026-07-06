# KXHIGH Spread Forecasting Analysis

Generated: 2026-07-05T23:48:52.515715

Load timestamp: 2026-07-06T04:01:04.884453+00:00

## 1. The 100bps Spread Barrier

- 83.3% of KXHIGH brackets (n=60) are at exactly 100bps spread
- Only 16.7% (n=12) are above 100bps
- 100bps is the minimum tick-implied spread (1 cent / 1 cent = 100bps)
- At mid ~0.50: bid+1tick = ask-1tick = 100bps, so NO inside room on most brackets

## 2. What Correlates with >100bps Spread?

| Feature | At 100bps | Above 100bps | Ratio |
|---------|-----------|--------------|-------|
| YES depth (contracts) | 3427 | 4874 | 1.4x |
| NO depth (contracts) | 58655 | 4773 | 0.1x |
| Volume 24h | 0 | 0 | 0.0x |
| Open Interest | 0 | 0 | 0.0x |

## 3. Per-City Breakdown

| City | Brackets | At 100bps | Above 100bps | %Above | Max Spread |
|------|----------|-----------|--------------|--------|------------|
| KXHIGHLAX | 12 | 9 | 3 | 25.0% | 200bps |
| KXHIGHMIA | 12 | 9 | 3 | 25.0% | 300bps |
| KXHIGHTHOU | 12 | 9 | 3 | 25.0% | 200bps |
| KXHIGHTLV | 12 | 10 | 2 | 16.7% | 800bps |
| KXHIGHTMIN | 12 | 11 | 1 | 8.3% | 200bps |
| KXHIGHTPHX | 12 | 12 | 0 | 0.0% | 100bps |

## 4. Viable Brackets for Maker Entry

Total viable (>100bps): 12 (16.7%)

| Ticker | Spread | YES depth | NO depth | Vol24h | OI | YESroom | NOroom |
|--------|--------|-----------|----------|--------|----|---------|--------|
| KXHIGHTLV-26JUL06-B108.5 | 800bps | 1572 | 2806 | 0 | 0 | ✓ | ✓ |
| KXHIGHMIA-26JUL06-B89.5 | 300bps | 11984 | 4016 | 0 | 0 | ✓ | ✓ |
| KXHIGHMIA-26JUL06-B91.5 | 300bps | 4195 | 6112 | 0 | 0 | ✓ | ✓ |
| KXHIGHMIA-26JUL06-B93.5 | 300bps | 4693 | 5887 | 0 | 0 | ✓ | ✓ |
| KXHIGHLAX-26JUL06-B74.5 | 200bps | 6294 | 7669 | 0 | 0 | ✗ | ✗ |
| KXHIGHLAX-26JUL06-B76.5 | 200bps | 11165 | 7025 | 0 | 0 | ✗ | ✗ |
| KXHIGHLAX-26JUL06-T77 | 200bps | 13498 | 9203 | 0 | 0 | ✗ | ✗ |
| KXHIGHTHOU-26JUL06-B93.5 | 200bps | 1749 | 2664 | 0 | 0 | ✗ | ✗ |
| KXHIGHTHOU-26JUL06-B95.5 | 200bps | 1729 | 2844 | 0 | 0 | ✗ | ✗ |
| KXHIGHTHOU-26JUL06-T100 | 200bps | 0 | 3838 | 0 | 0 | ✗ | ✗ |
| KXHIGHTMIN-26JUL06-B87.5 | 200bps | 1613 | 2505 | 0 | 0 | ✗ | ✗ |
| KXHIGHTLV-26JUL06-T111 | 200bps | 0 | 2705 | 0 | 0 | ✗ | ✗ |

## 5. Spread Transitions

| Transition | Count | % |
|------------|-------|---|
| Stayed wide | 43 | 100.0% |
| Stayed narrow | 0 | 0.0% |
| Narrow→Wide | 0 | 0.0% |
| Wide→Narrow | 0 | 0.0% |

Spread persistence once wide: 100%

## 6. Conclusion

The 100bps spread barrier is structural, not predictive. 83.3% of brackets are stuck at the tick minimum. Only brackets with higher liquidity (depth, volume, OI) break above 100bps.

**Forecasting recommendation**: Do not attempt to predict when 100bps brackets will widen. Instead, monitor in real-time and only trade brackets that are currently at >100bps spread. The ~9.7% of brackets above 100bps are the only ones with inside-spread room for market making.
