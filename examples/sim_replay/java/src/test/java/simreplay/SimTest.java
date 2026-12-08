package simreplay;

import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertTrue;

import edu.wpi.first.hal.HAL;
import edu.wpi.first.wpilibj.simulation.DriverStationSim;
import edu.wpi.first.wpilibj.simulation.SimHooks;
import java.io.File;
import org.junit.jupiter.api.Test;

/**
 * Simulates the robot disabled for a second on WPILib's simulated time, as pyfrc's step_timing runs
 * ../python/tests/sim_replay_test.py's, then ends it, and its log is written.
 */
class SimTest {
  @Test
  void simulates() throws InterruptedException {
    new File(Robot.RECORDED).delete();
    HAL.initialize(500, 0);
    SimHooks.pauseTiming();
    SimHooks.restartTiming();
    // AdvantageKit 2026's loop takes a wait returning 0 for a stopped notifier, so the robot starts
    // after 0 s of simulated time, where its first alarm would return 0
    SimHooks.stepTiming(1.0);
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
    thread.join(10_000);
    assertFalse(thread.isAlive(), "the robot did not end");
    assertTrue(new File(Robot.RECORDED).exists());
  }
}
