package pykit.e2e.robots;

import com.fasterxml.jackson.databind.JsonNode;
import java.util.HexFormat;
import java.util.concurrent.ConcurrentLinkedQueue;
import java.util.stream.StreamSupport;
import org.littletonrobotics.junction.LoggedRobot;
import org.littletonrobotics.junction.Logger;
import org.littletonrobotics.junction.wpilog.WPILOGReader;
import org.littletonrobotics.junction.wpilog.WPILOGWriter;
import org.wpilib.math.geometry.Pose2d;
import org.wpilib.math.geometry.Rotation2d;
import org.wpilib.math.geometry.Translation2d;

/**
 * A robot that records, on its next cycle, each output a scenario's steps give it, as
 * tests/e2e/robots/values.py does in Python. An output is a step's key, type and value, and its
 * unit where it has one.
 */
public class ValuesRobot extends LoggedRobot {
  /** The outputs the steps have given and the robot has not yet recorded. */
  public static final ConcurrentLinkedQueue<JsonNode> PENDING = new ConcurrentLinkedQueue<>();

  /** A robot logging to the given file, replaying replayOf's log unless it is null. */
  public ValuesRobot(String log, String replayOf) {
    if (replayOf != null) {
      setUseTiming(false);
      Logger.setReplaySource(new WPILOGReader(replayOf));
    }
    Logger.addDataReceiver(new WPILOGWriter(log, WPILOGWriter.AdvantageScopeOpenBehavior.NEVER));
    Logger.start();
  }

  @Override
  public void robotPeriodic() {
    for (JsonNode output; (output = PENDING.poll()) != null; ) {
      record(output);
    }
  }

  private static void record(JsonNode output) {
    String key = output.get("key").asText();
    JsonNode value = output.get("value");
    switch (output.get("type").asText()) {
      case "boolean" -> Logger.recordOutput(key, value.asBoolean());
      case "integer" -> Logger.recordOutput(key, value.asLong());
      case "double" -> {
        if (output.has("unit")) {
          Logger.recordOutput(key, number(value), output.get("unit").asText());
        } else {
          Logger.recordOutput(key, number(value));
        }
      }
      case "string" -> Logger.recordOutput(key, value.asText());
      case "raw" -> Logger.recordOutput(key, HexFormat.of().parseHex(value.asText()));
      case "boolean[]" -> {
        boolean[] values = new boolean[value.size()];
        for (int i = 0; i < values.length; i++) {
          values[i] = value.get(i).asBoolean();
        }
        Logger.recordOutput(key, values);
      }
      case "integer[]" -> Logger.recordOutput(key, elements(value).mapToLong(JsonNode::asLong).toArray());
      case "double[]" -> Logger.recordOutput(key, elements(value).mapToDouble(ValuesRobot::number).toArray());
      case "string[]" -> Logger.recordOutput(key, elements(value).map(JsonNode::asText).toArray(String[]::new));
      case "Pose2d" -> Logger.recordOutput(key, pose(value));
      case "Pose2d[]" -> Logger.recordOutput(key, elements(value).map(ValuesRobot::pose).toArray(Pose2d[]::new));
      case "Translation2d" ->
          Logger.recordOutput(key, new Translation2d(number(value.get(0)), number(value.get(1))));
      case "Rotation2d" -> Logger.recordOutput(key, new Rotation2d(number(value)));
      default -> throw new IllegalArgumentException(output.get("type").asText());
    }
  }

  private static java.util.stream.Stream<JsonNode> elements(JsonNode array) {
    return StreamSupport.stream(array.spliterator(), false);
  }

  /** A number, or one JSON cannot hold, such as NaN or -0.0, given as its name. */
  private static double number(JsonNode value) {
    return value.isTextual() ? Double.parseDouble(value.asText()) : value.asDouble();
  }

  private static Pose2d pose(JsonNode value) {
    return new Pose2d(number(value.get(0)), number(value.get(1)), new Rotation2d(number(value.get(2))));
  }
}
