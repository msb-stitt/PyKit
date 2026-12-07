from hal import (
    get_browned_out,
    get_comments,
    get_comms_disable_count,
    get_rsl_state,
    get_serial_number,
    get_system_active,
    get_system_time_valid,
    get_team_number,
)
from ntcore import NetworkTableInstance
from pykit.logtable import LogTable


class LoggedSystemStats:
    lastNTRemoteIds: set[str] = set()

    @classmethod
    def saveToTable(cls, table: LogTable):
        # for some reason these return tuples of length 2, take the first element
        # WPILib 2027 has no FPGA, so its version, revision and button are not logged
        table.put("SerialNumber", get_serial_number())
        table.put("Comments", get_comments())
        table.put("TeamNumber", get_team_number())
        table.put("SystemActive", get_system_active()[0])
        table.put("BrownedOut", get_browned_out()[0])
        table.put("CommsDisabledCount", get_comms_disable_count()[0])
        table.put("RSLState", get_rsl_state()[0])
        table.put("SystemTimeValid", get_system_time_valid()[0])

        ntClientsTable = table.getSubTable("NTClients")

        ntConnections = NetworkTableInstance.get_default().get_connections()

        ntRemoteIds = set()
        for connection in ntConnections:
            if connection.remote_id in LoggedSystemStats.lastNTRemoteIds:
                LoggedSystemStats.lastNTRemoteIds.remove(connection.remote_id)
            ntRemoteIds.add(connection.remote_id)

            ntClientTable = ntClientsTable.getSubTable(connection.remote_id)

            ntClientTable.put("Connected", True)
            ntClientTable.put("IPAddress", connection.remote_ip)
            ntClientTable.put("RemotePort", connection.remote_port)
            ntClientTable.put("ProtocolVersion", connection.protocol_version)

        # Mark disconnected clients
        for remoteId in LoggedSystemStats.lastNTRemoteIds:
            ntClientTable = ntClientsTable.getSubTable(remoteId)
            ntClientTable.put("Connected", False)

        LoggedSystemStats.lastNTRemoteIds = ntRemoteIds
