# PyKit's end-to-end tests

Each scenario in `scenarios/` names a robot, the steps a driver station takes, and the log entries
to compare. AdvantageKit runs it in `java/`, a Gradle project on AdvantageKit's release, and PyKit
in `test_e2e.py`; each robot is written in both languages, in `java/src/test/java/pykit/e2e/robots/`
and `robots/`. A scenario that names entries to replay has each robot replay its own log too.

`java/`'s test holds AdvantageKit's decoded logs to the traces in `traces/`, and `test_e2e.py`
compares PyKit's with them. Where the two differ, AdvantageKit is taken as right.

`ninja check` at PyKit's root runs both. To write the traces again after changing a scenario or a
robot, run `PARITY_WRITE=1 ./gradlew test` in `java/`.
