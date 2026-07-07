# Strategy Status

Status: **researching** — Edge A analysis complete; Phase 2 hypothesis discovered

## Latest Result (2026-07-07) — Edge A Analysis

### Original Hypothesis (FALSIFIED)

**Edge A (GFS prob_max vs market price)**: GFS prob_max is NOT a calibrated precipitation probability — it's a raw GEFS ensemble member count. Both GFS and market achieved identical 90% directional accuracy on 60 KXRAINNYC daily events. When they disagreed (12 events), neither side was more accurate than 50/50. **No tradeable edge found.**

### Discovered Hypothesis (Phase 2 — Promising)

**Rain overpricing pattern**: The KXRAINNYC daily market systematically prices rain events at $0.99, but actual measurable rain occurs only ~79% of the time (23/29 events). This creates a candidate edge: sell YES / buy NO when the market is at $0.99.

| Metric | Value |
|--------|-------|
| Events at $0.99 | 29 |
| Actual rain rate | 79.3% (23/29) |
| Overpricing | 20.7% |
| EV per share (taker) | +$0.18 |
| EV per share (maker) | +$0.20 |

**Caution**: Only 29 events, May-Jun 2026. Needs seasonal and multi-city validation.

### Key Market Structure Discovery
KXRAINNYC daily rain is **strongly bimodal**: prices are either $0.01 (expecting dry) or $0.99 (expecting rain). Zero markets priced between $0.20 and $0.80 in the 60-event sample. This is fundamentally different from KXHIGH temperature markets which have continuous bracket distributions.

## Known Risks
1. Small sample (60 events, only 2 months)
2. Potential seasonal bias (May-Jun is spring, rain rates differ)
3. Settlement window alignment: ACIS calendar day vs Kalshi 24h observation window may not perfectly match
4. Only tested on NYC daily rain — needs multi-city replication
5. The market may price correctly within the T-24h to close window — a $0.99 price at T-24h may change before settlement

## Next Actions
1. Phase 2: Collect more historical KXRAINNYC data (expand beyond 60 events)
2. Phase 2: Test monthly rain markets (KXRAINNYCM, KXRAINLAXM, etc.)
3. Phase 2: Multi-city validation on KXRAINLAX / KXRAINSEA daily rain
4. Test seasonality: run the overpricing analysis on Jan-Apr vs May-Jun vs Jul-Sep data
