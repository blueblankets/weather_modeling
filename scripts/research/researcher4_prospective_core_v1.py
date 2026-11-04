"""Frozen R4 width: append-once, hash-verified prospective event and label input.

This is a consumer of task #21's SHADOW_EVENT_ACCEPTED output; it never builds
weather features or accesses #11's private data. All storage is local.
"""
from __future__ import annotations

import csv
import gzip
import hashlib
import io
import json
import math
import os
import re
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
REPO_HOST = ROOT.parent.parent if ROOT.parent.name == ".worktrees" else ROOT
PROTOCOL = ROOT / "experiments/registry/researcher4_width_prospective_v1.json"
STATE = ROOT / "reports/research/researcher4_online_width_v1/shadow/CALIBRATION_STATE.json"
B_CONFIG = ROOT / "reports/research/full_history_c1_b_shadow_v1/config.json"
B_MANIFEST = ROOT / "reports/research/full_history_c1_b_shadow_v1/FREEZE_MANIFEST.json"
RULES = ROOT / "configs/intraday_settlement_window_rules_v1.json"
INPUT_SCHEMA = ROOT / "reports/research/full_history_c1_b_shadow_v1/SHADOW_INPUT_SCHEMA.json"
# The forecast journal must outlive short-lived Git worktrees. Keep it in the
# stable, Git-ignored shared project data root, not this code branch's checkout.
DEFAULT_RUNTIME = REPO_HOST / "data/raw/researcher4_width_prospective_v1"
SHA_RE = re.compile(r"^[0-9a-f]{64}$")
STATIONS = ("KATL", "KAUS", "KBOS", "KDEN", "KLAX", "KMSY", "KPHX", "KSEA")
FORBIDDEN = ("label", "outcome", "settlement", "market", "quote", "price", "payout", "result")
GRID = np.arange(40, 111, dtype=float)


class EvidenceError(RuntimeError):
    pass


def canonical(value: Any) -> bytes:
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"),
                       allow_nan=False) + "\n").encode("utf-8")


def hash_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def hash_file(path: Path) -> str:
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def strict_json(path: Path) -> dict:
    def pairs(items):
        result = {}
        for k, v in items:
            if k in result:
                raise EvidenceError(f"duplicate JSON key {k}")
            result[k] = v
        return result
    def invalid(value):
        raise EvidenceError(f"invalid JSON numeric {value}")
    try:
        val = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=pairs,
                         parse_constant=invalid)
    except (OSError, ValueError, UnicodeError) as exc:
        raise EvidenceError(f"invalid JSON artifact {path}: {exc}") from exc
    if not isinstance(val, dict):
        raise EvidenceError("JSON root must be an object")
    return val


def utc(value: str) -> datetime:
    if not isinstance(value, str):
        raise EvidenceError("timestamp must be explicit UTC")
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise EvidenceError(f"invalid timestamp {value!r}") from exc
    if dt.tzinfo is None or dt.utcoffset() != timedelta(0):
        raise EvidenceError(f"timestamp must include UTC offset: {value!r}")
    return dt.astimezone(timezone.utc)


def timestamp(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).isoformat(timespec="microseconds").replace("+00:00", "Z")


def within(root: Path, value: str) -> Path:
    if not isinstance(value, str) or not value or Path(value).is_absolute():
        raise EvidenceError("artifact path must be relative to its declared root")
    root = root.resolve()
    candidate = (root / value).resolve()
    if not candidate.is_relative_to(root):
        raise EvidenceError("artifact path escaped its root")
    return candidate


def verify_artifact(root: Path, item: dict, kind: str) -> Path:
    if not isinstance(item, dict):
        raise EvidenceError(f"{kind} identity missing")
    path = within(root, item.get("path", item.get("artifact_path")))
    size = item.get("bytes", item.get("artifact_bytes"))
    digest = item.get("sha256", item.get("artifact_sha256"))
    if type(size) is not int or size < 1 or not isinstance(digest, str) or not SHA_RE.fullmatch(digest):
        raise EvidenceError(f"{kind} identity invalid")
    if not path.is_file() or path.stat().st_size != size or hash_file(path) != digest:
        raise EvidenceError(f"{kind} artifact missing or mutated: {path}")
    return path


def verified_frozen_assets(producer_root: Path) -> tuple[dict, dict]:
    """Require byte-exact #21 frozen assets, avoiding Git's JSON newline drift."""
    frozen = strict_json(B_MANIFEST)
    relative = "reports/research/event_driven_c1_b_shadow_producer_v1/frozen_assets/"
    paths = [(relative+"FROZEN_MODEL.json", frozen["output"]),
             (relative+"SHADOW_INPUT_SCHEMA.json", frozen["input_schema"])]
    verified=[]
    for rel, expected in paths:
        file=verify_artifact(producer_root, {
            "path":rel,"bytes":expected["bytes"],"sha256":expected["sha256"]
        }, "frozen asset")
        verified.append(strict_json(file))
    model,schema=verified
    if model.get("status")!="FROZEN_NO_REFIT" or model.get("market_data_used") is not False:
        raise EvidenceError("unapproved frozen B model")
    if schema.get("schema_id")!="full_history_c1_b_shadow_v1_model_space_input":
        raise EvidenceError("unexpected frozen B source schema")
    return model,schema


def chain_ledger(path:Path, *, expected_first:str) -> list[dict]:
    if not path.is_file():
        raise EvidenceError(f"missing producer ledger {path}")
    entries=[]
    prev=None
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        try:
            entry=json.loads(line)
        except json.JSONDecodeError as exc:
            raise EvidenceError("truncated producer ledger JSON") from exc
        if not isinstance(entry,dict):
            raise EvidenceError("malformed producer ledger line")
        digest=entry.get("entry_hash")
        if entry.get("sequence")!=len(entries) or entry.get("previous_hash")!=prev:
            raise EvidenceError("producer ledger order or previous hash drift")
        if hash_bytes(canonical({k:v for k,v in entry.items() if k!="entry_hash"}))!=digest:
            raise EvidenceError("producer ledger entry hash mismatch")
        if len(entries)==0 and entry.get("entry_type")!=expected_first:
            raise EvidenceError("producer ledger genesis changed")
        entries.append(entry)
        prev=digest
    if not entries:
        raise EvidenceError("empty producer ledger")
    return entries


def verified_ledger_index(producer_root:Path) -> dict:
    """Validate the two original producer hash chains ONCE per operation.

    Both capture and evaluation can examine tens of thousands of decisions.
    Revalidating an N-line ledger for each decision would be O(N^2) and
    nonoperational. Never persist this cache across cycles: a changed producer
    ledger is fully rechecked on the next invocation.
    """
    root=producer_root.resolve()
    frozen=strict_json(B_MANIFEST)
    model_path=root/"reports/research/full_history_c1_b_shadow_v1/shadow/LEDGER.jsonl"
    models=chain_ledger(model_path,expected_first="FREEZE")
    if models[0].get("entry_hash")!=frozen["ledger_genesis_entry_hash"]:
        raise EvidenceError("frozen scorer ledger is not the hash-pinned release")
    model_map={}
    for item in models[1:]:
        value=item["entry_hash"]
        if value in model_map:
            raise EvidenceError("duplicate frozen scorer ledger hash")
        model_map[value]=item
    event_path=root/"data/raw/full_history_c1_b_shadow_event_v1/EVENT_LEDGER.jsonl"
    if not event_path.is_file():
        return {"producer_root":str(root),"events":[],"ledger_entries":[],"by_id":{},"model_map":model_map,
                "event_ledger_sha256":None,"model_ledger_sha256":hash_file(model_path)}
    before=hash_file(event_path)
    entries=chain_ledger(event_path,expected_first="GENESIS")
    after=hash_file(event_path)
    if before!=after:
        raise EvidenceError("#21 event ledger changed during hash-chain verification; retry a stable snapshot")
    genesis=entries[0]
    expectations={
        "freeze_manifest_sha256":hash_file(B_MANIFEST),
        "frozen_model_sha256":frozen["output"]["sha256"],
        "input_schema_sha256":frozen["input_schema"]["sha256"],
        "settlement_window_rules_sha256":hash_file(RULES),
        **{name:hash_file(root/relative) for name,relative in PRODUCER_FILES.items()}
    }
    for field,expected in expectations.items():
        if genesis.get(field)!=expected:
            raise EvidenceError(f"#21 event ledger genesis version drift: {field}")
    by_id={}
    seen_keys=set()
    for row in entries[1:]:
        if row.get("entry_type")!="SHADOW_EVENT":
            raise EvidenceError("unknown #21 producer ledger event type")
        event_id=row.get("event_id")
        key=(row.get("station"),row.get("event_local_date"),row.get("decision_time_utc"))
        if event_id in by_id or key in seen_keys:
            raise EvidenceError("duplicate #21 event or decision key")
        by_id[event_id]=row
        seen_keys.add(key)
    return {"producer_root":str(root),"events":entries[1:],"ledger_entries":entries,
            "by_id":by_id,"model_map":model_map,
            "event_ledger_sha256":after,
            "model_ledger_sha256":hash_file(model_path)}


def accepted_ledger_event(producer_root:Path, event_id:str, manifest_sha:str,
                          input_sha:str, predictions_sha:str, model_ledger_hash:str,
                          *, index:dict|None=None) -> dict:
    index=index or verified_ledger_index(producer_root)
    if index["producer_root"]!=str(producer_root.resolve()):
        raise EvidenceError("cached ledger bound to another producer root")
    frozen=strict_json(B_MANIFEST)
    entry=index["by_id"].get(event_id)
    if entry is None:
        raise EvidenceError("event manifest is not durably accepted in #21 producer ledger")
    if entry.get("entry_type")!="SHADOW_EVENT" or any(
        entry.get(k)!=v for k,v in (
            ("event_manifest_sha256",manifest_sha),("input_sha256",input_sha),
            ("predictions_sha256",predictions_sha),
            ("model_shadow_ledger_entry_hash",model_ledger_hash))
    ):
        raise EvidenceError("producer event ledger and immutable manifest identities differ")
    run=index["model_map"].get(model_ledger_hash)
    if run is None:
        raise EvidenceError("missing matching accepted frozen scorer ledger run")
    if any(run.get(k)!=v for k,v in (
        ("entry_type","SHADOW_RUN"),("input_sha256",input_sha),
        ("predictions_sha256",predictions_sha),
        ("model_sha256",frozen["output"]["sha256"]),
        ("scorer_sha256",frozen["shadow_scorer_sha256"]))):
        raise EvidenceError("model scorer ledger does not match accepted B run")
    return entry


def reconstruct_frozen_centers(row:dict, model:dict, original_pred:dict) -> None:
    station=row["station"]
    frozen=model["stations"][station]
    grid=model["threshold_grid_degf"]
    if grid!=[40,110,1]:
        raise EvidenceError("unexpected frozen threshold grid")
    maximum=float(row["model_input"]["max_temp_so_far_f"])
    base=max(maximum,float(row["model_input"]["consensus_remaining_max_f"]))
    for family,prefix in (("baseline","parent"),("B","b")):
        arm=frozen[family]
        features=np.asarray([float(row["model_input"].get(k)) if row["model_input"].get(k) is not None else float("nan")
                             for k in arm["feature_names"]],dtype=float)
        mdl=arm["ridge_model"]
        z=(np.where(np.isfinite(features),features,np.asarray(mdl["medians"]))-
           np.asarray(mdl["means"]))/np.asarray(mdl["scales"])
        correction=float(np.clip(float(mdl["intercept"])+float(z@np.asarray(mdl["coefficients"])),
                                 -float(model["residual_clip_degf"]),float(model["residual_clip_degf"])))
        location=max(maximum,base+correction)
        if not math.isclose(location,float(original_pred[prefix+"_location_f"]),abs_tol=1e-8,rel_tol=0):
            raise EvidenceError("producer scorer location cannot be reconstructed from frozen model")
        if not math.isclose(correction,float(original_pred[prefix+"_residual_correction_f"]),abs_tol=1e-8,rel_tol=0):
            raise EvidenceError("producer scorer residual correction differs from frozen model")
        if not math.isclose(float(arm["scale_f"]),float(original_pred[prefix+"_scale_f"]),abs_tol=1e-8,rel_tol=0):
            raise EvidenceError("producer scorer used a different frozen uncertainty width")
        survival=parse_survival(original_pred[prefix+"_survival"])
        if not np.allclose(logistic(location,float(arm["scale_f"])),survival,atol=1e-8,rtol=0):
            raise EvidenceError("producer baseline/C1+B probabilities differ from frozen reconstruction")


def load_policy() -> tuple[dict, dict, dict]:
    spec = strict_json(PROTOCOL)
    state = strict_json(STATE)
    rules = strict_json(RULES)
    if spec.get("phase") != "registered_before_live_capture":
        raise EvidenceError("prospective preregistration is not frozen")
    identities = ((STATE, "parent_state_sha256"), (RULES, "settlement_window_rules_sha256"),
                  (B_CONFIG, "frozen_b_config_sha256"))
    for file, key in identities:
        if hash_file(file) != spec[key]:
            raise EvidenceError(f"protected identity changed: {file}")
    if state["registry_sha256"] != spec["parent_registry_sha256"]:
        raise EvidenceError("parent #45 registry identity drift")
    if not set(state["station_time_band_factors"]) == set(STATIONS):
        raise EvidenceError("shadow state station coverage drift")
    if not set(rules["rules"]) == set(STATIONS):
        raise EvidenceError("settlement rules station identity drift")
    if state["earliest_eligible_event_date"] != spec["capture_policy"]["first_eligible_event_date"]:
        raise EvidenceError("shadow policy prospective date changed")
    if state["mode"] != "SHADOW_ONLY_NOT_APPROVED_FOR_LIVE_OR_SETTLEMENT":
        raise EvidenceError("shadow state is not explicitly disabled for live operation")
    return spec, state, rules


def put_immutable(path: Path, document: dict) -> dict:
    """O_EXCL + fsync: never replace an existing evidence record."""
    payload = dict(document)
    payload["record_hash"] = hash_bytes(canonical(payload))
    raw = canonical(payload)
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        with path.open("xb") as f:
            f.write(raw)
            f.flush()
            os.fsync(f.fileno())
    except FileExistsError:
        prior = strict_json(path)
        if canonical(prior) != raw:
            raise EvidenceError(f"immutable evidence collision: {path}")
    return payload


def record_ok(file: Path) -> dict:
    row = strict_json(file)
    digest = row.pop("record_hash", None)
    if hash_bytes(canonical(row)) != digest:
        raise EvidenceError(f"immutable record digest mismatch: {file}")
    row["record_hash"] = digest
    return row


PRODUCER_FILES = {
    "producer_config_sha256": "reports/research/event_driven_c1_b_shadow_producer_v1/config.json",
    "event_schema_sha256": "reports/research/event_driven_c1_b_shadow_producer_v1/EVENT_SCHEMA.json",
    "producer_sha256": "scripts/research/produce_event_driven_c1_b_shadow_v1.py",
    "model_config_sha256": "reports/research/full_history_c1_b_shadow_v1/config.json",
}


def bind_runtime_producer(runtime: Path, producer_root: Path) -> dict:
    """Freeze upstream root even when not a single accepted event exists.

    This is an evidence identity, not a permission to change task #21's input
    pipeline. An outage must not move the start of the prospective horizon.
    """
    spec, _, _ = load_policy()
    root=producer_root.resolve(strict=True)
    verified_frozen_assets(root)
    identities={name:hash_file(root/relative) for name,relative in PRODUCER_FILES.items()}
    if identities["model_config_sha256"] != spec["frozen_b_config_sha256"]:
        raise EvidenceError("producer model config diverged from frozen B")
    binding={
        "schema_version":1,
        "type":"PRODUCER_BINDING",
        "producer_root":str(root),
        "producer_files":identities,
        "model_state_sha256":spec["parent_state_sha256"],
        "frozen_B_manifest_sha256":hash_file(B_MANIFEST),
        "width_protocol_sha256":hash_file(PROTOCOL),
        "event_ledger_relative_path":"data/raw/full_history_c1_b_shadow_event_v1/EVENT_LEDGER.jsonl"
    }
    path=runtime/"control"/"producer_binding.json"
    if path.exists():
        previous=record_ok(path)
        if canonical({k:v for k,v in previous.items() if k!="record_hash"})!=canonical(binding):
            raise EvidenceError("runtime was initialized with another producer or model version")
        return previous
    if (runtime/"predictions").exists() and any((runtime/"predictions").glob("*.json")):
        raise EvidenceError("cannot retrofit unbound historical forecasts without explicit independent migration audit")
    return put_immutable(path,binding)


def load_runtime_producer(runtime: Path) -> Path | None:
    path=runtime/"control"/"producer_binding.json"
    if not path.is_file():
        return None
    record=record_ok(path)
    if record.get("type")!="PRODUCER_BINDING":
        raise EvidenceError("runtime producer binding has wrong record type")
    root=Path(record["producer_root"])
    if not root.is_dir():
        raise EvidenceError("bound producer root no longer exists: cannot verify prospective history")
    spec,_,_=load_policy()
    if record["width_protocol_sha256"]!=hash_file(PROTOCOL) or record["model_state_sha256"]!=spec["parent_state_sha256"]:
        raise EvidenceError("prospective producer binding protocol or calibration version drift")
    if record["frozen_B_manifest_sha256"]!=hash_file(B_MANIFEST):
        raise EvidenceError("frozen B manifest identity drift")
    for name,relative in PRODUCER_FILES.items():
        if hash_file(root/relative)!=record["producer_files"][name]:
            raise EvidenceError(f"producer version drift from frozen runtime binding: {name}")
    return root


def parse_survival(raw: str) -> np.ndarray:
    try:
        arr = np.asarray([float(x) for x in raw.split("|")], dtype=float)
    except (AttributeError, ValueError, TypeError) as exc:
        raise EvidenceError("malformed survival vector") from exc
    if len(arr) != len(GRID) or not np.all(np.isfinite(arr)) or np.any((arr < 0) | (arr > 1)) or np.any(np.diff(arr) > 1e-9):
        raise EvidenceError("forecast survival is not a 71-point monotone distribution")
    return arr


def logistic(location: float, scale: float) -> np.ndarray:
    if not (math.isfinite(location) and math.isfinite(scale) and scale > 0):
        raise EvidenceError("bad C1+B center or scale")
    return 1.0 / (1.0 + np.exp(-np.clip((location - GRID) / scale, -40, 40)))


def verify_receipts(event: dict, producer_root: Path, decision: datetime, frozen_schema:dict) -> None:
    def check_no_outcomes(item, name):
        if isinstance(item, dict):
            for key, child in item.items():
                if any(term in key.lower() for term in FORBIDDEN):
                    raise EvidenceError(f"outcome/market field in forecast payload {name}.{key}")
                check_no_outcomes(child, name + "." + key)
        elif isinstance(item, list):
            for child in item:
                check_no_outcomes(child, name)
    check_no_outcomes(event, "event")
    sources = event.get("source_receipts")
    if not isinstance(sources, list) or not sources:
        raise EvidenceError("no bound source receipts")
    ids = set()
    for receipt in sources:
        if receipt["source_id"] in ids:
            raise EvidenceError("duplicate source receipt")
        ids.add(receipt["source_id"])
        verify_artifact(producer_root, receipt, "source")
        for clock in ("local_receipt_time_utc", "available_time_utc", "observation_time_utc", "forecast_cycle_time_utc"):
            if clock in receipt and receipt[clock] is not None and utc(receipt[clock]) > decision:
                raise EvidenceError(f"{clock} is after decision")
        if "local_receipt_time_utc" not in receipt:
            raise EvidenceError("source has no local receipt")
        if receipt.get("available_time_utc") and utc(receipt["available_time_utc"]) > utc(receipt["local_receipt_time_utc"]):
            raise EvidenceError("source's public availability is after claimed receipt")
        if receipt["source_kind"] == "forecast" and not receipt.get("forecast_cycle_time_utc"):
            raise EvidenceError("forecast cycle time missing")
        if receipt["source_kind"] == "observation" and not receipt.get("observation_time_utc"):
            raise EvidenceError("observation timestamp missing")
    builder = event.get("feature_builder")
    script = verify_artifact(producer_root, builder, "builder")
    if "scripts" not in script.relative_to(producer_root.resolve()).parts:
        raise EvidenceError("unversioned feature builder")
    input_schema = frozen_schema
    model_fields = ["max_temp_so_far_f", "consensus_remaining_max_f",
                    *input_schema["ordered_model_feature_columns"]]
    values=event.get("model_input")
    lineage=event.get("feature_lineage")
    if not isinstance(values,dict) or set(values)!=set(model_fields):
        raise EvidenceError("not the original 29-field frozen C1+B model input")
    if not isinstance(lineage,dict) or set(lineage)!=set(model_fields):
        raise EvidenceError("missing frozen field-by-field source lineage")
    for field in model_fields:
        val=values[field]
        if val is None and field in ("max_temp_so_far_f","consensus_remaining_max_f"):
            raise EvidenceError("required operator input is missing")
        if val is not None and (isinstance(val,bool) or
                                not isinstance(val,(float,int)) or not math.isfinite(float(val))):
            raise EvidenceError("nonfinite or illegal frozen model input")
        refs=lineage[field]
        if not isinstance(refs,list) or not refs or len(refs)!=len(set(refs)) or not set(refs).issubset(ids|{"$event"}):
            raise EvidenceError("unbound source lineage on frozen input")


def check_ready_certificate(path: Path | None, manifest_hash: str,
                            decision: datetime, receipt_identity: str,
                            earliest_possible_ready: datetime,
                            producer_ledger_entry_hash: str) -> dict | None:
    if path is None:
        return None
    cert = strict_json(path)
    required = {"schema_version", "producer_event_manifest_sha256",
                "source_receipts_sha256", "consumer_ready_time_utc",
                "builder_output_verified", "real_source_verified", "verified_by",
                "producer_event_ledger_entry_hash"}
    if set(cert) != required or cert["schema_version"] != 1:
        raise EvidenceError("consumer readiness certificate fields differ from versioned contract")
    if cert["producer_event_manifest_sha256"] != manifest_hash or cert["source_receipts_sha256"] != receipt_identity:
        raise EvidenceError("consumer readiness certificate bound to different source event")
    if cert["producer_event_ledger_entry_hash"] != producer_ledger_entry_hash:
        raise EvidenceError("consumer readiness certificate is not bound to #21 durable event acceptance")
    if cert["builder_output_verified"] is not True or cert["real_source_verified"] is not True:
        raise EvidenceError("source receipt not independently accepted")
    if not isinstance(cert["verified_by"], str) or not cert["verified_by"].strip():
        raise EvidenceError("missing independent readiness reviewer identity")
    consumer_ready=utc(cert["consumer_ready_time_utc"])
    if consumer_ready > decision:
        raise EvidenceError("consumer-ready after decision")
    if consumer_ready < earliest_possible_ready:
        raise EvidenceError("consumer-ready predates source receipt, forecast cycle, or observation time")
    return {"path": str(path.resolve()), "sha256": hash_file(path),
            "consumer_ready_time_utc": cert["consumer_ready_time_utc"],
            "reviewer_claim": cert["verified_by"]}


def event_key(station: str, event_date: str, decision: str) -> str:
    if station not in STATIONS:
        raise EvidenceError("unknown station")
    date.fromisoformat(event_date)
    utc(decision)
    return hash_bytes(canonical([station, event_date, timestamp(utc(decision))]))


def snapshot_state(runtime: Path) -> str:
    _, _, _ = load_policy()
    digest = hash_file(STATE)
    dst = runtime / "calibration_state" / f"{digest}.json"
    dst.parent.mkdir(parents=True, exist_ok=True)
    try:
        with dst.open("xb") as out:
            out.write(STATE.read_bytes()); out.flush(); os.fsync(out.fileno())
    except FileExistsError:
        if hash_file(dst) != digest:
            raise EvidenceError("stored calibration state was modified")
    return digest


def capture(producer_root: Path, manifest_path: Path, runtime: Path,
            *, mode: str = "live", ready_cert: Path | None = None,
            now: datetime | None = None, _verified_index: dict | None = None) -> dict:
    spec, state, rules = load_policy()
    producer_root = producer_root.resolve()
    manifest_path = manifest_path.resolve()
    if not manifest_path.is_relative_to(producer_root):
        raise EvidenceError("producer manifest is outside producer root")
    if not manifest_path.as_posix().replace("\\", "/").endswith(".json"):
        raise EvidenceError("producer manifest must be JSON")
    if not mode in ("live", "replay", "late_recovery"):
        raise EvidenceError("invalid capture mode")
    model,frozen_schema=verified_frozen_assets(producer_root)
    manifest = strict_json(manifest_path)
    if manifest.get("status") != "SHADOW_EVENT_ACCEPTED" or manifest.get("schema_version") != 1:
        raise EvidenceError("not a #21 accepted event manifest")
    if manifest.get("experiment_id") != "event_driven_c1_b_shadow_producer_v1":
        raise EvidenceError("accepted event is from an unexpected producer protocol")
    if manifest.get("labels_or_market_data_read") is not False or manifest.get("fit_performed") is not False:
        raise EvidenceError("accepted B prediction is not frozen/no-label")
    manifest_hash = hash_file(manifest_path)
    original_path=within(producer_root,manifest["event_json_path"])
    if not original_path.is_file():
        raise EvidenceError("original accepted event JSON missing")
    event=verify_artifact(producer_root, {
        "path":manifest["event_json_path"], "bytes":original_path.stat().st_size,
        "sha256":manifest["event_json_sha256"]
    }, "accepted event JSON")
    original = strict_json(event)
    if original.get("event_id") != manifest["event_id"]:
        raise EvidenceError("event manifest and original ID differ")
    if hash_bytes(canonical({k:v for k,v in original.items() if k != "event_id"})) != original["event_id"]:
        raise EvidenceError("original accepted event hash cannot be reconstructed")
    key = manifest.get("decision_key", {})
    for field in ("station", "event_local_date", "decision_time_utc"):
        if field=="decision_time_utc":
            same=(timestamp(utc(key[field]))==timestamp(utc(original[field])))
        else:
            same=(key.get(field)==original.get(field))
        if not same:
            raise EvidenceError(f"manifest decision key mismatch: {field}")
    if manifest["source_receipts"] != original["source_receipts"] or manifest["feature_builder"] != original["feature_builder"]:
        raise EvidenceError("producer manifest source lineage diverged from the original event")
    decision = utc(key["decision_time_utc"])
    if key["station"] not in STATIONS:
        raise EvidenceError("unsupported station")
    fixed_offset = rules["rules"][key["station"]]["standard_utc_offset_minutes"]
    fixed_day = (decision + timedelta(minutes=fixed_offset)).date().isoformat()
    if fixed_day != key["event_local_date"]:
        raise EvidenceError("accepted producer date is not fixed Local Standard Time")
    if key["event_local_date"] < spec["capture_policy"]["first_eligible_event_date"]:
        raise EvidenceError("event before frozen B prospective boundary")
    verify_receipts(original, producer_root, decision, frozen_schema)
    if original.get("model_id") != "full_history_c1_b_shadow_v1":
        raise EvidenceError("wrong model identity")
    model_input_file = verify_artifact(producer_root, manifest["canonical_model_input"], "frozen model input")
    expected_fields = ["station","event_local_date","decision_time_utc","max_temp_so_far_f",
                       "consensus_remaining_max_f",
                       *frozen_schema["ordered_model_feature_columns"]]
    with model_input_file.open("r",encoding="utf-8",newline="") as f:
        reader=csv.DictReader(f)
        if reader.fieldnames!=expected_fields:
            raise EvidenceError("frozen model input column order or feature family differs")
        input_rows=list(reader)
    if len(input_rows)!=1 or input_rows[0]["station"]!=key["station"] or input_rows[0]["event_local_date"]!=key["event_local_date"] or timestamp(utc(input_rows[0]["decision_time_utc"]))!=timestamp(utc(key["decision_time_utc"])):
        raise EvidenceError("frozen model CSV is not the accepted event's model input")
    for field in expected_fields[3:]:
        val=original["model_input"][field]
        got=input_rows[0][field]
        if val is None:
            if got!="": raise EvidenceError("frozen CSV changed missingness")
        elif got=="" or not math.isclose(float(got),float(val),abs_tol=1e-10,rel_tol=1e-12):
            raise EvidenceError("frozen CSV input disagrees with accepted source model value")
    verify_artifact(producer_root, manifest["shadow_batch_manifest"], "frozen scorer batch manifest")
    scored_file = verify_artifact(producer_root, manifest["prediction_distribution"], "frozen B distribution")
    frozen = strict_json(B_MANIFEST)
    if manifest["frozen_model_sha256"] != frozen["output"]["sha256"]:
        raise EvidenceError("producer scored a different B model")
    if manifest["frozen_scorer_sha256"]!=frozen["shadow_scorer_sha256"]:
        raise EvidenceError("producer used a different scorer implementation")
    if manifest["freeze_manifest_sha256"] != hash_file(B_MANIFEST):
        raise EvidenceError("producer B freeze identity differs")
    if manifest["settlement_window_rules_sha256"] != spec["settlement_window_rules_sha256"]:
        raise EvidenceError("producer climate day version differs")
    batch = strict_json(within(producer_root, manifest["shadow_batch_manifest"]["path"]))
    if (batch["predictions"]["sha256"] != manifest["prediction_distribution"]["sha256"]
        or batch.get("input",{}).get("sha256") != manifest["canonical_model_input"]["sha256"]
        or batch.get("scorer_sha256")!=frozen["shadow_scorer_sha256"]
        or batch.get("frozen_model_sha256")!=frozen["output"]["sha256"]
        or batch.get("rows")!=1 or batch.get("unique_keys")!=1
        or batch.get("fit_performed") is not False or batch.get("labels_or_market_data_read") is not False):
        raise EvidenceError("frozen scorer batch and event manifest disagree")
    producer_entry=accepted_ledger_event(producer_root, manifest["event_id"],manifest_hash,
         manifest["canonical_model_input"]["sha256"],
         manifest["prediction_distribution"]["sha256"],
         manifest["model_shadow_ledger_entry_hash"],index=_verified_index)
    with gzip.open(scored_file, "rt", encoding="utf-8", newline="") as f:
        pred = list(csv.DictReader(f))
    if len(pred) != 1:
        raise EvidenceError("expected one frozen B event row")
    original_pred = pred[0]
    for field in ("station", "event_local_date", "decision_time_utc"):
        if field=="decision_time_utc":
            same=timestamp(utc(original_pred[field]))==timestamp(utc(key[field]))
        else:
            same=original_pred[field]==key[field]
        if not same:
            raise EvidenceError("frozen scorer prediction key mismatch")
    reconstruct_frozen_centers(original,model,original_pred)
    b_loc = float(original_pred["b_location_f"])
    b_scale = float(original_pred["b_scale_f"])
    base = parse_survival(original_pred["b_survival"])
    if not np.allclose(logistic(b_loc,b_scale), base, rtol=0, atol=1e-8):
        raise EvidenceError("scored C1+B survival does not match frozen B location and scale")
    parse_survival(original_pred["parent_survival"])

    source_identity = hash_bytes(canonical(original["source_receipts"]))
    arrival_times=[]
    for receipt in original["source_receipts"]:
        for field in ("local_receipt_time_utc","available_time_utc", "forecast_cycle_time_utc", "observation_time_utc"):
            if receipt.get(field):
                arrival_times.append(utc(receipt[field]))
    readiness = check_ready_certificate(ready_cert, manifest_hash, decision,
                                        source_identity, max(arrival_times),
                                        producer_entry["entry_hash"])
    externally_fixed_clock = now is not None
    now = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    # A committed prediction is authoritative across restarts. Recompute all
    # producer/source/model identities first, but do not apply today's
    # one-hour live capture deadline to a byte-identical historical record.
    # A certificate arriving later cannot retroactively upgrade readiness.
    keyhash = event_key(key["station"], key["event_local_date"], key["decision_time_utc"])
    target = runtime / "predictions" / f"{keyhash}.json"
    if target.exists():
        old = record_ok(target)
        if (old["event_id"] != manifest["event_id"] or
            old["producer_manifest_sha256"] != manifest_hash or
            old["producer_event_ledger_entry_hash"] != producer_entry["entry_hash"] or
            old["producer_prediction_sha256"] != manifest["prediction_distribution"]["sha256"] or
            old["model_input_sha256"] != manifest["canonical_model_input"]["sha256"] or
            old["candidate_state_sha256"] != spec["parent_state_sha256"] or
            old["width_protocol_sha256"] != hash_file(PROTOCOL)):
            raise EvidenceError("existing immutable forecast differs from verified producer identity")
        if readiness and (not old["readiness_certificate"] or
                          old["readiness_certificate"]["sha256"] != readiness["sha256"]):
            raise EvidenceError("cannot retroactively add or change an as-of readiness certificate")
        if hash_file(runtime / "calibration_state" / f"{old['candidate_state_sha256']}.json") != old["candidate_state_sha256"]:
            raise EvidenceError("persisted frozen calibration state changed")
        return old
    if now < decision - timedelta(seconds=spec["capture_policy"]["maximum_future_clock_skew_seconds"]):
        raise EvidenceError("event decision is in the future")
    lag = (now - decision).total_seconds()
    if mode == "live" and (lag < 0 or lag > spec["capture_policy"]["maximum_live_capture_delay_seconds"]):
        raise EvidenceError("live capture is stale; use permanently labeled replay diagnostic")
    state_hash = snapshot_state(runtime)
    if state_hash != spec["parent_state_sha256"]:
        raise EvidenceError("mutable width state used")
    try:
        from zoneinfo import ZoneInfo
        civil = decision.astimezone(ZoneInfo(rules["rules"][key["station"]]["civil_timezone"]))
        minutes = civil.hour*60 + civil.minute
        if 300 <= minutes <= 1140 and minutes % 15 == 0 and civil.date().isoformat() == key["event_local_date"]:
            band = "0" if minutes < 600 else "1" if minutes < 900 else "2"
            factor = float(state["station_time_band_factors"][key["station"]][band])
            candidate = logistic(b_loc,b_scale*factor)
            candidate_status = "SUPPORTED"
        else:
            candidate_status, factor, candidate = "OUT_OF_SUPPORT", None, None
            band = None
    except KeyError as exc:
        raise EvidenceError("frozen width factor absent") from exc
    if not externally_fixed_clock:
        # Compute the evidence timestamp at the END of expensive hash/ledger
        # verification, not at the beginning of a long producer scan. Never
        # backdate a forecast to a prior supervisor tick.
        now=datetime.now(timezone.utc)
        if mode=="live" and not (
            decision<=now<=decision+timedelta(
                seconds=spec["capture_policy"]["maximum_live_capture_delay_seconds"])
        ):
            raise EvidenceError("live capture exceeded the as-of deadline before immutable write")
    entry = {
        "schema_version":1, "type":"PAIR_PREDICTION", "event_id":manifest["event_id"],
        "station":key["station"],"event_local_date":key["event_local_date"],
        "decision_time_utc":timestamp(decision), "captured_at_utc":timestamp(now),
        "mode":{"live":"LIVE_AT_CAPTURE", "replay":"REPLAY_DIAGNOSTIC",
                "late_recovery":"LATE_RECOVERY_DIAGNOSTIC"}[mode],
        "fresh_source_ready_claimed":bool(readiness is not None and mode=="live"),
        "readiness_certificate":readiness,
        "producer_root":str(producer_root), "producer_manifest_path":str(manifest_path),
        "producer_manifest_sha256":manifest_hash,
        "source_receipts_sha256":source_identity,
        "producer_model_sha256":manifest["frozen_model_sha256"],
        "producer_scorer_sha256":manifest["frozen_scorer_sha256"],
        "producer_prediction_sha256":manifest["prediction_distribution"]["sha256"],
        "producer_event_ledger_entry_hash":producer_entry["entry_hash"],
        "model_input_sha256":manifest["canonical_model_input"]["sha256"],
        "candidate_state_sha256":state_hash, "width_protocol_sha256":hash_file(PROTOCOL),
        "decision_civil_local":civil.isoformat(),
        "band":band,"candidate_status":candidate_status,
        "b_location_f":b_loc,"b_scale_f":b_scale,
        "b_survival":[float(x) for x in base],
        "c1_survival":[float(x) for x in parse_survival(original_pred["parent_survival"])],
        "candidate_multiplier":factor,
        "candidate_scale_f":None if factor is None else b_scale*factor,
        "candidate_survival":None if candidate is None else [float(x) for x in candidate],
        "no_outcomes_or_market_used":True
    }
    if not externally_fixed_clock:
        actual_write_time=datetime.now(timezone.utc)
        if mode=="live" and actual_write_time>decision+timedelta(
                seconds=spec["capture_policy"]["maximum_live_capture_delay_seconds"]):
            raise EvidenceError("live capture became stale before fsynced forecast record")
        entry["captured_at_utc"]=timestamp(actual_write_time)
    return put_immutable(target,entry)


def ingest_outcome(certificate_path: Path, source_root: Path, runtime: Path, *,
                   mode: str = "live", now: datetime | None = None) -> dict:
    spec, _, rules = load_policy()
    if mode not in ("live","replay"):
        raise EvidenceError("bad label ingest mode")
    source_root = source_root.resolve()
    certificate = strict_json(certificate_path)
    fields = {"schema_version","station","event_local_date","label_f","label_kind",
              "source_artifact_path","source_artifact_bytes","source_artifact_sha256",
              "first_public_time_utc","source_received_time_utc","source_product",
              "source_version","measurement_operator","source_final",
              "rules_sha256","independent_verifier",
              "operator_proof_path","operator_proof_bytes","operator_proof_sha256"}
    if set(certificate) != fields or certificate["schema_version"] != 1:
        raise EvidenceError("outcome certificate does not match frozen contract")
    station = certificate["station"]
    if station not in STATIONS:
        raise EvidenceError("unsupported source-label station")
    event_date = date.fromisoformat(certificate["event_local_date"])
    if certificate["event_local_date"] < spec["capture_policy"]["first_eligible_event_date"]:
        raise EvidenceError("outcome predates prospective boundary")
    if certificate["rules_sha256"] != spec["settlement_window_rules_sha256"]:
        raise EvidenceError("label climate-day rule identity mismatch")
    if certificate["label_kind"] not in ("EXACT_SETTLEMENT","ACIS_PROXY"):
        raise EvidenceError("unsupported label source class")
    if not certificate["source_final"]:
        raise EvidenceError("nonfinal label cannot enter scored label store")
    if not isinstance(certificate["independent_verifier"], str) or not certificate["independent_verifier"].strip():
        raise EvidenceError("no label reviewer identity")
    label = float(certificate["label_f"])
    if not math.isfinite(label) or label < -80 or label > 160:
        raise EvidenceError("invalid Fahrenheit high label")
    if certificate["label_kind"] == "EXACT_SETTLEMENT":
        if certificate["source_product"] != rules["rules"][station]["settlement_product"]:
            raise EvidenceError("final label product does not match station settlement policy")
        if certificate["measurement_operator"] != "ASOS_CLI_DAILY_MAX":
            raise EvidenceError("unverified exact-settlement measurement operator")
    elif certificate["measurement_operator"] != "ACIS_DAILY_MAX_PROXY":
        raise EvidenceError("ACIS proxy cannot claim the exact settlement operator")
    src = verify_artifact(source_root, {
        "path":certificate["source_artifact_path"],
        "bytes":certificate["source_artifact_bytes"],
        "sha256":certificate["source_artifact_sha256"]
    }, "label source")
    # A SHA of arbitrary bytes is insufficient to bind label_f to the source.
    # Require a machine-readable extracted source record that reproduces all
    # label/availability/version fields, and itself binds original raw bytes.
    parsed=strict_json(src)
    raw_fields={"schema_version","station","event_local_date","label_f","label_kind",
                "first_public_time_utc","source_received_time_utc","source_product",
                "source_version","measurement_operator","source_final","raw_source"}
    if set(parsed)!=raw_fields or parsed["schema_version"]!=1:
        raise EvidenceError("normalized source-extraction schema incomplete")
    for field in raw_fields-{"raw_source","schema_version"}:
        if parsed[field]!=certificate[field]:
            raise EvidenceError(f"outcome value/clock/product not derived from normalized source: {field}")
    original_raw=verify_artifact(source_root,parsed["raw_source"],"underlying raw outcome")
    proof_ref=None
    if certificate["label_kind"]=="EXACT_SETTLEMENT":
        proof=verify_artifact(source_root,{
            "path":certificate["operator_proof_path"],
            "bytes":certificate["operator_proof_bytes"],
            "sha256":certificate["operator_proof_sha256"]
        },"operator/revision proof")
        details=strict_json(proof)
        required={"schema_version","station","event_local_date","source_product",
                  "source_version","measurement_operator","rules_sha256",
                  "parsed_source_sha256","raw_source_sha256",
                  "revision_policy","revision_evidence"}
        if set(details)!=required or details["schema_version"]!=1:
            raise EvidenceError("exact-settlement operator proof schema incomplete")
        for field in ("station","event_local_date","source_product","source_version",
                      "measurement_operator","rules_sha256"):
            if details[field]!=certificate[field]:
                raise EvidenceError(f"operator proof disagrees with label field {field}")
        if (details["parsed_source_sha256"]!=hash_file(src)
            or details["raw_source_sha256"]!=hash_file(original_raw)
            or details["revision_policy"]!="FINAL_VERSION_BOUND"):
            raise EvidenceError("exact source's bound revision identity unresolved")
        revision=verify_artifact(source_root,details["revision_evidence"],"revision evidence")
        proof_ref={"path":str(proof),"sha256":hash_file(proof),
                   "revision_evidence_path":str(revision),
                   "revision_evidence_sha256":hash_file(revision)}
    elif any(certificate[x] is not None for x in (
            "operator_proof_path","operator_proof_bytes","operator_proof_sha256")):
        raise EvidenceError("ACIS proxy cannot supply exact settlement proof")
    first = utc(certificate["first_public_time_utc"])
    receipt = utc(certificate["source_received_time_utc"])
    now = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    if first > receipt or receipt > now:
        raise EvidenceError("outcome source-publication/receipt chronology invalid")
    offset=rules["rules"][station]["standard_utc_offset_minutes"]
    # A day ends at local standard midnight of the next local date, not IANA DST midnight.
    end_utc=datetime.combine(event_date+timedelta(days=1),datetime.min.time(),timezone.utc)-timedelta(minutes=offset)
    if first < end_utc:
        raise EvidenceError("label allegedly published before full fixed-LST climate day finished")
    record = {
        "schema_version":1,"type":"OUTCOME_CERTIFICATE",
        "station":station,"event_local_date":event_date.isoformat(),
        "label_f":label,"label_kind":certificate["label_kind"],
        "measurement_operator":certificate["measurement_operator"],
        "source_product":certificate["source_product"],
        "source_version":str(certificate["source_version"]),
        "source_final":True,
        "source_artifact_path":str(src),"source_artifact_sha256":hash_file(src),
        "original_raw_source_path":str(original_raw),
        "original_raw_source_sha256":hash_file(original_raw),
        "operator_proof":proof_ref,
        "certificate_path":str(certificate_path.resolve()),"certificate_sha256":hash_file(certificate_path),
        "first_public_time_utc":timestamp(first),"source_received_time_utc":timestamp(receipt),
        "ingested_at_utc":timestamp(now),"mode":"LIVE_LABEL_RECEIPT" if mode=="live" else "REPLAY_DIAGNOSTIC",
        "independent_verifier_claim":certificate["independent_verifier"],
        "settlement_rules_sha256":certificate["rules_sha256"]
    }
    label_id = hash_bytes(canonical([station, event_date.isoformat(), record["label_kind"], record["source_version"]]))
    target = runtime / "outcomes" / f"{label_id}.json"
    if target.exists():
        old = record_ok(target)
        if old["certificate_sha256"] != record["certificate_sha256"]:
            raise EvidenceError("outcome revision or conflict: store a new explicit source version; never overwrite")
        return old
    return put_immutable(target,record)


def load_records(runtime: Path, category: str) -> list[dict]:
    base = runtime / category
    if not base.exists():
        return []
    items=[]
    for p in sorted(base.glob("*.json")):
        row=record_ok(p)
        if category=="predictions":
            if p.stem != event_key(row["station"],row["event_local_date"],row["decision_time_utc"]):
                raise EvidenceError("prediction file key does not match its content")
            if row["candidate_state_sha256"] != hash_file(runtime/"calibration_state"/f"{row['candidate_state_sha256']}.json"):
                raise EvidenceError("captured state snapshot mutated")
            b=logistic(float(row["b_location_f"]),float(row["b_scale_f"]))
            # The accepted #21 CSV encodes 71 survival points at finite decimal
            # precision. Verify to its existing 1e-8 production contract.
            if not np.allclose(b,row["b_survival"],atol=1e-8,rtol=0):
                raise EvidenceError("stored baseline probability mutation")
            if row["candidate_status"]=="SUPPORTED":
                s=logistic(float(row["b_location_f"]),float(row["candidate_scale_f"]))
                if not np.allclose(s,row["candidate_survival"],atol=1e-12,rtol=0):
                    raise EvidenceError("stored candidate probability mutation")
        items.append(row)
    return items
