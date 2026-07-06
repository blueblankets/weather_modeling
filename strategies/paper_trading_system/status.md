# Paper Trading System Status

Status: **operational** — initial deployment complete

## Components
- scripts/execution/paper_tail_seller.py — main scanner and paper trader (operational)
- scripts/execution/fillability_backtest.py — historical fillability analysis (complete)
- strategies/paper_trading_system/ — documentation
- data/paper_trading/paper_trades.csv — live trade log (39 trades across 2 scans)
- data/paper_trading/historical_fillability.json — fillability from merged_1min data
- data/paper_trading/fillability.csv — per-bracket fillability snapshots
- data/paper_trading/scan_snapshots.jsonl — detailed scan records

## Current State (2026-07-05)
- Scanner connects to live Kalshi API (read-only, no auth needed)
- Scans all 6 significant cities: Phoenix, LA, Houston, Miami, Minneapolis, Las Vegas
- Two signals operational: CROSS_CITY_R3 (R3 low-vol) and R4PLUS_DEEP_TAIL (R4+ deep tails)
- Third signal (ENSEMBLE_DISCREPANCY) deferred — requires ensemble data integration
- Initial scan found 12 open events, 72 brackets, 20 signals
- Paper trades logged at data/paper_trading/paper_trades.csv

## Key Findings: Fillability
| Metric | Value |
|--------|-------|
| R4+ % with trade_volume > 0 (historical) | **9.5%** |
| R4+ median trade_volume | **0** |
| R4+ median YES bid | **$0.02** |
| R3 % with trade_volume > 0 (historical) | **10.3%** |
| R3 median YES bid | **$0.13** |

The #1 risk from the backtest is confirmed: R4+ brackets have near-zero fillability in historical data. Live data shows higher volume (lifetime cumulative), but the timestamp-level trade_volume tells the real story.

## Next Steps
1. Run continuous scanner for 14-day accumulation
2. Integrate ensemble discrepancy signal (v2)
3. Stale bid tracking across scan sessions
4. Settlement tracking — resolve paper trades as events settle
5. Scale sizing analysis once fillability is proven
