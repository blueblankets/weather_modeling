# 🧭 Blueprint: Pricing Kalshi Temperature Contracts via Market Error Modeling

## 1. The Reality Check: What Kalshi Actually Gives You

Based on live API data (Mar 30, 2026 — LAX), here's the actual market structure:

| Ticker | Strike Type | Range | Last Price | Implied Prob |
|--------|------------|-------|------------|-------------|
| `KXHIGHLAX-26MAR30-T65` | `less` | < 65° | $0.02 | 2% |
| `KXHIGHLAX-26MAR30-B67.5` | `between` | 67–68° | $0.11 | 11% |
| `KXHIGHLAX-26MAR30-B69.5` | `between` | 69–70° | $0.33 | 33% |
| `KXHIGHLAX-26MAR30-B71.5` | `between` | 71–72° | $0.41 | 41% |
| `KXHIGHLAX-26MAR30-T72` | `greater` | > 72° | $0.14 | 14% |

> [!IMPORTANT]
> **Key structural observation**: Kalshi uses three strike types: `less`, `between`, and `greater`. The brackets are 2°F wide for interior buckets, with open-ended tails. Prices should sum to ~$1.00 (they sum to $1.01 here — the vig). This is your complete probability distribution for the day.

### Ground Truth Source

ACIS API gives you clean daily high temps with zero scraping:
```
GET https://data.rcc-acis.org/StnData?sid=KLAX%20icao&sdate=2026-03-25&edate=2026-03-28&elems=maxt&output=json

→ [["2026-03-25","68"], ["2026-03-26","73"], ["2026-03-27","71"], ["2026-03-28","68"]]
```
This is the same NWS data Kalshi settles against. No scraping needed.

---

## 2. Converting Brackets → A Continuous Distribution

Your instinct about computing an implied mean via EV is exactly right. Here's the precise procedure:

### Step 2a: Assign midpoints to each bracket

| Bracket | Probability | Midpoint |
|---------|------------|----------|
| < 65° | 0.02 | 63° (use floor_strike − 2, or a sensible tail center) |
| 67–68° | 0.11 | 67.5° |
| 69–70° | 0.33 | 69.5° |
| 71–72° | 0.41 | 71.5° |
| > 72° | 0.14 | 74° (use floor_strike + 2, or a sensible tail center) |

> [!NOTE]
> **The gap problem**: Notice there's no 65–66° bracket listed. The probabilities still sum to ~1.0, so either Kalshi is lumping 65–66° into the tails, or the market considers that range negligible. Your distribution needs to handle this gracefully. If you see a gap, you can infer the missing probability mass is ~0 and interpolate.

### Step 2b: Compute implied moments

```
μ_k = Σ (midpoint_i × P_i)
    = 63(0.02) + 67.5(0.11) + 69.5(0.33) + 71.5(0.41) + 74(0.14)
    = 1.26 + 7.425 + 22.935 + 29.315 + 10.36
    = 71.295°

σ²_k = Σ P_i × (midpoint_i − μ_k)²
     = 0.02(68.85) + 0.11(14.40) + 0.33(3.22) + 0.41(0.04) + 0.14(7.32)
     = 1.377 + 1.584 + 1.063 + 0.017 + 1.025
     = 5.066

σ_k  ≈ 2.25°
```

So the market-implied distribution is roughly **Normal(71.3°, 2.25°)**.

### Step 2c: Why this works

You don't need to turn brackets into a per-degree grid (your master doc's step 5.1). The moment extraction already captures the distribution's location and spread. The brackets are just a discretized view of an underlying continuous belief — and `μ_k` and `σ_k` are sufficient statistics for a Gaussian approximation of that belief.

> [!TIP]
> **About confidence**: You asked about being blind to confidence. You're not — `σ_k` *is* the market's confidence. A tight σ means the market is very sure; a wide σ means it's uncertain. This is the key parameter your model will try to correct.

---

## 3. The Error Model: What You Actually Predict

### What you have each day (after the fact):

| Symbol | Meaning | Source |
|--------|---------|--------|
| `μ_k` | Market-implied mean temp | Kalshi mid-prices at T−24h |
| `σ_k` | Market-implied std dev | Kalshi mid-prices at T−24h |
| `T_actual` | Actual observed high | ACIS / NWS |

### What you model:

#### Error 1: Mean Bias (Δμ)
```
Δμ = T_actual − μ_k
```

**Interpretation**: "Was the market systematically too hot or too cold?"

- If Δμ is consistently **negative** on marine layer days → market overestimates temp under marine influence
- If Δμ is consistently **positive** during Santa Ana events → market underestimates heat spikes

This is the **most exploitable** signal, and the simplest to model.

#### Error 2: Variance Bias (Δσ)

The intuition: If the market says σ_k = 2° but outcomes scatter with realized σ = 4°, the market is overconfident.

```
Δσ ≈ |T_actual − μ_k| − σ_k
```

More precisely, you'd compute this over rolling windows:
```
realized_σ = std(T_actual − μ_k) over last N days
Δσ = realized_σ − avg(σ_k) over last N days
```

**Interpretation**: "Is the market too confident or too uncertain?"

- Overconfident market → tail buckets are underpriced → buy tails
- Underconfident market → center bucket is underpriced → buy center

---

## 4. Feature Space: What Drives Systematic Mispricing

### Tier 1: Weather Regime (most important)

| Feature | Why it matters | Source |
|---------|---------------|--------|
| Marine layer indicator | LAX high temps collapse under marine layer; market often doesn't adjust enough | METAR/TAF cloud base data |
| Offshore flow / Santa Ana | Temps spike; market often underestimates the magnitude | GFS 850mb wind direction |
| Forecast model spread | High spread → market should be wide, but often isn't | GFS/HRRR ensemble range |
| Forecast high temp | The anchor — market is largely driven by this | GFS/HRRR surface temp |

### Tier 2: Calendar / Seasonal

| Feature | Why it matters |
|---------|---------------|
| Day of year | Seasonal norms shift; marine layer frequency varies by month |
| Day of week | Possible liquidity differences (weekends less traded) |

### Tier 3: Market Microstructure

| Feature | Why it matters |
|---------|---------------|
| `σ_k` itself | Overconfidence typically correlates with low σ_k |
| Volume / open interest | Low liquidity → more mispricing |
| Bucket asymmetry | If the tail bucket is wide (> 72°), there's hidden mass |

> [!WARNING]
> **Start with Tier 1 only.** With limited data, you need to keep your feature space tiny. A model with 2–3 regime features predicting Δμ is what you should build first. Adding Tier 2 and 3 is premature until you have 6+ months of daily data.

---

## 5. The Correction Pipeline

Here's the end-to-end flow for a single trading day:

```
┌─────────────────────────────────────────────────────────────┐
│  1. SNAPSHOT: Pull Kalshi brackets at T−24h                 │
│     → Extract prices, compute μ_k, σ_k                     │
│                                                             │
│  2. FEATURES: Pull weather regime signals                   │
│     → Marine layer? Offshore flow? Model spread?            │
│                                                             │
│  3. PREDICT: Model outputs Δμ(features), Δσ(features)      │
│     → μ_true = μ_k + Δμ                                    │
│     → σ_true = σ_k + Δσ                                    │
│                                                             │
│  4. RECONSTRUCT: Build corrected distribution               │
│     → P_true(t) = Normal(μ_true, σ_true)                   │
│                                                             │
│  5. MAP BACK: Integrate over each Kalshi bracket            │
│     → P_true(69–70°) = Φ((70.5 − μ_true)/σ_true)          │
│                       − Φ((68.5 − μ_true)/σ_true)          │
│                                                             │
│  6. EDGE: Compare to market prices                          │
│     → edge_i = P_true(bucket_i) − P_kalshi(bucket_i)       │
│                                                             │
│  7. TRADE: If |edge| > threshold and liquidity sufficient   │
│     → Buy YES if edge > 0, buy NO if edge < 0              │
└─────────────────────────────────────────────────────────────┘
```

---

## 6. Model Design: Keep It Aggressively Simple

### Phase 1: Pure Historical Bias (no ML)

Before building any model, just compute the **unconditional bias**:

```
avg(Δμ) over last 90 days = ?
```

If this is consistently +1.5°, you already have an edge: the market is systematically 1.5° too cold. You just shift the distribution and trade accordingly. **This alone might be profitable.**

### Phase 2: Regime-Conditional Bias (simple lookup table)

Split your data by a single binary feature:

```
Regime A: Marine layer present → avg(Δμ) = −2.1°
Regime B: No marine layer      → avg(Δμ) = +0.8°
```

That's your model. Two numbers. No gradient descent needed.

### Phase 3: Linear Regression

```
Δμ = β₀ + β₁(marine_layer) + β₂(forecast_spread) + β₃(σ_k) + ε
```

This is the maximum complexity you should consider with < 1 year of data.

> [!CAUTION]
> **Do NOT jump to random forests, neural nets, or anything fancy.** You have ~365 data points per year, and the signal-to-noise ratio is low. Overfitting is your primary risk. A regularized linear model is the ceiling for complexity.

---

## 7. Addressing Your Specific Questions

### "Instead of modeling mean and std, take the ranking"

I understand the appeal — looking at whether the highest-odds bracket is right or wrong. The problem:

- **Binary outcome loses information.** Knowing the top bracket hit 60% of the time vs. 65% of the time is less useful than knowing the mean was off by +1.5°.
- **Bracket identity changes daily.** You'd need to condition on "what kind of bracket was ranked #1" which circles back to the distribution approach.

The ranking idea is a useful **sanity check** (calibration test: does the #1 bucket win proportionally to its odds?) but not a good **prediction target**.

### "Model error = 1/0 − odds of bracket"

This is a Brier-score decomposition approach. It's valid for evaluating calibration but doesn't tell you *which direction* to correct. Δμ does.

### "We need to turn brackets into a continuous distribution"

Yes — and the moment-extraction approach (Section 2) is the cleanest way. You don't actually need to build a per-degree PDF. The Normal(μ_k, σ_k) approximation is sufficient because:
1. Temperature distributions are approximately Gaussian for single-station daily highs
2. Kalshi's 2°F brackets are coarse enough that higher moments (skew, kurtosis) are noise
3. You only need to map *back* to the same bracket structure, so fine-grained resolution is overkill

### "We would be blind to confidence"

You're not — σ_k extracted from the bracket prices **is** the market's confidence. And Δσ is how you model whether that confidence is correct.

---

## 8. Data Requirements & Feasibility

### What you need to collect daily:

| Data | Source | Difficulty |
|------|--------|-----------|
| Kalshi bracket prices at T−24h | Kalshi API (`/markets?series_ticker=KXHIGHLAX`) | Easy, free, no auth needed for public data |
| Actual high temp | ACIS API (`sid=KLAX icao, elems=maxt`) | Easy, free, no auth, no rate limit issues |
| Marine layer indicator | METAR/TAF or visual satellite | Medium — needs processing |
| Forecast model data | GFS/HRRR via NOMADS or Open-Meteo | Medium — API available |

### Minimum viable dataset:
- **90 days** of (Kalshi prices at T−24h, actual high) pairs
- This gives you enough for the unconditional bias (Phase 1) and a rough regime split (Phase 2)

### Ideal dataset:
- **1 year** for seasonal coverage
- **2+ years** for robust regression (Phase 3)

---

## 9. Where the Real Edge Likely Lives

Based on the market structure, here are the most exploitable patterns to look for:

### 9.1 Tail Mispricing
The `> 72°` bucket at 14% and `< 65°` bucket at 2% are **open-ended**. The market often underprices tail events because:
- Traders anchor on the forecast point estimate
- Fat tails in temperature distributions (heat spikes, cold marine layer intrusions) are underweighted

**Test**: Compute the historical frequency that the actual temp falls in the tail buckets vs. what the market priced them at.

### 9.2 Marine Layer Regime Shift
LAX is famously affected by the marine layer. When it's present, forecast models may say 72° but actual comes in at 66°. This is a strong, physically-motivated regime that the market may not fully price.

### 9.3 Overconfidence on "Easy" Days
When the market puts 40%+ on a single bracket (like the 71–72° bracket at 41% today), it's worth checking if historically, such high-confidence predictions actually calibrate. Markets that are "too sure" on clear weather days may underweight the tail probability of unexpected marine influence or wind shifts.

---

## 10. Phased Approach Summary

```mermaid
graph TD
    A["Phase 0: Data Collection<br/>Build daily scraper for Kalshi + ACIS<br/>Run for 90+ days"] --> B["Phase 1: Unconditional Bias<br/>Compute avg(Δμ) and avg(Δσ)<br/>Check if market is systematically biased"]
    B --> C["Phase 2: Regime Split<br/>Split Δμ by marine layer ON/OFF<br/>Look for conditional bias"]
    C --> D["Phase 3: Linear Model<br/>Δμ = β₀ + β₁(marine) + β₂(spread) + ε<br/>Only if Phase 2 shows signal"]
    D --> E["Phase 4: Live Paper Trading<br/>Run corrections daily, track PnL<br/>DO NOT trade real money yet"]
    E --> F["Phase 5: Go Live<br/>Trade small size on high-edge days<br/>Kelly criterion for sizing"]
    
    style A fill:#1a1a2e,stroke:#e94560,color:#fff
    style B fill:#1a1a2e,stroke:#0f3460,color:#fff
    style C fill:#1a1a2e,stroke:#533483,color:#fff
    style D fill:#1a1a2e,stroke:#e94560,color:#fff
    style E fill:#1a1a2e,stroke:#0f3460,color:#fff
    style F fill:#1a1a2e,stroke:#16213e,color:#fff
```

> [!IMPORTANT]
> **Phase 0 is the bottleneck.** Everything downstream depends on having a clean historical dataset of (Kalshi prices, actual outcome) pairs. Start collecting today — even manually — and automate as soon as possible. You cannot skip this.

---

## 11. Open Questions for You

1. **Which city?** LAX only, or do you want to cover NYC (`KXHIGHNY`), Chicago (`KXHIGHCHI`), etc.? Multi-city adds data but also complexity.

2. **Snapshot timing?** T−24h is natural, but T−12h or T−6h may show different biases (market corrects closer to event). Which interests you more?

3. **Already have historical data?** If you've been tracking Kalshi prices for a while, we can jump straight to Phase 1. If not, Phase 0 is step one.

4. **Risk appetite?** Phase 1 (unconditional bias) is conservative. Phase 2+ requires more data and more conviction. How aggressive do you want the model to be?

5. **Marine layer data**: Do you already have a source for marine layer presence at LAX, or should I research automated detection methods (METAR ceiling/visibility thresholds)?
