# Rounding and Settlement

## Temperature Reporting
The official NWS daily high temperature is reported as a whole integer in degrees Fahrenheit. The ACIS API returns temperatures as integers (e.g., `"68"` as a string). There is no decimal precision in the official settlement value.

## Kalshi Bracket Mechanics

### Strike Types
1. **Less** (`T<num>` with cap_strike): The bracket resolves YES if `actual_temp < cap_strike`. Examples: `< 58`, `< 60`
2. **Between** (`B<num>` with floor_strike + cap_strike): The bracket resolves YES if `floor_strike <= actual_temp <= cap_strike`. Examples: [62, 63], [64, 65]
3. **Greater** (`T<num>` with floor_strike): The bracket resolves YES if `actual_temp > floor_strike`. For integer temperatures, a `T68` greater contract starts at 69°F.

### Inclusive Upper Bound (Critical)
The Between bracket uses an INCLUSIVE upper bound. This means:

```
Between[60, 61]: actual_temp=61 → WINS
Between[60, 61]: actual_temp=62 → LOSES
```

This is NOT the more common `[low, high)` half-open interval found in many programming contexts. Using `[low, high)` as in the existing repository's original code will misclassify all events where the actual temperature equals the cap_strike.

### No Boundary Overlap
Between uses an inclusive cap while Greater uses a strict floor. Therefore an
integer settlement can win exactly one bracket: `B67.5` covers 67-68°F and a
`T68` greater contract covers 69°F and above. Captured settled events confirm
this rule. For PnL simulation, use Kalshi's recorded `result` whenever it is
available and treat reconstructed conditions as an independently checked
fallback only.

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
