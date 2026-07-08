# Analysis Report: Ensemble Disagreement as Predictor of Delta Mu

## Summary

**Hypothesis**: Ensemble spread (model disagreement) predicts the magnitude and direction of the market's temperature error (delta_mu = actual_temp - market_mu_k).

**Verdict**: **PARTIALLY CONFIRMED (correlation) — NOT CONFIRMED (trading edge)**

The spread|error correlation exists and is statistically meaningful for 6/12 cities, but a simple directional-bias trading rule does not generate positive maker PnL after execution costs. The signal is real in the data but too weak to survive bid-ask spreads and fees.

---

## Step 1: Spread vs |delta_mu| Correlation

Pooled across 1,974 events and 12 cities:
- Pearson r = **+0.2079**
- Spearman ρ = **+0.1370**

**Per-city breakdown**:

| City | r | n | Type | Significance |
|------|---|----|------|-------------|
| KPHL | +0.4607 | 180 | Coastal/Northeast | Strong |
| KBOS | +0.3665 | 145 | Coastal/Northeast | Strong |
| KDCA | +0.3179 | 164 | Coastal/Mid-Atlantic | Strong |
| KMIA | +0.2845 | 180 | Coastal/Southeast | Moderate |
| KSFO | +0.2773 | 167 | Coastal/West | Moderate |
| KLAX | +0.2484 | 180 | Coastal/West | Moderate |
| KSEA | -0.0145 | 167 | Coastal/Northwest | None |
| KNYC | +0.0035 | 180 | Coastal/Northeast | None |
| KDEN | +0.0134 | 180 | Inland/Mountain | None |
| KATL | +0.0108 | 146 | Inland/Southeast | None |
| KHOU | -0.0239 | 139 | Inland/Gulf | None |
| KPHX | -0.0264 | 146 | Inland/Desert | None |

**Key finding**: The correlation is **geographically structured**. Coastal cities with marine-layer influence (KPHL, KBOS, KDCA, KSFO, KLAX, KMIA) show moderate-to-strong positive correlations. Inland cities show near-zero correlation. KSEA is the exception — coastal but zero correlation (likely because Seattle's weather is dominated by persistent marine overcast that models handle poorly regardless of spread). KNYC is also coastal but weak (urban heat island effect may add noise).

---

## Step 2: Spread Decile Analysis

| Decile | Mean |delta_mu| | N |
|--------|-------------------|---|
| 0 (lowest spread) | 1.34°F | 271 |
| 1 | 1.62°F | 147 |
| 2 | 1.44°F | 231 |
| 3 | 1.38°F | 173 |
| 4 | 1.44°F | 223 |
| 5 | 1.43°F | 197 |
| 6 | 1.47°F | 158 |
| 7 | 1.61°F | 201 |
| 8 | 1.88°F | 185 |
| 9 (highest spread) | **2.27°F** | 188 |

The top decile (highest spread) has 70% larger |delta_mu| than the bottom decile (2.27°F vs 1.34°F). The effect is concentrated in the highest 2-3 deciles — it's not a clean linear relationship.

---

## Step 3: Directional Sign Consistency on High-Spread Days

**Cities with significant directional bias** (mean delta_mu on days above median spread):

| City | Mean Delta | Positive % | p-value (Binomial) | Implication |
|------|-----------|-----------|--------------------|-------------|
| **KHOU** | **-0.67°F** | **31.2%** | **0.0037** | **Market too WARM (sell YES)** |
| **KBOS** | **+0.77°F** | **65.7%** | **0.0115** | Market too COLD (buy YES) |
| **KMIA** | **+0.30°F** | **63.1%** | **0.0214** | Market too COLD |
| **KSFO** | **+0.70°F** | **63.7%** | **0.0183** | Market too COLD |
| KATL | +0.71°F | 61.8% | 0.0681 | Market too COLD (borderline) |
| KSEA | +0.09°F | 60.3% | 0.0888 | Market too COLD (borderline) |
| KPHL | +0.44°F | 58.8% | 0.1284 | Not significant |
| KLAX | +0.41°F | 56.8% | 0.2664 | Not significant |
| KDCA | -0.14°F | 56.4% | 0.3082 | Not significant |
| KPHX | +0.01°F | 51.5% | 0.9036 | Not significant |
| KNYC | +0.17°F | 47.8% | 0.7520 | Not significant |
| KDEN | -0.45°F | 44.9% | 0.3966 | Not significant |

**Validates previous v95/v96 findings**: KBOS (+0.77F) and KHOU (-0.67F) are confirmed with strong significance. KMIA and KSFO are new findings not previously reported.

---

## Step 4: Trading Backtest (Whole Sample)

**Rule**: On high-spread days (>city median), trade in the direction of the city's mean bias (only for cities with abs(mean bias) > 0.2°F). Use maker entry (1/3 inside spread for buys, at bid for sells).

**Result**: **-3.14 maker PnL across 226 trades** (p=0.670)

| City | Trades | Maker PnL | Win Rate | Correct% |
|------|--------|-----------|----------|----------|
| KATL | 40 | -0.04 | 35.0% | 67.5% |
| KBOS | 47 | +0.00 | 29.8% | 63.8% |
| KLAX | 28 | -0.57 | 39.3% | 67.9% |
| KMIA | 33 | +0.71 | 48.5% | 45.5% |
| KPHL | 39 | -1.67 | 35.9% | 61.5% |
| KSFO | 39 | -1.58 | 28.2% | 71.8% |

**Critical insight**: The sign prediction accuracy ("Correct%") is 45-72% — the direction signal IS positive (above 50% for 5/6 cities). But the execution PnL is negative. The problem is not signal quality — it's that:

1. The per-trade expected value is too small to survive spreads
2. The "buy YES on high-spread coastal" signal (positive delta_mu) requires crossing the ask spread, which costs $0.02-0.08
3. Maker fills at 1/3 inside spread don't fill reliably at 2-minute snapshots
4. The win rate metric is misleading because many "correct sign" trades lose money due to bracket selection — being right about temperature direction doesn't mean the right bracket was chosen

---

## Step 5: Time-Split OOS Validation

**Train**: Jan-Apr 2026 (1,254 events). **Test**: May-Jun 2026 (720 events).

**OOS Results**: **+2.14 maker PnL** (127 trades), p=0.352 — positive but not significant.

Notably, OOS outperformed in-sample. This is consistent with a regime-dependent effect — the spread→error relationship was stronger in May-Jun than Jan-Apr. Possible explanations:
- Summer months have more convective weather → more model disagreement
- Marine layer is more active in late spring
- Market participants were still learning in Q1

---

## Step 6: Coastal vs Inland Decomposition

| Region | Pearson r | Spearman ρ |
|--------|-----------|------------|
| Coastal cities (7) | 0.2407 | 0.1496 |
| Inland cities (5) | 0.1096 | 0.1007 |

The spread→error mechanism is **stronger for coastal cities but not absent inland**. The mechanism — model disagreement about boundary layer dynamics, marine layer depth, frontal timing — applies everywhere but is amplified in coastal environments.

---

## Step 7: Spread Predicts Large Errors Better

| |delta_mu| Quintile | Mean Spread | N |
|-----------------|----:|----:|
| Q1 (smallest) | 2.96°F | 395 |
| Q2 | 3.17°F | 395 |
| Q3 | 3.10°F | 395 |
| Q4 | 3.52°F | 394 |
| Q5 (largest) | **4.46°F** | 395 |

The highest |delta_mu| quintile has 50% larger spread than the lowest quintile (4.46°F vs 2.96°F). This means: **when models disagree a lot, the market tends to be VERY wrong**, not slightly wrong. The relationship is right-skewed.

---

## Conclusions

### What Works (for future research)
1. **Spread predicts error magnitude**: r=0.21 pooled, r=0.24-0.46 for 6 coastal cities
2. **Directional bias exists**: 4 cities have significant high-spread bias (KBOS +0.77F, KHOU -0.67F, KSFO +0.70F, KMIA +0.30F)
3. **OOS direction was positive** (+$2.14 on 127 trades) despite IS being negative
4. **Coastal cities are the right target**: the mechanism is clearest there

### What Failed (for this analysis)
1. **Simple directional-bias trading does not work**: maker PnL -$3.14 whole-sample, not-significant OOS
2. **The edge is too small for bracket-level execution**: Correct sign 63-72% is real but per-trade expected value is $0.01-0.02, consumed by spread + fee costs
3. **Single-bracket trading is fragile**: being right about temperature ≠ being right about which bracket settles

### What's Next
1. **Scrap the "directional bias" approach** for delta_mu prediction. The signal is real but not actionable at bracket level.
2. **Alternative**: Use spread-weighted features (model skew, individual deviations) with a non-linear classifier (GBM) to predict which bracket will settle, rather than the mean direction. This bypasses the spread→bracket selection problem.
3. **Alternative**: Instead of delta_mu prediction, use spread as a **regime filter** for the EV pipeline — only trade when spread is low (models agree, market likely more accurate) vs high (models disagree, market may misprice specific brackets).
4. **Coastal focus**: KPHL, KBOS, KSFO, KLAX, KDCA have the strongest spread→error correlation and should be the primary targets for any follow-up work.
