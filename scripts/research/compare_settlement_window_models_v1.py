"""Independent paired repair scores, grouped by station and event date."""

import sys
from pathlib import Path
from zoneinfo import ZoneInfo
import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts.research.rerun_settlement_window_residuals_v1 import (  # noqa: E402
    REPORT,
    SOURCE,
    rows,
    read,
    save,
    key,
    comparison,
    INPUTS,
    v5,
)


def mean_grouped(values, fields):
    from collections import defaultdict

    grouped = defaultdict(list)
    for r in values:
        grouped[(r["station"], r["event_local_date"])].append([r[f] for f in fields])
    daily = {k: np.mean(v, axis=0) for k, v in grouped.items()}
    station = {
        s: np.mean([v for (ss, d), v in daily.items() if ss == s], axis=0)
        for s in sorted({s for s, d in daily})
    }
    return {
        "equal_station_mean_date": dict(zip(fields, np.mean(list(station.values()), axis=0))),
        "stations": {s: dict(zip(fields, v)) for s, v in station.items()},
    }


def main():
    cfg = read(REPORT / "model_configs/location.json")
    grid = v5.thresholds(cfg)
    for arm in ["location", "width"]:
        values = []
        oldpath = (
            ROOT
            / "reports/research"
            / (
                "intraday_probability_model_v5_operator_residual"
                if arm == "location"
                else "intraday_probability_model_v5_conditional_width"
            )
            / "predictions.csv.gz"
        )
        if not oldpath.exists():
            oldpath = SOURCE / oldpath.relative_to(ROOT)
        prior = rows(oldpath)
        new = rows(REPORT / ("v5_" + arm) / "predictions.csv.gz")
        assert [key(r) for r in prior] == [key(r) for r in new]
        for a, b in zip(prior, new):
            assert a["label_max_temp_f"] == b["label_max_temp_f"]
            y = float(a["label_max_temp_f"])
            item = {f: a[f] for f in ("station", "event_local_date", "decision_time_utc")}
            local = v5.parse_utc(a["decision_time_utc"]).astimezone(
                ZoneInfo(cfg["stations"][a["station"]]["timezone"])
            )
            progress = (local.hour + local.minute / 60 - 5) / 14
            item["band"] = "early" if progress < 1 / 3 else ("mid" if progress < 2 / 3 else "late")
            for prefix, r in [("old", a), ("corrected", b)]:
                location = float(
                    r["v5_location_f" if arm == "location" else "frozen_v5_location_f"]
                )
                scale = float(r["v5_scale_f" if arm == "location" else "conditional_scale_f"])
                prob = np.fromstring(
                    r[
                        "v5_probabilistic_survival"
                        if arm == "location"
                        else "conditional_width_survival"
                    ],
                    sep="|",
                )
                expected = 1 / (1 + np.exp(np.clip((grid - location) / scale, -700, 700)))
                assert np.max(np.abs(expected - prob)) < 1e-8
                target = (y >= grid).astype(float)
                item[prefix + "_crps"] = float(np.sum((target - prob) ** 2))
                item[prefix + "_mae"] = abs(location - y)
                item[prefix + "_coverage50"] = float(abs(location - y) <= scale * np.log(3))
                item[prefix + "_coverage90"] = float(abs(location - y) <= scale * np.log(19))
                item[prefix + "_mean_survival_bias"] = float(np.mean(prob - target))
            values.append(item)
        fields = [
            p + "_" + f
            for p in ("old", "corrected")
            for f in ("crps", "mae", "coverage50", "coverage90", "mean_survival_bias")
        ]
        result = {
            "rows": len(values),
            "station_dates": len({(r["station"], r["event_local_date"]) for r in values}),
            "method": "paired identical decisions; intraday mean within date, mean dates within station, equal station mean; 10000 station-stratified date bootstrap seed20260905; interval coverage describes unclipped logistic distribution, not an absorbing floor",
            "summary": mean_grouped(values, fields),
            "paired_crps": comparison(values, "old_crps", "corrected_crps"),
            "paired_mae": comparison(values, "old_mae", "corrected_mae"),
            "decision_time": {
                band: {
                    "rows": sum(r["band"] == band for r in values),
                    "summary": mean_grouped([r for r in values if r["band"] == band], fields),
                    "paired_crps": comparison(
                        [r for r in values if r["band"] == band], "old_crps", "corrected_crps"
                    ),
                }
                for band in ("early", "mid", "late")
            },
        }
        save(REPORT / ("comparison_" + arm + ".json"), result)
        print(
            arm,
            result["summary"]["equal_station_mean_date"],
            result["paired_crps"]["ci95"],
            flush=True,
        )
    save(REPORT / "comparison_inputs.json", INPUTS)


if __name__ == "__main__":
    main()
