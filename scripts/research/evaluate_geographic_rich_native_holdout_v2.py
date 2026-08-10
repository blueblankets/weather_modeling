"""Fail-closed evaluation of the corrected geographic replication v2."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd


ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))
import collect_geographic_holdout_quotes as common  # noqa: E402
import collect_geographic_holdout_quotes_v2 as quote_v2  # noqa: E402
import collect_noaa_native_geographic_v2 as noaa_v2  # noqa: E402
import rich_native_market_development as rich  # noqa: E402
from market_prior_weather_correction import (  # noqa: E402
    ModelSpec,
    load_valid_candles,
    predict_model,
    sign_flip_p,
)


DEFAULT_POLICY = ROOT / "configs/geographic_rich_native_transfer_v2.json"
DEFAULT_OUTPUT = ROOT / "reports/research/geographic_rich_native_transfer_v2"


def canonical_csv_bytes(frame: pd.DataFrame) -> bytes:
    return frame.to_csv(
        index=False,
        lineterminator="\n",
        na_rep="",
        float_format="%.10g",
    ).encode("utf-8")


def bytes_sha256(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def ends_with_newline(path: Path) -> bool:
    if path.stat().st_size == 0:
        return True
    with path.open("rb") as handle:
        handle.seek(-1, 2)
        return handle.read(1) == b"\n"


def verify_policy(
    policy: dict[str, Any],
    policy_path: Path,
    expected_policy_sha256: str | None = None,
) -> list[dict[str, Any]]:
    if policy_path.resolve() != DEFAULT_POLICY.resolve():
        raise RuntimeError("v2 evaluator accepts only the locked default policy")
    observed_policy_sha256 = hashlib.sha256(policy_path.read_bytes()).hexdigest()
    if (
        expected_policy_sha256 is not None
        and observed_policy_sha256 != expected_policy_sha256
    ):
        raise RuntimeError(
            "policy SHA-256 mismatch: "
            f"expected={expected_policy_sha256}, "
            f"observed={observed_policy_sha256}"
        )
    required = {
        "name": "geographic_rich_native_transfer_v2",
        "policy_count": 1,
        "holdout_class": (
            "researcher-sealed geographic replication after prior exposure"
        ),
        "contractual_last_trading_time_local": "23:59:00",
        "signal_offset_seconds": -86400,
        "execution_offset_seconds": 60,
        "weather_model": "rich_ridge_100",
        "market_model": "ridge_010",
        "market_model_alpha": 10.0,
        "minimum_expected_ev": 0.03,
        "fee_rate": 0.07,
        "holdout_start": "2026-04-01",
        "holdout_end": "2026-06-30",
        "data_start": "2025-09-01",
        "weather_first_prediction_month": "2026-01",
        "market_feature_start": "2026-01-01",
        "minimum_weather_train_events": 500,
        "minimum_market_train_events": 150,
        "residual_window": 90,
        "minimum_residual_history": 10,
        "noaa_safety_margin_minutes": 15,
        "noaa_forecast_hours": 48,
        "minimum_noaa_candidate_cycles_per_event": 4,
        "max_noaa_source_recheck_age_minutes": 60,
        "minimum_exact_quote_coverage_overall": 0.9,
        "minimum_exact_quote_coverage_per_station": 0.9,
        "block_length_days": 7,
        "inference_draws": 1_000_000,
        "sign_flip_seed": 20260801,
        "block_bootstrap_seed": 20260802,
        "minimum_positive_holdout_stations": 5,
        "maximum_station_pnl_share": 0.45,
        "alpha": 0.05,
        "no_optional_stopping": (
            "This is one fixed geographic replication. No city, date, "
            "feature, model, threshold, fee, timestamp, exclusion, or "
            "statistical test may change after holdout access."
        ),
    }
    failures = [
        f"{key}: expected={expected!r}, observed={policy.get(key)!r}"
        for key, expected in required.items()
        if policy.get(key) != expected
    ]
    expected_core = [
        "KATL",
        "KBOS",
        "KDCA",
        "KDEN",
        "KHOU",
        "KLAX",
        "KMIA",
        "KNYC",
        "KPHL",
        "KPHX",
        "KSEA",
        "KSFO",
    ]
    expected_holdout = [
        "KAUS",
        "KMDW",
        "KDFW",
        "KLAS",
        "KMSP",
        "KMSY",
        "KOKC",
        "KSAT",
    ]
    if policy.get("core_market_training_stations") != expected_core:
        failures.append("core station set or order changed")
    if policy.get("holdout_stations") != expected_holdout:
        failures.append("holdout station set or order changed")
    core = set(policy["core_market_training_stations"])
    holdout = set(policy["holdout_stations"])
    if core & holdout:
        failures.append("core and holdout stations overlap")
    if len(core) != 12 or len(holdout) != 8:
        failures.append("policy must contain 12 core and 8 holdout stations")
    for model in noaa_v2.MODELS:
        if set(policy["allowed_cycle_hours_utc"][model]) != {0, 6, 12, 18}:
            failures.append(f"{model} is not restricted to extended cycles")
    for section in (
        "source_hashes_normalized_sha256",
        "implementation_hashes_normalized_sha256",
    ):
        for relative, expected in policy[section].items():
            if expected == "PENDING_LOCK":
                failures.append(f"unlocked hash for {relative}")
                continue
            path = ROOT / relative
            observed = (
                common.normalized_file_sha256(path)
                if path.exists()
                else "missing"
            )
            if observed != expected:
                failures.append(
                    f"{section} mismatch {relative}: "
                    f"expected={expected}, observed={observed}"
                )
    if failures:
        raise RuntimeError("Locked policy verification failed: " + "; ".join(failures))
    _, stations = quote_v2.load_policy(policy_path)
    return stations


def record_content_hash(record: dict[str, Any]) -> str:
    core = {
        key: value
        for key, value in record.items()
        if key not in {"retrieved_at_utc", "evidence_content_sha256"}
    }
    return bytes_sha256(
        json.dumps(
            core,
            ensure_ascii=True,
            separators=(",", ":"),
            sort_keys=True,
        ).encode("utf-8")
    )


def candle_quote_close(component: Any) -> float | None:
    if not isinstance(component, dict):
        return None
    raw = component.get("close_dollars")
    is_dollars = raw is not None
    if raw is None:
        raw = component.get("close")
    try:
        value = float(raw)
    except (TypeError, ValueError):
        return None
    if not is_dollars and value > 1:
        value /= 100
    return value if math.isfinite(value) else None


def assert_quote_record_integrity(record: dict[str, Any]) -> None:
    observed = record_content_hash(record)
    if observed != record.get("evidence_content_sha256"):
        raise RuntimeError(
            "quote evidence content hash mismatch for "
            f"{record.get('station')} {record.get('market_ticker')}"
        )
    if record.get("record_type") != quote_v2.RECORD_TYPE:
        return
    market = record.get("market_record")
    if not isinstance(market, dict):
        raise RuntimeError("market evidence lacks full market record")
    if common.object_sha256(market) != record.get("market_record_sha256"):
        raise RuntimeError("embedded market record hash mismatch")
    for label in ("signal", "execution"):
        candle = record.get(f"{label}_candle")
        expected = record.get(f"{label}_candle_sha256")
        if candle is None:
            if expected is not None:
                raise RuntimeError(f"{label} candle hash exists without candle")
        elif common.object_sha256(candle) != expected:
            raise RuntimeError(f"{label} candle hash mismatch")
    if record.get("api_retrieval_certified") is not True:
        raise RuntimeError("quote record lacks a successful API response")
    if not record.get("successful_endpoints"):
        raise RuntimeError("quote record lacks successful endpoint evidence")
    if record.get("quote_status") == "api_retrieval_failed":
        raise RuntimeError("quote record contains unresolved API failure")
    if record.get("quote_status") == "ok":
        expected_values = {
            "signal_yes_bid": candle_quote_close(
                record["signal_candle"].get("yes_bid")
            ),
            "signal_yes_ask": candle_quote_close(
                record["signal_candle"].get("yes_ask")
            ),
            "execution_yes_bid": candle_quote_close(
                record["execution_candle"].get("yes_bid")
            ),
            "execution_yes_ask": candle_quote_close(
                record["execution_candle"].get("yes_ask")
            ),
        }
        for field, expected_value in expected_values.items():
            observed = quote_v2.numeric(record.get(field))
            if (
                expected_value is None
                or observed is None
                or not math.isclose(
                    observed, expected_value, rel_tol=0, abs_tol=1e-12
                )
            ):
                raise RuntimeError(f"{field} is not reconstructed from candle")
        for prefix in ("signal", "execution"):
            bid = expected_values[f"{prefix}_yes_bid"]
            ask = expected_values[f"{prefix}_yes_ask"]
            if (
                bid is None
                or ask is None
                or not 0 <= bid <= ask <= 1
            ):
                raise RuntimeError(f"invalid {prefix} BBO")


def verify_quote_lineage(
    policy: dict[str, Any],
    stations: list[dict[str, Any]],
    raw_path: Path,
    canonical_path: Path,
    quotes_path: Path,
    coverage_path: Path,
    manifest_path: Path,
) -> tuple[list[dict[str, Any]], pd.DataFrame, pd.DataFrame]:
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    expected_hashes = {
        raw_path: manifest.get("raw_evidence_sha256"),
        canonical_path: manifest.get("canonical_evidence_sha256"),
        quotes_path: manifest.get("quotes_csv_sha256"),
        coverage_path: manifest.get("coverage_csv_sha256"),
    }
    for path, expected in expected_hashes.items():
        observed = common.file_sha256(path)
        if not expected or observed != expected:
            raise RuntimeError(
                f"quote lineage file hash mismatch {path}: "
                f"expected={expected}, observed={observed}"
            )
    if not manifest.get("dataset_complete"):
        raise RuntimeError("quote collector did not certify hard completeness")
    if int(manifest.get("uncertified_api_market_records", -1)) != 0:
        raise RuntimeError("quote manifest contains unresolved API retrievals")
    if manifest.get("api_close_time_used_for_decision") is not False:
        raise RuntimeError("quote manifest does not prohibit close_time decisions")
    if manifest.get("policy_normalized_sha256") != common.normalized_file_sha256(
        DEFAULT_POLICY
    ):
        raise RuntimeError("quote manifest policy hash mismatch")
    if manifest.get("policy_canonical_sha256") != common.object_sha256(policy):
        raise RuntimeError("quote manifest canonical policy hash mismatch")
    expected_collector = policy["implementation_hashes_normalized_sha256"][
        "scripts/research/collect_geographic_holdout_quotes_v2.py"
    ]
    if manifest.get("collector_normalized_sha256") != expected_collector:
        raise RuntimeError("quote manifest collector hash mismatch")

    if not ends_with_newline(raw_path):
        raise RuntimeError("raw quote evidence has a torn final record")
    if not ends_with_newline(canonical_path):
        raise RuntimeError("canonical quote evidence has a torn final record")
    raw = common.read_jsonl(raw_path)
    canonical = common.read_jsonl(canonical_path)
    for record in [*raw, *canonical]:
        assert_quote_record_integrity(record)
    rebuilt = quote_v2.canonicalize_evidence(
        raw,
        str(manifest["policy_canonical_sha256"]),
        str(manifest["collector_normalized_sha256"]),
    )
    if rebuilt != canonical:
        raise RuntimeError("canonical quote evidence is not reproducible from raw")

    rebuilt_quotes = quote_v2.materialize_quotes(canonical)
    if bytes_sha256(canonical_csv_bytes(rebuilt_quotes)) != common.file_sha256(
        quotes_path
    ):
        raise RuntimeError("quote CSV is not reproducible from canonical evidence")
    rebuilt_coverage = quote_v2.build_coverage(
        quote_v2.expected_station_dates(stations), canonical
    )
    if bytes_sha256(
        canonical_csv_bytes(rebuilt_coverage)
    ) != common.file_sha256(coverage_path):
        raise RuntimeError("coverage CSV is not reproducible from evidence")

    for record in quote_v2.market_records(canonical):
        times = quote_v2.contractual_times(
            str(record["event_date"]),
            next(
                station["timezone"]
                for station in stations
                if station["station"] == record["station"]
            ),
            str(policy["contractual_last_trading_time_local"]),
            int(policy["signal_offset_seconds"]),
            int(policy["execution_offset_seconds"]),
        )
        if (
            int(record["decision_ts"]) != int(times["decision_ts"])
            or int(record["execution_ts"]) != int(times["execution_ts"])
        ):
            raise RuntimeError("stored quote timestamp is not contractual T-24/+60")
        signal = record.get("signal_candle")
        execution = record.get("execution_candle")
        if record.get("quote_status") == "ok" and (
            int(signal["end_period_ts"]) != int(record["decision_ts"])
            or int(execution["end_period_ts"]) != int(record["execution_ts"])
        ):
            raise RuntimeError("exact candle timestamp mismatch")

    grouped: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for record in quote_v2.market_records(canonical):
        grouped.setdefault(
            (str(record["station"]), str(record["event_date"])), []
        ).append(record)
    for key, records in grouped.items():
        valid, errors, _ = quote_v2.validate_settled_event(records)
        if not valid:
            raise RuntimeError(f"event validation failed for {key}: {errors}")
        if len(
            {
                (record["decision_ts"], record["execution_ts"])
                for record in records
            }
        ) != 1:
            raise RuntimeError(f"mixed bracket timestamps for {key}")
    return canonical, rebuilt_quotes, rebuilt_coverage


def normalized_source_row_hash(row: dict[str, Any]) -> str:
    normalized = {
        column: "" if row.get(column) is None else str(row.get(column))
        for column in noaa_v2.OUTPUT_COLUMNS
        if column != "source_record_sha256"
    }
    return common.object_sha256(normalized)


def verify_noaa_lineage(
    policy: dict[str, Any],
    stations: list[dict[str, Any]],
    noaa_dir: Path,
    manifest_path: Path,
) -> pd.DataFrame:
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if not manifest.get("dataset_complete"):
        raise RuntimeError("NOAA collector did not certify completeness")
    if manifest.get("policy_normalized_sha256") != common.normalized_file_sha256(
        DEFAULT_POLICY
    ):
        raise RuntimeError("NOAA manifest policy hash mismatch")
    if manifest.get("policy_canonical_sha256") != common.object_sha256(policy):
        raise RuntimeError("NOAA manifest canonical policy hash mismatch")
    expected_collector = policy["implementation_hashes_normalized_sha256"][
        "scripts/research/collect_noaa_native_geographic_v2.py"
    ]
    if manifest.get("collector_normalized_sha256") != expected_collector:
        raise RuntimeError("NOAA collector hash mismatch")
    listed = manifest.get("file_hashes_sha256")
    if not isinstance(listed, dict) or not listed:
        raise RuntimeError("NOAA manifest lacks file hashes")
    for name, expected in listed.items():
        path = noaa_dir / name
        observed = common.file_sha256(path) if path.exists() else "missing"
        if observed != expected:
            raise RuntimeError(
                f"NOAA file hash mismatch {name}: "
                f"expected={expected}, observed={observed}"
            )

    frames: list[pd.DataFrame] = []
    for station in stations:
        path = noaa_dir / f"snapshots_{station['station'].lower()}.csv"
        if not path.exists():
            raise RuntimeError(f"missing NOAA snapshots for {station['station']}")
        frame = pd.read_csv(path, dtype=str, keep_default_na=False)
        if list(frame.columns) != noaa_v2.OUTPUT_COLUMNS:
            raise RuntimeError(f"unexpected NOAA schema in {path}")
        frames.append(frame)
    rows = pd.concat(frames, ignore_index=True)
    if (
        rows["policy_canonical_sha256"].ne(common.object_sha256(policy)).any()
        or rows["collector_normalized_sha256"].ne(expected_collector).any()
    ):
        raise RuntimeError("NOAA row policy or collector lineage mismatch")
    duplicate_key = [
        "station",
        "event_date",
        "model_key",
        "run_time_utc",
        "forecast_valid_time_utc",
    ]
    if rows.duplicated(duplicate_key, keep=False).any():
        raise RuntimeError("duplicate NOAA source rows")
    bad_hash = rows.apply(
        lambda row: normalized_source_row_hash(row.to_dict())
        != row["source_record_sha256"],
        axis=1,
    )
    if bad_hash.any():
        raise RuntimeError(f"{int(bad_hash.sum())} NOAA row hashes are invalid")
    for column in (
        "run_time_utc",
        "forecast_valid_time_utc",
        "noaa_grib_last_modified_utc",
        "noaa_idx_last_modified_utc",
        "source_availability_time_utc",
        "noaa_initial_access_time_utc",
        "noaa_recheck_access_time_utc",
        "noaa_grib_range_last_modified_utc",
        "noaa_idx_get_last_modified_utc",
        "noaa_grib_recheck_last_modified_utc",
        "noaa_idx_recheck_last_modified_utc",
    ):
        rows[column] = pd.to_datetime(rows[column], utc=True, errors="coerce")
        if rows[column].isna().any():
            raise RuntimeError(f"invalid NOAA timestamps in {column}")
    rows["temperature_2m_f"] = pd.to_numeric(
        rows["temperature_2m_f"], errors="coerce"
    )
    if rows["temperature_2m_f"].isna().any():
        raise RuntimeError("invalid NOAA temperatures")
    if (
        rows["source_availability_time_utc"]
        != rows[
            ["noaa_grib_last_modified_utc", "noaa_idx_last_modified_utc"]
        ].max(axis=1)
    ).any():
        raise RuntimeError("NOAA source availability is not max(GRIB, index)")
    if (
        ~rows["run_time_utc"].dt.hour.isin([0, 6, 12, 18])
    ).any() or (~rows["model_key"].isin(noaa_v2.MODELS)).any():
        raise RuntimeError("NOAA rows contain a prohibited model cycle")
    if (
        rows["http_status_grib_head_initial"].ne("200")
        | rows["http_status_idx_head_initial"].ne("200")
        | rows["http_status_grib_range_get"].ne("206")
        | rows["http_status_idx_get"].ne("200")
        | rows["http_status_grib_head_recheck"].ne("200")
        | rows["http_status_idx_head_recheck"].ne("200")
        | rows["http_status_grib"].ne("206")
        | rows["http_status_idx"].ne("200")
        | rows["status"].ne("ok")
    ).any():
        raise RuntimeError("NOAA rows contain an uncertified HTTP source")
    if (
        ~rows["noaa_grib_range_payload_sha256"].str.fullmatch(
            r"[0-9a-f]{64}"
        )
        | ~rows["noaa_idx_full_payload_sha256"].str.fullmatch(
            r"[0-9a-f]{64}"
        )
        | ~rows["noaa_grib_sha256"].str.fullmatch(r"[0-9a-f]{64}")
        | ~rows["noaa_idx_sha256"].str.fullmatch(r"[0-9a-f]{64}")
        | rows["noaa_grib_etag"].eq("")
        | rows["noaa_idx_etag"].eq("")
        | ~rows["noaa_byte_range"].str.fullmatch(r"\d+-\d+")
    ).any():
        raise RuntimeError("NOAA source identity fields are incomplete")
    if (
        rows["noaa_grib_etag"].ne(rows["noaa_grib_range_etag"])
        | rows["noaa_grib_etag"].ne(rows["noaa_grib_recheck_etag"])
        | rows["noaa_idx_etag"].ne(rows["noaa_idx_get_etag"])
        | rows["noaa_idx_etag"].ne(rows["noaa_idx_recheck_etag"])
        | rows["noaa_grib_last_modified_utc"].ne(
            rows["noaa_grib_range_last_modified_utc"]
        )
        | rows["noaa_grib_last_modified_utc"].ne(
            rows["noaa_grib_recheck_last_modified_utc"]
        )
        | rows["noaa_idx_last_modified_utc"].ne(
            rows["noaa_idx_get_last_modified_utc"]
        )
        | rows["noaa_idx_last_modified_utc"].ne(
            rows["noaa_idx_recheck_last_modified_utc"]
        )
        | rows["noaa_grib_sha256"].ne(
            rows["noaa_grib_range_payload_sha256"]
        )
        | rows["noaa_idx_sha256"].ne(
            rows["noaa_idx_full_payload_sha256"]
        )
        | rows["noaa_recheck_access_time_utc"].lt(
            rows["noaa_initial_access_time_utc"]
        )
    ).any():
        raise RuntimeError("NOAA source identity changed during collection")
    byte_parts = rows["noaa_byte_range"].str.extract(
        r"^(?P<start>\d+)-(?P<end>\d+)$"
    ).astype(int)
    content_parts = rows["noaa_grib_content_range"].str.extract(
        r"^bytes (?P<start>\d+)-(?P<end>\d+)/(?P<total>\d+)$"
    )
    if content_parts.isna().any(axis=None):
        raise RuntimeError("invalid NOAA Content-Range")
    content_parts = content_parts.astype(int)
    range_lengths = pd.to_numeric(
        rows["noaa_grib_range_content_length"], errors="coerce"
    )
    object_lengths = pd.to_numeric(
        rows["noaa_grib_object_length"], errors="coerce"
    )
    idx_lengths = pd.to_numeric(
        rows["noaa_idx_object_length"], errors="coerce"
    )
    if (
        byte_parts[["start", "end"]].ne(
            content_parts[["start", "end"]]
        ).any(axis=None)
        or range_lengths.isna().any()
        or object_lengths.isna().any()
        or idx_lengths.isna().any()
        or (
            range_lengths
            != byte_parts["end"] - byte_parts["start"] + 1
        ).any()
        or object_lengths.ne(content_parts["total"]).any()
        or idx_lengths.le(0).any()
        or object_lengths.le(byte_parts["end"]).any()
    ):
        raise RuntimeError("NOAA byte-range certificate is inconsistent")

    station_map = {item["station"]: item for item in stations}
    for row in rows.itertuples(index=False):
        run = pd.Timestamp(row.run_time_utc).to_pydatetime()
        valid = pd.Timestamp(row.forecast_valid_time_utc).to_pydatetime()
        try:
            lead = int(row.forecast_horizon_hour)
        except ValueError as exc:
            raise RuntimeError("invalid NOAA forecast lead") from exc
        if run + pd.Timedelta(hours=lead) != valid:
            raise RuntimeError("NOAA run, lead, and valid time disagree")
        spec = noaa_v2.native.MODEL_SPECS[row.model_key]
        expected_url = f"{spec['base']}/{spec['key'](run, lead)}"
        if (
            row.noaa_grib_url != expected_url
            or row.noaa_idx_url != f"{expected_url}.idx"
        ):
            raise RuntimeError("NOAA source URL does not match model/run/lead")
        configured = station_map[row.station]
        if (
            row.timezone != configured["timezone"]
            or not np.isclose(float(row.latitude), float(configured["lat"]))
            or not np.isclose(float(row.longitude), float(configured["lon"]))
            or abs(float(row.grid_latitude) - float(configured["lat"])) > 2
            or abs(float(row.grid_longitude) - float(configured["lon"])) > 2
        ):
            raise RuntimeError("NOAA station or decoded grid identity mismatch")

    expected_keys: set[tuple[str, str, str, str]] = set()
    for station in stations:
        for event_day in noaa_v2.pd_date_range(
            str(policy["data_start"]), str(policy["holdout_end"])
        ):
            for model in noaa_v2.MODELS:
                for job in noaa_v2.candidate_cycles(
                    event_day, station, model, policy
                ):
                    expected_keys.add(
                        (
                            job.station,
                            job.event_date,
                            job.model_key,
                            noaa_v2.iso(job.run_time),
                        )
                    )
    observed_keys: set[tuple[str, str, str, str]] = set()
    for key, group in rows.groupby(
        ["station", "event_date", "model_key", "run_time_utc"], sort=False
    ):
        station, event_day, model, run_time = key
        expected_valid = {
            noaa_v2.iso(value)
            for value in noaa_v2.expected_valid_times(
                str(event_day), str(station_map[str(station)]["timezone"])
            )
        }
        observed_valid = {
            noaa_v2.iso(value.to_pydatetime())
            for value in group["forecast_valid_time_utc"]
        }
        if observed_valid != expected_valid or len(group) != len(expected_valid):
            raise RuntimeError(f"incomplete NOAA trajectory for {key}")
        observed_keys.add(
            (
                str(station),
                str(event_day),
                str(model),
                noaa_v2.iso(pd.Timestamp(run_time).to_pydatetime()),
            )
        )
    if observed_keys != expected_keys:
        missing = list(sorted(expected_keys - observed_keys))[:5]
        extra = list(sorted(observed_keys - expected_keys))[:5]
        raise RuntimeError(
            f"NOAA candidate set mismatch: missing={missing}, extra={extra}"
        )
    return rows


def verify_noaa_source_recheck(
    policy: dict[str, Any],
    policy_path: Path,
    noaa_dir: Path,
    noaa_manifest_path: Path,
    recheck_manifest_path: Path,
    *,
    max_age_minutes: int = 60,
) -> str:
    """Require a fresh remote-identity recheck for the exact local NOAA inputs."""

    manifest = json.loads(recheck_manifest_path.read_text(encoding="utf-8"))
    failures: list[str] = []
    if manifest.get("schema_version") != 1:
        failures.append("unexpected recheck schema")
    if manifest.get("tool") != "recheck_geographic_v2_noaa_sources":
        failures.append("unexpected recheck tool")
    if manifest.get("complete") is not True:
        failures.append("recheck is not complete")
    if manifest.get("errors") != []:
        failures.append("recheck contains errors")
    if manifest.get("conflicts") != []:
        failures.append("recheck contains source identity conflicts")

    raw_policy_sha = common.file_sha256(policy_path)
    normalized_policy_sha = common.normalized_file_sha256(policy_path)
    canonical_policy_sha = common.object_sha256(policy)
    policy_record = manifest.get("policy")
    if not isinstance(policy_record, dict):
        failures.append("missing recheck policy record")
    else:
        expected_policy = {
            "raw_sha256": raw_policy_sha,
            "expected_raw_sha256": raw_policy_sha,
            "normalized_sha256": normalized_policy_sha,
            "canonical_sha256": canonical_policy_sha,
        }
        for field, expected in expected_policy.items():
            if policy_record.get(field) != expected:
                failures.append(f"recheck policy {field} mismatch")

    collector_record = manifest.get("collector_manifest")
    noaa_manifest_sha = common.file_sha256(noaa_manifest_path)
    if (
        not isinstance(collector_record, dict)
        or collector_record.get("sha256") != noaa_manifest_sha
    ):
        failures.append("recheck collector manifest hash mismatch")

    collector_manifest = json.loads(
        noaa_manifest_path.read_text(encoding="utf-8")
    )
    declared = collector_manifest.get("file_hashes_sha256")
    rechecked_inputs = manifest.get("declared_input_files")
    if not isinstance(declared, dict) or not isinstance(rechecked_inputs, list):
        failures.append("invalid declared recheck input ledger")
    else:
        observed_ledger: dict[str, tuple[Any, Any]] = {}
        for item in rechecked_inputs:
            if not isinstance(item, dict):
                failures.append("malformed recheck input item")
                continue
            name = item.get("name")
            if not isinstance(name, str) or Path(name).name != name:
                failures.append("unsafe recheck input filename")
                continue
            if name in observed_ledger:
                failures.append(f"duplicate recheck input {name}")
                continue
            observed_ledger[name] = (
                item.get("claimed_sha256"),
                item.get("sha256"),
            )
        if set(observed_ledger) != set(declared):
            failures.append("recheck input file set mismatch")
        for name, expected_sha in declared.items():
            path = noaa_dir / name
            actual_sha = common.file_sha256(path) if path.is_file() else None
            if observed_ledger.get(name) != (expected_sha, expected_sha):
                failures.append(f"recheck ledger hash mismatch for {name}")
            if actual_sha != expected_sha:
                failures.append(f"post-recheck local mutation for {name}")

    unique_count = manifest.get("unique_source_url_count")
    checked_count = manifest.get("checked_source_count")
    sources = manifest.get("sources")
    if (
        not isinstance(unique_count, int)
        or unique_count <= 0
        or checked_count != unique_count
        or not isinstance(sources, list)
        or len(sources) != unique_count
        or any(
            not isinstance(source, dict) or source.get("status") != "match"
            for source in sources
        )
    ):
        failures.append("not every unique NOAA source identity was rechecked")

    try:
        completed = datetime.fromisoformat(
            str(manifest["completed_at_utc"]).replace("Z", "+00:00")
        ).astimezone(timezone.utc)
        age_seconds = (datetime.now(timezone.utc) - completed).total_seconds()
        if age_seconds < -60 or age_seconds > max_age_minutes * 60:
            failures.append("NOAA source recheck is stale or future-dated")
    except (KeyError, TypeError, ValueError):
        failures.append("invalid NOAA source recheck completion time")

    if failures:
        raise RuntimeError(
            "NOAA source recheck verification failed: " + "; ".join(failures)
        )
    return common.file_sha256(recheck_manifest_path)


def verify_acis_lineage(
    policy: dict[str, Any],
    stations: list[dict[str, Any]],
    manifest_path: Path,
) -> dict[str, Path]:
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if manifest.get("dataset") != "acis_geographic_v2_daily_max":
        raise RuntimeError("wrong ACIS dataset manifest")
    if manifest.get("complete") is not True:
        raise RuntimeError("ACIS collector did not certify completeness")
    if manifest.get("source_url") != "https://data.rcc-acis.org/StnData":
        raise RuntimeError("ACIS source URL mismatch")
    if manifest.get("policy_normalized_sha256") != common.normalized_file_sha256(
        DEFAULT_POLICY
    ):
        raise RuntimeError("ACIS policy lineage mismatch")
    expected_collector = policy["implementation_hashes_normalized_sha256"][
        "scripts/research/collect_acis_geographic_v2.py"
    ]
    if manifest.get("collector_normalized_sha256") != expected_collector:
        raise RuntimeError("ACIS collector hash mismatch")
    if (
        manifest.get("date_start") != policy["data_start"]
        or manifest.get("date_end") != policy["holdout_end"]
        or int(manifest.get("expected_dates_per_station", 0)) != 303
        or int(manifest.get("expected_station_count", 0)) != 20
        or int(manifest.get("valid_station_count", 0)) != 20
        or int(manifest.get("expected_station_days", 0)) != 6060
        or int(manifest.get("valid_station_days", 0)) != 6060
        or int(manifest.get("duplicate_count", -1)) != 0
        or int(manifest.get("missing_count", -1)) != 0
        or int(manifest.get("nonnumeric_count", -1)) != 0
        or manifest.get("unresolved_stations") != []
    ):
        raise RuntimeError("ACIS manifest coverage gate failed")
    output_dir = manifest_path.resolve().parent
    evidence = manifest.get("evidence")
    if not isinstance(evidence, dict):
        raise RuntimeError("ACIS manifest lacks evidence ledger")
    evidence_path = output_dir / str(evidence.get("path", ""))
    if (
        not evidence_path.is_file()
        or common.file_sha256(evidence_path) != evidence.get("sha256")
    ):
        raise RuntimeError("ACIS evidence ledger hash mismatch")
    files = manifest.get("csv_files")
    if not isinstance(files, dict):
        raise RuntimeError("ACIS manifest lacks files")
    expected_stations = {station["station"] for station in stations}
    if set(files) != expected_stations:
        raise RuntimeError("ACIS manifest station set mismatch")
    result: dict[str, Path] = {}
    for station, item in files.items():
        path = output_dir / str(item["path"])
        observed = common.file_sha256(path) if path.is_file() else "missing"
        if observed != item.get("sha256") or int(item.get("row_count", 0)) != 303:
            raise RuntimeError(f"ACIS hash mismatch for {station}")
        frame = pd.read_csv(path, dtype=str, keep_default_na=False)
        expected_dates = pd.date_range(
            policy["data_start"], policy["holdout_end"], freq="D"
        ).strftime("%Y-%m-%d").tolist()
        if (
            list(frame.columns) != ["station", "date", "maxt"]
            or len(frame) != 303
            or frame["station"].ne(station).any()
            or frame["date"].tolist() != expected_dates
            or pd.to_numeric(frame["maxt"], errors="coerce").isna().any()
        ):
            raise RuntimeError(f"ACIS row coverage mismatch for {station}")
        result[station] = path
    return result


def first_day_two_months_later(values: pd.Series) -> pd.Series:
    return (
        pd.to_datetime(values)
        .dt.to_period("M")
        .add(2)
        .dt.start_time
        .dt.tz_localize("UTC")
    )


def load_actuals(
    policy: dict[str, Any],
    stations: list[dict[str, Any]],
    acis_paths: dict[str, Path],
    canonical_quotes: list[dict[str, Any]],
) -> tuple[pd.DataFrame, pd.DataFrame]:
    frames: list[pd.DataFrame] = []
    for station in stations:
        frame = pd.read_csv(
            acis_paths[station["station"]],
            usecols=["station", "date", "maxt"],
        )
        frame["date"] = frame["date"].astype(str)
        frames.append(
            frame[
                frame["station"].eq(station["station"])
                & frame["date"].between(
                    policy["data_start"], policy["holdout_end"]
                )
            ]
        )
    actuals = pd.concat(frames, ignore_index=True)
    actuals["acis_actual_temp"] = pd.to_numeric(
        actuals["maxt"], errors="coerce"
    )
    actuals = actuals.dropna(subset=["acis_actual_temp"])
    if actuals.duplicated(["station", "date"], keep=False).any():
        raise RuntimeError("duplicate ACIS station-date labels")

    records = quote_v2.market_records(canonical_quotes)
    settlements = pd.DataFrame(
        [
            {
                "station": row["station"],
                "date": row["event_date"],
                "kalshi_actual_temp": quote_v2.numeric(
                    row["expiration_value"]
                ),
                "settlement_ts": row["settlement_ts"],
            }
            for row in records
        ]
    )
    settlements["settlement_ts"] = pd.to_datetime(
        settlements["settlement_ts"], utc=True, errors="coerce"
    )
    conflicts = (
        settlements.groupby(["station", "date"], dropna=False)
        .agg(
            values=("kalshi_actual_temp", "nunique"),
            settlement_times=("settlement_ts", "nunique"),
        )
        .reset_index()
    )
    if (conflicts[["values", "settlement_times"]] != 1).any(axis=None):
        raise RuntimeError("conflicting Kalshi settlement labels or timestamps")
    settlements = settlements.groupby(
        ["station", "date"], as_index=False
    ).agg(
        kalshi_actual_temp=("kalshi_actual_temp", "first"),
        settlement_ts=("settlement_ts", "first"),
    )
    merged = actuals.merge(
        settlements, on=["station", "date"], how="left", validate="one_to_one"
    )
    mismatches = merged[
        merged["kalshi_actual_temp"].notna()
        & ~np.isclose(
            merged["acis_actual_temp"],
            merged["kalshi_actual_temp"],
            rtol=0,
            atol=1e-9,
        )
    ][
        ["station", "date", "acis_actual_temp", "kalshi_actual_temp"]
    ].copy()
    merged["actual_temp"] = merged["kalshi_actual_temp"].fillna(
        merged["acis_actual_temp"]
    )
    merged["outcome_available_time"] = merged["settlement_ts"]
    missing = merged["outcome_available_time"].isna()
    merged.loc[missing, "outcome_available_time"] = (
        first_day_two_months_later(merged.loc[missing, "date"]).to_numpy()
    )
    return (
        merged[
            [
                "station",
                "date",
                "actual_temp",
                "outcome_available_time",
            ]
        ],
        mismatches,
    )


def build_panel(
    policy: dict[str, Any],
    stations: list[dict[str, Any]],
    actuals: pd.DataFrame,
) -> pd.DataFrame:
    station_map = {station["station"]: station for station in stations}
    records: list[dict[str, Any]] = []
    for row in actuals.itertuples(index=False):
        station = station_map[row.station]
        times = quote_v2.contractual_times(
            row.date,
            station["timezone"],
            str(policy["contractual_last_trading_time_local"]),
            int(policy["signal_offset_seconds"]),
            int(policy["execution_offset_seconds"]),
        )
        records.append(
            {
                "station": row.station,
                "event_date": row.date,
                "decision_time": pd.Timestamp(times["decision_time_utc"]),
                "outcome_available_time": pd.Timestamp(
                    row.outcome_available_time
                ),
                "actual_temp": float(row.actual_temp),
            }
        )
    return pd.DataFrame(records)


def aggregate_runs_v2(
    noaa: pd.DataFrame, stations: list[dict[str, Any]]
) -> pd.DataFrame:
    station_map = {station["station"]: station for station in stations}
    records: list[dict[str, Any]] = []
    for key, group in noaa.groupby(
        ["station", "event_date", "model_key", "run_time_utc"], sort=False
    ):
        station, event_day, model, run_time = key
        expected = {
            noaa_v2.iso(value)
            for value in noaa_v2.expected_valid_times(
                str(event_day), station_map[str(station)]["timezone"]
            )
        }
        observed = {
            noaa_v2.iso(value.to_pydatetime())
            for value in group["forecast_valid_time_utc"]
        }
        if expected != observed or len(group) != len(expected):
            continue
        ordered = group.sort_values("forecast_valid_time_utc").copy()
        local = ordered["forecast_valid_time_utc"].dt.tz_convert(
            ZoneInfo(station_map[str(station)]["timezone"])
        )
        ordered["local_hour"] = local.dt.hour
        temperatures = ordered["temperature_2m_f"].to_numpy(float)
        record: dict[str, Any] = {
            "station": station,
            "event_date": event_day,
            "model_key": model,
            "run_time_utc": pd.Timestamp(run_time),
            "availability_time": ordered[
                "source_availability_time_utc"
            ].max(),
            "valid_hour_count": len(expected),
            "traj_max": float(np.max(temperatures)),
            "traj_min": float(np.min(temperatures)),
            "traj_mean": float(np.mean(temperatures)),
            "traj_std": float(np.std(temperatures, ddof=1)),
            "traj_range": float(np.ptp(temperatures)),
            "max_hour_local": int(
                ordered.iloc[int(np.argmax(temperatures))]["local_hour"]
            ),
            "min_hour_local": int(
                ordered.iloc[int(np.argmin(temperatures))]["local_hour"]
            ),
        }
        by_hour = ordered.groupby("local_hour")["temperature_2m_f"].mean()
        for hour in rich.TRAJECTORY_HOURS:
            record[f"temp_h{hour:02d}"] = float(
                by_hour.get(hour, np.nan)
            )
        record["heating_06_12"] = record["temp_h12"] - record["temp_h06"]
        record["heating_09_15"] = record["temp_h15"] - record["temp_h09"]
        record["cooling_15_21"] = record["temp_h21"] - record["temp_h15"]
        records.append(record)
    return pd.DataFrame(records)


def selected_trajectory_features_v2(
    panel: pd.DataFrame,
    noaa: pd.DataFrame,
    policy: dict[str, Any],
    stations: list[dict[str, Any]],
) -> pd.DataFrame:
    runs = aggregate_runs_v2(noaa, stations)
    records: list[dict[str, Any]] = []
    feature_columns = [
        "traj_max",
        "traj_min",
        "traj_mean",
        "traj_std",
        "traj_range",
        "max_hour_local",
        "min_hour_local",
        *[f"temp_h{hour:02d}" for hour in rich.TRAJECTORY_HOURS],
        "heating_06_12",
        "heating_09_15",
        "cooling_15_21",
    ]
    for event in panel.itertuples(index=False):
        decision = pd.Timestamp(event.decision_time)
        cutoff = decision - pd.Timedelta(
            minutes=int(policy["noaa_safety_margin_minutes"])
        )
        record: dict[str, Any] = {
            "station": event.station,
            "event_date": event.event_date,
            "decision_time": decision,
            "outcome_available_time": pd.Timestamp(
                event.outcome_available_time
            ),
            "actual_temp": float(event.actual_temp),
        }
        complete = True
        for model in noaa_v2.MODELS:
            matches = runs[
                runs["station"].eq(event.station)
                & runs["event_date"].eq(event.event_date)
                & runs["model_key"].eq(model)
                & runs["availability_time"].le(cutoff)
            ].sort_values(["run_time_utc", "availability_time"])
            if matches.empty:
                complete = False
                break
            current = matches.iloc[-1]
            previous_rows = matches[
                matches["run_time_utc"].lt(current["run_time_utc"])
            ]
            previous = (
                previous_rows.iloc[-1] if not previous_rows.empty else None
            )
            for column in feature_columns:
                record[f"{model}_{column}"] = float(current[column])
            record[f"{model}_run_age_hours"] = (
                decision - current["run_time_utc"]
            ).total_seconds() / 3600
            record[f"{model}_availability_age_hours"] = (
                decision - current["availability_time"]
            ).total_seconds() / 3600
            record[f"{model}_selected_run_time"] = current["run_time_utc"]
            record[f"{model}_valid_hour_count"] = float(
                current["valid_hour_count"]
            )
            record[f"{model}_revision_max"] = (
                float(current["traj_max"] - previous["traj_max"])
                if previous is not None
                else 0.0
            )
            record[f"{model}_revision_mean"] = (
                float(current["traj_mean"] - previous["traj_mean"])
                if previous is not None
                else 0.0
            )
            record[f"{model}_has_previous_run"] = float(previous is not None)
        if not complete:
            continue
        for column in [
            "traj_max",
            "traj_min",
            "traj_mean",
            "traj_range",
            "max_hour_local",
            "temp_h06",
            "temp_h12",
            "temp_h18",
            "heating_06_12",
            "cooling_15_21",
        ]:
            hrrr = record[f"hrrr_conus_{column}"]
            gfs = record[f"gfs_025_{column}"]
            record[f"ensemble_{column}_mean"] = (hrrr + gfs) / 2
            record[f"ensemble_{column}_diff"] = hrrr - gfs
        event_date = pd.Timestamp(event.event_date)
        record["month"] = str(event_date.month)
        record["doy_sin"] = float(
            np.sin(2 * np.pi * event_date.dayofyear / 365.25)
        )
        record["doy_cos"] = float(
            np.cos(2 * np.pi * event_date.dayofyear / 365.25)
        )
        records.append(record)
    return pd.DataFrame(records).sort_values(
        ["event_date", "station"]
    ).reset_index(drop=True)


def weather_predictions(
    trajectory: pd.DataFrame, policy: dict[str, Any]
) -> pd.DataFrame:
    excluded = {
        "station",
        "event_date",
        "decision_time",
        "outcome_available_time",
        "actual_temp",
        "month",
    }
    numeric = [
        column
        for column in trajectory
        if column not in excluded
        and pd.api.types.is_numeric_dtype(trajectory[column])
    ]
    categorical = ["station", "month"]
    model = rich.weather_model_specs(numeric, categorical)[
        policy["weather_model"]
    ]
    outputs: list[pd.DataFrame] = []
    for month in pd.period_range(
        policy["weather_first_prediction_month"],
        policy["holdout_end"][:7],
        freq="M",
    ).astype(str):
        test = trajectory[trajectory["event_date"].str[:7].eq(month)].copy()
        if test.empty:
            continue
        fold_decision = test["decision_time"].min()
        train = trajectory[
            trajectory["event_date"].lt(f"{month}-01")
            & trajectory["outcome_available_time"].le(fold_decision)
        ].copy()
        if len(train) < int(policy["minimum_weather_train_events"]):
            continue
        model.fit(train[numeric + categorical], train["actual_temp"])
        scored = test[
            [
                "station",
                "event_date",
                "decision_time",
                "outcome_available_time",
                "actual_temp",
                "hrrr_conus_traj_max",
                "gfs_025_traj_max",
            ]
        ].rename(
            columns={
                "hrrr_conus_traj_max": "hrrr_conus",
                "gfs_025_traj_max": "gfs_025",
            }
        )
        scored["weather_model"] = policy["weather_model"]
        scored["pred_f"] = model.predict(test[numeric + categorical])
        scored["residual_f"] = scored["pred_f"] - scored["actual_temp"]
        scored["train_events"] = len(train)
        outputs.append(scored)
    if not outputs:
        raise RuntimeError("no weather predictions generated")
    return pd.concat(outputs, ignore_index=True)


def coverage_eligible_candles(
    candles: pd.DataFrame,
    coverage: pd.DataFrame,
) -> pd.DataFrame:
    key = ["station", "event_date"]
    if coverage.duplicated(key, keep=False).any():
        raise RuntimeError("duplicate quote coverage station-date")
    eligible_mask = coverage["analysis_eligible"].map(
        lambda value: value is True or str(value).strip().lower() == "true"
    )
    eligible = coverage.loc[eligible_mask, key].copy()
    return candles.merge(
        eligible.assign(coverage_certified=True),
        on=key,
        how="inner",
        validate="many_to_one",
    )


def rounded_contract_cost(
    price: pd.Series | np.ndarray,
    fee_rate: float,
) -> tuple[np.ndarray, np.ndarray]:
    values = np.asarray(price, dtype=float)
    if (
        not np.isfinite(values).all()
        or np.any(values < 0)
        or np.any(values > 1)
        or not np.allclose(values * 100, np.round(values * 100), atol=1e-9)
    ):
        raise RuntimeError("execution prices must be finite whole cents")
    raw_fee = fee_rate * values * (1 - values)
    centicent_fee = np.ceil(raw_fee * 10_000 - 1e-12) / 10_000
    total_cost = np.ceil(
        (values + centicent_fee) * 100 - 1e-12
    ) / 100
    return total_cost, centicent_fee


def trades_for_v2(
    scored: pd.DataFrame,
    threshold: float,
    fee_rate: float,
) -> pd.DataFrame:
    candidates = scored.copy()
    signal_yes_cost, _ = rounded_contract_cost(
        candidates["yes_ask"], fee_rate
    )
    signal_no_price = 1 - candidates["yes_bid"].to_numpy(dtype=float)
    signal_no_cost, _ = rounded_contract_cost(signal_no_price, fee_rate)
    candidates["signal_yes_cost"] = signal_yes_cost
    candidates["signal_no_cost"] = signal_no_cost
    candidates["yes_ev"] = (
        candidates["probability"] - candidates["signal_yes_cost"]
    )
    candidates["no_ev"] = (
        1 - candidates["probability"] - candidates["signal_no_cost"]
    )
    candidates["side"] = np.where(
        candidates["yes_ev"] >= candidates["no_ev"], "yes", "no"
    )
    candidates["expected_ev"] = candidates[["yes_ev", "no_ev"]].max(axis=1)
    candidates["execution_price"] = np.where(
        candidates["side"].eq("yes"),
        candidates["execution_yes_ask"],
        1 - candidates["execution_yes_bid"],
    )
    execution_cost, execution_fee = rounded_contract_cost(
        candidates["execution_price"], fee_rate
    )
    candidates["execution_trade_fee"] = execution_fee
    candidates["execution_cost"] = execution_cost
    candidates["payout"] = np.where(
        candidates["side"].eq("yes"),
        candidates["result_yes"],
        1 - candidates["result_yes"],
    )
    candidates["pnl"] = candidates["payout"] - candidates["execution_cost"]
    best = (
        candidates.sort_values(
            ["station", "event_date", "expected_ev", "bracket_ticker"],
            ascending=[True, True, False, True],
        )
        .drop_duplicates(["station", "event_date"], keep="first")
    )
    return best[best["expected_ev"] >= threshold].reset_index(drop=True)


def score_holdout(
    policy: dict[str, Any],
    predictions: pd.DataFrame,
    candles: pd.DataFrame,
    coverage: pd.DataFrame,
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    candles = coverage_eligible_candles(candles, coverage)
    feature_rows = rich.monthly_frozen_residual_features(
        candles,
        predictions,
        list(
            pd.period_range(
                policy["market_feature_start"][:7],
                policy["holdout_end"][:7],
                freq="M",
            ).astype(str)
        ),
    )
    feature_rows["month"] = feature_rows["event_date"].str[:7]
    core = set(policy["core_market_training_stations"])
    holdout = set(policy["holdout_stations"])
    outputs: list[pd.DataFrame] = []
    audits: list[dict[str, Any]] = []
    spec = ModelSpec(
        policy["market_model"], "ridge", float(policy["market_model_alpha"])
    )
    for month in pd.period_range(
        policy["holdout_start"][:7], policy["holdout_end"][:7], freq="M"
    ).astype(str):
        test = feature_rows[
            feature_rows["month"].eq(month)
            & feature_rows["station"].isin(holdout)
            & feature_rows["event_date"].between(
                policy["holdout_start"], policy["holdout_end"]
            )
        ].copy()
        if test.empty:
            continue
        fold_decision = test["decision_time"].min()
        train = feature_rows[
            feature_rows["station"].isin(core)
            & feature_rows["event_date"].lt(f"{month}-01")
            & feature_rows["outcome_available_time"].le(fold_decision)
        ].copy()
        train_events = train[
            ["station", "event_ticker"]
        ].drop_duplicates().shape[0]
        if train_events < int(policy["minimum_market_train_events"]):
            raise RuntimeError(
                f"{month} has only {train_events} market training events"
            )
        scored = test.copy()
        scored["model"] = policy["market_model"]
        scored["probability"] = predict_model(spec, train, test)
        scored["market_train_events"] = train_events
        outputs.append(scored)
        audits.append(
            {
                "month": month,
                "fold_decision": fold_decision,
                "train_events": train_events,
                "train_rows": len(train),
                "holdout_station_rows_in_train": int(
                    train["station"].isin(holdout).sum()
                ),
                "latest_training_outcome_available_time": (
                    train["outcome_available_time"].max()
                ),
            }
        )
    if not outputs:
        raise RuntimeError("no holdout events scored")
    scored = pd.concat(outputs, ignore_index=True)
    trades = trades_for_v2(
        scored,
        float(policy["minimum_expected_ev"]),
        float(policy["fee_rate"]),
    )
    return feature_rows, scored, pd.DataFrame(audits), trades


def missingness_report(
    coverage: pd.DataFrame, stations: set[str]
) -> pd.DataFrame:
    frame = coverage[coverage["station"].isin(stations)].copy()
    frame["analysis_eligible"] = frame["analysis_eligible"].astype(bool)
    for column in (
        "expiration_value",
        "event_volume",
        "event_open_interest",
        "min_execution_spread",
    ):
        frame[column] = pd.to_numeric(frame[column], errors="coerce")
    rows: list[dict[str, Any]] = []
    scopes = [("ALL", frame)] + [
        (station, frame[frame["station"].eq(station)])
        for station in sorted(stations)
    ]
    for scope, subset in scopes:
        for eligible, group in subset.groupby("analysis_eligible", dropna=False):
            rows.append(
                {
                    "report_type": "eligible_summary",
                    "scope": scope,
                    "stratum": str(bool(eligible)),
                    "station_dates": len(group),
                    "eligible_rate": float(group["analysis_eligible"].mean()),
                    "outcome_mean": float(group["expiration_value"].mean()),
                    "outcome_std": float(group["expiration_value"].std()),
                    "outcome_min": float(group["expiration_value"].min()),
                    "outcome_max": float(group["expiration_value"].max()),
                    "volume_mean": float(group["event_volume"].mean()),
                    "volume_median": float(group["event_volume"].median()),
                    "open_interest_mean": float(
                        group["event_open_interest"].mean()
                    ),
                    "spread_mean": float(
                        group["min_execution_spread"].mean()
                    ),
                }
            )
    for column, bins in (
        ("expiration_value", 3),
        ("event_volume", 4),
        ("event_open_interest", 4),
    ):
        ranked = frame[column].rank(method="first")
        try:
            strata = pd.qcut(ranked, q=bins, labels=False, duplicates="drop")
        except ValueError:
            continue
        for stratum, group in frame.assign(_stratum=strata).groupby(
            "_stratum", dropna=False
        ):
            rows.append(
                {
                    "report_type": f"{column}_quantile",
                    "scope": "ALL",
                    "stratum": str(stratum),
                    "station_dates": len(group),
                    "eligible_rate": float(group["analysis_eligible"].mean()),
                }
            )
    return pd.DataFrame(rows)


def moving_block_inference(
    trades: pd.DataFrame,
    draws: int,
    seed: int,
    start: str,
    end: str,
    block_length: int,
) -> tuple[float, list[float]]:
    """Centered one-sided p-value and non-centered block-bootstrap 95% CI."""

    dates = pd.date_range(start, end, freq="D").strftime("%Y-%m-%d")
    daily = (
        trades.groupby("event_date")["pnl"]
        .sum()
        .reindex(dates, fill_value=0.0)
        .to_numpy(float)
    )
    n = len(daily)
    if not n or draws < 1 or not 1 <= block_length <= n:
        raise ValueError("invalid moving-block inference configuration")
    observed = float(daily.sum())
    centered = daily - daily.mean()
    blocks = math.ceil(n / block_length)
    offsets = np.arange(block_length)
    rng = np.random.default_rng(seed)
    null_ge = 0
    bootstrap_totals = np.empty(draws, dtype=float)
    chunk_size = 10000
    cursor = 0
    while cursor < draws:
        size = min(chunk_size, draws - cursor)
        starts = rng.integers(0, n, size=(size, blocks))
        indices = (starts[:, :, None] + offsets) % n
        indices = indices.reshape(size, -1)[:, :n]
        null_totals = centered[indices].sum(axis=1)
        null_ge += int((null_totals >= observed).sum())
        bootstrap_totals[cursor : cursor + size] = daily[indices].sum(axis=1)
        cursor += size
    p_value = (null_ge + 1) / (draws + 1)
    interval = np.quantile(bootstrap_totals, [0.025, 0.975]).tolist()
    return float(p_value), [float(value) for value in interval]


def leakage_gates(
    policy: dict[str, Any],
    trajectory: pd.DataFrame,
    predictions: pd.DataFrame,
    candles: pd.DataFrame,
    scored: pd.DataFrame,
    training_audit: pd.DataFrame,
    coverage: pd.DataFrame,
    label_mismatches: pd.DataFrame,
) -> tuple[dict[str, int | float | bool], pd.Series]:
    holdout = set(policy["holdout_stations"])
    all_policy_stations = holdout | set(
        policy["core_market_training_stations"]
    )
    expected = pd.MultiIndex.from_product(
        [
            sorted(holdout),
            pd.date_range(
                policy["holdout_start"], policy["holdout_end"], freq="D"
            ).strftime("%Y-%m-%d"),
        ],
        names=["station", "event_date"],
    )
    policy_coverage = coverage[
        coverage["station"].isin(all_policy_stations)
    ].copy()
    policy_coverage["analysis_eligible"] = policy_coverage[
        "analysis_eligible"
    ].astype(bool)
    overall_coverage = float(policy_coverage["analysis_eligible"].mean())
    per_station = (
        policy_coverage.groupby("station")["analysis_eligible"]
        .mean()
        .reindex(sorted(all_policy_stations), fill_value=0.0)
    )
    predicted = pd.MultiIndex.from_frame(
        predictions[
            predictions["station"].isin(holdout)
            & predictions["event_date"].between(
                policy["holdout_start"], policy["holdout_end"]
            )
        ][["station", "event_date"]].drop_duplicates()
    )
    test_candles = candles[
        candles["station"].isin(holdout)
        & candles["event_date"].between(
            policy["holdout_start"], policy["holdout_end"]
        )
    ]
    timestamp_groups = test_candles.groupby(
        ["station", "event_date"], dropna=False
    ).agg(
        decision_count=("decision_time", "nunique"),
        execution_count=("execution_time", "nunique"),
    )
    station_timezones = {
        details["station"]: details["timezone"]
        for details in quote_v2.load_policy(DEFAULT_POLICY)[1]
    }
    expected_hours = {
        (station, event_day): len(
            noaa_v2.expected_valid_times(
                event_day,
                station_timezones[station],
            )
        )
        for station in holdout
        for event_day in pd.date_range(
            policy["holdout_start"], policy["holdout_end"], freq="D"
        ).strftime("%Y-%m-%d")
    }
    incomplete_selected = 0
    for row in trajectory[
        trajectory["station"].isin(holdout)
        & trajectory["event_date"].between(
            policy["holdout_start"], policy["holdout_end"]
        )
    ].itertuples(index=False):
        expected_count = expected_hours[(row.station, row.event_date)]
        incomplete_selected += sum(
            int(
                not np.isclose(
                    float(getattr(row, f"{model}_valid_hour_count")),
                    expected_count,
                )
            )
            for model in noaa_v2.MODELS
        )
    availability_violations = 0
    for model in noaa_v2.MODELS:
        age = pd.to_numeric(
            trajectory[f"{model}_availability_age_hours"], errors="coerce"
        )
        availability_violations += int(
            age.isna().sum()
            + age.lt(float(policy["noaa_safety_margin_minutes"]) / 60).sum()
        )
    gates: dict[str, int | float | bool] = {
        "label_mismatches": len(label_mismatches),
        "hard_coverage_failures": int(
            (~policy_coverage["hard_validation_pass"].astype(bool)).sum()
        ),
        "overall_quote_coverage": overall_coverage,
        "overall_quote_coverage_below_90pct": int(
            overall_coverage
            < float(policy["minimum_exact_quote_coverage_overall"])
        ),
        "stations_below_90pct_quote_coverage": int(
            (
                per_station
                < float(policy["minimum_exact_quote_coverage_per_station"])
            ).sum()
        ),
        "mixed_bracket_timestamp_events": int(
            (
                timestamp_groups["decision_count"].ne(1)
                | timestamp_groups["execution_count"].ne(1)
            ).sum()
        ),
        "signal_timestamp_mismatches": int(
            test_candles["signal_time"].ne(
                test_candles["decision_time"]
            ).sum()
        ),
        "execution_timestamp_mismatches": int(
            test_candles["execution_time"].ne(
                test_candles["decision_time"] + pd.Timedelta(seconds=60)
            ).sum()
        ),
        "missing_weather_predictions": len(expected.difference(predicted)),
        "unexpected_weather_predictions": len(predicted.difference(expected)),
        "incomplete_selected_trajectories": incomplete_selected,
        "noaa_availability_violations": availability_violations,
        "holdout_rows_in_market_training": int(
            training_audit["holdout_station_rows_in_train"].sum()
        ),
        "scored_non_holdout_rows": int(
            (~scored["station"].isin(holdout)).sum()
        ),
        "scored_ineligible_quote_rows": int(
            len(
                pd.MultiIndex.from_frame(
                    scored[["station", "event_date"]].drop_duplicates()
                ).difference(
                    pd.MultiIndex.from_frame(
                        policy_coverage.loc[
                            policy_coverage["analysis_eligible"],
                            ["station", "event_date"],
                        ]
                    )
                )
            )
        ),
    }
    pass_keys = [
        key
        for key in gates
        if key != "overall_quote_coverage"
    ]
    gates["all_passed"] = all(gates[key] == 0 for key in pass_keys)
    return gates, per_station


def robustness(policy: dict[str, Any], trades: pd.DataFrame) -> dict[str, Any]:
    stations = list(policy["holdout_stations"])
    by_station = (
        trades.groupby("station")["pnl"].sum().reindex(stations, fill_value=0)
    )
    total = float(by_station.sum())
    leave_one_out = {
        station: float(total - pnl) for station, pnl in by_station.items()
    }
    max_share = (
        float(by_station.clip(lower=0).max() / total)
        if total > 0
        else float("inf")
    )
    passed = bool(
        by_station.gt(0).sum()
        >= int(policy["minimum_positive_holdout_stations"])
        and all(value > 0 for value in leave_one_out.values())
        and max_share <= float(policy["maximum_station_pnl_share"])
    )
    return {
        "station_pnl": by_station.to_dict(),
        "positive_stations": int(by_station.gt(0).sum()),
        "leave_one_station_out_pnl": leave_one_out,
        "all_leave_one_station_out_positive": all(
            value > 0 for value in leave_one_out.values()
        ),
        "maximum_positive_station_share": max_share,
        "passed": passed,
    }


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--policy", type=Path, default=DEFAULT_POLICY)
    parser.add_argument("--expected-policy-sha256", required=True)
    parser.add_argument("--quote-raw", type=Path, required=True)
    parser.add_argument("--quote-canonical", type=Path, required=True)
    parser.add_argument("--quotes", type=Path, required=True)
    parser.add_argument("--quote-coverage", type=Path, required=True)
    parser.add_argument("--quote-manifest", type=Path, required=True)
    parser.add_argument("--noaa-dir", type=Path, required=True)
    parser.add_argument("--noaa-manifest", type=Path, required=True)
    parser.add_argument("--noaa-source-recheck-manifest", type=Path, required=True)
    parser.add_argument("--acis-manifest", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    policy = json.loads(args.policy.read_text(encoding="utf-8"))
    stations = verify_policy(
        policy,
        args.policy,
        expected_policy_sha256=args.expected_policy_sha256,
    )
    canonical, _rebuilt_quotes, coverage = verify_quote_lineage(
        policy,
        stations,
        args.quote_raw,
        args.quote_canonical,
        args.quotes,
        args.quote_coverage,
        args.quote_manifest,
    )
    noaa = verify_noaa_lineage(
        policy, stations, args.noaa_dir, args.noaa_manifest
    )
    noaa_recheck_sha256 = verify_noaa_source_recheck(
        policy,
        args.policy,
        args.noaa_dir,
        args.noaa_manifest,
        args.noaa_source_recheck_manifest,
        max_age_minutes=int(policy["max_noaa_source_recheck_age_minutes"]),
    )
    acis_paths = verify_acis_lineage(
        policy, stations, args.acis_manifest
    )
    actuals, label_mismatches = load_actuals(
        policy, stations, acis_paths, canonical
    )
    panel = build_panel(policy, stations, actuals)
    trajectory = selected_trajectory_features_v2(
        panel, noaa, policy, stations
    )
    predictions = weather_predictions(trajectory, policy)

    rich.TIMEZONES = {
        station["station"]: station["timezone"] for station in stations
    }
    candles = load_valid_candles(
        args.quotes, policy["market_feature_start"], policy["holdout_end"]
    )
    feature_rows, scored, training_audit, trades = score_holdout(
        policy, predictions, candles, coverage
    )
    gates, station_coverage = leakage_gates(
        policy,
        trajectory,
        predictions,
        candles,
        scored,
        training_audit,
        coverage,
        label_mismatches,
    )
    missingness = missingness_report(
        coverage,
        set(policy["holdout_stations"])
        | set(policy["core_market_training_stations"]),
    )
    sign_p, _ = sign_flip_p(
        trades,
        int(policy["inference_draws"]),
        int(policy["sign_flip_seed"]),
        policy["holdout_start"],
        policy["holdout_end"],
    )
    block_p, block_interval = moving_block_inference(
        trades,
        int(policy["inference_draws"]),
        int(policy["block_bootstrap_seed"]),
        policy["holdout_start"],
        policy["holdout_end"],
        int(policy["block_length_days"]),
    )
    robust = robustness(policy, trades)
    pnl = float(trades["pnl"].sum())
    verified = bool(
        pnl > 0
        and sign_p < float(policy["alpha"])
        and block_p < float(policy["alpha"])
        and block_interval[0] > 0
        and gates["all_passed"]
        and robust["passed"]
    )
    result = {
        "policy": policy["name"],
        "holdout_class": policy["holdout_class"],
        "confirmation_scope": policy["confirmation_scope"],
        "holdout_start": policy["holdout_start"],
        "holdout_end": policy["holdout_end"],
        "trades": len(trades),
        "event_dates_traded": int(trades["event_date"].nunique()),
        "total_net_pnl": pnl,
        "mean_pnl_per_trade": (
            float(trades["pnl"].mean()) if len(trades) else 0.0
        ),
        "one_sided_date_sign_flip_p": sign_p,
        "one_sided_centered_seven_day_moving_block_p": block_p,
        "seven_day_moving_block_95pct_total_pnl": block_interval,
        "alpha": policy["alpha"],
        "label_mismatches": len(label_mismatches),
        "quote_coverage_by_station": station_coverage.to_dict(),
        "leakage_gates": gates,
        "robustness": robust,
        "verified": verified,
        "input_hashes_sha256": {
            str(path): common.file_sha256(path)
            for path in (
                args.policy,
                args.quote_raw,
                args.quote_canonical,
                args.quotes,
                args.quote_coverage,
                args.quote_manifest,
                args.noaa_manifest,
                args.noaa_source_recheck_manifest,
                args.acis_manifest,
            )
        },
    }
    if (
        result["input_hashes_sha256"][
            str(args.noaa_source_recheck_manifest)
        ]
        != noaa_recheck_sha256
    ):
        raise RuntimeError("NOAA source recheck manifest changed during evaluation")
    args.output_dir.mkdir(parents=True, exist_ok=True)
    outputs = {
        "causal_panel.csv": panel,
        "trajectory_features.csv": trajectory,
        "weather_predictions.csv": predictions,
        "market_feature_rows.csv": feature_rows,
        "holdout_scores.csv": scored,
        "holdout_trades.csv": trades,
        "market_training_audit.csv": training_audit,
        "label_mismatches.csv": label_mismatches,
        "missingness_by_outcome_liquidity.csv": missingness,
        "verified_quote_coverage.csv": coverage,
    }
    for name, frame in outputs.items():
        frame.to_csv(args.output_dir / name, index=False)
    (args.output_dir / "holdout_result.json").write_text(
        json.dumps(result, indent=2, sort_keys=True), encoding="utf-8"
    )
    report = [
        "# Geographic Rich NOAA-Native Replication V2",
        "",
        "This is a geographic replication after prior exposure, not pristine "
        "independent confirmation.",
        "",
        f"- Verified: **{verified}**",
        f"- Net PnL: **${pnl:.2f}**",
        f"- Trades: {len(trades)}",
        f"- Date sign-flip p: {sign_p:.6f}",
        f"- Seven-day centered moving-block p: {block_p:.6f}",
        (
            "- Seven-day moving-block 95% PnL interval: "
            f"[${block_interval[0]:.2f}, ${block_interval[1]:.2f}]"
        ),
        f"- Leakage gates passed: {gates['all_passed']}",
        f"- Robustness gates passed: {robust['passed']}",
        "",
        "```json",
        json.dumps(result, indent=2, sort_keys=True),
        "```",
        "",
    ]
    (args.output_dir / "analysis_report.md").write_text(
        "\n".join(report), encoding="utf-8"
    )
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0 if verified else 2


if __name__ == "__main__":
    raise SystemExit(main())
