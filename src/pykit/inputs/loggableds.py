import ctypes
import struct
import sys
from pathlib import Path

import hal
import hal.simulation
import native.wpihal
from hal import AllianceStationID, RobotMode
from wpilib import Alliance, DriverStationBackend, MatchType, POVDirection
from wpilib.simulation import DriverStationSim

from pykit.logtable import LogTable
from pykit.logvalue import LogValue


class LoggedDriverStation:
    """A utility class for logging and replaying Driver Station data.

    The keys are AdvantageKit 2027's, so AdvantageScope reads them as it reads a Java log.
    """

    @classmethod
    def saveToTable(cls, table: LogTable):
        """
        Saves the current state of the Driver Station to a `LogTable`.

        :param table: The `LogTable` to which the Driver Station data will be saved.
        """
        alliance = DriverStationBackend.get_alliance()
        location = DriverStationBackend.get_location()
        # Encode alliance station as single integer (0=none, 1-3=red, 4-6=blue)
        station = (
            0
            if location is None or alliance is None
            else (location + (3 if alliance == Alliance.BLUE else 0))
        )
        table.put("AllianceStation", station)
        table.put("EventName", DriverStationBackend.get_event_name())
        table.put("GameData", DriverStationBackend.get_game_data() or "")
        table.put("MatchNumber", DriverStationBackend.get_match_number())
        table.put("ReplayNumber", DriverStationBackend.get_replay_number())
        table.put("MatchType", DriverStationBackend.get_match_type().value)
        table.put("MatchTime", DriverStationBackend.get_match_time(), unit="seconds")

        controlWord = DriverStationBackend.get_control_word()
        table.put("Enabled", controlWord.is_enabled())
        table.put("RobotMode", controlWord.get_robot_mode().name)
        table.put("OpModeId", controlWord.get_opmode_id())
        table.put("OpMode", DriverStationBackend.get_opmode())  # Not replayed
        table.put("EmergencyStop", controlWord.is_e_stopped())
        table.put("FMSAttached", controlWord.is_fms_attached())
        table.put("DSAttached", controlWord.is_ds_attached())

        # Log all joystick data for each port
        for i in range(DriverStationBackend.JOYSTICK_PORTS):
            joystickTable = table.getSubTable(f"Joystick{i}")
            joystickTable.put("Name", DriverStationBackend.get_joystick_name(i).strip())
            joystickTable.put("Type", DriverStationBackend.get_joystick_gamepad_type(i))
            joystickTable.put(
                "IsGamepad", DriverStationBackend.get_joystick_is_gamepad(i)
            )
            joystickTable.put(
                "SupportedOutputs",
                DriverStationBackend.get_joystick_supported_outputs(i),
            )
            joystickTable.put(
                "ButtonsAvailable",
                _signed(DriverStationBackend.get_stick_buttons_available(i)),
            )
            joystickTable.put(
                "ButtonValues", _signed(DriverStationBackend.get_stick_buttons(i))
            )

            povs = hal.JoystickPOVs()
            hal.get_joystick_povs(i, povs)
            joystickTable.put("POVsAvailable", povs.available)
            joystickTable.putValue(
                "POVValues",
                LogValue.withType(
                    LogValue.LoggableType.IntegerArray,
                    list(povs.povs[: _count(povs.available)]),
                ),
            )

            axes = hal.JoystickAxes()
            hal.get_joystick_axes(i, axes)
            joystickTable.put("AxesAvailable", axes.available)
            joystickTable.putValue(
                "AxisValues",
                LogValue.withType(
                    LogValue.LoggableType.FloatArray,
                    list(axes.axes[: _count(axes.available)]),
                ),
            )
            joystickTable.putValue(
                "AxisRawValues",
                LogValue.withType(
                    LogValue.LoggableType.IntegerArray,
                    list(axes.raw[: _count(axes.available)]),
                ),
            )

            touchpads = hal.JoystickTouchpads()
            hal.get_joystick_touchpads(i, touchpads)
            joystickTable.put("TouchpadCount", touchpads.count)
            pads = bytes(touchpads.touchpads.cast("B"))
            for t in range(touchpads.count):
                fingerCount, *fingers = _TOUCHPAD.unpack_from(pads, t * _TOUCHPAD.size)
                joystickTable.put(f"Touchpad/{t}/FingerCount", fingerCount)
                for f in range(fingerCount):
                    down, x, y = fingers[3 * f : 3 * f + 3]
                    prefix = f"Touchpad/{t}/Finger/{f}/"
                    joystickTable.put(prefix + "Down", down != 0)
                    joystickTable.putValue(
                        prefix + "X", LogValue.withType(LogValue.LoggableType.Float, x)
                    )
                    joystickTable.putValue(
                        prefix + "Y", LogValue.withType(LogValue.LoggableType.Float, y)
                    )

    @classmethod
    def loadFromTable(cls, table: LogTable):
        """
        Loads the state of the Driver Station from a `LogTable` for simulation.

        :param table: The `LogTable` from which to load the Driver Station data.
        """
        # A number AdvantageKit's replay does not know is unknown, as it is there
        DriverStationSim.set_alliance_station_id(
            _STATIONS.get(table.get("AllianceStation", 0), AllianceStationID.UNKNOWN)
        )
        DriverStationSim.set_event_name(table.get("EventName", ""))
        DriverStationSim.set_game_data(table.get("GameData", ""))
        DriverStationSim.set_match_number(table.get("MatchNumber", 0))
        DriverStationSim.set_replay_number(table.get("ReplayNumber", 0))
        DriverStationSim.set_match_type(
            _MATCH_TYPES.get(table.get("MatchType", 0), MatchType.NONE)
        )
        DriverStationSim.set_match_time(table.get("MatchTime", -1.0))

        DriverStationSim.set_enabled(table.get("Enabled", False))
        DriverStationSim.set_robot_mode(
            RobotMode.__members__.get(table.get("RobotMode", ""), RobotMode.UNKNOWN)
        )
        DriverStationSim.set_opmode(table.get("OpModeId", 0))
        DriverStationSim.set_e_stop(table.get("EmergencyStop", False))
        DriverStationSim.set_fms_attached(table.get("FMSAttached", False))
        dsAttached = table.get("DSAttached", False)
        DriverStationSim.set_ds_attached(dsAttached)

        # Restore joystick data for each port
        for i in range(DriverStationBackend.JOYSTICK_PORTS):
            joystickTable = table.getSubTable(f"Joystick{i}")
            DriverStationSim.set_joystick_name(i, joystickTable.get("Name", ""))
            DriverStationSim.set_joystick_gamepad_type(i, joystickTable.get("Type", 0))
            DriverStationSim.set_joystick_is_gamepad(
                i, joystickTable.get("IsGamepad", False)
            )
            DriverStationSim.set_joystick_supported_outputs(
                i, joystickTable.get("SupportedOutputs", 0)
            )

            # The log holds each mask as a signed 64-bit integer, and the HAL takes it unsigned
            DriverStationSim.set_joystick_buttons_available(
                i, joystickTable.get("ButtonsAvailable", 0) & _UINT64
            )
            hal.simulation.set_joystick_buttons_value(
                i, joystickTable.get("ButtonValues", 0) & _UINT64
            )

            # Restore POV values
            DriverStationSim.set_joystick_povs_available(
                i, joystickTable.get("POVsAvailable", 0)
            )
            for j, pov in enumerate(joystickTable.get("POVValues", [])):
                DriverStationSim.set_joystick_pov(i, j, POVDirection(pov))

            # Restore axis values
            DriverStationSim.set_joystick_axes_available(
                i, joystickTable.get("AxesAvailable", 0)
            )
            for j, axisValue in enumerate(joystickTable.get("AxisValues", [])):
                DriverStationSim.set_joystick_axis(i, j, axisValue)

            touchpadCount = joystickTable.get("TouchpadCount", 0)
            fingerCounts = [
                joystickTable.get(f"Touchpad/{t}/FingerCount", 0)
                for t in range(touchpadCount)
            ]
            _setTouchpadCounts(i, fingerCounts)
            for t, fingerCount in enumerate(fingerCounts):
                for f in range(fingerCount):
                    prefix = f"Touchpad/{t}/Finger/{f}/"
                    hal.simulation.set_joystick_touchpad_finger(
                        i,
                        t,
                        f,
                        joystickTable.get(prefix + "Down", False),
                        joystickTable.get(prefix + "X", 0.0),
                        joystickTable.get(prefix + "Y", 0.0),
                    )

        # Notify driver station of updated data
        if dsAttached:
            DriverStationSim.notify_new_data()


def _setTouchpadCounts(stick: int, fingerCounts: list[int]) -> None:
    """Sets a joystick's touchpads, each with its own finger count, by the HAL's
    HALSIM_SetJoystickTouchpadCounts. RobotPy's binding of it passes one count, from which the
    HAL reads a count for each touchpad."""
    counts = (ctypes.c_uint8 * max(len(fingerCounts), 1))(*fingerCounts)
    _halLibrary().HALSIM_SetJoystickTouchpadCounts(
        ctypes.c_int32(stick), ctypes.c_uint8(len(fingerCounts)), counts
    )


def _halLibrary() -> ctypes.CDLL:
    """The HAL's own library, which RobotPy's native.wpihal holds."""
    name = {"darwin": "libwpiHal.dylib", "win32": "wpiHal.dll"}.get(
        sys.platform, "libwpiHal.so"
    )
    return ctypes.CDLL(str(Path(native.wpihal.__path__[0]) / "lib" / name))


_UINT64 = (1 << 64) - 1

# The alliance stations and match types AdvantageKit's replay knows, by their logged numbers
_STATIONS = {
    1: AllianceStationID.RED_1,
    2: AllianceStationID.RED_2,
    3: AllianceStationID.RED_3,
    4: AllianceStationID.BLUE_1,
    5: AllianceStationID.BLUE_2,
    6: AllianceStationID.BLUE_3,
}
_MATCH_TYPES = {
    1: MatchType.PRACTICE,
    2: MatchType.QUALIFICATION,
    3: MatchType.ELIMINATION,
}


def _signed(mask: int) -> int:
    """A 64-bit mask as Java's long holds it, as AdvantageKit logs it; RobotPy gives it unsigned,
    which a log's integer cannot hold past 63 bits."""
    return mask - (1 << 64) if mask >> 63 else mask


# HAL_JoystickTouchpad: its finger count, then two fingers, each down, x and y
_TOUCHPAD = struct.Struct("=B3x" + "B3xff" * 2)


def _count(available: int) -> int:
    """The number of values available, as AdvantageKit counts them: the low bits set in a row."""
    if available < 0:
        return 64
    count = 0
    while available & 1:
        count += 1
        available >>= 1
    return count
