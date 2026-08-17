"""Resumable month orchestrator used only by the pinned cloud launch runner.

It never downloads/copies raw input. Each month is an isolated V6 output
generation uploaded only after local hash verification. The remote checkpoint
is a JSON pointer whose restore condition is strict lineage plus artifact
hash equality.
"""

import argparse
import hashlib
import json
import shutil
import subprocess
import sys
from datetime import date
from pathlib import Path


def sha(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(65536), b""):
            h.update(block)
    return h.hexdigest()


def months(start, end):
    current = date.fromisoformat(start).replace(day=1)
    final = date.fromisoformat(end).replace(day=1)
    while current <= final:
        yield current.strftime("%Y-%m")
        current = date(current.year + (current.month == 12), current.month % 12 + 1, 1)


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def run(command):
    subprocess.run(command, check=True)


def remote_sha(uri):
    """Hash remote bytes without retaining a second month of output on disk."""
    proc = subprocess.Popen(["gcloud", "storage", "cat", uri], stdout=subprocess.PIPE)
    digest = hashlib.sha256()
    while True:
        block = proc.stdout.read(1024 * 1024)
        if not block:
            break
        digest.update(block)
    if proc.wait() != 0:
        raise SystemExit(f"missing/corrupt remote output object: {uri}")
    return digest.hexdigest()


def verify_remote_month(entry):
    remote = entry["remote_prefix"].rstrip("/")
    if remote_sha(remote + "/coverage_manifest.json") != entry["coverage_manifest_sha256"]:
        raise SystemExit("corrupt checkpoint restore: coverage manifest hash")
    if remote_sha(remote + "/source_manifest.json") != entry["source_manifest_sha256"]:
        raise SystemExit("corrupt checkpoint restore: source manifest hash")
    if remote_sha(remote + "/lineage.jsonl.gz") != entry["lineage_sha256"]:
        raise SystemExit("corrupt checkpoint restore: lineage hash")
    for rel, expected in entry["shards"].items():
        if remote_sha(remote + "/shards/" + rel) != expected:
            raise SystemExit(f"corrupt checkpoint restore: shard {rel}")


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("--package-root", required=True)
    parser.add_argument("--raw-root", required=True)
    parser.add_argument("--output-prefix", required=True)
    parser.add_argument("--work-root", required=True)
    parser.add_argument("--resume", action="store_true")
    parser.add_argument("--max-transient-retries", type=int, default=3)
    args = parser.parse_args(argv)
    package = Path(args.package_root)
    launch = read_json(package / "launch_manifest.json")
    if launch.get("launch_readiness") != "GO":
        raise SystemExit("NO-GO preflight manifest may not be executed")
    config = read_json(package / "configs/intraday_probability_forecast_adapter_v6_full_history_launch.json")
    canonical = read_json(package / "configs/intraday_probability_forecast_adapter_v6.json")
    if "rap_grid130_v1" in canonical.get("source_roots", {}):
        canonical["source_roots"].pop("rap_grid130_v1")
    canonical["gap_evidence"] = {}
    # Substitute only paths beneath the pre-mounted root. GCS URI roots are
    # forbidden here: the builder gets the read-only mount path plus a relative
    # checkpoint path, never a local substitute or remote copy.
    for family, item in config["source_families"].items():
        uri = item["checkpoint_root"]
        relative = uri.split("/intraday-data-foundation-v1/", 1)[1]
        canonical["source_roots"][family]["root_relative"] = relative
    work = Path(args.work_root)
    work.mkdir(parents=True, exist_ok=True)
    derived_config = work / "v6_pinned_runtime_config.json"
    derived_config.write_text(json.dumps(canonical, sort_keys=True, indent=2) + "\n", encoding="ascii")
    state = {"schema_version": 1, "launch_manifest_sha256": launch["manifest_sha256"], "runtime_config_sha256": sha(derived_config), "months": {}}
    state_path = work / "month_checkpoint.json"
    if args.resume and state_path.exists():
        prior = read_json(state_path)
        if prior.get("launch_manifest_sha256") != state["launch_manifest_sha256"] or prior.get("runtime_config_sha256") != state["runtime_config_sha256"]:
            raise SystemExit("corrupt or incompatible month checkpoint")
        state = prior
    for month in months(launch["availability"]["local_start_date"], launch["availability"]["local_end_date"]):
        month_start = month + "-01"
        next_month = date.fromisoformat(month_start).replace(day=28)
        while next_month.month == int(month[5:]):
            next_month = next_month.fromordinal(next_month.toordinal() + 1)
        month_end = (next_month.fromordinal(next_month.toordinal() - 1)).isoformat()
        if month in state["months"]:
            verify_remote_month(state["months"][month])
            continue
        out = work / "outputs" / month
        command = [sys.executable, str(package / "scripts/research/build_intraday_probability_forecast_adapter_v6.py"), "--config", str(derived_config), "--raw-root", args.raw_root, "--output", str(out), "--stations", ",".join(launch["stations"]), "--start-local-date", month_start, "--end-local-date", month_end]
        for attempt in range(args.max_transient_retries):
            try:
                run(command)
                break
            except subprocess.CalledProcessError:
                if attempt + 1 == args.max_transient_retries:
                    raise
        current = out / "CURRENT"
        if not current.is_file():
            raise SystemExit(f"{month}: missing atomic CURRENT after successful build")
        generation = current.read_text(encoding="utf-8").strip()
        gen = out / "generations" / generation
        manifest = gen / "coverage_manifest.json"
        if not manifest.is_file():
            raise SystemExit(f"{month}: generation manifest missing")
        remote = args.output_prefix.rstrip("/") + f"/months/{month}/{generation}"
        run(["gcloud", "storage", "cp", str(gen / "coverage_manifest.json"), str(gen / "source_manifest.json"), str(gen / "lineage.jsonl.gz"), remote + "/"])
        run(["gcloud", "storage", "cp", "--recursive", str(gen / "shards"), remote + "/"])
        # Read-after-write against the small manifest before deleting only the
        # local derived output. Raw mount and accepted remote objects are never removed.
        remote_manifest = work / f"{month}.remote.json"
        run(["gcloud", "storage", "cp", remote + "/coverage_manifest.json", str(remote_manifest)])
        if sha(manifest) != sha(remote_manifest):
            raise SystemExit(f"{month}: output upload hash mismatch")
        coverage = read_json(manifest)
        state["months"][month] = {
            "generation": generation,
            "coverage_manifest_sha256": sha(manifest),
            "source_manifest_sha256": sha(gen / "source_manifest.json"),
            "lineage_sha256": sha(gen / "lineage.jsonl.gz"),
            "shards": {rel: item["sha256"] for rel, item in coverage["shards"].items()},
            "remote_prefix": remote,
        }
        state_path.write_text(json.dumps(state, sort_keys=True, indent=2) + "\n", encoding="ascii")
        run(["gcloud", "storage", "cp", str(state_path), args.output_prefix.rstrip("/") + "/checkpoint/month_checkpoint.json"])
        shutil.rmtree(out)
    print(json.dumps(state, sort_keys=True))


if __name__ == "__main__":
    main()
