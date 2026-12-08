package simreplay;

import edu.wpi.first.wpilibj.RobotBase;

/** Starts the robot, as a WPILib robot project's Main does. */
public final class Main {
  private Main() {}

  public static void main(String... args) {
    RobotBase.startRobot(Robot::new);
  }
}
