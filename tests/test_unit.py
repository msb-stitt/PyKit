"""Unit tests for what only PyKit has and what no scenario in e2e/ reaches."""

# One file of tests beside the helpers and fixtures they share, past pylint's 1000 lines
# pylint: disable=too-many-lines

import ctypes
import os
import random
import socket
import re
import sys
import threading
import time
from dataclasses import dataclass, field
from functools import cached_property
from pathlib import Path
from typing import Any, Callable, Iterator

import hal
import native.wpihal
import pytest
import wpilib
import wpiutil.sync
from wpiutil import wpistruct
from ntcore import NetworkTableInstance
from wpilib.simulation import DriverStationSim
from wpilog import DataLogReader, DataLogWriter
from wpimath import Pose2d, Rotation2d

from pykit.autolog import (
    AutoLogOutputManager,
    autolog,
    autolog_output,
    autologgable_output,
)
from pykit.alertlogger import AlertLogger
from pykit.inputs import loggableds, loggablepowerdistribution, loggablesystemstats
from pykit.inputs.loggableds import LoggedDriverStation
from pykit.inputs.loggablepowerdistribution import LoggedPowerDistribution
from pykit.inputs.loggablesystemstats import LoggedSystemStats
from pykit import logger as loggerModule
from pykit.loggedrobot import LoggedRobot
from pykit.logger import Logger, _ConsoleRecorder
from pykit.logreplaysource import LogReplaySource
from pykit.logtable import LogTable
from pykit.logvalue import LogValue
from pykit.networktables.loggednetworkchooser import LoggedNetworkChooser
from pykit.networktables.loggednetworknumber import LoggedNetworkNumber
from pykit.wpilog import wpilogreader, wpilogwriter
from pykit.wpilog.wpilogreader import WPILOGReader
from pykit.wpilog.wpilogwriter import WPILOGWriter

Type = LogValue.LoggableType


class _Replay(LogReplaySource):
    """A replay source of cycles cycles, each one nanosecond after the last."""

    def __init__(self, cycles: int) -> None:
        self.cycles = cycles
        self.read = 0
        self.ended = False

    def start(self) -> None:
        pass

    def end(self) -> None:
        self.ended = True

    def updateTable(self, _table: LogTable) -> bool:
        self.read += 1
        _table.setTimestamp(self.read)
        return self.read <= self.cycles


@pytest.fixture(name="logger")
def fixture_logger(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """A Logger as a new robot program has it, not capturing the console, put back after."""
    for name, value in (
        ("replaySource", None),
        ("running", False),
        ("cycleCount", 0),
        ("entry", LogTable(0)),
        ("outputTable", LogTable(0)),
        ("metadata", {}),
        ("dataRecievers", []),
        ("dashboardInputs", []),
        ("checkConsole", False),
    ):
        monkeypatch.setattr(Logger, name, value)
    yield
    Logger.end()
    hal.simulation.reset_all_sim_data()
    wpilib.DriverStationBackend.reset_cached_hid_data()


@pytest.fixture(name="nt")
def fixture_nt() -> Iterator[NetworkTableInstance]:
    """The default NetworkTables instance, started locally and stopped after."""
    inst = NetworkTableInstance.get_default()
    inst.start_local()
    yield inst
    inst.stop_local()


def _waitFor(condition: Callable[[], bool]) -> None:
    """Waits up to 5 s for condition to hold."""
    end = time.monotonic() + 5.0
    while not condition():
        assert time.monotonic() < end, "timed out"
        time.sleep(0.01)


GETTERS = [
    ("getRaw", Type.Raw, b"\x01"),
    ("getBoolean", Type.Boolean, True),
    ("getInteger", Type.Integer, 3),
    ("getFloat", Type.Float, 0.5),
    ("getDouble", Type.Double, 1.5),
    ("getString", Type.String, "a"),
    ("getBooleanArray", Type.BooleanArray, [True]),
    ("getIntegerArray", Type.IntegerArray, [1]),
    ("getFloatArray", Type.FloatArray, [0.5]),
    ("getDoubleArray", Type.DoubleArray, [1.5]),
    ("getStringArray", Type.StringArray, ["a"]),
]


@pytest.mark.parametrize("getter, logType, value", GETTERS)
def test_table_getters(getter: str, logType: LogValue.LoggableType, value: Any) -> None:
    """Each typed getter gives its type's value, and its default for a missing key or a key of
    another type."""
    table = LogTable(0)
    table.putValue("Key", LogValue.withType(logType, value))
    other = Type.String if logType != Type.String else Type.Integer
    table.putValue(
        "Other", LogValue.withType(other, "b" if other == Type.String else 4)
    )
    default = object()
    get = getattr(table, getter)
    assert get("Key", default) == value
    assert get("Missing", default) is default
    assert get("Other", default) is default


def test_table_empty_list_and_subtable() -> None:
    """An empty list is not logged where its key has no type, and a subtable gives its own
    entries alone."""
    table = LogTable(0)
    table.put("Empty", [])
    table.getSubTable("Sub").put("X", 1)
    table.put("Y", 2)
    assert "/Empty" not in table.getAll()
    assert list(table.getSubTable("Sub").getAll(True)) == ["/Sub/X"]
    assert sorted(table.getAll()) == ["/Sub/X", "/Y"]


def test_table_clone_subtable_and_schemas(capsys: pytest.CaptureFixture[str]) -> None:
    """A subtable and a clone keep their table's timestamp, a clone its prefix; a struct put in
    a new table brings its own schema and its nested structs'; and a value of a key's second type
    is refused, saying so."""
    table = LogTable(5)
    sub = table.getSubTable("Sub")
    clone = LogTable.clone(sub)
    assert (sub.getTimestamp(), clone.getTimestamp(), clone.prefix) == (5, 5, "/Sub/")
    fresh = LogTable(0)
    fresh.put("Pose", Pose2d())
    assert sorted(fresh.getAll()) == [
        "/.schema/struct:Pose2d",
        "/.schema/struct:Rotation2d",
        "/.schema/struct:Translation2d",
        "/Pose",
    ]
    fresh.put("Pose", 1)
    fresh.put("Pose", Rotation2d())
    assert capsys.readouterr().out == (
        "Failed to write Pose:\n"
        "Attempted LoggableType.Integer but type is LoggableType.Raw\n"
        "Failed to insert 1\n"
        "Failed to write Pose:\n"
        "Attempted struct:Rotation2d but type is struct:Pose2d\n"
        f"Failed to insert {wpistruct.pack(Rotation2d())!r}\n"
    )


def test_value_types() -> None:
    """A value of no loggable type is refused; json reads as a string, as AdvantageKit reads it."""
    with pytest.raises(TypeError) as error:
        LogValue([1, "a"])
    assert str(error.value) == "Unsupported list type for LogValue"
    with pytest.raises(TypeError) as error:
        LogValue({})
    assert str(error.value) == "Unsupported type for LogValue: <class 'dict'>"
    assert (LogValue([]).log_type, LogValue(1).custom_type) == (Type.IntegerArray, "")
    assert Type.fromNT4Type("double[]") == Type.DoubleArray
    assert Type.fromNT4Type("json") == Type.String
    assert Type.fromNT4Type("other") == Type.Raw
    assert Type.fromWPILOGType("json") == Type.String


class _Stream:
    """A stream whose flush fails, and whose write fails if asked."""

    def __init__(self, failWrite: bool = False) -> None:
        self.written: list[str] = []
        self.failWrite = failWrite

    def write(self, s: str) -> None:
        if self.failWrite:
            raise ValueError("closed")
        self.written.append(s)

    def flush(self) -> None:
        raise OSError("flush")


def test_console_recorder(monkeypatch: pytest.MonkeyPatch) -> None:
    """The console is recorded line by line, the rest on a flush, past a stream that fails."""
    lines: list[tuple[str, Any]] = []
    monkeypatch.setattr(
        Logger, "recordOutput", lambda key, value, unit=None: lines.append((key, value))
    )
    stream = _Stream()
    recorder = _ConsoleRecorder(stream)
    recorder.write("one\ntw")
    recorder.flush()
    recorder.flush()
    recorder.write("o\nand\nmore")
    recorder.flush()
    assert lines == [
        ("Console", "one"),
        ("Console", "tw"),
        ("Console", "o"),
        ("Console", "and"),
        ("Console", "more"),
    ]
    assert stream.written == ["one\ntw", "o\nand\nmore"]


def test_console_recorder_fails_quietly(monkeypatch: pytest.MonkeyPatch) -> None:
    """A Logger that is not ready, and a stream that is closed, do not stop a print."""

    def fail(key: str, value: Any, unit: str | None = None) -> None:
        raise RuntimeError("not ready")

    monkeypatch.setattr(Logger, "recordOutput", fail)
    stream = _Stream()
    _ConsoleRecorder(stream).write("a\n")
    _ConsoleRecorder(_Stream(failWrite=True)).write("b\n")
    assert stream.written == ["a\n"]


@pytest.mark.usefixtures("logger")
def test_logger_not_running() -> None:
    """A Logger not running gives the monotonic time, and its cycle methods do nothing."""
    before = wpilib.RobotController.get_monotonic_time()
    assert Logger.getTimestamp() >= before
    assert Logger.periodicBeforeUser() is False
    Logger.periodicAfterUser(0, 0)
    Logger.end()
    assert Logger.cycleCount == 1
    assert Logger.entry.getAll() == {}


@pytest.mark.usefixtures("logger")
def test_logger_start_twice_and_replay_metadata() -> None:
    """Starting a running Logger does nothing; metadata is recorded in replay under
    ReplayMetadata, and not once the Logger runs."""
    Logger.setReplaySource(_Replay(5))
    Logger.recordMetadata("Key", "value")
    Logger.start()
    Logger.start()
    Logger.recordMetadata("Late", "value")
    assert Logger.cycleCount == 1
    assert Logger.metadata == {"Key": "value"}
    assert Logger.entry.getString("ReplayMetadata/Key", "") == "value"
    assert Logger.entry.getString("RealMetadata/Key", "") == ""


@pytest.mark.usefixtures("logger")
def test_logger_captures_the_console(capsys: pytest.CaptureFixture[str]) -> None:
    """A Logger capturing the console records each line printed to either stream, passes it on,
    and puts both streams back when it ends; started again, it captures them again."""
    Logger.checkConsole = True
    stdout, stderr = sys.stdout, sys.stderr
    for _ in range(2):
        Logger.start()
        Logger.start()
        assert isinstance(sys.stdout, _ConsoleRecorder) and sys.stdout.orig is stdout
        assert isinstance(sys.stderr, _ConsoleRecorder) and sys.stderr.orig is stderr
        print("out")
        assert Logger.outputTable.getString("Console", "") == "out"
        sys.stderr.write("err\n")
        assert Logger.outputTable.getString("Console", "") == "err"
        Logger.end()
        assert sys.stdout is stdout and sys.stderr is stderr
    captured = capsys.readouterr()
    assert captured.out == (
        "Logger started\nLogger in normal logging mode\nout\nLogger ended\n" * 2
    )
    assert captured.err == "err\n" * 2


class _SteppingClock:
    """A monotonic clock 1 ms later at each read, and a time source that is not set."""

    now = 0

    @classmethod
    def get_monotonic_time(cls) -> int:
        cls.now += 1_000_000
        return cls.now

    @staticmethod
    def set_time_source(_source: Callable[[], int]) -> None:
        pass


@pytest.mark.usefixtures("logger")
@pytest.mark.parametrize("replay", [False, True])
def test_cycle_timing(monkeypatch: pytest.MonkeyPatch, replay: bool) -> None:
    """Each part of a cycle is timed in milliseconds under AdvantageKit's names, on a clock read
    by the Logger alone: the timestamp is one read more than replay's update."""
    monkeypatch.setattr(loggerModule, "RobotController", _SteppingClock)
    if replay:
        Logger.setReplaySource(_Replay(5))
    Logger.start()
    Logger.periodicAfterUser(3_000_000, 5_000_000)
    timing = {
        key: Logger.outputTable.getDouble(key, -1.0)
        for key in (
            "Logger/EntryUpdateMS",
            "Logger/DriverStationMS",
            "Logger/DashboardInputsMS",
            "Logger/ConduitSaveMS",
            "Logger/AutoLogMS",
            "Logger/AlertLogMS",
            "LoggedRobot/UserCodeMS",
            "LoggedRobot/LogPeriodicMS",
            "LoggedRobot/FullCycleMS",
        )
    }
    assert timing == {
        "Logger/EntryUpdateMS": 1.0 if replay else 2.0,
        "Logger/DriverStationMS": 1.0,
        "Logger/DashboardInputsMS": 1.0,
        "Logger/ConduitSaveMS": 1.0,
        "Logger/AutoLogMS": 1.0,
        "Logger/AlertLogMS": 1.0,
        "LoggedRobot/UserCodeMS": 3.0,
        "LoggedRobot/LogPeriodicMS": 9.0,
        "LoggedRobot/FullCycleMS": 12.0,
    }


@pytest.mark.usefixtures("logger")
def test_logger_without_console() -> None:
    """A Logger told not to capture the console leaves it as it is."""
    stdout = __import__("sys").stdout
    Logger.start()
    assert __import__("sys").stdout is stdout
    Logger.end()
    assert __import__("sys").stdout is stdout


def _writeLog(path: Path, header: str, build: Callable[[DataLogWriter], None]) -> str:
    log = DataLogWriter(str(path), header)
    build(log)
    log.stop()
    return str(path)


@pytest.mark.usefixtures("logger")
def test_replay_of_invalid_log(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A log written by neither library is refused, and the Logger says the robot did not
    start."""
    path = _writeLog(tmp_path / "other.wpilog", "Other", lambda log: None)
    Logger.setReplaySource(WPILOGReader(path))
    Logger.start()
    out = capsys.readouterr().out
    assert (
        "[WPILogReader] invalid data log!\n"
        "WPILogReader MUST use a WPILog generated with a WPILOGWriter\n"
    ) in out
    assert (
        "End of replay reached\n"
        "[ERROR] This robot did not start properly, is the replay logfile from PyKit?\n"
    ) in out


def test_reader_refuses_microseconds(tmp_path: Path) -> None:
    """A log whose timestamps are not in nanoseconds is refused, as AdvantageKit refuses it."""
    path = _writeLog(
        tmp_path / "us.wpilog",
        "PyKit",
        lambda log: log.start("/Timestamp", "int64", '{"unit":"microseconds"}', 1),
    )
    reader = WPILOGReader(path)
    reader.start()
    with pytest.raises(RuntimeError) as error:
        reader.updateTable(LogTable(0))
    assert str(error.value) == (
        "[PyKit] The replay log uses an incompatible timestamp unit. Logs must be recorded and "
        "replayed on the same version of PyKit."
    )


def test_reader_records(tmp_path: Path) -> None:
    """The reader drops a record before the first timestamp, a replay's outputs and a record of
    no entry; reads past an entry's finish; takes a unit its metadata gives, and drops one it
    no longer gives, from an entry that had none too; and gives False at the log's end.
    """

    def build(log: DataLogWriter) -> None:
        stamp = log.start("/Timestamp", "int64", '{"unit":"nanoseconds"}', 1)
        volts = log.start("/Volts", "double", '{"unit":"volts"}', 1)
        early = log.start("/Early", "double", "", 1)
        replayed = log.start("/ReplayOutputs/Sum", "double", "", 1)
        log.append_double(early, 9.0, 1)
        log.append_integer(stamp, 1000, 1)
        log.append_double(volts, 1.0, 1)
        log.append_double(replayed, 2.0, 1)
        log.set_metadata(volts, "{}", 2)
        log.set_metadata(early, "{}", 2)
        log.append_integer(stamp, 2000, 2)
        log.append_double(volts, 3.0, 2)
        log.finish(replayed, 3)
        log.set_metadata(volts, '{"unit":"amps"}', 3)
        log.append_integer(stamp, 3000, 3)
        log.append_double(volts, 4.0, 3)
        log.append_integer(stamp, 4000, 4)

    path = _writeLog(tmp_path / "records.wpilog", "PyKit", build)
    with open(path, "ab") as file:
        # A record of entry 99, which no start names: each length one byte, at 4 us
        file.write(bytes([0, 99, 1, 4, 1]))
    reader = WPILOGReader(path)
    reader.start()
    table = LogTable(0)
    assert reader.updateTable(table)
    first = table.getAll()["/Volts"]
    assert (table.getTimestamp(), first.value, first.unit) == (1000, 1.0, "volts")
    assert sorted(table.getAll()) == ["/Volts"]
    assert reader.updateTable(table)
    second = table.getAll()["/Volts"]
    assert (table.getTimestamp(), second.value, second.unit) == (2000, 3.0, None)
    assert reader.updateTable(table)
    third = table.getAll()["/Volts"]
    assert (table.getTimestamp(), third.value, third.unit) == (3000, 4.0, "amps")
    assert reader.updateTable(table) is False
    assert table.getTimestamp() == 4000


def test_reader_keeps_types_and_units(tmp_path: Path) -> None:
    """The reader keeps a type as AdvantageKit's does: each raw type but raw, and json, which it
    reads as a string; and a float's unit."""

    def build(log: DataLogWriter) -> None:
        stamp = log.start("/Timestamp", "int64", '{"unit":"nanoseconds"}', 1)
        entries = {
            name: log.start(f"/{name}", typeStr, metadata, 1)
            for name, typeStr, metadata in (
                ("Json", "json", ""),
                ("Pack", "msgpack", ""),
                ("Pose", "struct:Pose2d", ""),
                ("Raw", "raw", ""),
                ("Text", "string", ""),
                ("Angle", "float", '{"unit":"radians"}'),
            )
        }
        log.append_integer(stamp, 1000, 1)
        log.append_string(entries["Json"], "{}", 1)
        log.append_raw(entries["Pack"], b"\x80", 1)
        log.append_raw(entries["Pose"], bytes(24), 1)
        log.append_raw(entries["Raw"], b"\x01", 1)
        log.append_string(entries["Text"], "a", 1)
        log.append_float(entries["Angle"], 0.5, 1)
        log.append_integer(stamp, 2000, 2)

    reader = WPILOGReader(_writeLog(tmp_path / "types.wpilog", "PyKit", build))
    reader.start()
    table = LogTable(0)
    assert reader.updateTable(table)
    assert {
        k: (v.log_type, v.custom_type, v.unit) for k, v in table.getAll().items()
    } == {
        "/Json": (Type.String, "json", None),
        "/Pack": (Type.Raw, "msgpack", None),
        "/Pose": (Type.Raw, "struct:Pose2d", None),
        "/Raw": (Type.Raw, "", None),
        "/Text": (Type.String, "", None),
        "/Angle": (Type.Float, "", "radians"),
    }


@pytest.mark.parametrize(
    ("metadata", "unit"),
    [
        ('{"unit":"volts","source":"PyKit"}', "volts"),
        ('{"unit":"a","unit":"b"}', "a"),
        ('{"unit":"volts', None),
        ('{"source":"PyKit"}', None),
    ],
)
def test_reader_parses_units(metadata: str, unit: str | None) -> None:
    """A unit is the text after the first "unit":" up to the next quote, as AdvantageKit's reader
    finds it, or none."""
    assert wpilogreader._parseUnit(metadata) == unit  # pylint: disable=protected-access


def test_writer_cannot_make_its_folder(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A folder that cannot be made, under a file, leaves the writer closed, and a table put to
    it is dropped."""
    blocker = tmp_path / "file"
    blocker.write_text("")
    writer = WPILOGWriter(path=str(blocker / "logs"))
    writer.start()
    writer.putTable(LogTable(0))
    assert "Failed to create log folder" in capsys.readouterr().out
    assert not writer.isOpen


def test_writer_cannot_open_its_file(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A file that cannot be made, its folder a file, leaves the writer closed."""
    blocker = tmp_path / "file"
    blocker.write_text("")
    writer = WPILOGWriter(str(blocker / "a.wpilog"))
    writer.start()
    assert "Failed to open WPILOG file" in capsys.readouterr().out
    assert not writer.isOpen


@pytest.mark.usefixtures("logger")
def test_writer_overwrites(tmp_path: Path) -> None:
    """A log named for a file that exists takes its place."""
    path = tmp_path / "a.wpilog"
    path.write_bytes(b"old")
    writer = WPILOGWriter(str(path))
    writer.start()
    writer.end()
    assert path.read_bytes()[:6] == b"WPILOG"


@pytest.mark.usefixtures("logger")
def test_writer_with_no_temporary_folder(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A replay's log is not sent to AdvantageScope where there is no temporary folder."""
    missing = tmp_path / "missing"
    monkeypatch.setattr(wpilogwriter, "gettempdir", lambda: str(missing))
    Logger.setReplaySource(_Replay(1))
    writer = WPILOGWriter(str(tmp_path / "a.wpilog"))
    writer.start()
    writer.end()
    assert not missing.exists()


@pytest.mark.parametrize(
    ("filename", "path", "simulated", "folder", "name"),
    [
        (None, None, True, "pyLogs", None),
        (None, None, False, "/U/logs", None),
        ("a/b.wpilog", None, True, "a", "b.wpilog"),
        (None, "p", False, "p", None),
        ("a/b.wpilog", "p", True, "p/a", "b.wpilog"),
    ],
)
def test_writer_folder_and_name(
    monkeypatch: pytest.MonkeyPatch,
    filename: str | None,
    path: str | None,
    simulated: bool,
    folder: str,
    name: str | None,
) -> None:
    """A writer's folder is its path joined to its filename's folder, either given or neither, or
    the simulation's or the robot's folder; its name is its filename's, or one of four random
    16-bit numbers in hex, from 0 to 0xFFFF, which is renamed later."""
    if not simulated:
        monkeypatch.setattr(wpilogwriter, "RobotBase", _Robot)
    for end, digits in ((0, "0000"), (1, "ffff")):
        monkeypatch.setattr(random, "randint", lambda a, b, e=end: (a, b)[e])
        writer = WPILOGWriter(filename, path)
        assert writer.folder == os.path.abspath(folder)
        assert writer.filename == (name or f"pykit_{digits * 4}.wpilog")
        assert writer.autoRename == (filename is None)


@pytest.mark.usefixtures("logger")
@pytest.mark.parametrize("replay", [False, True])
def test_writer_messages_and_advantagescope(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    replay: bool,
) -> None:
    """The writer says where it logs, that it overwrites a file and that it shuts down; in a
    replay in simulation it sends its log's path to AdvantageScope through the temporary
    folder's ascope-log-path.txt, as AdvantageKit's does, and otherwise sends nothing. The
    timestamp entry starts when the log opens, as a start time of 0 asks DataLog for, as
    AdvantageKit's does."""
    temporary = tmp_path / "temporary"
    temporary.mkdir()
    monkeypatch.setattr(wpilogwriter, "gettempdir", lambda: str(temporary))
    monkeypatch.chdir(tmp_path)
    if replay:
        Logger.setReplaySource(_Replay(1))
    (tmp_path / "logs").mkdir()
    (tmp_path / "logs" / "a.wpilog").write_bytes(b"old")
    writer = WPILOGWriter("a.wpilog", "logs")
    writer.start()
    writer.end()
    full = str(tmp_path / "logs" / "a.wpilog")
    sent = temporary / "ascope-log-path.txt"
    assert capsys.readouterr().out == (
        f"[WPILogWriter] Creating WPILOG file at {full}\n"
        "[WPILogWriter] File exists, overwriting\n"
        "[WPILogWriter] Shutting down\n"
        + (f"Sending {full} to AScope\n" if replay else "")
    )
    assert (sent.read_text(encoding="utf-8") if sent.exists() else None) == (
        full if replay else None
    )
    starts = [
        (record.get_start_data().name, record.get_timestamp())
        for record in DataLogReader(full)
        if record.is_start()
    ]
    assert starts[0][0] == "/Timestamp" and starts[0][1] > 1


@pytest.mark.usefixtures("logger")
def test_writer_units_and_entry_starts(tmp_path: Path) -> None:
    """An entry starts at its first table's time, and its unit is written again only when it
    changes."""
    path = tmp_path / "units.wpilog"
    writer = WPILOGWriter(str(path))
    writer.start()
    for timestamp, value, unit in (
        (2_000_000, 1.0, "volts"),
        (3_000_000, 2.0, "amps"),
        (4_000_000, 3.0, "amps"),
    ):
        table = LogTable(timestamp)
        table.put("V", value, unit=unit)
        writer.putTable(table)
    writer.end()
    entry = -1
    start = None
    values: list[int] = []
    metadata: list[str] = []
    for record in DataLogReader(str(path)):
        if record.is_start() and record.get_start_data().name == "/V":
            entry = record.get_start_data().entry
            start = record.get_timestamp()
        elif record.is_set_metadata() and record.get_set_metadata_data().entry == entry:
            metadata.append(record.get_set_metadata_data().metadata)
        elif not record.is_control() and record.get_entry() == entry:
            values.append(record.get_timestamp())
    assert start == values[0]
    assert metadata == ['{"source":"PyKit","unit":"amps"}']


@pytest.mark.usefixtures("logger")
def test_alerts_newest_first(monkeypatch: pytest.MonkeyPatch) -> None:
    """A group's active alerts are logged newest first, and the group named nothing under
    Alerts, as AdvantageKit's are."""
    monkeypatch.setattr(AlertLogger, "knownGroups", set())
    paused = wpilib.simulation.is_timing_paused()
    wpilib.simulation.pause_timing()
    try:
        first = wpiutil.Alert("Order", "first", "a", wpiutil.Alert.Level.MEDIUM)
        first.set(True)
        wpilib.simulation.step_timing(0.1)
        second = wpiutil.Alert("Order", "second", "b", wpiutil.Alert.Level.MEDIUM)
        second.set(True)
        unnamed = wpiutil.Alert("", "unnamed", "c", wpiutil.Alert.Level.LOW)
        unnamed.set(True)
        table = LogTable(0)
        AlertLogger.periodic(table)
        assert table.get("AlertGroups/Order/warnings", []) == ["b", "a"]
        assert table.get("Alerts/infos", []) == ["c"]
        del first, second, unnamed
    finally:
        if not paused:
            wpilib.simulation.resume_timing()


class _Clock:
    """A monotonic clock a test sets."""

    now = 0

    @classmethod
    def get_monotonic_time(cls) -> int:
        return cls.now


class _Robot:
    """A robot that is not simulated."""

    @staticmethod
    def is_simulation() -> bool:
        return False


def test_writer_names_on_a_robot(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """On a robot, the log takes the date once the Driver Station has been attached with a valid
    clock for more than 5 s, as AdvantageKit's does, starting again when it detaches; with the
    field management system attached and no event or match, the name is the date alone.
    """
    monkeypatch.setattr(wpilogwriter, "RobotBase", _Robot)
    monkeypatch.setattr(wpilogwriter, "RobotController", _Clock)
    writer = WPILOGWriter(path=str(tmp_path))
    writer.start()
    table = LogTable(0)
    table.put("SystemStats/EpochTimeValid", True)

    def put(now: int, attached: bool) -> None:
        _Clock.now = now
        table.setTimestamp(now)
        table.put("DriverStation/DSAttached", attached)
        writer.putTable(table)

    put(1_000_000_000, True)
    put(6_000_000_000, True)
    assert writer.logDate is None
    put(6_000_000_001, False)
    assert writer.dsAttachedTime is None
    put(7_000_000_000, True)
    put(12_000_000_001, True)
    assert writer.logDate is not None
    table.put("DriverStation/FMSAttached", True)
    put(12_000_000_002, True)
    writer.end()
    assert re.fullmatch(r"pykit_\d\d-\d\d-\d\d_\d\d-\d\d-\d\d\.wpilog", writer.filename)
    assert [p.name for p in tmp_path.iterdir()] == [writer.filename]


@pytest.mark.parametrize("attached, valid", [(True, None), (None, True)])
def test_writer_takes_no_date_without_both(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, attached: Any, valid: Any
) -> None:
    """On a robot, a log whose table has no Driver Station attached, or no valid clock, takes no
    date, as AdvantageKit's does."""
    monkeypatch.setattr(wpilogwriter, "RobotBase", _Robot)
    monkeypatch.setattr(wpilogwriter, "RobotController", _Clock)
    writer = WPILOGWriter(path=str(tmp_path))
    writer.start()
    table = LogTable(0)
    for key, value in (
        ("DriverStation/DSAttached", attached),
        ("SystemStats/EpochTimeValid", valid),
    ):
        if value is not None:
            table.put(key, value)
    for now in (1_000_000_000, 7_000_000_000):
        _Clock.now = now
        writer.putTable(table)
    writer.end()
    assert writer.logDate is None


@pytest.mark.parametrize(
    "matchType, match", [(None, ""), (0, ""), (1, "_p7"), (2, "_q7"), (3, "_e7")]
)
def test_writer_names_by_the_match(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    matchType: int | None,
    match: str,
) -> None:
    """With the field management system attached, the log is named by the event, in lower case,
    and the match, its type's letter as AdvantageKit's: none for a match of no type."""
    monkeypatch.setattr(wpilogwriter, "RobotBase", _Robot)
    writer = WPILOGWriter(path=str(tmp_path))
    writer.start()
    table = LogTable(0)
    table.put("DriverStation/FMSAttached", True)
    table.put("DriverStation/EventName", "MiWlt")
    if matchType is not None:
        table.put("DriverStation/MatchType", matchType)
        table.put("DriverStation/MatchNumber", 7)
    writer.putTable(table)
    writer.end()
    name = f"pykit_{writer.randomIdentifier}_miwlt{match}.wpilog"
    assert writer.filename == name
    assert f"[WPILogWriter] Renaming log to {name}\n" in capsys.readouterr().out


def test_writer_names_a_match_of_no_number(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A match with no number is match 0, and with neither the field management system nor an
    event, the log keeps its name."""
    monkeypatch.setattr(wpilogwriter, "RobotBase", _Robot)
    writer = WPILOGWriter(path=str(tmp_path))
    writer.start()
    table = LogTable(0)
    table.put("DriverStation/MatchType", 2)
    writer.putTable(table)
    first = writer.filename
    table.put("DriverStation/FMSAttached", True)
    writer.putTable(table)
    writer.end()
    assert first == f"pykit_{writer.randomIdentifier}.wpilog"
    assert writer.filename == f"pykit_{writer.randomIdentifier}_q0.wpilog"


@pytest.mark.usefixtures("logger")
def test_driver_station_detached() -> None:
    """A replayed Driver Station that was not attached is not given to WPILib as new data."""
    event = wpiutil.sync.make_event(True, False)
    hal.provide_new_data_event_handle(event)
    try:
        table = LogTable(0)
        table.put("DSAttached", False)
        LoggedDriverStation.loadFromTable(table)
        assert not wpiutil.sync.wait_for_object(event, 0.1)[0]
        table.put("DSAttached", True)
        LoggedDriverStation.loadFromTable(table)
        assert wpiutil.sync.wait_for_object(event, 0.1)[0]
    finally:
        hal.remove_new_data_event_handle(event)
        wpiutil.sync.destroy_event(event)


def _driverStation() -> dict[str, Any]:
    """What WPILib's simulated Driver Station holds, for joystick 0."""
    sim = hal.simulation
    match = hal.MatchInfo()
    sim.get_match_info(match)
    gameData = hal.GameData()
    sim.get_game_data(gameData)
    descriptor = hal.JoystickDescriptor()
    sim.get_joystick_descriptor(0, descriptor)
    buttons = hal.JoystickButtons()
    sim.get_joystick_buttons(0, buttons)
    touchpads = hal.JoystickTouchpads()
    sim.get_joystick_touchpads(0, touchpads)
    pads = bytes(touchpads.touchpads.cast("B"))
    return {
        "station": int(sim.get_driver_station_alliance_station_id()),
        "event": bytes(match.event_name).split(b"\0")[0],
        "gameData": bytes(gameData.game_data).split(b"\0")[0],
        "match": (match.match_number, match.replay_number, int(match.match_type)),
        "time": sim.get_driver_station_match_time(),
        "enabled": sim.get_driver_station_enabled(),
        "mode": int(sim.get_driver_station_robot_mode()),
        "opMode": sim.get_driver_station_opmode(),
        "eStop": sim.get_driver_station_e_stop(),
        "fms": sim.get_driver_station_fms_attached(),
        "ds": sim.get_driver_station_ds_attached(),
        "joystick": (
            bytes(descriptor.name).split(b"\0")[0],
            descriptor.gamepad_type,
            descriptor.is_gamepad,
            descriptor.supported_outputs,
        ),
        "buttons": (buttons.available, buttons.buttons),
        "available": sim.get_joystick_availables(0),
        "touchpads": [
            loggableds._TOUCHPAD.unpack_from(  # pylint: disable=protected-access
                pads, t * loggableds._TOUCHPAD.size  # pylint: disable=protected-access
            )
            for t in range(touchpads.count)
        ],
    }


def test_driver_station_replay_defaults(logger: None) -> None:
    """A replayed log missing each Driver Station key gives WPILib AdvantageKit's defaults; one
    with a touchpad and no finger count gives it no fingers, and one with a finger count and no
    fingers gives each finger up at (0, 0)."""
    del logger
    sim = DriverStationSim
    sim.set_alliance_station_id(hal.AllianceStationID.RED_2)
    sim.set_event_name("Event")
    sim.set_game_data("Data")
    sim.set_match_number(5)
    sim.set_replay_number(2)
    sim.set_match_type(wpilib.MatchType.QUALIFICATION)
    sim.set_match_time(30.0)
    sim.set_enabled(True)
    sim.set_robot_mode(hal.RobotMode.TELEOPERATED)
    sim.set_opmode(3)
    sim.set_e_stop(True)
    sim.set_fms_attached(True)
    sim.set_ds_attached(True)
    sim.set_joystick_name(0, "pad")
    sim.set_joystick_gamepad_type(0, 2)
    sim.set_joystick_is_gamepad(0, True)
    sim.set_joystick_supported_outputs(0, 5)
    sim.set_joystick_buttons_available(0, 7)
    hal.simulation.set_joystick_buttons_value(0, 5)
    sim.set_joystick_povs_available(0, 1)
    sim.set_joystick_axes_available(0, 3)
    loggableds._setTouchpadCounts(0, [1])  # pylint: disable=protected-access
    hal.simulation.set_joystick_touchpad_finger(0, 0, 0, True, 0.5, 0.25)
    LoggedDriverStation.loadFromTable(LogTable(0))
    assert _driverStation() == {
        "station": int(hal.AllianceStationID.UNKNOWN),
        "event": b"",
        "gameData": b"",
        "match": (0, 0, int(wpilib.MatchType.NONE)),
        "time": -1.0,
        "enabled": False,
        "mode": int(hal.RobotMode.UNKNOWN),
        "opMode": 0,
        "eStop": False,
        "fms": False,
        "ds": False,
        "joystick": (b"", 0, False, 0),
        "buttons": (0, 0),
        "available": (0, 0, 0),
        "touchpads": [],
    }

    table = LogTable(0)
    table.put("Joystick0/TouchpadCount", 1)
    LoggedDriverStation.loadFromTable(table)
    assert _driverStation()["touchpads"][0][0] == 0
    hal.simulation.set_joystick_touchpad_finger(0, 0, 0, True, 0.5, 0.25)
    table.put("Joystick0/Touchpad/0/FingerCount", 1)
    LoggedDriverStation.loadFromTable(table)
    assert _driverStation()["touchpads"][0][:4] == (1, False, 0.0, 0.0)


@pytest.mark.parametrize(
    ("logged", "station", "matchType"),
    [
        (2, hal.AllianceStationID.RED_2, 2),
        (4, hal.AllianceStationID.BLUE_1, 3),
        (0, hal.AllianceStationID.UNKNOWN, 0),
        (7, hal.AllianceStationID.UNKNOWN, 4),
    ],
)
def test_driver_station_station_and_match_type(
    logger: None, logged: int, station: hal.AllianceStationID, matchType: int
) -> None:
    """An alliance station is logged as AdvantageKit logs it, 1 to 3 red and 4 to 6 blue, and
    replayed so; a number AdvantageKit does not know, of a station or a match type, replays as
    unknown or none, as there. A replayed Driver Station that was attached is attached.
    """
    del logger
    table = LogTable(0)
    table.put("AllianceStation", logged)
    table.put("MatchType", matchType)
    table.put("DSAttached", True)
    LoggedDriverStation.loadFromTable(table)
    assert int(hal.simulation.get_driver_station_alliance_station_id()) == int(station)
    assert hal.simulation.get_driver_station_ds_attached()
    wpilib.DriverStationBackend.refresh_data()
    saved = LogTable(0)
    LoggedDriverStation.saveToTable(saved)
    assert saved.get("AllianceStation", -1) == (logged if logged <= 6 else 0)
    assert saved.get("MatchType", -1) == (matchType if matchType <= 3 else 0)


@pytest.mark.parametrize(
    ("platform", "name"),
    [
        ("darwin", "libwpiHal.dylib"),
        ("win32", "wpiHal.dll"),
        ("linux", "libwpiHal.so"),
    ],
)
def test_hal_library(monkeypatch: pytest.MonkeyPatch, platform: str, name: str) -> None:
    """The HAL's library is found by its name on each platform, in RobotPy's native.wpihal."""
    monkeypatch.setattr(sys, "platform", platform)
    monkeypatch.setattr(ctypes, "CDLL", lambda path: path)
    assert loggableds._halLibrary() == str(  # pylint: disable=protected-access
        Path(native.wpihal.__path__[0]) / "lib" / name
    )


def test_count_all_bits() -> None:
    """A mask of all 64 bits counts 64, as AdvantageKit counts it."""
    assert loggableds._count(-1) == 64  # pylint: disable=protected-access


def test_system_stats_clients(monkeypatch: pytest.MonkeyPatch) -> None:
    """Each NetworkTables client is logged while connected, and as not connected after."""
    monkeypatch.setattr(LoggedSystemStats, "lastNTRemoteIds", set())
    server = NetworkTableInstance.create()
    monkeypatch.setattr(
        loggablesystemstats,
        "NetworkTableInstance",
        type("_NT", (), {"get_default": lambda: server}),
    )
    # A port of the system's choosing, since mutmut's workers run this test at once
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    server.start_server("", "127.0.0.1", "", port)
    client = NetworkTableInstance.create()
    try:
        client.set_server("127.0.0.1", port)
        client.start_client("unit")
        _waitFor(lambda: len(server.get_connections()) == 1)
        (connection,) = server.get_connections()
        monkeypatch.setattr(
            loggablesystemstats.wpiutil, "get_system_time", lambda: 1_234_567_999
        )
        table = LogTable(0)
        LoggedSystemStats.saveToTable(table)
        values = {k: v.value for k, v in table.getAll().items()}
        assert values["/EpochTime"] == 1234567.0
        prefix = f"/NTClients/{connection.remote_id}/"
        assert values[prefix + "Connected"] is True
        assert values[prefix + "IPAddress"] == "127.0.0.1"
        assert values[prefix + "RemotePort"] == connection.remote_port
        assert values[
            prefix + "ProtocolVersion"
        ] == connection.protocol_version.to_bytes(4)
        # A client still connected at the next save is not logged as disconnected
        table = LogTable(0)
        LoggedSystemStats._saveNTClients(table)  # pylint: disable=protected-access
        assert table.getAll()[f"/{connection.remote_id}/Connected"].value is True
        client.stop_client()
        _waitFor(lambda: len(server.get_connections()) == 0)
        table = LogTable(0)
        LoggedSystemStats._saveNTClients(table)  # pylint: disable=protected-access
        assert {k: v.value for k, v in table.getAll().items()} == {
            f"/{connection.remote_id}/Connected": False
        }
    finally:
        NetworkTableInstance.destroy(client)
        NetworkTableInstance.destroy(server)


@pytest.mark.usefixtures("logger", "nt")
def test_chooser_before_logger_starts() -> None:
    """A chooser made in replay before the Logger starts has no selection until an option is
    added, which selects the default; removing an option it does not have changes nothing.
    """
    Logger.setReplaySource(_Replay(1))
    chooser: LoggedNetworkChooser[int] = LoggedNetworkChooser("UnitReplay")
    assert chooser.selectedValue is None
    chooser.setDefault("A")
    chooser.add("A", 1)
    chooser.remove("Missing")
    assert chooser.selectedValue == "A"
    assert chooser.options == {"A": 1}


@pytest.mark.usefixtures("logger")
def test_chooser_takes_the_dashboards_choice(nt: NetworkTableInstance) -> None:
    """A chooser with no selection takes the dashboard's choice where none waits to be read."""
    chooser: LoggedNetworkChooser[int] = LoggedNetworkChooser("UnitChoice")
    chooser.add("A", 1)
    chooser.add("B", 2)
    tune = nt.get_string_topic("/UnitChoice/selected/tune").publish()
    tune.set("B")
    _waitFor(lambda: chooser.selectedSubscriber.get() == "B")
    chooser.selectedSubscriber.read_queue()
    chooser.selectedValue = None
    chooser.periodic()
    assert chooser.get() == 2


@pytest.mark.usefixtures("nt")
def test_network_value_called() -> None:
    """A network value called gives its value."""
    assert LoggedNetworkNumber("/Unit/Number", 2.5)() == 2.5


@pytest.mark.usefixtures("logger")
def test_robot_off_simulation(capsys: pytest.CaptureFixture[str]) -> None:
    """A robot that is not simulated does not run its simulation init; its replay's end ends the
    Logger and the replay; and ending it twice is as ending it once."""
    calls: list[str] = []

    class Robot(LoggedRobot):
        def simulation_init(self) -> None:
            calls.append("simulation_init")

    robot = Robot()
    robot.useTiming = False
    robot.is_simulation = lambda: False
    replay = _Replay(1)
    Logger.setReplaySource(replay)
    Logger.start()
    robot.start_competition()
    assert not Logger.running
    assert replay.ended
    robot.end_competition()
    robot.end_competition()
    assert not calls
    assert robot.notifier == 0
    assert capsys.readouterr().out == (
        "Logger started\nLogger in replay mode\nRobot startup complete!\n"
        "End of replay reached\nLogger ended\n"
    )


@pytest.mark.usefixtures("logger")
def test_robot_loop_ends_with_its_notifier() -> None:
    """Ending the competition wakes the loop's wait, and the loop ends the Logger."""
    robot = LoggedRobot()
    Logger.start()
    thread = threading.Thread(target=robot.start_competition, daemon=True)
    thread.start()
    _waitFor(lambda: Logger.cycleCount > 1)
    robot.end_competition()
    thread.join(5)
    assert not thread.is_alive()
    assert not Logger.running


@pytest.mark.usefixtures("logger")
def test_robot_loop_ends_the_logger_when_it_raises(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A loop ended by its user code's exception ends the Logger, giving the clock back to WPILib,
    as AdvantageKit's does, and passes the exception on; Ctrl-C ends a loop as such an exception
    does, and a time source left on the Logger crashes the program at its exit. The loop did not
    reach a replay's end, whatever an earlier one did."""

    class Robot(LoggedRobot):
        def robot_periodic(self) -> None:
            raise RuntimeError("user code")

    robot = Robot()
    robot.useTiming = False
    monkeypatch.setattr(LoggedRobot, "replayEnded", True)
    Logger.start()
    with pytest.raises(RuntimeError, match="user code"):
        robot.start_competition()
    assert not Logger.running
    assert not LoggedRobot.replayEnded
    assert Logger.getTimestamp() <= wpilib.RobotController.get_monotonic_time()
    robot.end_competition()


@pytest.mark.usefixtures("logger")
def test_robot_main_ends_well_at_the_replays_end(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A robot program whose replay reached its log's end ends well, as AdvantageKit's exits 0,
    where RobotPy takes a start_competition that returns for a failure; any other end is
    RobotPy's."""
    started: list[type] = []
    monkeypatch.setattr(LoggedRobot, "replayEnded", False)

    def main(robotClass: type) -> bool:
        started.append(robotClass)
        robot = robotClass()
        robot.useTiming = False
        Logger.setReplaySource(_Replay(1))
        Logger.start()
        robot.start_competition()
        # The robot's notifier ends with it, as a robot program's does
        robot.end_competition()
        return False

    monkeypatch.setattr(wpilib.RobotBase, "main", main)
    assert LoggedRobot.main(LoggedRobot) is True
    assert started == [LoggedRobot]
    # A program whose start_competition ended otherwise, as one starting again sets it
    LoggedRobot.replayEnded = False
    monkeypatch.setattr(wpilib.RobotBase, "main", lambda robotClass: False)
    assert LoggedRobot.main(LoggedRobot) is False


def test_robot_period(monkeypatch: pytest.MonkeyPatch) -> None:
    """A robot's period is held in nanoseconds, as AdvantageKit's is."""
    monkeypatch.setattr(LoggedRobot, "default_period", 1.5)
    robot = LoggedRobot()
    assert robot._periodNs == 1_500_000_000  # pylint: disable=protected-access
    robot.end_competition()


def test_autolog_nested_and_unreadable(capsys: pytest.CaptureFixture[str]) -> None:
    """@autolog() logs and reads back a nested input, and says which field types it cannot
    read, leaving those fields as they are."""

    @autolog()
    @dataclass
    class Inner:
        count: int = 1

    @autolog
    @dataclass
    class Holder:
        inner: Inner = field(default_factory=Inner)

    @autolog
    @dataclass
    class Odd:
        blobs: list[bytes] = field(default_factory=list)
        number: complex = 0j

    table = LogTable(0)
    Holder(Inner(5)).toLog(table, "In")  # type: ignore[attr-defined]  # pylint: disable=no-member
    assert table.getAll()["/In/Inner/Count"].value == 5
    read = Holder()
    read.fromLog(table, "In")  # type: ignore[attr-defined]  # pylint: disable=no-member
    assert read.inner.count == 5
    odd = Odd([b"x"], 1j)
    odd.fromLog(table, "Odd")  # type: ignore[attr-defined]  # pylint: disable=no-member
    assert (odd.blobs, odd.number) == ([b"x"], 1j)
    out = capsys.readouterr().out
    assert "Failed to read of type list[bytes]" in out
    assert "Failed to read of type <class 'complex'>" in out


def _inputsClass() -> Any:
    """A class with an input of each type @autolog reads back, decorated when called, after
    mutmut sets its mutant, rather than at import."""

    @autolog
    @dataclass
    class Inputs:
        flag: bool = False
        count: int = 1
        number: float = 1.5
        text: str = "a"
        flags: list[bool] = field(default_factory=lambda: [False])
        counts: list[int] = field(default_factory=lambda: [1])
        numbers: list[float] = field(default_factory=lambda: [1.5])
        texts: list[str] = field(default_factory=lambda: ["a"])
        pose: Pose2d = field(default_factory=lambda: Pose2d(1.0, 2.0, Rotation2d(0.5)))
        poses: list[Pose2d] = field(
            default_factory=lambda: [Pose2d(3.0, 4.0, Rotation2d())]
        )

    return Inputs


def test_autolog_reads_each_type_and_keeps_what_is_missing() -> None:
    """Replayed, an input takes each logged value, an empty list of structs among them, and keeps
    its value for a key the log does not have, as AdvantageKit's generated fromLog does.
    """
    _Inputs = _inputsClass()  # pylint: disable=invalid-name
    kept = _Inputs()
    kept.fromLog(LogTable(0), "In")  # pylint: disable=no-member
    assert kept == _Inputs()
    logged = _Inputs(
        True, 2, -0.5, "b", [True, True], [2, 3], [-0.5], ["b", "c"], Pose2d(), []
    )
    # Each list first logged with an element, as PyKit takes an empty list's type from the key
    table = LogTable(0)
    _Inputs().toLog(table, "In")  # pylint: disable=no-member
    logged.toLog(table, "In")  # pylint: disable=no-member
    read = _Inputs()
    read.fromLog(table, "In")  # pylint: disable=no-member
    assert read == logged


def test_autolog_output_members(monkeypatch: pytest.MonkeyPatch) -> None:
    """autolog_output logs a cached property, a type given to it, a list of structs, an empty
    list, an object holding itself once, and each root after one given twice."""
    monkeypatch.setattr(AutoLogOutputManager, "logged_members", {})

    @autologgable_output
    class Outputs:
        def __init__(self) -> None:
            self.me = self

        @autolog_output(
            "Unit/Count", log_type=Type.Double, custom_type="length", unit="meters"
        )
        def count(self) -> int:
            return 3

        @autolog_output("Unit/Poses")
        def poses(self) -> list[Pose2d]:
            return [Pose2d(1.0, 2.0, Rotation2d())]

        @autolog_output("Unit/None")
        def none(self) -> list[int]:
            return []

        @autolog_output(  # type: ignore[prop-decorator]
            "Unit/Name", log_type=Type.Raw, custom_type="json"
        )
        @cached_property
        def name(self) -> str:
            return "a"

        @autolog_output("Unit/Plain")  # type: ignore[prop-decorator]
        @cached_property
        def plain(self) -> str:
            return "b"

    @autologgable_output
    class Other:
        @autolog_output("Unit/Other")
        def other(self) -> int:
            return 4

    table = LogTable(0)
    outputs = Outputs()
    AutoLogOutputManager.publish_all(table, [outputs, outputs, Other()])
    values = {
        k: (v.log_type, v.value, v.custom_type, v.unit)
        for k, v in table.getAll().items()
        if not k.startswith("/.schema/")
    }
    assert values == {
        "/Unit/Count": (Type.Double, 3, "length", "meters"),
        "/Unit/Poses": (
            Type.Raw,
            wpistruct.pack_array([Pose2d(1.0, 2.0, Rotation2d())]),
            "struct:Pose2d[]",
            None,
        ),
        "/Unit/None": (Type.IntegerArray, [], "", None),
        "/Unit/Other": (Type.Integer, 4, "", None),
        "/Unit/Name": (Type.Raw, "a", "json", None),
        "/Unit/Plain": (Type.String, "b", "", None),
    }


def test_autolog_finds_its_instances_once(monkeypatch: pytest.MonkeyPatch) -> None:
    """The instances of the classes it logs are found on the first publish and kept, as
    AdvantageKit scans its robot once: one made after is not published."""
    monkeypatch.setattr(AutoLogOutputManager, "logged_members", {})
    monkeypatch.setattr(AutoLogOutputManager, "root_cache", [])

    @autologgable_output
    class Part:
        def __init__(self, key: str) -> None:
            self.key = key

        @autolog_output("Unit/Part")
        def part(self) -> str:
            return self.key

    first = Part("first")
    table = LogTable(0)
    AutoLogOutputManager.publish_all(table)
    later = Part("later")
    AutoLogOutputManager.publish_all(table)
    assert table.getString("Unit/Part", "") == "first"
    assert AutoLogOutputManager.root_cache == [first]
    assert later.part() == "later"


def test_autolog_reaches_parts_through_logged_objects(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A part made after the first publish is published through the logged object holding it,
    once though it holds that object too; a part held by an object of no logged class is not.
    """
    monkeypatch.setattr(AutoLogOutputManager, "logged_members", {})
    monkeypatch.setattr(AutoLogOutputManager, "root_cache", [])

    class Holder:
        def __init__(self) -> None:
            self.part: Any = None

    @autologgable_output
    class Robot:
        def __init__(self) -> None:
            self.arm: Any = None
            self.holder = Holder()

        @autolog_output("Unit/Robot")
        def robot(self) -> float:
            return 1.0

    @autologgable_output
    class Arm:
        def __init__(self, robot: Robot, key: str) -> None:
            self.robot = robot
            self.key = key

        @autolog_output("Unit/Arm")
        def arm(self) -> str:
            return self.key

    robot = Robot()
    table = LogTable(0)
    AutoLogOutputManager.publish_all(table)
    robot.holder.part = Arm(robot, "held")
    AutoLogOutputManager.publish_all(table)
    assert table.getString("Unit/Arm", "") == ""
    robot.arm = Arm(robot, "arm")
    AutoLogOutputManager.publish_all(table)
    assert table.getString("Unit/Arm", "") == "arm"


class _Faults:
    """A module's faults, those named set."""

    def __init__(self, *names: str) -> None:
        for channel in range(24):
            setattr(self, f"channel{channel}_breaker_fault", False)
        for name in (
            "brownout",
            "can_warning",
            "hardware_fault",
            "can_bus_off",
            "has_reset",
        ):
            setattr(self, name, False)
        for name in names:
            setattr(self, name, True)


class _Distribution:
    """A power distribution module of 16 channels, its faults set, which the simulation cannot
    set."""

    def get_temperature(self) -> float:
        return 30.0

    def get_voltage(self) -> float:
        return 12.0

    def get_num_channels(self) -> int:
        return 16

    def get_current(self, channel: int) -> float:
        return channel + 0.5

    def get_total_current(self) -> float:
        return 1.0

    def get_total_power(self) -> float:
        return 2.0

    def get_total_energy(self) -> float:
        return 3.0

    def get_faults(self) -> _Faults:
        return _Faults(
            "channel3_breaker_fault", "brownout", "can_warning", "hardware_fault"
        )

    def get_sticky_faults(self) -> _Faults:
        return _Faults(
            "channel5_breaker_fault",
            "brownout",
            "can_warning",
            "can_bus_off",
            "has_reset",
        )


@pytest.mark.parametrize("simulated, count", [(True, 24), (False, 16)])
def test_power_distribution_faults_and_channels(
    monkeypatch: pytest.MonkeyPatch, simulated: bool, count: int
) -> None:
    """A module's faults are logged as bits in conduit's order, each channel's breaker from bit 0,
    then the module's own; its currents fill 24 channels with 0 A past its own; and its channels
    are counted as conduit counts them, 24 in simulation."""

    class Robot:
        @staticmethod
        def is_simulation() -> bool:
            return simulated

    monkeypatch.setattr(loggablepowerdistribution, "RobotBase", Robot)
    logged = LoggedPowerDistribution.__new__(LoggedPowerDistribution)
    logged.distribution = _Distribution()
    table = LogTable(0)
    logged.saveToTable(table)
    assert (
        table.getDoubleArray("ChannelCurrent", [])
        == [c + 0.5 for c in range(16)] + [0.0] * 8
    )
    assert table.getInteger("ChannelCount", -1) == count
    assert table.getInteger("Faults", -1) == 1 << 3 | 1 << 24 | 1 << 25 | 1 << 26
    assert table.getInteger("StickyFaults", -1) == (
        1 << 5 | 1 << 24 | 1 << 25 | 1 << 26 | 1 << 27
    )


@pytest.mark.usefixtures("logger")
def test_power_distribution_instance(monkeypatch: pytest.MonkeyPatch) -> None:
    """Asking again for the same module gives the same logged module, and for another a new one,
    as AdvantageKit's getInstance does; with no bus, the last asked for; PyKit's module 1 if no
    module is named."""
    monkeypatch.setattr(LoggedPowerDistribution, "instance", None)
    rev = wpilib.PowerDistribution.ModuleType.REV
    assert LoggedPowerDistribution.getInstance() is None
    first = LoggedPowerDistribution.getInstance(0)
    assert first is not None
    assert (first.busId, first.moduleId, first.moduleType) == (0, 1, rev)
    assert LoggedPowerDistribution.getInstance(0, 1, rev) is first
    assert LoggedPowerDistribution.getInstance() is first
    second = LoggedPowerDistribution.getInstance(0, 2, rev)
    assert second is not first
    assert LoggedPowerDistribution.getInstance() is second
