from ntcore import (
    GenericPublisher,
    IntegerPublisher,
    NetworkTable,
    NetworkTableInstance,
    PubSubOptions,
)

from pykit.logdatareciever import LogDataReciever
from pykit.logtable import LogTable
from pykit.logvalue import LogValue


class NT4Publisher(LogDataReciever):
    """
    A data receiver that publishes log data to NetworkTables, as AdvantageKit's NT4Publisher does:
    each value that changed since the last cycle, at the cycle's timestamp.
    """

    pykitTable: NetworkTable
    lastTable: LogTable
    timestampPublisher: IntegerPublisher
    publishers: dict[str, GenericPublisher]
    units: dict[str, str]

    def __init__(self, actLikeAKit: bool = False):
        """
        Initializes the NT4Publisher.

        :param actLikeAKit: If True, publishes to the "/AdvantageKit" table.
                            Otherwise, publishes to the "/PyKit" table.
        """
        self.pykitTable = NetworkTableInstance.get_default().get_table(
            "/AdvantageKit" if actLikeAKit else "/PyKit"
        )
        self.lastTable = LogTable(0)
        self.publishers = {}
        self.units = {}
        options = PubSubOptions()
        options.send_all = True
        self.timestampPublisher = self.pykitTable.get_integer_topic(
            self.timestampKey[1:]
        ).publish_ex("int", {"unit": "nanoseconds", "mutable": "false"}, options)

    def putTable(self, table: LogTable):
        """
        Publishes the contents of a LogTable to NetworkTables.

        This method compares the new table with the last one received and only
        publishes the values that have changed.

        :param table: The LogTable to publish.
        """
        self.timestampPublisher.set(table.getTimestamp(), table.getTimestamp())

        # Compare with previous table to only publish changes
        newMap = table.getAll(False)
        oldMap = self.lastTable.getAll(False)

        for key, newValue in newMap.items():
            if newValue == oldMap.get(key):
                continue
            key = key[1:]
            unit = newValue.unit
            # Create publisher for new topics
            publisher = self.publishers.get(key)
            if publisher is None:
                options = PubSubOptions()
                options.send_all = True
                publisher = self.pykitTable.get_topic(key).generic_publish_ex(
                    newValue.getNT4Type(), {"mutable": "false"}, options
                )
                self.publishers[key] = publisher
                if unit is not None:
                    self.pykitTable.get_topic(key).set_property("unit", unit)
                    self.units[key] = unit

            # Update unit if it has changed
            if unit is not None and self.units.get(key) != unit:
                self.pykitTable.get_topic(key).set_property("unit", unit)
                self.units[key] = unit

            match newValue.log_type:
                case LogValue.LoggableType.Raw:
                    publisher.set_raw(newValue.value, table.getTimestamp())
                case LogValue.LoggableType.Boolean:
                    publisher.set_boolean(newValue.value, table.getTimestamp())
                case LogValue.LoggableType.Integer:
                    publisher.set_integer(newValue.value, table.getTimestamp())
                case LogValue.LoggableType.Float:
                    publisher.set_float(newValue.value, table.getTimestamp())
                case LogValue.LoggableType.Double:
                    publisher.set_double(newValue.value, table.getTimestamp())
                case LogValue.LoggableType.String:
                    publisher.set_string(newValue.value, table.getTimestamp())
                case LogValue.LoggableType.BooleanArray:
                    publisher.set_boolean_array(newValue.value, table.getTimestamp())
                case LogValue.LoggableType.IntegerArray:
                    publisher.set_integer_array(newValue.value, table.getTimestamp())
                case LogValue.LoggableType.FloatArray:
                    publisher.set_float_array(newValue.value, table.getTimestamp())
                case LogValue.LoggableType.DoubleArray:
                    publisher.set_double_array(newValue.value, table.getTimestamp())
                # pragma: no branch: the cases above are each loggable type
                case LogValue.LoggableType.StringArray:  # pragma: no branch
                    publisher.set_string_array(newValue.value, table.getTimestamp())

        self.lastTable = table
