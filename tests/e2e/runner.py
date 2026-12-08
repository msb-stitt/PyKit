"""Runs a scenario's robot in this process, on WPILib's simulated time, logging to a file.

java/src/test/java/pykit/e2e/ScenarioMain.java runs the same scenario by AdvantageKit. Each step
of time waits for the robot's cycle to end, which the robot's loop marks by setting its notifier's
alarm; the HAL's simulation offers that alarm to C alone, so it is read here through ctypes.
"""

import ctypes
import gc
import importlib
import math
import sys
import threading
import time
from pathlib import Path
from typing import Any, Callable

import hal
import hal.simulation
import native.wpihal
import ntcore
import wpilib
import wpilib.simulation
from hal import RobotMode
from wpilib import POVDirection, RobotController
from wpilib.simulation import DriverStationSim

from robots import drive, inputs, network, replay as replayRobot, values

from pykit.alertlogger import AlertLogger
from pykit.autolog import AutoLogOutputManager
from pykit.inputs.loggablepowerdistribution import LoggedPowerDistribution
from pykit.inputs.loggablesystemstats import LoggedSystemStats
from pykit.loggedrobot import LoggedRobot
from pykit.logger import Logger
from pykit.logtable import LogTable

PERIOD = 0.02
# Each robot by its scenario's name for it, its module loaded afresh by each scenario
ROBOTS: dict[str, Callable[[str, str | None], LoggedRobot]] = {}
# The dashboard's publishers, kept while the scenario runs
_dashboard: dict[str, ntcore.Publisher] = {}
NO_ALARM = 2**63 - 1
MAX_NOTIFIERS = 16


class _NotifierInfo(ctypes.Structure):
    """HALSIM_NotifierInfo, from the HAL's NotifierData.h."""

    _fields_ = [
        ("handle", ctypes.c_int32),
        ("name", ctypes.c_char * 64),
        ("alarmTime", ctypes.c_int64),
        ("intervalTime", ctypes.c_int64),
        ("overrunCount", ctypes.c_int32),
    ]


def _halLibrary() -> ctypes.CDLL:
    name = {"darwin": "libwpiHal.dylib", "win32": "wpiHal.dll"}.get(
        sys.platform, "libwpiHal.so"
    )
    return ctypes.CDLL(str(Path(native.wpihal.__path__[0]) / "lib" / name))


_getNotifierInfo = _halLibrary().HALSIM_GetNotifierInfo
_getNotifierInfo.restype = ctypes.c_int32
_getNotifierInfo.argtypes = [ctypes.POINTER(_NotifierInfo), ctypes.c_int32]


def run(scenario: dict[str, Any], log: str) -> dict[str, Any] | None:
    """Runs scenario's robot through its steps, logging to log. Returns the NetworkTables topics
    under the scenario's nt prefixes, if it names any, as ntTrace gives them."""
    ntcore.NetworkTableInstance.get_default().start_local()
    poller = None
    if "nt" in scenario:
        poller = ntcore.NetworkTableListenerPoller(
            ntcore.NetworkTableInstance.get_default()
        )
        poller.add_listener(
            scenario["nt"],
            ntcore.EventFlags.PUBLISH | ntcore.EventFlags.VALUE_ALL,
        )
    wpilib.simulation.pause_timing()
    wpilib.simulation.restart_timing()
    wpilib.simulation.set_program_started(False)
    DriverStationSim.set_robot_mode(RobotMode.TELEOPERATED)
    DriverStationSim.set_enabled(False)
    DriverStationSim.notify_new_data()

    _loadRobots()
    for step in scenario.get("before", []):
        STEPS[step["op"]](step)
    for key, value in scenario.get("metadata", {}).items():
        Logger.recordMetadata(key, value)
    robot = ROBOTS[scenario["robot"]](log, None)
    thread = threading.Thread(target=_compete, args=(robot,), daemon=True)
    thread.start()
    deadline = time.monotonic() + 10
    while not wpilib.simulation.get_program_started():
        assert (
            thread.is_alive() and time.monotonic() < deadline
        ), "the robot did not start"
        time.sleep(0.001)

    trace = None
    try:
        for step in scenario["steps"]:
            STEPS[step["op"]](step)
        if poller is not None:
            _awaitCycleEnd()
            trace = ntTrace(poller, tuple(scenario.get("typesOnly", ())))
    finally:
        robot.end_competition()
        thread.join(10)
        _reset()
    assert not thread.is_alive(), "the robot did not end"
    return trace


def ntTrace(
    poller: ntcore.NetworkTableListenerPoller, typesOnly: tuple[str, ...]
) -> dict[str, Any]:
    """Each topic the poller heard of, by name, with its type, its properties and each value it
    took, in order; with no values for those whose names start with one of typesOnly.
    java/src/test/java/pykit/e2e/ScenarioMain.java's ntTrace is the same."""
    inst = ntcore.NetworkTableInstance.get_default()
    topics: dict[str, dict[str, Any]] = {}
    for event in poller.read_queue():
        if isinstance(event.data, ntcore.TopicInfo):
            topic = topics.setdefault(event.data.name, {"values": []})
            topic["type"] = event.data.type_str
        else:
            name = event.data.topic.get_name()
            topic = topics.setdefault(name, {"values": []})
            topic["values"].append(_ntValue(event.data.value.value()))
    for name, topic in topics.items():
        topic["properties"] = inst.get_topic(name).get_properties()
        if name.startswith(typesOnly):
            topic["values"] = []
    return dict(sorted(topics.items()))


def _ntValue(value: Any) -> Any:
    """A NetworkTables value as JSON holds it: a number not finite as its name, bytes as hex."""
    if isinstance(value, bytes):
        return value.hex()
    if isinstance(value, list):
        return [_ntValue(v) for v in value]
    if isinstance(value, float) and not math.isfinite(value):
        return {"nan": "NaN", "inf": "Infinity", "-inf": "-Infinity"}[str(value)]
    return value


def replay(scenario: dict[str, Any], log: str, replayOf: str) -> None:
    """Replays replayOf's log by scenario's robot, logging to log. Replaying, the robot runs
    through the log as fast as it can and ends at its end."""
    wpilib.simulation.pause_timing()
    wpilib.simulation.restart_timing()
    for key, value in scenario.get("metadata", {}).items():
        Logger.recordMetadata(key, value)
    robot = ROBOTS[scenario["robot"]](log, replayOf)
    thread = threading.Thread(target=_compete, args=(robot,), daemon=True)
    thread.start()
    # A bound for a replay that never ends, past one under mutmut on GitHub's runners, which took
    # more than 10 s
    thread.join(60)
    ended = not thread.is_alive()
    if not ended:
        robot.end_competition()
        thread.join(10)
    _reset()
    assert ended, "the replay did not reach its log's end"


# The exception each robot's loop raised, which a step fails on
_robotErrors: list[BaseException] = []


def _run(step: dict[str, Any]) -> None:
    """Runs the robot for a number of seconds, enabled or not, one loop period at a time."""
    DriverStationSim.set_ds_attached(True)
    DriverStationSim.set_enabled(step["enabled"])
    for _ in range(round(step["seconds"] / PERIOD)):
        _awaitCycleEnd()
        DriverStationSim.notify_new_data()
        wpilib.simulation.step_timing(PERIOD)


def _output(step: dict[str, Any]) -> None:
    """Gives the values robot an output to record on its next cycle."""
    _awaitCycleEnd()
    values.PENDING.put(step)


def _dashboard_step(step: dict[str, Any]) -> None:
    """Publishes a value to a topic, as a dashboard would."""
    inst = ntcore.NetworkTableInstance.get_default()
    topic = step["topic"]
    if topic not in _dashboard:
        _dashboard[topic] = {
            "double": inst.get_double_topic,
            "boolean": inst.get_boolean_topic,
            "string": inst.get_string_topic,
        }[step["type"]](topic).publish()
    _dashboard[topic].set(step["value"])


def _netset(step: dict[str, Any]) -> None:
    """Gives the network robot a value to set on one of its own inputs on its next cycle."""
    _awaitCycleEnd()
    network.PENDING.put(step)


def _input(step: dict[str, Any]) -> None:
    """Gives the inputs robot an input or an alert to take on its next cycle."""
    _awaitCycleEnd()
    inputs.PENDING.put(step)


def _match(step: dict[str, Any]) -> None:
    """Sets the match's data, as a field management system would."""
    DriverStationSim.set_event_name(step["eventName"])
    DriverStationSim.set_game_data(step["gameData"])
    DriverStationSim.set_match_number(step["matchNumber"])
    DriverStationSim.set_replay_number(step["replayNumber"])
    DriverStationSim.set_match_type(getattr(wpilib.MatchType, step["matchType"]))
    DriverStationSim.set_match_time(step["matchTime"])
    DriverStationSim.set_alliance_station_id(
        getattr(hal.AllianceStationID, step["allianceStation"])
    )
    DriverStationSim.set_e_stop(step["eStop"])
    DriverStationSim.set_fms_attached(step["fmsAttached"])
    DriverStationSim.set_opmode(step.get("opModeId", 0))


def _touchpad(step: dict[str, Any]) -> None:
    """Sets joystick 0's name, type, outputs and touchpads: their count, each one's fingers, and
    each finger."""
    DriverStationSim.set_joystick_name(0, step["name"])
    DriverStationSim.set_joystick_gamepad_type(0, step["type"])
    DriverStationSim.set_joystick_is_gamepad(0, step["isGamepad"])
    DriverStationSim.set_joystick_supported_outputs(0, step.get("supportedOutputs", 0))
    # RobotPy's binding passes one finger count, from which the HAL reads one for each touchpad
    counts = (ctypes.c_uint8 * step["count"])(*[step["fingers"]] * step["count"])
    _halLibrary().HALSIM_SetJoystickTouchpadCounts(
        ctypes.c_int32(0), ctypes.c_uint8(step["count"]), counts
    )
    for t, f, down, x, y in step["touches"]:
        hal.simulation.set_joystick_touchpad_finger(0, t, f, down, x, y)


def _powerDistribution(step: dict[str, Any]) -> None:
    """Sets power distribution module 1's voltage, temperature and channel currents."""
    sim = wpilib.simulation.PowerDistributionSim(1)
    sim.set_voltage(step["voltage"])
    sim.set_temperature(step["temperature"])
    for channel, current in enumerate(step["currents"]):
        sim.set_current(channel, current)


def _loadRobots() -> None:
    """Loads the robots' modules afresh, so the PyKit decorators they apply run in the scenario's
    test: mutmut maps a function to the tests that call it, and switches its mutant on only after
    a test session's first imports, which would otherwise have applied them."""
    for module in (drive, inputs, network, replayRobot, values):
        importlib.reload(module)
    ROBOTS.update(
        drive=drive.DriveRobot,
        replay=replayRobot.ReplayRobot,
        values=values.ValuesRobot,
        inputs=inputs.InputsRobot,
        network=network.NetworkRobot,
    )


def _compete(robot: Any) -> None:
    """Runs robot's loop, and if it raises, keeps the exception for the steps to fail on and ends
    the loop, whose notifier step_timing would otherwise wait on for ever."""
    try:
        robot.start_competition()
    except BaseException as error:
        _robotErrors.append(error)
        robot.end_competition()
        raise


def _awaitCycleEnd() -> None:
    """Waits until the robot's loop has set its notifier's alarm for a time after now, which it
    does when a cycle ends. The loop watchdog has a notifier of its own, so the HAL's next timeout
    does not tell."""
    deadline = time.monotonic() + 10
    while True:
        if _robotErrors:
            raise AssertionError("the robot's loop raised") from _robotErrors[0]
        alarm = _robotAlarm()
        if alarm != NO_ALARM and alarm > RobotController.get_monotonic_time():
            return
        assert time.monotonic() < deadline, "the robot's cycle did not end"
        time.sleep(0)


def _robotAlarm() -> int:
    """The alarm time of the notifier named LoggedRobot, NO_ALARM while none is set."""
    infos = (_NotifierInfo * MAX_NOTIFIERS)()
    count = _getNotifierInfo(infos, MAX_NOTIFIERS)
    for info in infos[: min(count, MAX_NOTIFIERS)]:
        if info.name == b"LoggedRobot":
            return info.alarmTime
    raise AssertionError("the robot has no notifier named LoggedRobot")


def _joystick(step: dict[str, Any]) -> None:
    """Sets joystick 0's axes, buttons and POV, and what it has of each."""
    DriverStationSim.set_joystick_axes_available(0, step["axesAvailable"])
    DriverStationSim.set_joystick_buttons_available(
        0, step["buttonsAvailable"] & (1 << 64) - 1
    )
    DriverStationSim.set_joystick_povs_available(0, step["povsAvailable"])
    for axis, value in step["axes"].items():
        DriverStationSim.set_joystick_axis(0, int(axis), value)
    for button, value in step["buttons"].items():
        DriverStationSim.set_joystick_button(0, int(button), value)
    for pov, value in step["povs"].items():
        DriverStationSim.set_joystick_pov(0, int(pov), getattr(POVDirection, value))


def _reset() -> None:
    """Resets PyKit's Logger and WPILib's simulation, as a new robot program would start them;
    AdvantageKit's runner has a JVM for each scenario instead."""
    _robotErrors.clear()
    Logger.replaySource = None
    Logger.running = False
    Logger.cycleCount = 0
    Logger.entry = LogTable(0)
    Logger.outputTable = LogTable(0)
    Logger.metadata = {}
    Logger.dataRecievers = []
    Logger.dashboardInputs = []
    AlertLogger.knownGroups = set()
    LoggedSystemStats.imus = {}
    LoggedSystemStats.lastNTRemoteIds = set()
    AutoLogOutputManager.root_cache = []
    LoggedPowerDistribution.instance = None
    _dashboard.clear()
    gc.collect()
    wpilib.DriverStationBackend.reset_cached_hid_data()
    nt = ntcore.NetworkTableInstance.get_default()
    # Stopped, not reset: after ntcore's _reset, a robot's construction left a NetworkTables
    # listener made before it hearing nothing, which a fresh process does not
    nt.stop_local()
    wpilib.simulation._simulation._reset_wpilib_simulation_data()
    hal.simulation.cancel_all_sim_periodic_callbacks()
    hal.simulation.reset_global_handles()
    hal.simulation.reset_all_sim_data()
    wpilib.simulation.AlertSim.reset_data()


STEPS: dict[str, Callable[[dict[str, Any]], None]] = {
    "run": _run,
    "joystick": _joystick,
    "output": _output,
    "input": _input,
    "alert": _input,
    "match": _match,
    "touchpad": _touchpad,
    "pd": _powerDistribution,
    "dashboard": _dashboard_step,
    "netset": _netset,
}
