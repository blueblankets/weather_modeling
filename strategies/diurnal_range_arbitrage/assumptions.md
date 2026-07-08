# Assumptions: Diurnal Range Arbitrage

1. **Timestamp alignment**: KXHIGH T-24h prices (~08:00 UTC) and KXLOWT T-24h prices (~close_time field) are both taken before settlement. The hourly ensemble data is from the SAME calendar day (00:00-23:00 UTC). Since forecasts are initialized at 00Z/06Z same day, they precede the T-24h snapshot times.
2. **Station consistency**: For Chicago, KXHIGH uses KORD (O'Hare) while KXLOWT uses KMDW (Midway). These stations are ~17 miles apart. Min temps at KMDW can differ from KORD by 2-5°F on calm nights. This introduces a station-mismatch error for the diurnal range calculation.
3. **2-model ensemble**: The hourly ensemble uses GFS and ICON only (GEM is NaN for most hours). This reduces accuracy vs the 4-model max-temp ensemble (GFS/ICON/GEM/ECMWF). The 1.6-2.7°F under-range bias is likely from missing GEM/ECMWF which predict wider extremes.
4. **Sigma parameter**: CDF sigma is fixed at 1.8°F for KXHIGH and 1.5°F for KXLOWT. City-specific sigma calibration would improve CDF probability accuracy.
5. **EV threshold**: Minimum threshold of spread/2 + 1¢ ensures the EV edge exceeds execution costs. This is conservative for maker fills but appropriate for initial testing.
6. **No fee model**: Kalshi maker fees (if any) are not included. Kalshi currently charges 0¢ for maker fills, so this assumption is conservative rather than optimistic.
7. **Mu_k estimation**: KXHIGH mu_k uses probability-weighted mean of bracket midpoint prices. KXLOWT mu_k uses rank-1 bracket center. Both methods have ~1-2°F estimation error.
