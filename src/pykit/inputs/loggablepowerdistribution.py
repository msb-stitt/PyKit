from wpilib import CANPort, PowerDistribution

from pykit.logtable import LogTable


class LoggedPowerDistribution:

    moduleId: int
    moduleType: PowerDistribution.ModuleType
    distribution: PowerDistribution

    instance: "LoggedPowerDistribution | None" = None

    def __init__(
        self,
        moduleId: int = 1,
        moduleType: PowerDistribution.ModuleType = PowerDistribution.ModuleType.REV,
    ) -> None:
        """
        Creates a logged power distribution instance.

        :param moduleId: The ID of the power distribution module.
        :param moduleType: The type of the power distribution module.
        """
        self.moduleId = moduleId
        self.moduleType = moduleType

        self.distribution = PowerDistribution(
            CANPort.CAN_S0, self.moduleId, self.moduleType
        )

    @classmethod
    def getInstance(
        cls,
    ) -> "LoggedPowerDistribution":
        """
        Gets the singleton instance of the logged power distribution.

        :param moduleId: The ID of the power distribution module.
        :param moduleType: The type of the power distribution module.
        :return: The singleton instance of the logged power distribution.
        """
        if cls.instance is None:
            cls.instance = LoggedPowerDistribution()
        return cls.instance

    def saveToTable(self, table: LogTable):
        table.put("Voltage", self.distribution.get_voltage())
        table.put("TotalCurrent", self.distribution.get_total_current())
        table.put("TotalPower", self.distribution.get_total_power())
        table.put("TotalEnergy", self.distribution.get_total_energy())
        table.put("Temperature", self.distribution.get_temperature())

        channelCurrets = []
        for channel in range(self.distribution.get_num_channels()):
            channelCurrets.append(self.distribution.get_current(channel))

        table.put("ChannelCurrentsList", channelCurrets)
        table.put("ChannelCurrentsTotal", sum(channelCurrets))
