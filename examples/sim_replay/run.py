"""Runs PyKit's minimal sim-and-replay pair, in Python or in Java.

Status: controlling.

    python run.py python [robotpy test option...]
    python run.py java

python: `robotpy test` in python/, given the options named, whose tests simulate the robot and
replay its log, each in a process of its own; then that log replayed by `robotpy sim --nogui` with
LOG_PATH set, as PyKit's skeleton project runs a replay with the GUI off, as AdvantageKit asks of a
replay, and held to the recorded outputs by compare.py; then `robotpy sim --nogui` simulating,
stopped by SIGINT, as Ctrl-C stops it, once it has logged for a second, and held to exit 0, its
Logger ended and its log written.

java: `./gradlew test` in java/, which simulates the robot and logs it; then `./gradlew replay`, the
robot's main with AKIT_LOG_PATH set, as AdvantageKit runs a replay, held by compare.py.

SIM_REPLAY_EXPECT names the cycles each replay is to hold, as compare.py names them, every cycle
unless it is set, and SIM_REPLAY_SIM_EXIT the exit code of `robotpy sim`'s replay, 0 unless it is
set. Each step's exit code is printed, and run.py exits 1 if any step fails. Run it with
the Python that has the libraries under test.
"""

import os
import pathlib
import signal
import subprocess
import sys
import time

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / "python"))

# pylint: disable=wrong-import-position
from compare import EVERY, KEYS, compare, read  # noqa: E402

TIMEOUT_S = 300


def step(
    name: str,
    command: list[str],
    cwd: pathlib.Path,
    env: dict[str, str],
    expect: str = "0",
) -> bool:
    """Runs one step, printing its output, exit code and time; True if it exits with expect."""
    start = time.monotonic()
    try:
        result = subprocess.run(
            command, cwd=cwd, env=env, timeout=TIMEOUT_S, check=False
        )
        code = str(result.returncode)
    except subprocess.TimeoutExpired:
        code = f"none, stopped after {TIMEOUT_S} s"
    took = time.monotonic() - start
    print(f"== {name}: exit {code}, {expect} expected, {took:.1f} s", flush=True)
    return code == expect


def interrupted(
    name: str,
    command: list[str],
    cwd: pathlib.Path,
    env: dict[str, str],
    log: pathlib.Path,
) -> bool:
    """Runs a program until it has written its log for a second, stops it as Ctrl-C does, and
    prints its output and exit code; True if it exits 0, its Logger ended and its log reads back.
    """
    log.unlink(missing_ok=True)
    start = time.monotonic()
    with subprocess.Popen(
        command, cwd=cwd, env=env, stdout=subprocess.PIPE, text=True
    ) as process:
        while not log.exists() and process.poll() is None:
            if time.monotonic() - start > TIMEOUT_S:
                break
            time.sleep(0.1)
        time.sleep(1.0)
        process.send_signal(signal.SIGINT)
        try:
            output = process.communicate(timeout=TIMEOUT_S)[0]
            code = str(process.returncode)
        except subprocess.TimeoutExpired:
            process.kill()
            output = process.communicate()[0]
            code = f"none, stopped after {TIMEOUT_S} s"
    print(output, end="", flush=True)
    ended = "Logger ended" in output
    cycles = len(read(str(log), "/RealOutputs/", KEYS)[KEYS[0]]) if log.exists() else 0
    print(
        f"== {name}: exit {code}, 0 expected, the Logger {'' if ended else 'not '}ended, "
        f"{cycles} cycles logged",
        flush=True,
    )
    return code == "0" and ended and cycles > 0


def held(name: str, recorded: pathlib.Path, replayed: pathlib.Path) -> bool:
    """Holds a replay to the recorded log, as SIM_REPLAY_EXPECT names, printing the result."""
    expect = os.environ.get("SIM_REPLAY_EXPECT", EVERY)
    try:
        result = compare(str(recorded), str(replayed))
    except (AssertionError, OSError) as error:
        print(f"== {name}: {error}", flush=True)
        return False
    print(f"== {name}: the replay holds {result}, {expect} expected", flush=True)
    return result == expect


def python(options: list[str]) -> list[bool]:
    """The Python half, options given to `robotpy test`."""
    here = HERE / "python"
    recorded = here / "pyLogs" / "recorded.wpilog"
    replayed = here / "pyLogs" / "recorded_sim.wpilog"
    env = {k: v for k, v in os.environ.items() if k != "LOG_PATH"}
    robotpy = [sys.executable, "-m", "robotpy"]
    results = [
        step("robotpy test", [*robotpy, "test", *options, "--", "-v", "-rA"], here, env)
    ]
    replayed.unlink(missing_ok=True)
    env["LOG_PATH"] = str(recorded)
    results.append(
        step(
            "robotpy sim, replaying",
            [*robotpy, "sim", "--nogui"],
            here,
            env,
            os.environ.get("SIM_REPLAY_SIM_EXIT", "0"),
        )
    )
    results.append(held("robotpy sim's replay", recorded, replayed))
    del env["LOG_PATH"]
    results.append(
        interrupted(
            "robotpy sim, stopped by Ctrl-C",
            [*robotpy, "sim", "--nogui"],
            here,
            env,
            recorded,
        )
    )
    return results


def java(_options: list[str]) -> list[bool]:
    """The Java half."""
    here = HERE / "java"
    recorded = here / "logs" / "recorded.wpilog"
    replayed = here / "logs" / "recorded_sim.wpilog"
    env = {k: v for k, v in os.environ.items() if k != "AKIT_LOG_PATH"}
    results = [
        step("./gradlew test", ["./gradlew", "test", "--rerun-tasks"], here, env)
    ]
    replayed.unlink(missing_ok=True)
    env["AKIT_LOG_PATH"] = str(recorded)
    results.append(step("./gradlew replay", ["./gradlew", "replay"], here, env))
    results.append(held("the Java replay", recorded, replayed))
    return results


def main() -> None:
    """Runs the half named on the command line."""
    results = {"python": python, "java": java}[sys.argv[1]](sys.argv[2:])
    sys.exit(0 if all(results) else 1)


if __name__ == "__main__":
    main()
