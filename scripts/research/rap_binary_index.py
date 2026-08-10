"""Parse NOAA RAP's NCEP binary GRIB2 index and select 2 m temperature."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone


HEADER_BYTES = 162


class BinaryIndexError(RuntimeError):
    pass


@dataclass(frozen=True)
class BinaryIndexRecord:
    record_number: int
    grib_start: int
    grib_message_bytes: int
    field_number: int
    grib_edition: int
    discipline: int
    reference_time_utc: datetime
    product_definition_template: int
    parameter_category: int
    parameter_number: int
    forecast_time_unit: int
    forecast_time: int
    first_surface_type: int
    first_surface_scale_factor: int
    first_surface_scaled_value: int

    @property
    def grib_end(self) -> int:
        return self.grib_start + self.grib_message_bytes - 1

    @property
    def byte_range(self) -> str:
        return f"{self.grib_start}-{self.grib_end}"


def _uint(payload: bytes, start: int, width: int) -> int:
    end = start + width
    if start < 0 or end > len(payload):
        raise BinaryIndexError("binary index integer is out of bounds")
    return int.from_bytes(payload[start:end], "big", signed=False)


def _section(
    record: bytes, start: int, expected_number: int
) -> tuple[bytes, int]:
    length = _uint(record, start, 4)
    end = start + length
    if length < 5 or end > len(record):
        raise BinaryIndexError("binary index contains invalid section length")
    value = record[start:end]
    if value[4] != expected_number:
        raise BinaryIndexError(
            f"expected GRIB section {expected_number}, got {value[4]}"
        )
    return value, end


def _parse_record(
    record: bytes, record_number: int
) -> BinaryIndexRecord:
    if len(record) < 49:
        raise BinaryIndexError("binary index record is too short")
    if _uint(record, 0, 4) != len(record):
        raise BinaryIndexError("binary index record length mismatch")
    if record[40] != 2:
        raise BinaryIndexError("binary index record is not GRIB edition 2")

    section1, position = _section(record, 44, 1)
    section3, position = _section(record, position, 3)
    del section3
    section4, _position = _section(record, position, 4)
    if len(section1) < 19:
        raise BinaryIndexError("GRIB identification section is too short")
    try:
        reference = datetime(
            _uint(section1, 12, 2),
            section1[14],
            section1[15],
            section1[16],
            section1[17],
            section1[18],
            tzinfo=timezone.utc,
        )
    except ValueError as exc:
        raise BinaryIndexError(
            "GRIB identification time is invalid"
        ) from exc

    if len(section4) < 28:
        raise BinaryIndexError("GRIB product definition is too short")
    return BinaryIndexRecord(
        record_number=record_number,
        grib_start=_uint(record, 4, 4),
        grib_message_bytes=_uint(record, 32, 8),
        field_number=_uint(record, 42, 2),
        grib_edition=record[40],
        discipline=record[41],
        reference_time_utc=reference,
        product_definition_template=_uint(section4, 7, 2),
        parameter_category=section4[9],
        parameter_number=section4[10],
        forecast_time_unit=section4[17],
        forecast_time=_uint(section4, 18, 4),
        first_surface_type=section4[22],
        first_surface_scale_factor=section4[23],
        first_surface_scaled_value=_uint(section4, 24, 4),
    )


def parse_binary_index(payload: bytes) -> list[BinaryIndexRecord]:
    if len(payload) < HEADER_BYTES:
        raise BinaryIndexError("binary index is shorter than its headers")
    if payload[:7] != b"!GFHDR!":
        raise BinaryIndexError("binary index header magic is missing")
    if payload[81:89] != b"IX1FORM:":
        raise BinaryIndexError("only NCEP binary index version 1 is supported")
    try:
        skip = int(payload[89:99].decode("ascii"))
        record_bytes = int(payload[99:109].decode("ascii"))
        record_count = int(payload[109:119].decode("ascii"))
    except (UnicodeDecodeError, ValueError) as exc:
        raise BinaryIndexError("binary index header counts are invalid") from exc
    if skip != HEADER_BYTES:
        raise BinaryIndexError("binary index has an unexpected header size")
    if record_bytes != len(payload) - skip:
        raise BinaryIndexError("binary index total record bytes mismatch")

    records: list[BinaryIndexRecord] = []
    position = skip
    for record_number in range(1, record_count + 1):
        length = _uint(payload, position, 4)
        end = position + length
        if length <= 0 or end > len(payload):
            raise BinaryIndexError("binary index record boundary is invalid")
        records.append(
            _parse_record(payload[position:end], record_number)
        )
        position = end
    if position != len(payload):
        raise BinaryIndexError("binary index has unconsumed trailing bytes")
    return records


def select_tmp2m(
    payload: bytes, cycle: datetime, forecast_hour: int
) -> BinaryIndexRecord:
    cycle = cycle.astimezone(timezone.utc)
    candidates = [
        row
        for row in parse_binary_index(payload)
        if row.discipline == 0
        and row.reference_time_utc == cycle
        and row.product_definition_template == 0
        and row.parameter_category == 0
        and row.parameter_number == 0
        and row.forecast_time_unit == 1
        and row.forecast_time == forecast_hour
        and row.first_surface_type == 103
        and row.first_surface_scale_factor == 0
        and row.first_surface_scaled_value == 2
    ]
    if len(candidates) != 1:
        raise BinaryIndexError(
            f"TMP:2 m candidate count is {len(candidates)}"
        )
    selected = candidates[0]
    if selected.grib_start < 0 or selected.grib_message_bytes <= 0:
        raise BinaryIndexError("TMP:2 m byte range is invalid")
    return selected
