# The minimal sim-and-replay pair

**Status: controlling.**

The least robot and test that run spiresRobot2026's sim-and-replay scenario, in Python on PyKit and
in Java on AdvantageKit, on WPILib 2027. Each robot logs a sensor that only the simulation changes,
and an output computed from it. A simulation logs the robot; a replay of that log, in a process of
its own, computes the output again; and `python/compare.py` holds the replayed output to the
recorded one, value and timestamp, cycle by cycle.

- **Python**, in `python/`: `robotpy test` runs `tests/sim_replay_test.py`, a simulation and then
  its replay, each in its own process, as spiresRobot2026's replay test runs them. Then
  `LOG_PATH=<log> robotpy sim --nogui` replays the log, as PyKit's skeleton project runs a replay.
- **Java**, in `java/`: `./gradlew test` simulates the robot on WPILib's simulated time, and
  `./gradlew replay` runs its main with `AKIT_LOG_PATH` set, as AdvantageKit runs a replay.

`run.py` runs either half and says what each step did. `ninja check` at the repository's root runs
both, and `build.ninja` says what each replay is held to. Branch `pr17-tests` holds the pair on
WPILib 2026.
