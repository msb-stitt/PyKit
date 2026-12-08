"""The least robot that runs spiresRobot2026's sim-and-replay scenario on PyKit.

It logs a sensor that only the simulation changes, and an output computed from it. With LOG_PATH
set it replays that log, as PyKit's skeleton project does, and writes the replay beside it.
"""

import os
from dataclasses import dataclass

import wpilib

from pykit.autolog import autolog
from pykit.loggedrobot import LoggedRobot
from pykit.logger import Logger
from pykit.wpilog.wpilogreader import WPILOGReader
from pykit.wpilog.wpilogwriter import WPILOGWriter

# The log the simulation writes, beside this file
RECORDED = os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "pyLogs", "recorded.wpilog"
)


@autolog
@dataclass
class SensorInputs:
    """The sensor, as the robot reads it."""

    ticks: int = 0


class Robot(LoggedRobot):
    """Logs the sensor and twice its ticks."""

    def __init__(self) -> None:
        super().__init__()
        self.inputs = SensorInputs()
        self.ticks = 0
        logPath = os.environ.get("LOG_PATH")
        if logPath:
            self.useTiming = False
            Logger.setReplaySource(WPILOGReader(logPath))
            Logger.addDataReciever(
                WPILOGWriter(logPath[: -len(".wpilog")] + "_sim.wpilog")
            )
        else:
            Logger.addDataReciever(WPILOGWriter(RECORDED))
        Logger.start()

    def robotPeriodic(self) -> None:
        if not Logger.isReplay():
            # The hardware: it changes only while the robot is not replaying
            self.ticks += 3
            self.inputs.ticks = self.ticks
        Logger.processInputs("Sensor", self.inputs)
        Logger.recordOutput("Doubled", 2 * self.inputs.ticks)


if __name__ == "__main__":
    wpilib.run(Robot)
