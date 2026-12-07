package pykit.e2e.robots;

import org.littletonrobotics.junction.AutoLog;
import org.littletonrobotics.junction.LoggedRobot;
import org.littletonrobotics.junction.Logger;
import org.littletonrobotics.junction.wpilog.WPILOGReader;
import org.littletonrobotics.junction.wpilog.WPILOGWriter;
import org.wpilib.driverstation.DriverStation;
import org.wpilib.driverstation.GenericHID;
import org.wpilib.system.Timer;

/**
 * The replay robot, as tests/e2e/robots/replay.py is in Python: it logs a sensor that only the
 * simulation changes, and records outputs computed from that sensor, a gamepad and the robot's mode.
 */
public class ReplayRobot extends LoggedRobot {
  /** The sensor's inputs, which AdvantageKit's annotation processor makes loggable. */
  @AutoLog
  public static class SensorInputs {
    public long ticks = 0;
    public double volts = 0.0;
  }

  private final SensorInputsAutoLogged inputs = new SensorInputsAutoLogged();
  private final GenericHID gamepad = DriverStation.getGenericHID(0);
  private long sensorTicks = 0;
  private final double startS;

  /** A robot logging to the given file, replaying replayOf's log unless it is null. */
  public ReplayRobot(String log, String replayOf) {
    if (replayOf != null) {
      setUseTiming(false);
      Logger.setReplaySource(new WPILOGReader(replayOf));
    }
    Logger.addDataReceiver(new WPILOGWriter(log, WPILOGWriter.AdvantageScopeOpenBehavior.NEVER));
    Logger.start();
    // The simulation's clock starts at the computer's, so the robot records time from its start
    startS = Timer.getTimestamp();
  }

  @Override
  public void robotPeriodic() {
    if (!Logger.hasReplaySource()) {
      // The hardware: it changes only while the robot is not replaying.
      sensorTicks += 3;
      inputs.ticks = sensorTicks;
      inputs.volts = sensorTicks * 0.01;
    }
    Logger.processInputs("Sensor", inputs);

    Logger.recordOutput("Out/Sum", inputs.volts + gamepad.getRawAxis(1));
    Logger.recordOutput("Out/Button1", gamepad.getRawButton(1));
    Logger.recordOutput("Out/Button2", gamepad.getRawButton(2));
    Logger.recordOutput("Out/POV", (int) gamepad.getPOV(0).value);
    Logger.recordOutput("Out/Enabled", isEnabled());
    Logger.recordOutput("Out/TimestampS", Timer.getTimestamp() - startS);
  }
}
