import struct

import wpilib
import wpiutil
from ntcore import NetworkTableInstance
from wpilib import OnboardIMU, RobotController

from pykit.logtable import LogTable


class LoggedSystemStats:
    """Logs the system's state under AdvantageKit 2027's keys, types and units, where RobotPy reads
    the value: AdvantageKit's faults, network, CAN, CPU use, memory, storage and OS come from the
    Systemcore's system server, which RobotPy does not reach."""

    lastNTRemoteIds: set[str] = set()
    imus: dict[str, OnboardIMU] = {}

    @classmethod
    def saveToTable(cls, table: LogTable):
        table.put("BatteryVoltage", RobotController.get_input_voltage(), unit="volts")
        table.put("TeamNumber", RobotController.get_team_number())
        table.put(
            "EpochTime",
            float(wpiutil.get_system_time() // 1000),
            unit="microseconds",
        )
        table.put("EpochTimeValid", RobotController.is_system_time_valid())
        table.put("Faults/Brownout", RobotController.is_browned_out())
        table.put("CPU/Temperature", RobotController.get_cpu_temp(), unit="celcius")
        table.put("3v3Current", RobotController.get_current_3v3(), unit="amps")
        table.put("Versions/WPILib", wpilib.__version__)
        cls._saveIMU(table.getSubTable("IMU"))
        cls._saveNTClients(table.getSubTable("NTClients"))

    @classmethod
    def _saveIMU(cls, table: LogTable):
        if not cls.imus:
            cls.imus = {
                orientation.name.capitalize(): OnboardIMU(orientation)
                for orientation in (
                    OnboardIMU.MountOrientation.FLAT,
                    OnboardIMU.MountOrientation.LANDSCAPE,
                    OnboardIMU.MountOrientation.PORTRAIT,
                )
            }
        flat = cls.imus["Flat"]
        _putVector3(
            table.getSubTable("AccelRaw"),
            (flat.get_accel_x(), flat.get_accel_y(), flat.get_accel_z()),
            "G",
        )
        _putVector3(
            table.getSubTable("GyroRates"),
            (flat.get_gyro_rate_x(), flat.get_gyro_rate_y(), flat.get_gyro_rate_z()),
            "radians per second",
        )
        for name, imu in cls.imus.items():
            _putVector3(
                table.getSubTable(f"GyroEuler/{name}"),
                (imu.get_angle_x(), imu.get_angle_y(), imu.get_angle_z()),
                "radians",
            )
        table.put("Gyro3d", flat.get_rotation3d())
        for name, imu in cls.imus.items():
            table.put(f"GyroYaw/{name}", imu.get_rotation2d())

    @classmethod
    def _saveNTClients(cls, table: LogTable):
        ntRemoteIds = set()
        for connection in NetworkTableInstance.get_default().get_connections():
            cls.lastNTRemoteIds.discard(connection.remote_id)
            ntRemoteIds.add(connection.remote_id)
            clientTable = table.getSubTable(connection.remote_id)
            clientTable.put("Connected", True)
            clientTable.put("IPAddress", connection.remote_ip)
            clientTable.put("RemotePort", connection.remote_port)
            # AdvantageKit logs the version as its four bytes, high byte first
            clientTable.put(
                "ProtocolVersion", struct.pack(">i", connection.protocol_version)
            )
        for remoteId in cls.lastNTRemoteIds:
            table.put(remoteId + "/Connected", False)
        cls.lastNTRemoteIds = ntRemoteIds


def _putVector3(table: LogTable, vector: tuple[float, float, float], unit: str):
    for axis, value in zip("XYZ", vector):
        table.put(axis, value, unit=unit)
