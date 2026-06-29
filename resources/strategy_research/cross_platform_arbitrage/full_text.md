# Cross-Platform Weather Market Research

## Platform Summary

Four major US platforms offer temperature prediction markets:
- **Kalshi** — NWS Climate Report (CLI) resolution
- **Polymarket** — Weather Underground resolution
- **Robinhood** — Weather Underground resolution
- **Interactive Brokers (IBKR)** — Weather Underground resolution

## Critical Finding: Different Resolution Sources

**Kalshi and the other three platforms do NOT use the same temperature data to settle contracts.** This means the same city on the same day can settle at different temperatures across platforms.

### Kalshi → NWS Climate Report (CLI)
- Official daily climate summary from NWS
- Quality-controlled by NWS meteorologists
- Uses ALL available data: METARs, 6-hour highs/lows, 24-hour highs/lows, DSMs, one-minute observations
- Time standard: Local Standard Time year-round (1h shift during DST)
- More accurate — captures temperature spikes between hourly reports

### Polymarket, Robinhood, IBKR → Weather Underground
- Uses the "History" tab on wunderground.com
- Only considers hourly METARs + special METARs (SPECIs)
- Does NOT incorporate 6-hour highs, 24-hour highs, or one-minute observations
- Time standard: Local clock time year-round (midnight-to-midnight)
- Simpler, less comprehensive

## The DST Wrinkle

During Daylight Saving Time (Mar-Nov):
- **Weather Underground**: New day starts at midnight local clock time
- **NWS (Kalshi)**: New day starts at 1:00 AM local clock time (= midnight CST year-round)

A temperature reading at 12:15 AM during DST belongs to the NEW day on WU but the PREVIOUS day on Kalshi.

## Implications for Arbitrage

True cross-platform arbitrage requires MATCHING resolution sources — meaning you need to know which contracts use which source and ensure the same underlying outcome settles identically.

**Matching platform pairs**: Polymarket, Robinhood, and IBKR all use Weather Underground, so cross-platform trades between these three share the same resolution basis.

**Kalshi is the odd one out**: Any trade between Kalshi and a WU-based platform carries "resolution basis risk" — the two sources can report different temperatures for the same day/station.

## Price Discrepancy Opportunities

Even with basis risk, there are documented opportunities:
1. **Rapid model updates** — Polymarket algo bots react to ECMWF updates in ~30 seconds; Kalshi may take 8+ minutes
2. **Different user bases** — Polymarket has more automated traders; Kalshi has more retail
3. **Unusual weather events** — Heat domes, cold snaps create large probability shifts where retail-heavy platforms lag

The suislanchez bot takes a pragmatic approach: same probability estimate, executed on whichever platform offers better price. Not pure arb, but execution optimization.

## Sources
- https://polymarketweather.com/blog/polymarket-kalshi-weather-arbitrage
- https://wethr.net/market-resolution
- Rothschild & Sethi (2016) — documented Intrade/Betfair disparities
