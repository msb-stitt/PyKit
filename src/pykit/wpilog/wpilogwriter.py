import os
import random
import datetime
from tempfile import gettempdir

from typing import TYPE_CHECKING

from wpilib import RobotBase, RobotController
from wpilog import DataLogWriter
from pykit.logdatareciever import LogDataReciever
from pykit.logger import Logger
from pykit.logtable import LogTable
from pykit.logvalue import LogValue
from pykit.wpilog import wpilogconstants

# How long the Driver Station is attached with a valid clock before the log takes the date
TIMESTAMP_UPDATE_DELAY_NS = 5_000_000_000

if TYPE_CHECKING:
    from wpilog import DataLog


ASCOPE_FILENAME = "ascope-log-path.txt"


class WPILOGWriter(LogDataReciever):
    """
    A data receiver that writes log data to a `.wpilog` file.

    This class handles the creation and writing of log files in the standard
    WPILib format, including automatic file naming and handling of data types.
    """

    log: "DataLog"
    defaultPathRio: str = "/U/logs"
    defaultPathSim: str = "pyLogs"

    folder: str
    filename: str
    randomIdentifier: str
    dsAttachedTime: int | None = None
    autoRename: bool
    logDate: datetime.datetime | None
    logMatchText: str

    isOpen: bool = False
    lastTable: LogTable
    timestampId: int
    entryIds: dict[str, int]
    entryTypes: dict[str, LogValue.LoggableType]
    entryUnits: dict[str, str]

    def __init__(self, filename: str | None = None, path: str | None = None) -> None:
        """
        Initializes the WPILOGWriter.

        :param filename: The path to the `.wpilog` file. If None, a default path is used,
                         and the file is named with a random identifier.
        :param path: The directory to save the log file. If None, a default path is used based
                         on whether it's running in simulation or on the robot.

        in the event that both a filename and a path are provided, the combination of the path and
        the filename will be used in determining the location of where to put the log file
        """
        actualPath = (
            (self.defaultPathSim if RobotBase.is_simulation() else self.defaultPathRio)
            if path is None
            else path
        )

        self.randomIdentifier = "".join(
            f"{random.randint(0, 0xFFFF):04x}" for _ in range(4)
        )

        if path is None:
            self.folder = os.path.abspath(
                os.path.dirname(filename) if filename is not None else actualPath
            )
        else:
            # need to combine if both are specified
            self.folder = os.path.abspath(
                os.path.join(actualPath, os.path.dirname(filename))
                if filename is not None
                else actualPath
            )

        self.filename = (
            os.path.basename(filename)
            if filename is not None
            else f"pykit_{self.randomIdentifier}.wpilog"
        )
        self.autoRename = filename is None

    def start(self) -> None:
        """
        Initializes the writer by creating the log file and preparing to write data.
        """
        # Create folder if necessary
        if not os.path.exists(self.folder):
            try:
                os.makedirs(self.folder)
            except PermissionError as e:
                print(f"[WPILogWriter] Failed to create log folder! ({e})")
                return

        # Initialize the WPILOG file
        fullPath = os.path.join(self.folder, self.filename)
        print(f"[WPILogWriter] Creating WPILOG file at {fullPath}")
        if os.path.exists(fullPath):
            print("[WPILogWriter] File exists, overwriting")
            os.remove(fullPath)
        try:
            self.log = DataLogWriter(fullPath, wpilogconstants.extraHeader)
        except RuntimeError as e:
            # RobotPy's DataLogWriter raises RuntimeError where Java's raises IOException
            print(f"[WPILogWriter] Failed to open WPILOG file! ({e})")
            return

        self.isOpen = True
        self.timestampId = self.log.start(
            self.timestampKey,
            LogValue.LoggableType.Integer.getWPILOGType(),
            wpilogconstants.entryMetadataUnits.replace("$UNITSTR", "nanoseconds"),
            0,
        )
        self.lastTable = LogTable(0)

        self.entryIds: dict[str, int] = {}
        self.entryTypes: dict[str, LogValue.LoggableType] = {}
        self.entryUnits: dict[str, str] = {}
        self.logDate = None
        self.logMatchText = ""

    def end(self) -> None:
        """
        Closes the log file and performs cleanup.
        In simulation, it can also trigger AdvantageScope to open the log.
        """
        print("[WPILogWriter] Shutting down")
        self.log.flush()
        self.log.stop()

        if RobotBase.is_simulation() and Logger.isReplay():
            # open ascope
            fullpath = os.path.join(gettempdir(), ASCOPE_FILENAME)
            if not os.path.exists(gettempdir()):
                return
            fullLogPath = os.path.abspath(os.path.join(self.folder, self.filename))
            print(f"Sending {fullLogPath} to AScope")
            with open(fullpath, "w", encoding="utf-8") as f:
                f.write(fullLogPath)

        # DataLogManager.stop()

    def _rename(self, table: LogTable) -> None:
        """Renames the log as AdvantageKit's writer does: by the date once the Driver Station has
        been attached with a valid clock for 5 s, or at once in simulation, and while the field
        management system is attached, by the event and the match."""
        if self.logDate is None:
            if (
                table.get("DriverStation/DSAttached", False)
                and table.get("SystemStats/EpochTimeValid", False)
            ) or RobotBase.is_simulation():
                if self.dsAttachedTime is None:
                    self.dsAttachedTime = RobotController.get_monotonic_time()
                elif (
                    RobotController.get_monotonic_time() - self.dsAttachedTime
                    > TIMESTAMP_UPDATE_DELAY_NS
                    or RobotBase.is_simulation()
                ):
                    self.logDate = datetime.datetime.now()
            else:
                self.dsAttachedTime = None

        matchLetter = {1: "p", 2: "q", 3: "e"}.get(
            table.get("DriverStation/MatchType", 0)
        )
        if matchLetter is not None:
            self.logMatchText = matchLetter + str(
                table.get("DriverStation/MatchNumber", 0)
            )

        filename = "pykit_" + (
            self.randomIdentifier
            if self.logDate is None
            else self.logDate.strftime("%y-%m-%d_%H-%M-%S")
        )
        if table.get("DriverStation/FMSAttached", False):
            eventName = table.get("DriverStation/EventName", "").lower()
            if eventName != "":
                filename += f"_{eventName}"
            if self.logMatchText != "":
                filename += f"_{self.logMatchText}"
        filename += ".wpilog"
        if self.filename != filename:
            print(f"[WPILogWriter] Renaming log to {filename}")
            os.rename(
                os.path.join(self.folder, self.filename),
                os.path.join(self.folder, filename),
            )
            self.filename = filename

    def putTable(self, table: LogTable) -> None:
        """
        Writes a `LogTable` to the `.wpilog` file.

        This method handles automatic file renaming, writing timestamp and data entries,
        and ensures that data is only written when it changes.

        :param table: The `LogTable` to write.
        """
        if not self.isOpen:
            return
        if self.autoRename:
            self._rename(table)

        timestampNs = table.getTimestamp()

        # Write timestamp entry
        self.log.append_integer(self.timestampId, table.getTimestamp(), timestampNs)

        # Get current and previous data for change detection
        newMap = table.getAll()
        oldMap = self.lastTable.getAll()

        # Write changed entries to log
        for key, newValue in newMap.items():
            fieldType = newValue.log_type
            fieldUnit = newValue.unit
            appendData = False

            # Register new field or detect changes
            if key not in self.entryIds:
                # New field - create entry in log
                entryId = self.log.start(
                    key,
                    newValue.getWPILOGType(),
                    (
                        wpilogconstants.entryMetadata
                        if fieldUnit is None
                        else wpilogconstants.entryMetadataUnits.replace(
                            "$UNITSTR", fieldUnit
                        )
                    ),
                    timestampNs,
                )
                self.entryIds[key] = entryId
                self.entryTypes[key] = newValue.log_type
                if fieldUnit is not None:
                    self.entryUnits[key] = fieldUnit

                appendData = True
            elif newValue != oldMap.get(key):
                # Existing field changed - log new value
                appendData = True

            # Detect and warn about type changes. pragma: no cover: two values of different
            # types are not equal, so the test above takes them, and LogTable refuses a key's
            # second type
            elif newValue.log_type != self.entryTypes[key]:  # pragma: no cover
                print(
                    f"[WPILOGWriter] Type of {key} changed from "
                    f"{self.entryTypes[key]} to {newValue.log_type}, skipping log"
                )
                continue

            if appendData:
                entryId = self.entryIds[key]
                # check if unit changed
                if fieldUnit is not None and self.entryUnits.get(key) != fieldUnit:
                    self.log.set_metadata(
                        entryId,
                        wpilogconstants.entryMetadataUnits.replace(
                            "$UNITSTR", fieldUnit
                        ),
                        timestampNs,
                    )
                    self.entryUnits[key] = fieldUnit
                match fieldType:
                    case LogValue.LoggableType.Raw:
                        self.log.append_raw(entryId, newValue.value, timestampNs)
                    case LogValue.LoggableType.Boolean:
                        self.log.append_boolean(entryId, newValue.value, timestampNs)
                    case LogValue.LoggableType.Integer:
                        self.log.append_integer(entryId, newValue.value, timestampNs)
                    case LogValue.LoggableType.Float:
                        self.log.append_float(entryId, newValue.value, timestampNs)
                    case LogValue.LoggableType.Double:
                        self.log.append_double(entryId, newValue.value, timestampNs)
                    case LogValue.LoggableType.String:
                        self.log.append_string(entryId, newValue.value, timestampNs)
                    case LogValue.LoggableType.BooleanArray:
                        self.log.append_boolean_array(
                            entryId, newValue.value, timestampNs
                        )
                    case LogValue.LoggableType.IntegerArray:
                        self.log.append_integer_array(
                            entryId, newValue.value, timestampNs
                        )
                    case LogValue.LoggableType.FloatArray:
                        self.log.append_float_array(
                            entryId, newValue.value, timestampNs
                        )
                    case LogValue.LoggableType.DoubleArray:
                        self.log.append_double_array(
                            entryId, newValue.value, timestampNs
                        )
                    # pragma: no branch: the cases above are each loggable type
                    case LogValue.LoggableType.StringArray:  # pragma: no branch
                        self.log.append_string_array(
                            entryId, newValue.value, timestampNs
                        )

        self.log.flush()
        self.lastTable = table
