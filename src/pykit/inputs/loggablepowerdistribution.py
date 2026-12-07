from wpilib import CANPort, PowerDistribution, RobotBase

from pykit.logtable import LogTable

# The channels AdvantageKit logs, the most a power distribution module has
MAX_CHANNELS = 24


class LoggedPowerDistribution:
    """Logs a power distribution module, as AdvantageKit's LoggedPowerDistribution does: only once
    the robot has asked for one by getInstance with its bus, module and type."""

    busId: int
    moduleId: int
    moduleType: PowerDistribution.ModuleType
    distribution: PowerDistribution

    instance: "LoggedPowerDistribution | None" = None

    def __init__(
        self, busId: int, moduleId: int, moduleType: PowerDistribution.ModuleType
    ) -> None:
        self.busId = busId
        self.moduleId = moduleId
        self.moduleType = moduleType
        self.distribution = PowerDistribution(CANPort(busId), moduleId, moduleType)

    @classmethod
    def getInstance(
        cls,
        busId: int | None = None,
        moduleId: int = 1,
        moduleType: PowerDistribution.ModuleType = PowerDistribution.ModuleType.REV,
    ) -> "LoggedPowerDistribution | None":
        """
        The logged power distribution: with no bus, the one the robot asked for, or None; with a
        bus, the one on it, made unless it is the one the robot asked for last.

        :param busId: The CAN bus the module is on.
        :param moduleId: The module's CAN ID.
        :param moduleType: The module's type.
        """
        if busId is not None and (
            cls.instance is None
            or (cls.instance.busId, cls.instance.moduleId, cls.instance.moduleType)
            != (busId, moduleId, moduleType)
        ):
            cls.instance = LoggedPowerDistribution(busId, moduleId, moduleType)
        return cls.instance

    def saveToTable(self, table: LogTable):
        distribution = self.distribution
        table.put("Temperature", distribution.get_temperature())
        table.put("Voltage", distribution.get_voltage())
        channels = distribution.get_num_channels()
        table.put(
            "ChannelCurrent",
            [
                distribution.get_current(channel) if channel < channels else 0.0
                for channel in range(MAX_CHANNELS)
            ],
        )
        table.put("TotalCurrent", distribution.get_total_current())
        table.put("TotalPower", distribution.get_total_power())
        table.put("TotalEnergy", distribution.get_total_energy())

        # In simulation AdvantageKit counts every channel it logs
        table.put(
            "ChannelCount", MAX_CHANNELS if RobotBase.is_simulation() else channels
        )
        faults = distribution.get_faults()
        table.put(
            "Faults",
            _breakerBits(faults)
            | faults.brownout << 24
            | faults.can_warning << 25
            | faults.hardware_fault << 26,
        )
        sticky = distribution.get_sticky_faults()
        table.put(
            "StickyFaults",
            _breakerBits(sticky)
            | sticky.brownout << 24
            | sticky.can_warning << 25
            | sticky.can_bus_off << 26
            | sticky.has_reset << 27,
        )


def _breakerBits(
    faults: "PowerDistribution.Faults | PowerDistribution.StickyFaults",
) -> int:
    """Each channel's breaker fault as its bit, channel 0 the lowest."""
    return sum(
        int(getattr(faults, f"channel{channel}_breaker_fault")) << channel
        for channel in range(MAX_CHANNELS)
    )
