"""The replay robot, as java/src/test/java/pykit/e2e/robots/ReplayRobot.java is in Java.

It logs a sensor that only the simulation changes, and records outputs computed from that sensor,
a gamepad and the robot's mode, so a replay reproduces them only when the log brings back what
the robot read.
"""

from dataclasses import dataclass

import wpilib

from pykit.autolog import autolog
from pykit.loggedrobot import LoggedRobot
from pykit.logger import Logger
from pykit.wpilog.wpilogreader import WPILOGReader
from pykit.wpilog.wpilogwriter import WPILOGWriter


@autolog
@dataclass
class SensorInputs:
    ticks: int = 0
    volts: float = 0.0


class ReplayRobot(LoggedRobot):
    def __init__(self, log: str, replayOf: str | None = None) -> None:
        """A robot logging to log, replaying replayOf's log unless it is None."""
        super().__init__()
        self.inputs = SensorInputs()
        self.sensorTicks = 0
        self.gamepad = wpilib.DriverStation.get_generic_hid(0)
        if replayOf is not None:
            self.useTiming = False
            Logger.setReplaySource(WPILOGReader(replayOf))
        Logger.addDataReciever(WPILOGWriter(log))
        Logger.start()
        # The simulation's clock starts at the computer's, so the robot records time from its start
        self.startS = wpilib.Timer.get_timestamp()

    def robot_periodic(self) -> None:
        if not Logger.isReplay():
            # The hardware: it changes only while the robot is not replaying.
            self.sensorTicks += 3
            self.inputs.ticks = self.sensorTicks
            self.inputs.volts = self.sensorTicks * 0.01
        Logger.processInputs("Sensor", self.inputs)

        Logger.recordOutput("Out/Sum", self.inputs.volts + self.gamepad.get_raw_axis(1))
        Logger.recordOutput("Out/Button1", self.gamepad.get_raw_button(1))
        Logger.recordOutput("Out/Button2", self.gamepad.get_raw_button(2))
        Logger.recordOutput("Out/POV", self.gamepad.get_pov(0).value)
        Logger.recordOutput("Out/Enabled", self.is_enabled())
        Logger.recordOutput(
            "Out/TimestampS", wpilib.Timer.get_timestamp() - self.startS
        )
