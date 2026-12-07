import hal
from wpilib import IterativeRobotBase, RobotController
from wpiutil.sync import wait_for_object

from pykit.logger import Logger


class LoggedRobot(IterativeRobotBase):
    """
    A robot base class that provides logging and replay functionality.
    This class extends `IterativeRobotBase` and integrates with the `Logger`
    to automatically handle the logging of robot data and periodic loops.

    WPILib 2027's `TimedRobot` runs its loop in C++, where a Python override of
    `_loop_func` is not called, so this class keeps its own loop on a HAL notifier.
    """

    default_period = 0.02  # seconds

    def __init__(self):
        """
        Constructor for the LoggedRobot.
        Initializes the robot, sets up the logger, and creates I/O objects.
        """
        IterativeRobotBase.__init__(self, LoggedRobot.default_period)
        self.useTiming = True

        self._periodNs = int(self.get_period() * 1e9)
        self.notifier = hal.create_notifier()[0]
        hal.set_notifier_name(self.notifier, "LoggedRobot")

    def end_competition(self) -> None:
        """Called at the end of the competition to clean up resources.

        Destroying the notifier wakes the loop's wait, which then ends the loop.
        """
        if self.notifier != 0:
            hal.destroy_notifier(self.notifier)
            self.notifier = 0

    def start_competition(self) -> None:
        """
        The main loop of the robot.
        Handles timing, logging, and calling the periodic functions.
        This method replaces the standard `IterativeRobotBase.start_competition`
        to inject logging and precise timing control.
        """

        Logger.startReciever()
        startCompetitionTime = RobotController.get_monotonic_time() // 1000
        Logger.periodicAfterUser(startCompetitionTime, 0)
        stop = Logger.periodicBeforeUser()
        if stop:
            Logger.end()
            return

        if self.is_simulation():
            self.simulation_init()

        self.initEnd = RobotController.get_monotonic_time() // 1000
        Logger.periodicAfterUser(self.initEnd, 0)
        print("Robot startup complete!")
        hal.observe_user_program_starting()

        nextCycleNs = RobotController.get_monotonic_time() + self._periodNs
        while True:
            # Wait for next cycle using HAL notifier for precise timing
            if self.useTiming:
                currentTime = RobotController.get_monotonic_time()
                # On a loop overrun, the alarm is due now, so the loop runs immediately
                nextCycleNs = max(nextCycleNs, currentTime)
                hal.set_notifier_alarm(self.notifier, nextCycleNs, 0, True, True)
                if not wait_for_object(self.notifier):
                    break
                nextCycleNs += self._periodNs

            # Run logger pre-user code (load inputs from log or sensors)
            periodicBeforeStart = RobotController.get_monotonic_time() // 1000
            stop = Logger.periodicBeforeUser()

            # Execute user periodic code and measure timing
            userCodeStart = RobotController.get_monotonic_time() // 1000
            self._loop_func()
            userCodeEnd = RobotController.get_monotonic_time() // 1000

            # Run logger post-user code (save outputs to log)
            Logger.periodicAfterUser(
                userCodeEnd - userCodeStart, userCodeStart - periodicBeforeStart
            )
            if stop:
                break

        Logger.end()
