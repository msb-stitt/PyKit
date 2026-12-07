package pykit.e2e;

import java.io.IOException;
import java.nio.ByteBuffer;
import java.nio.ByteOrder;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.HexFormat;
import java.util.List;
import java.util.Map;
import java.util.TreeMap;
import org.wpilib.datalog.DataLogReader;
import org.wpilib.datalog.DataLogRecord;

/**
 * A log decoded for comparison: each entry whose name starts with one of the given prefixes, by
 * name, with its type, its metadata, each change to its metadata with its timestamp, and its
 * records, each a timestamp and a value. A timestamp is from the log's first record's, and a
 * /Timestamp value from its first, since the simulation's clock starts at the computer's.
 * tests/e2e/logtrace.py decodes PyKit's logs the same way.
 */
final class LogTrace {
  private LogTrace() {}

  /** The entries of the log at path whose names start with one of prefixes. */
  static Map<String, Map<String, Object>> decode(String path, List<String> prefixes)
      throws IOException {
    return decode(path, prefixes, List.of());
  }

  /**
   * The entries of the log at path whose names start with one of prefixes, with no records for
   * those whose names start with one of typesOnly, whose values the two libraries read from
   * different sources.
   */
  static Map<String, Map<String, Object>> decode(
      String path, List<String> prefixes, List<String> typesOnly) throws IOException {
    Map<Integer, Map<String, Object>> byId = new HashMap<>();
    Map<String, Map<String, Object>> trace = new TreeMap<>();
    Long base = null;
    Long timestampBase = null;
    int timestampId = -1;
    for (DataLogRecord record : new DataLogReader(path)) {
      if (base == null && !record.isControl()) {
        base = record.getTimestamp();
      }
      if (record.isStart()) {
        DataLogRecord.StartRecordData start = record.getStartData();
        if (start.name.equals("/Timestamp")) {
          timestampId = start.entry;
        }
        if (prefixes.stream().anyMatch(start.name::startsWith)) {
          Map<String, Object> entry = new TreeMap<>();
          entry.put("type", start.type);
          entry.put("metadata", start.metadata);
          entry.put("records", new ArrayList<List<Object>>());
          byId.put(start.entry, entry);
          trace.put(start.name, entry);
        }
      } else if (record.isSetMetadata()) {
        DataLogRecord.MetadataRecordData data = record.getSetMetadataData();
        if (byId.containsKey(data.entry)) {
          @SuppressWarnings("unchecked")
          List<List<Object>> changes =
              (List<List<Object>>)
                  byId.get(data.entry).computeIfAbsent("metadataChanges", k -> new ArrayList<>());
          changes.add(List.of(record.getTimestamp() - base, data.metadata));
        }
      } else if (!record.isControl() && byId.containsKey(record.getEntry())) {
        Map<String, Object> entry = byId.get(record.getEntry());
        @SuppressWarnings("unchecked")
        List<List<Object>> records = (List<List<Object>>) entry.get("records");
        Object value = value(record, (String) entry.get("type"));
        if (record.getEntry() == timestampId) {
          if (timestampBase == null) {
            timestampBase = (Long) value;
          }
          value = (Long) value - timestampBase;
        }
        records.add(List.of(record.getTimestamp() - base, value));
      }
    }
    trace.forEach(
        (name, entry) -> {
          if (typesOnly.stream().anyMatch(name::startsWith)) {
            entry.put("records", List.of());
          }
        });
    return trace;
  }

  /** A record's value as JSON holds it: a number not finite as its name, bytes as hex. */
  private static Object value(DataLogRecord record, String type) {
    return switch (type) {
      case "boolean" -> record.getBoolean();
      case "int64" -> record.getInteger();
      case "float" -> number(record.getFloat());
      case "double" -> number(record.getDouble());
      case "string", "json" -> record.getString();
      case "boolean[]" -> {
        List<Object> list = new ArrayList<>();
        for (boolean b : record.getBooleanArray()) {
          list.add(b);
        }
        yield list;
      }
      case "int64[]" -> {
        List<Object> list = new ArrayList<>();
        for (long v : record.getIntegerArray()) {
          list.add(v);
        }
        yield list;
      }
      case "float[]" -> {
        List<Object> list = new ArrayList<>();
        for (float v : record.getFloatArray()) {
          list.add(number(v));
        }
        yield list;
      }
      case "double[]" -> {
        List<Object> list = new ArrayList<>();
        for (double v : record.getDoubleArray()) {
          list.add(number(v));
        }
        yield list;
      }
      case "string[]" -> List.of(record.getStringArray());
      default -> struct(type, record.getRaw());
    };
  }

  /** The doubles of each struct a trace reads as numbers, by its name. */
  private static final Map<String, Integer> STRUCT_DOUBLES =
      Map.of("Pose2d", 3, "Translation2d", 2, "Rotation2d", 1);

  /**
   * A struct of doubles as its numbers, an array of them as a list of each one's, so that they
   * compare within a tolerance; any other bytes as hex.
   */
  private static Object struct(String type, byte[] raw) {
    String name = type.replace("struct:", "").replace("[]", "");
    if (!type.startsWith("struct:") || !STRUCT_DOUBLES.containsKey(name)) {
      return HexFormat.of().formatHex(raw);
    }
    ByteBuffer buffer = ByteBuffer.wrap(raw).order(ByteOrder.LITTLE_ENDIAN);
    List<Object> structs = new ArrayList<>();
    while (buffer.hasRemaining()) {
      List<Object> doubles = new ArrayList<>();
      for (int i = 0; i < STRUCT_DOUBLES.get(name); i++) {
        doubles.add(number(buffer.getDouble()));
      }
      structs.add(doubles);
    }
    return type.endsWith("[]") ? structs : structs.get(0);
  }

  private static Object number(double v) {
    return Double.isFinite(v) ? (Object) v : Double.toString(v);
  }
}
