"""Independent validator for the V6 full-history launch package.

This program intentionally imports neither V6 builder modules nor the
preflight/runner. It validates package bytes and recomputes the limited
metadata arithmetic needed to decide whether the package is internally safe.
"""

import argparse
import hashlib
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

EXPECTED_ROOTS = {
    "hrrr_temp_v1": "gs://kalshi-weather-research-noaa-native-20260712/intraday-data-foundation-v1/hrrr-zarr-every-cycle-v1/checkpoints/be3897fb5554cab1f31b0c8e35abc31fe2ef076eb9b7aa0626d08d149746bcc7-34452665627672a201486e87206c6a3ddbf8b9be568eab4efb27b5f645837d4f/hrrr_zarr",
    "hrrr_supp_v1": "gs://kalshi-weather-research-noaa-native-20260712/intraday-data-foundation-v1/hrrr-zarr-supplemental-variables-v1-97944a73/checkpoints/97944a73-7644baf7-0cae249e",
    "gfs_gdex_v1": "gs://kalshi-weather-research-noaa-native-20260712/intraday-data-foundation-v1/gfs-gdex-every-cycle-v1/checkpoints/da3a7bf6d851393939412e1a90b16bc33fa466c1d451b9789bf0b48218d81eb9-3eb7638563f288fc6f593ba727b7400cb0e70abc8916ee0c58fe96154758073c/gfs_gdex",
    "gefs_operational_v1": "gs://kalshi-weather-research-noaa-native-20260712/intraday-data-foundation-v1/gefs-operational-every-cycle-v1/checkpoints/09d1976437f3f64e59b6f3f25c4385bbab00ee930d2294bcf8f4ae7dd0f40de0-3eb7638563f288fc6f593ba727b7400cb0e70abc8916ee0c58fe96154758073c/gefs_operational",
}
EXPECTED_STATIONS = ["KATL", "KAUS", "KBOS", "KDCA", "KDEN", "KDFW", "KHOU", "KLAS", "KLAX", "KMDW", "KMIA", "KMSP", "KMSY", "KNYC", "KOKC", "KPHL", "KPHX", "KSAT", "KSEA", "KSFO"]
EXPECTED_DELAYS = {"hrrr_temp_v1": 45, "hrrr_supp_v1": 45, "gfs_gdex_v1": 210, "gefs_operational_v1": 240}
UTC = timezone.utc


def sha(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(65536), b""):
            digest.update(block)
    return digest.hexdigest()


def canon(value):
    return (json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True) + "\n").encode("ascii")


def parse_utc(value):
    return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(UTC)


def expected_cycles(start, end, cadence_hours):
    anchor = datetime(1970, 1, 1, tzinfo=UTC)
    step = timedelta(hours=cadence_hours)
    current = anchor + ((start - anchor) // step) * step
    if current < start:
        current += step
    total, per_month = 0, {}
    while current < end:
        total += 1
        per_month[current.strftime("%Y-%m")] = per_month.get(current.strftime("%Y-%m"), 0) + 1
        current += step
    return total, per_month


def validate(config_path, manifest_path, bundle_manifest_path=None):
    errors = []
    try:
        config = json.loads(Path(config_path).read_text(encoding="utf-8"))
        manifest = json.loads(Path(manifest_path).read_text(encoding="utf-8"))
    except Exception as exc:
        return {"status": "FAIL", "errors": [str(exc)]}
    if config.get("execution_contract", {}).get("full_history_execution_authorized"):
        errors.append("launch config improperly authorizes execution")
    if config.get("unsupported_families", {}).get("rap_grid130_v1") is None:
        errors.append("RAP prohibition missing")
    for family, expected in EXPECTED_ROOTS.items():
        actual = (config.get("source_families", {}).get(family) or {}).get("checkpoint_root")
        if actual != expected:
            errors.append(f"external checkpoint expectation mismatch: {family}")
        if (config.get("source_families", {}).get(family) or {}).get("publication_delay_minutes") != EXPECTED_DELAYS[family]:
            errors.append(f"publication delay mismatch: {family}")
    if config.get("station_catalog", {}).get("stations") != EXPECTED_STATIONS:
        errors.append("external station identity expectation mismatch")
    if manifest.get("execution_started") is not False or manifest.get("payload_reads") != 0:
        errors.append("preflight claims payload/full-history execution")
    claimed_hash = manifest.get("manifest_sha256")
    recalculated = dict(manifest)
    recalculated.pop("manifest_sha256", None)
    if claimed_hash != hashlib.sha256(canon(recalculated)).hexdigest():
        errors.append("manifest canonical hash mismatch")
    if manifest.get("config_sha256") != sha(config_path):
        errors.append("manifest config hash mismatch")
    if manifest.get("preflight_program_sha256") != sha(ROOT / "scripts/research/preflight_intraday_probability_forecast_adapter_v6_full_history.py"):
        errors.append("preflight program hash mismatch")
    if manifest.get("stations") != EXPECTED_STATIONS:
        errors.append("manifest station identity mismatch")
    if manifest.get("availability", {}).get("local_start_date") != "2018-07-13" or manifest.get("availability", {}).get("local_end_date") != "2026-06-29":
        errors.append("all-station timezone overlap is not the proven 2018/2026 interval")
    if manifest.get("availability", {}).get("union_utc_end") != "2026-06-30T07:00:00Z":
        errors.append("missing final next-local-day UTC boundary")
    window_start = parse_utc(manifest.get("availability", {}).get("union_utc_start", ""))
    window_end = parse_utc(manifest.get("availability", {}).get("union_utc_end", ""))
    for family in EXPECTED_ROOTS:
        item = (manifest.get("source_families") or {}).get(family, {})
        if item.get("checkpoint_root") != EXPECTED_ROOTS[family]:
            errors.append(f"manifest root mismatch: {family}")
        if item.get("cadence_hours") not in (1, 6):
            errors.append(f"invalid cadence: {family}")
        if not item.get("progress_evidence", {}).get("sha256"):
            errors.append(f"unbound evidence hash: {family}")
        elif item.get("progress_evidence", {}).get("object_uri") != EXPECTED_ROOTS[family] + "/" + config["source_families"][family]["progress_object"]:
            errors.append(f"progress object URI mismatch: {family}")
        else:
            expected_count, per_month = expected_cycles(window_start, window_end, item["cadence_hours"])
            recorded_months = item.get("months", {})
            if item.get("expected_cycles") != expected_count:
                errors.append(f"cycle arithmetic mismatch: {family}")
            if set(recorded_months) != set(per_month):
                errors.append(f"month omission/duplication: {family}")
            elif any(recorded_months[m].get("expected_cycles") != count for m, count in per_month.items()):
                errors.append(f"monthly cycle arithmetic mismatch: {family}")
    if bundle_manifest_path:
        bundle = json.loads(Path(bundle_manifest_path).read_text(encoding="utf-8"))
        if bundle.get("launch_config_sha256") != sha(config_path):
            errors.append("bundle launch-config hash mismatch")
        if bundle.get("runner_sha256") != sha(ROOT / "scripts/research/gcp_v6_full_history_startup.sh"):
            errors.append("bundle runner hash mismatch")
        if bundle.get("contains_raw_payloads") is not False:
            errors.append("bundle must not contain raw payloads")
    return {"status": "PASS" if not errors else "FAIL", "errors": errors, "launch_readiness": manifest.get("launch_readiness"), "manifest_sha256": claimed_hash}


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", default=str(ROOT / "configs/intraday_probability_forecast_adapter_v6_full_history_launch.json"))
    parser.add_argument("--manifest", required=True)
    parser.add_argument("--bundle-manifest")
    args = parser.parse_args(argv)
    result = validate(args.config, args.manifest, args.bundle_manifest)
    print(json.dumps(result, sort_keys=True))
    return 0 if result["status"] == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
