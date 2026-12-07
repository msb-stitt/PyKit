"""A differential drive behind an IO layer, as java/src/test/java/pykit/e2e/robots/DriveRobot.java
is in Java: driven open loop from a gamepad, arcade style, on a first-order model of its wheels.
"""

import math
from dataclasses import dataclass

import wpilib
from wpimath import Pose2d, Rotation2d

from pykit.autolog import autolog
from pykit.loggedrobot import LoggedRobot
from pykit.logger import Logger
from pykit.wpilog.wpilogreader import WPILOGReader
from pykit.wpilog.wpilogwriter import WPILOGWriter

PERIOD = 0.02  # s, the robot's loop period
TRACKWIDTH = 0.6  # m, the distance between the wheels


@autolog
@dataclass
class DriveIOInputs:
    leftPositionMeters: float = 0.0
    rightPositionMeters: float = 0.0
    leftVelocityMetersPerSec: float = 0.0
    rightVelocityMetersPerSec: float = 0.0
    leftAppliedVolts: float = 0.0
    rightAppliedVolts: float = 0.0


class DriveIO:
    """The drive's hardware, which does nothing while the robot replays."""

    def updateInputs(self, inputs: DriveIOInputs) -> None:
        pass

    def setVoltage(self, leftVolts: float, rightVolts: float) -> None:
        pass


class DriveIOSim(DriveIO):
    """A first-order drive: each side's speed follows its voltage's share of the top speed through
    a lag of TAU, its change each period held to MAX_ACCEL, and its position integrated each
    period."""

    MAX_SPEED = 3.0  # m/s at 12 V
    TAU = 0.1  # s
    MAX_ACCEL = 6.0  # m/s²

    def __init__(self) -> None:
        self.leftVolts = 0.0
        self.rightVolts = 0.0
        self.leftVelocity = 0.0
        self.rightVelocity = 0.0
        self.leftPosition = 0.0
        self.rightPosition = 0.0

    def updateInputs(self, inputs: DriveIOInputs) -> None:
        self.leftVelocity = self._step(self.leftVelocity, self.leftVolts)
        self.rightVelocity = self._step(self.rightVelocity, self.rightVolts)
        self.leftPosition += self.leftVelocity * PERIOD
        self.rightPosition += self.rightVelocity * PERIOD
        inputs.leftPositionMeters = self.leftPosition
        inputs.rightPositionMeters = self.rightPosition
        inputs.leftVelocityMetersPerSec = self.leftVelocity
        inputs.rightVelocityMetersPerSec = self.rightVelocity
        inputs.leftAppliedVolts = self.leftVolts
        inputs.rightAppliedVolts = self.rightVolts

    def setVoltage(self, leftVolts: float, rightVolts: float) -> None:
        self.leftVolts = leftVolts
        self.rightVolts = rightVolts

    @classmethod
    def _step(cls, velocity: float, volts: float) -> float:
        change = (volts / 12.0 * cls.MAX_SPEED - velocity) / cls.TAU * PERIOD
        limit = cls.MAX_ACCEL * PERIOD
        return velocity + max(-limit, min(limit, change))


class DriveRobot(LoggedRobot):
    def __init__(self, log: str, replayOf: str | None = None) -> None:
        """A robot logging to log, replaying replayOf's log unless it is None."""
        super().__init__()
        self.inputs = DriveIOInputs()
        self.gamepad = wpilib.DriverStation.get_generic_hid(0)
        self.lastLeft = 0.0
        self.lastRight = 0.0
        self.x = 0.0
        self.y = 0.0
        self.heading = 0.0
        if replayOf is not None:
            self.useTiming = False
            Logger.setReplaySource(WPILOGReader(replayOf))
            self.io = DriveIO()
        else:
            self.io = DriveIOSim()
        Logger.addDataReciever(WPILOGWriter(log))
        Logger.start()

    def robot_periodic(self) -> None:
        self.io.updateInputs(self.inputs)
        Logger.processInputs("Drive", self.inputs)

        left = self.inputs.leftPositionMeters - self.lastLeft
        right = self.inputs.rightPositionMeters - self.lastRight
        self.lastLeft = self.inputs.leftPositionMeters
        self.lastRight = self.inputs.rightPositionMeters
        self.heading += (right - left) / TRACKWIDTH
        self.x += (left + right) / 2.0 * math.cos(self.heading)
        self.y += (left + right) / 2.0 * math.sin(self.heading)
        Logger.recordOutput(
            "Drive/Pose", Pose2d(self.x, self.y, Rotation2d(self.heading))
        )

        forward = -self.gamepad.get_raw_axis(1) if self.is_enabled() else 0.0
        turn = self.gamepad.get_raw_axis(0) if self.is_enabled() else 0.0
        leftVolts = max(-12.0, min(12.0, (forward + turn) * 12.0))
        rightVolts = max(-12.0, min(12.0, (forward - turn) * 12.0))
        Logger.recordOutput("Drive/LeftVolts", leftVolts)
        Logger.recordOutput("Drive/RightVolts", rightVolts)
        self.io.setVoltage(leftVolts, rightVolts)
