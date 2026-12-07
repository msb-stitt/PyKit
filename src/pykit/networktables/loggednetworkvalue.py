from typing import Generic, TypeVar, Union

from ntcore import (
    BooleanEntry,
    DoubleEntry,
    IntegerEntry,
    StringEntry,
)
from pykit.logger import Logger
from pykit.logtable import LogTable
from pykit.networktables.loggednetworkinput import LoggedNetworkInput

NTEntry = Union[
    DoubleEntry,
    BooleanEntry,
    StringEntry,
    IntegerEntry,
]
PyNTValue = Union[float, bool, str, int]

T = TypeVar("T", bound=PyNTValue)
V = TypeVar("V", bound=NTEntry)


class LoggedNetworkValue(LoggedNetworkInput, Generic[T, V]):
    """
    A generic base class for loggable NetworkTables values.

    This class provides a common framework for handling different types of
    NetworkTables entries that need to be logged and replayed.
    """

    _value: T
    _defaultValue: T
    _entry: V

    def __init__(self, key: str, typeDefault: T, defaultValue: T | None) -> None:
        """
        Initializes a LoggedNetworkValue, as AdvantageKit's constructors do: with no default, the
        type's own, and the entry left unset.

        :param key: The NetworkTables key.
        :param typeDefault: The type's default value: 0.0, False or "".
        :param defaultValue: The default value, or None for the type's.
        """
        self._key = key
        self._defaultValue = typeDefault
        self._value = typeDefault
        Logger.registerDashboardInput(self)

        if defaultValue is not None:
            self.setDefault(defaultValue)
            self._value = defaultValue

    def __call__(self) -> T:
        """
        Allows the object to be called to retrieve its value.

        :return: The current value.
        """
        return self.value

    @property
    def value(self) -> T:
        """The current value of the network entry."""
        return self._value

    @value.setter
    def value(self, value: T) -> None:
        """
        Sets the value of the network entry, which the value takes on the next cycle.

        :param value: The new value.
        """
        self._entry.set(value)

    def setDefault(self, defaultValue: T) -> None:
        """
        Sets the default value for the network entry.

        :param defaultValue: The new default value.
        """
        self._defaultValue = defaultValue
        self._entry.set(self._entry.get(defaultValue))

    def toLog(self, table: LogTable, prefix: str):
        """
        Logs the current value to the log table.

        :param table: The log table.
        :param prefix: The prefix for the log entry.
        """
        table.put(f"{prefix}/{LoggedNetworkInput.removeSlash(self._key)}", self._value)

    def fromLog(self, table: LogTable, prefix: str):
        """
        Loads the value from the log table.

        :param table: The log table.
        :param prefix: The prefix for the log entry.
        """
        self._value = table.get(
            f"{prefix}/{LoggedNetworkInput.removeSlash(self._key)}",
            self._defaultValue,
        )

    def periodic(self):
        """
        Updates the value periodically. In normal mode, it reads from NetworkTables.
        In replay mode, it relies on `fromLog` to update the value.
        """
        if not Logger.isReplay():
            self._value = self._entry.get(self._defaultValue)
        Logger.processInputs(self.prefix, self)
