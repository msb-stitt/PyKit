from ntcore import DoubleEntry, NetworkTableInstance
from pykit.networktables.loggednetworkvalue import LoggedNetworkValue


class LoggedNetworkNumber(LoggedNetworkValue[float, DoubleEntry]):
    """
    A loggable network value for numbers (doubles).

    This class provides a convenient way to interact with numeric values
    on NetworkTables while ensuring they are properly logged and replayed.
    """

    def __init__(self, key, defaultValue: float | None = None) -> None:
        """
        Initializes a LoggedNetworkNumber.

        :param key: The NetworkTables key.
        :param defaultValue: The default value to use if the key is not present, or None for
            0.0, leaving the entry unset.
        """
        self._entry = (
            NetworkTableInstance.get_default().get_double_topic(key).get_entry(0.0)
        )
        super().__init__(key, 0.0, defaultValue)
