"""A robot whose inputs, of each type autolog takes, are set by a scenario's steps, as
java/src/test/java/pykit/e2e/robots/InputsRobot.java is in Java. It records each input again as an
output, so a replay shows what it read back; offers autolog_output methods, of a number and a struct; raises the alerts
the steps give it; and asks for a REV power distribution module 1 to be logged."""

import queue
from dataclasses import dataclass, field
from typing import Any

from wpilib import PowerDistribution
from wpimath import Pose2d, Rotation2d
from wpiutil import Alert

from robots import startLogger

from pykit.autolog import autolog, autolog_output, autologgable_output
from pykit.inputs.loggablepowerdistribution import LoggedPowerDistribution
from pykit.loggedrobot import LoggedRobot
from pykit.logger import Logger

# The inputs and alerts the steps have given and the robot has not yet taken
PENDING: "queue.SimpleQueue[dict[str, Any]]" = queue.SimpleQueue()


@autolog
@dataclass
class AllInputs:
    """The robot's inputs, one field of each type, each list starting with one element: PyKit does
    not log an empty list as a key's first value, which has no element type."""

    number: float = 0.0
    integer: int = 0
    flag: bool = False
    text: str = ""
    numbers: list[float] = field(default_factory=lambda: [0.0])
    integers: list[int] = field(default_factory=lambda: [0])
    flags: list[bool] = field(default_factory=lambda: [False])
    texts: list[str] = field(default_factory=lambda: [""])
    pose: Pose2d = field(default_factory=Pose2d)
    poses: list[Pose2d] = field(default_factory=lambda: [Pose2d()])


@autologgable_output
class InputsRobot(LoggedRobot):
    def __init__(self, log: str, replayOf: str | None = None) -> None:
        """A robot logging to log, replaying replayOf's log unless it is None."""
        super().__init__()
        self.inputs = AllInputs()
        self.alerts: dict[str, Alert] = {}
        LoggedPowerDistribution.getInstance(0, 1, PowerDistribution.ModuleType.REV)
        startLogger(self, log, replayOf)

    @autolog_output("Auto/Sum")
    def sum(self) -> float:
        """The number and the integer's sum."""
        return self.inputs.number + self.inputs.integer

    @autolog_output("Auto/Pose")
    def pose(self) -> Pose2d:
        """A pose from the number and the integer, a struct logged by autolog_output."""
        return Pose2d(self.inputs.number, self.inputs.integer, Rotation2d(0.5))

    def robot_periodic(self) -> None:
        while not PENDING.empty():
            step = PENDING.get()
            if step["op"] == "alert":
                self._alert(step)
            elif not Logger.isReplay():
                setattr(
                    self.inputs, step["field"], _value(step["field"], step["value"])
                )
        Logger.processInputs("Inputs", self.inputs)
        for name in (
            "number",
            "integer",
            "flag",
            "text",
            "numbers",
            "integers",
            "flags",
            "texts",
            "pose",
            "poses",
        ):
            Logger.recordOutput(
                "Echo/" + name[0].upper() + name[1:], getattr(self.inputs, name)
            )

    def _alert(self, step: dict[str, Any]) -> None:
        key = f"{step['group']}/{step['id']}"
        if key not in self.alerts:
            self.alerts[key] = Alert(
                step["group"],
                step["id"],
                step["text"],
                Alert.Level.__members__[step["level"]],
            )
        self.alerts[key].set(step["active"])


def _value(name: str, value: Any) -> Any:
    if name == "number":
        return float(value)
    if name == "numbers":
        return [float(v) for v in value]
    if name == "pose":
        return _pose(value)
    if name == "poses":
        return [_pose(v) for v in value]
    return value


def _pose(value: list[float]) -> Pose2d:
    return Pose2d(value[0], value[1], Rotation2d(value[2]))
