"""A LoggedRobot's log replays to the same outputs.

tests/replay_robot is driven in simulation by `robotpy test`, writing sim.wpilog, and then
replayed from it by `robotpy sim --nogui`, writing replay.wpilog. Each of its outputs under
RealOutputs/Out in the first must equal the same output under ReplayOutputs/Out in the second,
record by record, timestamps included.
"""

import os
import subprocess
import sys
from pathlib import Path

from wpilog import DataLogReader

ROBOT_DIR = Path(__file__).parent / "replay_robot"

GETTERS = {
    "boolean": "get_boolean",
    "int64": "get_integer",
    "double": "get_double",
    "string": "get_string",
    "int64[]": "get_integer_array",
    "double[]": "get_double_array",
}


def _run_robot(mode: str, logDir: Path, *args: str) -> subprocess.CompletedProcess:
    env = dict(os.environ, PYKIT_TEST_MODE=mode, PYKIT_TEST_LOG_DIR=str(logDir))
    return subprocess.run(
        [sys.executable, "-m", "robotpy", *args],
        cwd=ROBOT_DIR,
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )


def _readOutputs(path: Path, prefix: str) -> dict[str, list]:
    """Each entry under prefix, as its list of (timestamp, value) records."""
    names: dict[int, str] = {}
    getters: dict[int, str] = {}
    outputs: dict[str, list] = {}
    for record in DataLogReader(str(path)):
        if record.is_start():
            start = record.get_start_data()
            if start.name.startswith(prefix):
                names[start.entry] = start.name[len(prefix) :]
                getters[start.entry] = GETTERS[start.type]
        elif not record.is_control() and record.get_entry() in names:
            value = getattr(record, getters[record.get_entry()])()
            outputs.setdefault(names[record.get_entry()], []).append(
                (record.get_timestamp(), value)
            )
    return outputs


def test_log_replays_to_the_same_outputs(tmp_path: Path):
    sim = _run_robot("sim", tmp_path, "test", "--", "-q")
    assert sim.returncode == 0, sim.stdout + sim.stderr

    # RobotPy reports a LoggedRobot ending its loop at the end of the log as an
    # "Unexpected return from start_competition()", and exits 1.
    replay = _run_robot("replay", tmp_path, "sim", "--nogui")
    assert "End of replay reached" in replay.stdout, replay.stdout + replay.stderr

    simOutputs = _readOutputs(tmp_path / "sim.wpilog", "/RealOutputs/Out/")
    replayOutputs = _readOutputs(tmp_path / "replay.wpilog", "/ReplayOutputs/Out/")

    # The drive changes each output, so an output replayed as a constant fails below.
    assert sorted(simOutputs) == [
        "Button1",
        "Button2",
        "Enabled",
        "POV",
        "Sum",
        "TimestampS",
    ]
    for key, records in simOutputs.items():
        assert len({value for _, value in records}) > 1, key
        assert replayOutputs.get(key) == records, key


def test_record_times_are_the_logged_timestamps(tmp_path: Path):
    """WPILib 2027's DataLog takes and gives record times in nanoseconds."""
    sim = _run_robot("sim", tmp_path, "test", "--", "-q")
    assert sim.returncode == 0, sim.stdout + sim.stderr

    timestamps = _readOutputs(tmp_path / "sim.wpilog", "/Timestamp")[""]
    assert len(timestamps) > 1
    for recordTime, timestampUs in timestamps:
        assert recordTime == timestampUs * 1000
