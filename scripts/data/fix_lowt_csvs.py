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

# All three files now consistently use this 19-column format:
# event_date, series_ticker, event_ticker, bracket_ticker, strike_type,
# floor_strike, cap_strike, yes_bid, yes_ask, yes_mid, actual_temp, result,
# candle_ts_utc, hours_from_close, target_hours_before, no_bid, no_ask,
# open_interest, volume_fp

# Target columns matching KXHIGH schema (17-col format):
FINAL_COLS = [
    "event_date", "series_ticker", "event_ticker", "bracket_ticker",
    "strike_type", "floor_strike", "cap_strike",
    "yes_bid", "yes_ask", "yes_mid",
    "no_bid", "no_ask", "actual_temp", "result", "close_time",
    "open_interest", "volume_fp"
]


def fix_csv(input_path, output_path):
    """Read 19-col CSV, write 17-col unified format matching KXHIGH schema."""
    with open(input_path, "r", newline="") as f:
        reader = csv.reader(f)
        rows = list(reader)

    print(f"  Input:  {input_path.name} ({len(rows)-1} data rows)")
    print(f"  Rows: {len(rows)-1}")

    # Map 19-col indices to 17-col output:
    # 0=event_date, 1=series_ticker, 2=event_ticker, 3=bracket_ticker,
    # 4=strike_type, 5=floor_strike, 6=cap_strike,
    # 7=yes_bid, 8=yes_ask, 9=yes_mid,
    # 10=actual_temp, 11=result, 12=candle_ts_utc,
    # 13=hours_from_close, 14=target_hours_before,
    # 15=no_bid, 16=no_ask, 17=open_interest, 18=volume_fp
    #
    # Target: event_date(0), series_ticker(1), event_ticker(2), bracket_ticker(3),
    #   strike_type(4), floor_strike(5), cap_strike(6),
    #   yes_bid(7), yes_ask(8), yes_mid(9),
    #   no_bid(15), no_ask(16), actual_temp(10), result(11), close_time(12),
    #   open_interest(17), volume_fp(18)

    col_map = [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 15, 16, 10, 11, 12, 17, 18]

    out_rows = [FINAL_COLS]
    for row in rows[1:]:
        if len(row) != 19:
            print(f"    WARNING: skipping row with {len(row)} cols")
            continue
        out_row = [row[i] for i in col_map]
        # Map candle_ts_utc -> close_time (rename for KXHIGH compatibility)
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
