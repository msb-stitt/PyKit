package simreplay;

import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertTrue;

import java.io.File;
import org.junit.jupiter.api.Test;
import org.wpilib.hardware.hal.HAL;
import org.wpilib.simulation.DriverStationSim;
import org.wpilib.simulation.SimHooks;

/**
 * Simulates the robot disabled for a second on WPILib's simulated time, as RobotPy's step_timing
 * runs ../python/tests/sim_replay_test.py's, then ends it, as RobotPy's run_robot does, and its log
 * is written.
 */
class SimTest {
  @Test
  void simulates() throws InterruptedException {
    new File(Robot.RECORDED).delete();
    HAL.initialize();
    SimHooks.pauseTiming();
    SimHooks.restartTiming();
    DriverStationSim.setEnabled(false);
    DriverStationSim.notifyNewData();

    Robot robot = new Robot();
    Thread thread = new Thread(robot::startCompetition, "robot");
    thread.start();
    for (int i = 0; !SimHooks.getProgramStarted(); i++) {
      assertTrue(thread.isAlive() && i < 10_000, "the robot did not start");
      Thread.sleep(1);
    }
    for (int i = 0; i < 200; i++) {
      SimHooks.stepTiming(0.005);
    }
    robot.endCompetition();
    SimHooks.stepTimingAsync(1.0);
    thread.join(10_000);
    assertFalse(thread.isAlive(), "the robot did not end");
    assertTrue(new File(Robot.RECORDED).exists());
  }
}
