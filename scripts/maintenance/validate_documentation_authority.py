"""Fail closed when the repository's documentation authority system drifts."""

from __future__ import annotations

import re
import sys
from pathlib import Path
from urllib.parse import unquote


LIVING_DOCUMENTS = (
    "README.md",
    "AGENTS.md",
    "MASTER_PROMPT.md",
    "PROJECT_STATUS.md",
    "WORKFLOW.md",
    "NEXT_ACTIONS.md",
    "DECISIONS.md",
    "PROJECT_STRUCTURE.md",
    "docs/DOCUMENTATION.md",
    "reports/research/INDEX.md",
)

RETIRED_ROOT_DOCUMENTS = (
    "LOOP_STATE.md",
    "RESEARCH_DIRECTIONS.md",
    "SCAFFOLD_MIGRATION_NOTES.md",
    "experiment_log.md",
)

REQUIRED_ARCHIVE = (
    "docs/archive/README.md",
    "docs/archive/LOOP_STATE_2026-07-13.md",
    "docs/archive/MASTER_PROMPT_pre_2026-09-07.md",
    "docs/archive/NEXT_ACTIONS_pre_2026-09-07.md",
    "docs/archive/RESEARCH_DIRECTIONS_2026-07-26.md",
    "docs/archive/WORKFLOW_through_2026-09-06.md",
)

REQUIRED_TEXT = {
    "README.md": (
        "Start here",
        "docs/DOCUMENTATION.md",
        "reports/research/INDEX.md",
    ),
    "AGENTS.md": (
        "Required reading order",
        "Files under `docs/archive/` are historical",
        "exact **05:00 local**",
        "intended live design is\nevent-driven",
        "Do not merge to `main` unless the user explicitly requests it",
    ),
    "MASTER_PROMPT.md": (
        "Status: **CANONICAL POLICY**",
        "event-driven",
        "isolated `codex/` branch or worktree",
    ),
    "PROJECT_STATUS.md": ("Status: **CANONICAL CURRENT STATE**",),
    "WORKFLOW.md": (
        "Status: **CANONICAL PIPELINE AND GATES**",
        "event-driven",
    ),
    "NEXT_ACTIONS.md": ("Status: **CANONICAL ACTIVE QUEUE**",),
    "DECISIONS.md": ("Status: **CANONICAL DECISION REGISTER**",),
    "docs/DOCUMENTATION.md": (
        "Authority order",
        "Recency alone does not confer authority",
    ),
}

FORBIDDEN_LIVING_TEXT = (
    "git push origin main",
    "LOOP_STATE.md` owns",
    "RESEARCH_DIRECTIONS.md` owns",
)

LINK_PATTERN = re.compile(r"\[[^\]]+\]\(([^)]+)\)")


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8-sig")


def _local_link_target(document: Path, raw_target: str) -> Path | None:
    target = raw_target.strip().strip("<>")
    if not target or target.startswith(("#", "http://", "https://", "mailto:")):
        return None
    target = unquote(target.split("#", 1)[0])
    if not target:
        return None
    return (document.parent / target).resolve()


def validate(root: Path) -> list[str]:
    """Return human-readable authority violations under ``root``."""
    root = root.resolve()
    errors: list[str] = []

    for relative in LIVING_DOCUMENTS:
        path = root / relative
        if not path.is_file():
            errors.append(f"missing living document: {relative}")

    for relative in RETIRED_ROOT_DOCUMENTS:
        if (root / relative).exists():
            errors.append(f"retired document still exists at repository root: {relative}")

    for relative in REQUIRED_ARCHIVE:
        if not (root / relative).is_file():
            errors.append(f"missing archived predecessor: {relative}")

    for relative, required_fragments in REQUIRED_TEXT.items():
        path = root / relative
        if not path.is_file():
            continue
        text = _read(path)
        for fragment in required_fragments:
            if fragment not in text:
                errors.append(f"{relative} is missing required authority text: {fragment!r}")

    for relative in LIVING_DOCUMENTS:
        path = root / relative
        if not path.is_file():
            continue
        text = _read(path)
        for fragment in FORBIDDEN_LIVING_TEXT:
            if fragment in text:
                errors.append(f"{relative} contains retired or unsafe instruction: {fragment!r}")
        for raw_target in LINK_PATTERN.findall(text):
            target = _local_link_target(path, raw_target)
            if target is not None and not target.exists():
                errors.append(f"{relative} has a broken local link: {raw_target}")

    return errors


def main() -> int:
    root = Path(__file__).resolve().parents[2]
    errors = validate(root)
    if errors:
        for error in errors:
            print(f"ERROR: {error}", file=sys.stderr)
        return 1
    print("documentation authority validation: PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
