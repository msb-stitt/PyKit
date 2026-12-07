"""A log decoded for comparison, as java/src/test/java/pykit/e2e/LogTrace.java decodes one.

Each entry whose name starts with one of the given prefixes, by name, with its type, its metadata,
each change to its metadata with its timestamp, and its records, each a timestamp and a value. A
timestamp is from the log's first data record's, and a /Timestamp value from its first, since the
simulation's clock starts at the computer's.
"""

import math
import struct
from typing import Any

from wpilog import DataLogReader, DataLogRecord

ARRAYS = {
    "boolean[]": "get_boolean_array",
    "int64[]": "get_integer_array",
    "float[]": "get_float_array",
    "double[]": "get_double_array",
    "string[]": "get_string_array",
}


def decode(
    path: str, prefixes: list[str], typesOnly: tuple[str, ...] = ()
) -> dict[str, dict[str, Any]]:
    """The entries of the log at path whose names start with one of prefixes, with no records for
    those whose names start with one of typesOnly, whose values the two libraries read from
    different sources."""
    byId: dict[int, dict[str, Any]] = {}
    trace: dict[str, dict[str, Any]] = {}
    base = None
    timestampBase = None
    timestampId = -1
    for record in DataLogReader(path):
        if base is None and not record.is_control():
            base = record.get_timestamp()
        if record.is_start():
            start = record.get_start_data()
            if start.name == "/Timestamp":
                timestampId = start.entry
            if any(start.name.startswith(p) for p in prefixes):
                entry = {"type": start.type, "metadata": start.metadata, "records": []}
                byId[start.entry] = entry
                trace[start.name] = entry
        elif record.is_set_metadata():
            data = record.get_set_metadata_data()
            if data.entry in byId:
                byId[data.entry].setdefault("metadataChanges", []).append(
                    [record.get_timestamp() - base, data.metadata]
                )
        elif not record.is_control() and record.get_entry() in byId:
            entry = byId[record.get_entry()]
            value = _value(record, entry["type"])
            if record.get_entry() == timestampId:
                if timestampBase is None:
                    timestampBase = value
                value -= timestampBase
            entry["records"].append([record.get_timestamp() - base, value])
    for name, entry in trace.items():
        if name.startswith(typesOnly):
            entry["records"] = []
    return dict(sorted(trace.items()))


SCALARS = {
    "boolean": "get_boolean",
    "int64": "get_integer",
    "string": "get_string",
    "json": "get_string",
}


def _value(record: DataLogRecord, entryType: str) -> Any:
    """A record's value as JSON holds it: a number not finite as its name, bytes as hex."""
    if entryType in SCALARS:
        return getattr(record, SCALARS[entryType])()
    if entryType == "float":
        return _number(record.get_float())
    if entryType == "double":
        return _number(record.get_double())
    if entryType in ARRAYS:
        values = list(getattr(record, ARRAYS[entryType])())
        return (
            [_number(v) for v in values]
            if entryType in ("float[]", "double[]")
            else values
        )
    return _struct(entryType, bytes(record.get_raw()))


# The doubles of each struct a trace reads as numbers, by its name
STRUCT_DOUBLES = {"Pose2d": 3, "Translation2d": 2, "Rotation2d": 1}


def _struct(entryType: str, raw: bytes) -> Any:
    """A struct of doubles as its numbers, an array of them as a list of each one's, so that they
    compare within a tolerance; any other bytes as hex."""
    name = entryType.removeprefix("struct:").removesuffix("[]")
    if not entryType.startswith("struct:") or name not in STRUCT_DOUBLES:
        return raw.hex()
    size = 8 * STRUCT_DOUBLES[name]
    structs = [
        [
            _number(v)
            for v in struct.unpack(f"<{STRUCT_DOUBLES[name]}d", raw[i : i + size])
        ]
        for i in range(0, len(raw), size)
    ]
    return structs if entryType.endswith("[]") else structs[0]


def _number(v: float) -> float | str:
    if math.isfinite(v):
        return v
    return "NaN" if math.isnan(v) else ("Infinity" if v > 0 else "-Infinity")
