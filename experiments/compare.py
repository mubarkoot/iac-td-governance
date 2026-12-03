"""Compare a reproduced tampering run with the reported one.

    python -m experiments.compare results/paper/tampering.csv results/repro/tampering.csv

Detection outcomes are deterministic, so the per-attack, per-verifier detection
rates must match exactly for every pair present in both files. Exits with 1 on
any difference. Timing columns are not compared.
"""

from __future__ import annotations

import csv
import sys
from collections import defaultdict


def rates(path: str) -> dict[tuple[str, str], float]:
    acc: dict[tuple[str, str], list[int]] = defaultdict(lambda: [0, 0])
    with open(path, newline="") as fh:
        for r in csv.DictReader(fh):
            k = (r["attack"], r["verifier"])
            acc[k][0] += r["detected"] == "True"
            acc[k][1] += 1
    return {k: d / n for k, (d, n) in acc.items()}


def main() -> int:
    reported, reproduced = rates(sys.argv[1]), rates(sys.argv[2])
    common = sorted(set(reported) & set(reproduced))
    diff = [(k, reported[k], reproduced[k]) for k in common if reported[k] != reproduced[k]]
    for (a, v), x, y in diff:
        print(f"MISMATCH {a} vs {v}: reported {x:.2f}, reproduced {y:.2f}")
    print(f"{len(common) - len(diff)}/{len(common)} attack-verifier pairs match the reported results")
    return 1 if diff else 0


if __name__ == "__main__":
    sys.exit(main())
