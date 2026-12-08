"""The robots the scenarios run, each as its namesake in java/src/test/java/pykit/e2e/robots/ is in
Java."""

from pykit.loggedrobot import LoggedRobot
from pykit.logger import Logger
from pykit.wpilog.wpilogreader import WPILOGReader
from pykit.wpilog.wpilogwriter import WPILOGWriter


def startLogger(robot: LoggedRobot, log: str, replayOf: str | None) -> None:
    """Starts PyKit's Logger for robot, logging to log, a file or a folder in which the writer
    names the log, and replaying replayOf's log as fast as it can unless it is None."""
    if replayOf is not None:
        robot.useTiming = False
        Logger.setReplaySource(WPILOGReader(replayOf))
    Logger.addDataReciever(
        WPILOGWriter(log) if log.endswith(".wpilog") else WPILOGWriter(path=log)
    )
    Logger.start()
