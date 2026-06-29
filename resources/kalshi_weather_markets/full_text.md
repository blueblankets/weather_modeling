# Kalshi Weather Markets: Full Notes

## Market Structure

Kalshi offers temperature event contracts for major US cities. Each contract is tied to a specific weather station at a major airport. The most actively traded families include:

- **Daily High Temperature** (ticker prefix: `KXHIGH`) — contracts on the official daily maximum (high) temperature
- **Daily Low Temperature** (ticker prefix: `KXLOW`) — contracts on the official daily minimum (low) temperature

Each contract series for a given date and city consists of multiple "buckets" (brackets). Each bucket is a YES/NO binary: "Will the official temperature fall within this range?"

### Bucket Types

Three strike types, determined from the ticker name:

| Ticker Pattern | Strike Type | Meaning | Example |
|---|---|---|---|
| `-B<num>` | Between | `floor <= actual <= cap` | `KXHIGHLAX-25MAR15-B60.5` → floor=60, cap=61 |
| `-T<num>` with floor_strike | Greater | `actual >= threshold` | `KXHIGHLAX-25MAR15-T65` → floor=65, actual >= 65 wins |
| `-T<num>` with cap_strike | Less | `actual < threshold` | `KXHIGHLAX-25MAR15-T58` → cap=58, actual < 58 wins |

### Bracket Width

Interior "between" buckets are 2 degrees F wide. The ticker encodes the midpoint at .5 increments:
- `B60.5` → floor_strike=60, cap_strike=61 → bracket covers [60, 61] inclusive
- `B62.5` → floor_strike=62, cap_strike=63 → bracket covers [62, 63] inclusive

The open-ended tails are:
- `less` bucket: `< lowest_cap` (e.g., actual < 58)
- `greater` bucket: `>= highest_floor` (e.g., actual >= 65)

### Settlement Rule: INCLUSIVE Upper Bound

Empirically verified against Kalshi's `result` column (96.4% agreement, the remaining 3.6% are due to missing parsed ticker data on 9 rows):

- **Between**: `floor_strike <= actual_temp <= cap_strike`  
- **Greater**: `actual_temp >= floor_strike`
- **Less**: `actual_temp < cap_strike`

The inclusive upper bound for Between is critical. Using exclusive `< cap` (as some naive implementations do) misclassifies every event where actual_temp lands exactly on the cap boundary. In the existing codebase, this caused 148/423 events (35%) to have zero winners — a massive error.

### Boundary Overlap Edge Case

When actual_temp exactly equals a boundary value, both the `Between` bracket ending at that value AND an adjacent `Greater` bracket can both trigger simultaneously. Example:

- Date 2025-02-09, actual_temp=66.0
- `KXHIGHLAX-25FEB09-T66` → Greater: actual >= 66 → WINS
- `KXHIGHLAX-25FEB09-B65.5` → Between: 65 <= actual <= 66 → WINS

Kalshi's actual result column resolves this ambiguity, but stored floor_strike/cap_strike values will make both appear as winners. Any PnL calculation must either use the `result` column directly or implement Kalshi's exact settlement rule (which appears to give priority or use a slightly different boundary for greater/tail brackets).

In practice, this overlap happens ~102/426 events (24%). For PnL that counts "bracket lost = win for NO buyer", you must use Kalshi's `result` column, not a reconstructed bracket_won function.

### Price Sum Convention

The sum of all bracket mid-prices for a given event should equal approximately $1.00 (minus the exchange vig). In the collected data, sums are typically 0.98-1.02, confirming the buckets form a complete probability distribution.

### Data Sources for Ground Truth

The official settlement data comes from NWS/ACIS. ACIS API at `https://data.rcc-acis.org/StnData` provides daily max/min temperature with zero authentication, zero scraping.

Query format:
```
GET https://data.rcc-acis.org/StnData?sid=KLAX%20icao&sdate=2025-01-01&edate=2025-12-31&elems=maxt&output=json
```

Returns `[[date, temp], ...]` pairs. The temp is the official daily max in whole degrees F.

### T-24h Snapshot Convention

The existing strategy snapshots bracket prices ~24 hours before the event date (the observation window for that day's temperature). This is a natural anchor point because:
1. It's before most intra-day corrections
2. It's after the morning model runs
3. Most trading activity has settled for that day's contracts

The exact snapshot time in the dataset is stored as `candle_ts_utc` and `hours_from_target`.

## Important Quirks

### DST Observation Window Shift

The NWS Daily Climate Report observes the daily max over a specific 24-hour window:
- **Standard Time**: midnight to midnight LST
- **Daylight Saving Time**: 1:00 AM to 1:00 AM local time

This means the observation window shifts by 1 hour at DST transitions (March/November). If the hottest hour falls near the boundary, the reported max could differ by 1-3F from a naive "daily max" forecast. In practice, this affects ~4 days per year and the effect is small (~1-2F), making it a micro-edge at best.

### Actual Temperature Data Quality

The `actual_temp` column in the Kalshi CSV comes from two sources:
1. The direct `actual_temp` column (Kalshi-reported)
2. A merge with ACIS data

These don't always agree. About 378 rows have NaN actual_temp from the Kalshi source but get filled by the ACIS merge. Discrepancies of 0-1F exist between sources.

### NaN strike_type Rows

Approximately 9 rows per 3000 have NaN in the `strike_type` column. These rows still have valid bracket_tickers and Kalshi result data. They can be recovered by parsing the ticker name:
- `-Bnn.n` → `between` with floor = floor(nn.n), cap = floor(nn.n) + 1
- `-Tnn.n` → `greater` with floor = nn.n (if result=yes and actual >= num)

## Liquidity and Trading

Based on the collected data:
- Average spread on between brackets: ~2.9 cents (0.029 price units)
- Typical number of brackets per event: 4-7
- Market maker behavior: spreads tighten near event date, widen further out
- Volume varies significantly by city and season

## City Coverage

The existing data covers KLAX (Los Angeles International Airport). Other cities with Kalshi temperature contracts include:
- NYC (KXHIGHNY / KXLOWNY) — Central Park or JFK station
- Chicago (KXHIGHCHI / KXLOWCHI) — ORD station
- Others as launched by Kalshi

Each city has unique microclimate effects (see `resources/cities/` for city-specific notes).
