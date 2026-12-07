"""
Fails unless PyKit's tests cover at least LINES of its statements and BRANCHES of
its branches, from coverage.py's JSON report, given as the first argument.
"""

import json
import sys

LINES = 99.0
BRANCHES = 100.0


def main(report: str) -> int:
    with open(report, encoding="utf-8") as f:
        totals = json.load(f)["totals"]
    lines = 100.0 * totals["covered_lines"] / totals["num_statements"]
    branches = 100.0 * totals["covered_branches"] / totals["num_branches"]
    print(
        f'lines {lines:.2f} % of {totals["num_statements"]}, at least {LINES} % asked; '
        f'branches {branches:.2f} % of {totals["num_branches"]}, at least {BRANCHES} % asked'
    )
    return 0 if lines >= LINES and branches >= BRANCHES else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
