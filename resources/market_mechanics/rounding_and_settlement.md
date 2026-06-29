# Rounding and Settlement

## Temperature Reporting
The official NWS daily high temperature is reported as a whole integer in degrees Fahrenheit. The ACIS API returns temperatures as integers (e.g., `"68"` as a string). There is no decimal precision in the official settlement value.

## Kalshi Bracket Mechanics

### Strike Types
1. **Less** (`T<num>` with cap_strike): The bracket resolves YES if `actual_temp < cap_strike`. Examples: `< 58`, `< 60`
2. **Between** (`B<num>` with floor_strike + cap_strike): The bracket resolves YES if `floor_strike <= actual_temp <= cap_strike`. Examples: [62, 63], [64, 65]
3. **Greater** (`T<num>` with floor_strike): The bracket resolves YES if `actual_temp >= floor_strike`. Examples: `>= 65`, `>= 67`

### Inclusive Upper Bound (Critical)
The Between bracket uses an INCLUSIVE upper bound. This means:

```
Between[60, 61]: actual_temp=61 → WINS
Between[60, 61]: actual_temp=62 → LOSES
```

This is NOT the more common `[low, high)` half-open interval found in many programming contexts. Using `[low, high)` as in the existing repository's original code will misclassify all events where the actual temperature equals the cap_strike.

### Boundary Overlap
Because Between uses `<= cap` and Greater uses `>= floor`, the following scenario occurs when actual_temp equals exactly the boundary:

| Date | Ticker | Type | Range | Actual | Result |
|---|---|---|---|---|---|
| 2025-02-09 | T66 | Greater | >= 66 | 66 | YES |
| 2025-02-09 | B65.5 | Between | [65, 66] | 66 | YES |

Both brackets resolve YES. Kalshi's system handles this correctly, but any reconstructed bracket_won logic using `[floor <= value <= cap]` for Between will also show both winning. For PnL simulation, always use Kalshi's `result` column when available.

### NaN strike_type Recovery
About 9 rows per 3000 have NaN in the `strike_type` column but still have valid bracket_tickers and result data. Recovery rules:
- `-B<num>` → Between, floor = floor(num), cap = floor(num) + 1
- `-T<num>` where result=yes and actual >= num → Greater, floor = num
- `-T<num>` where result=yes and actual < num → Less, cap = num

## Probability Sum
The sum of all bracket midpoint prices for a single event should approximate $1.00 (accounting for vig). In the collected KLAX dataset, sums typically range from 0.98 to 1.02 across 4-7 brackets per event.

## Price Fill Mechanics
- **YES bid**: The price at which you can sell a YES contract (someone is willing to buy at this price)
- **YES ask**: The price at which you can buy a YES contract
- **Midpoint**: (bid + ask) / 2 — a research proxy, NOT a fillable price
- **To buy NO at T-24h**: Pay (1 - YES_bid) if you sell YES at the bid. This is equivalent to buying NO at (1 - YES_bid)
- **Spread**: Typical between-bracket spread ~2.9 cents

A PnL simulation MUST test at least the bid (worst fill for selling YES) and midpoint (optimistic) to bound realistic outcomes. Limit orders placed at the ask represent best execution but may not fill.
