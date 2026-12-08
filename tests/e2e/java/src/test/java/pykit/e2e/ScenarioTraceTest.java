package pykit.e2e;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.SerializationFeature;
import java.io.File;
import java.nio.ByteBuffer;
import java.nio.ByteOrder;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.StandardCopyOption;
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
    Map<String, Object> trace = new TreeMap<>();
    if (scenario.has("logFolder")) {
      Path logs = Files.createDirectory(folder.resolve("logs"));
      runRobot(scenarioFile.toString(), logs.toString());
      Path file;
      try (Stream<Path> list = Files.list(logs)) {
        file = list.filter(p -> p.toString().endsWith(".wpilog")).reduce((a, b) -> {
          throw new IllegalStateException("more than one log");
        }).orElseThrow();
      }
      Files.move(file, log);
      trace.put("file", masked(file.getFileName().toString()));
    } else {
      runRobot(scenarioFile.toString(), log.toString());
    }
    List<String> typesOnly =
        scenario.has("typesOnly") ? strings(scenario.get("typesOnly")) : List.of();
    trace.put(
        "log", LogTrace.decode(log.toString(), strings(scenario.get("compare")), typesOnly));
    if (scenario.has("nt")) {
      trace.put("nt", JSON.readTree(new File(log + ".nt.json")));
    }

    if (scenario.has("replay")) {
      Path replay = folder.resolve(name + "_replay.wpilog");
      runRobot(scenarioFile.toString(), replay.toString(), log.toString());
      trace.put("replay", LogTrace.decode(replay.toString(), strings(scenario.get("replay"))));
      assertReplayed(log.toString(), replay.toString(), strings(scenario.get("replay")), 0.0);
    }

    File traceFile = E2E.resolve("traces").resolve(name + ".json").toFile();
    if (scenario.has("replay")) {
      crossReplay(scenarioFile, scenario, log, folder, traceFile);
    }
    if (System.getenv("PARITY_WRITE") != null) {
      JSON.writeValue(traceFile, trace);
    } else {
      double tolerance = scenario.has("tolerance") ? scenario.get("tolerance").asDouble() : TOLERANCE;
      String difference =
          firstDifference(JSON.readTree(traceFile), JSON.valueToTree(trace), tolerance, "");
      assertNull(difference, name);
    }
  }

  /**
   * With PARITY_WRITE set, keeps the log in ../traces as name.akit.wpilog, for PyKit to replay;
   * otherwise replays PyKit's committed log, name.pykit.wpilog, and holds what it replays to the
   * trace's replay, as its own log's replay is held.
   */
  private static void crossReplay(
      Path scenarioFile, JsonNode scenario, Path log, Path folder, File traceFile)
      throws Exception {
    String name = scenarioFile.getFileName().toString().replace(".json", "");
    Path traces = E2E.resolve("traces");
    if (System.getenv("PARITY_WRITE") != null) {
      Files.copy(log, traces.resolve(name + ".akit.wpilog"), StandardCopyOption.REPLACE_EXISTING);
      return;
    }
    Path pykitLog = folder.resolve(name + ".pykit.wpilog");
    Files.write(pykitLog, withHeader(Files.readAllBytes(traces.resolve(name + ".pykit.wpilog"))));
    Path replay = folder.resolve(name + "_pykit_replay.wpilog");
    List<String> prefixes = strings(scenario.get("replay"));
    runRobot(scenarioFile.toString(), replay.toString(), pykitLog.toString());
    double tolerance = scenario.has("tolerance") ? scenario.get("tolerance").asDouble() : TOLERANCE;
    String difference =
        firstDifference(
            JSON.readTree(traceFile).get("replay"),
            JSON.valueToTree(LogTrace.decode(replay.toString(), prefixes)),
            tolerance,
            "PyKit's log replayed");
    assertNull(difference, name);
    assertReplayed(pykitLog.toString(), replay.toString(), prefixes, tolerance);
  }

  /**
   * A WPILOG with AdvantageKit's extra header in place of its own, since AdvantageKit's reader
   * refuses a log under any other, and PyKit names itself there. The header is "WPILOG", a 2-byte
   * version, then the extra header's length, 4 bytes little-endian, and its bytes.
   */
  private static byte[] withHeader(byte[] log) {
    ByteBuffer in = ByteBuffer.wrap(log).order(ByteOrder.LITTLE_ENDIAN);
    int extraLength = in.getInt(8);
    byte[] extra = "AdvantageKit".getBytes(StandardCharsets.UTF_8);
    ByteBuffer out =
        ByteBuffer.allocate(log.length - extraLength + extra.length).order(ByteOrder.LITTLE_ENDIAN);
    out.put(log, 0, 8).putInt(extra.length).put(extra);
    out.put(log, 12 + extraLength, log.length - 12 - extraLength);
    return out.array();
  }

  /**
   * A log's name with its library's prefix, its date and its random identifier masked, as
   * tests/e2e/test_e2e.py masks it.
   */
  private static String masked(String filename) {
    return filename
        .replaceFirst("^(akit|pykit)_", "LIBRARY_")
        .replaceAll("\\d\\d-\\d\\d-\\d\\d_\\d\\d-\\d\\d-\\d\\d", "DATE")
        .replaceAll("[0-9a-f]{16}", "IDENTIFIER");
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
   * ends before; and that under each prefix some output changes, so that outputs replayed as
   * constants fail. Numbers agree within tolerance: exactly when a library replays its own log.
   */
  private static void assertReplayed(
      String log, String replay, List<String> prefixes, double tolerance) throws Exception {
    List<String> outputs =
        prefixes.stream()
            .filter(p -> p.startsWith("/ReplayOutputs/"))
            .map(p -> "/RealOutputs/" + p.substring("/ReplayOutputs/".length()))
            .toList();
    Map<String, Map<String, Object>> recorded = LogTrace.decode(log, outputs);
    Map<String, Map<String, Object>> replayed = LogTrace.decode(replay, List.of("/ReplayOutputs/"));
    for (String prefix : outputs) {
      assertTrue(
          recorded.entrySet().stream()
              .filter(e -> e.getKey().startsWith(prefix))
              .anyMatch(
                  e ->
                      ((List<?>) e.getValue().get("records"))
                              .stream().map(r -> ((List<?>) r).get(1)).distinct().count()
                          > 1),
          prefix);
    }
    for (Map.Entry<String, Map<String, Object>> entry : recorded.entrySet()) {
      String key = entry.getKey().substring("/RealOutputs/".length());
      List<?> records = (List<?>) entry.getValue().get("records");
      List<?> replays = (List<?>) replayed.get("/ReplayOutputs/" + key).get("records");
      assertTrue(replays.size() >= records.size() - 1, key);
      assertNull(
          firstDifference(
              JSON.valueToTree(records.subList(0, replays.size())),
              JSON.valueToTree(replays),
              tolerance,
              key),
          key);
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
