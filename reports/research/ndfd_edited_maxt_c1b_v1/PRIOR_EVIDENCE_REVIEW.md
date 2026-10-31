# Prior evidence for forecaster-edited NDFD MaxT

Date: 2026-10-31  
Experiment: `ndfd_edited_maxt_c1b_v1`  
Scope: literature review only; no new forecast, label, market-price, or score
analysis.

## Research question

Does published evidence justify testing forecaster-edited NDFD maximum
temperature as information beyond the frozen C1+B inputs? It justifies the
hypothesis, but does not establish present-day incremental skill or Kalshi
value.

## Evidence

Ruth et al. (2009) compared NDFD temperature forecasts with GFS MOS guidance at
about 1,200 CONUS verification stations over October 2005–September 2007. Their
analysis reports localized cases where NDFD MaxT beat MOS, with the magnitude
and even direction of the advantage changing by office and region. The authors
also note that WFOs update NDFD at different hours and habits vary; they
matched NDFD cycles to earlier MOS guidance. This supports a possible
forecaster-update signal, while warning against treating an aggregate or
historic result as uniform station-level skill.

Novak et al. (2014) studied WPC medium-range MaxT forecasts that contribute to
NDFD. WPC forecasters first weighted, bias-corrected, and downscaled model
guidance, then could manually adjust the resulting grid. For 2007–12, the
resulting human forecasts improved on GFS MOS in their verification; the
reported aggregate improvement was about 7–9% against one MOS cycle and 4–5%
against another. However, the same paper found that human forecasts did not
beat the strongest downscaled, bias-corrected ensemble guidance available near
the human forecast time. This makes incremental value over a strong modern
comparator an open question, not a consequence of human editing.

These WPC forecasts are one specific 3–7-day workflow, not the exact current
YGUZ98_KWBN archive product at the eight target airports. The paper is
mechanistic prior evidence, not direct validation of this source version,
target, or event schedule.

Mollner (2005) describes representativeness problems in historical NDFD
verification: it compared a forecast grid point to a MOS/METAR station, with
the selected point sometimes several miles away and hundreds of feet
different in elevation. The present frozen station mapping has much smaller
nearest-cell offsets (about 0.37–1.40 km), but a grid-cell forecast and an
airport observation still measure different spatial supports. Exact station
settlement labels and a matched comparator remain necessary.

## Implications for the frozen NDFD task

- Keep the source as a candidate predictor, not a hard floor or replacement
  for the station outcome. The captured MaxT bands have their own forecast
  intervals; the existing fixed-LST alignment audit shows they do not
  automatically cover the full Kalshi settlement day.
- Use successful local GET receipt for causal eligibility. S3
  `LastModified`, forecast issue time, and the published studies do not prove
  when a historical object first became publicly readable.
- When the 75-date capture and settlement gates are complete, predeclare one
  exact as-of mapping and compare on the same eligible station-date rows
  against frozen C1+B. Preserve missingness and interval coverage; do not
  select a station or regime after seeing scores.
- A weather-score gain would still need a frozen translation to contract
  probabilities and a separate causal, executable Kalshi comparison before
  claiming market value.

This review changes no gate, model default, or task scope. No labels, prices,
outcomes, or payouts were accessed.

## Sources

- Ruth, D. P., B. Glahn, V. Dagostaro, and K. Gilbert (2009), “The Performance
  of MOS in the Digital Age,” *Weather and Forecasting*, 24, 504–519.
  [Official NWS-hosted article PDF](https://www.weather.gov/media/mdl/Ruth2009ThePerformance_rev.pdf).
- Novak, D. R., C. Bailey, K. F. Brill, P. Burke, W. A. Hogsett, R. Rausch, and
  M. Schichtel (2014), “Precipitation and Temperature Forecast Performance at
  the Weather Prediction Center,” *Weather and Forecasting*, 29, 489–504.
  [Article DOI](https://doi.org/10.1175/WAF-D-13-00066.1); [author-hosted full
  text](https://www.atmos.albany.edu/daes/atmclasses/atm401/spring_2015/Novak2014.pdf).
- Mollner, M. (2005), “Notes on the National Digital Forecast Database
  Verification,” NWS Western Region Technical Attachment 05-02.
  [Official NWS PDF](https://www.weather.gov/media/wrh/online_publications/TAs/ta0502.pdf).
