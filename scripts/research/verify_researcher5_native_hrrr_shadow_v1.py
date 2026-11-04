"""READ-ONLY #21 native accepted-event to experimental #51 A/B shadow bridge.

Does NOT alter #21, #11, #47, operational B, any event ledger, or any fitted
weather model. Source signatures and collector receipt authenticity remain
upstream duties. Do not treat a synthetic/internally consistent event as an
independently accepted producer update or fresh model confirmation.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np

import score_full_history_c1_b_shadow_v1 as original_b_scorer
import score_researcher5_hrrr_path_shadow_v1 as shadow
from recover_researcher5_frozen_source_v1 import ROOT
from freeze_researcher5_hrrr_path_shadow_v1 import sha as file_sha
from score_researcher5_hrrr_path_gate_v1 import feature_row


CONTRACT = "NATIVE_21_LEDGER_ATTESTED_A_PROOF_NOT_CERTIFIED_V2"
ORIGINAL_INPUTS = ("max_temp_so_far_f", "consensus_remaining_max_f")
A_FIELDS = ["hrrr_path_peak_lead_minutes", "hrrr_path_end_minus_peak_f",
            "hrrr_path_next3h_change_f", "hrrr_path_next3h_range_f"]
NO_SOURCE = "no_hrrr_source"
OTHER_MISSING = {"path_derivation_failed", "path_not_ready", "source_path_not_covered"}


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def canonical(value) -> bytes:
    return (json.dumps(value, ensure_ascii=False, sort_keys=True,
                       separators=(",", ":"), allow_nan=False) + "\n").encode("utf-8")


def strict_json(path: Path):
    def object_unique(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise RuntimeError(f"duplicate JSON key in source: {key}")
            result[key] = value
        return result
    return json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=object_unique,
                      parse_constant=lambda x: (_ for _ in ()).throw(ValueError(f"nonfinite JSON constant: {x}")))


def project_file(producer_root: Path, text: str) -> Path:
    if not isinstance(text, str) or not text or Path(text).is_absolute() or ".." in Path(text).parts:
        raise RuntimeError("source file must be a safe project-relative path")
    root = producer_root.resolve()
    p = (root / text).resolve()
    if not p.is_relative_to(root) or not p.is_file():
        raise RuntimeError("source file outside native producer repository or absent")
    return p


def require_file_ref(root: Path, ref: dict, prefix: str):
    if not isinstance(ref, dict) or not isinstance(ref.get("artifact_bytes"), int) or isinstance(ref["artifact_bytes"], bool):
        raise RuntimeError(f"invalid {prefix} artifact size")
    p = project_file(root, ref.get("artifact_path"))
    if p.stat().st_size != ref["artifact_bytes"] or file_sha(p) != ref.get("artifact_sha256"):
        raise RuntimeError(f"{prefix} artifact bytes or hash mismatch")
    return p


def parse_time(text: str):
    if not isinstance(text, str):
        raise RuntimeError("time is required")
    try:
        d = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError as exc:
        raise RuntimeError("invalid UTC timestamp") from exc
    if d.tzinfo is None or d.utcoffset() != timedelta(0):
        raise RuntimeError("native event/receipt timestamps must be explicit UTC")
    return d.astimezone(timezone.utc)


def ledger_hash(entry: dict) -> str:
    return digest(canonical({k: v for k, v in entry.items() if k != "entry_hash"}))


def read_hash_chain(path: Path, first_type: str) -> list[dict]:
    """Read a complete append-only JSONL chain and reject forks/replays."""
    if not path.is_file():
        raise RuntimeError(f"required #21 ledger absent: {path}")
    entries = []
    previous = None
    seen_hashes = set()
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError as exc:
        raise RuntimeError("cannot read #21 ledger") from exc
    for sequence, line in enumerate(lines):
        if not line.strip():
            continue
        try:
            entry = json.loads(line, object_pairs_hook=lambda pairs: _unique_object(pairs))
        except (json.JSONDecodeError, ValueError) as exc:
            raise RuntimeError("malformed #21 ledger JSON") from exc
        if not isinstance(entry, dict) or entry.get("sequence") != len(entries):
            raise RuntimeError("#21 ledger sequence is not append-only")
        if entry.get("previous_hash") != previous or entry.get("entry_hash") != ledger_hash(entry):
            raise RuntimeError("#21 ledger hash-chain mismatch")
        if entry["entry_hash"] in seen_hashes:
            raise RuntimeError("#21 ledger replayed an existing entry hash")
        if not entries and entry.get("entry_type") != first_type:
            raise RuntimeError("#21 ledger genesis type mismatch")
        seen_hashes.add(entry["entry_hash"])
        entries.append(entry)
        previous = entry["entry_hash"]
    if not entries:
        raise RuntimeError("required #21 ledger is empty")
    return entries


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate JSON key in ledger: {key}")
        result[key] = value
    return result


def attest_native_acceptance(manifest_path: Path, producer_root: Path, native: dict) -> dict:
    """Cryptographically bind a manifest to #21's event and frozen-model ledgers.

    This proves repository-local durable acceptance/byte identity only. It does
    not authenticate the external source, receipt wall clock, or raw->feature
    computation asserted by the accepted event.
    """
    root = producer_root.resolve()
    config_path = project_file(root, "reports/research/event_driven_c1_b_shadow_producer_v1/config.json")
    config = strict_json(config_path)
    if config.get("experiment_id") != "event_driven_c1_b_shadow_producer_v1":
        raise RuntimeError("unexpected #21 producer identity")
    expected_manifest = project_file(root, config["event_manifests"] + "/" + native["event_id"] + ".json")
    if manifest_path.resolve() != expected_manifest.resolve():
        raise RuntimeError("declared accepted manifest is not at #21's canonical manifest path")
    if native.get("experiment_id") != config["experiment_id"]:
        raise RuntimeError("accepted manifest experiment identity differs from #21")

    schema_path = project_file(root, config["event_schema_path"])
    model_config_path = project_file(root, config["model_config_path"])
    model_config = strict_json(model_config_path)
    freeze_path = project_file(root, model_config["outputs"]["freeze_manifest"])
    freeze = strict_json(freeze_path)
    scorer_path = project_file(root, "scripts/research/score_full_history_c1_b_shadow_v1.py")
    producer_path = project_file(root, "scripts/research/produce_event_driven_c1_b_shadow_v1.py")
    rules_path = project_file(root, config["settlement_window_rules_path"])
    if (file_sha(freeze_path) != config["freeze_manifest_sha256"] or
            file_sha(rules_path) != config["settlement_window_rules_sha256"] or
            file_sha(model_config_path) != freeze["config_sha256"] or
            file_sha(scorer_path) != freeze["shadow_scorer_sha256"]):
        raise RuntimeError("#21 producer/frozen model identity drift")
    manifest_identity = {
        "producer_config_sha256": file_sha(config_path),
        "event_schema_sha256": file_sha(schema_path),
        "producer_sha256": file_sha(producer_path),
        "model_config_sha256": file_sha(model_config_path),
        "freeze_manifest_sha256": file_sha(freeze_path),
        "settlement_window_rules_sha256": file_sha(rules_path),
        "frozen_model_sha256": freeze["output"]["sha256"],
        "frozen_scorer_sha256": freeze["shadow_scorer_sha256"],
    }
    if any(native.get(k) != v for k, v in manifest_identity.items()):
        raise RuntimeError("accepted manifest producer/model identities drifted")
    for key in ("canonical_model_input", "shadow_batch_manifest", "prediction_distribution"):
        ref = native.get(key)
        if not isinstance(ref, dict) or set(ref) != {"path", "bytes", "sha256"}:
            raise RuntimeError(f"accepted manifest {key} reference malformed")
        path = project_file(root, ref["path"])
        if path.stat().st_size != ref["bytes"] or file_sha(path) != ref["sha256"]:
            raise RuntimeError(f"accepted manifest {key} artifact changed")
    batch = strict_json(project_file(root, native["shadow_batch_manifest"]["path"]))
    if (batch.get("input", {}).get("sha256") != native["canonical_model_input"]["sha256"] or
            batch.get("predictions", {}).get("sha256") != native["prediction_distribution"]["sha256"] or
            batch.get("frozen_model_sha256") != freeze["output"]["sha256"] or
            batch.get("scorer_sha256") != freeze["shadow_scorer_sha256"] or
            batch.get("rows") != 1 or batch.get("unique_keys") != 1 or
            batch.get("fit_performed") is not False or batch.get("labels_or_market_data_read") is not False):
        raise RuntimeError("accepted scorer batch is not the frozen one-row B run")

    event_ledger_path = project_file(root, config["event_ledger"])
    event_entries = read_hash_chain(event_ledger_path, "GENESIS")
    genesis_expected = {
        "producer_config_sha256": file_sha(config_path),
        "event_schema_sha256": file_sha(schema_path),
        "producer_sha256": file_sha(producer_path),
        "model_config_sha256": file_sha(model_config_path),
        "freeze_manifest_sha256": file_sha(freeze_path),
        "frozen_model_sha256": freeze["output"]["sha256"],
        "input_schema_sha256": freeze["input_schema"]["sha256"],
        "settlement_window_rules_sha256": file_sha(rules_path),
    }
    if any(event_entries[0].get(k) != v for k, v in genesis_expected.items()):
        raise RuntimeError("#21 event ledger genesis is bound to different code/model bytes")
    matches = [e for e in event_entries[1:] if e.get("event_id") == native["event_id"]]
    if len(matches) != 1:
        raise RuntimeError("declared manifest is not uniquely durably accepted in #21 event ledger")
    accepted = matches[0]
    manifest_sha = file_sha(manifest_path)
    required_event = {
        "entry_type": "SHADOW_EVENT",
        "event_hash": native["event_id"],
        "event_manifest_sha256": manifest_sha,
        "input_sha256": native["canonical_model_input"]["sha256"],
        "predictions_sha256": native["prediction_distribution"]["sha256"],
        "model_shadow_ledger_entry_hash": native["model_shadow_ledger_entry_hash"],
    }
    if any(accepted.get(k) != v for k, v in required_event.items()):
        raise RuntimeError("#21 event ledger acceptance identities differ from manifest")
    if project_file(root, accepted["event_manifest_path"]).resolve() != manifest_path.resolve():
        raise RuntimeError("#21 event ledger points to a different manifest path")
    key = native["decision_key"]
    if any(accepted.get(k) != key[k] for k in ("station", "event_local_date", "decision_time_utc")):
        raise RuntimeError("#21 event ledger decision key differs from manifest")

    model_ledger = project_file(root, model_config["outputs"]["ledger"])
    model_entries = read_hash_chain(model_ledger, "FREEZE")
    if model_entries[0].get("entry_hash") != freeze["ledger_genesis_entry_hash"]:
        raise RuntimeError("frozen scorer ledger genesis differs from freeze manifest")
    runs = [e for e in model_entries[1:] if e.get("entry_hash") == native["model_shadow_ledger_entry_hash"]]
    if len(runs) != 1:
        raise RuntimeError("accepted event lacks unique frozen scorer SHADOW_RUN")
    run = runs[0]
    required_run = {
        "entry_type": "SHADOW_RUN",
        "input_sha256": native["canonical_model_input"]["sha256"],
        "predictions_sha256": native["prediction_distribution"]["sha256"],
        "model_sha256": freeze["output"]["sha256"],
        "scorer_sha256": freeze["shadow_scorer_sha256"],
        "fit_performed": False,
    }
    if any(run.get(k) != v for k, v in required_run.items()):
        raise RuntimeError("frozen scorer SHADOW_RUN identities differ from accepted event")
    return {"event_ledger_entry_hash": accepted["entry_hash"],
            "model_shadow_ledger_entry_hash": run["entry_hash"],
            "event_ledger_sha256": file_sha(event_ledger_path),
            "model_ledger_sha256": file_sha(model_ledger)}


def validate_native(manifest_path: Path, producer_root: Path, frozen: dict, transfer: dict):
    """Verify original #21 event bound by a declared accepted manifest.

    This is NOT equivalent to independent verification of its original
    append-only ledger, external receipts, or source-to-feature computations.
    """
    native = strict_json(manifest_path)
    if native.get("status") != "SHADOW_EVENT_ACCEPTED" or native.get("schema_version") != 1:
        raise RuntimeError("not a native #21 declared accepted event")
    attestation = attest_native_acceptance(manifest_path, producer_root, native)
    event_path = project_file(producer_root, native.get("event_json_path"))
    if file_sha(event_path) != native.get("event_json_sha256"):
        raise RuntimeError("native accepted manifest does not bind original event bytes")
    event = strict_json(event_path)
    keys = {"schema_version", "event_id", "model_id", "station", "event_local_date",
            "decision_time_utc", "feature_builder", "source_receipts", "model_input", "feature_lineage"}
    if set(event) != keys or event.get("schema_version") != 1 or event.get("model_id") != "full_history_c1_b_shadow_v1":
        raise RuntimeError("native event is not the expected B model-space schema")
    event_id = digest(canonical({k:v for k,v in event.items() if k!="event_id"}))
    if (event.get("event_id") != event_id or native.get("event_id") != event_id or
        event_path.stem != event_id):
        raise RuntimeError("canonical native event ID mismatch")
    st = event.get("station")
    if st not in frozen["stations"] or st not in transfer["stations"]:
        raise RuntimeError("native event station not frozen")
    decision = parse_time(event["decision_time_utc"])
    fmt = decision.isoformat(timespec="microseconds" if decision.microsecond else "seconds").replace("+00:00", "Z")
    if (event["decision_time_utc"] != fmt or event["event_local_date"] < transfer["future_confirmation_min_date"]):
        raise RuntimeError("noncanonical or historical decision timestamp")
    from datetime import date
    event_day = date.fromisoformat(event["event_local_date"])
    offset_rules = strict_json(ROOT / "configs/intraday_settlement_window_rules_v1.json")["rules"]
    lst_day = (decision + timedelta(minutes=offset_rules[st]["standard_utc_offset_minutes"])).date()
    if lst_day != event_day:
        raise RuntimeError("station/date/decision do not agree under fixed LST")
    native_key = native.get("decision_key", {})
    if native_key != {"station":st,"event_local_date":event_day.isoformat(),"decision_time_utc":fmt}:
        raise RuntimeError("native accepted manifest decision key differs from event")
    fields = list(ORIGINAL_INPUTS) + list(transfer["B_feature_order"])
    vals = event.get("model_input")
    lineage = event.get("feature_lineage")
    if not isinstance(vals, dict) or set(vals) != set(fields) or not isinstance(lineage, dict) or set(lineage) != set(fields):
        raise RuntimeError("native frozen 29+2 model-space or lineage columns mismatch")
    for i, name in enumerate(fields):
        value = vals[name]
        if value is None:
            if i < 2:
                raise RuntimeError("B operator fields may not be null")
        elif isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(float(value)):
            raise RuntimeError("native model-space value must be finite number or null")
    if any(token in k.lower() for k in event for token in ("label", "settlement", "market", "payout", "price", "outcome")):
        raise RuntimeError("outcome or market data may not enter model inference")
    builder = event.get("feature_builder")
    if not isinstance(builder, dict) or not builder.get("builder_id"):
        raise RuntimeError("native model feature builder is not bound")
    if Path(builder.get("artifact_path", "")).parts[:1] != ("scripts",):
        raise RuntimeError("native feature builder must be versioned code under scripts")
    require_file_ref(producer_root, builder, "feature builder")
    src = event.get("source_receipts")
    if not isinstance(src, list) or not src or native.get("source_receipts") != src:
        raise RuntimeError("native manifest source receipts disagree with original event")
    sources = {}
    for ref in src:
        if not isinstance(ref, dict) or not isinstance(ref.get("source_id"), str) or not ref["source_id"]:
            raise RuntimeError("source receipt ID missing")
        if ref["source_id"] in sources:
            raise RuntimeError("duplicate native source ID")
        require_file_ref(producer_root, ref, "native source")
        received = parse_time(ref["local_receipt_time_utc"])
        if received > decision:
            raise RuntimeError("native source received after decision")
        for k in ("available_time_utc", "forecast_cycle_time_utc", "observation_time_utc"):
            if ref.get(k) and parse_time(ref[k]) > decision:
                raise RuntimeError("native source availability/issue after decision")
        sources[ref["source_id"]] = ref
    for field, refs in lineage.items():
        if not isinstance(refs, list) or not refs or len(refs) != len(set(refs)):
            raise RuntimeError("native lineage must be nonempty and unique")
        if any(ref!="$event" and ref not in sources for ref in refs):
            raise RuntimeError("native model field refers to unknown source ID")
    b_head_source = lineage["hrrr_minus_operator_base_f"]
    if len(transfer["B_feature_order"]) != 29 or transfer["B_feature_order"][:3] != [
        "hrrr_minus_operator_base_f","gfs_minus_operator_base_f","gefs_mean_minus_operator_base_f"]:
        raise RuntimeError("frozen B ordered HRRR/GFS/GEFS columns changed")
    if event["model_input"]["is_missing_hrrr"] not in (0,1):
        raise RuntimeError("native B HRRR missing flag must be Boolean numeric")
    return {"native":native,"event":event,"sources":sources,"attestation":attestation,
            "hrrr_lineage":b_head_source,"event_sha256":file_sha(event_path),
            "event_id":event_id,"station":st,"decision":decision}


def validate_a(proof_path: Path, native: dict, producer_root: Path, frozen_model: dict):
    a = strict_json(proof_path)
    expected = {"schema_version","event_id","station","source_id","source_cycle_utc",
                "source_artifact_sha256","feature_ready_utc","extractor","values","missing_reason"}
    if not isinstance(a,dict) or set(a)!=expected or a["schema_version"]!=1:
        raise RuntimeError("A-path native transfer proof fields changed")
    if a["event_id"]!=native["event_id"] or a["station"]!=native["station"]:
        raise RuntimeError("A-path and accepted event key do not match")
    vals = a.get("values")
    if not isinstance(vals,dict) or set(vals)!=set(A_FIELDS):
        raise RuntimeError("A path must include exactly original four fields")
    present = [v is not None for v in vals.values()]
    if any(present) and not all(present):
        raise RuntimeError("partial A forecast path not allowed")
    if all(present):
        if any(not isinstance(v,(int,float)) or isinstance(v,bool) or not math.isfinite(v) for v in vals.values()):
            raise RuntimeError("nonfinite or nonnumeric A forecast value")
        if a["missing_reason"] is not None or native["event"]["model_input"]["is_missing_hrrr"]==1:
            raise RuntimeError("finite A path contradicts native missingness")
    elif a["missing_reason"] not in OTHER_MISSING|{NO_SOURCE}:
        raise RuntimeError("missing A path requires documented reason")
    refid=a.get("source_id")
    if refid is None:
        if all(present) or a["missing_reason"]!=NO_SOURCE or a["source_cycle_utc"] is not None or a["source_artifact_sha256"] is not None:
            raise RuntimeError("A path cannot cite absent HRRR source")
        return [float('nan')]*4,{"status":"MISSING_EXPLICIT_HRRR_SOURCE_B_FALLBACK","A_source_declared":False}
    if refid not in native["hrrr_lineage"] or refid not in native["sources"]:
        raise RuntimeError("A source ID absent from actual original B HRRR feature lineage")
    candidates = [sid for sid in native["hrrr_lineage"]
                  if sid in native["sources"] and native["sources"][sid].get("source_kind") == "forecast"]
    if len(candidates) != 1 or candidates[0] != refid:
        raise RuntimeError("B HRRR feature cites multiple or ambiguous forecast receipts; cannot certify A same cycle")
    ref=native["sources"][refid]
    if ref.get("source_kind")!="forecast" or not ref.get("forecast_cycle_time_utc"):
        raise RuntimeError("A must bind native B feature to an issued forecast receipt")
    if (a["source_cycle_utc"]!=ref["forecast_cycle_time_utc"] or
        a["source_artifact_sha256"]!=ref["artifact_sha256"]):
        raise RuntimeError("A forecast cycle or raw source bytes do not match native B")
    if native["event"]["model_input"]["is_missing_hrrr"]==1 and all(present):
        raise RuntimeError("A present when B missing HRRR")
    raw_time=parse_time(ref["local_receipt_time_utc"])
    if a["feature_ready_utc"] is not None:
        ready=parse_time(a["feature_ready_utc"])
        if ready < raw_time or ready > native["decision"]:
            raise RuntimeError("A derived feature-ready before source receipt or after decision")
    elif all(present):
        raise RuntimeError("finite A features lack explicit feature-ready time")
    if all(present):
        ex = a.get("extractor")
        if not isinstance(ex,dict) or not isinstance(ex.get("builder_id"),str) or not ex["builder_id"]:
            raise RuntimeError("A path extractor provenance absent")
        if Path(ex.get("artifact_path", "")).parts[:1] != ("scripts",):
            raise RuntimeError("A path extractor must cite versioned script bytes")
        require_file_ref(producer_root,ex,"HRRR A path extractor")
    elif a["missing_reason"]==NO_SOURCE:
        raise RuntimeError("missing A HRRR source contradicts native B forecast receipt")
    values=[float(vals[k]) if vals[k] is not None else float('nan') for k in A_FIELDS]
    return values,{"status":"PRESENT_A_DECLARED_SOURCE_MATCH" if all(present) else "A_UNAVAILABLE_WITH_BOUND_FORECAST",
                   "A_source_declared":all(present),"same_source_id":refid,"raw_sha256":ref["artifact_sha256"],
                   "forecast_cycle_utc":ref["forecast_cycle_time_utc"]}


def score_only(manifest_path: Path, a_path: Path, producer_root: Path):
    """Research-only forward B + #51 transferred head; NEVER evidence of #51 OOF skill."""
    transfer,frozen=shadow.load_transfer()
    native=validate_native(manifest_path,producer_root,frozen,transfer)
    av,proof=validate_a(a_path,native,producer_root,frozen)
    event=native["event"]
    st=event["station"]
    input=event["model_input"]
    B=frozen["stations"][st]["B"]
    features=[float('nan') if input[k] is None else float(input[k]) for k in transfer["B_feature_order"]]
    maximum=float(input["max_temp_so_far_f"])
    base=max(maximum,float(input["consensus_remaining_max_f"]))
    _,b_loc=original_b_scorer.predict(features,base,maximum,B,float(frozen["residual_clip_degf"]))
    from zoneinfo import ZoneInfo
    local=native["decision"].astimezone(ZoneInfo(frozen["stations"][st]["timezone"]))
    h=local.hour+local.minute/60.
    x=feature_row(av,h)
    beta=np.asarray(transfer["stations"][st]["beta"],dtype=float)
    if beta.shape!=(5,) or not np.all(np.isfinite(beta)):
        raise RuntimeError("frozen HRRR station-specific transfer coefficients invalid")
    adjustment=.5*float(np.clip(x@beta,-2.,2.))
    candidate=max(maximum,b_loc+adjustment)
    grid=np.arange(40.,111.)
    bp=original_b_scorer.survival(b_loc,grid,B["scale_f"])
    cp=original_b_scorer.survival(candidate,grid,B["scale_f"])
    if np.any(np.diff(cp)>1e-8) or np.any(cp<0) or np.any(cp>1):
        raise RuntimeError("candidate probability distribution invalid")
    return {
        "status":"LEDGER_ATTESTED_NATIVE_ACCEPTED_SOURCE_CONSISTENT_RESEARCH_ONLY_NO_CONFIRMATION",
        "contract":CONTRACT,
        "source_event_id":native["event_id"],"event_json_sha256":native["event_sha256"],
        "native_accepted_manifest_sha256":file_sha(manifest_path),
        "A_path_record_sha256":file_sha(a_path),"source_A_state":proof,
        "station":st,"event_local_date":event["event_local_date"],
        "decision_time_utc":event["decision_time_utc"],
        "b_location_f":b_loc,"candidate_location_f":candidate,
        "b_scale_f":B["scale_f"],"candidate_scale_f":B["scale_f"],
        "A_gate_active":bool(x[0]),"A_center_adjustment_f":adjustment,
        "b_survival_40_to_110":original_b_scorer.enc(bp),
        "candidate_survival_40_to_110":original_b_scorer.enc(cp),
        "original_B_frozen_SHA256":transfer["frozen_parent_B_model_sha256"],
        "transferred_research_head_SHA256":file_sha(shadow.DEST),
        "original_51_OOF_test_model_identical_to_this_transfer":False,
        "accepted_event_ledger_independently_replayed":True,
        "native_21_event_ledger_entry_hash":native["attestation"]["event_ledger_entry_hash"],
        "native_21_model_shadow_ledger_entry_hash":native["attestation"]["model_shadow_ledger_entry_hash"],
        "native_21_event_ledger_sha256":native["attestation"]["event_ledger_sha256"],
        "native_21_model_ledger_sha256":native["attestation"]["model_ledger_sha256"],
        "raw_to_29_or_A_feature_values_independently_certified":False,
        "source_receipt_timestamps_authenticated":False,
        "native_21_parser_or_feature_ready_times_invented":False,
        "forecast_or_market_outcome_read":False,
        "fits_model":False,
        "eligible_as_fresh_independent_model_confirmation":False,
    }


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--accepted-manifest",required=True,type=Path)
    p.add_argument("--a-proof",required=True,type=Path)
    p.add_argument("--producer-root",default=ROOT,type=Path)
    p.add_argument("--output",type=Path)
    args=p.parse_args()
    result=score_only(args.accepted_manifest,args.a_proof,args.producer_root)
    data=canonical(result)
    if args.output:
        args.output.parent.mkdir(parents=True,exist_ok=True)
        if args.output.exists() and args.output.read_bytes()!=data:
            raise RuntimeError("existing immutable research shadow output changed")
        if not args.output.exists():args.output.write_bytes(data)
    print(json.dumps({"status":result["status"],"event_id":result["source_event_id"],
                      "A_gate_active":result["A_gate_active"],"eligible_as_confirmation":False},indent=2))
