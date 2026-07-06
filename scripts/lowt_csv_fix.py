"""
lowt_csv_fix.py — Normalize KXLOWT* price CSVs to unified 19-column schema.

Detects format per-row: 19-col unified, 17-col old-format, 15-col standard.
Also detects misaligned 17-col data IN a 19-col row (sentinel values in actual_temp).
"""
import csv
from pathlib import Path

RAW = Path(__file__).resolve().parent.parent / "data" / "raw"

HEADER = [
    "event_date", "series_ticker", "event_ticker", "bracket_ticker",
    "strike_type", "floor_strike", "cap_strike",
    "yes_bid", "yes_ask", "yes_mid",
    "actual_temp", "result",
    "candle_ts_utc", "hours_from_close", "target_hours_before",
    "no_bid", "no_ask", "open_interest", "volume_fp",
]

# Old 17-col: [10]=no_bid, [11]=no_ask, [12]=actual_temp, [13]=result,
# [14]=close_time, [15]=open_interest, [16]=volume_fp
# Map to unified:
#   unified[10] = old[12], unified[11] = old[13], unified[12] = old[14]
#   unified[15] = old[10], unified[16] = old[11], unified[17] = old[15], unified[18] = old[16]
OLD17 = {0:0,1:1,2:2,3:3,4:4,5:5,6:6,7:7,8:8,9:9,10:15,11:16,12:10,13:11,14:12,15:17,16:18}

# Standard 15-col: [0..14] → [0..14]
STD15 = {i: i for i in range(15)}

# Reverse: unified->old for detecting misaligned rows
# If unified[10] (actual_temp) contains '0.0000' or '1.0000' (old no_bid/no_ask),
# this row might be misaligned 17-col data in a 19-col frame
def looks_misaligned(row):
    """Detect if 19-col row actually has 17-col data in old positions."""
    if len(row) < 17:
        return False
    val_10 = row[10].strip()
    val_15 = row[15].strip()
    # If actual_temp[10] looks like a price (0.0000-1.0000) and
    # no_bid[15] looks like a temperature (>30 or empty), it's misaligned
    try:
        v10 = float(val_10) if val_10 else None
        v15 = float(val_15) if val_15 else None
        # Typical actual_temp is 20-120F. no_bid is 0-1.
        if v10 is not None and v10 <= 1.0:
            return True
        if v15 is not None and v15 > 1.0:
            return True
    except (ValueError, TypeError):
        pass
    return False


def fix_misaligned(row):
    """Fix a misaligned 19-col row where data is in old 17-col positions."""
    fixed = [""] * 19
    for old_i, new_i in OLD17.items():
        if old_i < len(row):
            fixed[new_i] = row[old_i]
    return fixed


def fix_file(path):
    with open(path, newline="") as f:
        reader = csv.reader(f)
        header = next(reader)
        data = list(reader)

    fixed = []
    stats = {"19": 0, "17_remap": 0, "15_remap": 0, "misaligned_fix": 0}
    for row in data:
        if not row or not any(c.strip() for c in row):
            continue
        rlen = len(row)
        if rlen == 19:
            if looks_misaligned(row):
                fixed.append(fix_misaligned(row))
                stats["misaligned_fix"] += 1
            else:
                fixed.append(row)
                stats["19"] += 1
        elif rlen == 17:
            fixed.append(remap(row, OLD17, 19))
            stats["17_remap"] += 1
        elif rlen == 15:
            fixed.append(remap(row, STD15, 19))
            stats["15_remap"] += 1
        else:
            r = list(row)
            if len(r) > 19:
                r = r[:19]
            while len(r) < 19:
                r.append("")
            fixed.append(r)
            stats["other"] = stats.get("other", 0) + 1

    with open(path, "w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(HEADER)
        writer.writerows(fixed)

    parts = [f"{k}={v}" for k, v in stats.items() if v > 0]
    print(f"  {path.name}: {len(fixed)} rows ({', '.join(parts)})")


def remap(row, mapping, n):
    out = [""] * n
    for old_i, new_i in mapping.items():
        if old_i < len(row):
            out[new_i] = row[old_i]
    return out


def validate():
    for fname in ["KXLOWTLAX_prices.csv", "KXLOWTCHI_prices.csv", "KXLOWTSFO_prices.csv"]:
        p = RAW / fname
        bad = 0
        with open(p, newline="") as f:
            reader = csv.DictReader(f)
            n, resolved, has_actual = 0, 0, 0
            dates = set()
            for row in reader:
                n += 1
                dates.add(row.get("event_date", ""))
                r = row.get("result", "").strip()
                if r in ("yes", "no"):
                    resolved += 1
                elif r and r not in ("", "nan"):
                    bad += 1
                t = row.get("actual_temp", "").strip()
                if t and t not in ("", "nan"):
                    try:
                        float(t)
                        if float(t) > 0:
                            has_actual += 1
                    except ValueError:
                        pass
        status = "OK" if bad == 0 else f"{bad} BAD results"
        print(f"  {fname}: {n} rows, {len(dates)} dates, "
              f"{resolved} resolved, {has_actual} actual_temp [{status}]")


if __name__ == "__main__":
    print("=== LOWT CSV Fix ===\n")
    for fname in ["KXLOWTLAX_prices.csv", "KXLOWTCHI_prices.csv", "KXLOWTSFO_prices.csv"]:
        p = RAW / fname
        if p.exists():
            fix_file(p)

    print("\nValidation:")
    validate()
