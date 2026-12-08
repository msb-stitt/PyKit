"""spiresRobot2026's sim-and-replay scenario, the least of it.

Two tests, each in its own process under RobotPy's isolated tests, ordered by pytest-order: the first
runs the robot in simulation and logs it, the second replays that log and holds its outputs to the
recorded ones. SIM_REPLAY_EXPECT names the cycles the replay is to hold, as compare.py names them;
spiresRobot2026's test holds every cycle.
"""

import os
import pathlib

import pytest

from compare import EVERY, compare
from robot import RECORDED

REPLAYED = RECORDED[: -len(".wpilog")] + "_sim.wpilog"


@pytest.fixture(name="simulating")
def fixture_simulating(monkeypatch: pytest.MonkeyPatch) -> None:
    """The robot simulated, writing a log of its own."""
    monkeypatch.delenv("LOG_PATH", raising=False)
    for old in (RECORDED, REPLAYED):
        pathlib.Path(old).unlink(missing_ok=True)


@pytest.fixture(name="replaying")
def fixture_replaying(monkeypatch: pytest.MonkeyPatch) -> None:
    """The robot replaying the simulation's log."""
    monkeypatch.setenv("LOG_PATH", RECORDED)


@pytest.mark.order(1)
def test_sim(simulating, control, robot) -> None:  # pylint: disable=unused-argument
    """The simulation runs disabled for a second, and its log is written."""
    with control.run_robot():
        control.step_timing(seconds=1.0, autonomous=False, enabled=False)
    assert pathlib.Path(RECORDED).exists()


@pytest.mark.order(2)
def test_replay(replaying, control, robot) -> None:  # pylint: disable=unused-argument
    """The replay runs to its log's end, and its outputs are the recorded ones."""
    with control.run_robot():
        pass
    held = compare(RECORDED, REPLAYED)
    print(f"the replay holds {held}")
    assert held == os.environ.get("SIM_REPLAY_EXPECT", EVERY)
