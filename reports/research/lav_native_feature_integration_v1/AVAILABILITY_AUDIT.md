# LAV availability audit

Status: **AVAILABILITY ASSUMED; HISTORICAL RECEIPTS NOT CERTIFIED**

NOAA/MDL identifies standard LAMP temperature guidance as an hourly product with
nominal cycles at 30 minutes past each hour and hourly projections. An official
MDL operational paper reports LAMP availability at about 40 minutes after the
top of the hour. These sources support an order-of-magnitude operational timing
rule, not exact receipt evidence for every archived 2018–2026 object.

Official evidence:

- <https://vlab.noaa.gov/web/mdl/lamp-elements>
- <https://www.weather.gov/media/mdl/pub/lamp_hrrr_ams_new_orleans_1_6_16_final.pdf>
- <https://vlab.noaa.gov/web/mdl/lamp-archived-bulletins-year>

The collected records keep model initialization, forecast valid times, archive
object identity, source Last-Modified, and current capture time distinct. The
archive Last-Modified can reflect later archive assembly or maintenance and is
never treated as first-publication time. The retained live smoke is consistent
with prompt operational publication (`00:30Z` nominal; `00:40:37Z` mtime), but
one current observation cannot certify historical latency.

Accordingly, the experiment freezes an assumed primary lag of 30 minutes after
the nominal `HH:30Z` initialization, plus 45- and 60-minute sensitivities. The
30-minute rule is an experiment clock, not certified historical receipt timing
and not a claim that the delay was conservative relative to every access path.
Every decision uses only the latest expected run satisfying that rule; it never
uses a later initialization and never falls back around an absent or incomplete
expected run. The generated `availability_summary.json` and `coverage.csv.gz`
record the actual selection/coverage surface before outcome scoring.

## Frozen-surface result

The pre-score audit covers 111,577 baseline decisions and 2,169 represented
station-dates. It reads 192 exact accepted source objects needed by this decision
surface. The primary 30-minute rule has complete required horizons for 110,408
decisions and explicit missing LAV state for 1,169. The 45- and 60-minute rules
have 110,407 and 110,406 complete decisions, respectively.

All primary exclusions are `expected_source_record_missing`. They trace to the
known upstream omission of every nominal cycle's model-date records on March
27–29, 2026; the collector preserves those gaps for all stations. No incomplete
horizon is imputed, no older cycle is substituted, and baseline row eligibility
is unchanged. Exact station/month/local-time/cycle/age/coverage/reason counts are
in the compressed coverage table.
