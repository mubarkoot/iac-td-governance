# Environment of the reported runs (Experiment 2 and integrity overhead)

- Date: 2026-12-02
- Hardware: Apple M1 Pro
- OS: macOS 27.2.1
- Python: 3.12.13, cryptography 51.0.0
- Git: 2.41.0 (SSH commit signing with ssh-keygen Ed25519 keys)
- Ledger backend: tdgov FileLedger with trusted state (L3), signatures only (L2), neither (L1)
- tdgov commit: see git log of this directory

Commands:

    python -m experiments.tampering.run_tampering --reps 10 --out results/tampering.csv
    python -m experiments.tampering.run_tampering --overhead --reps 5 --sizes 10 50 100 200 400 --out results/integrity_overhead.csv

Verification time per verifier (ms; median and max over 70 trials):

| Verifier | Median | Max |
|---|---|---|
| G1 | 85.0 | 128.5 |
| G2 | 99.6 | 448.2 |
| G3 | 106.8 | 362.6 |
| L1 | 0.2 | 0.7 |
| L2 | 0.7 | 1.0 |
| L3 | 1.2 | 1.9 |
