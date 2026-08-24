"""Resume checks shared by compact NOAA model backfill collectors."""

from __future__ import annotations

import hashlib
import re
from pathlib import Path, PurePosixPath
from typing import Any, Mapping


_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")


def stored_artifact_matches(
    terminal_row: Mapping[str, Any], output_dir: Path
) -> bool:
    """Return whether an ``ok`` terminal row still has its exact artifact."""
    if terminal_row.get("status") != "ok":
        return True
    try:
        raw_path = str(terminal_row["stored_object_path"])
        expected_size = int(terminal_row["stored_object_bytes"])
        expected_sha256 = str(terminal_row["stored_object_sha256"])
    except (KeyError, TypeError, ValueError):
        return False
    relative = PurePosixPath(raw_path)
    if (
        not raw_path
        or relative.is_absolute()
        or ".." in relative.parts
        or expected_size < 0
        or not _SHA256_RE.fullmatch(expected_sha256)
    ):
        return False
    root = output_dir.resolve()
    path = (root / Path(*relative.parts)).resolve()
    if not path.is_relative_to(root) or not path.is_file():
        return False
    try:
        if path.stat().st_size != expected_size:
            return False
        digest = hashlib.sha256()
        with path.open("rb") as handle:
            for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                digest.update(chunk)
        return digest.hexdigest() == expected_sha256
    except OSError:
        return False
