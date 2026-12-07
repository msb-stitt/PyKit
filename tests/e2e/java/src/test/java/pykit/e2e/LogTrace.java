package pykit.e2e;

import java.io.IOException;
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
 * name, with its type, its metadata and its records, each a timestamp and a value. A timestamp is
 * from the log's first data record, since the simulation's clock starts at the computer's.
 * tests/e2e/logtrace.py decodes PyKit's logs the same way.
 */
final class LogTrace {
  private LogTrace() {}

  /** The entries of the log at path whose names start with one of prefixes. */
  static Map<String, Map<String, Object>> decode(String path, List<String> prefixes)
      throws IOException {
    Map<Integer, Map<String, Object>> byId = new HashMap<>();
    Map<String, Map<String, Object>> trace = new TreeMap<>();
    Long base = null;
    for (DataLogRecord record : new DataLogReader(path)) {
      if (base == null && !record.isControl()) {
        base = record.getTimestamp();
      }
      if (record.isStart()) {
        DataLogRecord.StartRecordData start = record.getStartData();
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
          byId.get(data.entry).put("metadata", data.metadata);
        }
      } else if (!record.isControl() && byId.containsKey(record.getEntry())) {
        Map<String, Object> entry = byId.get(record.getEntry());
        @SuppressWarnings("unchecked")
        List<List<Object>> records = (List<List<Object>>) entry.get("records");
        records.add(
            List.of(record.getTimestamp() - base, value(record, (String) entry.get("type"))));
      }
    }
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
      default -> HexFormat.of().formatHex(record.getRaw());
    };
  }

  private static Object number(double v) {
    return Double.isFinite(v) ? (Object) v : Double.toString(v);
  }
}
