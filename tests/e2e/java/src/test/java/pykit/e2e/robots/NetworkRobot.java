package pykit.e2e.robots;

import com.fasterxml.jackson.databind.JsonNode;
import java.util.ArrayList;
import java.util.List;
import java.util.concurrent.ConcurrentLinkedQueue;
import org.littletonrobotics.junction.LoggedRobot;
import org.littletonrobotics.junction.Logger;
import org.littletonrobotics.junction.networktables.LoggedNetworkBoolean;
import org.littletonrobotics.junction.networktables.LoggedNetworkChooser;
import org.littletonrobotics.junction.networktables.LoggedNetworkNumber;
import org.littletonrobotics.junction.networktables.LoggedNetworkString;
import org.littletonrobotics.junction.networktables.NT4Publisher;
import org.littletonrobotics.junction.wpilog.WPILOGReader;
import org.littletonrobotics.junction.wpilog.WPILOGWriter;

/**
 * A robot with each network input, tuned by a scenario's dashboard steps, as
 * tests/e2e/robots/network.py is in Python. It publishes its log to NetworkTables under
 * /AdvantageKit, and records each input again as an output.
 */
public class NetworkRobot extends LoggedRobot {
  /** The values the steps give the robot to set on its own inputs, not yet set. */
  public static final ConcurrentLinkedQueue<JsonNode> PENDING = new ConcurrentLinkedQueue<>();

  private final LoggedNetworkNumber speed = new LoggedNetworkNumber("/Tuning/Speed", 1.5);
  private final LoggedNetworkNumber plain = new LoggedNetworkNumber("/Tuning/Plain");
  private final LoggedNetworkBoolean enabled = new LoggedNetworkBoolean("/Tuning/Enabled", true);
  private final LoggedNetworkString mode = new LoggedNetworkString("Tuning/Mode", "slow");
  private final LoggedNetworkChooser<Integer> chooser = new LoggedNetworkChooser<>("/Auto");
  private final List<Integer> changes = new ArrayList<>();
  private final LoggedNetworkNumber late = new LoggedNetworkNumber("/Tuning/Late", 9.0);

  /** A robot logging to log, and publishing its log unless it replays replayOf's. */
  public NetworkRobot(String log, String replayOf) {
    chooser.addDefault("Left", 1);
    chooser.add("Right", 2);
    chooser.add("Middle", 3);
    chooser.add("Back", 4);
    chooser.remove("Middle");
    chooser.onChange(changes::add);
    if (replayOf != null) {
      setUseTiming(false);
      Logger.setReplaySource(new WPILOGReader(replayOf));
    } else {
      Logger.addDataReceiver(new NT4Publisher());
    }
    Logger.addDataReceiver(new WPILOGWriter(log, WPILOGWriter.AdvantageScopeOpenBehavior.NEVER));
    Logger.start();
  }

  @Override
  public void robotPeriodic() {
    for (JsonNode step; (step = PENDING.poll()) != null; ) {
      switch (step.get("input").asText()) {
        case "speed" -> speed.set(step.get("value").asDouble());
        case "mode" -> mode.set(step.get("value").asText());
        case "remove" -> chooser.remove(step.get("value").asText());
        case "default" -> chooser.setDefault(step.get("value").asText());
        default -> chooser.clear();
      }
    }
    Logger.recordOutput("Net/Speed", speed.get(), "meters per second");
    Logger.recordOutput("Net/Plain", plain.get());
    Logger.recordOutput("Net/Enabled", enabled.get());
    Logger.recordOutput("Net/Mode", mode.get());
    Integer choice = chooser.getSelected();
    Logger.recordOutput("Net/Choice", choice == null ? -1 : choice);
    Logger.recordOutput("Net/Changes", changes.size());
    Logger.recordOutput("Net/Late", late.get());
    double s = speed.get();
    Logger.recordOutput("Net/Raw", new byte[] {(byte) (int) (s * 4), 7});
    Logger.recordOutput("Net/Flags", new boolean[] {s > 2.0, enabled.get()});
    Logger.recordOutput("Net/Counts", new long[] {(long) (s * 4), -3});
    Logger.recordOutput("Net/Numbers", new double[] {s, -s});
    Logger.recordOutput("Net/Words", new String[] {mode.get(), "x"});
    Logger.recordOutput("Net/Power", s * 2.0, mode.get().equals("slow") ? "watts" : "kilowatts");
  }
}
