package simreplay;

import org.wpilib.framework.RobotBase;

/** Starts the robot, as a WPILib robot project's Main does. */
public final class Main {
  private Main() {}

  public static void main(String... args) {
    RobotBase.startRobot(Robot::new);
  }
}
