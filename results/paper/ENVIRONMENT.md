# Environment of the reported runs (Experiment 2 and integrity overhead)

- Date: 2026-12-02 (A0–A6); rerun with A7 on 2026-12-03; final run with A7 and G4 on 2026-12-04 (reported); G5 (approver-signed approval tags) added on 2026-12-07 from a run of all non-Gitea verifiers, whose other 48 attack-verifier pairs matched the reported run
- Hardware: Apple M1 Pro
- OS: macOS 27.2.1
- Python: 3.12.13, cryptography 51.0.0
- Git: 2.41.0 (SSH commit signing with ssh-keygen Ed25519 keys)
- Gitea: 1.27.3 (darwin-arm64, SQLite, bound to 127.0.0.1; started with experiments/tampering/gitea_up.sh) for G4
- Ledger backend: tdgov FileLedger with trusted state (L3), signatures only (L2), neither (L1)
- tdgov commit: see git log of this directory

Commands:

    GITEA_BIN=/path/to/gitea experiments/tampering/gitea_up.sh /tmp/tdgov-gitea
    . /tmp/tdgov-gitea/env.sh
    python -m experiments.tampering.run_tampering --with-gitea --reps 10 --out results/paper/tampering.csv
    # without Gitea, omit --with-gitea: G4 is skipped and all other pairs are unchanged
    # G5 rows were appended from: python -m experiments.tampering.run_tampering --reps 10 --verifiers G5
    python -m experiments.tampering.run_tampering --overhead --reps 5 --sizes 10 50 100 200 400 --out results/integrity_overhead.csv

Verification time per verifier (ms; median and max over 80 trials, attacks A0–A7).
G4 includes the platform API calls; in A4 and A6 the platform prevented the
change (column `prevented`), and the verifier then checked the unchanged head.

| Verifier | Median | Max |
|---|---|---|
| G1 | 78.0 | 97.0 |
| G2 | 89.6 | 148.1 |
| G3 | 96.8 | 183.8 |
| G4 | 190.2 | 374.9 |
| G5 | 176.3 | 405.2 |
| L1 | 0.2 | 0.4 |
| L2 | 0.7 | 0.9 |
| L3 | 1.3 | 1.6 |
