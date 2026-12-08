from typing import Iterator, TypeVar

from wpilog import DataLogReader, DataLogRecord

from pykit.logreplaysource import LogReplaySource
from pykit.logtable import LogTable
from pykit.logvalue import LogValue
from pykit.wpilog import wpilogconstants

T = TypeVar("T")


def safeNext(val: Iterator[T]) -> None | T:
    """
    Safely gets the next item from an iterator, returning None if the iterator is exhausted.

    :param val: The iterator.
    :return: The next item or None.
    """
    try:
        return next(val)
    except StopIteration:
        return None


class WPILOGReader(LogReplaySource):
    """
    Reads a `.wpilog` file and provides the data as a replay source for the logger.
    """

    timestamp: int | None

    def __init__(self, filename: str) -> None:
        """
        Initializes the WPILOGReader.

        :param filename: The path to the `.wpilog` file.
        """
        self.filename = filename
        # Predeclare records to satisfy typing before start() initializes it
        self.records: Iterator[DataLogRecord] = iter(())

    def start(self) -> None:
        """
        Initializes the reader by opening the log file and preparing to read records.
        """
        self.reader = DataLogReader(self.filename)
        self.isValid = (
            self.reader.is_valid()
            and self.reader.get_extra_header() in wpilogconstants.replayableHeaders
        )
        self.records = iter(())

        if self.isValid:
            # Create a new iterator for the initial entry scan
            self.records = iter(self.reader)
            self.entryIds: dict[int, str] = {}
            self.entryTypes: dict[int, LogValue.LoggableType] = {}
            self.timestamp = None
            self.entryCustomTypes: dict[int, str] = {}
            self.entryUnits: dict[int, str] = {}

        else:
            print(
                "[WPILogReader] invalid data log!\n"
                + "WPILogReader MUST use a WPILog generated with a WPILOGWriter"
            )

    def updateTable(self, table: LogTable) -> bool:
        """
        Updates a LogTable with the next record from the log file.

        This method iterates through the log records, populating the provided
        `LogTable` with data corresponding to a single timestamp.

        :param table: The `LogTable` to update.
        :return: True if the table was updated and there may be more data,
                 False if the end of the log was reached.
        """
        if not self.isValid:
            return False

        if self.timestamp is not None:
            table.setTimestamp(self.timestamp)

        keepLogging = False
        while (record := safeNext(self.records)) is not None:
            if record.is_control():
                if record.is_start():
                    startData = record.get_start_data()
                    self.entryIds[startData.entry] = startData.name
                    typeStr = startData.type
                    entryType = LogValue.LoggableType.fromWPILOGType(typeStr)
                    self.entryTypes[startData.entry] = entryType
                    # A type kept as AdvantageKit's reader keeps it: each raw type but raw itself,
                    # and json
                    if (
                        entryType == LogValue.LoggableType.Raw and typeStr != "raw"
                    ) or typeStr == "json":
                        self.entryCustomTypes[startData.entry] = typeStr
                    unit = _parseUnit(startData.metadata)
                    if unit is not None:
                        self.entryUnits[startData.entry] = unit
                    if startData.name == self.timestampKey and unit != "nanoseconds":
                        raise RuntimeError(
                            "[PyKit] The replay log uses an incompatible timestamp unit. Logs "
                            "must be recorded and replayed on the same version of PyKit."
                        )
                elif record.is_set_metadata():
                    metadata = record.get_set_metadata_data()
                    unit = _parseUnit(metadata.metadata)
                    if unit is not None:
                        self.entryUnits[metadata.entry] = unit
                    else:
                        self.entryUnits.pop(metadata.entry, None)
            else:
                entry = self.entryIds.get(record.get_entry())
                if entry is not None:
                    if entry == self.timestampKey:
                        firsttimestamp = self.timestamp is None
                        self.timestamp = record.get_integer()
                        if firsttimestamp:
                            assert self.timestamp is not None
                            table.setTimestamp(self.timestamp)
                        else:
                            keepLogging = True  # we still have a timestamp, just need to wait until next iter
                            break
                    elif self.timestamp is not None:
                        # Each record after a timestamp is its cycle's, as AdvantageKit's
                        # reader takes it; a record's own time is held only to the microsecond
                        entry = entry[1:]
                        if entry.startswith("ReplayOutputs"):
                            continue
                        customType = self.entryCustomTypes.get(record.get_entry())
                        entryType = self.entryTypes.get(record.get_entry())
                        if customType is None:
                            customType = ""
                        match entryType:
                            case LogValue.LoggableType.Raw:
                                table.putValue(
                                    entry,
                                    LogValue.withType(
                                        entryType, record.get_raw(), customType
                                    ),
                                )
                            case LogValue.LoggableType.Boolean:
                                table.putValue(
                                    entry,
                                    LogValue.withType(
                                        entryType, record.get_boolean(), customType
                                    ),
                                )
                            case LogValue.LoggableType.Integer:
                                table.putValue(
                                    entry,
                                    LogValue.withType(
                                        entryType, record.get_integer(), customType
                                    ),
                                )
                            case LogValue.LoggableType.Float:
                                table.putValue(
                                    entry,
                                    LogValue.withType(
                                        entryType,
                                        record.get_float(),
                                        customType,
                                        self.entryUnits.get(record.get_entry()),
                                    ),
                                )
                            case LogValue.LoggableType.Double:
                                table.putValue(
                                    entry,
                                    LogValue.withType(
                                        entryType,
                                        record.get_double(),
                                        customType,
                                        self.entryUnits.get(record.get_entry()),
                                    ),
                                )
                            case LogValue.LoggableType.String:
                                table.putValue(
                                    entry,
                                    LogValue.withType(
                                        entryType, record.get_string(), customType
                                    ),
                                )
                            case LogValue.LoggableType.BooleanArray:
                                table.putValue(
                                    entry,
                                    LogValue.withType(
                                        entryType,
                                        record.get_boolean_array(),
                                        customType,
                                    ),
                                )
                            case LogValue.LoggableType.IntegerArray:
                                table.putValue(
                                    entry,
                                    LogValue.withType(
                                        entryType,
                                        record.get_integer_array(),
                                        customType,
                                    ),
                                )
                            case LogValue.LoggableType.FloatArray:
                                table.putValue(
                                    entry,
                                    LogValue.withType(
                                        entryType, record.get_float_array(), customType
                                    ),
                                )
                            case LogValue.LoggableType.DoubleArray:
                                table.putValue(
                                    entry,
                                    LogValue.withType(
                                        entryType, record.get_double_array(), customType
                                    ),
                                )
                            # pragma: no branch: the cases above are each loggable type
                            case LogValue.LoggableType.StringArray:  # pragma: no branch
                                table.putValue(
                                    entry,
                                    LogValue.withType(
                                        entryType, record.get_string_array(), customType
                                    ),
                                )

        return keepLogging


def _parseUnit(metadata: str) -> str | None:
    """An entry's unit, as AdvantageKit's reader finds it: the text after "unit":" up to the next
    quote, or None."""
    start = metadata.find('"unit":"')
    if start == -1:
        return None
    start += len('"unit":"')
    end = metadata.find('"', start)
    return metadata[start:end] if end != -1 else None
