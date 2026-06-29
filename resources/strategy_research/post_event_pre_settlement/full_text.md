# Post-Event / Pre-Settlement Trading Research

## The Window
Kalshi weather markets: Last Trading Time = 11:59 PM PT event date. Settlement = 6-9 AM ET next day (when NWS CLI releases). This creates a ~6-8 hour window where:
- The actual daily high temperature is known (from METARs)
- The official NWS CLI hasn't been published
- Trading may still be possible (per Kalshi FAQ: "Trading can end before or after an event")

## The Edge
The NWS CLI high is systematically +0.77F higher than the METAR max (62% of days). During the post-event window, a trader who knows this relationship can estimate the CLI high more accurately than average market participants who are guessing.

## Requirements to Test
1. Post-event Kalshi price snapshots (data we don't have — collector only gets T-24h)
2. Real-time METAR data (available via IEM/aviationweather.gov)
3. Confirmation that Kalshi allows trading during this window

## Conclusion
Interesting but not testable with current data. Requires live market access and post-event price collection.

## Sources
- help.kalshi.com — Weather Markets FAQ
- weatheredgefinder.com — Kalshi settlement explanation
- wethr.net/edu — NWS data guide
- metarcentral.com — Real-time METAR data
