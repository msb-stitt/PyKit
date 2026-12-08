"""Holds a replay's outputs to the recorded ones.

Status: controlling. The check of PyKit's minimal sim-and-replay pair, in Python and in Java.

    python compare.py <recorded log> <replayed log> [key...]

Each key under /RealOutputs/ in the recorded log is held to the same key under /ReplayOutputs/ in
the replay's log, each value and its timestamp equal, cycle by cycle. The replay holds either every
recorded cycle or every one but the last, which AdvantageKit's replay does not run; it prints which,
and fails on any other difference.
"""

import sys
from typing import Any, Callable

from wpilog import DataLogReader, DataLogRecord

KEYS = ("Doubled",)
EVERY = "every cycle"
BUT_LAST = "every cycle but the last"

VALUE: dict[str, Callable[[DataLogRecord], Any]] = {
    "int64": DataLogRecord.get_integer,
    "double": DataLogRecord.get_double,
    "float": DataLogRecord.get_float,
    "boolean": DataLogRecord.get_boolean,
    "string": DataLogRecord.get_string,
}


def read(
    path: str, prefix: str, keys: tuple[str, ...]
) -> dict[str, list[tuple[int, Any]]]:
    """Each key's (timestamp, value) pairs under prefix in the log at path."""
    entries: dict[int, tuple[str, str]] = {}
    found: dict[str, list[tuple[int, Any]]] = {key: [] for key in keys}
    for record in DataLogReader(path):
        if record.is_control():
            if record.is_start():
                data = record.get_start_data()
                key = data.name[len(prefix) :]
                if data.name.startswith(prefix) and key in found:
                    entries[data.entry] = (key, data.type)
        elif record.get_entry() in entries:
            key, kind = entries[record.get_entry()]
            getter = VALUE.get(kind, DataLogRecord.get_raw)
            found[key].append((record.get_timestamp(), getter(record)))
    return found


def compare(recorded: str, replayed: str, keys: tuple[str, ...] = KEYS) -> str:
    """EVERY or BUT_LAST, the cycles the replay holds; raises AssertionError on a difference."""
    real = read(recorded, "/RealOutputs/", keys)
    replay = read(replayed, "/ReplayOutputs/", keys)
    held = set()
    for key in keys:
        r, p = real[key], replay[key]
        assert r, f"{key}: not in {recorded}"
        if p == r:
            held.add(EVERY)
        elif p == r[:-1]:
            held.add(BUT_LAST)
        else:
            at = next(
                (i for i, pair in enumerate(zip(r, p)) if pair[0] != pair[1]), len(p)
            )
            raise AssertionError(
                f"{key}: {len(r)} cycles recorded, {r[0][0]} to {r[-1][0]}; {len(p)} replayed, "
                f"{p[0][0] if p else None} to {p[-1][0] if p else None}; at cycle {at}, recorded "
                f"{r[at : at + 1]}, replayed {p[at : at + 1]}"
            )
    assert len(held) == 1, f"the keys differ: {sorted(held)}"
    return held.pop()


def main() -> None:
    """Compares the logs named on the command line."""
    keys = tuple(sys.argv[3:]) or KEYS
    print(
        f"{sys.argv[2]} replays {compare(sys.argv[1], sys.argv[2], keys)} of {sys.argv[1]}"
    )


if __name__ == "__main__":
    main()
