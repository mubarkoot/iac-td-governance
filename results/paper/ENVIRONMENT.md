# Environment of the reported runs (Experiment 2 and integrity overhead)

- Date: 2026-12-02 (A0–A6); rerun with A7 on 2026-12-03
- Hardware: Apple M1 Pro
- OS: macOS 27.2.1
- Python: 3.12.13, cryptography 51.0.0
- Git: 2.41.0 (SSH commit signing with ssh-keygen Ed25519 keys)
- Ledger backend: tdgov FileLedger with trusted state (L3), signatures only (L2), neither (L1)
- tdgov commit: see git log of this directory

Commands:

    python -m experiments.tampering.run_tampering --reps 10 --out results/paper/tampering.csv
    # G4 (Gitea): see docs/REPRODUCE.md
    python -m experiments.tampering.run_tampering --overhead --reps 5 --sizes 10 50 100 200 400 --out results/integrity_overhead.csv

Verification time per verifier (ms; median and max over 80 trials, attacks A0–A7):

| Verifier | Median | Max |
|---|---|---|
| G1 | 82.2 | 114.7 |
| G2 | 104.2 | 236.9 |
| G3 | 108.8 | 542.7 |
| L1 | 0.2 | 0.4 |
| L2 | 0.7 | 1.0 |
| L3 | 1.2 | 1.8 |
