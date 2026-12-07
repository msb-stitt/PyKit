"""A robot that records, on its next cycle, each output a scenario's steps give it, as
java/src/test/java/pykit/e2e/robots/ValuesRobot.java does in Java. An output is a step's key, type
and value, and its unit where it has one."""

import queue
from typing import Any, Callable

from wpimath import Pose2d, Rotation2d, Translation2d

from robots import startLogger

from pykit.loggedrobot import LoggedRobot
from pykit.logger import Logger

# The outputs the steps have given and the robot has not yet recorded
PENDING: "queue.SimpleQueue[dict[str, Any]]" = queue.SimpleQueue()


class ValuesRobot(LoggedRobot):
    def __init__(self, log: str, replayOf: str | None = None) -> None:
        """A robot logging to log, replaying replayOf's log unless it is None."""
        super().__init__()
        startLogger(self, log, replayOf)

    def robot_periodic(self) -> None:
        while not PENDING.empty():
            output = PENDING.get()
            Logger.recordOutput(output["key"], _value(output), unit=output.get("unit"))


def _value(output: dict[str, Any]) -> Any:
    """An output's value as PyKit takes it; a type not named here is its JSON value."""
    return CONVERSIONS.get(output["type"], lambda value: value)(output["value"])


def _number(value: Any) -> float:
    """A number, or one JSON cannot hold, such as NaN or -0.0, given as its name."""
    return float(value)


def _pose(value: list[Any]) -> Pose2d:
    return Pose2d(_number(value[0]), _number(value[1]), Rotation2d(_number(value[2])))


# Each output type's value, from its JSON value, where the two are not the same
CONVERSIONS: dict[str, Callable[[Any], Any]] = {
    "double": _number,
    "raw": bytes.fromhex,
    "double[]": lambda value: [_number(v) for v in value],
    "Pose2d": _pose,
    "Pose2d[]": lambda value: [_pose(v) for v in value],
    "Translation2d": lambda value: Translation2d(_number(value[0]), _number(value[1])),
    "Rotation2d": lambda value: Rotation2d(_number(value)),
}
