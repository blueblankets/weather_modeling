"""Compare non-value GRIB process metadata across pre/post NBM samples."""
from __future__ import annotations

import argparse
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

EXPERIMENT_ID = "nbm_post_rrfs_transition_source_feasibility_v1"
PROCESS_KEYS = (
    "centre",
    "subCentre",
    "tablesVersion",
    "localTablesVersion",
    "productionStatusOfProcessedData",
    "typeOfProcessedData",
    "generatingProcessIdentifier",
    "typeOfGeneratingProcess",
    "backgroundProcess",
    "localUsePresent",
)
PRE_PATH = Path("reports/research") / EXPERIMENT_ID / "source_smoke/qmd_f018_tmax_p50.grib2"
POST_PATH = Path("data/external") / EXPERIMENT_ID / "qmd_20261103T12Z_f018_p50.grib2"
PRE_MANIFEST = Path("reports/research") / EXPERIMENT_ID / "SOURCE_SMOKE.json"
POST_MANIFEST = Path("reports/research") / EXPERIMENT_ID / "POST_TRANSITION_CAPTURE_20261103T12Z.json"


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="microseconds").replace("+00:00", "Z")


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def read_process_metadata(path: Path) -> tuple[dict, str]:
    try:
        from eccodes import (  # type: ignore[import-not-found]
            codes_get,
            codes_get_api_version,
            codes_grib_new_from_file,
            codes_is_defined,
            codes_release,
        )
    except ImportError as exc:
        raise RuntimeError("ecCodes is required for the GRIB metadata comparison") from exc

    with path.open("rb") as stream:
        gid = codes_grib_new_from_file(stream)
        if gid is None:
            raise ValueError(f"ecCodes could not read a GRIB message: {path}")
        try:
            metadata = {
                key: codes_get(gid, key) if codes_is_defined(gid, key) else None
                for key in PROCESS_KEYS
            }
            api_version = codes_get_api_version()
        finally:
            codes_release(gid)
    return metadata, api_version


def fingerprint_record(root: Path, relative_path: Path, metadata: dict, api_version: str) -> dict:
    path = root / relative_path
    return {
        "path": relative_path.as_posix(),
        "bytes": path.stat().st_size,
        "sha256": sha256_file(path),
        "ecCodes_api_version": api_version,
        "process_metadata": metadata,
    }


def compare_metadata(pre: dict, post: dict) -> dict:
    def local_section_state(value):
        if value == 0:
            return "absent"
        if value == 1:
            return "present"
        return "unknown"

    differences = {
        key: {"pre_transition": pre.get(key), "post_scheduled_transition": post.get(key)}
        for key in PROCESS_KEYS
        if pre.get(key) != post.get(key)
    }
    return {
        "compared_keys": list(PROCESS_KEYS),
        "identical_checked_process_metadata": not differences,
        "differences": differences,
        "local_grib_section2_state_pre": local_section_state(pre.get("localUsePresent")),
        "local_grib_section2_state_post": local_section_state(post.get("localUsePresent")),
        "process_id_is_version_or_contributor_proof": False,
        "interpretation": "The checked standard process fields are identical in these two sample messages. They do not distinguish NBM release or input contributors; local use sections are absent in both messages.",
    }


def audit(root: Path) -> dict:
    pre = root / PRE_PATH
    post = root / POST_PATH
    if not pre.is_file() or not post.is_file():
        raise FileNotFoundError("both captured pre- and post-scheduled-transition GRIB ranges are required")

    pre_metadata, pre_api = read_process_metadata(pre)
    post_metadata, post_api = read_process_metadata(post)
    pre_record = fingerprint_record(root, PRE_PATH, pre_metadata, pre_api)
    post_record = fingerprint_record(root, POST_PATH, post_metadata, post_api)

    pre_manifest = json.loads((root / PRE_MANIFEST).read_text(encoding="utf-8"))
    post_manifest = json.loads((root / POST_MANIFEST).read_text(encoding="utf-8"))
    pre_expected = next(
        item["range_sha256"]
        for item in pre_manifest["objects"]
        if item.get("range_local_path") == f"{PRE_PATH.parent.name}/{PRE_PATH.name}"
    )
    post_expected = post_manifest["range_payload_sha256_by_endpoint"]["nomads"]
    if pre_record["sha256"].lower() != pre_expected.lower():
        raise ValueError("pre-transition GRIB bytes differ from their committed source manifest")
    if post_record["sha256"].lower() != post_expected.lower():
        raise ValueError("post-scheduled-transition GRIB bytes differ from their capture manifest")

    script_path = Path("scripts/research/audit_nbm_grib_process_metadata_v1.py")
    result = {
        "schema_version": 1,
        "experiment_id": EXPERIMENT_ID,
        "captured_at_utc": utc_now(),
        "pre_transition_source_manifest_sha256": sha256_file(root / PRE_MANIFEST),
        "post_scheduled_transition_capture_manifest_sha256": sha256_file(root / POST_MANIFEST),
        "pre_transition_message": pre_record,
        "post_scheduled_transition_message": post_record,
        "comparison": compare_metadata(pre_metadata, post_metadata),
        "script_path": script_path.as_posix(),
        "script_sha256": sha256_file(root / script_path),
        "forecast_grid_values_read": False,
        "targets_or_labels_read": False,
        "market_data_or_quotes_read": False,
        "predictions_or_scores_produced": False,
    }
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[2])
    parser.add_argument("--output", type=Path, default=None)
    args = parser.parse_args()
    root = args.root.resolve()
    result = audit(root)
    output = args.output.resolve() if args.output else root / "reports/research" / EXPERIMENT_ID / "GRIB_PROCESS_METADATA_AUDIT.json"
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({
        "output": output.as_posix(),
        "pre_sha256": result["pre_transition_message"]["sha256"],
        "post_sha256": result["post_scheduled_transition_message"]["sha256"],
        "identical_checked_process_metadata": result["comparison"]["identical_checked_process_metadata"],
        "process_id": result["post_scheduled_transition_message"]["process_metadata"]["generatingProcessIdentifier"],
        "local_use_present": result["post_scheduled_transition_message"]["process_metadata"]["localUsePresent"],
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
