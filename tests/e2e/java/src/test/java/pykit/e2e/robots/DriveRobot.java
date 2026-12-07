package pykit.e2e.robots;

import org.littletonrobotics.junction.AutoLog;
import org.littletonrobotics.junction.LoggedRobot;
import org.littletonrobotics.junction.Logger;
import org.littletonrobotics.junction.wpilog.WPILOGReader;
import org.littletonrobotics.junction.wpilog.WPILOGWriter;
import org.wpilib.driverstation.DriverStation;
import org.wpilib.driverstation.GenericHID;
import org.wpilib.math.geometry.Pose2d;
import org.wpilib.math.geometry.Rotation2d;

/**
 * A differential drive behind an IO layer, as tests/e2e/robots/drive.py is in Python: driven open
 * loop from a gamepad, arcade style, on a first-order model of its wheels.
 */
public class DriveRobot extends LoggedRobot {
  /** The robot's loop period, in seconds. */
  static final double PERIOD = 0.02;

  /** The distance between the wheels, in metres. */
  static final double TRACKWIDTH = 0.6;

  /** The drive's inputs, which AdvantageKit's annotation processor makes loggable. */
  @AutoLog
  public static class DriveIOInputs {
    public double leftPositionMeters = 0.0;
    public double rightPositionMeters = 0.0;
    public double leftVelocityMetersPerSec = 0.0;
    public double rightVelocityMetersPerSec = 0.0;
    public double leftAppliedVolts = 0.0;
    public double rightAppliedVolts = 0.0;
  }

  /** The drive's hardware, which does nothing while the robot replays. */
  public interface DriveIO {
    default void updateInputs(DriveIOInputs inputs) {}

    default void setVoltage(double leftVolts, double rightVolts) {}
  }

  /**
   * A first-order drive: each side's speed follows its voltage's share of the top speed through a
   * lag of TAU, its change each period held to MAX_ACCEL, and its position integrated each period.
   */
  public static class DriveIOSim implements DriveIO {
    static final double MAX_SPEED = 3.0; // m/s at 12 V
    static final double TAU = 0.1; // s
    static final double MAX_ACCEL = 6.0; // m/s²

    private double leftVolts = 0.0;
    private double rightVolts = 0.0;
    private double leftVelocity = 0.0;
    private double rightVelocity = 0.0;
    private double leftPosition = 0.0;
    private double rightPosition = 0.0;

    @Override
    public void updateInputs(DriveIOInputs inputs) {
      leftVelocity = step(leftVelocity, leftVolts);
      rightVelocity = step(rightVelocity, rightVolts);
      leftPosition += leftVelocity * PERIOD;
      rightPosition += rightVelocity * PERIOD;
      inputs.leftPositionMeters = leftPosition;
      inputs.rightPositionMeters = rightPosition;
      inputs.leftVelocityMetersPerSec = leftVelocity;
      inputs.rightVelocityMetersPerSec = rightVelocity;
      inputs.leftAppliedVolts = leftVolts;
      inputs.rightAppliedVolts = rightVolts;
    }

    @Override
    public void setVoltage(double leftVolts, double rightVolts) {
      this.leftVolts = leftVolts;
      this.rightVolts = rightVolts;
    }

    private static double step(double velocity, double volts) {
      double change = (volts / 12.0 * MAX_SPEED - velocity) / TAU * PERIOD;
      double limit = MAX_ACCEL * PERIOD;
      return velocity + Math.max(-limit, Math.min(limit, change));
    }
  }

  private final DriveIO io;
  private final DriveIOInputsAutoLogged inputs = new DriveIOInputsAutoLogged();
  private final GenericHID gamepad = DriverStation.getGenericHID(0);
  private double lastLeft = 0.0;
  private double lastRight = 0.0;
  private double x = 0.0;
  private double y = 0.0;
  private double heading = 0.0;

  /** A robot logging to the given file, replaying replayOf's log unless it is null. */
  public DriveRobot(String log, String replayOf) {
    if (replayOf != null) {
      setUseTiming(false);
      Logger.setReplaySource(new WPILOGReader(replayOf));
      io = new DriveIO() {};
    } else {
      io = new DriveIOSim();
    }
    Logger.addDataReceiver(new WPILOGWriter(log, WPILOGWriter.AdvantageScopeOpenBehavior.NEVER));
    Logger.start();
  }

  @Override
  public void robotPeriodic() {
    io.updateInputs(inputs);
    Logger.processInputs("Drive", inputs);

    double left = inputs.leftPositionMeters - lastLeft;
    double right = inputs.rightPositionMeters - lastRight;
    lastLeft = inputs.leftPositionMeters;
    lastRight = inputs.rightPositionMeters;
    heading += (right - left) / TRACKWIDTH;
    x += (left + right) / 2.0 * Math.cos(heading);
    y += (left + right) / 2.0 * Math.sin(heading);
    Logger.recordOutput("Drive/Pose", new Pose2d(x, y, new Rotation2d(heading)));

    double forward = isEnabled() ? -gamepad.getRawAxis(1) : 0.0;
    double turn = isEnabled() ? gamepad.getRawAxis(0) : 0.0;
    double leftVolts = Math.max(-12.0, Math.min(12.0, (forward + turn) * 12.0));
    double rightVolts = Math.max(-12.0, Math.min(12.0, (forward - turn) * 12.0));
    Logger.recordOutput("Drive/LeftVolts", leftVolts);
    Logger.recordOutput("Drive/RightVolts", rightVolts);
    io.setVoltage(leftVolts, rightVolts);
  }
}
