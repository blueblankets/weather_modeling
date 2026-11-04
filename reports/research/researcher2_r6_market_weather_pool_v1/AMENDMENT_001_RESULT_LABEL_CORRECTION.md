# Amendment 001: Secondary Metric Label Correction

After the frozen score completed, review found that the generated `gates.weather_only_policy_delta_vs_market` field was mislabeled. Its stored value (`-0.0220590051`) is adapted-policy RPS minus the #55-only policy RPS, as the underlying `delta_vs_weather_policy` column specifies. It is not the #55-only policy's delta versus midpoint.

This amendment renames that aggregate field to `adapted_policy_delta_vs_weather_only_policy` and adds the weather-only-minus-midpoint delta (`+0.0219651988`) derived from the already scored aggregate RPS values. The report now labels both contrasts correctly. No inputs, probabilities, fitted weights, gate, or score values changed, and no additional scoring or data access occurred.

The frozen scorer remains the version committed at preregistration commit `84258683f2dd48cb42019bffa0825ae9988142e2`; its SHA-256 is recorded in `manifest.json`. The manifest hashes below bind the corrected aggregate files.
