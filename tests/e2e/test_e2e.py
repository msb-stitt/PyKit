"""Each scenario in scenarios/, run by PyKit and compared with AdvantageKit's trace of it in
traces/, which java/'s ScenarioTraceTest holds and writes. Numbers agree within TOLERANCE, in
each value's unit, unless the scenario names its own. A scenario naming entries to replay has its
robot replay its own log, and that log is compared too."""

import json
import math
import os
import re
import shutil
import tempfile
from pathlib import Path
from typing import Any, Iterator

import pytest
from wpilog import DataLogReader

import logtrace
import runner

E2E = Path(__file__).parent
TOLERANCE = 1e-9
SCENARIOS = sorted(p.stem for p in (E2E / "scenarios").glob("*.json"))


@pytest.fixture(name="logDir")
def fixture_logDir() -> Iterator[Path]:
    """A folder for a scenario's logs, named without the user's name, which pytest's own puts in
    the path: PyKit logs its console, where the writer prints the path, and its logs are
    committed."""
    folder = Path(tempfile.mkdtemp(prefix="pykit-e2e-"))
    yield folder
    shutil.rmtree(folder)


@pytest.mark.parametrize("name", SCENARIOS)
def test_scenario_matches_advantagekit(name: str, logDir: Path):
    scenario = json.loads((E2E / "scenarios" / f"{name}.json").read_text())
    log = logDir / f"{name}.wpilog"
    named = None
    if scenario.get("logFolder"):
        folder = logDir / "logs"
        folder.mkdir()
        nt = runner.run(scenario, str(folder))
        (file,) = folder.glob("*.wpilog")
        file.rename(log)
        named = masked(file.name)
    else:
        nt = runner.run(scenario, str(log))
    ours: dict[str, Any] = {
        "log": logtrace.decode(
            str(log), scenario["compare"], tuple(scenario.get("typesOnly", ()))
        )
    }
    if "replay" in scenario:
        replay = logDir / f"{name}_replay.wpilog"
        runner.replay(scenario, str(replay), str(log))
        ours["replay"] = logtrace.decode(str(replay), scenario["replay"])
        assert_replayed(str(log), str(replay), scenario["replay"])
    ours = {
        part: comparable(json.loads(json.dumps(entries)))
        for part, entries in ours.items()
    }
    if nt is not None:
        ours["nt"] = nt
    if named is not None:
        ours["file"] = named
    theirs = json.loads((E2E / "traces" / f"{name}.json").read_text())
    theirs = {
        part: comparable(entries) if part in ("log", "replay") else entries
        for part, entries in theirs.items()
    }
    difference = first_difference(theirs, ours, scenario.get("tolerance", TOLERANCE))
    assert difference is None, difference
    if "replay" in scenario:
        cross_replay(name, scenario, str(log), ours["log"], theirs["replay"], logDir)


def cross_replay(
    name: str,
    scenario: dict[str, Any],
    log: str,
    ours: dict[str, Any],
    theirs: dict[str, Any],
    tmp_path: Path,
) -> None:
    """With PARITY_WRITE set, keeps the log in traces/ as name.pykit.wpilog, for AdvantageKit to
    replay; otherwise holds that committed log to this run's, so that it is not stale. Then
    replays AdvantageKit's committed log, name.akit.wpilog, and holds what it replays to the
    trace's replay, as its own log's replay is held."""
    pykitLog = E2E / "traces" / f"{name}.pykit.wpilog"
    tolerance = scenario.get("tolerance", TOLERANCE)
    if os.environ.get("PARITY_WRITE"):
        shutil.copyfile(log, pykitLog)
    held = logtrace.decode(
        str(pykitLog), scenario["compare"], tuple(scenario.get("typesOnly", ()))
    )
    held = comparable(json.loads(json.dumps(held)))
    difference = first_difference(held, ours, tolerance, "committed PyKit log")
    assert difference is None, f"{difference}; write it again with PARITY_WRITE set"

    akitLog = str(E2E / "traces" / f"{name}.akit.wpilog")
    replay = tmp_path / f"{name}_akit_replay.wpilog"
    runner.replay(scenario, str(replay), akitLog)
    replayed = comparable(
        json.loads(json.dumps(logtrace.decode(str(replay), scenario["replay"])))
    )
    difference = first_difference(
        theirs, replayed, tolerance, "AdvantageKit's log replayed"
    )
    assert difference is None, difference
    assert_replayed(akitLog, str(replay), scenario["replay"], tolerance)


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


def assert_replayed(
    log: str, replay: str, prefixes: list[str], tolerance: float = 0.0
) -> None:
    """Fails unless each output the robot recorded under the replay's prefixes is recorded alike,
    record for record, by its replay, but for the log's last cycle, which AdvantageKit's replay
    ends before; and that under each prefix some output changes, so that outputs replayed as
    constants fail. Numbers agree within
    tolerance: exactly when a library replays its own log."""
    outputs = [
        "/RealOutputs/" + p.removeprefix("/ReplayOutputs/")
        for p in prefixes
        if p.startswith("/ReplayOutputs/")
    ]
    recorded = logtrace.decode(log, outputs)
    replayed = logtrace.decode(replay, ["/ReplayOutputs/"])
    for prefix in outputs:
        assert any(
            len({json.dumps(value) for _, value in entry["records"]}) > 1
            for name, entry in recorded.items()
            if name.startswith(prefix)
        ), prefix
    for name, entry in recorded.items():
        key = name.removeprefix("/RealOutputs/")
        replays = replayed["/ReplayOutputs/" + key]["records"]
        assert len(replays) >= len(entry["records"]) - 1, key
        difference = first_difference(
            entry["records"][: len(replays)], replays, tolerance, key
        )
        assert difference is None, difference


def masked(filename: str) -> str:
    """A log's name with its library's prefix, its date and its random identifier masked, as
    java/'s ScenarioTraceTest masks it."""
    filename = re.sub(r"^(akit|pykit)_", "LIBRARY_", filename)
    filename = re.sub(r"\d\d-\d\d-\d\d_\d\d-\d\d-\d\d", "DATE", filename)
    return re.sub(r"[0-9a-f]{16}", "IDENTIFIER", filename)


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
