# Market uncertainty translated onto our predicted high

The first uncertainty-only experiment learned from historical weather features and closed 2.89% of the benchmark gap. This follow-up asks a different question. How much does the market's confidence shape help when we keep our own predicted high?

The original market comparison stores all six normalized midpoint probabilities. Convert them to cumulative probabilities at the five original contract cuts. Interpolate linearly between cuts and use fixed 2°F exponential tail lengths. Find the interpolated median, then shift the entire market CDF horizontally so it crosses 50% at the original C1 location. Re-evaluate at the same contract cuts. This transfers skew, concentration and relative tail mass while holding the C1 median fixed. The continuity assumption smooths structure within each bucket. No labeled training or learned parameter is involved.

The input-only timing census found 10,652 exact-minute decisions for which all quote epochs are at or before decision and the maximum quote epoch agrees with the archived completion time. All 20,760 later-completing decisions use exact C1 fallback. These retrospective quotes are market inputs. Their archive timestamps are weaker than certified live receipt times. The paired all-row and exact-minute scores share original weighting and exact winner. New Orleans, the other seven stations, and the open-ended brackets retain the registered harm limits.

After publication, run `python -m scripts.research.fixed_center_market_shape <existing benchmark rows> <new output directory>` from the registered clean branch. Keep individual predictions local. The script writes the probability hash before its evaluation pass.
