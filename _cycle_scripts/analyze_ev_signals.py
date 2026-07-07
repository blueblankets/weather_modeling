"""Analyze EV pipeline output for tradeable signals."""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
pipeline_dir = ROOT / "strategies" / "weather_modeling" / "ev_pipeline"

# Find latest
files = sorted(pipeline_dir.glob("ev_pipeline_live_*.json"))
if not files:
    print("No EV pipeline files found")
    exit(1)

latest = files[-1]
print(f"Analyzing: {latest.name}")

with open(latest) as f:
    data = json.load(f)

sigs = data if isinstance(data, list) else data.get("signals", [])
print(f"Total signals: {len(sigs)}")
print()

pos = [s for s in sigs if s.get("net_ev_cents", 0) > 0]
neg = [s for s in sigs if s.get("net_ev_cents", 0) < 0]
print(f"Positive EV: {len(pos)}")
print(f"Negative EV: {len(neg)}")
print()

if pos:
    print("=== POSITIVE EV SIGNALS ===")
    for s in sorted(pos, key=lambda x: x.get("net_ev_cents", 0), reverse=True):
        print(f"  {s['city']:6s} {s['event_date']:12s} {s['bracket']:20s} "
              f"pred={s['ridge_pred_f']:.1f}F σ={s['sigma_f']:.1f}F "
              f"P(hit)={s['p_hit']:.1%} "
              f"bid={s['current_bid']:.3f} ask={s['current_ask']:.3f} "
              f"EV=+{s['net_ev_cents']:.1f}c "
              f"Kelly={s.get('kelly_fraction',0):.0%}")

print()
print("=== TOP 10 LEAST NEGATIVE EV ===")
neg_sorted = sorted(neg, key=lambda x: x.get("net_ev_cents", 0), reverse=True)
for s in neg_sorted[:10]:
    print(f"  {s['city']:6s} {s['event_date']:12s} {s['bracket']:20s} "
          f"pred={s['ridge_pred_f']:.1f}F σ={s['sigma_f']:.1f}F "
          f"P(hit)={s['p_hit']:.1%} "
          f"bid={s['current_bid']:.3f} ask={s['current_ask']:.3f} "
          f"EV={s['net_ev_cents']:+.1f}c "
          f"Kelly={s.get('kelly_fraction',0):.0%}")

print()
print("=== JUL 8 SIGNALS ===")
jul8 = [s for s in sigs if "2026-07-08" in str(s.get("event_date", ""))]
for s in sorted(jul8, key=lambda x: x.get("net_ev_cents", 0), reverse=True)[:5]:
    print(f"  {s['city']:6s} {s['event_date']:12s} {s['bracket']:20s} "
          f"pred={s['ridge_pred_f']:.1f}F P(hit)={s['p_hit']:.1%} "
          f"EV={s['net_ev_cents']:+.1f}c bid={s['current_bid']:.3f}")
