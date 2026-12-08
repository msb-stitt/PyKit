import hal
from wpilib import DriverStationBackend, IterativeRobotBase, RobotBase, RobotController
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
    # Whether the last start_competition ended at its replay's log's end
    replayEnded = False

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

    @staticmethod
    def main(robot_cls: type) -> object:
        """Runs the robot program as RobotBase.main does, as `robotpy sim` calls it.

        A program whose replay reached its log's end ends well, as AdvantageKit's exits 0, where
        RobotPy takes a start_competition that returns for a failure and exits 1. Any other end
        is RobotPy's. `robotpy test` runs start_competition itself, and is not changed.
        """
        result = RobotBase.main(robot_cls)
        return True if LoggedRobot.replayEnded else result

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

        LoggedRobot.replayEnded = False
        Logger.startReciever()

        # However the loop ends, by the notifier, the replay's end or an exception, such as Ctrl-C's
        # KeyboardInterrupt, the Logger ends, as AdvantageKit's ends it, and gives the clock back
        try:
            # Robot init methods, as AdvantageKit's LoggedRobot runs them
            initStart = RobotController.get_monotonic_time()
            if self.is_simulation():
                self.simulation_init()
            initEnd = RobotController.get_monotonic_time()

            # Save data from the init cycle
            Logger.periodicAfterUser(initEnd - initStart, 0)
            print("Robot startup complete!")
            # WPILib's, as AdvantageKit's LoggedRobot calls it: it tells the HAL, and its Driver Station
            # gives the robot mode and op mode only once it is called
            DriverStationBackend.observe_user_program_starting()

            nextCycleNs = 0
            while True:
                # Wait for next cycle using HAL notifier for precise timing
                if self.useTiming:
                    currentTime = RobotController.get_monotonic_time()
                    if nextCycleNs < currentTime:
                        # Loop overrun, or the first cycle: start the next cycle immediately
                        nextCycleNs = currentTime
                    else:
                        hal.set_notifier_alarm(
                            self.notifier, nextCycleNs, 0, True, True
                        )
                        if not wait_for_object(self.notifier):
                            break
                    nextCycleNs += self._periodNs

                # Run logger pre-user code (load inputs from log or sensors)
                periodicBeforeStart = RobotController.get_monotonic_time()
                if Logger.periodicBeforeUser():
                    # The replay reached its log's end, where AdvantageKit's Logger ends too
                    LoggedRobot.replayEnded = True
                    break

                # Execute user periodic code and measure timing
                userCodeStart = RobotController.get_monotonic_time()
                self._loop_func()
                userCodeEnd = RobotController.get_monotonic_time()

                # Run logger post-user code (save outputs to log)
                Logger.periodicAfterUser(
                    userCodeEnd - userCodeStart, userCodeStart - periodicBeforeStart
                )

        finally:
            Logger.end()
