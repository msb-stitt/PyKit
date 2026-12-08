package pykit.e2e;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import java.io.File;
import java.lang.foreign.Arena;
import java.lang.foreign.FunctionDescriptor;
import java.lang.foreign.Linker;
import java.lang.foreign.MemorySegment;
import java.lang.foreign.SymbolLookup;
import java.lang.foreign.ValueLayout;
import java.lang.invoke.MethodHandle;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.EnumSet;
import java.util.HashMap;
import java.util.HexFormat;
import java.util.List;
import java.util.Map;
import java.util.TreeMap;
import org.littletonrobotics.junction.LoggedRobot;
import org.littletonrobotics.junction.Logger;
import org.wpilib.driverstation.POVDirection;
import org.wpilib.driverstation.MatchType;
import org.wpilib.networktables.BooleanPublisher;
import org.wpilib.networktables.DoublePublisher;
import org.wpilib.networktables.NetworkTableEvent;
import org.wpilib.networktables.NetworkTableInstance;
import org.wpilib.networktables.NetworkTableListenerPoller;
import org.wpilib.networktables.Publisher;
import org.wpilib.networktables.StringPublisher;
import org.wpilib.hardware.hal.AllianceStationID;
import org.wpilib.hardware.hal.HAL;
import org.wpilib.hardware.hal.simulation.DriverStationDataJNI;
import org.wpilib.hardware.hal.simulation.PowerDistributionDataJNI;
import org.wpilib.hardware.hal.RobotMode;
import org.wpilib.simulation.DriverStationSim;
import org.wpilib.simulation.SimHooks;
import org.wpilib.system.RobotController;
import pykit.e2e.robots.DriveRobot;
import pykit.e2e.robots.InputsRobot;
import pykit.e2e.robots.NetworkRobot;
import pykit.e2e.robots.ReplayRobot;
import pykit.e2e.robots.ValuesRobot;

/**
 * Runs one scenario's robot in this JVM, on WPILib's simulated time, logging to the given file.
 * AdvantageKit's Logger starts once in a JVM, so each scenario runs in a JVM of its own.
 *
 * <p>Arguments: the scenario's file, the log's, and a log to replay, if the robot replays one.
 * Replaying, the robot runs through the log as fast as it can, and AdvantageKit ends the JVM at
 * the log's end.
 */
public final class ScenarioMain {
  /** The robot's loop period. */
  static final double PERIOD = 0.02;

  private ScenarioMain() {}

  public static void main(String[] args) throws Throwable {
    JsonNode scenario = new ObjectMapper().readTree(new File(args[0]));
    String log = args[1];
    String replayOf = args.length > 2 ? args[2] : null;

    HAL.initialize();
    SimHooks.pauseTiming();
    SimHooks.restartTiming();
    SimHooks.setProgramStarted(false);
    DriverStationSim.setRobotMode(RobotMode.TELEOPERATED);
    DriverStationSim.setEnabled(false);
    DriverStationSim.notifyNewData();

    NetworkTableListenerPoller poller = null;
    if (scenario.has("nt") && replayOf == null) {
      poller = new NetworkTableListenerPoller(NetworkTableInstance.getDefault());
      List<String> prefixes = new ArrayList<>();
      scenario.get("nt").forEach(p -> prefixes.add(p.asText()));
      poller.addListener(
          prefixes.toArray(new String[0]),
          EnumSet.of(NetworkTableEvent.Kind.PUBLISH, NetworkTableEvent.Kind.VALUE_ALL));
    }
    if (scenario.has("before") && replayOf == null) {
      for (JsonNode step : scenario.get("before")) {
        dashboard(step);
      }
    }
    if (scenario.has("metadata")) {
      scenario.get("metadata").properties().forEach(m -> Logger.recordMetadata(m.getKey(), m.getValue().asText()));
    }
    LoggedRobot robot =
        switch (scenario.get("robot").asText()) {
          case "replay" -> new ReplayRobot(log, replayOf);
          case "drive" -> new DriveRobot(log, replayOf);
          case "values" -> new ValuesRobot(log, replayOf);
          case "inputs" -> new InputsRobot(log, replayOf);
          case "network" -> new NetworkRobot(log, replayOf);
          default -> throw new IllegalArgumentException(scenario.get("robot").asText());
        };
    Thread thread = new Thread(robot::startCompetition, "robot");
    thread.setDaemon(true);
    thread.start();
    if (replayOf != null) {
      thread.join(10_000);
      throw new IllegalStateException("the replay did not reach its log's end");
    }
    for (int i = 0; !SimHooks.getProgramStarted(); i++) {
      if (!thread.isAlive() || i == 10_000) {
        throw new IllegalStateException("the robot did not start");
      }
      Thread.sleep(1);
    }

    for (JsonNode step : scenario.get("steps")) {
      switch (step.get("op").asText()) {
        case "run" -> run(step);
        case "joystick" -> joystick(step);
        case "output" -> {
          awaitCycleEnd();
          ValuesRobot.PENDING.add(step);
        }
        case "input", "alert" -> {
          awaitCycleEnd();
          InputsRobot.PENDING.add(step);
        }
        case "match" -> match(step);
        case "touchpad" -> touchpad(step);
        case "pd" -> powerDistribution(step);
        case "dashboard" -> dashboard(step);
        case "netset" -> {
          awaitCycleEnd();
          NetworkRobot.PENDING.add(step);
        }
        default -> throw new IllegalArgumentException(step.get("op").asText());
      }
    }

    if (poller != null) {
      awaitCycleEnd();
      List<String> typesOnly = new ArrayList<>();
      if (scenario.has("typesOnly")) {
        scenario.get("typesOnly").forEach(p -> typesOnly.add(p.asText()));
      }
      new ObjectMapper().writeValue(new File(log + ".nt.json"), ntTrace(poller, typesOnly));
    }
    robot.endCompetition();
    SimHooks.stepTimingAsync(1.0);
    thread.join(10_000);
    if (thread.isAlive()) {
      throw new IllegalStateException("the robot did not end");
    }
    System.exit(0);
  }

  /** The dashboard's publishers, kept while the scenario runs. */
  private static final Map<String, Publisher> DASHBOARD = new HashMap<>();

  /** Publishes a value to a topic, as a dashboard would. */
  private static void dashboard(JsonNode step) {
    NetworkTableInstance inst = NetworkTableInstance.getDefault();
    String topic = step.get("topic").asText();
    JsonNode value = step.get("value");
    switch (step.get("type").asText()) {
      case "double" ->
          ((DoublePublisher)
                  DASHBOARD.computeIfAbsent(topic, t -> inst.getDoubleTopic(t).publish()))
              .set(value.asDouble());
      case "boolean" ->
          ((BooleanPublisher)
                  DASHBOARD.computeIfAbsent(topic, t -> inst.getBooleanTopic(t).publish()))
              .set(value.asBoolean());
      default ->
          ((StringPublisher)
                  DASHBOARD.computeIfAbsent(topic, t -> inst.getStringTopic(t).publish()))
              .set(value.asText());
    }
  }

  /**
   * Each topic the poller heard of, by name, with its type, its properties and each value it took,
   * in order; with no values for those whose names start with one of typesOnly. tests/e2e/runner.py's
   * ntTrace is the same.
   */
  private static Map<String, Map<String, Object>> ntTrace(
      NetworkTableListenerPoller poller, List<String> typesOnly) throws Exception {
    Map<String, Map<String, Object>> topics = new TreeMap<>();
    for (NetworkTableEvent event : poller.readQueue()) {
      if (event.topicInfo != null) {
        Map<String, Object> topic = topics.computeIfAbsent(event.topicInfo.name, ScenarioMain::topic);
        topic.put("type", event.topicInfo.typeStr);
      } else {
        String name = event.valueData.getTopic().getName();
        @SuppressWarnings("unchecked")
        List<Object> values =
            (List<Object>) topics.computeIfAbsent(name, ScenarioMain::topic).get("values");
        values.add(ntValue(event.valueData.value.getValue()));
      }
    }
    ObjectMapper json = new ObjectMapper();
    for (Map.Entry<String, Map<String, Object>> topic : topics.entrySet()) {
      topic
          .getValue()
          .put(
              "properties",
              json.readTree(NetworkTableInstance.getDefault().getTopic(topic.getKey()).getProperties()));
      if (typesOnly.stream().anyMatch(topic.getKey()::startsWith)) {
        topic.getValue().put("values", List.of());
      }
    }
    return topics;
  }

  private static Map<String, Object> topic(String name) {
    Map<String, Object> topic = new TreeMap<>();
    topic.put("values", new ArrayList<>());
    return topic;
  }

  /** A NetworkTables value as JSON holds it: a number not finite as its name, bytes as hex. */
  private static Object ntValue(Object value) {
    if (value instanceof byte[] bytes) {
      return HexFormat.of().formatHex(bytes);
    }
    if (value instanceof Double d && !Double.isFinite(d)) {
      return d.toString();
    }
    if (value instanceof double[] array) {
      List<Object> list = new ArrayList<>();
      for (double v : array) {
        list.add(ntValue(v));
      }
      return list;
    }
    if (value instanceof float[] array) {
      List<Object> list = new ArrayList<>();
      for (float v : array) {
        list.add(ntValue((double) v));
      }
      return list;
    }
    if (value instanceof Float f) {
      return ntValue((double) f);
    }
    return value;
  }

  /** Sets the match's data, as a field management system would. */
  private static void match(JsonNode step) {
    DriverStationSim.setEventName(step.get("eventName").asText());
    DriverStationSim.setGameData(step.get("gameData").asText());
    DriverStationSim.setMatchNumber(step.get("matchNumber").asInt());
    DriverStationSim.setReplayNumber(step.get("replayNumber").asInt());
    DriverStationSim.setMatchType(MatchType.valueOf(step.get("matchType").asText()));
    DriverStationSim.setMatchTime(step.get("matchTime").asDouble());
    DriverStationSim.setAllianceStationId(
        AllianceStationID.valueOf(step.get("allianceStation").asText()));
    DriverStationSim.setEStop(step.get("eStop").asBoolean());
    DriverStationSim.setFmsAttached(step.get("fmsAttached").asBoolean());
    DriverStationSim.setOpMode(step.has("opModeId") ? step.get("opModeId").asLong() : 0);
  }

  /**
   * Sets joystick 0's name, type, outputs and touchpads: their count, each one's fingers, and each
   * finger.
   */
  private static void touchpad(JsonNode step) {
    DriverStationSim.setJoystickName(0, step.get("name").asText());
    DriverStationSim.setJoystickGamepadType(0, step.get("type").asInt());
    DriverStationSim.setJoystickIsGamepad(0, step.get("isGamepad").asBoolean());
    DriverStationSim.setJoystickSupportedOutputs(
        0, step.has("supportedOutputs") ? step.get("supportedOutputs").asInt() : 0);
    int count = step.get("count").asInt();
    int[] fingers = new int[count];
    java.util.Arrays.fill(fingers, step.get("fingers").asInt());
    DriverStationDataJNI.setTouchpadCounts(0, count, fingers);
    for (JsonNode f : step.get("touches")) {
      DriverStationDataJNI.setTouchpadFinger(
          0, f.get(0).asInt(), f.get(1).asInt(), f.get(2).asBoolean(),
          (float) f.get(3).asDouble(), (float) f.get(4).asDouble());
    }
  }

  /** Sets power distribution module 1's voltage, temperature and channel currents. */
  private static void powerDistribution(JsonNode step) {
    PowerDistributionDataJNI.setVoltage(1, step.get("voltage").asDouble());
    PowerDistributionDataJNI.setTemperature(1, step.get("temperature").asDouble());
    JsonNode currents = step.get("currents");
    for (int i = 0; i < currents.size(); i++) {
      PowerDistributionDataJNI.setCurrent(1, i, currents.get(i).asDouble());
    }
  }

  /** Runs the robot for a number of seconds, enabled or not, one loop period at a time. */
  private static void run(JsonNode step) throws Throwable {
    DriverStationSim.setDsAttached(true);
    DriverStationSim.setEnabled(step.get("enabled").asBoolean());
    long cycles = Math.round(step.get("seconds").asDouble() / PERIOD);
    for (long i = 0; i < cycles; i++) {
      awaitCycleEnd();
      DriverStationSim.notifyNewData();
      SimHooks.stepTiming(PERIOD);
    }
  }

  /** HALSIM_NotifierInfo's size, and its alarm time's offset, from the HAL's NotifierData.h. */
  private static final int INFO_SIZE = 96;

  private static final int ALARM_TIME = 72;
  private static final int MAX_NOTIFIERS = 16;

  /** The HAL's HALSIM_GetNotifierInfo, which WPILib's Java API does not offer. */
  private static final MethodHandle GET_NOTIFIER_INFO =
      Linker.nativeLinker()
          .downcallHandle(
              SymbolLookup.libraryLookup(
                      Path.of(System.getProperty("java.library.path"))
                          .resolve(System.mapLibraryName("wpiHal")),
                      Arena.global())
                  .find("HALSIM_GetNotifierInfo")
                  .orElseThrow(),
              FunctionDescriptor.of(ValueLayout.JAVA_INT, ValueLayout.ADDRESS, ValueLayout.JAVA_INT));

  /**
   * Waits until the robot's loop has set its notifier's alarm for a time after now, which it does
   * when a cycle ends, so that time steps only between cycles. The loop watchdog has a notifier of
   * its own, so the HAL's next timeout does not tell.
   */
  private static void awaitCycleEnd() throws Throwable {
    long deadline = System.nanoTime() + 10_000_000_000L;
    while (true) {
      long alarm = robotAlarm();
      if (alarm != Long.MAX_VALUE && alarm > RobotController.getMonotonicTime()) {
        return;
      }
      if (System.nanoTime() > deadline) {
        throw new IllegalStateException("the robot's cycle did not end");
      }
      Thread.onSpinWait();
    }
  }

  /** The alarm time of the notifier named LoggedRobot, Long.MAX_VALUE while none is set. */
  private static long robotAlarm() throws Throwable {
    try (Arena arena = Arena.ofConfined()) {
      MemorySegment infos = arena.allocate((long) INFO_SIZE * MAX_NOTIFIERS, 8);
      int count = (int) GET_NOTIFIER_INFO.invokeExact(infos, MAX_NOTIFIERS);
      for (int i = 0; i < Math.min(count, MAX_NOTIFIERS); i++) {
        MemorySegment info = infos.asSlice((long) i * INFO_SIZE, INFO_SIZE);
        if (info.getString(4).equals("LoggedRobot")) {
          return info.get(ValueLayout.JAVA_LONG, ALARM_TIME);
        }
      }
    }
    throw new IllegalStateException("the robot has no notifier named LoggedRobot");
  }

  /** Sets joystick 0's axes, buttons and POV, and what it has of each. */
  private static void joystick(JsonNode step) {
    DriverStationSim.setJoystickAxesAvailable(0, step.get("axesAvailable").asInt());
    DriverStationSim.setJoystickButtonsAvailable(0, step.get("buttonsAvailable").asLong());
    DriverStationSim.setJoystickPOVsAvailable(0, step.get("povsAvailable").asInt());
    step.get("axes").properties()
        .forEach(e -> DriverStationSim.setJoystickAxis(0, Integer.parseInt(e.getKey()), e.getValue().asDouble()));
    step.get("buttons").properties()
        .forEach(e -> DriverStationSim.setJoystickButton(0, Integer.parseInt(e.getKey()), e.getValue().asBoolean()));
    step.get("povs").properties()
        .forEach(e -> DriverStationSim.setJoystickPOV(0, Integer.parseInt(e.getKey()), POVDirection.valueOf(e.getValue().asText())));
  }
}
