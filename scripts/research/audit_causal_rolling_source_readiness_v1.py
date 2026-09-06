"""Audit frozen 05:00 inputs without fitting a model or scoring outcomes."""
from __future__ import annotations

import gzip
import hashlib
import json
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
CONFIG = ROOT / "configs/intraday_probability_model_v5_operator_residual.json"
OUT = ROOT / "reports/research/causal_rolling_source_readiness_v1"
KEY = ["station", "event_local_date", "decision_time_utc"]
MODELS = ["hrrr", "gfs", "gefs", "hrrr_supp"]


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def require(condition: bool, message: str) -> None:
    if not condition:
        raise ValueError(message)


def bound(item: dict, identities: dict) -> Path:
    path = ROOT / item["path"]
    actual = sha(path)
    require(actual == item["sha256"], f"hash mismatch: {path}")
    if "bytes" in item:
        require(path.stat().st_size == item["bytes"], f"size mismatch: {path}")
    identities[item["path"]] = actual
    return path


def exact_five(frame: pd.DataFrame, timezone: str) -> pd.DataFrame:
    local = pd.to_datetime(frame.decision_time_utc, utc=True).dt.tz_convert(timezone)
    require((local.dt.strftime("%Y-%m-%d") == frame.event_local_date).all(),
            "decision date differs from station local date")
    return frame[local.dt.strftime("%H:%M:%S") == "05:00:00"].copy()


def classify_timing(record: dict, decision: str) -> str:
    available = pd.Timestamp(record["assumed_available_at_utc"])
    require(available <= pd.Timestamp(decision), "assumed availability after decision")
    certified = record["availability_certified"] == "true"
    stamp = record["certified_available_at_utc"]
    if certified:
        require(bool(stamp), "certification flag without timestamp")
        require(pd.Timestamp(stamp) <= pd.Timestamp(decision), "certified availability after decision")
        return "certified_by_decision"
    return "assumed_only"


def run() -> dict:
    config = json.loads(CONFIG.read_text())
    identities = {str(CONFIG.relative_to(ROOT)).replace("\\", "/"): sha(CONFIG)}
    summaries, lineage = {}, []
    for station, spec in sorted(config["stations"].items()):
        view_path = bound(spec, identities)
        manifest_path = bound({"path": spec["manifest_path"], "sha256": spec["manifest_sha256"]}, identities)
        bound({"path": spec["validation_path"], "sha256": spec["validation_sha256"]}, identities)
        view_manifest = json.loads(manifest_path.read_text())
        panel_path = bound(view_manifest["panel_input"], identities)
        vc_path = ROOT / Path(spec["manifest_path"]).parent / "TRAINING_VIEW_CONFIG_V1.json"
        vc = json.loads(vc_path.read_text())
        # Manifest binds the canonical config rather than the file's whitespace.
        canonical = (json.dumps(vc, sort_keys=True, separators=(",", ":"), ensure_ascii=True) + "\n").encode()
        require(hashlib.sha256(canonical).hexdigest() == view_manifest["config_canonical_sha256"], "view config mismatch")
        identities[str(vc_path.relative_to(ROOT)).replace("\\", "/")] = sha(vc_path)
        pc = vc["panel_input"]
        pm_path = bound({"path": pc["manifest_path"], "sha256": pc["manifest_sha256"]}, identities)
        bound({"path": pc["validation_path"], "sha256": pc["validation_sha256"]}, identities)
        pm = json.loads(pm_path.read_text())
        fp = bound(pm["inputs"]["forecast"], identities)
        fc = pm["inputs"]["forecast"]
        fm_path = bound({"path": fc["manifest_path"], "sha256": fc["manifest_sha256"]}, identities)
        fm = json.loads(fm_path.read_text())
        view = pd.read_csv(view_path, dtype=str, keep_default_na=False)
        require(not view.duplicated(KEY).any(), "duplicate view decision")
        require(set(view.station) == {station}, "view station substitution")
        five = exact_five(view, spec["timezone"])
        require(not five.duplicated("event_local_date").any(), "duplicate 05:00 date")
        panel = exact_five(pd.read_csv(panel_path, dtype=str, keep_default_na=False), spec["timezone"])
        require(not panel.duplicated(KEY + ["threshold_f"]).any(), "duplicate panel threshold")
        require((panel.groupby(KEY).size() == 3).all(), "incomplete panel group")
        for col in KEY + vc["feature_allowlist"] + [f"{m}_selected_cycle_utc" for m in MODELS]:
            require((panel.groupby(KEY)[col].nunique() == 1).all(), f"threshold variant {col}")
        panel = panel.drop_duplicates(KEY)
        joined = five.merge(panel, on=KEY, suffixes=("_view", ""), validate="one_to_one")
        require(len(joined) == len(five), "view decision absent from panel")
        for col in vc["feature_allowlist"]:
            require((joined[col + "_view"] == joined[col]).all(), f"feature mismatch {col}")
        wanted = {(m, c) for m in MODELS for c in joined[f"{m}_selected_cycle_utc"] if c}
        cols = ["station", "model", "cycle_utc", "valid_time_utc", "variable",
                "source_grid_identity_sha256", "availability_certified", "availability_method",
                "assumed_available_at_utc", "certified_available_at_utc", "assumed_delay_minutes",
                "source_artifact_path", "source_artifact_sha256", "source_collection_id", "collector_sha256"]
        kept, row_counts, flags = [], {}, {}
        for chunk in pd.read_csv(fp, usecols=cols, dtype=str, keep_default_na=False, chunksize=200000):
            require(set(chunk.station) == {station}, "forecast station substitution")
            for m, n in chunk.model.value_counts().items():
                row_counts[m] = row_counts.get(m, 0) + int(n)
            for flag, n in chunk.availability_certified.value_counts().items():
                flags[flag] = flags.get(flag, 0) + int(n)
            mask = [(m, c) in wanted for m, c in zip(chunk.model, chunk.cycle_utc)]
            kept.append(chunk.loc[mask])
        source = pd.concat(kept, ignore_index=True)
        runs = {}
        for key, group in source.groupby(["model", "cycle_utc"]):
            item = {}
            for col in set(cols) - {"model", "cycle_utc", "valid_time_utc", "variable"}:
                values = sorted(set(group[col]))
                require(len(values) == 1, f"inconsistent selected run {key} {col}")
                item[col] = values[0]
            require(bool(item["source_artifact_path"]) and len(item["source_artifact_sha256"]) == 64, "missing artifact identity")
            item["valid_times"] = sorted(set(group.valid_time_utc))
            item["source_rows"] = len(group)
            runs[key] = item
        missing = {m: 0 for m in MODELS}
        timing = {}
        short = {m: 0 for m in MODELS}
        for row in joined.to_dict("records"):
            for model in MODELS:
                cycle = row[f"{model}_selected_cycle_utc"]
                base = {k: row[k] for k in KEY}
                base.update(model=model, cycle_utc=cycle, forecast_table_sha256=fc["sha256"], checkpoint_sha256=fm["checkpoint_sha256"])
                if not cycle:
                    missing[model] += 1
                    lineage.append({**base, "timing_status": "missing_selected_cycle"})
                    continue
                require((model, cycle) in runs, "selected run absent from bound source")
                item = dict(runs[(model, cycle)])
                require(item["source_grid_identity_sha256"] == row[f"{model}_selected_grid_identity_sha256"], "selected grid mismatch")
                times = item.pop("valid_times")
                status = classify_timing(item, row["decision_time_utc"])
                timing[status] = timing.get(status, 0) + 1
                end = pd.Timestamp(row["event_local_date"], tz=spec["timezone"]) + pd.DateOffset(days=1)
                last = pd.Timestamp(times[-1])
                horizon_short = last < end.tz_convert("UTC") - pd.Timedelta(hours=1)
                short[model] += int(horizon_short)
                lineage.append({**base, **item, "timing_status": status,
                                "first_valid_time_utc": times[0], "last_valid_time_utc": times[-1],
                                "ends_before_last_local_hour": horizon_short})
        require(row_counts == fm["forecast_rows_by_model"], "assembly row count mismatch")
        complete = (five[["is_missing_hrrr", "is_missing_gfs", "is_missing_gefs"]] == "0").all(axis=1)
        summaries[station] = {"training_decisions": len(view), "training_dates": view.event_local_date.nunique(),
                              "exact_0500_dates": len(five), "panel_0500_dates": len(panel),
                              "dropped_0500_dates": len(panel) - len(five),
                              "three_temperature_families_present_dates": int(complete.sum()),
                              "date_start": five.event_local_date.min(), "date_end": five.event_local_date.max(),
                              "forecast_rows_by_model": row_counts, "forecast_certification_flags": flags,
                              "selected_cycle_missing": missing, "selected_timing_status": timing,
                              "selected_horizon_ends_before_last_local_hour": short,
                              "checkpoint_sha256": fm["checkpoint_sha256"]}
        print(station, json.dumps(summaries[station]), flush=True)
    OUT.mkdir(parents=True, exist_ok=True)
    csv_bytes = pd.DataFrame(lineage).fillna("").to_csv(index=False, lineterminator="\n").encode()
    lp = OUT / "selected_source_lineage.csv.gz"
    lp.write_bytes(gzip.compress(csv_bytes, mtime=0))
    result = {"audit_id": "causal_rolling_source_readiness_v1", "integrity_verdict": "PASS",
              "strict_historical_availability_verdict": "NO-GO" if any(s["selected_timing_status"].get("assumed_only", 0) for s in summaries.values()) else "REVIEW_REQUIRED",
              "scope": "05:00 local source readiness; no model fitting or outcome scoring",
              "stations": summaries, "input_sha256": identities,
              "program_sha256": sha(Path(__file__)), "lineage_sha256": sha(lp), "lineage_rows": len(lineage),
              "limitations": ["Checks bound assembled bytes, not a fresh raw-cloud generation audit.",
                              "Run selection correctness and numerical forecast feature reconstruction remain upstream validator responsibilities.",
                              "Horizon end check does not establish complete within-day temporal coverage.",
                              "Existing ACIS labels and observation timestamps are research proxies/assumptions.",
                              "No search for additional external model archives is performed."]}
    (OUT / "audit.json").write_text(json.dumps(result, sort_keys=True, indent=2) + "\n", encoding="utf-8")
    return result


if __name__ == "__main__":
    run()
