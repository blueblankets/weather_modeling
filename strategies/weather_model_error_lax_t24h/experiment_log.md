# Experiment Log

## 2026-06-28 Scaffold Adaptation
Hypothesis: The existing weather_model_error project is a strategy candidate and should be preserved as a structured strategy folder.
Result: Strategy files and research notes were adapted into the scaffold. No model or backtest was rerun during this adaptation.
Next step: Verify script paths and rerun the data pipeline.

## 2026-06-28 Full Pipeline Rerun and Analysis
Hypothesis: Run all existing scripts from the scaffold and verify results.
Data: Same imported CSVs. No new collection.

Code/config: Ran in order:
1. calibration_analysis.py — calibration and PnL simulation for tail selling
2. verify_no_strategy.py — bracket logic verification + buy NO on between
3. limit_order_pnl.py — PnL at various fill levels with regime filters
4. confidence_analysis.py — z^2 analysis of market confidence calibration
5. train_model.py — Ridge/Lasso regression predicting delta_mu

Result:
1. Bracket logic has a CRITICAL BUG: `bracket_won()` uses exclusive upper bound (`< cap`) for between brackets, but Kalshi uses inclusive (`<= cap`). Verified that inclusive matches Kalshi's result column with 96.4% agreement (exclusive only achieves 91.2%). The remaining 3.6% disagreement is due to 9 rows with NaN strike_type that need ticker parsing + 102 events with overlapping boundary brackets (both greater and between trigger at boundary values). The bug causes 148/423 events (35%) to register 0 winners incorrectly.

2. Delta_mu prediction: Ridge regression shows ~0.7% improvement over baseline (holdout MAE 1.614F vs baseline 1.625F). Lasso zeros out ALL 6 features. The Tier C features (days_since_rain, rain_3d_total, sst_anomaly, lts_anomaly, eddy_flag, model_spread_24h) have essentially zero predictive power for market mean error. Direction accuracy is 57.6% (barely above 50/50).

3. z^2 (confidence calibration): Mean z^2 = 0.64 (null = 1.0). The market is UNDERCONFIDENT on average — sigma_k is too wide, meaning tails are OVERpriced, not underpriced. This is opposite to the original hypothesis of market overconfidence.

4. "Buy NO on between" PnL (correct bracket logic, using Kalshi result column):
   - Market order (sell at bid): -$1,187 (negative PnL)
   - Midpoint fill: +$1,299 (Sharpe 0.40)
   - Limit order (sell at ask): +$3,785 (Sharpe 1.17)
   - OOS (2026 holdout, midpoint): +$369.50 (Sharpe 0.54)
   
   The strategy survives OOS testing but only at midpoint/limit fill levels. At marketable fills (bid), it loses money. The edge is real but marginal — it depends on executing at or better than the midpoint.

5. Calibration analysis (corrected):
   - Low probability brackets (0-8%): overpriced (market > actual)
   - Mid probability (20-30%): slightly overpriced
   - Higher probability (30-50%): UNDERpriced (market < actual)
   - This is a U-shaped calibration curve — extreme probabilities are overpriced, moderate-high probabilities are underpriced

6. Regime filtering (rain, eddy, combined) makes PnL WORSE, not better, in all fill scenarios. The simple unfiltered "buy NO on all between" is the best performer.

Interpretation:
- The core strategy (Tier C features predicting delta_mu) is falsified — the features do not predict market error
- The "buy NO on between" approach shows weak but persistent edge at midpoint fills, but the edge is NOT explained by the weather regime features
- The edge is more likely a structural market inefficiency: between brackets are systematically overpriced relative to actual hit rates, particularly low-to-mid probability brackets
- This might be explained by retail traders overestimating the likelihood of specific temperature outcomes (anchoring on a point forecast)

Next step: The delta_mu prediction strategy should be marked as rejected for its current form. The "buy NO on between" pattern warrants further investigation as a separate strategy — test across multiple cities, test different execution timing, test whether it survives Kalshi fees.
