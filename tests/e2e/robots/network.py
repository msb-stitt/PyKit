"""A robot with each network input, tuned by a scenario's dashboard steps, as
java/src/test/java/pykit/e2e/robots/NetworkRobot.java is in Java. It publishes its log to
NetworkTables under /AdvantageKit, and records each input again as an output."""

import queue
from typing import Any

from robots import startLogger

from pykit.loggedrobot import LoggedRobot
from pykit.logger import Logger
from pykit.networktables.loggednetworkboolean import LoggedNetworkBoolean
from pykit.networktables.loggednetworkchooser import LoggedNetworkChooser
from pykit.networktables.loggednetworknumber import LoggedNetworkNumber
from pykit.networktables.loggednetworkstring import LoggedNetworkString
from pykit.networktables.nt4Publisher import NT4Publisher

# The values the steps give the robot to set on its own inputs, not yet set
PENDING: "queue.SimpleQueue[dict[str, Any]]" = queue.SimpleQueue()


class NetworkRobot(LoggedRobot):
    def __init__(self, log: str, replayOf: str | None = None) -> None:
        """A robot logging to log, and publishing its log unless it replays replayOf's."""
        super().__init__()
        self.speed = LoggedNetworkNumber("/Tuning/Speed", 1.5)
        self.plain = LoggedNetworkNumber("/Tuning/Plain")
        self.enabled = LoggedNetworkBoolean("/Tuning/Enabled", True)
        self.mode = LoggedNetworkString("Tuning/Mode", "slow")
        self.chooser: LoggedNetworkChooser[int] = LoggedNetworkChooser("/Auto")
        self.chooser.addDefault("Left", 1)
        self.chooser.add("Right", 2)
        self.chooser.add("Middle", 3)
        self.chooser.add("Back", 4)
        self.chooser.remove("Middle")
        self.late = LoggedNetworkNumber("/Tuning/Late", 9.0)
        self.changes: list[int | None] = []
        self.chooser.onChange(self.changes.append)
        if replayOf is None:
            Logger.addDataReciever(NT4Publisher(True))
        startLogger(self, log, replayOf)

    def robot_periodic(self) -> None:
        while not PENDING.empty():
            step = PENDING.get()
            if step["input"] == "speed":
                self.speed.value = step["value"]
            elif step["input"] == "mode":
                self.mode.value = step["value"]
            elif step["input"] == "remove":
                self.chooser.remove(step["value"])
            elif step["input"] == "default":
                self.chooser.setDefault(step["value"])
            else:
                self.chooser.clear()
        Logger.recordOutput("Net/Speed", self.speed.value, "meters per second")
        Logger.recordOutput("Net/Plain", self.plain.value)
        Logger.recordOutput("Net/Enabled", self.enabled.value)
        Logger.recordOutput("Net/Mode", self.mode.value)
        choice = self.chooser.getSelected()
        Logger.recordOutput("Net/Choice", -1 if choice is None else choice)
        Logger.recordOutput("Net/Changes", len(self.changes))
        Logger.recordOutput("Net/Late", self.late.value)
        speed = self.speed.value
        Logger.recordOutput("Net/Raw", bytes([int(speed * 4), 7]))
        Logger.recordOutput("Net/Flags", [speed > 2.0, self.enabled.value])
        Logger.recordOutput("Net/Counts", [int(speed * 4), -3])
        Logger.recordOutput("Net/Numbers", [speed, -speed])
        Logger.recordOutput("Net/Words", [self.mode.value, "x"])
        Logger.recordOutput(
            "Net/Power",
            speed * 2.0,
            "watts" if self.mode.value == "slow" else "kilowatts",
        )
