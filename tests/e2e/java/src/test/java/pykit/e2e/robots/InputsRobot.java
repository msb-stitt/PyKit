package pykit.e2e.robots;

import com.fasterxml.jackson.databind.JsonNode;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.concurrent.ConcurrentLinkedQueue;
import java.util.stream.StreamSupport;
import org.littletonrobotics.junction.AutoLog;
import org.littletonrobotics.junction.AutoLogOutput;
import org.littletonrobotics.junction.LoggedPowerDistribution;
import org.littletonrobotics.junction.LoggedRobot;
import org.littletonrobotics.junction.Logger;
import org.littletonrobotics.junction.wpilog.WPILOGReader;
import org.littletonrobotics.junction.wpilog.WPILOGWriter;
import org.wpilib.driverstation.TouchpadFinger;
import org.wpilib.driverstation.internal.DriverStationBackend;
import org.wpilib.hardware.power.PowerDistribution;
import org.wpilib.math.geometry.Pose2d;
import org.wpilib.math.geometry.Rotation2d;
import org.wpilib.util.Alert;

/**
 * A robot whose inputs, of each type @AutoLog takes, are set by a scenario's steps, as
 * tests/e2e/robots/inputs.py is in Python. It records each input again as an output, so a replay
 * shows what it read back; offers @AutoLogOutput methods, of a number and a struct, and one on a
 * part it holds; raises the alerts the steps give it;
 * and asks for a REV power distribution module 1 to be logged.
 */
public class InputsRobot extends LoggedRobot {
  /** The inputs and alerts the steps have given and the robot has not yet taken. */
  public static final ConcurrentLinkedQueue<JsonNode> PENDING = new ConcurrentLinkedQueue<>();

  /**
   * The robot's inputs, one field of each type, each array starting with one element: PyKit does
   * not log an empty list as a key's first value, which has no element type.
   */
  @AutoLog
  public static class AllInputs {
    public double number = 0.0;
    public long integer = 0;
    public boolean flag = false;
    public String text = "";
    public double[] numbers = new double[] {0.0};
    public long[] integers = new long[] {0};
    public boolean[] flags = new boolean[] {false};
    public String[] texts = new String[] {""};
    public Pose2d pose = Pose2d.ZERO;
    public Pose2d[] poses = new Pose2d[] {Pose2d.ZERO};
  }

  /** A part of the robot with an output of its own, which AdvantageKit finds by the robot's field. */
  public static class Arm {
    private final AllInputsAutoLogged inputs;

    Arm(AllInputsAutoLogged inputs) {
      this.inputs = inputs;
    }

    /** Twice the number. */
    @AutoLogOutput(key = "Auto/Arm")
    public double angle() {
      return inputs.number * 2.0;
    }
  }

  private final AllInputsAutoLogged inputs = new AllInputsAutoLogged();
  private final Arm arm = new Arm(inputs);
  private final Map<String, Alert> alerts = new HashMap<>();

  /** A robot logging to the given file, replaying replayOf's log unless it is null. */
  public InputsRobot(String log, String replayOf) {
    if (replayOf != null) {
      setUseTiming(false);
      Logger.setReplaySource(new WPILOGReader(replayOf));
    }
    Logger.addDataReceiver(new WPILOGWriter(log, WPILOGWriter.AdvantageScopeOpenBehavior.NEVER));
    LoggedPowerDistribution.getInstance(0, 1, PowerDistribution.ModuleType.REV);
    Logger.start();
  }

  /** The number and the integer's sum, logged by AdvantageKit's @AutoLogOutput. */
  @AutoLogOutput(key = "Auto/Sum")
  public double sum() {
    return inputs.number + inputs.integer;
  }

  /** A pose from the number and the integer, a struct logged by AdvantageKit's @AutoLogOutput. */
  @AutoLogOutput(key = "Auto/Pose")
  public Pose2d pose() {
    return new Pose2d(inputs.number, inputs.integer, new Rotation2d(0.5));
  }

  @Override
  public void robotPeriodic() {
    for (JsonNode step; (step = PENDING.poll()) != null; ) {
      if (step.get("op").asText().equals("alert")) {
        alert(step);
      } else if (!Logger.hasReplaySource()) {
        set(step.get("field").asText(), step.get("value"));
      }
    }
    Logger.processInputs("Inputs", inputs);
    Logger.recordOutput("Echo/Number", inputs.number);
    Logger.recordOutput("Echo/Integer", inputs.integer);
    Logger.recordOutput("Echo/Flag", inputs.flag);
    Logger.recordOutput("Echo/Text", inputs.text);
    Logger.recordOutput("Echo/Numbers", inputs.numbers);
    Logger.recordOutput("Echo/Integers", inputs.integers);
    Logger.recordOutput("Echo/Flags", inputs.flags);
    Logger.recordOutput("Echo/Texts", inputs.texts);
    Logger.recordOutput("Echo/Pose", inputs.pose);
    Logger.recordOutput("Echo/Poses", inputs.poses);
    recordDriverStation();
  }

  /** Records the Driver Station as WPILib gives it, so a replay shows what AdvantageKit gave it. */
  private static void recordDriverStation() {
    Logger.recordOutput("DS/Alliance", DriverStationBackend.getAlliance().map(Enum::name).orElse(""));
    Logger.recordOutput("DS/Location", (long) DriverStationBackend.getLocation().orElse(0));
    Logger.recordOutput("DS/EventName", DriverStationBackend.getEventName());
    Logger.recordOutput("DS/GameData", DriverStationBackend.getGameData().orElse(""));
    Logger.recordOutput("DS/MatchNumber", (long) DriverStationBackend.getMatchNumber());
    Logger.recordOutput("DS/ReplayNumber", (long) DriverStationBackend.getReplayNumber());
    Logger.recordOutput("DS/MatchType", DriverStationBackend.getMatchType().name());
    Logger.recordOutput("DS/MatchTime", DriverStationBackend.getMatchTime());
    Logger.recordOutput("DS/Enabled", DriverStationBackend.isEnabled());
    Logger.recordOutput("DS/RobotMode", DriverStationBackend.getRobotMode().name());
    Logger.recordOutput("DS/OpModeId", DriverStationBackend.getOpModeId());
    Logger.recordOutput("DS/EStopped", DriverStationBackend.isEStopped());
    Logger.recordOutput("DS/FMSAttached", DriverStationBackend.isFMSAttached());
    Logger.recordOutput("DS/DSAttached", DriverStationBackend.isDSAttached());
    for (int i = 0; i < DriverStationBackend.JOYSTICK_PORTS; i++) {
      String prefix = "DS/Joystick" + i + "/";
      int axes = DriverStationBackend.getStickAxesAvailable(i);
      int povs = DriverStationBackend.getStickPOVsAvailable(i);
      Logger.recordOutput(prefix + "Name", DriverStationBackend.getJoystickName(i));
      Logger.recordOutput(prefix + "IsGamepad", DriverStationBackend.getJoystickIsGamepad(i));
      Logger.recordOutput(
          prefix + "GamepadType", (long) DriverStationBackend.getJoystickGamepadType(i));
      Logger.recordOutput(
          prefix + "SupportedOutputs", (long) DriverStationBackend.getJoystickSupportedOutputs(i));
      Logger.recordOutput(
          prefix + "ButtonsAvailable", DriverStationBackend.getStickButtonsAvailable(i));
      Logger.recordOutput(prefix + "Buttons", DriverStationBackend.getStickButtons(i));
      Logger.recordOutput(prefix + "AxesAvailable", (long) axes);
      List<Double> axisValues = new ArrayList<>();
      for (int j = 0; j < 16; j++) {
        if ((axes >> j & 1) != 0) {
          axisValues.add(DriverStationBackend.getStickAxis(i, j));
        }
      }
      Logger.recordOutput(
          prefix + "Axes",
          axisValues.isEmpty()
              ? new double[] {0.0}
              : axisValues.stream().mapToDouble(Double::doubleValue).toArray());
      Logger.recordOutput(prefix + "POVsAvailable", (long) povs);
      List<String> povNames = new ArrayList<>();
      for (int j = 0; j < 8; j++) {
        if ((povs >> j & 1) != 0) {
          povNames.add(DriverStationBackend.getStickPOV(i, j).name());
        }
      }
      Logger.recordOutput(
          prefix + "POVs", povNames.isEmpty() ? new String[] {""} : povNames.toArray(new String[0]));
      for (int t = 0; t < 2; t++) {
        for (int f = 0; f < 2; f++) {
          if (DriverStationBackend.getStickTouchpadFingerAvailable(i, t, f)) {
            TouchpadFinger finger = DriverStationBackend.getStickTouchpadFinger(i, t, f);
            Logger.recordOutput(
                prefix + "Touchpad" + t + "/Finger" + f,
                new double[] {finger.down ? 1.0 : 0.0, finger.x, finger.y});
          }
        }
      }
    }
  }

  private void set(String field, JsonNode value) {
    switch (field) {
      case "number" -> inputs.number = value.asDouble();
      case "integer" -> inputs.integer = value.asLong();
      case "flag" -> inputs.flag = value.asBoolean();
      case "text" -> inputs.text = value.asText();
      case "numbers" -> inputs.numbers = elements(value).mapToDouble(JsonNode::asDouble).toArray();
      case "integers" -> inputs.integers = elements(value).mapToLong(JsonNode::asLong).toArray();
      case "flags" -> {
        inputs.flags = new boolean[value.size()];
        for (int i = 0; i < value.size(); i++) {
          inputs.flags[i] = value.get(i).asBoolean();
        }
      }
      case "texts" -> inputs.texts = elements(value).map(JsonNode::asText).toArray(String[]::new);
      case "pose" -> inputs.pose = pose(value);
      case "poses" -> inputs.poses = elements(value).map(InputsRobot::pose).toArray(Pose2d[]::new);
      default -> throw new IllegalArgumentException(field);
    }
  }

  private void alert(JsonNode step) {
    String group = step.get("group").asText();
    String id = step.get("id").asText();
    alerts
        .computeIfAbsent(
            group + "/" + id,
            k ->
                new Alert(
                    group, id, step.get("text").asText(), Alert.Level.valueOf(step.get("level").asText())))
        .set(step.get("active").asBoolean());
  }

  private static java.util.stream.Stream<JsonNode> elements(JsonNode array) {
    return StreamSupport.stream(array.spliterator(), false);
  }

  private static Pose2d pose(JsonNode value) {
    return new Pose2d(value.get(0).asDouble(), value.get(1).asDouble(), new Rotation2d(value.get(2).asDouble()));
  }
}
