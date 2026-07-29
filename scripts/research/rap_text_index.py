"""Select a RAP Grid-130 field from NOAA's wgrib2-style text index."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime


class TextIndexError(RuntimeError):
    pass


@dataclass(frozen=True)
class TextIndexRecord:
    line: str
    start: int
    end: int

    @property
    def byte_range(self) -> str:
        return f"{self.start}-{self.end}"


def select_tmp2m(
    payload: bytes, cycle: datetime, forecast_hour: int
) -> TextIndexRecord:
    try:
        lines = payload.decode("ascii").splitlines()
    except UnicodeDecodeError as exc:
        raise TextIndexError("RAP Grid-130 index is not ASCII") from exc

    parsed: list[tuple[str, int, list[str]]] = []
    for raw_line in lines:
        line = raw_line.strip()
        if not line:
            continue
        fields = line.split(":")
        if len(fields) < 6:
            raise TextIndexError("RAP Grid-130 index line is malformed")
        try:
            offset = int(fields[1])
        except ValueError as exc:
            raise TextIndexError(
                "RAP Grid-130 index offset is invalid"
            ) from exc
        if offset < 0 or (parsed and offset < parsed[-1][1]):
            raise TextIndexError(
                "RAP Grid-130 index offsets are not monotonic"
            )
        parsed.append((line, offset, fields))

    candidates = [
        position
        for position, (_line, _offset, fields) in enumerate(parsed)
        if fields[3].strip() == "TMP"
        and fields[4].strip() == "2 m above ground"
    ]
    if len(candidates) != 1:
        raise TextIndexError(
            f"TMP:2 m candidate count is {len(candidates)}"
        )
    position = candidates[0]
    line, start, fields = parsed[position]
    if fields[2].strip() != f"d={cycle:%Y%m%d%H}":
        raise TextIndexError("RAP Grid-130 embedded cycle mismatch")
    expected_step = (
        "anl" if forecast_hour == 0 else f"{forecast_hour} hour fcst"
    )
    qualifiers = [value.strip() for value in fields[5:] if value.strip()]
    if expected_step not in qualifiers:
        raise TextIndexError("RAP Grid-130 embedded lead mismatch")

    next_offsets = [
        offset
        for _line, offset, _fields in parsed[position + 1 :]
        if offset > start
    ]
    if not next_offsets:
        raise TextIndexError("TMP:2 m is in the final GRIB message")
    return TextIndexRecord(
        line=line,
        start=start,
        end=next_offsets[0] - 1,
    )
