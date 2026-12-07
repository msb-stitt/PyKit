"""Each scenario in scenarios/, run by PyKit and compared with AdvantageKit's trace of it in
traces/, which java/'s ScenarioTraceTest holds and writes. Numbers agree within TOLERANCE, in
each value's unit, unless the scenario names its own. A scenario naming entries to replay has its
robot replay its own log, and that log is compared too."""

import json
import math
from pathlib import Path
from typing import Any

import pytest
from wpilog import DataLogReader

import logtrace
import runner

E2E = Path(__file__).parent
TOLERANCE = 1e-9
SCENARIOS = sorted(p.stem for p in (E2E / "scenarios").glob("*.json"))


@pytest.mark.parametrize("name", SCENARIOS)
def test_scenario_matches_advantagekit(name: str, tmp_path: Path):
    scenario = json.loads((E2E / "scenarios" / f"{name}.json").read_text())
    log = tmp_path / f"{name}.wpilog"
    runner.run(scenario, str(log))
    ours = {
        "log": logtrace.decode(
            str(log), scenario["compare"], tuple(scenario.get("typesOnly", ()))
        )
    }
    if "replay" in scenario:
        replay = tmp_path / f"{name}_replay.wpilog"
        runner.replay(scenario, str(replay), str(log))
        ours["replay"] = logtrace.decode(str(replay), scenario["replay"])
        assert_replayed(str(log), str(replay), scenario["replay"])
    ours = {
        part: comparable(json.loads(json.dumps(entries)))
        for part, entries in ours.items()
    }
    theirs = json.loads((E2E / "traces" / f"{name}.json").read_text())
    theirs = {part: comparable(entries) for part, entries in theirs.items()}
    difference = first_difference(theirs, ours, scenario.get("tolerance", TOLERANCE))
    assert difference is None, difference


def test_record_times_are_the_logged_timestamps(tmp_path: Path):
    """PyKit's timestamps are nanoseconds, as AdvantageKit's are, and WPILib 2027's DataLog holds a
    record's time to the microsecond: each is its cycle's timestamp cut to whole microseconds.
    """
    scenario = json.loads((E2E / "scenarios" / "replay_drive.json").read_text())
    log = tmp_path / "replay_drive.wpilog"
    runner.run(scenario, str(log))
    timestamps = [
        (record.get_timestamp(), record.get_integer())
        for record in DataLogReader(str(log))
        if not record.is_control() and record.get_entry() == timestampEntry(str(log))
    ]
    assert len(timestamps) > 1
    for recordTime, timestamp in timestamps:
        assert recordTime == timestamp // 1000 * 1000


def timestampEntry(log: str) -> int:
    """The id of the log's /Timestamp entry."""
    for record in DataLogReader(log):
        if record.is_start() and record.get_start_data().name == "/Timestamp":
            return record.get_start_data().entry
    raise AssertionError("the log has no /Timestamp")


def assert_replayed(log: str, replay: str, prefixes: list[str]) -> None:
    """Fails unless each output the robot recorded under the replay's prefixes is recorded alike,
    record for record, by its replay, but for the log's last cycle, which AdvantageKit's replay
    ends before; and changes, so that an output replayed as a constant fails."""
    outputs = [
        "/RealOutputs/" + p.removeprefix("/ReplayOutputs/")
        for p in prefixes
        if p.startswith("/ReplayOutputs/")
    ]
    recorded = logtrace.decode(log, outputs)
    replayed = logtrace.decode(replay, ["/ReplayOutputs/"])
    assert recorded
    for name, entry in recorded.items():
        key = name.removeprefix("/RealOutputs/")
        assert len({json.dumps(value) for _, value in entry["records"]}) > 1, key
        replays = replayed["/ReplayOutputs/" + key]["records"]
        assert len(replays) >= len(entry["records"]) - 1, key
        assert replays == entry["records"][: len(replays)], key


def comparable(entries: dict[str, dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """The entries with their metadata read as JSON, where it is JSON, and a source of PyKit taken
    for AdvantageKit's: each library names itself as the log's source."""
    for entry in entries.values():
        entry["metadata"] = _comparableMetadata(entry["metadata"])
        for change in entry.get("metadataChanges", []):
            change[1] = _comparableMetadata(change[1])
    return entries


def _comparableMetadata(metadata: str) -> Any:
    try:
        parsed = json.loads(metadata)
    except json.JSONDecodeError:
        return metadata
    if isinstance(parsed, dict) and parsed.get("source") == "PyKit":
        parsed["source"] = "AdvantageKit"
    return parsed


def first_difference(
    java: Any, python: Any, tolerance: float, at: str = ""
) -> str | None:
    """Where python first parts from java, or None: numbers within tolerance, the rest equal."""
    if _isNumber(java) and _isNumber(python):
        if math.isclose(java, python, rel_tol=0, abs_tol=tolerance):
            return None
        return f"{at}: Java {java!r}, Python {python!r}, by {abs(java - python):.3g}"
    if isinstance(java, dict) and isinstance(python, dict):
        return _firstDifferenceInDicts(java, python, tolerance, at)
    if isinstance(java, list) and isinstance(python, list):
        return _firstDifferenceInLists(java, python, tolerance, at)
    return None if java == python else f"{at}: Java {java!r}, Python {python!r}"


def _isNumber(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _firstDifferenceInDicts(
    java: dict[str, Any], python: dict[str, Any], tolerance: float, at: str
) -> str | None:
    if java.keys() != python.keys():
        return (
            f"{at}: only Java has {sorted(java.keys() - python.keys())}, "
            f"only Python has {sorted(python.keys() - java.keys())}"
        )
    for key in java:
        difference = first_difference(java[key], python[key], tolerance, f"{at}/{key}")
        if difference is not None:
            return difference
    return None


def _firstDifferenceInLists(
    java: list[Any], python: list[Any], tolerance: float, at: str
) -> str | None:
    for i, (j, p) in enumerate(zip(java, python)):
        difference = first_difference(j, p, tolerance, f"{at}[{i}]")
        if difference is not None:
            return difference
    if len(java) != len(python):
        return f"{at}: Java has {len(java)}, Python {len(python)}"
    return None
