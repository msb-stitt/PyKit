from typing import Callable, Generic, Optional, TypeVar

from ntcore import NetworkTableInstance, PubSubOptions

from pykit.logger import Logger
from pykit.logtable import LogTable
from pykit.networktables.loggednetworkinput import LoggedNetworkInput

V = TypeVar("V")


class LoggedNetworkChooser(LoggedNetworkInput, Generic[V]):
    """
    A chooser on NetworkTables whose selection is logged and replayed, as AdvantageKit 2027's
    LoggedNetworkChooser is: it publishes the topics of a Selectable under its key, reads the
    dashboard's choice from selected/tune, and publishes the choice it takes to selected/value.
    """

    def __init__(self, key: str) -> None:
        """
        Initializes the chooser, with no options.

        :param key: The NetworkTables key.
        """
        self.key = key
        self.options: dict[str, V] = {}
        self.defaultChoice = ""
        self.selectedValue: Optional[str] = None
        self.previousValue: Optional[str] = None
        self.listener: Optional[Callable[[Optional[V]], None]] = None

        inst = NetworkTableInstance.get_default()
        topicPath = key if key.startswith("/") else "/" + key
        self.typePublisher = inst.get_string_topic(f"{topicPath}/.type").publish_ex(
            "string", {"mutable": True}
        )
        self.typePublisher.set("Selectable")
        self.defaultPublisher = inst.get_string_topic(
            f"{topicPath}/default"
        ).publish_ex("string", {"mutable": False})
        self.defaultPublisher.set(self.defaultChoice)
        self.optionsPublisher = inst.get_string_array_topic(
            f"{topicPath}/options"
        ).publish_ex("string[]", {"mutable": False})
        self.optionsPublisher.set([])
        self.activePublisher = inst.get_string_topic(
            f"{topicPath}/selected/value"
        ).publish_ex("string", {"mutable": True})
        self.activePublisher.set("")
        options = PubSubOptions(exclude_publisher=self.activePublisher)
        self.selectedSubscriber = inst.get_string_topic(
            f"{topicPath}/selected/tune"
        ).subscribe("", options)
        self.periodic()
        Logger.registerDashboardInput(self)

    def add(self, name: str, value: V) -> None:
        """Adds an option, its name shown on the dashboard."""
        self.options[name] = value
        self.optionsPublisher.set(list(self.options))
        if self.selectedValue is None:
            self.selectedValue = self.defaultChoice

    def addDefault(self, name: str, value: V) -> None:
        """Adds an option and makes it the default."""
        self.add(name, value)
        self.setDefault(name)

    def remove(self, name: str) -> None:
        """Removes an option, and the default if it was that option."""
        if name in self.options:
            del self.options[name]
            self.optionsPublisher.set(list(self.options))
            if name == self.defaultChoice:
                self.setDefault("")

    def setDefault(self, name: Optional[str]) -> None:
        """Makes the named option the default, or none for None."""
        self.defaultChoice = name if name is not None else ""
        self.defaultPublisher.set(self.defaultChoice)

    def clear(self) -> None:
        """Removes each option, and the default."""
        self.options.clear()
        self.optionsPublisher.set([])
        self.setDefault("")

    def get(self) -> Optional[V]:
        """The selected option's value, or the default's when none is selected."""
        if self.selectedValue and self.selectedValue in self.options:
            return self.options[self.selectedValue]
        return self.options.get(self.defaultChoice)

    def getSelected(self) -> Optional[V]:
        """The selected option's value, as get gives it."""
        return self.get()

    def onChange(self, listener: Callable[[Optional[V]], None]) -> None:
        """Calls listener with the selected value each time the selection changes."""
        self.listener = listener

    def periodic(self) -> None:
        """Takes the dashboard's choice, or in replay the log's, and logs it."""
        if not Logger.isReplay():
            for update in self.selectedSubscriber.read_queue():
                self.selectedValue = update.value
            if self.selectedValue is None:
                current = self.selectedSubscriber.get()
                if current:
                    self.selectedValue = current
            if not self.selectedValue or self.selectedValue not in self.options:
                self.selectedValue = self.defaultChoice
            self.activePublisher.set(self.selectedValue)
        Logger.processInputs(self.prefix, self)
        if self.previousValue != self.selectedValue:
            if self.listener is not None:
                self.listener(self.get())
            self.previousValue = self.selectedValue

    def toLog(self, table: LogTable, prefix: str) -> None:
        """Logs the selection, or "" for none."""
        table.put(
            f"{prefix}/{self.removeSlash(self.key)}",
            self.selectedValue if self.selectedValue is not None else "",
        )

    def fromLog(self, table: LogTable, prefix: str) -> None:
        """Takes the selection from the log, the default where it has none."""
        self.selectedValue = table.get(
            f"{prefix}/{self.removeSlash(self.key)}", self.defaultChoice
        )
