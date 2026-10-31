# Prior evidence and current source context for NDFD MaxT

Date: 2026-10-31  
Experiment: `ndfd_edited_maxt_c1b_v1`  
Scope: literature and source-version review only; no new forecast, label,
market-price, or score analysis.

## Research question

Does available evidence justify testing the operational NDFD MaxT composite
as incremental information beyond frozen C1+B? Yes, as a falsifiable source
hypothesis; it does not establish present-day incremental skill or Kalshi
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

## Current product and comparator context

NCEI describes NDFD as a database of forecasts produced by WFOs and NCEP,
including NCEP gridded model data enhanced by WFO staff. That supports testing
the final NDFD composite as an additional source, but it does not isolate the
effect of a human edit at any particular grid cell.

The operational model context has changed since the older verification
studies. NOAA MDL lists NBM v5.0 as operational from May 2026 and records a
July 28, 2026 update to improve temperatures during seasonal transitions. The
official v5.0 service-change notice identifies ECAIFS and AIGFS as new NBM
inputs for temperature over all domains. This creates a plausible source of
information outside the frozen C1+B feature schema: the bound eight-station
`FROZEN_MODEL.json` (SHA-256
`37f035cabd900d946622b41c704a354a9e7ab37d638aa2f4f95527ad5d7d30c0`) has the
same 25 baseline feature names at each station, followed by four B residual
features, and no direct NBM- or AIFS-named fields. The overlap may still be
substantial because NDFD is a composite forecast and the model uses several
other forecast inputs.

The present object and parser evidence binds the NDFD product, issue, grid,
intervals, and station values; it does not identify the exact upstream NBM
version/input set or isolate per-cell WFO edits. The hypothesis must therefore
be stated as the incremental value of the receipt-timed NDFD composite. The
current evidence cannot attribute any future change to human editing or to
AIFS/AIGFS separately. The NBM v4.1 algorithm paper is historical context and
must not be treated as the current operational temperature method.

## Implications for the frozen NDFD task

- Keep the source as a candidate predictor, not a hard floor or replacement
  for the station outcome. The captured MaxT bands have their own forecast
  intervals; the existing fixed-LST alignment audit shows they do not
  automatically cover the full Kalshi settlement day.
- Test the full NDFD composite against frozen C1+B; do not describe the
  comparison as an isolated human-edit or AIFS ablation.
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
- NOAA NCEI, “National Digital Forecast Database (NDFD),” source description
  and archive access page.
  [Official NCEI page](https://www.ncei.noaa.gov/products/weather-climate-models/national-digital-forecast-database).
- NOAA MDL, “NBM Versions,” operational version and update history.
  [Official MDL page](https://vlab.noaa.gov/web/mdl/nbm-versions).
- NOAA NWS, Service Change Notice 26-24, “Upgrade of National Blend of Models
  Guidance,” Apr. 28, 2026, including v5.0 input changes.
  [Official NWS PDF](https://www.weather.gov/media/notification/pdf_2026/scn26-24_Updated_NBM_V5.0_aac.pdf).
