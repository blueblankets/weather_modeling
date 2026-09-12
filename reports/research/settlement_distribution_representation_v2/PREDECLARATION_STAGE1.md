# Stage 1: frozen representation-attribution protocol

Frozen before any new arm scoring. Base origin/main:
`a23c989010ebefb68f80a57722b39c015251ee42`.
V1 read-only evidence: `333b7c229b4b381e850e6809460056673c6d649b`.
Do not merge V1, change production, collect data, or add features/sources.

Reuse exactly lag-30 corrected C1 centers, scales, labels, folds and eligible
rows: 44,367 weather decisions; 31,412 market decisions /840 station-dates /
eight stations. Input SHA-256 pins:
- predictions `d73e8c7b0b9a6d1706be86ff97e7daf7c6468f2284a807238ea6b50d8acab053`
- LAV features `64e516bd3c8b794c063755e60c59f64012e6957397cb92af171fde49d6f4d9ad`
- folds `481c90fac908dec40313777d9b0b47c207bb1c968b268179637ef9aed9e9ddb3`
- market rows `0f6cf97fc4f069cf2d598253f0abe1a6fab0c1ae8e67950d9a828e8de1331f77`
- V1 saved predictions `192b04fe5827158be1ed1cc43a06cfb49a91ebd1b21a63eed3e94c339a09562d`
- V1 code `dcd46799323c116a65df7e403f9dad83b09b330c0a4caff8107270ffa904eb05`

## Arms and boundary convention

1. C1_CONTINUOUS: authoritative S(k)=sigmoid((mu-k)/s); lower1-S(c),
   inclusive interiorS(f)-S(c+1), upperS(f+1).
2. ROUNDING_BIN_DISCRETE: p(k)=S(k)-S(k+1) on all integers; unbounded tails
   evaluated analytically. The implied latent bins are [k,k+1), equivalently
   nearest-integer bins [k-.5,k+.5) with latent location mu-.5. This is C1's
   integer-probability encoding, not a new physical ASOS rounding certification.
   Nearest rounding about unchanged latent mu would introduce a .5F shift.
3. FINITE_SUPPORT_UNTILTED: exact V1 support -20..150 and discretization;
   accumulate all outside mass at endpoints, discard none, no tilt.
4. FINITE_SUPPORT_MEAN_TILTED: same support, exact V1 sigmoid clipping +/-40,
   positive-mass exponential tilt and100 bisection steps forcing mean to mu.
   Reproduce original saved baseline vectors.
5. SUPPORT_SENSITIVITY: repeat only arms3/4 at -60..190. No support sweep.

Report PMF normalization/nonnegativity, exact partitions, maximum probability
error wherever equivalence is intended, and continuous location, integer mean,
median and induced shifts. Compute unbounded moments with sufficiently wide
bounds for omitted mean error <1e-10F; record error bound. All evaluated weather
and contract cutoffs must lie inside finite support for equivalence.

## Attribution and scores

On identical rows, telescope rounding=arm2-arm1; support=arm3-arm2;
tilting=arm4-arm3. Report quantitative KMSY/tail/interior/overall effects.
Support sensitivity is a separate diagnostic, not another additive effect.
Report overall and every station/time band weatherCRPS and bracketRPS.
Weather grid40..110F; six-bracket RPS averages five cumulative squared errors.
Original local bands: before08,08–10,10–12,12–14,14-or-later.
Average decisions per station-date, dates per station, then stations equally.
Paired uncertainty:20,000 station-stratified station-date bootstrap draws,
seed20260912, sorted station/date order. Market prices informational only;
never choose a representation using prices. All dates are exposed development.

## Stop/advance rule

Safe base requires max intended-equivalent bracket/survival error<=1e-10,
PMF sum error<=1e-12, minimum mass>=-1e-15, exact contract partitions,
no unexplained KMSY/tail RPS difference>1e-8, and authoritative C1 RPS
0.08820384644044978 reproduced within1e-12. V1 tilted vectors within1e-10.
If no safe base exists, stop before Stage2. If the unbounded integer encoding
passes, freeze it as the soft prior without using market prices for selection.
Commit/push this protocol before scoring and Stage1 results before Stage2.
Stage2 needs its own committed predeclaration before fitting.

One analysis/training script plus focused tests. Large deterministic row arrays
stay ignored locally under data/processed/settlement_distribution_representation_v2;
record path, rows, bytes, hash. Do not commit or externally upload them.
Independent audit reconstructs outputs end-to-end from frozen rows.
