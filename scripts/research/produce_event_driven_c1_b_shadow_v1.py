"""Produce immutable C1/C1+B shadow distributions from accepted update events.

This runner accepts a version-pinned model-space event from an upstream causal
feature builder. It validates fixed-LST membership and source receipt timing,
then delegates the frozen probabilities to the existing no-fit scorer. It does
not build raw-source features, read labels/market data, fit, or trade.
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import hashlib
import importlib.util
import json
import math
import os
import re
import sys
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

ROOT = Path(__file__).resolve().parents[2]
REPO_ROOT = ROOT.parent.parent if ROOT.parent.name == ".worktrees" else ROOT
DEFAULT_CONFIG = ROOT / "reports/research/event_driven_c1_b_shadow_producer_v1/config.json"
FORBIDDEN_KEYS = ("label", "outcome", "settlement", "market", "quote", "price", "payout", "result")
SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
SOURCE_KINDS = {"observation", "forecast", "derived"}
TOP_LEVEL_FIELDS = {
    "schema_version", "event_id", "model_id", "station", "event_local_date",
    "decision_time_utc", "feature_builder", "source_receipts", "model_input",
    "feature_lineage",
}
BUILDER_FIELDS = {"builder_id", "artifact_path", "artifact_bytes", "artifact_sha256"}
RECEIPT_FIELDS = {
    "source_id", "source_kind", "source_key", "artifact_path", "artifact_bytes",
    "artifact_sha256", "local_receipt_time_utc", "available_time_utc",
    "observation_time_utc", "forecast_cycle_time_utc", "valid_time_start_utc",
    "valid_time_end_utc",
}


class ProducerError(RuntimeError):
    """Fail-closed event or artifact validation error."""


def canonical_bytes(value: Any) -> bytes:
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n").encode("utf-8")


def sha_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def sha_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def strict_json_loads(value: str) -> Any:
    def unique_pairs(pairs):
        result = {}
        for key, item in pairs:
            if key in result:
                raise ProducerError(f"duplicate JSON key: {key}")
            result[key] = item
        return result

    def reject_constant(constant):
        raise ProducerError(f"nonstandard JSON number: {constant}")

    return json.loads(value, object_pairs_hook=unique_pairs, parse_constant=reject_constant)


def read_json(path: Path) -> Any:
    try:
        return strict_json_loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ProducerError(f"cannot read JSON artifact: {path}") from exc


def resolve_project_path(relative: str, *, purpose: str) -> Path:
    if not isinstance(relative, str) or not relative or Path(relative).is_absolute():
        raise ProducerError(f"{purpose} path must be project-relative")
    path = (ROOT / relative).resolve()
    try:
        path.relative_to(ROOT.resolve())
    except ValueError as exc:
        raise ProducerError(f"{purpose} path escapes the project: {relative}") from exc
    return path


def parse_utc(value: Any, *, field: str) -> dt.datetime:
    if not isinstance(value, str) or not value:
        raise ProducerError(f"{field} must be an explicit UTC timestamp")
    raw = value[:-1] + "+00:00" if value.endswith("Z") else value
    try:
        parsed = dt.datetime.fromisoformat(raw)
    except ValueError as exc:
        raise ProducerError(f"invalid timestamp in {field}: {value}") from exc
    if parsed.tzinfo is None or parsed.utcoffset() != dt.timedelta(0):
        raise ProducerError(f"{field} must carry a UTC offset")
    return parsed.astimezone(dt.timezone.utc)


def utc_text(value: dt.datetime) -> str:
    value = value.astimezone(dt.timezone.utc)
    precision = "microseconds" if value.microsecond else "seconds"
    return value.isoformat(timespec=precision).replace("+00:00", "Z")


def project_relative(path: Path) -> str:
    return path.resolve().relative_to(ROOT.resolve()).as_posix()


def repository_relative(path: Path) -> str:
    return path.resolve().relative_to(REPO_ROOT.resolve()).as_posix()


def resolve_frozen_asset(
    scorer: Any, configured_path: str, record: dict[str, Any], *, purpose: str, local_copy_path: str | None = None
) -> Path:
    expected_bytes = record.get("bytes")
    expected_hash = record.get("sha256")
    if isinstance(expected_bytes, bool) or not isinstance(expected_bytes, int) or expected_bytes < 0:
        raise ProducerError(f"frozen {purpose} byte count is invalid")
    if not isinstance(expected_hash, str) or not SHA256_RE.fullmatch(expected_hash):
        raise ProducerError(f"frozen {purpose} SHA-256 is invalid")
    candidates = [scorer.resolve(configured_path)]
    if local_copy_path is not None:
        candidates.append(scorer.resolve(local_copy_path))
    declared = record.get("path")
    if isinstance(declared, str) and declared:
        candidates.append(Path(declared).resolve())
    for candidate in candidates:
        try:
            candidate.relative_to(REPO_ROOT.resolve())
        except ValueError:
            continue
        if candidate.is_file() and candidate.stat().st_size == expected_bytes and sha_file(candidate) == expected_hash:
            return candidate
    raise ProducerError(
        f"frozen {purpose} bytes do not match the freeze manifest at the checkout or declared artifact path"
    )


def check_forbidden_keys(value: Any, path: str = "event") -> None:
    if isinstance(value, dict):
        for key, child in value.items():
            lowered = str(key).lower()
            if any(token in lowered for token in FORBIDDEN_KEYS):
                raise ProducerError(f"forbidden market/outcome-like field name at {path}.{key}")
            check_forbidden_keys(child, f"{path}.{key}")
    elif isinstance(value, list):
        for index, child in enumerate(value):
            check_forbidden_keys(child, f"{path}[{index}]")


@contextmanager
def process_lock(path: Path) -> Iterator[None]:
    path.parent.mkdir(parents=True, exist_ok=True)
    stream = path.open("a+b")
    try:
        stream.seek(0, os.SEEK_END)
        if stream.tell() == 0:
            stream.write(b"\0")
            stream.flush()
        stream.seek(0)
        if os.name == "nt":
            import msvcrt
            try:
                msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
            except OSError as exc:
                raise ProducerError("another event producer holds the lock") from exc
        else:
            import fcntl
            try:
                fcntl.flock(stream.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError as exc:
                raise ProducerError("another event producer holds the lock") from exc
        try:
            yield
        finally:
            stream.seek(0)
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(stream.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                import fcntl
                fcntl.flock(stream.fileno(), fcntl.LOCK_UN)
    finally:
        stream.close()


def event_hash(event: dict[str, Any]) -> str:
    return sha_bytes(canonical_bytes({key: value for key, value in event.items() if key != "event_id"}))


def load_context(config_path: Path):
    config_path = config_path.resolve()
    config = read_json(config_path)
    if config.get("schema_version") != 1:
        raise ProducerError("unsupported producer configuration schema")
    schema_path = resolve_project_path(config["event_schema_path"], purpose="event schema")
    schema = read_json(schema_path)
    model_config_path = resolve_project_path(config["model_config_path"], purpose="frozen model config")
    scorer_path = ROOT / "scripts/research/score_full_history_c1_b_shadow_v1.py"
    spec = importlib.util.spec_from_file_location("frozen_c1_b_shadow_scorer", scorer_path)
    if spec is None or spec.loader is None:
        raise ProducerError("cannot load frozen C1+B scorer")
    scorer = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = scorer
    spec.loader.exec_module(scorer)
    model_config_preview = read_json(model_config_path)
    freeze_manifest_path = resolve_project_path(
        model_config_preview["outputs"]["freeze_manifest"], purpose="freeze manifest"
    )
    if sha_file(freeze_manifest_path) != config.get("freeze_manifest_sha256"):
        raise ProducerError("frozen model manifest hash mismatch")
    freeze_manifest = read_json(freeze_manifest_path)
    if freeze_manifest.get("config_sha256") != sha_file(model_config_path):
        raise ProducerError("frozen model config hash mismatch")
    if freeze_manifest.get("shadow_scorer_sha256") != sha_file(scorer_path):
        raise ProducerError("frozen scorer code hash mismatch")
    frozen_model_path = resolve_frozen_asset(
        scorer,
        model_config_preview["outputs"]["frozen_model"],
        freeze_manifest["output"],
        purpose="model",
        local_copy_path=config.get("frozen_model_artifact_path"),
    )
    input_schema_path = resolve_frozen_asset(
        scorer,
        model_config_preview["outputs"]["input_schema"],
        freeze_manifest["input_schema"],
        purpose="input schema",
        local_copy_path=config.get("input_schema_artifact_path"),
    )
    original_resolve = scorer.resolve
    frozen_paths = {
        Path(model_config_preview["outputs"]["frozen_model"]).as_posix(): frozen_model_path,
        Path(model_config_preview["outputs"]["input_schema"]).as_posix(): input_schema_path,
    }

    def pinned_resolve(value: str) -> Path:
        path = Path(value)
        if not path.is_absolute():
            match = frozen_paths.get(path.as_posix())
            if match is not None:
                return match
        return original_resolve(value)

    scorer.resolve = pinned_resolve
    model_config, freeze_manifest, frozen_model = scorer.load_freeze(model_config_path)
    if (
        schema.get("schema_id") != "full_history_c1_b_shadow_v1_accepted_update_event"
        or set(schema.get("required_top_level_fields", [])) != TOP_LEVEL_FIELDS
    ):
        raise ProducerError("unexpected accepted-update event schema")
    input_schema = read_json(input_schema_path)
    if input_schema.get("schema_id") != "full_history_c1_b_shadow_v1_model_space_input":
        raise ProducerError("frozen model input schema identity mismatch")
    rules_path = resolve_project_path(config["settlement_window_rules_path"], purpose="settlement rules")
    if sha_file(rules_path) != config["settlement_window_rules_sha256"]:
        raise ProducerError("fixed-LST settlement rules hash mismatch")
    rules = read_json(rules_path)
    if rules.get("window_operator") != "fixed_local_standard_time":
        raise ProducerError("unsupported settlement-day operator")
    stations = sorted(frozen_model["stations"])
    features = list(input_schema["ordered_model_feature_columns"])
    if not features or list(frozen_model["stations"][stations[0]]["B"]["feature_names"]) != features:
        raise ProducerError("frozen feature order disagrees with input schema")
    for station in stations:
        baseline_features = list(frozen_model["stations"][station]["baseline"]["feature_names"])
        b_features = list(frozen_model["stations"][station]["B"]["feature_names"])
        if len(baseline_features) != 25 or len(b_features) != 29:
            raise ProducerError(f"unexpected frozen feature width for {station}")
        if b_features != features or features[:25] != baseline_features:
            raise ProducerError(f"frozen C1/B feature order differs for {station}")
    if set(stations) != set(rules["rules"]) or set(stations) != set(input_schema["station_timezones"]):
        raise ProducerError("station set differs across model, schema, and fixed-LST rules")
    expected_input = ["max_temp_so_far_f", "consensus_remaining_max_f", *features]
    if schema.get("model_input_fields", expected_input) != expected_input:
        raise ProducerError("event schema model-input fields disagree with frozen schema")
    return {
        "config_path": config_path,
        "config": config,
        "schema_path": schema_path,
        "schema": schema,
        "model_config": model_config,
        "freeze_manifest": freeze_manifest,
        "frozen_artifact_paths": {
            "frozen_model": frozen_model_path,
            "input_schema": input_schema_path,
        },
        "frozen_model": frozen_model,
        "input_schema": input_schema,
        "input_fields": expected_input,
        "stations": stations,
        "rules": rules["rules"],
        "scorer": scorer,
    }


def verify_artifact(reference: dict[str, Any], *, purpose: str) -> Path:
    path = resolve_project_path(reference.get("artifact_path"), purpose=purpose)
    expected_bytes = reference.get("artifact_bytes")
    expected_hash = reference.get("artifact_sha256")
    if isinstance(expected_bytes, bool) or not isinstance(expected_bytes, int) or expected_bytes < 0:
        raise ProducerError(f"invalid byte count for {purpose}")
    if not isinstance(expected_hash, str) or not SHA256_RE.fullmatch(expected_hash):
        raise ProducerError(f"invalid SHA-256 for {purpose}")
    if not path.is_file() or path.stat().st_size != expected_bytes or sha_file(path) != expected_hash:
        raise ProducerError(f"{purpose} artifact identity mismatch: {path}")
    return path


def validate_event(event: Any, context: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(event, dict) or set(event) != TOP_LEVEL_FIELDS:
        raise ProducerError("event fields differ from the declared schema")
    check_forbidden_keys(event)
    if event.get("schema_version") != 1 or event.get("model_id") != "full_history_c1_b_shadow_v1":
        raise ProducerError("event is not for the frozen C1+B v1 model")
    if not isinstance(event.get("station"), str) or event["station"] not in context["stations"]:
        raise ProducerError("unknown station")
    station = event["station"]
    event_date_text = event.get("event_local_date")
    try:
        event_date = dt.date.fromisoformat(event_date_text)
    except (TypeError, ValueError) as exc:
        raise ProducerError("event_local_date must be an ISO calendar date") from exc
    if event_date.isoformat() != event_date_text:
        raise ProducerError("event_local_date is not canonical ISO format")
    if event_date_text < context["frozen_model"]["prospective_start_event_local_date"]:
        raise ProducerError("event predates the frozen prospective boundary")
    decision = parse_utc(event.get("decision_time_utc"), field="decision_time_utc")
    if decision > dt.datetime.now(dt.timezone.utc):
        raise ProducerError("decision time is in the future")
    offset = int(context["rules"][station]["standard_utc_offset_minutes"])
    derived_date = (decision + dt.timedelta(minutes=offset)).date().isoformat()
    if derived_date != event_date_text:
        raise ProducerError("decision time does not belong to event_local_date under fixed LST")

    builder = event.get("feature_builder")
    if not isinstance(builder, dict) or set(builder) != BUILDER_FIELDS:
        raise ProducerError("feature_builder identity is incomplete")
    builder_path = verify_artifact(builder, purpose="feature builder")
    if "scripts" not in builder_path.relative_to(ROOT).parts:
        raise ProducerError("feature_builder must identify versioned project code under scripts/")

    receipts = event.get("source_receipts")
    if not isinstance(receipts, list) or not receipts:
        raise ProducerError("event must cite at least one accepted source receipt")
    source_ids: set[str] = set()
    normalized_receipts = []
    for receipt in receipts:
        if not isinstance(receipt, dict) or not set(receipt).issubset(RECEIPT_FIELDS):
            raise ProducerError("source receipt contains undeclared fields")
        required = {"source_id", "source_kind", "source_key", "artifact_path", "artifact_bytes", "artifact_sha256", "local_receipt_time_utc"}
        if not required.issubset(receipt):
            raise ProducerError("source receipt identity or local receipt time is missing")
        source_id = receipt["source_id"]
        if not isinstance(source_id, str) or not source_id or source_id in source_ids:
            raise ProducerError("source_id must be nonempty and unique within the event")
        source_ids.add(source_id)
        kind = receipt["source_kind"]
        if not isinstance(kind, str) or kind not in SOURCE_KINDS:
            raise ProducerError(f"unsupported source_kind: {kind}")
        if not isinstance(receipt["source_key"], str) or not receipt["source_key"]:
            raise ProducerError(f"source {source_id} lacks a nonempty source_key")
        verify_artifact(receipt, purpose=f"source {source_id}")
        local_receipt = parse_utc(receipt["local_receipt_time_utc"], field=f"{source_id}.local_receipt_time_utc")
        if local_receipt > decision:
            raise ProducerError(f"source {source_id} was not locally received by decision time")
        available_text = receipt.get("available_time_utc")
        if available_text is not None:
            available = parse_utc(available_text, field=f"{source_id}.available_time_utc")
            if available > local_receipt:
                raise ProducerError(f"source {source_id} claims availability after local receipt")
        valid_start_text = receipt.get("valid_time_start_utc")
        valid_end_text = receipt.get("valid_time_end_utc")
        if (valid_start_text is None) != (valid_end_text is None):
            raise ProducerError(f"source {source_id} has an incomplete valid-time interval")
        if valid_start_text is not None:
            valid_start = parse_utc(valid_start_text, field=f"{source_id}.valid_time_start_utc")
            valid_end = parse_utc(valid_end_text, field=f"{source_id}.valid_time_end_utc")
            if valid_start > valid_end:
                raise ProducerError(f"source {source_id} has a reversed valid-time interval")
        if kind == "observation":
            if "observation_time_utc" not in receipt:
                raise ProducerError(f"observation {source_id} lacks observation_time_utc")
            if parse_utc(receipt["observation_time_utc"], field=f"{source_id}.observation_time_utc") > decision:
                raise ProducerError(f"observation {source_id} is from after decision time")
        if kind == "forecast":
            if "forecast_cycle_time_utc" not in receipt:
                raise ProducerError(f"forecast {source_id} lacks forecast_cycle_time_utc")
            if parse_utc(receipt["forecast_cycle_time_utc"], field=f"{source_id}.forecast_cycle_time_utc") > decision:
                raise ProducerError(f"forecast {source_id} cycle is from after decision time")
        normalized_receipts.append(receipt)

    values = event.get("model_input")
    if not isinstance(values, dict) or set(values) != set(context["input_fields"]):
        raise ProducerError("model_input fields differ from the frozen C1+B schema")
    for name, value in values.items():
        if value is None:
            if name in {"max_temp_so_far_f", "consensus_remaining_max_f"}:
                raise ProducerError(f"required operator input {name} cannot be missing")
            continue
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(float(value)):
            raise ProducerError(f"model input {name} must be finite numeric or null")

    lineage = event.get("feature_lineage")
    if not isinstance(lineage, dict) or set(lineage) != set(context["input_fields"]):
        raise ProducerError("feature_lineage must name every frozen model-space input")
    valid_lineage_ids = source_ids | {"$event"}
    for field, refs in lineage.items():
        if not isinstance(refs, list) or any(not isinstance(ref, str) or ref not in valid_lineage_ids for ref in refs):
            raise ProducerError(f"invalid source lineage for model input {field}")
        if len(refs) != len(set(refs)):
            raise ProducerError(f"duplicate source lineage for model input {field}")
        if not refs:
            raise ProducerError(f"model input {field} has no declared lineage")

    declared_id = event.get("event_id")
    if not isinstance(declared_id, str) or not SHA256_RE.fullmatch(declared_id) or event_hash(event) != declared_id:
        raise ProducerError("event_id does not match canonical event content")
    return {
        "event_id": declared_id,
        "station": station,
        "event_local_date": event_date_text,
        "decision_time_utc": utc_text(decision),
        "decision_datetime": decision,
        "model_input": values,
        "source_receipts": normalized_receipts,
        "feature_builder": builder,
    }


def model_input_csv_bytes(validated: dict[str, Any], context: dict[str, Any]) -> bytes:
    fields = ["station", "event_local_date", "decision_time_utc", *context["input_fields"]]
    row = {
        "station": validated["station"],
        "event_local_date": validated["event_local_date"],
        "decision_time_utc": validated["decision_time_utc"],
        **validated["model_input"],
    }
    from io import StringIO
    output = StringIO(newline="")
    writer = csv.DictWriter(output, fieldnames=fields, lineterminator="\n", extrasaction="raise")
    writer.writeheader()
    writer.writerow({key: "" if value is None else format(float(value), ".17g") if key in context["input_fields"] else value for key, value in row.items()})
    return output.getvalue().encode("utf-8")


def ledger_hash(entry: dict[str, Any]) -> str:
    body = {key: value for key, value in entry.items() if key != "entry_hash"}
    return sha_bytes(canonical_bytes(body))


def load_event_ledger(context: dict[str, Any]) -> tuple[Path, list[dict[str, Any]]]:
    config = context["config"]
    path = resolve_project_path(config["event_ledger"], purpose="event ledger")
    if not path.exists():
        genesis = {
            "sequence": 0,
            "entry_type": "GENESIS",
            "previous_hash": None,
            "producer_config_sha256": sha_file(context["config_path"]),
            "event_schema_sha256": sha_file(context["schema_path"]),
            "producer_sha256": sha_file(Path(__file__)),
            "model_config_sha256": sha_file(resolve_project_path(config["model_config_path"], purpose="model config")),
            "freeze_manifest_sha256": config["freeze_manifest_sha256"],
            "frozen_model_sha256": context["freeze_manifest"]["output"]["sha256"],
            "input_schema_sha256": context["freeze_manifest"]["input_schema"]["sha256"],
            "settlement_window_rules_sha256": config["settlement_window_rules_sha256"],
        }
        genesis["entry_hash"] = ledger_hash(genesis)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(canonical_bytes(genesis))
    try:
        entries = [strict_json_loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    except (OSError, json.JSONDecodeError, ProducerError) as exc:
        raise ProducerError("cannot read event ledger") from exc
    if not entries or entries[0].get("entry_type") != "GENESIS":
        raise ProducerError("event ledger lacks a genesis entry")
    previous = None
    for sequence, entry in enumerate(entries):
        if entry.get("sequence") != sequence or entry.get("previous_hash") != previous or entry.get("entry_hash") != ledger_hash(entry):
            raise ProducerError(f"event ledger hash-chain failure at sequence {sequence}")
        previous = entry["entry_hash"]
    expected = entries[0]
    genesis_expectations = {
        "producer_config_sha256": sha_file(context["config_path"]),
        "event_schema_sha256": sha_file(context["schema_path"]),
        "producer_sha256": sha_file(Path(__file__)),
        "model_config_sha256": sha_file(resolve_project_path(config["model_config_path"], purpose="model config")),
        "freeze_manifest_sha256": config["freeze_manifest_sha256"],
        "frozen_model_sha256": context["freeze_manifest"]["output"]["sha256"],
        "input_schema_sha256": context["freeze_manifest"]["input_schema"]["sha256"],
        "settlement_window_rules_sha256": config["settlement_window_rules_sha256"],
    }
    if any(expected.get(key) != value for key, value in genesis_expectations.items()):
        raise ProducerError("event ledger genesis is bound to a different producer/model version")
    seen_ids: set[str] = set()
    seen_keys: set[tuple[str, str, str]] = set()
    for entry in entries[1:]:
        if entry.get("entry_type") != "SHADOW_EVENT":
            raise ProducerError("event ledger contains an unknown entry type")
        event_id = entry.get("event_id")
        key = (entry.get("station"), entry.get("event_local_date"), entry.get("decision_time_utc"))
        if not isinstance(event_id, str) or event_id in seen_ids or key in seen_keys:
            raise ProducerError("event ledger contains duplicate event or decision keys")
        seen_ids.add(event_id)
        seen_keys.add(key)
    return path, entries


def append_event_entry(path: Path, entries: list[dict[str, Any]], payload: dict[str, Any]) -> dict[str, Any]:
    entry = {
        "sequence": len(entries),
        "previous_hash": entries[-1]["entry_hash"],
        **payload,
    }
    entry["entry_hash"] = ledger_hash(entry)
    with path.open("ab") as stream:
        stream.write(canonical_bytes(entry))
        stream.flush()
        os.fsync(stream.fileno())
    return entry


def atomic_write(path: Path, payload: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    with temporary.open("wb") as stream:
        stream.write(payload)
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temporary, path)


def find_shadow_ledger_entry(context: dict[str, Any], input_sha256: str) -> dict[str, Any] | None:
    _, entries = context["scorer"].load_ledger(context["model_config"], context["freeze_manifest"])
    for entry in entries[1:]:
        if entry.get("entry_type") == "SHADOW_RUN" and entry.get("input_sha256") == input_sha256:
            return entry
    return None


def verify_output_artifact(reference: dict[str, Any], *, purpose: str) -> Path:
    if not isinstance(reference, dict):
        raise ProducerError(f"{purpose} reference is malformed")
    path = resolve_project_path(reference.get("path"), purpose=purpose)
    expected_bytes = reference.get("bytes")
    expected_hash = reference.get("sha256")
    if isinstance(expected_bytes, bool) or not isinstance(expected_bytes, int) or expected_bytes < 0:
        raise ProducerError(f"{purpose} byte count is invalid")
    if not isinstance(expected_hash, str) or not SHA256_RE.fullmatch(expected_hash):
        raise ProducerError(f"{purpose} SHA-256 is invalid")
    if not path.is_file() or path.stat().st_size != expected_bytes or sha_file(path) != expected_hash:
        raise ProducerError(f"{purpose} artifact identity mismatch: {path}")
    return path


def verify_existing_event(
    manifest: dict[str, Any], event_path: Path, validated: dict[str, Any], ledger_entry: dict[str, Any], context: dict[str, Any]
) -> dict[str, Any]:
    if manifest.get("event_id") != validated["event_id"]:
        raise ProducerError("existing output manifest belongs to a different event")
    if manifest.get("event_json_path") != project_relative(event_path) or manifest.get("event_json_sha256") != sha_file(event_path):
        raise ProducerError("replayed event input differs from the recorded artifact")
    for receipt in manifest.get("source_receipts", []):
        verify_artifact(receipt, purpose=f"replayed source {receipt.get('source_id', '')}")
    input_path = verify_output_artifact(manifest.get("canonical_model_input", {}), purpose="replayed model input")
    batch_path = verify_output_artifact(manifest.get("shadow_batch_manifest", {}), purpose="replayed shadow batch manifest")
    batch_manifest = read_json(batch_path)
    prediction_reference = manifest.get("prediction_distribution", {})
    prediction_path = verify_output_artifact(prediction_reference, purpose="replayed prediction distribution")
    batch_prediction = batch_manifest.get("predictions", {})
    if (
        batch_manifest.get("input", {}).get("sha256") != sha_file(input_path)
        or batch_prediction.get("sha256") != prediction_reference.get("sha256")
        or project_relative(Path(batch_prediction.get("path", ""))) != project_relative(prediction_path)
    ):
        raise ProducerError("replayed model input and shadow batch manifest disagree")
    model_entry = find_shadow_ledger_entry(context, sha_file(input_path))
    if model_entry is None or model_entry.get("entry_hash") != manifest.get("model_shadow_ledger_entry_hash"):
        raise ProducerError("replayed event has no matching frozen-scorer ledger entry")
    if ledger_entry.get("model_shadow_ledger_entry_hash") != model_entry["entry_hash"]:
        raise ProducerError("event ledger and frozen-scorer ledger disagree")
    if ledger_entry.get("predictions_sha256") != prediction_reference.get("sha256"):
        raise ProducerError("event ledger and prediction artifact disagree")
    return manifest


def process_event(event_path: Path, context: dict[str, Any]) -> dict[str, Any]:
    config = context["config"]
    lock_path = resolve_project_path(config["producer_lock"], purpose="producer lock")
    with process_lock(lock_path):
        event_path = event_path.resolve()
        inbox_path = resolve_project_path(config["event_inbox"], purpose="event inbox").resolve()
        try:
            event_path.relative_to(inbox_path)
        except ValueError as exc:
            raise ProducerError("event input must be placed inside the configured inbox") from exc
        if event_path.suffix.lower() != ".json":
            raise ProducerError("event input must be a JSON file")
        if event_path.stat().st_size > 2_000_000:
            raise ProducerError("event file is unexpectedly large")
        event = read_json(event_path)
        validated = validate_event(event, context)
        if event_path.stem != validated["event_id"]:
            raise ProducerError("event filename must be <event_id>.json")
        ledger_path, entries = load_event_ledger(context)
        existing_event = next((row for row in entries[1:] if row.get("event_id") == validated["event_id"]), None)
        if existing_event is not None:
            manifest_path = resolve_project_path(existing_event["event_manifest_path"], purpose="event output manifest")
            if not manifest_path.is_file() or sha_file(manifest_path) != existing_event["event_manifest_sha256"]:
                raise ProducerError("idempotent event output manifest is missing or changed")
            return verify_existing_event(read_json(manifest_path), event_path, validated, existing_event, context)
        decision_key = (validated["station"], validated["event_local_date"], validated["decision_time_utc"])
        for row in entries[1:]:
            if (row.get("station"), row.get("event_local_date"), row.get("decision_time_utc")) == decision_key:
                raise ProducerError("a different event payload already used this decision key")

        input_bytes = model_input_csv_bytes(validated, context)
        input_sha = sha_bytes(input_bytes)
        input_relative = str(Path(config["event_inputs"]) / f"{validated['event_id']}.csv")
        input_path = resolve_project_path(input_relative, purpose="canonical model input")
        if input_path.exists():
            if input_path.read_bytes() != input_bytes:
                raise ProducerError("existing canonical model input differs for this event")
        else:
            atomic_write(input_path, input_bytes)

        scored = context["scorer"].score(input_path, resolve_project_path(config["model_config_path"], purpose="model config"))
        predictions = Path(scored["predictions"]["path"]).resolve()
        batch_manifest_path = predictions.with_name("manifest.json")
        if not batch_manifest_path.is_file() or not predictions.is_file():
            raise ProducerError("frozen scorer did not materialize a complete shadow batch")
        model_entry = find_shadow_ledger_entry(context, input_sha)
        if model_entry is None:
            manifest = context["freeze_manifest"]
            scorer = context["scorer"]
            batch_manifest = read_json(batch_manifest_path)
            model_entry = scorer.append_ledger(context["model_config"], manifest, {
                "entry_type": "SHADOW_RUN",
                "model_sha256": manifest["output"]["sha256"],
                "scorer_sha256": sha_file(ROOT / "scripts/research/score_full_history_c1_b_shadow_v1.py"),
                "input_sha256": input_sha,
                "batch_manifest_path": batch_manifest_path.as_posix(),
                "batch_manifest_sha256": sha_file(batch_manifest_path),
                "predictions_sha256": sha_file(predictions),
                "rows": int(batch_manifest["rows"]),
                "station_counts": batch_manifest["station_counts"],
                "minimum_event_local_date": batch_manifest["minimum_event_local_date"],
                "maximum_event_local_date": batch_manifest["maximum_event_local_date"],
                "fit_performed": False,
                "model_modified": False,
            })

        manifest_relative = Path(config["event_manifests"]) / f"{validated['event_id']}.json"
        event_manifest_path = resolve_project_path(manifest_relative.as_posix(), purpose="event output manifest")
        event_manifest = {
            "schema_version": 1,
            "status": "SHADOW_EVENT_ACCEPTED",
            "experiment_id": config["experiment_id"],
            "event_id": validated["event_id"],
            "event_json_path": project_relative(event_path),
            "event_json_sha256": sha_file(event_path),
            "decision_key": {
                "station": validated["station"],
                "event_local_date": validated["event_local_date"],
                "decision_time_utc": validated["decision_time_utc"],
            },
            "feature_builder": validated["feature_builder"],
            "source_receipts": validated["source_receipts"],
            "canonical_model_input": {
                "path": project_relative(input_path),
                "bytes": len(input_bytes),
                "sha256": input_sha,
            },
            "producer_config_sha256": sha_file(context["config_path"]),
            "event_schema_sha256": sha_file(context["schema_path"]),
            "producer_sha256": sha_file(Path(__file__)),
            "model_config_sha256": sha_file(resolve_project_path(config["model_config_path"], purpose="model config")),
            "freeze_manifest_sha256": config["freeze_manifest_sha256"],
            "settlement_window_rules_sha256": config["settlement_window_rules_sha256"],
            "frozen_artifact_paths": {
                key: repository_relative(path)
                for key, path in context["frozen_artifact_paths"].items()
            },
            "frozen_model_sha256": context["freeze_manifest"]["output"]["sha256"],
            "frozen_scorer_sha256": sha_file(ROOT / "scripts/research/score_full_history_c1_b_shadow_v1.py"),
            "shadow_batch_manifest": {
                "path": project_relative(batch_manifest_path),
                "bytes": batch_manifest_path.stat().st_size,
                "sha256": sha_file(batch_manifest_path),
            },
            "prediction_distribution": {
                "path": project_relative(predictions),
                "bytes": predictions.stat().st_size,
                "sha256": sha_file(predictions),
            },
            "model_shadow_ledger_entry_hash": model_entry["entry_hash"],
            "fit_performed": False,
            "model_modified": False,
            "labels_or_market_data_read": False,
        }
        event_manifest_bytes = canonical_bytes(event_manifest)
        atomic_write(event_manifest_path, event_manifest_bytes)
        manifest_sha = sha_bytes(event_manifest_bytes)
        append_event_entry(ledger_path, entries, {
            "entry_type": "SHADOW_EVENT",
            "event_id": validated["event_id"],
            "event_hash": validated["event_id"],
            **decision_key_fields(decision_key),
            "input_sha256": input_sha,
            "event_manifest_path": manifest_relative.as_posix(),
            "event_manifest_sha256": manifest_sha,
            "predictions_sha256": event_manifest["prediction_distribution"]["sha256"],
            "model_shadow_ledger_entry_hash": model_entry["entry_hash"],
            "fit_performed": False,
            "model_modified": False,
        })
        return event_manifest


def decision_key_fields(key: tuple[str, str, str]) -> dict[str, str]:
    return {"station": key[0], "event_local_date": key[1], "decision_time_utc": key[2]}


def scan_inbox(context: dict[str, Any]) -> list[dict[str, Any]]:
    inbox = resolve_project_path(context["config"]["event_inbox"], purpose="event inbox")
    inbox.mkdir(parents=True, exist_ok=True)
    paths = sorted(inbox.glob("*.json"))
    outputs = []
    for path in paths:
        outputs.append(process_event(path, context))
    return outputs


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--input", type=Path, help="process one complete event JSON")
    mode.add_argument("--scan-inbox", action="store_true", help="process all complete JSON events once")
    mode.add_argument("--watch", action="store_true", help="poll the inbox and process new events")
    args = parser.parse_args()
    context = load_context(args.config)
    if args.input:
        outputs = [process_event(args.input.resolve(), context)]
    elif args.scan_inbox:
        outputs = scan_inbox(context)
    else:
        interval = float(context["config"]["watch_poll_seconds"])
        if interval <= 0 or interval > 60:
            raise ProducerError("watch_poll_seconds must be in (0, 60]")
        seen: set[str] = set()
        while True:
            inbox = resolve_project_path(context["config"]["event_inbox"], purpose="event inbox")
            inbox.mkdir(parents=True, exist_ok=True)
            for event_path in sorted(inbox.glob("*.json")):
                if event_path.stem in seen:
                    continue
                result = process_event(event_path, context)
                print(json.dumps(result, sort_keys=True), flush=True)
                seen.add(result["event_id"])
            time.sleep(interval)
    print(json.dumps(outputs, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except ProducerError as exc:
        print(f"producer rejected input: {exc}", file=sys.stderr)
        raise SystemExit(2)
