"""
collect_iem_metar.py
====================
Fetches historical METAR/ASOS observations for KLAX from the
Iowa Environmental Mesonet (IEM) archive.

Used for Feature 4: Catalina Eddy detection (wind direction)
         + cloud cover data for marine layer analysis.

Output: data/iem_klax_metar.csv
"""

import requests
import pandas as pd
from pathlib import Path

DATA = Path(__file__).parent.parent / "data" / "processed"
DATA.mkdir(parents=True, exist_ok=True)

# IEM ASOS request URL
BASE_URL = "https://mesonet.agron.iastate.edu/cgi-bin/request/asos.py"

def fetch_metar():
    """Fetch all KLAX METAR obs from IEM archive."""
    params = {
        "station": "KLAX",
        "data": "all",
        "tz": "Etc/UTC",
        "format": "comma",
        "latlon": "no",
        "elev": "no",
        "missing": "M",
        "trace": "T",
        "direct": "yes",
        "report_type": "3",  # routine METAR + specials
        "year1": "2025", "month1": "1", "day1": "15",
        "year2": "2026", "month2": "4", "day2": "10",
    }
    
    print("Fetching KLAX METAR from IEM archive...")
    print(f"  Date range: 2025-01-15 to 2026-04-10")
    
    r = requests.get(BASE_URL, params=params, timeout=120)
    r.raise_for_status()
    
    # IEM returns CSV with a header comment line
    lines = r.text.strip().split("\n")
    # Skip comment lines starting with #
    data_lines = [l for l in lines if not l.startswith("#")]
    
    from io import StringIO
    df = pd.read_csv(StringIO("\n".join(data_lines)), low_memory=False)
    
    print(f"  Got {len(df)} observations")
    return df


def process_metar(df):
    """Extract wind direction, cloud cover, and temperature fields."""
    # Rename columns for clarity
    df = df.rename(columns={
        "valid": "datetime_utc",
        "tmpf": "temp_f",
        "dwpf": "dewpoint_f",
        "drct": "wind_dir",
        "sknt": "wind_speed_kt",
        "skyc1": "sky_cover_1",
        "skyc2": "sky_cover_2",
        "skyc3": "sky_cover_3",
        "skyl1": "ceiling_1_ft",
        "skyl2": "ceiling_2_ft",
        "skyl3": "ceiling_3_ft",
    })
    
    df["datetime_utc"] = pd.to_datetime(df["datetime_utc"], errors="coerce")
    df = df.dropna(subset=["datetime_utc"])
    
    # Convert numeric columns
    for col in ["temp_f", "wind_dir", "wind_speed_kt", "ceiling_1_ft"]:
        if col in df.columns:
            df[col] = pd.to_numeric(df[col].replace("M", pd.NA), errors="coerce")
    
    df["date"] = df["datetime_utc"].dt.date.astype(str)
    df["hour_utc"] = df["datetime_utc"].dt.hour
    
    return df


def compute_daily_features(df):
    """Compute daily aggregate features from hourly METAR."""
    daily_rows = []
    
    for date, group in df.groupby("date"):
        # Evening/overnight window: 02-08 UTC = 6 PM - midnight PST (prev day)
        # This represents the evening of forecast_date - 1
        evening = group[group["hour_utc"].between(2, 8)]
        
        # Morning window: 14-18 UTC = 6 AM - 10 AM PST (forecast_date)
        # WARNING: This is forecast_date morning â€” only use for validation, NOT features
        morning = group[group["hour_utc"].between(14, 18)]
        
        # Eddy detection: southerly wind in evening (135-225 degrees, >= 5 kt)
        if len(evening) > 0 and evening["wind_dir"].notna().sum() > 0:
            southerly = (evening["wind_dir"].between(135, 225)) & (evening["wind_speed_kt"] >= 5)
            eddy_hours = southerly.sum()
            eddy_fraction = southerly.mean()
        else:
            eddy_hours = 0
            eddy_fraction = None
        
        # Cloud cover: morning marine layer presence
        # BKN (broken) or OVC (overcast) below 2000 ft
        marine_layer = False
        if len(evening) > 0:
            for _, obs in evening.iterrows():
                cover = str(obs.get("sky_cover_1", ""))
                ceil = obs.get("ceiling_1_ft")
                if cover in ("BKN", "OVC") and pd.notna(ceil) and ceil < 2000:
                    marine_layer = True
                    break
        
        daily_rows.append({
            "date": date,
            "eddy_hours": eddy_hours,
            "eddy_fraction": eddy_fraction,
            "eddy_flag": 1 if eddy_hours >= 2 else 0,
            "marine_layer_evening": 1 if marine_layer else 0,
            "n_obs_evening": len(evening),
            "mean_wind_dir_evening": evening["wind_dir"].mean() if len(evening) > 0 else None,
            "mean_wind_speed_evening": evening["wind_speed_kt"].mean() if len(evening) > 0 else None,
        })
    
    return pd.DataFrame(daily_rows)


def main():
    df_raw = fetch_metar()
    df = process_metar(df_raw)
    
    # Save raw processed METAR
    out_raw = DATA / "iem_klax_metar.csv"
    cols_keep = ["datetime_utc", "date", "hour_utc", "temp_f", "dewpoint_f",
                 "wind_dir", "wind_speed_kt", "sky_cover_1", "sky_cover_2",
                 "ceiling_1_ft", "ceiling_2_ft"]
    existing = [c for c in cols_keep if c in df.columns]
    df[existing].to_csv(out_raw, index=False)
    print(f"\nSaved raw METAR: {out_raw} ({len(df)} rows)")
    
    # Compute daily features
    daily = compute_daily_features(df)
    out_daily = DATA / "iem_klax_daily.csv"
    daily.to_csv(out_daily, index=False)
    print(f"Saved daily METAR features: {out_daily} ({len(daily)} rows)")
    
    # Sanity checks
    print("\n=== SANITY CHECKS ===")
    print(f"Date range: {daily['date'].min()} to {daily['date'].max()}")
    print(f"Total days: {len(daily)}")
    print(f"Eddy flag days: {daily['eddy_flag'].sum()} ({daily['eddy_flag'].mean()*100:.1f}%)")
    print(f"Marine layer evenings: {daily['marine_layer_evening'].sum()} ({daily['marine_layer_evening'].mean()*100:.1f}%)")
    
    # Check eddy seasonality
    daily["month"] = pd.to_datetime(daily["date"]).dt.month
    eddy_by_month = daily.groupby("month")["eddy_flag"].mean() * 100
    print("\nEddy flag rate by month:")
    for month, rate in eddy_by_month.items():
        flag = " <-- peak eddy season" if month in [5,6,7,8,9] else ""
        print(f"  Month {month:2d}: {rate:5.1f}%{flag}")


if __name__ == "__main__":
    main()




