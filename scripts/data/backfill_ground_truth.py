"""
backfill_ground_truth.py
========================
Backfill missing `actual_temp` values in kalshi_allcities_t24h_2026.csv
using the ACIS (RCC-ACIS) API — the same NWS Daily Climate Report data
that Kalshi uses to settle its temperature contracts.

Output: data/processed/kalshi_allcities_t24h_2026_with_ground_truth.csv

Usage:
    python scripts/data/backfill_ground_truth.py
"""
import csv
import json
import requests
import time
import sys
from pathlib import Path
from collections import defaultdict

# ── Paths ───────────────────────────────────────────────────────────────
PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
RAW_CSV = PROJECT_ROOT / "data" / "raw" / "kalshi_allcities_t24h_2026.csv"
OUTPUT_CSV = PROJECT_ROOT / "data" / "processed" / "kalshi_allcities_t24h_2026_with_ground_truth.csv"

ACIS_URL = "https://data.rcc-acis.org/StnData"
DELAY = 0.3  # Be polite to the API


def fetch_acis_maxt(station_icao: str, start_date: str, end_date: str) -> dict:
    """
    Fetch daily max temps from ACIS for a single station + date range.
    
    Returns dict mapping date string -> max temp (int or None if missing).
    ACIS returns temps in integer °F from the NWS CLI report.
    """
    payload = {
        "sid": f"{station_icao} icao",
        "sdate": start_date,
        "edate": end_date,
        "elems": [{"name": "maxt", "interval": "dly"}],
        "output": "json",
    }

    for attempt in range(3):
        try:
            r = requests.post(ACIS_URL, json=payload, timeout=30)
            if r.status_code == 200:
                data = r.json()
                result = {}
                for entry in data.get("data", []):
                    date_str = entry[0]
                    maxt_val = entry[1]
                    if maxt_val == "M" or maxt_val == "" or maxt_val is None:
                        result[date_str] = None
                    else:
                        # ACIS returns integer °F as a string (e.g., "63")
                        result[date_str] = int(float(maxt_val))
                return result
            else:
                print(f"  WARNING: HTTP {r.status_code} for {station_icao}, attempt {attempt+1}")
                time.sleep(2 ** attempt)
        except Exception as e:
            print(f"  WARNING: Request failed for {station_icao}: {e}, attempt {attempt+1}")
            time.sleep(2 ** attempt)

    print(f"  ERROR: Failed to fetch data for {station_icao} after 3 attempts")
    return {}


def evaluate_result(actual_temp: float, strike_type: str, floor_strike: str, cap_strike: str) -> str:
    """
    Determine if a bracket wins given the actual temperature.
    
    Kalshi bracket logic (from existing data patterns):
    - "greater": temp > floor_strike → "yes"
    - "less":    temp < cap_strike  → "yes"  
    - "between": floor_strike < temp <= cap_strike → "yes"
      (the bracket ticker like B62.5 means between 62 and 63, 
       so floor=62, cap=63, and 63 is IN this bracket)
    """
    temp = actual_temp
    
    if strike_type == "greater":
        threshold = float(floor_strike)
        return "yes" if temp > threshold else "no"
    elif strike_type == "less":
        threshold = float(cap_strike)
        return "yes" if temp < threshold else "no"
    elif strike_type == "between":
        floor_val = float(floor_strike)
        cap_val = float(cap_strike)
        # Kalshi brackets are 2°F-wide bins (e.g., [60,61], [62,63], [64,65])
        # with no shared boundaries, so both ends are inclusive.
        # Verified: temp=63 in B62.5(62,63)=yes AND temp=64 in B64.5(64,65)=yes
        return "yes" if (floor_val <= temp <= cap_val) else "no"
    else:
        return ""


def main():
    print("=" * 70)
    print("KALSHI GROUND TRUTH TEMPERATURE BACKFILL")
    print("=" * 70)
    print(f"Input:  {RAW_CSV}")
    print(f"Output: {OUTPUT_CSV}")
    print()

    # ── Step 1: Read CSV and identify missing rows ──────────────────────
    print("Step 1: Reading CSV and identifying missing data...")
    rows = []
    fieldnames = None
    missing_by_station = defaultdict(set)  # station -> set of dates

    with open(RAW_CSV, "r", newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        fieldnames = reader.fieldnames
        for row in reader:
            rows.append(row)
            if row["actual_temp"].strip() == "":
                missing_by_station[row["nws_station"]].add(row["event_date"])

    total_missing = sum(1 for r in rows if r["actual_temp"].strip() == "")
    missing_combos = sum(len(dates) for dates in missing_by_station.values())
    print(f"  Total rows: {len(rows)}")
    print(f"  Rows missing actual_temp: {total_missing}")
    print(f"  Unique station-date combos to fetch: {missing_combos}")
    print(f"  Stations needing data: {sorted(missing_by_station.keys())}")
    print()

    # ── Step 2: Fetch from ACIS ─────────────────────────────────────────
    print("Step 2: Fetching daily max temps from ACIS (NWS CLI data)...")
    acis_data = {}  # (station, date) -> temp

    for station in sorted(missing_by_station.keys()):
        dates = sorted(missing_by_station[station])
        start_date = dates[0]
        end_date = dates[-1]
        print(f"  {station}: fetching {start_date} to {end_date} ({len(dates)} dates needed)...")

        fetched = fetch_acis_maxt(station, start_date, end_date)

        found = 0
        for date in dates:
            if date in fetched and fetched[date] is not None:
                acis_data[(station, date)] = fetched[date]
                found += 1
            else:
                print(f"    WARNING: No ACIS data for {station} on {date}")

        print(f"    Got {found}/{len(dates)} dates")
        time.sleep(DELAY)

    print(f"\n  Total temps fetched: {len(acis_data)}")
    print()

    # ── Step 3: Fill values and validate ─────────────────────────────────
    print("Step 3: Filling actual_temp and validating against result column...")
    filled_count = 0
    validated_count = 0
    mismatch_count = 0
    still_missing = 0
    result_filled_count = 0
    mismatches = []

    for row in rows:
        if row["actual_temp"].strip() != "":
            continue  # Already has data

        station = row["nws_station"]
        date = row["event_date"]
        key = (station, date)

        if key not in acis_data:
            still_missing += 1
            continue

        temp = acis_data[key]
        row["actual_temp"] = str(float(temp))  # Match existing format: "63.0"
        filled_count += 1

        # If result column is already populated with valid yes/no, cross-validate
        existing_result = row["result"].strip()
        if existing_result in ("yes", "no"):
            computed_result = evaluate_result(
                temp, row["strike_type"], row["floor_strike"], row["cap_strike"]
            )
            if computed_result == existing_result:
                validated_count += 1
            else:
                mismatch_count += 1
                mismatches.append({
                    "city": row["city"],
                    "station": station,
                    "date": date,
                    "bracket": row["bracket_ticker"],
                    "strike_type": row["strike_type"],
                    "floor": row["floor_strike"],
                    "cap": row["cap_strike"],
                    "acis_temp": temp,
                    "existing_result": existing_result,
                    "computed_result": computed_result,
                })
        else:
            # Result is empty or invalid (e.g., "scalar") — compute it
            computed_result = evaluate_result(
                temp, row["strike_type"], row["floor_strike"], row["cap_strike"]
            )
            if computed_result:
                row["result"] = computed_result
                result_filled_count += 1

    print(f"  Rows filled with actual_temp: {filled_count}")
    print(f"  Result column also filled: {result_filled_count}")
    print(f"  Cross-validated against existing result: {validated_count}")
    print(f"  Mismatches found: {mismatch_count}")
    print(f"  Still missing (ACIS unavailable): {still_missing}")

    if mismatches:
        print(f"\n  ⚠ MISMATCHES (ACIS temp vs existing Kalshi result):")
        for m in mismatches:
            print(f"    {m['city']} {m['date']} | {m['bracket']} | "
                  f"ACIS={m['acis_temp']}°F | "
                  f"existing_result={m['existing_result']} vs computed={m['computed_result']} | "
                  f"type={m['strike_type']} floor={m['floor']} cap={m['cap']}")
    print()

    # ── Step 4: Write output ────────────────────────────────────────────
    print("Step 4: Writing output CSV...")
    OUTPUT_CSV.parent.mkdir(parents=True, exist_ok=True)

    with open(OUTPUT_CSV, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)

    print(f"  Written to: {OUTPUT_CSV}")
    print()

    # ── Summary ─────────────────────────────────────────────────────────
    print("=" * 70)
    print("SUMMARY")
    print("=" * 70)
    remaining = sum(1 for r in rows if r["actual_temp"].strip() == "")
    print(f"  Original missing:     {total_missing} rows")
    print(f"  Successfully filled:  {filled_count} rows")
    print(f"  Still missing:        {remaining} rows")
    print(f"  Validation passed:    {validated_count}/{validated_count + mismatch_count}")
    if mismatch_count > 0:
        print(f"  ⚠ Mismatches:        {mismatch_count} (review above)")
    else:
        print(f"  ✓ All validations passed!")
    print(f"\nOutput: {OUTPUT_CSV}")


if __name__ == "__main__":
    main()
