# Amendment 001: Diagnostic Metric Label Correction

The generated report labeled `-0.02253275` as the #53-only policy's delta
versus midpoint. That value is the station-adapted pool's RPS minus the #53-only
policy's RPS. The label was incorrect; the saved aggregate means were correct.

Using only those saved means:

- #53-only policy with midpoint fallback: `0.07969050059406328` RPS.
- Raw midpoint: `0.057187186747831936` RPS.
- Correct #53-only minus midpoint delta: `+0.022503313846231346` RPS.
- Station-adapted pool minus #53-only policy: `-0.022532747984029856` RPS.

The report and the misleadingly named `gates.weather_only_policy_delta_vs_market`
field in `metrics.json` were corrected from these aggregate means. The precise
adapted-minus-#53 diagnostic is retained under its correct name. No row-level
joined data were reloaded, and the scorer was not rerun. The all-row adapted
minus midpoint result, confidence interval, station count, gate decision, and
verdict are unchanged.
