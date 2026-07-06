# Assumptions

1. mu_k (market implied temperature) can be estimated from bracket t24h_midpoint
   prices via weighted average of between-bracket centers.
2. GFS daily max temperature forecast is available for each event date
   (available in Open-Meteo data for all 13 cities).
3. The signal is evaluated at T-24h (same time as bracket price snapshot).
4. GFS is a reasonable proxy for the ensemble — other models may produce
   stronger signals (ICON, GEM, ECMWF).
5. The results are based on 2026 H1 data (Jan-Jun) and may not generalize
   to H2 or future years.
6. Direction accuracy (actual > mu_k when GFS > mu_k) is not the same as
   profitable bracket execution — fees, spreads, and bracket selection
   matter.
7. Any live trading requires explicit authorization.
