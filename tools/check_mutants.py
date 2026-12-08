"""
Fails unless mutmut's last run killed each mutant of PyKit but those listed in
tools/equivalent_mutants.txt, each with its reason. A mutant that timed out
counts as killed, as mutmut's own score counts it: mutmut stops a mutant at twice the estimated
time of the tests that reach it, as it stops one that loops for ever; each is printed. A mutant
that crashed the tests' process with a segmentation fault, such as one handing the HAL None in
place of a structure it writes, counts as killed too, and is printed. Reads the
result files mutmut writes beside its mutants, in mutants/, and fails too on a listed mutant that
no longer exists or that the tests now kill, so the list stays true. Run it from PyKit's
root. With --suspicious it prints instead the names of the mutants mutmut calls suspicious, those
whose tests' run raised outside any test, for build.ninja to run again by name.
"""

import collections
import json
import pathlib
import sys

from mutmut.stats import status_by_exit_code

HERE = pathlib.Path(__file__).resolve().parent
EQUIVALENT = HERE / "equivalent_mutants.txt"


def equivalent() -> dict:
    """The listed mutants, each line `name: reason`, with # comments and blank lines skipped."""
    listed = {}
    for line in EQUIVALENT.read_text().splitlines():
        line = line.strip()
        if line and not line.startswith("#"):
            name, _, reason = line.partition(":")
            listed[name.strip()] = reason.strip()
    return listed


def statuses(mutants: pathlib.Path) -> dict:
    """Each mutant's status in mutmut's last run, by its name."""
    found = {}
    for meta in sorted(mutants.rglob("*.meta")):
        for name, code in json.loads(meta.read_text())["exit_code_by_key"].items():
            found[name] = status_by_exit_code[code]
    return found


def main() -> int:
    found = statuses(pathlib.Path("mutants"))
    if sys.argv[1:] == ["--suspicious"]:
        print(
            " ".join(name for name, status in found.items() if status == "suspicious")
        )
        return 0
    listed = equivalent()
    counts = collections.Counter(found.values())
    print(
        ", ".join(f"{n} {status}" for status, n in sorted(counts.items()))
        + f", of {len(found)} mutants; {len(listed)} listed as equivalent"
    )
    failed = False
    for name, status in sorted(found.items()):
        if status in ("timeout", "segfault") and name not in listed:
            print(f"{status}, counted as killed: {name}")
        elif status != "killed" and name not in listed:
            print(f"{status}: {name}")
            failed = True
    for name in sorted(listed):
        if name not in found:
            print(f"listed but not made: {name}")
            failed = True
        elif found[name] in ("killed", "timeout", "segfault"):
            print(f"listed but killed: {name}")
            failed = True
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
