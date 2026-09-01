"""Resumable month orchestrator for an approved V6 full-history launch.

The runner never copies raw input. It restores a durable remote checkpoint
before work, clamps first/last months to the approved date interval, verifies
every uploaded object by hash/readback before publishing checkpoints, and only
then removes local derived output.
"""

import argparse
import hashlib
import json
import re
import shutil
import subprocess
import sys
import time
from datetime import date
from pathlib import Path


class RunnerError(SystemExit):
    pass


def sha_file(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def canonical(value):
    return (json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True) + "\n").encode("ascii")


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def write_json(path, value):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(json.dumps(value, sort_keys=True, indent=2) + "\n", encoding="ascii")


def run(command):
    subprocess.run(command, check=True)


def process_text(proc):
    raw = proc.stderr or proc.stdout or b""
    return (
        raw.decode("utf-8", errors="replace")
        if isinstance(raw, bytes)
        else str(raw)
    )


def is_transient_cloud_failure(proc):
    text = process_text(proc).lower()
    return bool(
        re.search(r"\b(?:408|429|500|502|503|504)\b", text)
        or any(
            phrase in text
            for phrase in (
                "service unavailable",
                "temporarily unavailable",
                "connection reset",
                "deadline exceeded",
                "too many requests",
                "rate limit exceeded",
                "timed out",
            )
        )
    )


def gcloud_result(gcloud, args, *, text=False, max_attempts=3):
    if max_attempts < 1:
        raise RunnerError("max transient retries must be positive")
    for attempt in range(max_attempts):
        proc = subprocess.run(
            [gcloud, *args], text=text, capture_output=True, check=False
        )
        if (
            proc.returncode == 0
            or not is_transient_cloud_failure(proc)
            or attempt + 1 == max_attempts
        ):
            return proc
        time.sleep(2**attempt)
    raise AssertionError("unreachable cloud retry state")


def gcloud_bytes(gcloud, args, *, max_attempts=3):
    proc = gcloud_result(gcloud, args, max_attempts=max_attempts)
    if proc.returncode != 0:
        raise RunnerError(process_text(proc).strip())
    return proc.stdout


def is_not_found(proc):
    text = process_text(proc).lower()
    return (
        "not found" in text
        or "404" in text
        or "no urls matched" in text
        or "matched no objects or files" in text
    )


def remote_sha(gcloud, uri, *, max_attempts=3):
    for attempt in range(max_attempts):
        proc = subprocess.Popen(
            [gcloud, "storage", "cat", uri],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        digest = hashlib.sha256()
        size = 0
        while True:
            block = proc.stdout.read(1024 * 1024)
            if not block:
                break
            size += len(block)
            digest.update(block)
        stderr = proc.stderr.read()
        returncode = proc.wait()
        if returncode == 0:
            return digest.hexdigest(), size
        failure = subprocess.CompletedProcess(
            proc.args, returncode, stdout=b"", stderr=stderr
        )
        if not is_transient_cloud_failure(failure) or attempt + 1 == max_attempts:
            detail = process_text(failure).strip()
            raise RunnerError(detail or f"missing/corrupt remote object: {uri}")
        time.sleep(2**attempt)
    raise AssertionError("unreachable remote hash retry state")


def remote_describe(gcloud, uri, *, max_attempts=3):
    data = gcloud_bytes(
        gcloud,
        ["storage", "objects", "describe", uri, "--format=json"],
        max_attempts=max_attempts,
    )
    return json.loads(data.decode("utf-8"))


def remote_list(gcloud, prefix, *, max_attempts=3):
    proc = gcloud_result(
        gcloud,
        ["storage", "ls", "--recursive", prefix.rstrip("/") + "/**"],
        text=True,
        max_attempts=max_attempts,
    )
    if proc.returncode != 0:
        if is_not_found(proc):
            return []
        raise RunnerError((proc.stderr or proc.stdout).strip() or f"remote list failed: {prefix}")
    return sorted(line.strip() for line in proc.stdout.splitlines() if line.strip().startswith("gs://"))


def cloud_write(gcloud, args):
    # Writes are deliberately not retried: a timed-out create can have an
    # uncertain outcome. Resume/readback decides what exists without issuing a
    # second write that could create a replacement generation.
    proc = subprocess.run([gcloud, *args], capture_output=True, check=False)
    if proc.returncode != 0:
        raise RunnerError(process_text(proc).strip() or "cloud write failed")


def upload(gcloud, local, uri, *, max_attempts=3):
    cloud_write(gcloud, ["storage", "cp", str(local), uri])
    described = remote_describe(gcloud, uri, max_attempts=max_attempts)
    return {
        "uri": uri,
        "versioned_uri": described.get("storage_url") or f"{uri}#{described.get('generation')}",
        "generation": str(described.get("generation") or ""),
        "size_bytes": int(described.get("size", -1)),
        "sha256": sha_file(local),
    }


def month_bounds(start, end):
    start_date = date.fromisoformat(start)
    end_date = date.fromisoformat(end)
    current = start_date.replace(day=1)
    while current <= end_date.replace(day=1):
        if current.month == 12:
            next_month = date(current.year + 1, 1, 1)
        else:
            next_month = date(current.year, current.month + 1, 1)
        raw_start = current
        raw_end = date.fromordinal(next_month.toordinal() - 1)
        yield current.strftime("%Y-%m"), max(raw_start, start_date).isoformat(), min(raw_end, end_date).isoformat()
        current = next_month


def local_generation_objects(gen):
    required = {
        "coverage_manifest.json": gen / "coverage_manifest.json",
        "source_manifest.json": gen / "source_manifest.json",
        "lineage.jsonl.gz": gen / "lineage.jsonl.gz",
    }
    objects = {}
    for rel, path in required.items():
        if not path.is_file():
            raise RunnerError(f"missing local generation object: {rel}")
        objects[rel] = path
    shard_root = gen / "shards"
    if not shard_root.is_dir():
        raise RunnerError("missing local shards directory")
    for path in sorted(shard_root.rglob("*")):
        if not path.is_file():
            continue
        rel = "shards/" + str(path.relative_to(shard_root)).replace("\\", "/")
        if rel.startswith("shards/shards/"):
            raise RunnerError("nested shards/shards packaging is forbidden")
        objects[rel] = path
    return objects


def verify_object_set(gcloud, remote_prefix, object_set, *, max_attempts=3):
    expected_uris = sorted(item["uri"] for item in object_set.values())
    actual_uris = remote_list(gcloud, remote_prefix, max_attempts=max_attempts)
    if actual_uris != expected_uris:
        raise RunnerError(f"remote object set mismatch: expected {len(expected_uris)} got {len(actual_uris)}")
    for rel, expected in object_set.items():
        actual_sha, actual_size = remote_sha(
            gcloud, expected["versioned_uri"], max_attempts=max_attempts
        )
        if actual_sha != expected["sha256"] or actual_size != expected["size_bytes"]:
            raise RunnerError(f"remote readback mismatch: {rel}")
        described = remote_describe(
            gcloud, expected["versioned_uri"], max_attempts=max_attempts
        )
        if str(described.get("generation") or "") != expected["generation"]:
            raise RunnerError(f"remote generation drift: {rel}")


def checkpoint_versions_prefix(output_prefix):
    return output_prefix.rstrip("/") + "/checkpoint/versions"


def load_remote_checkpoint(
    gcloud,
    output_prefix,
    expected_lineage,
    *,
    max_attempts=3,
    resume_from=None,
):
    versions = checkpoint_versions_prefix(output_prefix)
    version_uris = remote_list(gcloud, versions, max_attempts=max_attempts)
    candidates = []
    for uri in version_uris:
        filename = uri.rsplit("/", 1)[-1]
        if not filename.endswith(".json"):
            raise RunnerError(f"unexpected checkpoint-version object: {uri}")
        expected_sha = filename[:-5]
        if len(expected_sha) != 64 or any(
            char not in "0123456789abcdef" for char in expected_sha
        ):
            raise RunnerError(f"malformed checkpoint-version name: {uri}")
        raw = gcloud_bytes(
            gcloud, ["storage", "cat", uri], max_attempts=max_attempts
        )
        if hashlib.sha256(raw).hexdigest() != expected_sha:
            raise RunnerError(f"checkpoint-version hash mismatch: {uri}")
        try:
            state = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise RunnerError(f"checkpoint version is malformed: {uri}: {exc}") from exc
        if not isinstance(state, dict) or not isinstance(state.get("months"), dict):
            raise RunnerError(f"checkpoint version has invalid state shape: {uri}")
        state_lineage = state.get("lineage")
        exact_current_lineage = state_lineage == expected_lineage
        exact_predecessor = False
        if resume_from and expected_sha == resume_from["checkpoint_sha256"]:
            predecessor_lineage = dict(expected_lineage)
            predecessor_lineage["bundle_sha256"] = resume_from["bundle_sha256"]
            predecessor_lineage["authorization_sha256"] = resume_from[
                "authorization_sha256"
            ]
            exact_predecessor = state_lineage == predecessor_lineage
        # A code/authorization rotation may intentionally share the approved
        # output namespace. Only one explicitly authorized predecessor state
        # may cross the lineage boundary; all other older versions are ignored.
        if not exact_current_lineage and not exact_predecessor:
            continue
        candidates.append((len(state["months"]), expected_sha, state))
    if not candidates:
        return None
    depth = max(item[0] for item in candidates)
    latest = [item for item in candidates if item[0] == depth]
    if len(latest) != 1:
        hashes = ",".join(sorted(item[1] for item in latest))
        raise RunnerError(
            f"ambiguous append-only checkpoints at depth {depth}: {hashes}"
        )
    return latest[0][2]


def publish_checkpoint(gcloud, output_prefix, work, state, *, max_attempts=3):
    versions = checkpoint_versions_prefix(output_prefix)
    state_bytes = canonical(state)
    state_sha = hashlib.sha256(state_bytes).hexdigest()
    state_path = work / "month_checkpoint.json"
    state_path.write_bytes(state_bytes)
    version_uri = f"{versions}/{state_sha}.json"
    cloud_write(
        gcloud,
        ["storage", "cp", "--if-generation-match=0", str(state_path), version_uri],
    )
    remote_digest, remote_size = remote_sha(
        gcloud, version_uri, max_attempts=max_attempts
    )
    if remote_digest != state_sha or remote_size != len(state_bytes):
        raise RunnerError("remote checkpoint version readback mismatch")
    # The runtime identity is intentionally create-only. The content-addressed
    # version is therefore the durable checkpoint; resume discovers and verifies
    # the deepest compatible version instead of overwriting a mutable pointer.
    return version_uri, state_sha


def verify_remote_month(gcloud, entry, *, max_attempts=3):
    verify_object_set(
        gcloud,
        entry["remote_prefix"],
        entry["objects"],
        max_attempts=max_attempts,
    )


def build_runtime_config(package, config, canonical, raw_root, work):
    if str(raw_root).startswith("gs://"):
        raise RunnerError("raw_root must be a read-only mounted path, not a writable GCS API URI")
    if "rap_grid130_v1" in canonical.get("source_roots", {}):
        canonical = json.loads(json.dumps(canonical))
        canonical["source_roots"].pop("rap_grid130_v1")
    canonical["gap_evidence"] = {}
    gap_contract = (
        (config.get("source_recovery_overlay") or {}).get(
            "terminal_gap_evidence"
        )
        or {}
    )
    if gap_contract:
        relative = str(gap_contract.get("raw_root_relative_path") or "")
        relative_path = Path(relative)
        expected_sha = str(gap_contract.get("expected_sha256") or "")
        lineages = gap_contract.get("expected_lineage_by_family") or {}
        if (
            not relative
            or relative_path.is_absolute()
            or ".." in relative_path.parts
            or len(expected_sha) != 64
            or not isinstance(lineages, dict)
            or not lineages
        ):
            raise RunnerError("terminal gap evidence contract is malformed")
        mounted_evidence = raw_root.joinpath(*relative.split("/"))
        if (
            not mounted_evidence.is_file()
            or sha_file(mounted_evidence) != expected_sha
        ):
            raise RunnerError("terminal gap evidence is absent or hash-drifted")
        for family, lineage in sorted(lineages.items()):
            if family not in canonical.get("source_roots", {}) or not isinstance(
                lineage, dict
            ):
                raise RunnerError("terminal gap evidence family is invalid")
            canonical["gap_evidence"][family] = {
                "path": relative,
                "type": "source_retry_terminal_dispositions_v2",
                "expected_sha256": expected_sha,
                "family_key": family,
                "expected_lineage": lineage,
            }
    for family, item in config["source_families"].items():
        uri = item["checkpoint_root"]
        if "/intraday-data-foundation-v1/" not in uri:
            raise RunnerError(f"{family}: checkpoint URI not under raw mount root")
        relative = uri.split("/intraday-data-foundation-v1/", 1)[1]
        canonical["source_roots"][family]["root_relative"] = relative
        overlay_uri = item.get("recovery_checkpoint_root")
        overlay_relatives = []
        if overlay_uri:
            if "/intraday-data-foundation-v1/" not in overlay_uri:
                raise RunnerError(f"{family}: recovery URI not under raw mount root")
            overlay_relatives.append(
                overlay_uri.split("/intraday-data-foundation-v1/", 1)[1]
            )
        canonical["source_roots"][family]["overlay_root_relatives"] = overlay_relatives
        # Canonical and recovery checkpoint layouts both use runs/YYYY/MM/DD.
        # Keep each monthly metadata scan bounded to the requested days.
        canonical["source_roots"][family]["source_partitioning"] = {
            "layout": "partitioned",
            "runs_subdir": "runs",
            "granularity": "day",
        }
    derived = work / "v6_pinned_runtime_config.json"
    write_json(derived, canonical)
    return derived


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("--package-root", required=True)
    parser.add_argument("--raw-root", required=True)
    parser.add_argument("--output-prefix", required=True)
    parser.add_argument("--work-root", required=True)
    parser.add_argument("--resume", action="store_true")
    parser.add_argument("--max-transient-retries", type=int, default=3)
    parser.add_argument("--gcloud", default="gcloud")
    parser.add_argument("--bundle-sha256")
    parser.add_argument("--authorization-sha256")
    parser.add_argument("--resume-from-checkpoint-sha256")
    parser.add_argument("--resume-from-bundle-sha256")
    parser.add_argument("--resume-from-authorization-sha256")
    parser.add_argument("--dry-run-plan")
    args = parser.parse_args(argv)
    package = Path(args.package_root)
    launch = read_json(package / "launch_manifest.json")
    verdicts = launch.get("verdicts", {})
    if any(
        verdicts.get(key) != "GO"
        for key in (
            "package_engineering",
            "source_data_readiness",
            "iam_runtime_readiness",
        )
    ):
        raise RunnerError("readiness manifest has a non-authorization blocker")
    if (
        launch.get("launch_readiness") != "NO-GO"
        or verdicts.get("execution_authorization") != "NO-GO"
    ):
        raise RunnerError("expected a readiness-only manifest and external authorization")
    config = read_json(package / "configs/intraday_probability_forecast_adapter_v6_full_history_launch.json")
    output_prefix = args.output_prefix.rstrip("/")
    for family, spec in config["source_families"].items():
        raw_prefix = spec["checkpoint_root"].split("gs://", 1)[1].rsplit("/checkpoints/", 1)[0]
        if output_prefix.startswith("gs://" + raw_prefix + "/checkpoints/"):
            raise RunnerError(f"refusing to write beneath raw checkpoint prefix for {family}")
    plan = [
        {
            "month": month,
            "start_local_date": start,
            "end_local_date": end,
            "command": [
                sys.executable,
                "scripts/research/build_intraday_probability_forecast_adapter_v6.py",
                "--start-local-date", start,
                "--end-local-date", end,
            ],
        }
        for month, start, end in month_bounds(
            launch["availability"]["local_start_date"],
            launch["availability"]["local_end_date"],
        )
    ]
    if args.dry_run_plan:
        write_json(args.dry_run_plan, {"months": plan})
        print(json.dumps({"status": "planned", "months": len(plan)}, sort_keys=True))
        return 0
    if not args.bundle_sha256 or len(args.bundle_sha256) != 64:
        raise RunnerError("immutable bundle SHA-256 is required for resumable execution")
    if not args.authorization_sha256 or len(args.authorization_sha256) != 64:
        raise RunnerError("immutable external authorization SHA-256 is required")
    resume_values = (
        args.resume_from_checkpoint_sha256,
        args.resume_from_bundle_sha256,
        args.resume_from_authorization_sha256,
    )
    if any(resume_values) and not all(
        value
        and len(value) == 64
        and all(char in "0123456789abcdef" for char in value)
        for value in resume_values
    ):
        raise RunnerError("resume predecessor bindings must be three lowercase SHA-256 values")
    resume_from = None
    if all(resume_values):
        resume_from = {
            "checkpoint_sha256": args.resume_from_checkpoint_sha256,
            "bundle_sha256": args.resume_from_bundle_sha256,
            "authorization_sha256": args.resume_from_authorization_sha256,
        }
    canonical = read_json(package / "configs/intraday_probability_forecast_adapter_v6.json")
    work = Path(args.work_root)
    work.mkdir(parents=True, exist_ok=True)
    derived_config = build_runtime_config(package, config, canonical, Path(args.raw_root), work)
    lineage = {
        "schema_version": 1,
        "bundle_sha256": args.bundle_sha256,
        "authorization_sha256": args.authorization_sha256,
        "launch_manifest_sha256": launch["manifest_sha256"],
        "runtime_config_sha256": sha_file(derived_config),
        "reviewed_evidence_lock_sha256": launch["reviewed_evidence_lock_sha256"],
        "station_catalog_sha256": sha_file(package / "configs/intraday_data_foundation_v1_stations.txt"),
        "output_prefix": output_prefix,
        "local_start_date": launch["availability"]["local_start_date"],
        "local_end_date": launch["availability"]["local_end_date"],
    }
    state = {"schema_version": 1, "lineage": lineage, "months": {}}
    if args.resume:
        restored = load_remote_checkpoint(
            args.gcloud,
            output_prefix,
            lineage,
            max_attempts=args.max_transient_retries,
            resume_from=resume_from,
        )
        if restored is not None:
            state = restored
            if state["lineage"] != lineage:
                state = {
                    "schema_version": 1,
                    "lineage": lineage,
                    "months": state["months"],
                    "resume_from": resume_from,
                }
    for item in plan:
        month = item["month"]
        if month in state["months"]:
            verify_remote_month(
                args.gcloud,
                state["months"][month],
                max_attempts=args.max_transient_retries,
            )
            continue
        out = work / "outputs" / month
        command = [
            sys.executable,
            str(package / "scripts/research/build_intraday_probability_forecast_adapter_v6.py"),
            "--config", str(derived_config),
            "--raw-root", args.raw_root,
            "--output", str(out),
            "--stations", ",".join(launch["stations"]),
            "--start-local-date", item["start_local_date"],
            "--end-local-date", item["end_local_date"],
        ]
        for attempt in range(args.max_transient_retries):
            try:
                run(command)
                break
            except subprocess.CalledProcessError:
                if attempt + 1 == args.max_transient_retries:
                    raise
        current = out / "CURRENT"
        if not current.is_file():
            raise RunnerError(f"{month}: missing atomic CURRENT after build")
        generation = current.read_text(encoding="utf-8").strip()
        gen = out / "generations" / generation
        local_objects = local_generation_objects(gen)
        remote_prefix = f"{output_prefix}/months/{month}/{generation}"
        object_set = {}
        for rel, path in local_objects.items():
            object_set[rel] = upload(
                args.gcloud,
                path,
                f"{remote_prefix}/{rel}",
                max_attempts=args.max_transient_retries,
            )
        verify_object_set(
            args.gcloud,
            remote_prefix,
            object_set,
            max_attempts=args.max_transient_retries,
        )
        state["months"][month] = {
            "generation": generation,
            "remote_prefix": remote_prefix,
            "objects": object_set,
            "start_local_date": item["start_local_date"],
            "end_local_date": item["end_local_date"],
        }
        publish_checkpoint(
            args.gcloud,
            output_prefix,
            work,
            state,
            max_attempts=args.max_transient_retries,
        )
        shutil.rmtree(out)
    print(json.dumps(state, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
