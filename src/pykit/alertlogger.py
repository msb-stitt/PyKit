from wpilib.simulation import AlertSim
from wpiutil import Alert

from pykit.logtable import LogTable
from pykit.logvalue import LogValue

# Each level's list in the log, as AdvantageKit names them
_LISTS = {
    Alert.Level.HIGH: "errors",
    Alert.Level.MEDIUM: "warnings",
    Alert.Level.LOW: "infos",
}


class AlertLogger:
    """Logs WPILib's alerts, as AdvantageKit's AlertLogger does: each group seen so far, its active
    alerts newest first and then by text, under Alerts for the default group and AlertGroups/ for
    the rest."""

    knownGroups: set[str] = set()

    @classmethod
    def periodic(cls, outputTable: LogTable) -> None:
        activeByGroup: dict[str, list[AlertSim.AlertInfo]] = {}
        for info in AlertSim.get_all():
            cls.knownGroups.add(info.group)
            if info.active_start_time != 0:
                activeByGroup.setdefault(info.group, []).append(info)

        for group in cls.knownGroups:
            alerts = sorted(
                activeByGroup.get(group, []),
                key=lambda a: (-a.active_start_time, a.text),
            )
            table = "Alerts" if group in ("", "Alerts") else f"AlertGroups/{group}"
            outputTable.put(f"{table}/.type", "Alerts")
            for level, name in _LISTS.items():
                outputTable.putValue(
                    f"{table}/{name}",
                    LogValue.withType(
                        LogValue.LoggableType.StringArray,
                        [a.text for a in alerts if a.level == level],
                    ),
                )
