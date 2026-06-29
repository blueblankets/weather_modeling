# Kalshi Weather Markets

## Overview
Prediction markets on daily high/low temperatures at major US airport stations. Contracts are YES/NO binary options on temperature falling within specific 2F-wide brackets.

## Key Facts
- **Contract types**: Daily High (`KXHIGH*`), Daily Low (`KXLOW*`)
- **Settlement**: NWS/ACIS official station data, whole degrees F
- **Bracket structure**: 2F wide interior buckets, open-ended tails
- **Boundary rule**: Between = inclusive upper bound (`<= cap`)
- **Tail types**: Greater (>= threshold) and Less (< threshold)
- **Overlapping brackets**: ~24% of events have boundary collisions where both a Between and a Greater bracket trigger

## The Big Quirks
1. **Inclusive upper bound** — many naive scripts get this wrong, causing 35% of events to have zero winners
2. **DST window shift** — observation window shifts by 1 hour at DST transitions
3. **Overlapping brackets on boundaries** — actual=66 triggers both Between[65,66] and Greater>=66. Use Kalshi's result column for PnL, not reconstructed logic
4. **NaN strike_type rows** (~9/3000) — recoverable from ticker name parsing
5. **Price sum** across brackets ≈ $1.00, minus vig

## Ground Truth Sources
- ACIS API (free, no auth): `https://data.rcc-acis.org/StnData`
- Kalshi API for market prices: no auth needed for public market data

## Market Structure
- Typical spread: ~2.9 cents on between brackets
- Data collected: Feb 2025 - Apr 2026 for KLAX (423 + 92 event dates)
- Most liquid at T-24h to T-12h before the event date
