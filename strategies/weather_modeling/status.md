# Strategy Status

Status: validated — EV pipeline backtested, historical PnL confirmed (+$108.85 maker)

## Latest Result (2026-07-07) — EV Pipeline Historical Backtest CONFIRMED

### Key Finding: The EV Pipeline Produces Profitable Trades

Full historical backtest across all 10 gate-passing cities (Jan-Jun 2026):

| Execution | Total PnL | Trades | Avg/Trade |
|-----------|-----------|--------|-----------|
| Maker (midpoint + rebate) | **+$108.85** | 2,057 | $0.0529 |
| Taker (hit bid / lift ask + fee) | **+$66.22** | 2,233 | $0.0297 |
| Inside (1/3 spread + rebate) | **+$122.54** | 2,057 | $0.0596 |

**8/10 cities positive** (maker):
- KLAX: +$23.38 ($0.1306/trade, 74.2% WR) ← strongest
- KBOS: +$17.35 ($0.0890/trade)
- KATL: +$16.42 ($0.0782/trade)
- KDCA: +$13.91 ($0.0592/trade)
- KNYC: +$12.87 ($0.0480/trade)
- KPHX: +$11.73 ($0.1096/trade)
- KMIA: +$10.71 ($0.0530/trade)
- KSFO: +$8.61 ($0.0404/trade)
- KHOU: -$5.48 (-$0.0248/trade) ← only loser (smallest ensemble advantage)
- KSEA: -$0.65 (-$0.0029/trade) ← near break-even (needs OM features)

See `reports/research/ev_pipeline_backtest/analysis_report.md` for full details.

### Implications
1. **EV pipeline is validated as a tradeable strategy** — not just a forecast tool
2. **Both taker and maker execution profitable** — the signal is strong enough to overcome fees
3. **KLAX and KPHX are the best targets** for live deployment
4. **KHOU and KSEA should be excluded** until ensemble predictions improve
5. **8/10 cities working** provides strong diversification

### Gate-Passing Cities (10 confirmed)

| City | Best Features | Ensemble MAE | Market MAE | Advantage | N |
|---|---|---|---|---|---|
| **KLAX** | RAW_4MODEL | 0.998F | 1.539F | **+0.541F** | 180 |
| **KMIA** | SAFE+ECMWF | 0.984F | 1.172F | **+0.188F** | 180 |
| **KATL** | SAFE+ECMWF | 1.393F | 1.760F | **+0.367F** | 146 |
| **KBOS** | SAFE+ECMWF | 1.858F | 1.969F | **+0.111F** | 145 |
| **KHOU** | SAFE+ECMWF | 1.270F | 1.299F | **+0.029F** | 139 |
| **KNYC** | SAFE | 1.542F | 1.672F | **+0.130F** | 180 |
| **KDCA** | SAFE | 1.785F | 1.860F | **+0.075F** | 164 |
| **KSFO** | SAFE+ECMWF+OM | **1.719F** | 1.763F | **+0.044F** | 180 |
| **KPHX** | SAFE+ECMWF+OM | **0.924F** | 1.068F | **+0.144F** | 180 |
| **KSEA** | SAFE+ECMWF+OM | **1.323F** | 1.524F | **+0.201F** | 135 |

### Failing Cities — All 3 Confirmed Structurally Hard

| City | Best MAE | Market MAE | Gap | Bottleneck | Status |
|------|---------|-----------|-----|-----------|--------|
| KPHL | 1.780F | 1.617F | +0.163F | Limited data; feature saturation | **DEFERRED** |
| KORD | 2.259F | 1.650F | +0.609F | Great Lakes thermal mass | **DEFERRED** |
| KDEN | 2.780F | 1.928F | +0.852F | Complex terrain (Chinook, mountain waves) | **DEFERRED** — wind features tested, structural gap confirmed |

### Research completed this cycle
- KDEN wind-direction bias correction: tested as Ridge feature (10.4% improvement), post-hoc additive (18.3% better), neither closes gate
- All 3 failing cities now confirmed as structurally hard — KPHL (data saturation), KORD (lake breeze), KDEN (complex terrain)
- NEXT_ACTIONS.md #2 resolved (do not deploy)
- Recommendation: Focus resources on 10 gate-passing cities (EV pipeline, market making, signal monitoring)
