# Kalshi Weather Station Reference Notes

## KLAX (Los Angeles International Airport)
- **ICAO**: KLAX
- **Location**: 33.9425°N, 118.4081°W, 126 ft elevation
- **Station type**: ASOS (Automated Surface Observing System)
- **Climate**: Mediterranean (warm, dry summers; mild, wet winters)
- **Key microclimate effects**:
  - Strong marine layer influence (May Grey, June Gloom)
  - Coastal fog/stratus, especially morning hours
  - Catalina Eddy events (spring-fall)
  - Santa Ana wind events (fall-winter)

## Data Sources

### ACIS (Applied Climate Information System)
- Official NWS daily summaries
- API: `https://data.rcc-acis.org/StnData`
- Parameters: sid=`KLAX icao`, elems=`maxt` (max temp), `mint` (min temp), `pcpn` (precipitation)
- Historical depth: decades (entire NWS record)
- Free, no authentication required

### IEM ASOS Archive (Iowa Environmental Mesonet)
- Hourly METAR observations
- API: `https://mesonet.agron.iastate.edu/cgi-bin/request/asos.py`
- Columns: station, valid (timestamp), tmpf (temp F), dwpf (dewpoint), sknt (wind speed), drct (wind direction), skyc1/skyl1 (cloud cover layers)
- History: ~1998+ for most stations
- Free, CSV direct download

### NDBC Buoy Data
- Buoy 46025 (Santa Monica Basin, ~60 miles offshore)
- Buoy 46221 (Santa Monica Bay, ~6 miles offshore)
- Data: WTMP (water temperature in C), wind, wave height
- History: 1982+ for 46025, 2004+ for 46221
- Free, text file format

### Open-Meteo
- Historical forecasts: 2022+ for most model levels
- Ensemble data: GEFS (current), Previous Runs API (Jan 2024+)
- Multi-model: GFS, HRRR, ECMWF, ICON, etc.
- Free tier available, REST API

## Station Moves / Changes
Check ACIS metadata for any station relocations. ASOS stations rarely move but equipment upgrades can cause subtle discontinuities.
