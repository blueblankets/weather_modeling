"""
collect_acis.py
===============
Fetches official NWS daily max temperature and precipitation for KLAX
from the ACIS (Applied Climate Information System) API.

Output: data/acis_lax_daily.csv
"""

import requests
import csv
import json
from pathlib import Path

OUTPUT = Path(__file__).parent.parent / "data" / "processed" / "acis_lax_daily.csv"
OUTPUT.parent.mkdir(parents=True, exist_ok=True)

SDATE = "2025-02-01"
EDATE = "2026-04-10"

def fetch_acis():
    payload = {
        "sid": "KLAX",
        "sdate": SDATE,
        "edate": EDATE,
        "elems": [
            {"name": "maxt", "interval": "dly"},
            {"name": "pcpn", "interval": "dly"},
        ]
    }
    print(f"Fetching ACIS data for KLAX: {SDATE} to {EDATE}...")
    r = requests.post("https://data.rcc-acis.org/StnData", json=payload, timeout=30)
    r.raise_for_status()
    return r.json()["data"]

def clean_value(v):
    """Convert ACIS coded values to float or NaN marker."""
    if v is None or v == "M":
        return ""          # missing
    if v == "T":
        return "0.001"     # trace precipitation
    # Strip preliminary flag (e.g. "72p" -> "72")
    s = str(v).rstrip("p").strip()
    try:
        float(s)
        return s
    except ValueError:
        return ""

def main():
    data = fetch_acis()

    rows = []
    bad = []
    for record in data:
        date_str, maxt_raw, pcpn_raw = record[0], record[1], record[2]
        maxt = clean_value(maxt_raw)
        pcpn = clean_value(pcpn_raw)

        # Sanity check
        if maxt:
            t = float(maxt)
            if t < 40 or t > 110:
                bad.append((date_str, t))

        rows.append({
            "event_date": date_str,
            "actual_temp": maxt,
            "precip": pcpn,
        })

    with open(OUTPUT, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["event_date", "actual_temp", "precip"])
        w.writeheader()
        w.writerows(rows)

    print(f"\nWrote {len(rows)} rows to {OUTPUT}")

    # ---- Sanity checks ----
    print("\n=== SANITY CHECKS ===")
    temps = [float(r["actual_temp"]) for r in rows if r["actual_temp"]]
    precips = [float(r["precip"]) for r in rows if r["precip"]]

    print(f"Total days: {len(rows)}")
    print(f"Days with maxt:  {len(temps)} ({len(rows)-len(temps)} missing)")
    print(f"Days with precip:{len(precips)} ({len(rows)-len(precips)} missing)")
    print(f"Temp range:  {min(temps):.0f}F - {max(temps):.0f}F")
    print(f"Temp mean:   {sum(temps)/len(temps):.1f}F  (expect ~65-70F for LAX)")
    print(f"Rainy days:  {sum(1 for p in precips if p >= 0.01)}")
    if bad:
        print(f"WARNING: OUT OF RANGE temps: {bad}")
    else:
        print("OK: All temps in plausible range [40, 110]F")

    # Spot-check 5 random dates for manual verification
    import random
    random.seed(42)
    sample = random.sample(rows, 5)
    print("\n--- Spot-check (verify against climate.weather.gov/climate/xmacis) ---")
    for r in sample:
        print(f"  {r['event_date']}: maxt={r['actual_temp']}Â°F  pcpn={r['precip']}\"")

if __name__ == "__main__":
    main()



