# Fixed-center uncertainty mixture

The user set a target of recovering 90% of the C1-to-Kalshi probability score gap before working on point-forecast accuracy. The corrected historical gap is 0.0316643 RPS. The corresponding target is about 0.059706, with lower scores better. The original width-only hindsight diagnostic reached 0.059861 and used the realized outcome to choose the width of each forecast. The measured top-pick accuracies were 49.4% for C1 and 65.9% for the normalized market midpoint.

## Candidate

Keep each original C1 temperature forecast as the latent median. Combine logistic CDFs with widths equal to 1.0, 0.15, 0.45, and 2.3 times the original C1 scale. Learn distinct mixtures below and above the median. Every component equals 0.5 at the same median, so the two halves meet there, the CDF is monotone, and the median is unchanged. The implied mean and highest-probability bracket can move. The new forecast always retains 10% of the original C1 CDF to preserve nonzero tail support. Neither the running maximum nor the current temperature is a hard bound.

Only the mixture weights are fitted. They depend on station, civil-local time band, the difference between median and running maximum, the difference between running maximum and latest temperature, their late-day interactions, GEFS spread, model disagreement, and missingness indicators. All weather inputs come from the same audited C1 forecast row. The four scales, feature transforms, prior, regularization, optimization, weekly schedule, cold-start fallback, and decision rules are frozen in the implementation. There is one registered fit-and-evaluate per historical cohort, with no sealed submission.

This approach can put more probability close to the forecast while retaining a nontrivial chance of a large miss. It is distinct from fitting a single overall width, tilting a discrete distribution to a mean, or adding a second mode shifted to a cooler temperature. Ensemble Model Output Statistics motivates linking spread to forecast state, and applied temperature postprocessing shows why the shape and asymmetry may need their own parameters. [Gneiting et al. (2005)](https://sites.stat.washington.edu/raftery/Research/PDF/gneiting2005.pdf), [Gebetsberger et al. (2019)](https://ascmo.copernicus.org/articles/5/87/2019/)

## Comparison

Train each Monday using event dates at least seven calendar days earlier. The first weeks use the exact original C1 distribution when history is too short. Fit on the established D011 cuts and exact winning brackets from prior events, using ranked probability score and station/date weights. Freeze the new probabilities before evaluating against saved Kalshi prices. The main comparison uses all 31,412 matched decisions. The exact-minute subset, late-day performance, eight airport slices, tail outcomes, and simple top-pick accuracy are also reported.

Safety checks include New Orleans and the other seven airports. Any airport with a worsening greater than 0.001 RPS or a paired 95% interval wholly indicating harm fails the gate. The open-ended winning brackets have a separate +0.001 RPS limit. An overall gain of at least 0.002 RPS with a paired 95% interval excluding zero can only advance as historical development evidence, subject to every safeguard. The 90% target is separate and remains the stated objective.

The cohort has been used in previous development work. The original weather receipt clocks and the proposed label embargo are historical timing assumptions. The experiment uses no newly collected source and provides no claim of fresh or live performance. Independent audit and an untouched validation cohort are required before adoption.

## Reproduce

Use the SHA-verified `decomposition_rows.csv.gz` from the immutable root-cause audit and the registered clean research branch. After publishing the preregistration and code, run `python scripts/research/fixed_center_uncertainty_mixture.py <existing benchmark rows> <new output directory>`. Keep row-level forecast arrays local. The batch writes the prediction hash, fitted weekly parameters and aggregate metrics.
