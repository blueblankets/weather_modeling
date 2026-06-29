# Daily High and Low Definitions

## NWS Reporting Window
The NWS official daily max (high) temperature is measured over a specific 24-hour window:
- **Standard Time**: midnight to midnight local standard time
- **Daylight Time**: 1:00 AM to 1:00 AM local daylight time

This shifts by 1 hour at DST transitions (2nd Sunday of March, 1st Sunday of November).

## How "Daily High" Differs from Common Understanding
1. **Not "hottest moment of the calendar day"** — The observation window is shifted during DST
2. **Integer rounding** — Official NWS reports whole degrees F, not decimals
3. **Station-specific** — Kalshi contracts reference specific airport stations (e.g., KLAX), not "the city of Los Angeles"
4. **A single number** — One max temp per day, not an average or range

## City-Specific Considerations
See `resources/cities/<city_slug>/` for each city's:
- Microclimate effects (marine layer, urban heat island, etc.)
- Station location and any station moves
- Known forecast model biases for that station
- Seasonal patterns affecting daily max vs min

## For LAX Specifically
- Coastal airport: strongly affected by marine layer
- Daily high is sensitive to marine layer burn-off timing
- Late spring through early fall: persistent marine stratus can keep temps 5-15F below clear-sky forecasts
- Santa Ana wind events (fall/winter): can produce temps 10-20F above normal
- Observation station: KLAX / Los Angeles International Airport
