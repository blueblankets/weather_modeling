# Amendment 001 — Secondary Metric Label Correction

The frozen scorer computed `delta_vs_weather_policy` as **adapted pool RPS minus #53-only policy RPS with identical midpoint fallback**. The generated report and the `gates.weather_only_policy_delta_vs_market` key mislabeled that value as the #53-only policy's delta versus midpoint.

The correct all-row #53-only comparison is derived from saved aggregate means:

- #53-only policy with midpoint fallback: `0.07969050` RPS.
- Raw midpoint: `0.05718719` RPS.
- Correct #53-only minus midpoint delta: `+0.02250331` RPS.
- Adapted pool minus #53-only policy: `-0.02260436` RPS; the already saved paired date-cluster 95% interval is `[-0.02624914, -0.01905891]`.

On the matched-only rows, #53-only RPS is `0.08055893` versus midpoint `0.05710082`, a corrected delta of `+0.02345811`. The matched-only adapted pool minus #53-only delta is `-0.02355768`.

This correction uses only the saved aggregate metrics and interval; it did not reload joined rows, change weights, or rerun the scorer. The primary all-row adapted-minus-midpoint delta remains `-0.00010104` with 95% interval `[-0.00024426, +0.00003831]`. The `-0.001` practical effect gate and interval gate still fail, so the verdict remains `INCONCLUSIVE_ON_EXPOSED_DEVELOPMENT_DATA`.
