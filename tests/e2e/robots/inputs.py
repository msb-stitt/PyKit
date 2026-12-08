"""A robot whose inputs, of each type autolog takes, are set by a scenario's steps, as
java/src/test/java/pykit/e2e/robots/InputsRobot.java is in Java. It records each input again as an
output, so a replay shows what it read back; offers autolog_output methods, of a number and a struct; raises the alerts
the steps give it; and asks for a REV power distribution module 1 to be logged."""

import queue
from dataclasses import dataclass, field
from typing import Any

from wpilib import DriverStationBackend, PowerDistribution
from wpimath import Pose2d, Rotation2d
from wpiutil import Alert

from robots import startLogger

from pykit.autolog import autolog, autolog_output, autologgable_output
from pykit.inputs import loggableds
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
class Arm:
    """A part of the robot with an output of its own, which PyKit finds as an instance of a class
    it logs."""

    def __init__(self, inputs: AllInputs) -> None:
        self.inputs = inputs

    @autolog_output("Auto/Arm")
    def angle(self) -> float:
        """Twice the number."""
        return self.inputs.number * 2.0


@autologgable_output
class InputsRobot(LoggedRobot):
    def __init__(self, log: str, replayOf: str | None = None) -> None:
        """A robot logging to log, replaying replayOf's log unless it is None."""
        super().__init__()
        self.inputs = AllInputs()
        self.arm = Arm(self.inputs)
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
        _recordDriverStation()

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


def _recordDriverStation() -> None:
    """Records the Driver Station as WPILib gives it, so a replay shows what PyKit gave WPILib."""
    ds = DriverStationBackend
    alliance = ds.get_alliance()
    Logger.recordOutput("DS/Alliance", alliance.name if alliance is not None else "")
    Logger.recordOutput("DS/Location", ds.get_location() or 0)
    Logger.recordOutput("DS/EventName", ds.get_event_name())
    Logger.recordOutput("DS/GameData", ds.get_game_data() or "")
    Logger.recordOutput("DS/MatchNumber", ds.get_match_number())
    Logger.recordOutput("DS/ReplayNumber", ds.get_replay_number())
    Logger.recordOutput("DS/MatchType", ds.get_match_type().name)
    Logger.recordOutput("DS/MatchTime", ds.get_match_time())
    Logger.recordOutput("DS/Enabled", ds.is_enabled())
    Logger.recordOutput("DS/RobotMode", ds.get_robot_mode().name)
    Logger.recordOutput("DS/OpModeId", ds.get_opmode_id())
    Logger.recordOutput("DS/EStopped", ds.is_e_stopped())
    Logger.recordOutput("DS/FMSAttached", ds.is_fms_attached())
    Logger.recordOutput("DS/DSAttached", ds.is_ds_attached())
    for i in range(DriverStationBackend.JOYSTICK_PORTS):
        prefix = f"DS/Joystick{i}/"
        axes = ds.get_stick_axes_available(i)
        povs = ds.get_stick_povs_available(i)
        Logger.recordOutput(prefix + "Name", ds.get_joystick_name(i))
        Logger.recordOutput(prefix + "IsGamepad", ds.get_joystick_is_gamepad(i))
        Logger.recordOutput(prefix + "GamepadType", ds.get_joystick_gamepad_type(i))
        Logger.recordOutput(
            prefix + "SupportedOutputs", ds.get_joystick_supported_outputs(i)
        )
        # Signed, as Java's long holds each mask
        Logger.recordOutput(
            prefix + "ButtonsAvailable",
            loggableds._signed(  # pylint: disable=protected-access
                ds.get_stick_buttons_available(i)
            ),
        )
        Logger.recordOutput(
            prefix + "Buttons",
            loggableds._signed(  # pylint: disable=protected-access
                ds.get_stick_buttons(i)
            ),
        )
        Logger.recordOutput(prefix + "AxesAvailable", axes)
        Logger.recordOutput(
            prefix + "Axes",
            [ds.get_stick_axis(i, j) for j in range(16) if axes >> j & 1] or [0.0],
        )
        Logger.recordOutput(prefix + "POVsAvailable", povs)
        Logger.recordOutput(
            prefix + "POVs",
            [ds.get_stick_pov(i, j).name for j in range(8) if povs >> j & 1] or [""],
        )
        for t in range(2):
            for f in range(2):
                if ds.get_stick_touchpad_finger_available(i, t, f):
                    finger = ds.get_stick_touchpad_finger(i, t, f)
                    Logger.recordOutput(
                        f"{prefix}Touchpad{t}/Finger{f}",
                        [1.0 if finger.down else 0.0, finger.x, finger.y],
                    )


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
