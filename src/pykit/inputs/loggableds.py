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
        table.put("MatchTime", DriverStationBackend.get_match_time())

        controlWord = DriverStationBackend.get_control_word()
        table.put("Enabled", controlWord.is_enabled())
        table.put("RobotMode", controlWord.get_robot_mode().value)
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
                "ButtonsAvailable", DriverStationBackend.get_stick_buttons_available(i)
            )
            joystickTable.put("ButtonValues", DriverStationBackend.get_stick_buttons(i))

            # Log POV (D-pad) values
            povsAvailable = DriverStationBackend.get_stick_povs_available(i)
            joystickTable.put("POVsAvailable", povsAvailable)
            povValues = [
                DriverStationBackend.get_stick_pov(i, j).value
                for j in range(povsAvailable.bit_length())
            ]
            joystickTable.putValue(
                "POVValues",
                LogValue.withType(LogValue.LoggableType.IntegerArray, povValues),
            )

            # Log axis values
            axesAvailable = DriverStationBackend.get_stick_axes_available(i)
            joystickTable.put("AxesAvailable", axesAvailable)
            axisValues = [
                DriverStationBackend.get_stick_axis(i, j)
                for j in range(axesAvailable.bit_length())
            ]
            joystickTable.putValue(
                "AxisValues",
                LogValue.withType(LogValue.LoggableType.DoubleArray, axisValues),
            )

    @classmethod
    def loadFromTable(cls, table: LogTable):
        """
        Loads the state of the Driver Station from a `LogTable` for simulation.

        :param table: The `LogTable` from which to load the Driver Station data.
        """
        DriverStationSim.set_alliance_station_id(
            AllianceStationID(
                table.get("AllianceStation", AllianceStationID.UNKNOWN.value)
            )
        )
        DriverStationSim.set_event_name(table.get("EventName", ""))
        DriverStationSim.set_game_data(table.get("GameData", ""))
        DriverStationSim.set_match_number(table.get("MatchNumber", 0))
        DriverStationSim.set_replay_number(table.get("ReplayNumber", 0))
        DriverStationSim.set_match_type(MatchType(table.get("MatchType", 0)))
        DriverStationSim.set_match_time(table.get("MatchTime", -1.0))

        DriverStationSim.set_enabled(table.get("Enabled", False))
        DriverStationSim.set_robot_mode(RobotMode(table.get("RobotMode", 0)))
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

            buttonsAvailable = joystickTable.get("ButtonsAvailable", 0)
            buttonValues = joystickTable.get("ButtonValues", 0)
            DriverStationSim.set_joystick_buttons_available(i, buttonsAvailable)
            for j in range(buttonsAvailable.bit_length()):
                DriverStationSim.set_joystick_button(i, j, bool(buttonValues >> j & 1))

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

        # Notify driver station of updated data
        if dsAttached:
            DriverStationSim.notify_new_data()
