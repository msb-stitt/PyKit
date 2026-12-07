"""Drives tests/replay_robot in simulation for PyKit's replay test, under `robotpy test`.

PyKit's own pytest does not collect it: `tool.pytest.ini_options` in PyKit's pyproject.toml
does not recurse into replay_robot.
"""

from wpilib import POVDirection
from wpilib.simulation import DriverStationSim


def test_drive(control):
    with control.run_robot():
        control.step_timing(seconds=0.5, autonomous=False, enabled=False)
        DriverStationSim.set_joystick_axes_available(0, 0b11)
        DriverStationSim.set_joystick_buttons_available(0, 0b111)
        DriverStationSim.set_joystick_povs_available(0, 0b1)
        povs = [POVDirection.UP, POVDirection.RIGHT, POVDirection.CENTER]
        for i in range(15):
            DriverStationSim.set_joystick_axis(0, 1, (i % 5) * 0.2 - 0.4)
            DriverStationSim.set_joystick_button(0, 1, i % 2 == 0)
            DriverStationSim.set_joystick_button(0, 2, i % 3 == 0)
            DriverStationSim.set_joystick_pov(0, 0, povs[i % 3])
            control.step_timing(seconds=0.2, autonomous=False, enabled=True)
        control.step_timing(seconds=0.5, autonomous=False, enabled=False)
