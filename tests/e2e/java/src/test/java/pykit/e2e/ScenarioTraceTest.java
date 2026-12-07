package pykit.e2e;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.SerializationFeature;
import java.io.File;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.TreeMap;
import java.util.TreeSet;
import java.util.stream.Stream;
import org.junit.jupiter.api.DynamicTest;
import org.junit.jupiter.api.TestFactory;

/**
 * Runs each scenario in ../scenarios by AdvantageKit, in a JVM of its own, and holds its decoded log
 * to the committed trace in ../traces; with PARITY_WRITE set, writes the trace instead. A scenario
 * naming entries to replay has its robot replay its log, in another JVM, and that log decoded too.
 */
class ScenarioTraceTest {
  private static final Path E2E = Path.of("..").toAbsolutePath().normalize();
  /** The tolerance numbers agree within, in each value's unit, unless a scenario names its own. */
  static final double TOLERANCE = 1e-9;

  private static final ObjectMapper JSON =
      new ObjectMapper().enable(SerializationFeature.INDENT_OUTPUT);

  @TestFactory
  Stream<DynamicTest> scenarios() throws Exception {
    List<Path> files;
    try (Stream<Path> list = Files.list(E2E.resolve("scenarios"))) {
      files = list.filter(p -> p.toString().endsWith(".json")).sorted().toList();
    }
    return files.stream()
        .map(p -> DynamicTest.dynamicTest(p.getFileName().toString(), () -> check(p)));
  }

  private static void check(Path scenarioFile) throws Exception {
    String name = scenarioFile.getFileName().toString().replace(".json", "");
    JsonNode scenario = JSON.readTree(scenarioFile.toFile());
    Path folder = Files.createTempDirectory("pykit-e2e");
    Path log = folder.resolve(name + ".wpilog");
    runRobot(scenarioFile.toString(), log.toString());
    Map<String, Object> trace = new TreeMap<>();
    List<String> typesOnly =
        scenario.has("typesOnly") ? strings(scenario.get("typesOnly")) : List.of();
    trace.put(
        "log", LogTrace.decode(log.toString(), strings(scenario.get("compare")), typesOnly));

    if (scenario.has("replay")) {
      Path replay = folder.resolve(name + "_replay.wpilog");
      runRobot(scenarioFile.toString(), replay.toString(), log.toString());
      trace.put("replay", LogTrace.decode(replay.toString(), strings(scenario.get("replay"))));
      assertReplayed(log.toString(), replay.toString(), strings(scenario.get("replay")));
    }

    File traceFile = E2E.resolve("traces").resolve(name + ".json").toFile();
    if (System.getenv("PARITY_WRITE") != null) {
      JSON.writeValue(traceFile, trace);
    } else {
      double tolerance = scenario.has("tolerance") ? scenario.get("tolerance").asDouble() : TOLERANCE;
      String difference =
          firstDifference(JSON.readTree(traceFile), JSON.valueToTree(trace), tolerance, "");
      assertNull(difference, name);
    }
  }

  /** Runs ScenarioMain with args in a JVM of its own, and fails unless it ends well. */
  private static void runRobot(String... args) throws Exception {
    List<String> command =
        new ArrayList<>(
            List.of(
                ProcessHandle.current().info().command().orElseThrow(),
                "-Djava.library.path=" + System.getProperty("java.library.path"),
                "--enable-native-access=ALL-UNNAMED",
                "-cp",
                System.getProperty("java.class.path"),
                ScenarioMain.class.getName()));
    command.addAll(List.of(args));
    Process process = new ProcessBuilder(command).redirectErrorStream(true).start();
    String output = new String(process.getInputStream().readAllBytes());
    assertEquals(0, process.waitFor(), output);
  }

  /**
   * Fails unless each output the robot recorded under the replay's prefixes is recorded alike,
   * record for record, by its replay, but for the log's last cycle, which AdvantageKit's replay
   * ends before; and changes, so that an output replayed as a constant fails.
   */
  private static void assertReplayed(String log, String replay, List<String> prefixes)
      throws Exception {
    List<String> outputs =
        prefixes.stream()
            .filter(p -> p.startsWith("/ReplayOutputs/"))
            .map(p -> "/RealOutputs/" + p.substring("/ReplayOutputs/".length()))
            .toList();
    Map<String, Map<String, Object>> recorded = LogTrace.decode(log, outputs);
    Map<String, Map<String, Object>> replayed = LogTrace.decode(replay, List.of("/ReplayOutputs/"));
    assertFalse(recorded.isEmpty());
    for (Map.Entry<String, Map<String, Object>> entry : recorded.entrySet()) {
      String key = entry.getKey().substring("/RealOutputs/".length());
      List<?> records = (List<?>) entry.getValue().get("records");
      assertTrue(records.stream().map(r -> ((List<?>) r).get(1)).distinct().count() > 1, key);
      List<?> replays = (List<?>) replayed.get("/ReplayOutputs/" + key).get("records");
      assertTrue(replays.size() >= records.size() - 1, key);
      assertEquals(records.subList(0, replays.size()), replays, key);
    }
  }

  private static List<String> strings(JsonNode array) {
    List<String> list = new ArrayList<>();
    array.forEach(p -> list.add(p.asText()));
    return list;
  }

  /** Where actual first parts from held, or null: numbers within tolerance, the rest equal. */
  static String firstDifference(JsonNode held, JsonNode actual, double tolerance, String at) {
    if (held.isNumber() && actual.isNumber()) {
      return Math.abs(held.asDouble() - actual.asDouble()) <= tolerance
          ? null
          : at + ": held " + held + ", now " + actual;
    }
    if (held.isObject() && actual.isObject()) {
      Set<String> heldNames = new TreeSet<>();
      held.fieldNames().forEachRemaining(heldNames::add);
      Set<String> actualNames = new TreeSet<>();
      actual.fieldNames().forEachRemaining(actualNames::add);
      if (!heldNames.equals(actualNames)) {
        return at + ": held " + heldNames + ", now " + actualNames;
      }
      for (String key : heldNames) {
        String difference = firstDifference(held.get(key), actual.get(key), tolerance, at + "/" + key);
        if (difference != null) {
          return difference;
        }
      }
      return null;
    }
    if (held.isArray() && actual.isArray()) {
      for (int i = 0; i < Math.min(held.size(), actual.size()); i++) {
        String difference = firstDifference(held.get(i), actual.get(i), tolerance, at + "[" + i + "]");
        if (difference != null) {
          return difference;
        }
      }
      return held.size() == actual.size()
          ? null
          : at + ": held " + held.size() + ", now " + actual.size();
    }
    return held.equals(actual) ? null : at + ": held " + held + ", now " + actual;
  }
}
