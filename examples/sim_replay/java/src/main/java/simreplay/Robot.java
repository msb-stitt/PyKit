package simreplay;

import org.littletonrobotics.junction.AutoLog;
import org.littletonrobotics.junction.LogFileUtil;
import org.littletonrobotics.junction.LoggedRobot;
import org.littletonrobotics.junction.Logger;
import org.littletonrobotics.junction.wpilog.WPILOGReader;
import org.littletonrobotics.junction.wpilog.WPILOGWriter;

/**
 * The least robot that runs spiresRobot2026's sim-and-replay scenario on AdvantageKit, as
 * ../python/robot.py is on PyKit.
 *
 * <p>It logs a sensor that only the simulation changes, and an output computed from it. With
 * AKIT_LOG_PATH set it replays that log, as AdvantageKit's traditional replay does, and writes the
 * replay beside it.
 */
public class Robot extends LoggedRobot {
  /** The log the simulation writes, in the project's folder. */
  public static final String RECORDED = "logs/recorded.wpilog";

  /** The sensor, as the robot reads it. */
  @AutoLog
  public static class SensorInputs {
    public long ticks = 0;
  }

  private final SensorInputsAutoLogged inputs = new SensorInputsAutoLogged();
  private long ticks = 0;

  public Robot() {
    if (System.getenv("AKIT_LOG_PATH") != null) {
      setUseTiming(false);
      String logPath = LogFileUtil.findReplayLog();
      Logger.setReplaySource(new WPILOGReader(logPath));
      Logger.addDataReceiver(
          new WPILOGWriter(
              LogFileUtil.addPathSuffix(logPath, "_sim"),
              WPILOGWriter.AdvantageScopeOpenBehavior.NEVER));
    } else {
      Logger.addDataReceiver(
          new WPILOGWriter(RECORDED, WPILOGWriter.AdvantageScopeOpenBehavior.NEVER));
    }
    Logger.start();
  }

  @Override
  public void robotPeriodic() {
    if (!Logger.hasReplaySource()) {
      // The hardware: it changes only while the robot is not replaying
      ticks += 3;
      inputs.ticks = ticks;
    }
    Logger.processInputs("Sensor", inputs);
    Logger.recordOutput("Doubled", 2 * inputs.ticks);
  }
}
