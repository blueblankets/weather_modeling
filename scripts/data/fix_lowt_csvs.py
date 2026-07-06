"""
fix_lowt_csvs.py
================
Normalize LOWT CSV files that have mixed formatting (some rows have 15 columns,
others have 17). Outputs clean CSV with a unified schema compatible with the
KXHIGH format subset.

The two formats:
  Format 1 (15 cols): event_date,series_ticker,event_ticker,bracket_ticker,
    strike_type,floor_strike,cap_strike,yes_bid,yes_ask,yes_mid,
    actual_temp,result,candle_ts_utc,hours_from_close,target_hours_before

  Format 2 (17 cols): same as above but with no_bid,no_ask inserted after yes_mid,
    and open_interest,volume_fp after candle_ts_utc instead of hours_from_close.

Usage: .venv/Scripts/python.exe scripts/data/fix_lowt_csvs.py
"""

from pathlib import Path
import csv

ROOT = Path(__file__).resolve().parent.parent.parent
RAW_DIR = ROOT / "data" / "raw"
OUT_DIR = ROOT / "data" / "processed"

# Columns from Format 1 that match KXHIGH schema (plus we keep candle_ts_utc for datetime)
FINAL_COLS_15 = [
    "event_date", "series_ticker", "event_ticker", "bracket_ticker",
    "strike_type", "floor_strike", "cap_strike",
    "yes_bid", "yes_ask", "yes_mid",
    "actual_temp", "result", "candle_ts_utc"
]

FINAL_COLS_17 = [
    "event_date", "series_ticker", "event_ticker", "bracket_ticker",
    "strike_type", "floor_strike", "cap_strike",
    "yes_bid", "yes_ask", "yes_mid",
    "no_bid", "no_ask", "actual_temp", "result", "close_time",
    "open_interest", "volume_fp"
]


def fix_csv(input_path, output_path):
    """Read input CSV handling both 15-col and 17-col formats, write unified 17-col."""
    with open(input_path, "r", newline="") as f:
        reader = csv.reader(f)
        rows = list(reader)

    header = rows[0]
    n_header = len(header)

    print(f"  Input:  {input_path.name} ({len(rows)-1} data rows)")
    print(f"  Header cols: {n_header}")

    # Detect which format the _data_ rows use
    # Count column lengths of all data rows
    from collections import Counter
    col_counts = Counter(len(r) for r in rows[1:])
    print(f"  Data row column counts: {dict(col_counts)}")

    # Dominant format
    dominant = col_counts.most_common(1)[0][0]
    print(f"  Dominant format: {dominant} cols")

    final_cols = FINAL_COLS_17 if dominant == 17 else FINAL_COLS_15

    out_rows = [final_cols]
    for row in rows[1:]:
        n = len(row)
        if n == 17:
            # Map to final columns using known format 2 indices
            out_row = [
                row[0],  # event_date
                row[1],  # series_ticker
                row[2],  # event_ticker
                row[3],  # bracket_ticker
                row[4],  # strike_type
                row[5],  # floor_strike
                row[6],  # cap_strike
                row[7],  # yes_bid
                row[8],  # yes_ask
                row[9],  # yes_mid
                row[10],  # no_bid
                row[11],  # no_ask
                row[12],  # actual_temp
                row[13],  # result
                row[14],  # close_time/candle_ts_utc
                row[15],  # open_interest / hours_from_close
                row[16],  # volume_fp / target_hours_before
            ]
        elif n == 15:
            # Map using format 1 indices
            out_row = [
                row[0],  # event_date
                row[1],  # series_ticker
                row[2],  # event_ticker
                row[3],  # bracket_ticker
                row[4],  # strike_type
                row[5],  # floor_strike
                row[6],  # cap_strike
                row[7],  # yes_bid
                row[8],  # yes_ask
                row[9],  # yes_mid
                "",  # no_bid (not available)
                "",  # no_ask (not available)
                row[10],  # actual_temp
                row[11],  # result
                row[12],  # candle_ts_utc
                row[13],  # hours_from_close
                row[14],  # target_hours_before
            ]
        else:
            print(f"    WARNING: skipping row with {n} cols: {str(row)[:100]}")
            continue

        if len(out_row) != 17:
            print(f"    WARNING: out_row has {len(out_row)} cols instead of 17: {out_row}")
            continue
        out_rows.append(out_row)

    # Write output
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    with open(output_path, "w", newline="") as f:
        writer = csv.writer(f)
        writer.writerows(out_rows)

    print(f"  Output: {output_path.name} ({len(out_rows)-1} rows)")
    print()


def main():
    print("=" * 60)
    print("LOWT CSV FIX — Normalize mixed formats")
    print("=" * 60)

    for city_code in ["KXLOWTLAX", "KXLOWTCHI", "KXLOWTSFO"]:
        input_path = RAW_DIR / f"{city_code}_prices.csv"
        output_path = OUT_DIR / f"{city_code}_normalized.csv"

        if not input_path.exists():
            print(f"  {city_code}: {input_path.name} not found, skipping")
            continue
        fix_csv(input_path, output_path)

    print("Done!")


if __name__ == "__main__":
    main()
