"""Analyze EV pipeline output for tradeable signals."""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
pipeline_dir = ROOT / "strategies" / "weather_modeling" / "ev_pipeline"

files = sorted(pipeline_dir.glob("ev_pipeline_live_*.json"))
if not files:
    print("No EV pipeline files found")
    exit(1)

latest = files[-1]
print(f"Analyzing: {latest.name}")

with open(latest) as f:
    sigs = json.load(f)
if not isinstance(sigs, list):
    sigs = sigs.get("signals", [])

print(f"Total signals: {len(sigs)}")

pos = [s for s in sigs if s.get("net_ev_cents", 0) > 0]
neg = [s for s in sigs if s.get("net_ev_cents", 0) < 0]

print(f"Positive EV: {len(pos)}")
print(f"Negative EV: {len(neg)}")

if pos:
    print("\n=== POSITIVE EV SIGNALS ===")
    for s in sorted(pos, key=lambda x: x.get("net_ev_cents", 0), reverse=True):
        b = f"{s['floor']}-{s['cap']}F"
        print(f"  {s['city']:6s} {s['event_date']:12s} {b:20s} "
              f"pred={s['ridge_pred_f']:.1f}F sigma={s['sigma_f']:.1f}F "
              f"P(hit)={s['p_hit']:.1%} "
              f"bid={s['yes_bid']:.3f} ask={s['yes_ask']:.3f} "
              f"EV=+{s['net_ev_cents']:.1f}c "
              f"Kelly={s.get('kelly_fraction',0):.0%}")

print("\n=== TOP 10 LEAST NEGATIVE EV ===")
for s in sorted(neg, key=lambda x: x.get("net_ev_cents", 0), reverse=True)[:10]:
    b = f"{s['floor']}-{s['cap']}F"
    print(f"  {s['city']:6s} {s['event_date']:12s} {b:20s} "
          f"pred={s['ridge_pred_f']:.1f}F sigma={s['sigma_f']:.1f}F "
          f"P(hit)={s['p_hit']:.1%} "
          f"bid={s['yes_bid']:.3f} ask={s['yes_ask']:.3f} "
          f"EV={s['net_ev_cents']:+.1f}c "
          f"Kelly={s.get('kelly_fraction',0):.0%}")

print("\n=== JUL 8 SIGNALS ===")
jul8 = [s for s in sigs if "2026-07-08" in str(s.get("event_date", ""))]
for s in sorted(jul8, key=lambda x: x.get("net_ev_cents", 0), reverse=True)[:5]:
    b = f"{s['floor']}-{s['cap']}F"
    print(f"  {s['city']:6s} {s['event_date']:12s} {b:20s} "
          f"pred={s['ridge_pred_f']:.1f}F P(hit)={s['p_hit']:.1%} "
          f"EV={s['net_ev_cents']:+.1f}c bid={s['yes_bid']:.3f}")
