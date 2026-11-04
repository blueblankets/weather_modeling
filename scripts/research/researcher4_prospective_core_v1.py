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
DEFAULT_RUNTIME = ROOT / "data/raw/researcher4_width_prospective_v1"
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


def verify_receipts(event: dict, producer_root: Path, decision: datetime) -> None:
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
    input_schema = strict_json(INPUT_SCHEMA)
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
                            earliest_possible_ready: datetime) -> dict | None:
    if path is None:
        return None
    cert = strict_json(path)
    required = {"schema_version", "producer_event_manifest_sha256",
                "source_receipts_sha256", "consumer_ready_time_utc",
                "builder_output_verified", "real_source_verified", "verified_by"}
    if set(cert) != required or cert["schema_version"] != 1:
        raise EvidenceError("consumer readiness certificate fields differ from versioned contract")
    if cert["producer_event_manifest_sha256"] != manifest_hash or cert["source_receipts_sha256"] != receipt_identity:
        raise EvidenceError("consumer readiness certificate bound to different source event")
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
            now: datetime | None = None) -> dict:
    spec, state, rules = load_policy()
    producer_root = producer_root.resolve()
    manifest_path = manifest_path.resolve()
    if not manifest_path.is_relative_to(producer_root):
        raise EvidenceError("producer manifest is outside producer root")
    if not manifest_path.as_posix().replace("\\", "/").endswith(".json"):
        raise EvidenceError("producer manifest must be JSON")
    if not mode in ("live", "replay"):
        raise EvidenceError("invalid capture mode")
    manifest = strict_json(manifest_path)
    if manifest.get("status") != "SHADOW_EVENT_ACCEPTED" or manifest.get("schema_version") != 1:
        raise EvidenceError("not a #21 accepted event manifest")
    if manifest.get("labels_or_market_data_read") is not False or manifest.get("fit_performed") is not False:
        raise EvidenceError("accepted B prediction is not frozen/no-label")
    manifest_hash = hash_file(manifest_path)
    event = verify_artifact(producer_root, {"path":manifest["event_json_path"], "bytes": within(producer_root, manifest["event_json_path"]).stat().st_size, "sha256":manifest["event_json_sha256"]}, "accepted event JSON")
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
    verify_receipts(original, producer_root, decision)
    if original.get("model_id") != "full_history_c1_b_shadow_v1":
        raise EvidenceError("wrong model identity")
    model_input_file = verify_artifact(producer_root, manifest["canonical_model_input"], "frozen model input")
    expected_fields = ["station","event_local_date","decision_time_utc","max_temp_so_far_f",
                       "consensus_remaining_max_f",
                       *strict_json(INPUT_SCHEMA)["ordered_model_feature_columns"]]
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
    if manifest["freeze_manifest_sha256"] != hash_file(B_MANIFEST):
        raise EvidenceError("producer B freeze identity differs")
    if manifest["settlement_window_rules_sha256"] != spec["settlement_window_rules_sha256"]:
        raise EvidenceError("producer climate day version differs")
    batch = strict_json(within(producer_root, manifest["shadow_batch_manifest"]["path"]))
    if batch["predictions"]["sha256"] != manifest["prediction_distribution"]["sha256"]:
        raise EvidenceError("frozen scorer batch and event manifest disagree")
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
                                        source_identity, max(arrival_times))
    now = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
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
    entry = {
        "schema_version":1, "type":"PAIR_PREDICTION", "event_id":manifest["event_id"],
        "station":key["station"],"event_local_date":key["event_local_date"],
        "decision_time_utc":timestamp(decision), "captured_at_utc":timestamp(now),
        "mode":"LIVE_AT_CAPTURE" if mode=="live" else "REPLAY_DIAGNOSTIC",
        "fresh_source_ready_claimed":bool(readiness is not None and mode=="live"),
        "readiness_certificate":readiness,
        "producer_root":str(producer_root), "producer_manifest_path":str(manifest_path),
        "producer_manifest_sha256":manifest_hash,
        "source_receipts_sha256":source_identity,
        "producer_model_sha256":manifest["frozen_model_sha256"],
        "producer_scorer_sha256":manifest["frozen_scorer_sha256"],
        "producer_prediction_sha256":manifest["prediction_distribution"]["sha256"],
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
    keyhash = event_key(entry["station"],entry["event_local_date"],entry["decision_time_utc"])
    target = runtime / "predictions" / f"{keyhash}.json"
    if target.exists():
        old = record_ok(target)
        if old["event_id"] != entry["event_id"] or old["producer_manifest_sha256"] != manifest_hash:
            raise EvidenceError("different accepted event already owns the same immutable decision key")
        if old["candidate_state_sha256"] != state_hash or old["width_protocol_sha256"] != hash_file(PROTOCOL):
            raise EvidenceError("repeat event tries to change its frozen prediction policy")
        return old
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
              "rules_sha256","independent_verifier"}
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
